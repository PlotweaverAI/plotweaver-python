"""The client's resources: ``client.speech``, ``client.transcriptions``, ``client.voices`` and so on."""

from __future__ import annotations

import asyncio
import time
import wave
from typing import TYPE_CHECKING, Any, AsyncIterator, Iterator, List, Optional, Sequence, TypeVar, Union

import httpx

from . import _specs as S
from ._core import FileInput
from .errors import APITimeoutError
from .types import (
    ClientToken,
    ClonedVoice,
    ConsentPrompt,
    DocumentText,
    Job,
    Keyterm,
    Language,
    Speech,
    SpeechMode,
    SpeechModel,
    Transcription,
    Translation,
    UsageSummary,
    Voice,
    VoiceAudio,
)

if TYPE_CHECKING:
    import os

    from ._core import AsyncTransport, SyncTransport
    from .realtime import AsyncRealtimeConnection, RealtimeConnection

PCM_SAMPLE_RATE = 24000


def _write_wav(path: Union[str, os.PathLike[str]], pcm: bytes) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(PCM_SAMPLE_RATE)
        w.writeframes(pcm)


T = TypeVar("T")


class _Sync:
    def __init__(self, t: SyncTransport) -> None:
        self._t = t

    def _do(self, c: S.Call[T]) -> T:
        r = self._t.request(c.method, c.path, json_body=c.json_body, params=c.params, data=c.data,
                            files=c.files, timeout=c.timeout)
        return c.parse(r)


class _Async:
    def __init__(self, t: AsyncTransport) -> None:
        self._t = t

    async def _do(self, c: S.Call[T]) -> T:
        r = await self._t.request(c.method, c.path, json_body=c.json_body, params=c.params, data=c.data,
                                  files=c.files, timeout=c.timeout)
        return c.parse(r)


# --- speech ---------------------------------------------------------------------------------------------


class SpeechStream:
    """Raw speech as it is generated: signed 16-bit little-endian PCM, mono, 24 kHz.

    Use it in a ``with`` block, or iterate it directly::

        with client.speech.stream(text="Bawo ni", language="yo") as stream:
            for chunk in stream:
                player.write(chunk)
    """

    sample_rate = PCM_SAMPLE_RATE
    channels = 1
    sample_width = 2

    def __init__(self, ctx: Any, chunk_size: int) -> None:
        self._ctx = ctx
        self._chunk_size = chunk_size
        self._r: Any = None
        self.model: Optional[str] = None
        self.voice: Optional[str] = None
        self.request_id: Optional[str] = None

    def __enter__(self) -> SpeechStream:
        self._r = self._ctx.__enter__()
        h = self._r.headers
        self.model, self.voice, self.request_id = h.get("x-model"), h.get("x-voice"), h.get("x-request-id")
        return self

    def __exit__(self, *exc: Any) -> None:
        self._ctx.__exit__(*exc)

    def __iter__(self) -> Iterator[bytes]:
        if self._r is None:
            with self:
                yield from self._chunks()
        else:
            yield from self._chunks()

    def _chunks(self) -> Iterator[bytes]:
        r = self._r
        assert r is not None
        yield from r.iter_bytes(self._chunk_size)

    def read(self) -> bytes:
        """Wait for the whole stream and return all the PCM."""
        return b"".join(self)

    def save_wav(self, path: Union[str, os.PathLike[str]]) -> None:
        """Wait for the whole stream and save it as a playable WAV file."""
        _write_wav(path, self.read())


