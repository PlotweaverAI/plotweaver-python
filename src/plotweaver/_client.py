from __future__ import annotations

from typing import Any, Mapping, Optional

import httpx

from . import _resources as R
from ._core import (
    DEFAULT_MAX_RETRIES,
    DEFAULT_TIMEOUT,
    AsyncTransport,
    SyncTransport,
    resolve_base_url,
    resolve_key,
)

__all__ = ["PlotWeaver", "AsyncPlotWeaver"]


class PlotWeaver:
    """The PlotWeaver API client.

    ::

        from plotweaver import PlotWeaver

        client = PlotWeaver()  # reads PLOTWEAVER_API_KEY
        speech = client.speech.create(text="Ẹ kú àárọ̀", language="yo")
        speech.save("hello.wav")

    Keep your API key on your server: never ship it in a mobile app or a browser bundle.
    """

    def __init__(self, api_key: Optional[str] = None, *, base_url: Optional[str] = None,
                 timeout: float = DEFAULT_TIMEOUT, max_retries: int = DEFAULT_MAX_RETRIES,
                 http_client: Optional[httpx.Client] = None,
                 default_headers: Optional[Mapping[str, str]] = None) -> None:
        self._t = SyncTransport(resolve_key(api_key), resolve_base_url(base_url), timeout, max_retries,
                                http_client, default_headers)
        self.speech = R.SpeechResource(self._t)
        self.transcriptions = R.TranscriptionsResource(self._t)
        self.translations = R.TranslationsResource(self._t)
        self.tokens = R.TokensResource(self._t)
        self.voices = R.VoicesResource(self._t)
        self.languages = R.LanguagesResource(self._t)
        self.documents = R.DocumentsResource(self._t)
        self.dubbing = R.DubbingResource(self._t)
        self.voice_isolation = R.VoiceIsolationResource(self._t)
        self.usage = R.UsageResource(self._t)

    @property
    def base_url(self) -> str:
        return self._t.base_url

    def close(self) -> None:
        self._t.close()

    def __enter__(self) -> PlotWeaver:
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()


class AsyncPlotWeaver:
    """The PlotWeaver API client for asyncio.

    ::

        from plotweaver import AsyncPlotWeaver

        async with AsyncPlotWeaver() as client:
            result = await client.transcriptions.create(file="call.wav")
            print(result.text, result.languages_detected)
    """

    def __init__(self, api_key: Optional[str] = None, *, base_url: Optional[str] = None,
                 timeout: float = DEFAULT_TIMEOUT, max_retries: int = DEFAULT_MAX_RETRIES,
                 http_client: Optional[httpx.AsyncClient] = None,
                 default_headers: Optional[Mapping[str, str]] = None) -> None:
        self._t = AsyncTransport(resolve_key(api_key), resolve_base_url(base_url), timeout, max_retries,
                                 http_client, default_headers)
        self.speech = R.AsyncSpeechResource(self._t)
        self.transcriptions = R.AsyncTranscriptionsResource(self._t)
        self.translations = R.AsyncTranslationsResource(self._t)
        self.tokens = R.AsyncTokensResource(self._t)
        self.voices = R.AsyncVoicesResource(self._t)
        self.languages = R.AsyncLanguagesResource(self._t)
        self.documents = R.AsyncDocumentsResource(self._t)
        self.dubbing = R.AsyncDubbingResource(self._t)
        self.voice_isolation = R.AsyncVoiceIsolationResource(self._t)
        self.usage = R.AsyncUsageResource(self._t)

    @property
    def base_url(self) -> str:
        return self._t.base_url

    async def close(self) -> None:
        await self._t.close()

    async def __aenter__(self) -> AsyncPlotWeaver:
        return self

    async def __aexit__(self, *exc: Any) -> None:
        await self.close()
