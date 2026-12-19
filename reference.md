# Reference

Every method of the PlotWeaver Python library. `AsyncPlotWeaver` has the same methods; call them with `await`.

File arguments (`file`, `reference_audio`) take a path, bytes, an open file, or a `(name, bytes)` tuple.

## Client

```python
from plotweaver import PlotWeaver

client = PlotWeaver(api_key=None, base_url=None, timeout=120.0, max_retries=2, http_client=None, default_headers=None)
```

| Parameter | Default | |
|---|---|---|
| `api_key` | `PLOTWEAVER_API_KEY` | Your `pw_prod_...` key. Keep it on your server. |
| `base_url` | `https://api.plotweaver.app/v1` | Or `PLOTWEAVER_BASE_URL`. |
| `timeout` | `120.0` | Seconds per request. |
| `max_retries` | `2` | Retries for busy engines (429, 502, 503, 504) and network errors. |
| `http_client` | | Your own `httpx.Client` (proxies, custom transports). |
| `default_headers` | | Extra headers on every request. |

Use the client as a context manager, or call `client.close()` when done.

## Speech

### `client.speech.create(...) -> Speech`

Generate speech as a WAV file.

| Parameter | Type | |
|---|---|---|
| `text` | `str` | Required. |
| `language` | `str` | Required. A code (`yo`, `ha`, `ig`, `pcm`, `en`, `sw`...) or a name. |
| `voice_id` | `str` | A built-in voice (`aderonke`, `maryam`, `chinwe`...) or one of your cloned voices. Omitted: the language's default voice. |
| `model` | `str` | `storm-v1`, `storm-gust`, `storm-v3` or `storm-ensemble`. Normally the API picks. |
| `mode` | `str` | `quality` or `speed`. |
| `fast` | `bool` | Skip quality retries for lower latency. Default `False`. |
| `normalize` | `bool` | Write numbers, money and dates as words first. Default `True`. |

`Speech` has `data` (WAV bytes), `duration`, `model`, `voice`, `language`, `characters`, `cross_lingual`, `overflow`, `request_id` and `save(path)`.

### `client.speech.stream(...) -> SpeechStream`

The same parameters as `create`, plus `chunk_size` (bytes, default 4800). Streams 24 kHz 16-bit mono PCM as it is generated, for the Nigerian languages. Use it as a context manager and iterate over the chunks, or call `read()` or `save_wav(path)`.

### `client.speech.clone(...) -> Speech`

Speak in a voice cloned from a short clip, for this one request only.

| Parameter | Type | |
|---|---|---|
| `text` | `str` | Required. |
| `language` | `str` | Required. |
| `reference_audio` | file | Required. 4 to 10 seconds of the voice. Only with the speaker's permission. |
| `reference_text` | `str` | Exact transcript of the clip. Required for languages outside Nigeria. |
| `model`, `fast`, `normalize` | | As in `create`. |

## Voices

### `client.voices.list(language=None, type=None) -> list[Voice]`

Voices that can speak `language` (native speakers first), or all. `type` is `builtin` or `cloned`.

### `client.voices.get(voice_id) -> Voice`

### `client.voices.clone(...) -> ClonedVoice`

Create a saved voice from 5 to 10 seconds of one person speaking clearly. Speak with it through `voice_id`.

| Parameter | Type | |
|---|---|---|
| `name` | `str` | Required. |
| `language` | `str` | Required. The language spoken in the clip. |
| `file` | file | Required. |
| `reference_text` | `str` | Exact transcript. Required for languages outside Nigeria. |
| `description` | `str` | |
| `consent_prompt_id` | `str` | From `consent_prompt()`, when the speaker read that sentence as the clip. |
| `rights_confirmed` | `bool` | You confirm this is your voice or you have the speaker's permission. |

### `client.voices.update(voice_id, name=None, description=None) -> ClonedVoice`

### `client.voices.delete(voice_id) -> None`

### `client.voices.consent_prompt(language) -> ConsentPrompt`

A short consent sentence for the speaker to read as the clip (Nigerian languages).

### `client.voices.reference_audio(voice_id) -> VoiceAudio`

A signed link, valid for an hour, to the clip a cloned voice was made from.

## Transcriptions

### `client.transcriptions.create(...) -> Transcription`

Transcribe a recording or video.

