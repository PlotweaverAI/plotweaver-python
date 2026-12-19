"""HTTP plumbing shared by the sync and async clients: auth, retries, errors, uploads."""

from __future__ import annotations

import asyncio
import json
import os
import platform
import random
import time
from pathlib import Path
from typing import IO, Any, Dict, Iterator, Mapping, Optional, Tuple, Union

import httpx

from ._version import __version__
from .errors import APIConnectionError, APITimeoutError, PlotWeaverError, error_for

DEFAULT_BASE_URL = "https://api.plotweaver.app/v1"
DEFAULT_TIMEOUT = 120.0
DEFAULT_MAX_RETRIES = 2
RETRY_STATUS = frozenset({429, 502, 503, 504})
# 429s that waiting will not fix: the month's minutes or spending cap are used up.
NO_RETRY_CODES = frozenset({"usage_limit_reached"})
MAX_RETRY_WAIT = 30.0

FileInput = Union[str, "os.PathLike[str]", bytes, IO[bytes], Tuple[str, Union[bytes, IO[bytes]]]]
"""A path, raw bytes, an open binary file, or ``(filename, bytes_or_file)``."""


def user_agent() -> str:
    return f"plotweaver-python/{__version__} python/{platform.python_version()}"


def resolve_key(api_key: Optional[str]) -> str:
    key = api_key or os.environ.get("PLOTWEAVER_API_KEY")
    if not key:
        raise PlotWeaverError(
            "No API key. Pass api_key=... or set the PLOTWEAVER_API_KEY environment variable. "
            "Create a key in the PlotWeaver dashboard under API Keys."
        )
    return key


def resolve_base_url(base_url: Optional[str]) -> str:
    return (base_url or os.environ.get("PLOTWEAVER_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")


def file_part(file: FileInput, default_name: str = "audio") -> Tuple[str, Any]:
    """Turn any supported file input into an httpx multipart (filename, content) pair."""
    if isinstance(file, tuple):
        name, content = file
        return name, content
    if isinstance(file, (bytes, bytearray)):
        return default_name, bytes(file)
    if isinstance(file, (str, os.PathLike)):
        p = Path(file)
        return p.name, p.read_bytes()
    fname = getattr(file, "name", None)
    return (os.path.basename(fname) if isinstance(fname, str) else default_name), file


def form_value(v: Any) -> Optional[str]:
    """Form fields as the API expects them: booleans as true/false, lists as JSON."""
    if v is None:
        return None
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (list, tuple, dict)):
        return json.dumps(list(v) if isinstance(v, tuple) else v, ensure_ascii=False)
    return str(v)