class AsyncSpeechStream:
    """The async version of :class:`SpeechStream`: ``async with`` / ``async for``."""

    sample_rate = PCM_SAMPLE_RATE
    channels = 1
    sample_width = 2

    def __init__(self, ctx: Any, chunk_size: int) -> None:
        self._ctx = ctx
        self._chunk_size = chunk_size
        self._r: Any = None
        self.model: Optional[str] = None
        self.voice: Optional[str] = None
        self.request_id: Optional[str] = None

    async def __aenter__(self) -> AsyncSpeechStream:
        self._r = await self._ctx.__aenter__()
        h = self._r.headers
        self.model, self.voice, self.request_id = h.get("x-model"), h.get("x-voice"), h.get("x-request-id")
        return self

    async def __aexit__(self, *exc: Any) -> None:
        await self._ctx.__aexit__(*exc)

    async def __aiter__(self) -> AsyncIterator[bytes]:
        if self._r is None:
            async with self:
                async for chunk in self._chunks():
                    yield chunk
        else:
            async for chunk in self._chunks():
                yield chunk

    async def _chunks(self) -> AsyncIterator[bytes]:
        r = self._r
        assert r is not None
        async for chunk in r.aiter_bytes(self._chunk_size):
            yield chunk

    async def read(self) -> bytes:
        return b"".join([c async for c in self])

    async def save_wav(self, path: Union[str, os.PathLike[str]]) -> None:
        _write_wav(path, await self.read())


class SpeechResource(_Sync):
    """Text to speech."""

    def create(self, *, text: str, language: str, voice_id: Optional[str] = None,
               model: Optional[SpeechModel] = None, mode: Optional[SpeechMode] = None,
               fast: bool = False, normalize: bool = True) -> Speech:
        """Generate speech as a WAV file.

        ``language`` is a code (``yo``, ``ha``, ``ig``, ``pcm``, ``en``, ``sw``...) or a name. ``voice_id`` is a built-in
        voice (``aderonke``, ``maryam``, ``chinwe``...) or one of your cloned voices; omitted, the language's default voice.
        """
        return self._do(S.speech_create(text, language, voice_id, model, mode, fast, normalize))

    def stream(self, *, text: str, language: str, voice_id: Optional[str] = None,
               model: Optional[SpeechModel] = None, mode: Optional[SpeechMode] = None,
               fast: bool = False, normalize: bool = True, chunk_size: int = 4800) -> SpeechStream:
        """Stream speech as it is generated (Nigerian languages): 24 kHz 16-bit mono PCM chunks.

        First audio arrives in about 0.1 s on the default ``speed`` mode. For live calls send one sentence per request.
        """
        body = S.speech_body(text, language, voice_id, model, mode, fast, normalize)
        return SpeechStream(self._t.stream("POST", "/speech/stream", json_body=body), chunk_size)

    def clone(self, *, text: str, language: str, reference_audio: FileInput, reference_text: Optional[str] = None,
              model: Optional[SpeechModel] = None, fast: bool = False, normalize: bool = True) -> Speech:
        """Speak in a voice cloned from a short clip, for this one request (the voice is not saved).

        Only clone a voice with the speaker's permission.
        """
        return self._do(S.speech_clone(text, language, reference_audio, reference_text, model, fast, normalize))


class AsyncSpeechResource(_Async):
    """Text to speech."""

    async def create(self, *, text: str, language: str, voice_id: Optional[str] = None,
                     model: Optional[SpeechModel] = None, mode: Optional[SpeechMode] = None,
                     fast: bool = False, normalize: bool = True) -> Speech:
        return await self._do(S.speech_create(text, language, voice_id, model, mode, fast, normalize))

    def stream(self, *, text: str, language: str, voice_id: Optional[str] = None,
               model: Optional[SpeechModel] = None, mode: Optional[SpeechMode] = None,
               fast: bool = False, normalize: bool = True, chunk_size: int = 4800) -> AsyncSpeechStream:
        body = S.speech_body(text, language, voice_id, model, mode, fast, normalize)
        return AsyncSpeechStream(self._t.stream("POST", "/speech/stream", json_body=body), chunk_size)

    async def clone(self, *, text: str, language: str, reference_audio: FileInput,
                    reference_text: Optional[str] = None, model: Optional[SpeechModel] = None,
                    fast: bool = False, normalize: bool = True) -> Speech:
        return await self._do(S.speech_clone(text, language, reference_audio, reference_text, model, fast, normalize))


