# Voice consultation

VIP supports push-to-talk in English and German. Typed and spoken questions use the same case, disclosure rules, transcript, and feedback.

## Run the voice provider

Install the optional SDK and set `OPENAI_API_KEY` in the backend environment. The API key stays on the server. Copy only the settings you need from [the environment example](../.env.example).

```sh
uv sync --locked --extra voice
uv run --locked --extra voice uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Start the frontend as described in the [README](../README.md). Open a case, hold **Hold to talk**, speak, and release. The transcript displays the saved student question and patient reply. **Play reply** requests speech for that saved patient turn. Check `GET /api/voice/status` for the active configuration and usage estimate. Use `GET /api/voice/models` to check which configured model IDs the key can list, then make a spoken turn to confirm access.

For key-free development, unset `OPENAI_API_KEY` and leave both `VIP_PATIENT_MODEL` and `VIP_FEEDBACK_MODEL` unset. Typed consultation and checklist feedback work. The browser can read the saved reply aloud using its built-in speech if server playback fails.

## From recording to feedback

1. The browser records a turn of up to 15 seconds and submits it to `POST /sessions/{id}/turns/audio` with a UUID. The API reads at most 512 KiB. It transcribes in the case’s language.
2. The server matches the text against the case’s questions. The patient model can choose among the authorized answer lines. The backend validates its choices and saves the two turns and their disclosure evidence together.
3. `GET /sessions/{id}/turns/{turn_id}/speech` streams MP3 for a saved patient reply. Playback may use the server voice or the browser fallback. Recording and synthesized audio are transient. SQLite stores a hash to recognize identical audio retries without retranscribing.
4. Finish generates checklist feedback from the saved turns. The optional, separate `VIP_FEEDBACK_MODEL` can add communication observations with transcript evidence.

If transcription fails, use the text box and a fresh request ID. If the patient model is unavailable or selects an invalid answer, the server uses the authored line. If playback fails, the saved reply stays visible. The audio API reports transcription and patient processing in `Server-Timing`. In a headset rehearsal, measure from release to the start of audible playback. A successful network response alone cannot measure that interval. [API contract and curl examples](contracts/vip-v1.md#voice-api)

## Files and configuration

| Path | Responsibility |
|---|---|
| `backend/app/voice/config.py` and `providers.py` | Provider adapter and model lists, timeout, and estimated budget. `VIP_STT_MODEL`, `VIP_LLM_MODEL`, and `VIP_TTS_MODEL` accept ordered comma-separated lists. |
| `backend/app/patient.py` and `voice/patient_llm.py` | Case question matching and selection among authorized variants. |
| `backend/app/voice/personas.py` | Converts the case profile into speaking direction and a voice choice. `profile.voice` overrides the selection. |
| `frontend/lib/voice.ts` and `components/consultation.tsx` | Recording, playback, and the text and browser voice fallbacks. |
| `backend/tests/test_voice.py` | Offline tests with a fake provider for retries, selective disclosure, language, and playback. |

Try `tight-chest-v1` for a reserved English-speaking patient, `lena-bauchschmerzen-de-v1` for a shy German-speaking patient, or `walter-swollen-ankles-v1` for an irritable older English-speaking patient. The case profile chooses the transcription language and voice. Interface labels stay in English. The German case provides German answers and checklist questions.

```sh
uv run --locked pytest backend/tests/test_voice.py
```

The offline tests verify the API and transcript behavior. Check model access, pronunciation, headset behavior, and latency with the team’s real key before the demo.
