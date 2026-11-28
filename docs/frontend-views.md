# VIP frontend views and API handoff

The home page opens the Doctor dashboard or the Student patient list. Doctors create catalog-backed patients, preview case guides, and read saved scores. Students select a published case, interview the patient by text or voice, and review their saved assessment.

Call the same-origin `/api` routes from Next.js. For direct FastAPI calls, leave off `/api`. Open a doctor workspace before making doctor requests. Browsers send its HTTP-only cookie on same-origin requests. The workspace and consultation role are for the fictional demo. [Local setup](../README.md#run-locally) · [API contract](contracts/vip-v1.md)

## Endpoint-to-view map

| Browser endpoint | View or control | Success response |
|---|---|---|
| POST `/api/doctor/workspace` | Call when the doctor view opens, before loading its data | `204`, empty body. Sets or reuses the workspace cookie. |
| GET `/api/doctor/cases` | **My cases** in the doctor dashboard | `200 { cases: DoctorCaseSummary[] }` for the current workspace. Each entry can include its diagnosis and catalog ID. |
| POST `/api/cases` | **Create patient** in the doctor dashboard | `201 CaseSummary`. The new patient appears in the student case list. |
| POST `/api/doctor/cases` | **Write a case** in the doctor dashboard, if offering manual authoring | `201 CaseSummary` after publishing the authored case. |
| GET `/api/diseases` | Disease picker on either doctor form | `200 Disease[]`. Use `disease_id` as the value and `disease_name` as the label. |
| GET `/api/diseases/{disease_id}/symptoms` | Symptom reference panel beside the selected disease | `200 { disease: Disease, symptoms: Symptom[] }`. |
| GET `/api/symptoms` | App-wide symptom search within the authoring form, if included | `200 Symptom[]`. Use `symptom_id` as the key and `symptom_name` as the label. |
| GET `/api/scores` | **Scoreboard** in the doctor dashboard | `200 ScoreEntry[]`, newest first, across completed consultations with submitted diagnoses in the demo. |
| GET `/api/cases` | Existing student case picker on `/` | `200 { cases: CaseSummary[] }`, with bundled and published cases. |
| POST `/api/sessions` | **Start consultation** or **Preview case** | `201 Session`, including the patient opener and `session_id`. |
| GET `/api/sessions/{session_id}` | Load or reload `/consultation/[id]` or `/debrief/[id]` | `200 Session`, including the saved transcript and any feedback or score. |
| GET `/api/sessions/{session_id}/case-guide` | Doctor-only panel on `/consultation/[id]` | `200 CaseGuide` with profile, findings, and checklist for a doctor session. |
| POST `/api/sessions/{session_id}/turns/text` | Existing text composer | `200 TurnPair` with the saved student and patient turns. |
| POST `/api/sessions/{session_id}/turns/audio` | Existing **Hold to talk** control | `200 TurnPair` with the transcribed student turn and saved patient reply. |
| GET `/api/sessions/{session_id}/turns/{turn_id}/speech` | Existing **Play reply** control and automatic playback | `200 audio/mpeg` stream for a saved patient turn. |
| POST `/api/sessions/{session_id}/finish` | Student diagnosis form or **Finish without scoring** | `200 Session`, including `consultation_feedback` and nullable `score` and `diagnosis_matched`. |
| GET `/api/voice/status` | Optional voice availability indicator inside the consultation | `200` with `enabled` and provider usage information. |
| GET `/api/voice/models` | Optional operator diagnostics | `200` with model visibility by stage. Actual provider access is tested by making a spoken turn. |
| GET `/api/health` | Service health check | `200 { "status": "ok" }`. |

## Doctor dashboard and case preview

1. Add **Doctor** and **Student** entry points. Open or reuse the doctor workspace before fetching **My cases** or **Scoreboard**. A `204` response has no JSON body. For a `403` workspace error, reopen the workspace before reloading the view.
2. Load diseases and submit the selected `disease_id`. Offer a disease name as a fallback only where needed. When both fields are provided, they must identify the same disease. A stale ID returns `404` and a mismatched name returns `422`. Symptoms are reference data for writing the fictional case. The authoring endpoints take case facts or a disease selection in their request, and neither takes symptom IDs. [Catalog data shapes](knowledge-catalog.md)
3. After a successful publish, refresh `GET /api/doctor/cases`. The doctor roster includes the optional diagnosis and catalog ID. The student picker uses `GET /api/cases`, which includes the new `CaseSummary`. Its public fields are `case_id`, `title`, `public_briefing`, and optional `name`, `age`, and `gender`.
4. To preview an authored case, start a session with `{ "case_id": "…", "participant_role": "doctor" }`. Load the guide using that returned session ID. Show `profile`, optional `disease_id`, `findings[]` with `topic` and `text`, and `checklist[]` with `topic` and optional `question`. Use the role saved on `Session` to show the panel. A student session receives `403` from the guide endpoint.
5. Show `student_name`, `patient_name`, `guessed_disease`, `actual_disease`, and `score` in the scoreboard. Give an empty state when the array has no rows. The API omits sessions finished without a diagnosis. [Scoring endpoints and curl examples](patient-scoring-api.md)

The quick form calls `POST /api/cases` with `name`, whole-number `age` from 0 to 130, `gender`, the selected `disease_id`, and optional `public_briefing`. The API also accepts a disease name or a structured `profile`. Use the catalog results to populate the picker. For example, the bundled catalog currently uses ID `22` for hay fever.

```json
{"name":"Alex Reed","age":28,"gender":"female","disease_id":22,"profile":{"language":"en","personality":["shy"]}}
```

Hay fever uses a bundled scenario. For other diseases, the quick form can use the configured scenario model or return a minimal case if generation is unavailable. Use the authored form when the doctor needs to specify the interview facts. [Patient creation behavior](patient-scoring-api.md#doctor-creates-a-patient)

The authored form calls `POST /api/doctor/cases` with `title`, `public_briefing`, `persona`, `presenting_complaint`, and 1–20 `facts`. Each fact has `topic`, `detail`, and up to 12 optional matching `terms`. Give every fact a distinct topic other than the presenting complaint. The disease fields and `profile` are optional. The profile accepts language `en` or `de`, name, age from 0 to 120, gender `female` or `male`, and acting or voice settings such as `personality` and `speech_style`. [Case authoring details](case-authoring.md)

## Student diagnosis and results

1. Start with `{ "case_id": "…", "participant_role": "student" }`. Keep the case picker and consultation on the existing flow. Show the diagnosis form after at least one completed student–patient exchange.
2. Send `{ "student_name": "Jordan", "diagnosis": "Hay fever" }` in the first `POST /api/sessions/{session_id}/finish` to record a grade. A match earns `100`, and any other guess earns `0`. The server compares disease names after normalizing capitalization and whitespace. An identical retry is safe. A changed diagnosis on a finished session returns `409`.
3. Offer **Finish without scoring**, which calls the same endpoint with an empty body. Public case summaries do not indicate whether a case has an answer key. If the scored call returns `422` because there is no key, explain that scoring is unavailable for this case and offer the unscored option. Show other validation errors next to the form fields.
4. On `/debrief/[id]`, use `GET /api/sessions/{session_id}` so reloads retain the result. Show the numeric score and match outcome when non-null, or show **Ungraded** when the session has finished with a null score. The correct diagnosis is available through the doctor scoreboard.

Use `consultation_feedback` and `feedback_status` for the revised debrief. An active consultation has null feedback. `checklist` indicates feedback derived from the transcript, and `ready` indicates that model-generated communication observations passed evidence validation. [Session response fixture](../contracts/vip-v1/session.json)

| Result section | Field and display behavior |
|---|---|
| Questions asked | `topics_asked_about[]` uses `topic_name` and `student_question_turn_ids`. Link each ID to its transcript turn. |
| Facts revealed | `patient_facts_revealed[]` uses `patient_fact_id`, `patient_statement`, and `patient_reply_turn_ids`. Display the statement when present or the linked patient turn. |
| Questions to try | `topics_to_review[]` uses `topic` and nullable `question`. Display the topic if the author provided no question. |
| Communication | `communication_feedback.strength` and `.improvement` are nullable. Show `observation` and `quote` and link the cited `turn_id`. |

## Voice controls and frontend checks

The current consultation already records and plays patient replies. Keep typed input available. For voice uploads, send the raw blob with its MIME type and a UUID as the `client_turn_id` query parameter. The browser caps recording at 15 seconds and the server accepts up to 512 KiB. If the result is uncertain, retry the same blob with the same UUID or reload the session. After a confirmed failure before a turn was saved, the learner can type the question using a fresh ID. Render the saved pair first and request speech using `patient_turn.turn_id`. If speech fails, leave the transcript visible and allow browser speech or text. [Voice setup and fallbacks](voice.md)

Run these flows against the API before delivery.

- Open Doctor mode, create a catalog-backed patient, and open its doctor guide. Start a separate student consultation for the same case and verify that its guide returns `403`.
- Submit and finish a student consultation with a matching diagnosis. Reload the debrief and confirm the score and transcript links. Verify the corresponding scoreboard row from Doctor mode.
- Finish a second consultation without scoring and confirm it has feedback and no scoreboard row.
- Run the voice turn, playback, and text fallback in the existing consultation. Confirm that playback leaves the transcript unchanged.