# --- transcription --------------------------------------------------------------------------------------


class TranscriptionsResource(_Sync):
    """Speech to text with STORM ASR."""

    def create(self, *, file: FileInput, language: Optional[str] = None, timestamps: bool = False,
               keyterms: Optional[Sequence[Keyterm]] = None, domain: Optional[str] = None,
               format: Optional[str] = None) -> Transcription:
        """Transcribe a recording or video.

        The language is detected for Yoruba, Hausa, Igbo, Pidgin and Nigerian English (code-mixed speech too), so
        ``language`` is only needed for the beta languages (``sw``, ``zu``, ``am``...). ``timestamps=True`` returns timed
        ``segments``. ``keyterms`` and ``domain="medical"`` help with names and specialist words; ``format`` is
        ``smart`` (default: numbers as digits) or ``verbatim`` (every word as said).
        """
        return self._do(S.transcription_create(file, language, timestamps, keyterms, domain, format))

    def subtitles(self, *, file: FileInput, format: str = "srt", language: Optional[str] = None,
                  keyterms: Optional[Sequence[Keyterm]] = None, domain: Optional[str] = None) -> str:
        """Transcribe and return a subtitle file's text (``srt`` or ``vtt``)."""
        return self._do(S.transcription_subtitles(file, format, language, keyterms, domain))

    def realtime(self, *, sample_rate: int = 16000, encoding: str = "pcm_s16le", endpoint_ms: Optional[int] = None,
                 language: Optional[str] = None, domain: Optional[str] = None, format: Optional[str] = None,
                 keyterms: Optional[Sequence[Keyterm]] = None) -> RealtimeConnection:
        """Open a real-time transcription stream for live calls and voice agents (needs ``websockets``).

        Send raw mono audio with :meth:`RealtimeConnection.send_audio` and read events by iterating the connection.
        For phone audio use ``sample_rate=8000, encoding="mulaw"``.
        """
        from .realtime import RealtimeConnection

        return RealtimeConnection(self._t.api_key, self._t.base_url, sample_rate=sample_rate, encoding=encoding,
                                  endpoint_ms=endpoint_ms, language=language, domain=domain, format=format,
                                  keyterms=keyterms)


class AsyncTranscriptionsResource(_Async):
    """Speech to text with STORM ASR."""

    async def create(self, *, file: FileInput, language: Optional[str] = None, timestamps: bool = False,
                     keyterms: Optional[Sequence[Keyterm]] = None, domain: Optional[str] = None,
                     format: Optional[str] = None) -> Transcription:
        return await self._do(S.transcription_create(file, language, timestamps, keyterms, domain, format))

    async def subtitles(self, *, file: FileInput, format: str = "srt", language: Optional[str] = None,
                        keyterms: Optional[Sequence[Keyterm]] = None, domain: Optional[str] = None) -> str:
        return await self._do(S.transcription_subtitles(file, format, language, keyterms, domain))

    def realtime(self, *, sample_rate: int = 16000, encoding: str = "pcm_s16le", endpoint_ms: Optional[int] = None,
                 language: Optional[str] = None, domain: Optional[str] = None, format: Optional[str] = None,
                 keyterms: Optional[Sequence[Keyterm]] = None) -> AsyncRealtimeConnection:
        from .realtime import AsyncRealtimeConnection

        return AsyncRealtimeConnection(self._t.api_key, self._t.base_url, sample_rate=sample_rate, encoding=encoding,
                                       endpoint_ms=endpoint_ms, language=language, domain=domain, format=format,
                                       keyterms=keyterms)


# --- translation ----------------------------------------------------------------------------------------


class TranslationsResource(_Sync):
    """Translation between English, Yoruba, Hausa, Igbo and Nigerian Pidgin with STORM MT."""

    def create(self, *, text: str, source_language: str, target_language: str) -> Translation:
        """Translate up to 2,000 characters. Send whole sentences."""
        return self._do(S.translation_create(text, source_language, target_language))


