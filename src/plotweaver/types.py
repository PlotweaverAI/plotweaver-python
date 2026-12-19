"""Typed results returned by the client.

Every model keeps fields the API adds later (``extra="allow"``), so a newer API never
breaks an older version of this library.
"""

from __future__ import annotations

import io
import os
import wave
from typing import Any, Dict, List, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict

__all__ = [
    "Language",
    "Voice",
    "VoiceSample",
    "ClonedVoice",
    "VoiceAudio",
    "ConsentPrompt",
    "Speech",
    "Transcription",
    "TranscriptionSegment",
    "KeytermFound",
    "Translation",
    "DocumentText",
    "Job",
    "JobFile",
    "UsageSummary",
    "RealtimeEvent",
    "Keyterm",
    "SpeechModel",
    "SpeechMode",
]

SpeechModel = Literal["storm-v1", "storm-gust", "storm-v3", "storm-ensemble"]
SpeechMode = Literal["quality", "speed"]
Keyterm = Union[str, Dict[str, Any]]
"""A term to listen for: ``"Coartem"``, ``"Lonart|lo nat"`` or ``{"term": "Lonart", "sounds_like": ["lo nat"]}``."""


class _Model(BaseModel):
    model_config = ConfigDict(extra="allow", populate_by_name=True)


class Language(_Model):
    code: str
    name: str
    services: List[str] = []
    tts_models: List[str] = []
    default_tts_model: Optional[str] = None
    default_voice_id: Optional[str] = None


class VoiceSample(_Model):
    language: str
    url: str
    version: Optional[str] = None


class Voice(_Model):
    voice_id: str
    name: str
    type: str
    model: str
    gender: Optional[str] = None
    native_languages: List[str] = []
    languages: List[str] = []
    is_native: Optional[bool] = None
    cross_lingual: Optional[bool] = None
    recommended: Optional[bool] = None
    sample_url: Optional[str] = None
    samples: List[VoiceSample] = []
    description: Optional[str] = None
    consent_verified: Optional[bool] = None
    date_created: Optional[str] = None


class ClonedVoice(_Model):
    id: str
    name: str
    description: Optional[str] = None
    language: str
    model: str
    reference_text: Optional[str] = None
    size_bytes: Optional[int] = None
    consent_verified: bool = False
    rights_confirmed: bool = False
    date_created: Optional[str] = None

    @property
    def voice_id(self) -> str:
        """The id to pass as ``voice_id`` when generating speech."""
        return self.id


class VoiceAudio(_Model):
    url: str
    expires_in: int


class ConsentPrompt(_Model):
    prompt_id: str
    language: str
    text: str
    expires_in: int


class Speech:
    """Generated speech: WAV bytes plus what the API reported about them."""

    def __init__(self, data: bytes, headers: Any) -> None:
        self.data = data
        self.request_id: Optional[str] = headers.get("x-request-id")
        self.model: Optional[str] = headers.get("x-model")
        self.voice: Optional[str] = headers.get("x-voice")
        self.language: Optional[str] = headers.get("x-language")
        chars = headers.get("x-characters")
        self.characters: Optional[int] = int(chars) if chars and chars.isdigit() else None
        self.cross_lingual: bool = (headers.get("x-cross-lingual") or "").lower() == "true"
        self.overflow: bool = (headers.get("x-overflow") or "").lower() == "true"
        self.content_type: str = headers.get("content-type", "audio/wav")

    @property
    def duration(self) -> Optional[float]:
        """Length in seconds, read from the WAV header."""
        try:
            with wave.open(io.BytesIO(self.data)) as w:
                return float(w.getnframes()) / float(w.getframerate())
        except (wave.Error, EOFError):
            return None

    def save(self, path: Union[str, os.PathLike[str]]) -> None:
        """Write the audio to a file (it is WAV)."""
        with open(path, "wb") as f:
            f.write(self.data)

    def __bytes__(self) -> bytes:
        return self.data

    def __len__(self) -> int:
        return len(self.data)

    def __repr__(self) -> str:
        return f"Speech(bytes={len(self.data)}, model={self.model!r}, voice={self.voice!r}, language={self.language!r})"


class KeytermFound(_Model):
    term: str
    start_s: float
    end_s: float
    confidence: float
    source: str


class TranscriptionSegment(_Model):
    start: float
    end: float
    text: str
    language: Optional[str] = None
    languages: List[str] = []
    raw_text: Optional[str] = None


class Transcription(_Model):
    request_id: Optional[str] = None
    language: Optional[str] = None
    detected_language: Optional[str] = None
    languages_detected: List[str] = []
    text: str
    audio_duration_s: Optional[float] = None
    model: Optional[str] = None
    segments: Optional[List[TranscriptionSegment]] = None
    raw_text: Optional[str] = None
    keyterms_found: Optional[List[KeytermFound]] = None
    changes: Optional[List[Dict[str, Any]]] = None


class Translation(_Model):
    request_id: Optional[str] = None
    source_language: str
    target_language: str
    translated_text: str
    model: Optional[str] = None

    @property
    def text(self) -> str:
        return self.translated_text


class DocumentText(_Model):
    title: Optional[str] = None
    text: str
    characters: int
    words: int
    source: str
    pages: Optional[int] = None
    truncated: bool = False
    warning: Optional[str] = None


class JobFile(_Model):
    url: str
    download_url: Optional[str] = None


class Job(_Model):
    """A background job: a dub or a voice isolation. Poll until ``status`` is ``done`` or ``failed``."""

    id: str
    status: str
    error: Optional[str] = None
    files: Optional[Dict[str, JobFile]] = None
    lines: Optional[List[Dict[str, Any]]] = None

    @property
    def done(self) -> bool:
        return self.status == "done"

    @property
    def failed(self) -> bool:
        return self.status == "failed"

    @property
    def finished(self) -> bool:
        return self.status in ("done", "failed")


class UsageSummary(_Model):
    """Totals and breakdowns (``by_product``, ``by_language``, ``by_day``, ``by_key``...) for a date range."""


class RealtimeEvent(_Model):
    """One message from the real-time stream.

    ``event`` is ``speech_started``, ``partial``, ``final``, ``configured``, ``heartbeat``, ``error`` or ``closed``.
    """

    event: str
    text: Optional[str] = None
    utterance_id: Optional[int] = None
    start_s: Optional[float] = None
    end_s: Optional[float] = None
    language: Optional[str] = None
    languages: Optional[List[str]] = None
    raw_text: Optional[str] = None
    keyterms_found: Optional[List[KeytermFound]] = None
    changes: Optional[List[Dict[str, Any]]] = None
    status: Optional[int] = None
    detail: Optional[str] = None
    retry_after_s: Optional[float] = None
    reason: Optional[str] = None
    audio_seconds: Optional[float] = None

    @property
    def is_final(self) -> bool:
        return self.event == "final"


class ClientToken(_Model):
    """A short-lived token for a mobile or web app (``client.tokens.create()``)."""

    token: str
    expires_at: str
    expires_in: int
    scopes: List[str] = []
