"""Smoke test against the live API (uses a little of your account). Run: PLOTWEAVER_API_KEY=... python scripts/live_check.py"""

import asyncio
import sys
import time

import plotweaver
from plotweaver import AsyncPlotWeaver, PlotWeaver

c = PlotWeaver()
ok = 0
bad = 0


def check(name, fn):
    global ok, bad
    t = time.time()
    try:
        r = fn()
        ok += 1
        print(f"PASS {name} ({time.time() - t:.1f}s) {r}")
    except Exception as e:
        bad += 1
        print(f"FAIL {name}: {type(e).__name__}: {e}")


check("languages", lambda: f"{len(c.languages.list())} languages, asr={len(c.languages.list(service='asr'))}")
check("voices", lambda: [v.voice_id for v in c.voices.list(language="yo")][:4])
sp = {}


def speak():
    s = c.speech.create(text="Ẹ kú àárọ̀, ẹ káàbọ̀ sí PlotWeaver.", language="yo")
    sp["wav"] = s.data
    return f"{s.duration:.1f}s voice={s.voice} model={s.model}"


check("speech.create", speak)


def stream():
    with c.speech.stream(text="How far, wetin you wan order today?", language="pcm") as st:
        pcm = st.read()
    sp["pcm"] = pcm
    return f"{len(pcm) / 48000:.1f}s model={st.model}"


check("speech.stream", stream)
check(
    "transcriptions.create",
    lambda: (lambda r: f"{r.text!r} {r.languages_detected}")(c.transcriptions.create(file=("a.wav", sp["wav"]))),
)
check(
    "transcriptions.subtitles", lambda: c.transcriptions.subtitles(file=("a.wav", sp["wav"]))[:60].replace("\n", " | ")
)
check(
    "translations.create",
    lambda: c.translations.create(text="Good morning, welcome.", source_language="en", target_language="yo").text,
)
check("usage.summary", lambda: list(c.usage.summary().model_dump().keys())[:5])


def bad_key():
    try:
        PlotWeaver("pw_prod_invalid").voices.list()
        return "no error?"
    except plotweaver.AuthenticationError as e:
        return f"AuthenticationError {e.status_code}"


check("bad key", bad_key)


async def rt():
    async with AsyncPlotWeaver() as ac:
        async with ac.transcriptions.realtime(sample_rate=24000) as conn:

            async def send():
                pcm = sp["pcm"] + b"\x00\x00" * 24000
                for i in range(0, len(pcm), 4800):
                    await conn.send_audio(pcm[i : i + 4800])
                    await asyncio.sleep(0.1)
                await conn.end_utterance()

            task = asyncio.create_task(send())
            seen = []
            async for ev in conn:
                seen.append(ev.event)
                if ev.event == "final":
                    task.cancel()
                    return f"{ev.text!r} {ev.languages} events={seen}"
    return f"no final, events={seen}"


check("transcriptions.realtime", lambda: asyncio.run(rt()))
print(f"\nPython SDK: {ok} passed, {bad} failed")
sys.exit(1 if bad else 0)
