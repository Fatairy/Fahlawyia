# VIP API contract v1

The browser calls Next.js at `/api/…`. Next strips `/api` and forwards to FastAPI at `VIP_API_URL`, which defaults to `http://127.0.0.1:8000`. Direct FastAPI calls use the paths below without that prefix.

[Turn pair fixture](../../contracts/vip-v1/turn-pair.json) · [Finished session fixture](../../contracts/vip-v1/session.json) · [Frontend integration guide](frontend-integration.md) · [Live text endpoint examples](../endpoint-testing.md) · [Patient creation and scoring API](../patient-scoring-api.md)

## Existing text API

| Browser request | Input | Success |
|---|---|---|
| GET `/api/health` | — | `200` with `{"status":"ok"}` |
| GET `/api/cases` | — | `200` with a `cases` array. Each entry contains `case_id`, `title`, and `public_briefing`. |
| POST `/api/sessions` | JSON case ID and optional `participant_role` | `201 Session`, including the saved patient opener |
| GET `/api/sessions/{id}` | — | `200 Session` |
| GET `/api/sessions/{id}/case-guide` | A saved doctor session ID | `200 CaseGuide` with findings and questions |
| POST `/api/sessions/{id}/turns/text` | JSON `{"client_turn_id":"…","text":"…"}` | `200 TurnPair` |
| POST `/api/sessions/{id}/finish` | Empty body | `200 Session` with the frozen transcript and available debrief |

Text input remains a nonblank string of at most 2,000 characters after trimming. Existing text clients can use any nonblank request ID of at most 128 characters after trimming. Browser clients can generate a UUID. Finish requires a completed learner exchange and is safe to repeat.

### Choose a demo role

```json
{"case_id":"spring-sneezing-v1","participant_role":"doctor"}
```

Choose `doctor` or `student` when starting a session. Omit `participant_role` to start a student session. Existing sessions use the student role. The guide checks the saved role and returns `403` for a student session, even if a caller sends a different role in the URL. The guide is read-only and contains `case_id`, `title`, `findings` with topic and text, and `checklist` with topic and question. Role selection applies to this fictional training session.

## Voice interface for issues #4 and #5

Implement and test the routes below against the fixtures. The current text starter exposes the routes above.

### Submit one recording

```http
POST /api/sessions/{id}/turns/audio?client_turn_id={uuid}
Content-Type: audio/webm;codecs=opus

<raw WebM/Opus bytes>
```

- Send the recording as the request body. The audio request ID is a UUID in the query. The media type is `audio/webm`, with an optional `codecs=opus` parameter. Other media types or an explicitly unsupported codec receive `415`.
- The browser caps capture at 15 seconds. The API enforces an inclusive limit of 512 KiB (524,288 bytes) as it reads the body.
- Transcribe the recording, pass the final text into the same patient engine as typed text, and save the student and patient turns atomically. Return `200` with the same `TurnPair` shape as a typed turn. The student turn contains the final transcript.
- A request ID belongs to one submission within a session. Replaying the same valid payload and input kind with the same ID returns the saved pair, including after Finish, without another transcription, model call, or turn write. A changed payload or input kind under the same ID receives `409`. Audio identity uses the original recording bytes. Text identity uses the trimmed text.
- A failed recording, transcription, or commit creates zero turns. Confirm the failure before resubmitting the question in another input mode with a fresh ID. On an uncertain network result, retry the same submission with its existing ID or reload the session.

Example to use once the audio endpoint is implemented. Set `VIP_SESSION` to the ID returned by POST sessions.

```sh
VIP_API=http://127.0.0.1:8000
VIP_TURN=$(uuidgen)
curl --fail-with-body -sS \
  -H 'Content-Type: audio/webm;codecs=opus' \
  --data-binary @question.webm \
  "$VIP_API/sessions/$VIP_SESSION/turns/audio?client_turn_id=$VIP_TURN"
```

### Play a saved patient reply

```http
GET /api/sessions/{id}/turns/{turn_id}/speech
```

The named turn must be a saved patient turn in that session. Return `200`, `Content-Type: audio/mpeg`, and `Cache-Control: no-store`. The response body is the audio of the saved patient reply. Speech lookup is available for saved patient turns in active and finished sessions.

Render the committed text pair first, then request speech using `patient_turn.turn_id`. Playback and replay never create turns or change the transcript. If speech generation or playback fails, leave the saved text visible and let the learner continue typing. Request audio and synthesized bytes are transient.

```sh
curl --fail-with-body -sS \
  "$VIP_API/sessions/$VIP_SESSION/turns/$VIP_PATIENT_TURN/speech" \
  -o reply.mp3
```

### HTTP errors

Application errors use FastAPI’s JSON envelope `{"detail":"Readable reason"}`. Request validation can return a structured `detail` array for `422`. Clients should allow either form.

| Status | When |
|---|---|
| `404` | Unknown case or session. For speech, the turn is missing, belongs to another session, or has the student role. |
| `409` | A new submission follows Finish, a request ID is reused with changed input, or Finish is called before the first completed exchange. |
| `413` | The audio body exceeds 524,288 bytes. |
| `415` | The audio body uses an unsupported media type or codec. |
| `422` | Required input is missing or invalid, the audio request ID is invalid, or the recording yields no intelligible final transcript. |
| `503` | The speech provider is unavailable or times out. A synthesis failure leaves the committed reply intact. |

## Shared JSON shapes

A `TurnPair` has `student_turn` and `patient_turn`. Each `Turn` contains `turn_id`, `seq`, `role`, `text`, `created_at`, and `client_turn_id`. Role is `student` or `patient`. An exchange has adjacent sequence numbers and the same request ID on both turns. The opening has role `patient` and a null request ID. Server IDs are UUID strings. Timestamps are ISO 8601 in UTC. Compare parsed timestamps across clients so `Z` and `+00:00` represent the same instant.

A `Session` contains `session_id`, `case_id`, `participant_role`, `language`, `status`, `created_at`, nullable `finished_at`, ordered `turns`, `feedback_status`, nullable `consultation_feedback`, and `sources`. An active session has an empty source list and null `consultation_feedback`. A human question uses the existing `student` turn role in both modes. The session’s `participant_role` determines access to the guide. Public case and turn shapes exclude hidden facts and internal disclosure metadata. For transcript links, use `topics_asked_about[].student_question_turn_ids`, `patient_facts_revealed[].patient_reply_turn_ids`, and `communication_feedback.*.turn_id`. Use `patient_facts_revealed[].patient_statement` when present, or display the cited patient turn. A non-null `teaching_ref` is a two-element JSON array of source ID and note ID. Existing clients can continue reading `debrief_status` and `debrief`. [Feedback fields and catalog routes](../knowledge-catalog.md)

| Session status | Feedback status | Meaning |
|---|---|---|
| `active` | `not_started` | The learner can submit another turn. |
| `finished` | `pending` | Reserved for a future deferred feedback response. The current backend exposes its saved checklist during model processing. |
| `finished` | `checklist` | A transcript-derived debrief is available. |
| `finished` | `ready` | Model-assisted communication feedback passed evidence validation. Checklist coverage still comes from saved turns. |

The fixture `session.json` depicts a finished, key-free encounter. The exact turn pair in `turn-pair.json` appears in that session. The TypeScript check passes the JSON payloads through the existing frontend types as written. The backend test validates them against the public Pydantic models.

```sh
uv run --locked pytest backend/tests/test_api_contract.py
npm --prefix frontend ci
node contracts/vip-v1/check-frontend.mjs
```

Record backend and frontend approval on the pull request before the voice implementations consume this contract.
