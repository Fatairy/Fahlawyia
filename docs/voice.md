# Voice consultation

VIP supports live push-to-talk in English and German. Typed and spoken questions use the same case, disclosure rules, transcript, and feedback. The browser connects to FastAPI through the same-origin `/api` proxy. In production, the proxy must forward WebSocket upgrades and the site must use HTTPS for microphone access.

## Run the voice provider

Install the optional SDK and set `OPENAI_API_KEY` in the backend environment. The API key stays on the server. Copy only the settings you need from [the environment example](../.env.example).

```sh
uv sync --locked --extra voice
uv run --locked --extra voice uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Start the frontend as described in the [README](../README.md). Open a case, wait for **Live connected**, select **Speak**, then select **Stop Speaking** to submit. The transcript displays the saved student question and patient reply. **Listen** requests speech for that saved patient turn. `GET /api/voice/status` shows the current process’s estimated voice cost and recent models. The server log separately records token counts for patient and feedback Responses API calls. `GET /api/voice/models` lists model visibility for the key. Test a spoken turn to confirm model access.

Both typed and spoken consultations require an OpenAI key. Use the offline tests below to exercise the flows with a simulated provider. The browser can read a saved reply aloud using its built-in speech if server playback fails.

## From recording to feedback

1. While the learner speaks, the browser streams mono 24 kHz PCM16 audio over the consultation WebSocket. **Stop Speaking** commits the utterance for `gpt-live-transcribe`, using the case’s language as a hint. Captured recordings submitted as a complete turn use `gpt-transcribe`. The browser caps a turn at 15 seconds.
2. The server matches the final transcript to case topics. The patient model drafts a reply in character from authorized facts. A second model call checks the draft before the backend saves both turns and their disclosure evidence.
3. GPT-Realtime-2.1 mini renders only the saved patient line. The server compares its spoken transcript with the saved words before releasing PCM audio. The configured Speech API model can synthesize the same line as MP3 if Realtime is unavailable or changes the words. It is a migration fallback and can be removed from `VIP_TTS_MODEL`. The browser can still read the saved text aloud if server playback fails. The app keeps audio transient and stores a hash for safe retries. [OpenAI Realtime voice models](https://developers.openai.com/api/docs/guides/realtime-conversations) · [OpenAI TTS migration](https://developers.openai.com/api/docs/guides/text-to-speech)
4. Finish generates checklist feedback and submits the saved transcript to GPT-6.2 Sol for evidence-linked communication coaching. The checklist remains available if coaching is unavailable.

If a connection drops or live transcription fails, the browser can resubmit the recorded turn over HTTP with the original request ID. Text remains available if the microphone is unavailable. A failed patient reply returns `503` and leaves the saved transcript unchanged. The audio API reports transcription and patient processing in `Server-Timing`. For a headset rehearsal, measure from **Stop Speaking** to the start of audible playback. [HTTP contract and curl examples](contracts/vip-v1.md#voice-api)

## Consultation WebSocket

Open `/api/sessions/{session_id}/live` from the browser. FastAPI serves `/sessions/{session_id}/live` directly. Use a same-origin browser connection or set `VIP_WEBSOCKET_ORIGINS` to a comma-separated list of allowed origins when a trusted deployment deliberately uses different hosts.

| Direction | Event | Payload or follow-up |
|---|---|---|
| Server → client | `ready` | `session_id`; optional `live_transcription: true` and `max_pcm_bytes`. |
| Client → server | `turn.text` | `client_turn_id`, `text`, and `speech` to request playback. |
| Client → server | `turn.audio.start` | `client_turn_id` UUID and `speech`; followed by binary PCM16 chunks. |
| Client → server | `turn.audio.commit` or `turn.audio.cancel` | The same `client_turn_id`. Commit finalizes STT; cancel drops the in-flight recording. |
| Client → server | `turn.audio` | `client_turn_id` UUID, `content_type`, and `speech`; followed by a complete WebM, Ogg, MP4, or WAV frame. |
| Client → server | `speech.request` | Saved patient `turn_id` to replay. |
| Server → client | `turn.saved` | `client_turn_id` plus `student_turn` and `patient_turn` from the shared HTTP turn contract. |
| Server → client | `speech.start` | `turn_id`, `format` (`pcm16` or `mp3`), and `sample_rate: 24000` for PCM16; followed by binary audio. |
| Server → client | `speech.end` | `turn_id`; completes the audio stream. |
| Server → client | `error` | HTTP-style numeric `code`, `detail`, and the applicable `client_turn_id` or `turn_id`. `retry_http: true` permits retrying the same recording via HTTP. |

Send one turn at a time. The server sends `turn.saved` before any speech events, so a playback error does not affect the exchange. Keep the same client turn ID and recording bytes when retrying. The session, Finish, and debrief routes still use HTTP.

## Author and audition a voice

In **Doctor → Persona and voice**, choose the patient’s language, up to two traits, a built-in voice, an accent, speed, expression, and optional delivery notes. For a privacy-conscious patient, pair a guarded persona with a slow pace and subtle expression. For a rushed patient, choose a brisk pace and shorter replies. Start a doctor preview to hear the combination. Keep notes about tone and delivery separate from the case’s clinical facts.

## Files and configuration

| Path | Responsibility |
|---|---|
| `backend/app/voice/config.py` and `providers.py` | Provider adapter and model lists, timeout, and estimated budget. `VIP_STT_MODEL`, `VIP_LLM_MODEL`, and `VIP_TTS_MODEL` accept ordered comma-separated lists. |
| `backend/app/patient.py`, `llm.py`, and `voice/patient_llm.py` | Case question matching, reply generation, and grounding for typed and spoken turns. |
| `backend/app/voice/personas.py` | Converts the case profile into speaking direction and a voice choice. `profile.voice` overrides the selection. |
| `frontend/lib/voice.ts` and `components/consultation.tsx` | Recording, playback, and the text and browser voice fallbacks. |
| `backend/tests/test_voice.py` | Offline tests with a fake provider for retries, selective disclosure, language, and playback. |

Try `tight-chest-v1` for a reserved English-speaking patient, `lena-bauchschmerzen-de-v1` for a shy German-speaking patient, or `walter-swollen-ankles-v1` for an irritable older English-speaking patient. The case profile chooses the transcription language and voice. Interface labels stay in English. The German case provides German answers and checklist questions.

```sh
uv run --locked pytest backend/tests/test_voice.py
```

The offline tests verify the API and transcript behavior. Check model access, pronunciation, headset behavior, and latency with the team’s real key before the demo.
