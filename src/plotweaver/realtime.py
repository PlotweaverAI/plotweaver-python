"""Real-time speech to text over a WebSocket, for live calls and voice agents.

Sync::

    with client.transcriptions.realtime(sample_rate=16000) as conn:
        # send audio from another thread (microphone, call audio) with conn.send_audio(frame)
        for event in conn:
            if event.event == "final":
                print(event.text, event.languages)

Async::

    async with client.transcriptions.realtime(sample_rate=8000, encoding="mulaw") as conn:
        asyncio.create_task(pump_audio(conn))   # await conn.send_audio(frame) every 20-100 ms
        async for event in conn:
            ...

A stream never ends silently: it raises :class:`~plotweaver.RealtimeError` with the status (408, 413, 502, 504,
or a refusal), and ``error.reconnectable`` says whether to open a new stream and carry on.
"""

from __future__ import annotations

import json
from typing import Any, AsyncIterator, Dict, Iterator, List, Optional, Sequence
from urllib.parse import urlencode

from ._core import user_agent
from .errors import PlotWeaverError, RealtimeError
from .types import Keyterm, RealtimeEvent

__all__ = ["RealtimeConnection", "AsyncRealtimeConnection"]


def _ws_url(base_url: str, params: Dict[str, Any]) -> str:
    base = base_url.replace("https://", "wss://", 1).replace("http://", "ws://", 1)
    q = {k: v for k, v in params.items() if v is not None}
    return f"{base}/transcriptions/stream" + (f"?{urlencode(q)}" if q else "")


def _params(sample_rate: int, encoding: str, endpoint_ms: Optional[int], language: Optional[str],
            domain: Optional[str], format: Optional[str]) -> Dict[str, Any]:
    if encoding not in ("pcm_s16le", "mulaw"):
        raise PlotWeaverError("encoding must be 'pcm_s16le' or 'mulaw'")
    return {"sample_rate": sample_rate, "encoding": encoding, "endpoint_ms": endpoint_ms, "language": language,
            "domain": domain, "format": format}


def _configure_msg(keyterms: Optional[Sequence[Keyterm]], domain: Optional[str], format: Optional[str]) -> str:
    msg: Dict[str, Any] = {"event": "configure"}
    if keyterms is not None:
        msg["keyterms"] = list(keyterms)
    if domain is not None:
        msg["domain"] = domain
    if format is not None:
        msg["format"] = format
    return json.dumps(msg, ensure_ascii=False)


def _import_ws() -> Any:
    try:
        import websockets  # noqa: F401
    except ImportError as e:  # pragma: no cover
        raise PlotWeaverError("Real-time transcription needs the websockets package: pip install websockets") from e
    return websockets


def _closed_error(code: Optional[int], reason: str) -> RealtimeError:
    if code and code >= 4000:
        return RealtimeError(reason or "The stream was refused", status=code - 4000)
    return RealtimeError("The connection was cut before the stream finished (network drop): reconnect", status=None)


class _State:
    def __init__(self) -> None:
        self.finished = False
        self.audio_seconds: Optional[float] = None
        self.error: Optional[RealtimeError] = None

    def handle(self, raw: Any, include_heartbeats: bool) -> Optional[RealtimeEvent]:
        """Turn one message into an event; raise on ``error``; ``None`` for messages to skip."""
        if isinstance(raw, (bytes, bytearray)):
            return None
        ev = RealtimeEvent.model_validate(json.loads(raw))
        if ev.event == "error":
            self.error = RealtimeError(ev.detail or "The stream stopped", status=ev.status,
                                       retry_after=ev.retry_after_s)
            return None
        if ev.event == "closed":
            self.finished = True
            self.audio_seconds = ev.audio_seconds
            if self.error is not None:
                raise self.error
            return ev
        if ev.event == "heartbeat" and not include_heartbeats:
            return None
        return ev


