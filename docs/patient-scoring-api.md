# Create patients, submit diagnoses, and read scores

Browser requests use the same-origin `/api` prefix. With direct FastAPI or Swagger requests, use the paths below without that prefix. [Open local Swagger](http://127.0.0.1:8001/docs)

## Doctor creates a patient

Call `POST /api/doctor/workspace` when the Doctor view opens. The response is `204` and sets or reuses an HTTP-only cookie. Use same-origin fetch so the browser sends the cookie on later doctor requests. Publishing and scoreboard requests without a workspace return `403`.

**POST `/api/cases`**

```json
{"name":"Alex Reed","age":28,"gender":"nonbinary","disease":"Hay fever"}
```

The endpoint returns `201` with `case_id`, `title`, `public_briefing`, `name`, `age`, and `gender`. Use `case_id` to start a student session. The public `GET /api/cases` response includes the new patient in its existing `cases` array. The server retains the diagnosis for grading and leaves it out of both public responses. Age must be a whole number from 0 to 130.

You can supply `disease_id` from `GET /api/diseases` in place of `disease`. Both publishing routes accept an optional structured `profile`. [Catalog routes and profile fields](knowledge-catalog.md)

The included hay fever case supplies a key-free scenario for matching conditions. For other conditions, configuring the patient model enables fictional scenario generation. Without a model, or after an invalid generation, the patient uses a minimal general complaint and age. The doctor can still publish authored facts with the existing `POST /api/doctor/cases` route. Its optional `disease` field enables scoring for that case.

## Student submits a diagnosis

Start with `POST /api/sessions` and `{"case_id":"…","participant_role":"student"}`. Exchange at least one turn with the patient before Finish.

**POST `/api/sessions/{session_id}/finish`**

```json
{"student_name":"Jordan","diagnosis":"Hay fever"}
```

HTTP `200` returns the `Session` with its transcript, `consultation_feedback`, `score` (0 or 100), and `diagnosis_matched` (boolean). Existing clients can also read `debrief`. Matching ignores capitalization and surrounding or repeated spaces. The same normalized disease name earns 100. Every other guess earns 0. The answer key stays on the doctor scoreboard.

Send both fields on the first Finish request. An identical replay returns the recorded result and a different submission returns `409`. A case without an answer key returns `422` for a scored Finish. The existing empty-body request still completes a consultation with a checklist or model-assisted debrief and leaves both scoring fields null.

## Doctor reads the scoreboard

**GET `/api/scores`**

HTTP `200` returns a JSON array of completed student sessions with saved diagnoses, newest first.

```json
[
  {
    "student_name": "Jordan",
    "patient_name": "Alex Reed",
    "guessed_disease": "Hay fever",
    "actual_disease": "Hay fever",
    "score": 100
  }
]
```

## Try the full flow with curl

Run these commands against the local preview. The cookie file records the fictional doctor workspace for the doctor requests.

```sh
VIP_API=http://127.0.0.1:8001
VIP_COOKIE=$(mktemp)
curl -fsS -c "$VIP_COOKIE" -X POST "$VIP_API/doctor/workspace"
VIP_CASE=$(
  curl -fsS -b "$VIP_COOKIE" "$VIP_API/cases" -H 'Content-Type: application/json' \
    -d '{"name":"Alex Reed","age":28,"gender":"nonbinary","disease":"Hay fever"}' |
    jq -er '.case_id'
)
VIP_SESSION=$(
  jq -nc --arg case "$VIP_CASE" '{case_id:$case}' |
    curl -fsS "$VIP_API/sessions" -H 'Content-Type: application/json' -d @- |
    jq -er '.session_id'
)
curl -fsS "$VIP_API/sessions/$VIP_SESSION/turns/text" -H 'Content-Type: application/json' \
  -d '{"client_turn_id":"opening-1","text":"What brings you in?"}'
curl -fsS "$VIP_API/sessions/$VIP_SESSION/finish" -H 'Content-Type: application/json' \
  -d '{"student_name":"Jordan","diagnosis":"Hay fever"}' |
  jq '{score, diagnosis_matched, consultation_feedback}'
curl -fsS -b "$VIP_COOKIE" "$VIP_API/scores" | jq
```
