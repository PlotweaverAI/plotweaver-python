from __future__ import annotations

import io
import json
import struct
import wave
from typing import Callable, List

import httpx
import pytest

import plotweaver
from plotweaver import AsyncPlotWeaver, PlotWeaver
from plotweaver.types import Job

BASE = "https://api.test/v1"


def wav_bytes(seconds: float = 0.5, rate: int = 24000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x00\x00" * int(seconds * rate))
    return buf.getvalue()


def client(handler: Callable[[httpx.Request], httpx.Response], **kw: object) -> PlotWeaver:
    http = httpx.Client(transport=httpx.MockTransport(handler))
    return PlotWeaver("pw_test_key", base_url=BASE, http_client=http, **kw)  # type: ignore[arg-type]


def form_fields(req: httpx.Request) -> dict:
    """Parse a multipart body into {name: value-or-filename}."""
    ctype = req.headers["content-type"]
    boundary = ctype.split("boundary=")[1].encode()
    out = {}
    for part in req.content.split(b"--" + boundary):
        if b"Content-Disposition" not in part:
            continue
        head, _, body = part.partition(b"\r\n\r\n")
        body = body.rstrip(b"\r\n")
        h = head.decode()
        name = h.split('name="')[1].split('"')[0]
        if 'filename="' in h:
            out[name] = ("file", h.split('filename="')[1].split('"')[0], body)
        else:
            out[name] = body.decode()
    return out


def test_key_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PLOTWEAVER_API_KEY", raising=False)
    with pytest.raises(plotweaver.PlotWeaverError, match="No API key"):
        PlotWeaver()
    monkeypatch.setenv("PLOTWEAVER_API_KEY", "pw_env")
    assert PlotWeaver()._t.api_key == "pw_env"


def test_speech_create_sends_body_and_reads_headers() -> None:
    seen: List[httpx.Request] = []

    def h(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return httpx.Response(200, content=wav_bytes(), headers={
            "content-type": "audio/wav", "x-model": "storm-v1", "x-voice": "aderonke", "x-language": "yo",
            "x-characters": "12", "x-request-id": "req1", "x-cross-lingual": "false"})

    s = client(h).speech.create(text="Ẹ kú àárọ̀", language="yo", voice_id="aderonke")
    req = seen[0]
    assert req.url == f"{BASE}/speech"
    assert req.headers["x-api-key"] == "pw_test_key"
    assert req.headers["user-agent"].startswith("plotweaver-python/")
    assert json.loads(req.content) == {"text": "Ẹ kú àárọ̀", "language": "yo", "voice_id": "aderonke"}
    assert (s.model, s.voice, s.language, s.characters, s.request_id) == ("storm-v1", "aderonke", "yo", 12, "req1")
    assert s.duration == pytest.approx(0.5)


def test_speech_options_only_sent_when_set() -> None:
    bodies = []

    def h(req: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(req.content))
        return httpx.Response(200, content=wav_bytes())

    c = client(h)
    c.speech.create(text="x", language="ha", mode="speed", fast=True, normalize=False, model="storm-gust")
    assert bodies[0] == {"text": "x", "language": "ha", "mode": "speed", "fast": True, "normalize": False,
                         "model": "storm-gust"}


def test_error_mapping_with_code_and_request_id() -> None:
    def h(req: httpx.Request) -> httpx.Response:
        return httpx.Response(402, json={"detail": {"code": "billing_setup_required", "message": "Choose a plan"}},
                              headers={"x-request-id": "r9"})

    with pytest.raises(plotweaver.PaymentRequiredError) as e:
        client(h).translations.create(text="Hi", source_language="en", target_language="yo")
    assert e.value.status_code == 402 and e.value.code == "billing_setup_required" and e.value.request_id == "r9"
    assert "Choose a plan" in str(e.value)


def test_validation_error_message() -> None:
    def h(req: httpx.Request) -> httpx.Response:
        return httpx.Response(422, json={"detail": [{"loc": ["body", "text"], "msg": "too long"}]})

    with pytest.raises(plotweaver.UnprocessableEntityError, match="text: too long"):
        client(h).translations.create(text="x" * 10, source_language="en", target_language="yo")


def test_retries_busy_then_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("time.sleep", lambda s: None)
    calls = []

    def h(req: httpx.Request) -> httpx.Response:
        calls.append(1)
        if len(calls) < 3:
            return httpx.Response(503, json={"detail": "busy"}, headers={"retry-after": "1"})
        return httpx.Response(200, json={"source_language": "en", "target_language": "ha",
                                         "translated_text": "Sannu", "request_id": "x"})

    t = client(h).translations.create(text="Hello", source_language="en", target_language="ha")
    assert t.text == "Sannu" and len(calls) == 3


def test_no_retry_when_minutes_used_up(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("time.sleep", lambda s: None)
    calls = []

    def h(req: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(429, json={"detail": {"code": "usage_limit_reached", "message": "used up"}})

    with pytest.raises(plotweaver.RateLimitError) as e:
        client(h).speech.create(text="x", language="yo")
    assert e.value.code == "usage_limit_reached" and len(calls) == 1


def test_rate_limit_retry_after_is_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    waits = []
    monkeypatch.setattr("time.sleep", lambda s: waits.append(s))

    def h(req: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"detail": {"code": "rate_limit_exceeded", "message": "slow down"}},
                              headers={"retry-after": "7"})

    with pytest.raises(plotweaver.RateLimitError) as e:
        client(h, max_retries=1).speech.create(text="x", language="yo")
    assert e.value.retry_after == 7.0 and waits == [7.0]


def test_transcription_form_and_file_inputs(tmp_path) -> None:  # type: ignore[no-untyped-def]
    seen = []

    def h(req: httpx.Request) -> httpx.Response:
        seen.append(form_fields(req))
        return httpx.Response(200, json={"request_id": "a", "text": "Ẹ kú àárọ̀", "detected_language": "yo",
                                         "languages_detected": ["yo", "en"],
                                         "segments": [{"start": 0, "end": 1.2, "text": "Ẹ kú àárọ̀", "language": "yo",
                                                       "languages": ["yo"]}]})

    c = client(h)
    p = tmp_path / "call.wav"
    p.write_bytes(wav_bytes())
    r = c.transcriptions.create(file=p, timestamps=True, keyterms=["Coartem", "Lonart|lo nat"], domain="medical")
    f = seen[0]
    assert f["file"][1] == "call.wav" and f["timestamps"] == "segment" and f["domain"] == "medical"
    assert json.loads(f["keyterms"]) == ["Coartem", "Lonart|lo nat"]
    assert r.languages_detected == ["yo", "en"] and r.segments and r.segments[0].end == 1.2
    with open(p, "rb") as fh:
        c.transcriptions.create(file=fh)
    assert seen[1]["file"][1] == "call.wav"
    c.transcriptions.create(file=wav_bytes())
    assert seen[2]["file"][1] == "audio"
    c.transcriptions.create(file=("clip.mp3", b"abc"))
    assert seen[3]["file"][1] == "clip.mp3"
    with pytest.raises(plotweaver.PlotWeaverError, match="keyterms must be a list"):
        c.transcriptions.create(file=b"x", keyterms="Coartem")  # type: ignore[arg-type]


def test_retry_resends_whole_file(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr("time.sleep", lambda s: None)
    sizes = []

    def h(req: httpx.Request) -> httpx.Response:
        sizes.append(len(form_fields(req)["file"][2]))
        if len(sizes) == 1:
            return httpx.Response(502, json={"detail": "engine"})
        return httpx.Response(200, json={"text": "ok"})

    p = tmp_path / "a.wav"
    p.write_bytes(wav_bytes())
    with open(p, "rb") as fh:
        client(h).transcriptions.create(file=fh)
    assert sizes[0] == sizes[1] > 0


def test_speech_stream_chunks_and_wav(tmp_path) -> None:  # type: ignore[no-untyped-def]
    pcm = struct.pack("<4800h", *([1000] * 4800))

    def h(req: httpx.Request) -> httpx.Response:
        assert req.url.path == "/v1/speech/stream"
        return httpx.Response(200, content=pcm, headers={"x-model": "storm-gust", "x-voice": "tola"})

    c = client(h)
    with c.speech.stream(text="Bawo ni", language="yo") as s:
        got = b"".join(s)
        assert s.model == "storm-gust" and s.voice == "tola"
    assert got == pcm
    out = tmp_path / "s.wav"
    c.speech.stream(text="Bawo ni", language="yo").save_wav(out)
    with wave.open(str(out)) as w:
        assert w.getframerate() == 24000 and w.getnframes() == 4800


def test_speech_stream_error_before_audio() -> None:
    def h(req: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"detail": "Streaming is for the five Nigerian languages"})

    with pytest.raises(plotweaver.BadRequestError, match="five Nigerian"):
        with client(h).speech.stream(text="Habari", language="sw") as s:
            s.read()


def test_lists_and_models_keep_new_fields() -> None:
    def h(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/v1/voices":
            assert req.url.params["language"] == "ig"
            return httpx.Response(200, json=[{"voice_id": "chinwe", "name": "Chinwe", "type": "builtin",
                                              "model": "storm-v1", "languages": ["ig"], "brand_new_field": 1}])
        return httpx.Response(200, json=[{"code": "yo", "name": "Yoruba", "services": ["tts"]}])

    c = client(h)
    v = c.voices.list(language="ig")[0]
    assert v.voice_id == "chinwe" and v.model_extra == {"brand_new_field": 1}
    assert c.languages.list()[0].code == "yo"


def test_dubbing_requires_rights_for_own_voice() -> None:
    c = client(lambda r: httpx.Response(202, json={"id": "j", "status": "queued"}))
    with pytest.raises(plotweaver.PlotWeaverError, match="rights_confirmed"):
        c.dubbing.create(file=b"x", target_language="yo")
    job = c.dubbing.create(file=b"x", target_language="yo", rights_confirmed=True)
    assert job.status == "queued" and not job.finished


def test_download_never_sends_key_to_storage(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    api_hits = []

    def h(req: httpx.Request) -> httpx.Response:
        api_hits.append(req)
        return httpx.Response(200, content=b"video")

    c = client(h)
    job = Job.model_validate({"id": "j", "status": "done", "files": {
        "video.mp4": {"url": "/v1/dubbing/j/files/video.mp4?sig=1"},
        "audio.mp3": {"url": "https://storage.example.com/a.mp3?X-Amz-Signature=1"}}})
    c.dubbing.download(job, "video.mp4", tmp_path / "v.mp4")
    assert str(api_hits[0].url) == "https://api.test/v1/dubbing/j/files/video.mp4?sig=1"

    storage = []

    def fake_stream(method: str, url: str, **kw: object):  # type: ignore[no-untyped-def]
        storage.append((url, kw.get("headers")))
        return httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, content=b"aud"))).stream(method, url)

    monkeypatch.setattr(httpx, "stream", fake_stream)
    c.dubbing.download(job, "audio.mp3", tmp_path / "a.mp3")
    assert storage[0][0].startswith("https://storage.example.com/") and storage[0][1] is None
    assert len(api_hits) == 1 and (tmp_path / "a.mp3").read_bytes() == b"aud"
    with pytest.raises(plotweaver.PlotWeaverError, match="no file 'x.srt'"):
        c.dubbing.download(job, "x.srt", tmp_path / "x")


def test_documents_needs_one_source() -> None:
    c = client(lambda r: httpx.Response(200, json={"text": "t", "characters": 1, "words": 1, "source": "url"}))
    with pytest.raises(plotweaver.PlotWeaverError):
        c.documents.text()
    assert c.documents.text(url="https://example.com").source == "url"


async def test_async_client() -> None:
    def h(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"text": "How far", "detected_language": "pcm", "languages_detected": ["pcm"]})

    http = httpx.AsyncClient(transport=httpx.MockTransport(h))
    async with AsyncPlotWeaver("k", base_url=BASE, http_client=http) as c:
        r = await c.transcriptions.create(file=b"abc")
    assert r.detected_language == "pcm"


def test_tokens_create() -> None:
    def handler(r: httpx.Request) -> httpx.Response:
        assert r.url.path.endswith("/tokens")
        assert r.headers["X-API-Key"] == "pw_test_key"
        assert json.loads(r.content) == {"scopes": ["speech"], "ttl_seconds": 600}
        return httpx.Response(201, json={"token": "pw_tmp_a.b", "expires_at": "2026-12-19T10:00:00Z",
                                         "expires_in": 600, "scopes": ["speech"]})

    t = client(handler).tokens.create(scopes=["speech"], ttl_seconds=600)
    assert t.token == "pw_tmp_a.b" and t.scopes == ["speech"]