class RealtimeConnection:
    """A live transcription stream (sync). Use it in a ``with`` block."""

    def __init__(self, api_key: str, base_url: str, *, sample_rate: int = 16000, encoding: str = "pcm_s16le",
                 endpoint_ms: Optional[int] = None, language: Optional[str] = None, domain: Optional[str] = None,
                 format: Optional[str] = None, keyterms: Optional[Sequence[Keyterm]] = None,
                 include_heartbeats: bool = False) -> None:
        self._key = api_key
        self._url = _ws_url(base_url, _params(sample_rate, encoding, endpoint_ms, language, domain, format))
        self._keyterms = keyterms
        self._include_heartbeats = include_heartbeats
        self._ws: Any = None
        self._state = _State()
        self.finals: List[RealtimeEvent] = []

    def __enter__(self) -> RealtimeConnection:
        _import_ws()
        from websockets.sync.client import connect

        # entered as a context manager: newer websockets warns when a sync connection is used without one
        self._ws = connect(self._url, additional_headers={"X-API-Key": self._key}, user_agent_header=user_agent(),
                           max_size=2**22).__enter__()
        if self._keyterms:
            self.configure(keyterms=self._keyterms)
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    def send_audio(self, frame: bytes) -> None:
        """Send raw mono audio as it is captured, in 20 to 100 ms frames."""
        self._ws.send(bytes(frame))

    def configure(self, *, keyterms: Optional[Sequence[Keyterm]] = None, domain: Optional[str] = None,
                  format: Optional[str] = None) -> None:
        """Set the word list, domain and format for the sentences that follow."""
        self._ws.send(_configure_msg(keyterms, domain, format))

    def end_utterance(self) -> None:
        """Finish the current sentence now instead of waiting for the pause."""
        self._ws.send(json.dumps({"event": "end"}))

    def close(self) -> None:
        if self._ws is not None:
            try:
                self._ws.close()
            finally:
                self._ws = None

    @property
    def audio_seconds(self) -> Optional[float]:
        """Seconds of audio sent and billed, once the stream has closed."""
        return self._state.audio_seconds

    def __iter__(self) -> Iterator[RealtimeEvent]:
        from websockets.exceptions import ConnectionClosed

        while not self._state.finished:
            try:
                raw = self._ws.recv()
            except ConnectionClosed as e:
                if self._state.finished:
                    return
                if self._state.error is not None:
                    raise self._state.error from None
                rcvd = e.rcvd
                raise _closed_error(rcvd.code if rcvd else None, rcvd.reason if rcvd else "") from None
            ev = self._state.handle(raw, self._include_heartbeats)
            if ev is None:
                continue
            if ev.event == "final":
                self.finals.append(ev)
            yield ev


class AsyncRealtimeConnection:
    """A live transcription stream (async). Use it with ``async with`` and ``async for``."""

    def __init__(self, api_key: str, base_url: str, *, sample_rate: int = 16000, encoding: str = "pcm_s16le",
                 endpoint_ms: Optional[int] = None, language: Optional[str] = None, domain: Optional[str] = None,
                 format: Optional[str] = None, keyterms: Optional[Sequence[Keyterm]] = None,
                 include_heartbeats: bool = False) -> None:
        self._key = api_key
        self._url = _ws_url(base_url, _params(sample_rate, encoding, endpoint_ms, language, domain, format))
        self._keyterms = keyterms
        self._include_heartbeats = include_heartbeats
        self._ws: Any = None
        self._state = _State()
        self.finals: List[RealtimeEvent] = []

    async def __aenter__(self) -> AsyncRealtimeConnection:
        _import_ws()
        from websockets.asyncio.client import connect

        self._ws = await connect(self._url, additional_headers={"X-API-Key": self._key},
                                 user_agent_header=user_agent(), max_size=2**22)
        if self._keyterms:
            await self.configure(keyterms=self._keyterms)
        return self

    async def __aexit__(self, *exc: Any) -> None:
        await self.close()

    async def send_audio(self, frame: bytes) -> None:
        await self._ws.send(bytes(frame))

    async def configure(self, *, keyterms: Optional[Sequence[Keyterm]] = None, domain: Optional[str] = None,
                        format: Optional[str] = None) -> None:
        await self._ws.send(_configure_msg(keyterms, domain, format))

    async def end_utterance(self) -> None:
        await self._ws.send(json.dumps({"event": "end"}))

    async def close(self) -> None:
        if self._ws is not None:
            try:
                await self._ws.close()
            finally:
                self._ws = None

    @property
    def audio_seconds(self) -> Optional[float]:
        return self._state.audio_seconds

    async def __aiter__(self) -> AsyncIterator[RealtimeEvent]:
        from websockets.exceptions import ConnectionClosed

        while not self._state.finished:
            try:
                raw = await self._ws.recv()
            except ConnectionClosed as e:
                if self._state.finished:
                    return
                if self._state.error is not None:
                    raise self._state.error from None
                rcvd = e.rcvd
                raise _closed_error(rcvd.code if rcvd else None, rcvd.reason if rcvd else "") from None
            ev = self._state.handle(raw, self._include_heartbeats)
            if ev is None:
                continue
            if ev.event == "final":
                self.finals.append(ev)
            yield ev
