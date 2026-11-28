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

The included hay fever case supplies a key-free scenario for matching conditions. For other conditions, configuring the patient model enables fictional scenario generation. The generated scenario includes two or three pertinent negatives (symptoms the patient does not have). Without a model, or after a failed or invalid generation, `POST /cases` returns `503` and publishes nothing, so the doctor can retry. The doctor can still publish authored facts with the existing `POST /api/doctor/cases` route. Its optional `disease` field enables scoring for that case.

## Student submits a diagnosis

Start with `POST /api/sessions` and `{"case_id":"…","participant_role":"student"}`. Exchange at least one turn with the patient before Finish.

**POST `/api/sessions/{session_id}/finish`**

```json
{"student_name":"Jordan","diagnosis":"Hay fever"}
```

HTTP `200` returns the `Session` with its transcript, `consultation_feedback`, a total `score` from 0 to 100, an independent `diagnosis_matched` boolean, and `score_breakdown`. Existing clients can also read `debrief`. The answer key stays on the doctor scoreboard.

| Component | Points | How credit is earned |
|---|---:|---|
| `diagnosis` | 40 | Match the expected diagnosis, a reviewed alias, or one minor typo in a word of at least five letters. |
| `history_coverage` | 35 | Cover the case’s distinct checklist topics. |
| `facts_elicited` | 15 | Elicit distinct case findings. Repeating a question does not add credit. |
| `question_technique` | 10 | Open with a broad question about the main concern and use a focused follow-up to uncover a new finding. Each criterion earns five points. |

Each component includes `points`, `max_points`, and `evidence_turn_ids`. Use the IDs to link to the saved transcript. Separate `techniques` identify the individual technique criteria and their evidence. `diagnosis_match_method` is `exact`, `alias`, `typo`, or `none`. For example, `Hay fevre` can receive diagnosis credit. A different or ambiguous diagnosis can still receive history-taking credit. The stored grade is based on the observed transcript, so it stays the same when optional AI coaching is unavailable.

Use the session's `can_score_diagnosis` flag to choose the Finish action. Send both fields when scoring. An identical replay returns the recorded result and a different submission returns `409`. If the flag is false, send an empty body to finish with a checklist or model-assisted debrief and null scoring fields. A scored request on a case without an answer key returns `422`. Earlier sessions preserve their original scores and have a null `score_breakdown`.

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
    "score": 47,
    "diagnosis_matched": true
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
  -d '{"student_name":"Jordan","diagnosis":"Hay fevre"}' |
  jq '{score, diagnosis_matched, score_breakdown, consultation_feedback}'
curl -fsS -b "$VIP_COOKIE" "$VIP_API/scores" | jq
```
