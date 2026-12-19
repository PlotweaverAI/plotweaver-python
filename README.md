# PlotWeaver Python library

<p align="center"><img src="https://raw.githubusercontent.com/PlotweaverAI/plotweaver-python/main/assets/banner.png" alt="PlotWeaver Python library" width="100%"></p>

[![PyPI](https://img.shields.io/pypi/v/plotweaver?style=flat&labelColor=001F22&color=C5FF00)](https://pypi.org/project/plotweaver/)
[![Python](https://img.shields.io/pypi/pyversions/plotweaver?style=flat&labelColor=001F22&color=C5FF00)](https://pypi.org/project/plotweaver/)
[![License](https://img.shields.io/badge/license-Apache%202.0-C5FF00?labelColor=001F22)](https://github.com/PlotweaverAI/plotweaver-python/blob/main/LICENSE)
[![X](https://img.shields.io/badge/X-plotweaverapp-C5FF00?labelColor=001F22)](https://x.com/plotweaverapp)

The official Python library for the [PlotWeaver](https://www.plotweaver.app) API: speech AI for African languages.

Text to speech, voice cloning, speech to text (files and real time), translation and dubbing in Yorùbá, Hausa, Igbo, Nigerian Pidgin, Nigerian English and many more African languages.

Full guide and reference: **[www.plotweaver.app/docs/sdks/python](https://www.plotweaver.app/docs/sdks/python)**

## Install

```bash
pip install plotweaver
```

Python 3.9 or newer.

## Get an API key

Create a key in the [PlotWeaver app](https://app.plotweaver.app) under **API Keys**, then set it in your environment:

```bash
export PLOTWEAVER_API_KEY="pw_prod_..."
```

Keep the key on your server. Never ship it in a mobile app or a browser bundle: call PlotWeaver from your backend instead.

## Models

You rarely need to choose a model: send a language and, if you like, a voice, and the API picks the right one. Pin one with `model` when you need to.

| Model | ID | Best for |
|---|---|---|
| STORM v1.5 | `storm-v1` | Built-in voices for Yorùbá, Hausa, Igbo, Nigerian Pidgin and Nigerian English |
| STORM Gust 1.0 | `storm-gust` | Voice cloning and the fastest streaming in the five Nigerian languages, for voice agents and calls |
| STORM Ensemble 3.0 | `storm-ensemble` | Built-in voices for 57 African languages outside Nigeria |
| STORM v3 | `storm-v3` | 70 African languages, with a preset or cloned voice |
| STORM ASR 2.0 | | Speech to text for the five Nigerian languages and speech that mixes them |
| STORM ASR 3.0 (beta) | | Speech to text for 20 more African languages, such as Swahili, Zulu and Amharic |
| STORM MT 2.0 | | Translation in all 20 directions between `en`, `yo`, `ha`, `ig` and `pcm` |

## Text to speech

```python
from plotweaver import PlotWeaver

client = PlotWeaver()  # reads PLOTWEAVER_API_KEY

speech = client.speech.create(
    text="Ẹ kú àárọ̀, ẹ káàbọ̀ sí PlotWeaver.",
    language="yo",
    voice_id="aderonke",
)
speech.save("welcome.wav")
print(speech.model, speech.voice, speech.duration)
```

`language` is a code (`yo`, `ha`, `ig`, `pcm`, `en`, `sw`, ...) or a name. Leave out `voice_id` for the language's default voice. Numbers, money and dates are written out as words for you (`₦5,000` is read "five thousand naira").

### Streaming

For voice agents and live calls, stream audio as it is generated. The first audio arrives in about 0.1 seconds.

```python
with client.speech.stream(text="How far, wetin you wan order today?", language="pcm") as stream:
    for chunk in stream:          # 24 kHz, 16-bit, mono PCM
        player.write(chunk)
```

`stream.save_wav("out.wav")` saves the whole stream as a playable file. For live calls, send one sentence per request, so an interruption costs only that sentence.

## Voices

```python
for voice in client.voices.list(language="ha"):
    print(voice.voice_id, voice.name, voice.gender, voice.sample_url)
```

Every built-in voice speaks all five Nigerian languages, and native speakers of the language you ask for come first.

### Clone a voice

Only clone a voice with the speaker's permission.

```python
voice = client.voices.clone(
    name="Narrator",
    language="yo",
    file="my_voice.wav",        # 5 to 10 seconds of one person, clear, in a quiet room
    rights_confirmed=True,
)
client.speech.create(text="Mo ti dé.", language="yo", voice_id=voice.voice_id).save("me.wav")
```

## Speech to text

```python
result = client.transcriptions.create(file="call.wav")
print(result.text)
print(result.detected_language, result.languages_detected)   # "yo", ["yo", "en"]
```

You don't need to say the language: STORM ASR hears Yorùbá, Hausa, Igbo, Pidgin, Nigerian English and code-mixed speech. Numbers, amounts and dates come back as digits (`₦20,000`, `250 mg`); pass `format="verbatim"` for every word as said.

Timed pieces and subtitles:

```python
result = client.transcriptions.create(file="interview.mp4", timestamps=True)
for seg in result.segments:
    print(f"{seg.start:6.1f}  {seg.text}  ({seg.language})")

srt = client.transcriptions.subtitles(file="interview.mp4", format="srt")
```

Names, brands and specialist words:

```python
result = client.transcriptions.create(
    file="prescription.wav",
    keyterms=["Coartem", "Lonart|lo nat", "Emzor paracetamol"],
    domain="medical",
)
print(result.text)       # "Tab Coartem 4 tablets BD for 3 days."
print(result.changes)    # every word that was changed, and why
```

### Real time

Stream a caller's audio as they speak. You get `partial` text about every 0.4 seconds and a `final` sentence when they pause.

```python
import asyncio
from plotweaver import AsyncPlotWeaver, RealtimeError

async def main(audio_frames):
    async with AsyncPlotWeaver() as client:
        async with client.transcriptions.realtime(sample_rate=16000) as conn:

            async def send():
                async for frame in audio_frames:      # 20 to 100 ms of 16-bit PCM each
                    await conn.send_audio(frame)
                await conn.end_utterance()

            asyncio.create_task(send())
            try:
                async for event in conn:
                    if event.event == "speech_started":
                        stop_agent_speaking()
                    elif event.event == "final":
                        print(event.text, event.languages)
            except RealtimeError as e:
                if e.reconnectable:
                    ...  # open a new stream and resend the audio after the last final
                raise
```

For phone audio from a telephony provider, use `sample_rate=8000, encoding="mulaw"`.

## Translation

```python
t = client.translations.create(text="How are you doing today?", source_language="en", target_language="ha")
print(t.text)   # "Yaya kake yau?"
```

Any pair of `en`, `yo`, `ha`, `ig` and `pcm`, up to 2,000 characters. Send whole sentences, and have a fluent speaker check important text.

## Dubbing

```python
job = client.dubbing.create(
    file="sermon.mp4",
    target_language="en",
    voice="clone",              # the speaker's own voice
    rights_confirmed=True,      # you have the right to use the speaker's voice
)
job = client.dubbing.wait(job)  # a 10 minute video takes a few minutes
client.dubbing.download(job, "video.mp4", "sermon_en.mp4")
```

Fix a line afterwards with `client.dubbing.correct_line(job.id, 3, text="...")`.

## Tokens for mobile and web apps

Your API key stays on your server. When an app needs to call PlotWeaver directly (record and transcribe on a phone, play speech in a browser), mint a short-lived token on your server and hand it to the app:

```python
token = client.tokens.create(scopes=["speech", "transcription"], ttl_seconds=600)
return {"token": token.token}  # from your own endpoint, to your signed-in user
```

The token works like a key, but only for its scopes, for up to an hour, and is billed to the key that minted it. Revoking the key stops all of its tokens.

## More

| | |
|---|---|
| `client.voice_isolation` | Keep only the voice in a recording or video |
| `client.documents.text(url=...)` | Get the readable text of a web page, PDF or Word file, ready to speak |
| `client.languages.list(service="asr")` | The languages each service supports |
| `client.usage.summary()` | Your usage and cost for a date range |

## Async

Every method has an async twin on `AsyncPlotWeaver`:

```python
from plotweaver import AsyncPlotWeaver

async with AsyncPlotWeaver() as client:
    speech = await client.speech.create(text="Sannu, yaya kake?", language="ha")
```

## Errors

Every API error is a subclass of `plotweaver.APIError`, with `status_code`, `code`, `message` and `request_id`:

```python
import plotweaver

try:
    client.speech.create(text="...", language="yo")
except plotweaver.RateLimitError as e:
    print("Wait", e.retry_after, "seconds")
except plotweaver.PaymentRequiredError:
    print("Choose a plan or top up under Billing")
except plotweaver.APIError as e:
    print(e.status_code, e.code, e.message, e.request_id)
```

| Error | Status |
|---|---|
| `BadRequestError` | 400 |
| `AuthenticationError` | 401 |
| `PaymentRequiredError` | 402 |
| `PermissionDeniedError` | 403 |
| `NotFoundError` | 404 |
| `RequestTooLargeError` | 413 |
| `UnprocessableEntityError` | 422 |
| `RateLimitError` | 429 |
| `InternalServerError` | 5xx |
| `APIConnectionError`, `APITimeoutError` | no answer |

Busy engines (429, 502, 503, 504) and network errors are retried twice with backoff, honouring `Retry-After`. Set `max_retries` and `timeout` (default 120 s) on the client:

```python
client = PlotWeaver(max_retries=4, timeout=60)
```

A 429 because the month's minutes are used up is not retried.

## Links

- [Reference](https://github.com/PlotweaverAI/plotweaver-python/blob/main/reference.md): every method and parameter
- [API documentation](https://github.com/PlotweaverAI/Plotweaver-api-docs)
- [Interactive API reference](https://api.plotweaver.app/docs)
- [Pricing](https://www.plotweaver.app/pricing)
- [PlotWeaver app](https://app.plotweaver.app)

## Contributing

Issues and pull requests are welcome. For anything larger than a small fix, open an issue first so we can agree on the approach. Run the tests before you send a change:

```bash
pip install -e ".[dev]" && pytest
```

## Support

Write to [info@plotweaver.app](mailto:info@plotweaver.app) and include the request id from the error or response you are asking about. Report security issues to the same address.

## License

Apache 2.0
