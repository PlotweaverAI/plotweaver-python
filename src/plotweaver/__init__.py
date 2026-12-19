"""PlotWeaver: speech AI for African languages.

Text to speech, voice cloning, speech to text (real time too), translation and dubbing in Yoruba, Hausa, Igbo,
Nigerian Pidgin, Nigerian English and many more African languages.
"""

from ._client import AsyncPlotWeaver, PlotWeaver
from ._resources import AsyncSpeechStream, SpeechStream
from ._version import __version__
from .errors import (
    APIConnectionError,
    APIError,
    APITimeoutError,
    AuthenticationError,
    BadRequestError,
    InternalServerError,
    NotFoundError,
    PaymentRequiredError,
    PermissionDeniedError,
    PlotWeaverError,
    RateLimitError,
    RealtimeError,
    RequestTooLargeError,
    UnprocessableEntityError,
)
from .realtime import AsyncRealtimeConnection, RealtimeConnection
from .types import (
    ClonedVoice,
    ConsentPrompt,
    DocumentText,
    Job,
    JobFile,
    KeytermFound,
    Language,
    RealtimeEvent,
    Speech,
    Transcription,
    TranscriptionSegment,
    Translation,
    UsageSummary,
    Voice,
    VoiceAudio,
    VoiceSample,
)

__all__ = [
    "PlotWeaver",
    "AsyncPlotWeaver",
    "__version__",
    "SpeechStream",
    "AsyncSpeechStream",
    "RealtimeConnection",
    "AsyncRealtimeConnection",
    "PlotWeaverError",
    "APIError",
    "APIConnectionError",
    "APITimeoutError",
    "AuthenticationError",
    "BadRequestError",
    "InternalServerError",
    "NotFoundError",
    "PaymentRequiredError",
    "PermissionDeniedError",
    "RateLimitError",
    "RealtimeError",
    "RequestTooLargeError",
    "UnprocessableEntityError",
    "ClonedVoice",
    "ConsentPrompt",
    "DocumentText",
    "Job",
    "JobFile",
    "KeytermFound",
    "Language",
    "RealtimeEvent",
    "Speech",
    "Transcription",
    "TranscriptionSegment",
    "Translation",
    "UsageSummary",
    "Voice",
    "VoiceAudio",
    "VoiceSample",
]