| Parameter | Type | |
|---|---|---|
| `file` | file | Required. |
| `language` | `str` | Only needed for the beta languages (`sw`, `zu`, `am`...). The Nigerian languages and mixed speech are detected. |
| `timestamps` | `bool` | Return timed `segments`, cut at pauses. |
| `keyterms` | `list` | Names and specialist words the audio may contain, for example `["Coartem", "Lonart\|lo nat"]`, or `{"term": ..., "sounds_like": [...]}` dicts. |
| `domain` | `str` | `medical` adds a built-in pack of drug names and prescription short forms. |
| `format` | `str` | `smart` (default, numbers as digits) or `verbatim` (every word as said). |

### `client.transcriptions.subtitles(file, format="srt", language=None, keyterms=None, domain=None) -> str`

Transcribe and return the text of an `srt` or `vtt` subtitle file.

### `client.transcriptions.realtime(...) -> RealtimeConnection`

A live transcription stream for calls and voice agents.

| Parameter | Default | |
|---|---|---|
| `sample_rate` | `16000` | 8000 to 48000. |
| `encoding` | `pcm_s16le` | Or `mulaw` for 8-bit phone audio. |
| `endpoint_ms` | `700` | How long a pause ends a sentence (200 to 5000). |
| `language`, `domain`, `format`, `keyterms` | | As in `create`. |

The connection has `send_audio(frame)`, `configure(keyterms=, domain=, format=)`, `end_utterance()`, `close()` and `audio_seconds`. Iterate over it for events: `speech_started`, `partial`, `final`, `configured` and `closed`.

## Translations

### `client.translations.create(text, source_language, target_language) -> Translation`

Translate up to 2,000 characters between `en`, `yo`, `ha`, `ig` and `pcm`. Send whole sentences.

## Documents

### `client.documents.text(file=None, url=None) -> DocumentText`

The readable text of a web page, PDF, Word or text file, ready to speak. Not billed.

## Dubbing

### `client.dubbing.create(...) -> Job`

Start a dub of a video or recording (up to 10 minutes and 500 MB, one main speaker).

| Parameter | Type | |
|---|---|---|
| `file` | file | Required. |
| `target_language` | `str` | Required. `yo`, `ha`, `ig`, `pcm` or `en`. |
| `source_language` | `str` | The language spoken now, or `auto` (default). |
| `voice` | `str` | `clone` (default, the speaker's own voice) or a voice id. |
| `rights_confirmed` | `bool` | Needed with `clone`: you have the right to use the speaker's voice. |
| `background` | `str` | `auto`, `keep` or `drop`. |
| `notify` | `bool` | Email the account owner when the dub is ready or fails. |
| `title` | `str` | |

### `client.dubbing.correct_line(job_id, index, text=None, source_text=None)`

Change one line: `text` is the new line as it should be spoken, `source_text` is the corrected original, translated again.

### `client.dubbing.regenerate_line(job_id, index)`

Voice a line again.

### `client.dubbing.use_take(job_id, index, version)`

Choose which take of a line the dub uses.

## Voice isolation

### `client.voice_isolation.create(file, title=None, notify=None) -> Job`

Keep only the voice in a recording or video: music, traffic and crowds are removed.

## Jobs

`client.dubbing` and `client.voice_isolation` share these methods.

| Method | |
|---|---|
| `get(job_id) -> Job` | The job's current state. |
| `list() -> list[Job]` | Your jobs from the last 24 hours. |
| `delete(job_id) -> None` | |
| `wait(job, poll_interval=5.0, timeout=3600.0) -> Job` | Check until the job is `done` or `failed`. |
| `download(job, name, path) -> None` | Save one of a finished job's `files` (for example `video.mp4`). |

## Languages

### `client.languages.list(service=None) -> list[Language]`

Every language, or those supporting `service`: `tts`, `tts_clone`, `asr` or `translation`.

### `client.languages.get(code) -> Language`

## Usage

### `client.usage.summary(start=None, end=None) -> UsageSummary`

Usage totals and breakdowns between `start` and `end` (`YYYY-MM-DD`, default the last 30 days).

## Tokens

### `client.tokens.create(scopes=None, ttl_seconds=None) -> ClientToken`

A short-lived token for a mobile or web app. Call it on your server, with your API key. `scopes` is any of `speech`, `transcription`, `translation`, `documents`, `voice_cloning` (default the first three); `ttl_seconds` is 60 to 3600 (default 900). `ClientToken` has `token`, `expires_at`, `expires_in` and `scopes`. The app uses `token` in place of an API key.

## Errors

See [Errors](README.md#errors) in the README.
