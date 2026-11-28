# Doctor setup and student practice

On the start page, choose **Doctor** and then **Set up cases**. Write a title, a briefing the student can see, the fictional patient’s background and personality, and the presenting complaint. Add at least one private case fact. Give it a topic such as Onset or Work impact. Related search terms are optional. The form uses facts and topics. Students ask their own questions during the consultation.

Select **Publish case** to add it to the student case list. The doctor workspace lists the cases published from that browser workspace. Published cases remain available after a restart. A student interview keeps the case ID that was selected at Start.

## Endpoints

Browser routes use the `/api` prefix. For direct FastAPI requests, omit it.

| Request | Result |
|---|---|
| POST `/api/doctor/workspace` | Opens or reuses the demo workspace and sets an HTTP-only cookie when needed. |
| GET `/api/doctor/cases` | Lists cases published in the current doctor workspace. |
| POST `/api/doctor/cases` | Publishes a fictional case and returns its public summary with HTTP 201. |
| GET `/api/cases` | Lists the starter case and all published summaries for students. |
| POST `/api/sessions` | Starts the case selected by `case_id`. |
| POST `/api/sessions/{id}/turns/text` | Applies the selected case’s disclosure rules to a learner’s question. |

Publishing requires the doctor workspace cookie. A request without it receives HTTP 403. Workspace entry is self-selected for the fictional demo.

```json
{
  "title": "An ankle that hurts after walks",
  "public_briefing": "Sam visits a clinic because of ankle pain.",
  "persona": "Sam is practical and has a dry sense of humour.",
  "presenting_complaint": "There is an ache around my ankle.",
  "facts": [
    {"topic": "Timing", "detail": "The ache began two weeks ago.", "terms": ["start", "how long"]},
    {"topic": "Swelling", "detail": "There has been no swelling.", "terms": []}
  ]
}
```

In the key-free preview, the patient uses the presenting complaint on a broad opening and releases private facts when a question matches their topic or related terms. A debrief for a doctor-authored case lists missed topics. The current model integration uses the same authorized facts and a separate feedback stage.