def clean(d: Mapping[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in d.items() if v is not None}


def _json_or_text(r: httpx.Response) -> Any:
    try:
        return r.json()
    except ValueError:
        return r.text or None


def _should_retry(r: httpx.Response) -> bool:
    if r.status_code not in RETRY_STATUS:
        return False
    if r.status_code == 429:
        body = _json_or_text(r)
        detail = body.get("detail") if isinstance(body, dict) else None
        if isinstance(detail, dict) and detail.get("code") in NO_RETRY_CODES:
            return False
    return True


def _wait(attempt: int, r: Optional[httpx.Response]) -> float:
    if r is not None:
        raw = r.headers.get("retry-after")
        if raw:
            try:
                return min(float(raw), MAX_RETRY_WAIT)
            except ValueError:
                pass
    return min(0.5 * (2**attempt) + random.uniform(0, 0.25), MAX_RETRY_WAIT)


def raise_for(r: httpx.Response) -> None:
    if r.status_code >= 400:
        raise error_for(r.status_code, _json_or_text(r), r.headers)


def _rewind(files: Optional[Dict[str, Any]]) -> None:
    """Put open files back at the start so a retry sends the whole upload again."""
    for part in (files or {}).values():
        content = part[1] if isinstance(part, tuple) else part
        seek = getattr(content, "seek", None)
        if callable(seek):
            try:
                seek(0)
            except Exception:  # noqa: BLE001
                pass


class SyncTransport:
    def __init__(self, api_key: str, base_url: str, timeout: float, max_retries: int,
                 http_client: Optional[httpx.Client], default_headers: Optional[Mapping[str, str]]) -> None:
        self.api_key = api_key
        self.base_url = base_url
        self.max_retries = max_retries
        headers = {"X-API-Key": api_key, "User-Agent": user_agent(), **(default_headers or {})}
        self._own = http_client is None
        self.http = http_client or httpx.Client(timeout=timeout)
        self.http.headers.update(headers)
        self.timeout = timeout

    def request(self, method: str, path: str, *, json_body: Any = None, params: Any = None,
                data: Any = None, files: Any = None, timeout: Optional[float] = None) -> httpx.Response:
        url = self.base_url + path
        last: Optional[httpx.Response] = None
        for attempt in range(self.max_retries + 1):
            _rewind(files)
            try:
                r = self.http.request(method, url, json=json_body, params=clean(params or {}), data=data, files=files,
                                      timeout=timeout or self.timeout)
            except httpx.TimeoutException as e:
                if attempt < self.max_retries:
                    time.sleep(_wait(attempt, None))
                    continue
                raise APITimeoutError(f"Request timed out: {method} {path}") from e
            except httpx.TransportError as e:
                if attempt < self.max_retries:
                    time.sleep(_wait(attempt, None))
                    continue
                raise APIConnectionError(f"Could not reach PlotWeaver: {e}") from e
            if attempt < self.max_retries and _should_retry(r):
                last = r
                time.sleep(_wait(attempt, r))
                continue
            raise_for(r)
            return r
        assert last is not None
        raise_for(last)
        return last

    def stream(self, method: str, path: str, *, json_body: Any) -> SyncStreamContext:
        return SyncStreamContext(self, method, path, json_body)

    def close(self) -> None:
        if self._own:
            self.http.close()


class SyncStreamContext:
    """Opens a streaming request with retries until the first byte, then hands over the response."""

    def __init__(self, t: SyncTransport, method: str, path: str, json_body: Any) -> None:
        self.t, self.method, self.path, self.json_body = t, method, path, json_body
        self._cm: Any = None
        self.response: Optional[httpx.Response] = None

    def __enter__(self) -> httpx.Response:
        url = self.t.base_url + self.path
        for attempt in range(self.t.max_retries + 1):
            try:
                cm = self.t.http.stream(self.method, url, json=self.json_body, timeout=self.t.timeout)
                r = cm.__enter__()
            except httpx.TimeoutException as e:
                if attempt < self.t.max_retries:
                    time.sleep(_wait(attempt, None))
                    continue
                raise APITimeoutError(f"Request timed out: {self.method} {self.path}") from e
            except httpx.TransportError as e:
                if attempt < self.t.max_retries:
                    time.sleep(_wait(attempt, None))
                    continue
                raise APIConnectionError(f"Could not reach PlotWeaver: {e}") from e
            if r.status_code >= 400:
                r.read()
                retry = attempt < self.t.max_retries and _should_retry(r)
                cm.__exit__(None, None, None)
                if retry:
                    time.sleep(_wait(attempt, r))
                    continue
                raise_for(r)
            self._cm, self.response = cm, r
            return r
        raise PlotWeaverError("unreachable")

    def __exit__(self, *exc: Any) -> None:
        if self._cm is not None:
            self._cm.__exit__(*exc)


class AsyncTransport:
    def __init__(self, api_key: str, base_url: str, timeout: float, max_retries: int,
                 http_client: Optional[httpx.AsyncClient], default_headers: Optional[Mapping[str, str]]) -> None:
        self.api_key = api_key
        self.base_url = base_url
        self.max_retries = max_retries
        headers = {"X-API-Key": api_key, "User-Agent": user_agent(), **(default_headers or {})}
        self._own = http_client is None
        self.http = http_client or httpx.AsyncClient(timeout=timeout)
        self.http.headers.update(headers)
        self.timeout = timeout

    async def request(self, method: str, path: str, *, json_body: Any = None, params: Any = None,
                      data: Any = None, files: Any = None, timeout: Optional[float] = None) -> httpx.Response:
        url = self.base_url + path
        last: Optional[httpx.Response] = None
        for attempt in range(self.max_retries + 1):
            _rewind(files)
            try:
                r = await self.http.request(method, url, json=json_body, params=clean(params or {}), data=data,
                                            files=files, timeout=timeout or self.timeout)
            except httpx.TimeoutException as e:
                if attempt < self.max_retries:
                    await asyncio.sleep(_wait(attempt, None))
                    continue
                raise APITimeoutError(f"Request timed out: {method} {path}") from e
            except httpx.TransportError as e:
                if attempt < self.max_retries:
                    await asyncio.sleep(_wait(attempt, None))
                    continue
                raise APIConnectionError(f"Could not reach PlotWeaver: {e}") from e
            if attempt < self.max_retries and _should_retry(r):
                last = r
                await asyncio.sleep(_wait(attempt, r))
                continue
            raise_for(r)
            return r
        assert last is not None
        raise_for(last)
        return last

    def stream(self, method: str, path: str, *, json_body: Any) -> AsyncStreamContext:
        return AsyncStreamContext(self, method, path, json_body)

    async def close(self) -> None:
        if self._own:
            await self.http.aclose()


class AsyncStreamContext:
    def __init__(self, t: AsyncTransport, method: str, path: str, json_body: Any) -> None:
        self.t, self.method, self.path, self.json_body = t, method, path, json_body
        self._cm: Any = None
        self.response: Optional[httpx.Response] = None

    async def __aenter__(self) -> httpx.Response:
        url = self.t.base_url + self.path
        for attempt in range(self.t.max_retries + 1):
            try:
                cm = self.t.http.stream(self.method, url, json=self.json_body, timeout=self.t.timeout)
                r = await cm.__aenter__()
            except httpx.TimeoutException as e:
                if attempt < self.t.max_retries:
                    await asyncio.sleep(_wait(attempt, None))
                    continue
                raise APITimeoutError(f"Request timed out: {self.method} {self.path}") from e
            except httpx.TransportError as e:
                if attempt < self.t.max_retries:
                    await asyncio.sleep(_wait(attempt, None))
                    continue
                raise APIConnectionError(f"Could not reach PlotWeaver: {e}") from e
            if r.status_code >= 400:
                await r.aread()
                retry = attempt < self.t.max_retries and _should_retry(r)
                await cm.__aexit__(None, None, None)
                if retry:
                    await asyncio.sleep(_wait(attempt, r))
                    continue
                raise_for(r)
            self._cm, self.response = cm, r
            return r
        raise PlotWeaverError("unreachable")

    async def __aexit__(self, *exc: Any) -> None:
        if self._cm is not None:
            await self._cm.__aexit__(*exc)


def iter_chunks(r: httpx.Response, chunk_size: int) -> Iterator[bytes]:
    yield from r.iter_bytes(chunk_size)
