# Voice: speech in, patient brain, speech out

## Run it

```sh
uv sync --locked --extra voice            # installs the OpenAI SDK (optional extra)
$env:OPENAI_API_KEY = "sk-..."            # PowerShell. On macOS/Linux: export OPENAI_API_KEY=sk-...
uv run --locked uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Without a key nothing breaks. The typed consultation runs with the authored patient, and `Hold to talk` returns a readable "type your question instead" error. `GET /api/voice/status` shows whether voice is on and the estimated spend so far.

## Flow of one spoken turn

```
Hold to talk -> MediaRecorder (WebM/Opus, 24 kbit/s)
  -> POST /sessions/{id}/turns/audio?client_turn_id=...   (raw audio body)
       1. retry check: a saved client_turn_id returns the saved exchange, no provider call
       2. STT   first working of VIP_STT_MODEL (+ clinical hint, in the case language) -> student text
       3. LLM   first working of VIP_LLM_MODEL, JSON out: reply + asked_topics + revealed_fact_ids
       4. validate ids against the case file, save both turns in SQLite
  <- {student_turn, patient_turn}   (student text is what the STT heard)
  -> GET /sessions/{id}/turns/{turn_id}/speech
       5. TTS   first working of VIP_TTS_MODEL, streamed MP3; voice and acting direction come from the case profile
          playback starts on the first bytes; the file is cached, so Play reply is free
```

Typed turns use steps 3 and 4 only. Every provider failure degrades: STT fails -> 503 and the student types; LLM fails -> the authored matcher answers; TTS fails -> the browser's built-in voice reads the same line.

Per-turn timing is logged and returned as a `Server-Timing` header (`stt`, `patient`). Playback latency is then the time to the first byte of `/speech`. Measure it with the browser network tab.

Interrupting: pressing Hold to talk while Maya speaks stops her audio at once and starts recording.

## Where things live

| Path | What it does |
|---|---|
| `backend/app/voice/config.py` | Models, limits and budget. Every value has a `VIP_*` env override. |
| `backend/app/voice/providers.py` | The only file that talks to OpenAI (`transcribe`, `chat_json`, `stream_speech`) plus a spend estimate. Replace this file's class to change provider. |
| `backend/app/voice/patient_llm.py` | The patient prompt and the validation of the model's output. **Tune Maya's realism here.** |
| `backend/app/main.py` | `/turns/audio`, `/turns/{id}/speech`, `/voice/status`, and the shared `patient_exchange`. |
| `backend/app/storage.py` | `find_pair` (retry check) and `append(..., reply)` (save the model's reply). |
| `frontend/lib/voice.ts` | Recording and playback, with browser-voice fallback. |
| `frontend/components/consultation.tsx` | Hold-to-talk button, status line, auto-play, Play reply. |
| `backend/tests/test_voice.py` | Offline tests with a fake provider. No key, no network. |

## Making the patient database-driven

`generate_reply` takes a `CaseFile`. When the team's database exists, load a case from it into that same model and pass it in. The prompt is built from `persona`, `public_briefing`, `opening_line`, `voice_direction` and `facts`. Nothing else is case-specific. Each fact needs a stable `id`, a `topic` and a first-person `line` of the truth.

## Cost controls

| Control | Effect |
|---|---|
| Small models by default | Transcription, patient and voice all use the cheap tier of each family. |
| Reply capped at 160 tokens | Patients answer in a sentence or two, which is also more realistic. |
| Last 10 turns only | Prompt size, and so cost, stays flat however long the consultation. |
| Stable system prompt first | Provider-side prompt caching discounts it after the first turn. |
| Audio at 24 kbit/s, 1.5 MB cap, 45 s cap | Bounds the transcription charge per turn. |
| Speech cache | A line is synthesised once, then replayed from disk. |
| Retries are free | Same `client_turn_id` returns the saved exchange. |
| `VIP_BUDGET_USD` (default 3) | The server stops calling providers past this estimate and falls back to authored replies and browser voice. |

Estimated cost is a few US cents per minute of conversation at list prices. The prices in `providers.py` are rough estimates; check the provider's pricing page before relying on them.

## Limits to know about

- This is push-to-talk with streamed playback, usually 1.5 to 3 seconds from release to Maya's first word. It is not full-duplex. The provider's realtime voice API gives lower latency and interruption, but costs several times more.
- Keeping Maya from leaking an unasked fact depends on the prompt. The server validates the reported fact and topic ids, but it cannot read her sentence for a leaked clinical detail. Review transcripts, and add cases to `test_voice.py` as you find leaks.
- Not yet measured against a live key. Do issue #3 (first round trip, timings) with the real key.

## Models

Model names and prices change often (the `gpt-4o` family is being retired). Each stage therefore has an ordered list in an env var, and the server uses the first model your key can actually use, remembering it afterwards. The defaults in `config.py` are best guesses, not verified for your key.

```sh
$env:VIP_LLM_MODEL = "gpt-5-mini,gpt-4.1-mini"      # patient brain, best first
$env:VIP_STT_MODEL = "gpt-4o-mini-transcribe,whisper-1"
$env:VIP_TTS_MODEL = "gpt-4o-mini-tts"               # needs a model that accepts acting directions
```

With the real key, open `GET /api/voice/models` once to see which configured models the key can list, and `GET /api/voice/status` after a turn to see `models_in_use` and spend. Pick your final lists from those.

Realtime speech-to-speech models give the lowest latency and natural interruption, but audio tokens cost many times more than this pipeline, so with a capped key they would burn the budget in minutes. It is not built. The pipeline streams audio and takes about 1.5 to 3 seconds per turn, which should be measured with the real key.

## Profiles: language, voice and personality

The patient is defined by `profile` in the case, which is the shape to fill from the database. Every field is optional.

| Field | Effect |
|---|---|
| `language` (`en` or `de`) | Patient speaks that language; speech recognition and its vocabulary hint use it; the browser fallback voice uses it. The student speaks it too. |
| `age`, `gender` | Pick the voice (young/adult/old by gender) and describe the voice (elderly: slower and huskier; young: lighter). Override with `voice`. |
| `personality` | Archetype keys: `shy`, `angry`, `anxious`, `chatty`, `downplaying`, `stoic`, `vague_elderly`, and/or free text such as "mistrusts young doctors". Changes both what Maya says and how it sounds. |
| `emotional_state` | How they feel right now (furious after a 90 minute wait). Shapes wording and delivery. |
| `situation` | Setting and what led to the visit. Shapes behaviour and the opening mood. |
| `accent`, `speech_style` | Extra acting direction for the voice. |
| `occupation`, `name` | Identity and everyday colour. |

Archetypes change tone, length and willingness to open up, never which facts are true or when a question unlocks them. Add a new archetype in `backend/app/voice/personas.py` (one `brain` sentence group and one `voice` phrase).

Demo cases: `tight-chest-v1` (downplaying middle-aged man), `lena-bauchschmerzen-de-v1` (German, shy young woman), `walter-swollen-ankles-v1` (angry old man).

German replies are only as good as the model's German and the voice's accent. Listen to a few turns and adjust the German rule in `language_rule`. Interface text and the debrief labels stay English unless the case supplies German checklist text, which the German case does.