class AsyncTranslationsResource(_Async):
    async def create(self, *, text: str, source_language: str, target_language: str) -> Translation:
        return await self._do(S.translation_create(text, source_language, target_language))


# --- client tokens --------------------------------------------------------------------------------------


class TokensResource(_Sync):
    """Short-lived tokens for mobile and web apps. Call on your server, with your API key."""

    def create(self, *, scopes: Optional[List[str]] = None, ttl_seconds: Optional[int] = None) -> ClientToken:
        """Mint a token that works only for ``scopes`` (default speech, transcription, translation) for
        ``ttl_seconds`` (60 to 3600, default 900), billed to this key. Give ``token.token`` to your app."""
        return self._do(S.token_create(scopes, ttl_seconds))


class AsyncTokensResource(_Async):
    async def create(self, *, scopes: Optional[List[str]] = None, ttl_seconds: Optional[int] = None) -> ClientToken:
        return await self._do(S.token_create(scopes, ttl_seconds))


# --- voices ---------------------------------------------------------------------------------------------


class VoicesResource(_Sync):
    """Built-in and cloned voices."""

    def list(self, *, language: Optional[str] = None, type: Optional[str] = None) -> List[Voice]:
        """Voices that can speak ``language`` (native speakers first), or all; ``type`` is ``builtin`` or ``cloned``."""
        return self._do(S.voices_list(language, type))

    def get(self, voice_id: str) -> Voice:
        return self._do(S.voices_get(voice_id))

    def clone(self, *, name: str, language: str, file: FileInput, reference_text: Optional[str] = None,
              description: Optional[str] = None, consent_prompt_id: Optional[str] = None,
              rights_confirmed: bool = False) -> ClonedVoice:
        """Create a cloned voice from 5 to 10 s of one person speaking clearly. Use ``.voice_id`` to speak with it.

        Only clone a voice with the speaker's permission (``rights_confirmed=True`` records that you have it).
        """
        return self._do(S.voices_clone(name, language, file, reference_text, description, consent_prompt_id,
                                       rights_confirmed))

    def update(self, voice_id: str, *, name: Optional[str] = None, description: Optional[str] = None) -> ClonedVoice:
        return self._do(S.voices_update(voice_id, name, description))

    def delete(self, voice_id: str) -> None:
        self._do(S.voices_delete(voice_id))

    def consent_prompt(self, *, language: str) -> ConsentPrompt:
        """A short consent sentence for the speaker to read as the clip (optional, Nigerian languages)."""
        return self._do(S.voices_consent(language))

    def reference_audio(self, voice_id: str) -> VoiceAudio:
        """A signed link (valid an hour) to the clip a cloned voice was made from."""
        return self._do(S.voices_audio(voice_id))


class AsyncVoicesResource(_Async):
    async def list(self, *, language: Optional[str] = None, type: Optional[str] = None) -> List[Voice]:
        return await self._do(S.voices_list(language, type))

    async def get(self, voice_id: str) -> Voice:
        return await self._do(S.voices_get(voice_id))

    async def clone(self, *, name: str, language: str, file: FileInput, reference_text: Optional[str] = None,
                    description: Optional[str] = None, consent_prompt_id: Optional[str] = None,
                    rights_confirmed: bool = False) -> ClonedVoice:
        return await self._do(S.voices_clone(name, language, file, reference_text, description, consent_prompt_id,
                                             rights_confirmed))

    async def update(self, voice_id: str, *, name: Optional[str] = None,
                     description: Optional[str] = None) -> ClonedVoice:
        return await self._do(S.voices_update(voice_id, name, description))

    async def delete(self, voice_id: str) -> None:
        await self._do(S.voices_delete(voice_id))

    async def consent_prompt(self, *, language: str) -> ConsentPrompt:
        return await self._do(S.voices_consent(language))

    async def reference_audio(self, voice_id: str) -> VoiceAudio:
        return await self._do(S.voices_audio(voice_id))


# --- languages ------------------------------------------------------------------------------------------


