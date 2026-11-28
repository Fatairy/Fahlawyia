# Knowledge catalog and consultation feedback

## Imported catalog

VIP loads the supplied SQLite knowledge graph snapshot into its own SQLite database on startup. The snapshot preserves 50 disease records, 352 symptom records, and 415 disease-to-symptom links. Each disease retains its source URL and collection timestamp. Startup imports the snapshot without network requests. The checked-in JSON stores the data with stable source IDs. [Catalog snapshot](../backend/fixtures/knowledge/knowledge-graph.json)

Contains public sector information licensed under the Open Government Licence v3.0. The snapshot is an extract for fictional training scenarios. Source wording and links reflect the supplied collection date. [Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/) · [Source terms](https://www.nhs.uk/our-policies/terms-and-conditions/)

Use `/api` for same-origin browser requests. Use the paths without `/api` when connecting directly to FastAPI. [Local Swagger](http://127.0.0.1:8001/docs)

| Route | Response |
|---|---|
| GET `/api/diseases` | Array of `{disease_id, disease_name, source_url, source_collected_at, attribution}` |
| GET `/api/symptoms` | Array of `{symptom_id, symptom_name}` |
| GET `/api/diseases/{disease_id}/symptoms` | `{disease, symptoms}`. The disease object provides provenance for its symptom relationships. Unknown IDs return 404. |

The `disease_symptoms` table links catalog rows by foreign key. Published cases also use a nullable disease foreign key, with a saved diagnosis label for grading. A doctor can select `disease_id` on `POST /api/cases` or `POST /api/doctor/cases`. Existing `disease` strings still work. A recognized name links to the catalog. If a request sends both values, they must identify the same disease. The case list keeps the existing `{"cases":[…]}` shape and keeps the answer key private.

## Patient profile

`CaseFile.profile` uses the structured profile shape from [PR #13](https://github.com/Fatairy/Fahlawyia/pull/13). It supports name, age, gender, language, occupation, personality traits, emotional state, situation, accent, speech style, and provider voice. Both publishing routes accept an optional `profile` object. Legacy case fields can populate the corresponding profile values, and the student session exposes the case language. The doctor case guide exposes the profile and any linked `disease_id`. PR #13 owns the voice integration.

The structured profile is stored with the case. Catalog rows describe possible symptoms. The optional scenario model gets the selected disease’s symptom list as reference when drafting one fictional patient. Its output passes through the existing case validation and disclosure rules.

## Feedback payload

`POST /api/sessions/{session_id}/finish` and `GET /api/sessions/{session_id}` expose `feedback_status` and `consultation_feedback`. Use these fields in new client code.

| Field | Meaning |
|---|---|
| `topics_asked_about` | Topics the learner asked about, with `student_question_turn_ids` |
| `patient_facts_revealed` | Facts the patient shared, with `patient_fact_id`, `patient_reply_turn_ids`, and the `patient_statement` |
| `topics_to_review` | Case checklist topics the learner may want to revisit, each with a `topic` and optional `question` |
| `communication_feedback` | Evidence-linked strength and improvement |

Existing clients can still read the legacy `debrief_status` and `debrief` fields. The saved SQLite tables use `consultation_feedback` and `model_communication_feedback`. Turn evidence uses `topics_asked_about_json` and `revealed_patient_fact_ids_json`. On older databases, startup migrates the names in place and reads older feedback JSON. A new database initializes from the same schema and catalog snapshot.
