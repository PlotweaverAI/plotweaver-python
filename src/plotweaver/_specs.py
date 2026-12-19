"""Request builders shared by the sync and async resources.

Each builder returns a :class:`Call`: the HTTP request to make and how to read the answer.
The sync and async resources only differ in how they send it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Generic, List, Optional, Sequence, Type, TypeVar

import httpx

from ._core import FileInput, clean, file_part, form_value
from .errors import PlotWeaverError
from .types import (
    ClientToken,
    ClonedVoice,
    ConsentPrompt,
    DocumentText,
    Job,
    Keyterm,
    Language,
    Speech,
    Transcription,
    Translation,
    UsageSummary,
    Voice,
    VoiceAudio,
)

T = TypeVar("T")
M = TypeVar("M", bound="Any")


@dataclass
class Call(Generic[T]):
    method: str
    path: str
    parse: Callable[[httpx.Response], T]
    json_body: Any = None
    params: Dict[str, Any] = field(default_factory=dict)
    data: Optional[Dict[str, str]] = None
    files: Optional[Dict[str, Any]] = None
    timeout: Optional[float] = None


def _form(**fields: Any) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for k, v in fields.items():
        s = form_value(v)
        if s is not None:
            out[k] = s
    return out


def _one(model: Type[M]) -> Callable[[httpx.Response], M]:
    return lambda r: model.model_validate(r.json())


def _many(model: Type[M]) -> Callable[[httpx.Response], List[M]]:
    return lambda r: [model.model_validate(x) for x in r.json()]


def _none(_: httpx.Response) -> None:
    return None


def _jobs(r: httpx.Response) -> List[Job]:
    body = r.json()
    items = body.get("items") or body.get("jobs") or body.get("dubs") or [] if isinstance(body, dict) else body
    return [Job.model_validate(x) for x in items]


# --- speech ---------------------------------------------------------------------------------------------


def speech_body(text: str, language: str, voice_id: Optional[str], model: Optional[str], mode: Optional[str],
                fast: bool, normalize: bool) -> Dict[str, Any]:
    return clean({"text": text, "language": language, "voice_id": voice_id, "model": model, "mode": mode,
                  "fast": fast or None, "normalize": None if normalize else False})


def speech_create(text: str, language: str, voice_id: Optional[str], model: Optional[str], mode: Optional[str],
                  fast: bool, normalize: bool) -> Call[Speech]:
    return Call("POST", "/speech", lambda r: Speech(r.content, r.headers),
                json_body=speech_body(text, language, voice_id, model, mode, fast, normalize))


def speech_clone(text: str, language: str, reference_audio: FileInput, reference_text: Optional[str],
                 model: Optional[str], fast: bool, normalize: bool) -> Call[Speech]:
    return Call("POST", "/speech/clone", lambda r: Speech(r.content, r.headers),
                data=_form(text=text, language=language, reference_text=reference_text, model=model,
                           fast=fast or None, normalize=None if normalize else False),
                files={"reference_audio": file_part(reference_audio, "reference.wav")})


# --- transcription --------------------------------------------------------------------------------------


def _keyterms(keyterms: Optional[Sequence[Keyterm]]) -> Optional[List[Keyterm]]:
    if keyterms is None:
        return None
    if isinstance(keyterms, str):
        raise PlotWeaverError("keyterms must be a list, for example ['Coartem', 'Lonart|lo nat']")
    return list(keyterms)


def transcription_create(file: FileInput, language: Optional[str], timestamps: bool,
                         keyterms: Optional[Sequence[Keyterm]], domain: Optional[str], format: Optional[str]) -> Call[Transcription]:
    return Call("POST", "/transcriptions", _one(Transcription),
                data=_form(language=language, timestamps="segment" if timestamps else None,
                           keyterms=_keyterms(keyterms), domain=domain, format=format),
                files={"file": file_part(file)})


def transcription_subtitles(file: FileInput, format: str, language: Optional[str],
                            keyterms: Optional[Sequence[Keyterm]], domain: Optional[str]) -> Call[str]:
    if format not in ("srt", "vtt"):
        raise PlotWeaverError("format must be 'srt' or 'vtt'")
    return Call("POST", "/transcriptions", lambda r: r.text,
                data=_form(language=language, timestamps="segment", response_format=format,
                           keyterms=_keyterms(keyterms), domain=domain),
                files={"file": file_part(file)}, timeout=1800.0)


# --- translation ----------------------------------------------------------------------------------------


def translation_create(text: str, source_language: str, target_language: str) -> Call[Translation]:
    return Call("POST", "/translations", _one(Translation),
                json_body={"text": text, "source_language": source_language, "target_language": target_language})


# --- client tokens --------------------------------------------------------------------------------------


def token_create(scopes: Optional[List[str]], ttl_seconds: Optional[int]) -> Call[ClientToken]:
    return Call("POST", "/tokens", _one(ClientToken), json_body=clean({"scopes": scopes, "ttl_seconds": ttl_seconds}))


# --- voices ---------------------------------------------------------------------------------------------


def voices_list(language: Optional[str], type: Optional[str]) -> Call[List[Voice]]:
    return Call("GET", "/voices", _many(Voice), params={"language": language, "type": type})


def voices_get(voice_id: str) -> Call[Voice]:
    return Call("GET", f"/voices/{voice_id}", _one(Voice))


def voices_clone(name: str, language: str, file: FileInput, reference_text: Optional[str],
                 description: Optional[str], consent_prompt_id: Optional[str], rights_confirmed: bool) -> Call[ClonedVoice]:
    return Call("POST", "/voices", _one(ClonedVoice),
                data=_form(name=name, language=language, reference_text=reference_text, description=description,
                           consent_prompt_id=consent_prompt_id, rights_confirmed=rights_confirmed or None),
                files={"file": file_part(file, "voice.wav")})


def voices_update(voice_id: str, name: Optional[str], description: Optional[str]) -> Call[ClonedVoice]:
    return Call("PATCH", f"/voices/{voice_id}", _one(ClonedVoice),
                json_body=clean({"name": name, "description": description}))


def voices_delete(voice_id: str) -> Call[None]:
    return Call("DELETE", f"/voices/{voice_id}", _none)


def voices_consent(language: str) -> Call[ConsentPrompt]:
    return Call("GET", "/voices/consent", _one(ConsentPrompt), params={"language": language})


def voices_audio(voice_id: str) -> Call[VoiceAudio]:
    return Call("GET", f"/voices/{voice_id}/audio", _one(VoiceAudio))


# --- languages ------------------------------------------------------------------------------------------


def languages_list(service: Optional[str]) -> Call[List[Language]]:
    return Call("GET", "/languages", _many(Language), params={"service": service})


def languages_get(code: str) -> Call[Language]:
    return Call("GET", f"/languages/{code}", _one(Language))


# --- documents ------------------------------------------------------------------------------------------


def documents_text(file: Optional[FileInput], url: Optional[str]) -> Call[DocumentText]:
    if (file is None) == (url is None):
        raise PlotWeaverError("Send either file or url, not both")
    return Call("POST", "/documents/text", _one(DocumentText),
                data=_form(url=url), files={"file": file_part(file, "document")} if file is not None else None)


# --- jobs: dubbing and voice isolation ------------------------------------------------------------------


def dubbing_create(file: FileInput, target_language: str, source_language: Optional[str], voice: Optional[str],
                   rights_confirmed: Optional[bool], background: Optional[str], notify: Optional[bool],
                   title: Optional[str]) -> Call[Job]:
    if (voice in (None, "clone")) and not rights_confirmed:
        raise PlotWeaverError(
            "Dubbing in the speaker's own voice needs rights_confirmed=True: you confirm you have the right "
            "to use the speaker's voice (Voice Cloning Policy). Or pass voice='<voice id>' to use one of ours."
        )
    return Call("POST", "/dubbing", _one(Job),
                data=_form(target_language=target_language, source_language=source_language, voice=voice,
                           rights_confirmed=rights_confirmed, background=background, notify=notify, title=title),
                files={"file": file_part(file, "media")}, timeout=900.0)


def isolation_create(file: FileInput, title: Optional[str], notify: Optional[bool]) -> Call[Job]:
    return Call("POST", "/voice-isolation", _one(Job), data=_form(title=title, notify=notify),
                files={"file": file_part(file, "media")}, timeout=900.0)


def job_get(kind: str, job_id: str) -> Call[Job]:
    return Call("GET", f"/{kind}/{job_id}", _one(Job))


def job_list(kind: str) -> Call[List[Job]]:
    return Call("GET", f"/{kind}", _jobs)


def job_delete(kind: str, job_id: str) -> Call[None]:
    return Call("DELETE", f"/{kind}/{job_id}", _none)


def dubbing_line_change(job_id: str, index: int, text: Optional[str], source_text: Optional[str]) -> Call[Any]:
    if (text is None) == (source_text is None):
        raise PlotWeaverError("Send either text (the line in the new language) or source_text (the corrected original)")
    return Call("PATCH", f"/dubbing/{job_id}/lines/{index}", lambda r: r.json(),
                json_body=clean({"text": text, "source_text": source_text}))


def dubbing_line_regenerate(job_id: str, index: int) -> Call[Any]:
    return Call("POST", f"/dubbing/{job_id}/lines/{index}/regenerate", lambda r: r.json())


def dubbing_line_use(job_id: str, index: int, version: int) -> Call[Any]:
    return Call("POST", f"/dubbing/{job_id}/lines/{index}/use", lambda r: r.json(), json_body={"version": version})


def file_url(base_url: str, job: Job, name: str) -> str:
    """An absolute link for one of a finished job's files."""
    files = job.files or {}
    if name not in files:
        have = ", ".join(sorted(files)) or "none yet"
        raise PlotWeaverError(f"Job {job.id} has no file {name!r} (files: {have})")
    f = files[name]
    link = f.download_url or f.url
    if link.startswith("/"):
        u = httpx.URL(base_url)
        link = f"{u.scheme}://{u.netloc.decode()}{link}"
    return link


def same_host(url: str, base_url: str) -> bool:
    return httpx.URL(url).host == httpx.URL(base_url).host


# --- usage ----------------------------------------------------------------------------------------------


def usage_summary(start: Optional[str], end: Optional[str]) -> Call[UsageSummary]:
    return Call("GET", "/usage/summary", _one(UsageSummary), params={"start": start, "end": end})
