# VIP current API and endpoint examples

Use [endpoint-test-data.json](../examples/endpoint-test-data.json) for a complete fictional consultation. It includes a broad opener, a trigger paraphrase, a combined timing and remedies question, and request bodies for error cases. Set `OPENAI_API_KEY` in the backend environment. [VIP API contract](contracts/vip-v1.md)

## Current behavior

- OpenAI generates the first greeting and each typed or spoken reply within the case's disclosure rules. A failed provider or grounding check returns `503` if a verified reply is unavailable. The transcript remains unchanged.
- Finish freezes the transcript and saves checklist coverage. The separately configured feedback model then receives the transcript and recorded coverage. The backend checks the cited student turn and exact quote before saving the model’s communication observations. A provider failure leaves the saved checklist available.
- The debrief API returns `feedback_status: "ready"` for accepted model feedback and `"checklist"` for deterministic feedback. The active session has null feedback. After Finish, a disclosed fact can include the generated patient wording in `patient_statement` and its citation in `patient_reply_turn_ids`.

## Run the complete example

From the repository root, start the API in one terminal. The temporary database keeps practice data out of your usual sessions.

```sh
uv sync --locked --extra voice
VIP_DB_PATH="$(mktemp -d)/vip.sqlite3" VIP_PATIENT_MODEL=gpt-4.1-mini \
  uv run --locked --extra voice uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

In a second terminal at the repository root, run the fixture through the API.

```sh
uv run --locked python scripts/smoke_endpoints.py
```

The script checks public case fields, recorded answers, selective disclosure, idempotent retries, stable debrief evidence, and errors. To exercise the same flow through the running web app, pass `--base-url http://localhost:3000/api`. For tests without a key, run `uv run --locked pytest`.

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

Finish returns `status: "finished"` and `debrief_status: "checklist"` when `VIP_FEEDBACK_MODEL=` or coaching fails validation. `eye_symptoms` appears under `debrief.missed`. The `park` item cites the patient turn that answered the trigger question. GET returns the same saved transcript and feedback.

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

## Enable model-assisted feedback

Supply `OPENAI_API_KEY` in the backend environment. Run the following from the repository root. These model IDs are examples to verify with your key.

```sh
uv sync --locked --extra voice
VIP_PATIENT_MODEL=gpt-4.1-mini VIP_FEEDBACK_MODEL=gpt-6.2-sol \
  uv run --locked --extra voice uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Start a fresh session and run the curl sequence again. Check for `feedback_status: "ready"` after Finish. If the coaching response fails validation, the session keeps its checklist feedback. [Model setup](../README.md#enable-the-two-model-stages)
