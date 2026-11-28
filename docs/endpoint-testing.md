# VIP current API and endpoint examples

Use [endpoint-test-data.json](../examples/endpoint-test-data.json) for a complete fictional consultation. It includes a broad opener, a trigger paraphrase, a combined timing and remedies question, and request bodies for error cases. Run the deterministic version with `VIP_PATIENT_MODEL` and `VIP_FEEDBACK_MODEL` unset. The [VIP API contract](contracts/vip-v1.md) defines the shared response fixtures and the voice interface for issues #4 and #5.

## Current behavior

- The patient stage runs after a typed question matches the server’s disclosure rules. With a model configured, it can select among the approved lines for the matched facts. The API records the chosen lines as the patient reply and falls back to the canonical lines on provider failure or invalid choices.
- Finish freezes the transcript and saves checklist coverage. The separately configured feedback model then receives the transcript and recorded coverage. The backend checks the cited student turn and exact quote before saving the model’s communication observations. A provider failure leaves the saved checklist available.
- The debrief API returns `debrief_status: "ready"` for accepted model feedback and `"checklist"` for deterministic feedback. During consultation, the public response contains a null debrief and an empty source list. An elicited fact can include its actual patient wording in `display_text` after Finish.
- The current frontend renders both feedback modes under its existing checklist label and still contains case-specific labels. Use the API status to distinguish modes in tests. This guide covers the current text API. Voice input and playback remain backlog work.

## Run the complete example

From the repository root, start the API in one terminal. The temporary database keeps practice data out of your usual sessions.

```sh
uv sync --locked
VIP_DB_PATH="$(mktemp -d)/vip.sqlite3" \
  uv run --locked uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

In a second terminal at the repository root, run the fixture through the API.

```sh
uv run --locked python scripts/smoke_endpoints.py
```

The script checks public case fields, recorded answers, selective disclosure, idempotent retries, stable debrief evidence, and errors. To exercise the same flow through the running web app, pass `--base-url http://localhost:3000/api`.

## Try the requests individually with curl

These commands use `jq` to extract the request bodies and save the server-generated session ID.

```sh
VIP_API=http://127.0.0.1:8000
VIP_FIXTURE=examples/endpoint-test-data.json

curl -fsS "$VIP_API/health" | jq
curl -fsS "$VIP_API/cases" | jq

VIP_SESSION=$(
  jq -c '.session' "$VIP_FIXTURE" |
    curl -fsS "$VIP_API/sessions" -H 'Content-Type: application/json' -d @- |
    jq -er '.session_id'
)
VIP_SESSION_URL="$VIP_API/sessions/$VIP_SESSION"
printf 'Session ID %s\n' "$VIP_SESSION"
```

The first query reveals the nasal complaint. The next reveals the park trigger. The final one asks when it started and what Maya has tried. Eye symptoms stay undisclosed in this example.

```sh
for VIP_TURN in 0 1 2; do
  jq -c --argjson index "$VIP_TURN" '.turns[$index].request' "$VIP_FIXTURE" |
    curl -fsS "$VIP_SESSION_URL/turns/text" -H 'Content-Type: application/json' -d @- |
    jq '{student: .student_turn.text, patient: .patient_turn.text}'
done

curl -fsS "$VIP_SESSION_URL" | jq '{status, turns}'
curl -fsS -X POST "$VIP_SESSION_URL/finish" |
  jq '{status, debrief_status, asked: .debrief.asked, elicited: .debrief.elicited, missed: .debrief.missed}'
```

In the key-free run, Finish returns `status: "finished"` and `debrief_status: "checklist"`. `eye_symptoms` appears under `debrief.missed`. The `park` item cites the patient turn that answered the trigger question. GET returns the same saved transcript and feedback.

```sh
jq -c '.negative_examples.late_turn' "$VIP_FIXTURE" |
  curl -si "$VIP_SESSION_URL/turns/text" -H 'Content-Type: application/json' -d @-

jq -c '.negative_examples.unknown_case' "$VIP_FIXTURE" |
  curl -si "$VIP_API/sessions" -H 'Content-Type: application/json' -d @-
```

The first request returns HTTP 409 because the consultation has finished. The second returns HTTP 404. For a blank-turn HTTP 422 or a changed-retry HTTP 409, run the automated fixture or send those payloads before Finish. Resending the same request with the same `client_turn_id` and text returns the saved exchange, even after Finish.

| Method and route | Expected success |
|---|---|
| GET `/health` | `200` with `{"status":"ok"}` |
| GET `/cases` | `200` with case IDs, titles, and public briefings |
| POST `/sessions` | `201` with a session and its opening turn |
| POST `/sessions/{id}/turns/text` | `200` with the student and patient turn pair |
| GET `/sessions/{id}` | `200` with saved turns and any completed debrief |
| POST `/sessions/{id}/finish` | `200` with the frozen session and its debrief |

## Try the AI-backed path

Supply `OPENAI_API_KEY` in the backend environment. Run the following from the repository root. These model IDs are examples to verify with your key.

```sh
uv sync --locked --extra voice
VIP_PATIENT_MODEL=gpt-4.1-mini VIP_FEEDBACK_MODEL=gpt-5-mini \
  uv run --locked --extra voice uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Start a fresh session and run the curl sequence again. Check the patient reply and then the debrief status after Finish. Use either model variable on its own to test the two stages independently. The full smoke script expects the deterministic checklist, so use it with both model variables unset. [Model setup](../README.md#enable-the-two-model-stages)
