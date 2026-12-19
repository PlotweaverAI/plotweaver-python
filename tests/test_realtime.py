from __future__ import annotations

import asyncio
import json
import threading
from typing import Any, List

import pytest
from websockets.asyncio.server import serve

import plotweaver
from plotweaver import AsyncPlotWeaver, PlotWeaver


async def _start(handler: Any) -> Any:
    server = await serve(handler, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    return server, f"http://127.0.0.1:{port}/v1"


def _good_handler(seen: List[Any]) -> Any:
    async def handler(ws: Any) -> None:
        seen.append({"path": ws.request.path, "key": ws.request.headers.get("X-API-Key")})
        await ws.send(json.dumps({"event": "speech_started", "utterance_id": 1, "start_s": 0.1}))
        got = 0
        async for msg in ws:
            if isinstance(msg, bytes):
                got += len(msg)
                continue
            m = json.loads(msg)
            seen.append(m)
            if m["event"] == "configure":
                await ws.send(json.dumps({"event": "configured", "keyterms": len(m.get("keyterms", []))}))
            if m["event"] == "end":
                await ws.send(json.dumps({"event": "heartbeat"}))
                await ws.send(json.dumps({"event": "partial", "text": "Ẹ kú", "utterance_id": 1}))
                await ws.send(json.dumps({"event": "final", "text": "Ẹ kú àárọ̀ everyone", "utterance_id": 1,
                                          "language": "yo", "languages": ["yo", "en"]}))
                await ws.send(json.dumps({"event": "closed", "reason": "done", "audio_seconds": got / 32000}))
                await ws.close()
                return
    return handler


async def test_async_realtime_events() -> None:
    seen: List[Any] = []
    server, base = await _start(_good_handler(seen))
    async with server:
        async with AsyncPlotWeaver("k1", base_url=base) as c:
            async with c.transcriptions.realtime(sample_rate=8000, encoding="mulaw", keyterms=["Coartem"]) as conn:
                await conn.send_audio(b"\x00" * 32000)
                await conn.end_utterance()
                events = [e async for e in conn]
    assert seen[0]["key"] == "k1" and "sample_rate=8000" in seen[0]["path"] and "encoding=mulaw" in seen[0]["path"]
    assert {"event": "configure", "keyterms": ["Coartem"]} in seen
    kinds = [e.event for e in events]
    assert kinds == ["speech_started", "configured", "partial", "final", "closed"]
    assert conn.finals[0].languages == ["yo", "en"] and conn.audio_seconds == 1.0


async def test_async_realtime_error_then_closed() -> None:
    async def handler(ws: Any) -> None:
        await ws.send(json.dumps({"event": "error", "status": 502, "detail": "speech to text dropped"}))
        await ws.send(json.dumps({"event": "closed", "reason": "error", "audio_seconds": 3.0}))
        await ws.close(code=4502)

    server, base = await _start(handler)
    async with server:
        async with AsyncPlotWeaver("k", base_url=base) as c:
            async with c.transcriptions.realtime() as conn:
                with pytest.raises(plotweaver.RealtimeError) as e:
                    async for _ in conn:
                        pass
    assert e.value.status == 502 and e.value.reconnectable


async def test_async_realtime_refused_by_close_code() -> None:
    async def handler(ws: Any) -> None:
        await ws.close(code=4401, reason="Missing or invalid API key")

    server, base = await _start(handler)
    async with server:
        async with AsyncPlotWeaver("bad", base_url=base) as c:
            async with c.transcriptions.realtime() as conn:
                with pytest.raises(plotweaver.RealtimeError) as e:
                    async for _ in conn:
                        pass
    assert e.value.status == 401 and not e.value.reconnectable


def test_sync_realtime() -> None:
    seen: List[Any] = []
    ready = threading.Event()
    box: dict = {}

    def run() -> None:
        async def main() -> None:
            server, base = await _start(_good_handler(seen))
            box["base"], box["loop"] = base, asyncio.get_running_loop()
            box["stop"] = asyncio.Event()
            ready.set()
            async with server:
                await box["stop"].wait()
        asyncio.run(main())

    t = threading.Thread(target=run, daemon=True)
    t.start()
    ready.wait(5)
    c = PlotWeaver("k2", base_url=box["base"])
    with c.transcriptions.realtime() as conn:
        conn.send_audio(b"\x00" * 16000)
        conn.end_utterance()
        texts = [e.text for e in conn if e.event == "final"]
    box["loop"].call_soon_threadsafe(box["stop"].set)
    assert texts == ["Ẹ kú àárọ̀ everyone"] and conn.audio_seconds == 0.5


def test_bad_encoding() -> None:
    with pytest.raises(plotweaver.PlotWeaverError):
        PlotWeaver("k").transcriptions.realtime(encoding="opus")