class LanguagesResource(_Sync):
    def list(self, *, service: Optional[str] = None) -> List[Language]:
        """Every language, or those supporting ``service`` (``tts``, ``tts_clone``, ``asr``, ``translation``)."""
        return self._do(S.languages_list(service))

    def get(self, code: str) -> Language:
        return self._do(S.languages_get(code))


class AsyncLanguagesResource(_Async):
    async def list(self, *, service: Optional[str] = None) -> List[Language]:
        return await self._do(S.languages_list(service))

    async def get(self, code: str) -> Language:
        return await self._do(S.languages_get(code))


# --- documents ------------------------------------------------------------------------------------------


class DocumentsResource(_Sync):
    def text(self, *, file: Optional[FileInput] = None, url: Optional[str] = None) -> DocumentText:
        """The readable text of a web page, PDF, Word or text file, ready to speak. Not billed."""
        return self._do(S.documents_text(file, url))


class AsyncDocumentsResource(_Async):
    async def text(self, *, file: Optional[FileInput] = None, url: Optional[str] = None) -> DocumentText:
        return await self._do(S.documents_text(file, url))


# --- background jobs ------------------------------------------------------------------------------------


class _JobsSync(_Sync):
    _kind = ""

    def get(self, job_id: str) -> Job:
        return self._do(S.job_get(self._kind, job_id))

    def list(self) -> List[Job]:
        """Your jobs from the last 24 hours."""
        return self._do(S.job_list(self._kind))

    def delete(self, job_id: str) -> None:
        self._do(S.job_delete(self._kind, job_id))

    def wait(self, job: Union[str, Job], *, poll_interval: float = 5.0, timeout: float = 3600.0) -> Job:
        """Poll until the job is ``done`` or ``failed`` and return it."""
        job_id = job.id if isinstance(job, Job) else job
        deadline = time.monotonic() + timeout
        while True:
            j = self.get(job_id)
            if j.finished:
                return j
            if time.monotonic() > deadline:
                raise APITimeoutError(f"Job {job_id} still {j.status} after {timeout:.0f} s")
            time.sleep(poll_interval)

    def download(self, job: Job, name: str, path: Union[str, os.PathLike[str]]) -> None:
        """Save one of a finished job's ``files`` (for example ``video.mp4``) to ``path``."""
        url = S.file_url(self._t.base_url, job, name)
        # the API key only ever goes to PlotWeaver: signed storage links are fetched without it
        if S.same_host(url, self._t.base_url):
            cm = self._t.http.stream("GET", url, timeout=600.0)
        else:
            cm = httpx.stream("GET", url, timeout=600.0, follow_redirects=True)
        with cm as r:
            r.raise_for_status()
            with open(path, "wb") as f:
                for chunk in r.iter_bytes(1 << 16):
                    f.write(chunk)


class _JobsAsync(_Async):
    _kind = ""

    async def get(self, job_id: str) -> Job:
        return await self._do(S.job_get(self._kind, job_id))

    async def list(self) -> List[Job]:
        return await self._do(S.job_list(self._kind))

    async def delete(self, job_id: str) -> None:
        await self._do(S.job_delete(self._kind, job_id))

    async def wait(self, job: Union[str, Job], *, poll_interval: float = 5.0, timeout: float = 3600.0) -> Job:
        job_id = job.id if isinstance(job, Job) else job
        deadline = time.monotonic() + timeout
        while True:
            j = await self.get(job_id)
            if j.finished:
                return j
            if time.monotonic() > deadline:
                raise APITimeoutError(f"Job {job_id} still {j.status} after {timeout:.0f} s")
            await asyncio.sleep(poll_interval)

    async def download(self, job: Job, name: str, path: Union[str, os.PathLike[str]]) -> None:
        url = S.file_url(self._t.base_url, job, name)
        if S.same_host(url, self._t.base_url):
            async with self._t.http.stream("GET", url, timeout=600.0) as r:
                r.raise_for_status()
                with open(path, "wb") as f:
                    async for chunk in r.aiter_bytes(1 << 16):
                        f.write(chunk)
            return
        async with httpx.AsyncClient(timeout=600.0, follow_redirects=True) as plain:
            async with plain.stream("GET", url) as r:
                r.raise_for_status()
                with open(path, "wb") as f:
                    async for chunk in r.aiter_bytes(1 << 16):
                        f.write(chunk)


