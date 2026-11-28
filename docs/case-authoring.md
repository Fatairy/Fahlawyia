# Doctor setup and student practice

The doctor workspace API supports the case setup flow. Open a workspace, then submit a title, a briefing the student can see, the fictional patient’s background and personality, the presenting complaint, and the private case facts. Each fact has a topic and optional related terms. Students ask their own questions during the consultation.

On successful publication, refresh the public case list to show the new case. The doctor workspace lists cases published from that browser workspace. Published cases remain available after a restart. A student interview keeps the case ID selected at Start.

## Endpoints

Browser routes use the `/api` prefix. For direct FastAPI requests, omit it.

| Request | Result |
|---|---|
| POST `/api/doctor/workspace` | Opens or reuses the demo workspace and sets an HTTP-only cookie when needed. |
| GET `/api/doctor/cases` | Lists cases published in the current doctor workspace. |
| POST `/api/doctor/cases` | Publishes a fictional case and returns its public summary with HTTP 201. |
| DELETE `/api/doctor/cases/{case_id}` | Removes a case owned by the current workspace from the active roster and student list. Returns HTTP 204. |
| GET `/api/cases` | Lists the starter case and all published summaries for students. |
| POST `/api/sessions` | Starts the case selected by `case_id`. |
| POST `/api/sessions/{id}/turns/text` | Applies the selected case’s disclosure rules to a learner’s question. |

Publishing requires the doctor workspace cookie. A request without it receives HTTP 403. Workspace entry is self-selected for the fictional demo.

```json
{
  "title": "An ankle that hurts after walks",
  "public_briefing": "Sam visits a clinic because of ankle pain.",
  "persona": "Sam is practical and has a dry sense of humour.",
  "profile": {
    "language": "en",
    "personality": ["matter_of_fact", "guarded"],
    "voice": "adult_neutral",
    "accent": "light regional English",
    "speech_pace": "slow",
    "speech_intensity": "subtle",
    "speech_style": "Pause briefly before a sensitive answer."
  },
  "presenting_complaint": "There is an ache around my ankle.",
  "facts": [
    {"topic": "Timing", "detail": "The ache began two weeks ago.", "terms": ["start", "how long"]},
    {"topic": "Swelling", "detail": "There has been no swelling.", "terms": []}
  ]
}
```

Both creation endpoints accept the optional `profile`. The Doctor page lets authors combine two archetypes and adjust delivery. Omit `profile.voice` to select the voice from the patient’s age and gender. Explicit presets such as `adult_neutral` override that choice. The presenting complaint and private facts control what the patient can disclose. Preview the case to hear the chosen voice. [Voice setup](voice.md)

Use **Remove** in the Doctor roster to retire a case. The current workspace must own it. Removal blocks new consultations, and existing sessions, debriefs, and scores remain available. Repeating a successful removal returns HTTP 204 again. The API returns HTTP 403 without a workspace and HTTP 404 for cases outside it.