class DubbingResource(_JobsSync):
    """Dub a video or recording into Yoruba, Hausa, Igbo, Pidgin or Nigerian English."""

    _kind = "dubbing"

    def create(self, *, file: FileInput, target_language: str, source_language: Optional[str] = None,
               voice: Optional[str] = None, rights_confirmed: Optional[bool] = None,
               background: Optional[str] = None, notify: Optional[bool] = None, title: Optional[str] = None) -> Job:
        """Start a dub (up to 10 minutes, one main speaker). ``voice`` is ``clone`` (default, the speaker's own voice,
        needs ``rights_confirmed=True``) or a voice id. Returns the job: use :meth:`wait`, then :meth:`download`."""
        return self._do(S.dubbing_create(file, target_language, source_language, voice, rights_confirmed,
                                         background, notify, title))

    def correct_line(self, job_id: str, index: int, *, text: Optional[str] = None,
                     source_text: Optional[str] = None) -> Any:
        """Change a line: ``text`` (the new language, voiced as written) or ``source_text`` (the corrected original)."""
        return self._do(S.dubbing_line_change(job_id, index, text, source_text))

    def regenerate_line(self, job_id: str, index: int) -> Any:
        return self._do(S.dubbing_line_regenerate(job_id, index))

    def use_take(self, job_id: str, index: int, *, version: int) -> Any:
        return self._do(S.dubbing_line_use(job_id, index, version))


class AsyncDubbingResource(_JobsAsync):
    _kind = "dubbing"

    async def create(self, *, file: FileInput, target_language: str, source_language: Optional[str] = None,
                     voice: Optional[str] = None, rights_confirmed: Optional[bool] = None,
                     background: Optional[str] = None, notify: Optional[bool] = None,
                     title: Optional[str] = None) -> Job:
        return await self._do(S.dubbing_create(file, target_language, source_language, voice, rights_confirmed,
                                               background, notify, title))

    async def correct_line(self, job_id: str, index: int, *, text: Optional[str] = None,
                           source_text: Optional[str] = None) -> Any:
        return await self._do(S.dubbing_line_change(job_id, index, text, source_text))

    async def regenerate_line(self, job_id: str, index: int) -> Any:
        return await self._do(S.dubbing_line_regenerate(job_id, index))

    async def use_take(self, job_id: str, index: int, *, version: int) -> Any:
        return await self._do(S.dubbing_line_use(job_id, index, version))


class VoiceIsolationResource(_JobsSync):
    """Keep only the voice in a recording or video (music, traffic and crowds removed)."""

    _kind = "voice-isolation"

    def create(self, *, file: FileInput, title: Optional[str] = None, notify: Optional[bool] = None) -> Job:
        return self._do(S.isolation_create(file, title, notify))


class AsyncVoiceIsolationResource(_JobsAsync):
    _kind = "voice-isolation"

    async def create(self, *, file: FileInput, title: Optional[str] = None, notify: Optional[bool] = None) -> Job:
        return await self._do(S.isolation_create(file, title, notify))


# --- usage ----------------------------------------------------------------------------------------------


class UsageResource(_Sync):
    def summary(self, *, start: Optional[str] = None, end: Optional[str] = None) -> UsageSummary:
        """Usage totals and breakdowns between ``start`` and ``end`` (``YYYY-MM-DD``, default the last 30 days)."""
        return self._do(S.usage_summary(start, end))


class AsyncUsageResource(_Async):
    async def summary(self, *, start: Optional[str] = None, end: Optional[str] = None) -> UsageSummary:
        return await self._do(S.usage_summary(start, end))
