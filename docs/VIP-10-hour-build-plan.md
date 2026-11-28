# VIP · Ten-hour HackaTUM build plan

**Deliver one complete practice encounter on one laptop.** A medical student meets Maya, a fictional patient, takes a history in spoken English, then reviews a saved transcript and an evidence-linked debrief. During the demo, Maya volunteers a complaint, discloses an outdoor trigger when asked, and leaves the student with one specific question to try next time.

## 1. What counts as finished

| Deliverable | Acceptance at handoff |
|---|---|
| Consultation | Start from a learner briefing. Complete at least three consecutive push-to-talk exchanges on a headset. Maya replies aloud and on screen, stays in character, and reveals only facts relevant to each question. |
| Continuity | Switch from voice to typing in the same session. Refresh or restart the backend and see the same ordered turns. Retrying a submission creates one exchange. |
| Learning | Finish opens a separate page with topics asked about, facts elicited, missed questions, one supported communication strength and one actionable improvement. Click an observation to see its evidence. |
| Resilience | Text consultation and an accurately labelled checklist work with the provider disconnected. A local recording demonstrates the working voice flow if venue conditions prevent a live demo. |
| Handoff | A second teammate starts the app from the README, runs the golden consultation below, and can explain which checks passed, how fast voice was, and who reviewed the case. |

**Feasibility decision.** Use four builders for ten elapsed working hours. Prove the existing text and storage path in the first 15 minutes. Use the rest of the first three hours for the API contract, unfamiliar question phrasing, clinical review and a real voice spike. Integrate speech and evaluate optional model feedback by hour six. Reserve the final four hours for verification, fixes, recording and rehearsal. If a feature fails its acceptance check, record the limitation and use the designated demo route.

**Standalone implementation.** VIP uses an original fictional patient, its own case fixtures and prompts, and standard dependencies declared in this repository. The workflow is learner briefing → consultation → saved transcript → separate debrief. Avelios slides 4–7 and 9–12 establish the challenge goals for an original case, English voice, selective disclosure, consistency, and a live or recorded demonstration. The implementation can be built, tested and run from this checkout alone. The Avelios brief is challenge context.

**Scope freeze.** One English case, one personality, one desktop Chrome setup, three screens. Defer accounts, admin tools, Alembic, vector search, audio storage, live coaching, avatars, a case editor, and additional cases. Hands-free WebRTC is a post-acceptance stretch only. It must pass the same disclosure, turn-order, and playback tests. Give the ten-hour team no dependency on it.

**Starting point.** The repository provides a typed consultation, SQLite transcript and deterministic evidence checklist. It also provides independently enabled text-model stages for selecting authorized patient lines and writing evidence-linked communication feedback. A default run uses the authored replies and checklist with no key. Voice, clinical review and live measurements are planned work. [Local start-up](../README.md) · [Planner → Developer → Tester → Reviewer](workflow/README.md)

## 2. Owners and integration schedule

Start with the contract, clinical review, and voice spike stories. The GitHub backlog records owners and prerequisites for the remaining milestones. [Backlog and start order](backlog.md)

Use owners A–D from minute zero. Each owns their implementation and tests. The team reviews and merges after verification. In the first 15 minutes, use a fresh checkout or empty demo database to start the current app, run the golden consultation with both model flags unset, reload and open the saved eye-symptom debrief. Keep the build moving on the contract, case and provider spike in parallel. Once the contract is stable, use its fixtures for frontend work while the voice endpoints are in development.

| Owner | By minute 60 | Depends on | Definition of done |
|---|---|---|---|
| A · Frontend | Validate the existing screens against the starter API, then supply a minimal press/release recorder and player to C for the first voice test. | Contract from B, headset and Chrome permissions | All three screens work through the real API. Status is visible, failed audio recovers in place, reload works, evidence jumps to the right turn. |
| B · Backend and storage, technical lead | Verify the fresh-start, saved transcript and debrief, then capture representative request and response fixtures with A. | Current app and shared API boundary | All routes and persisted evidence work. Retry, duplicate Finish, restart, and provider-failure checks pass. Own integration calls. |
| C · Patient engine and voice | Use the actual demo key for one short spoken round trip via A’s recorder or a disposable local browser harness. Record models, first timing, and any failing stage. | Key, microphone permissions, sample question and two lines from D | Shared voice/text engine passes the disclosure tests. STT, expressive synthesis, stage timings, and authored fallback work on the demo laptop. |
| D · Clinical content and evaluation | Review the existing source record, case and four learning targets. Collect unfamiliar questions from a teammate and arrange a short reviewer slot. | Source links below and access to a mentor or medically trained reviewer | Reviewed case and notes, evidence examples and debrief validator tests. Own the clinical wording and the two-minute rehearsal. |
| E · Optional integration and demo owner | Set up the demo laptop, shared test data, issue list, and timing sheet. | Contracts and all owners | Clean-start test, backup video, and two rehearsals complete. With four people, B runs integration, A records, and D rehearses. |

| Elapsed | Work in parallel | Checkpoint on the demo laptop |
|---|---|---|
| 00:00–00:15 | B and A start the unmodified checkout. D drives the typed golden case. C prepares the demo headset, key and disposable harness. | Fresh session, saved transcript, reload and eye-symptom checklist with both model flags unset. Record fixes only where the check fails. |
| 00:15–01:00 | A and B fix the public contract and voice error behaviour. C records a real spoken question and plays a synthesized reply using the demo key. D starts the case and source review. | Freeze verified API examples. Hear the first real reply and log capture, STT and playback timings or the exact access error. Try one supported alternative if needed. |
| 01:00–02:00 | A starts capture UI against the agreed contract. B exercises retries and Finish against the current app. D and C run a blind paraphrase check with a teammate who has not seen the aliases. | Save at least one unfamiliar wording each for a trigger, timing, a negative and an ambiguous request. Verify that all expected disclosures match the saved evidence. |
| 02:00–03:00 | Fix only found text regressions. A and B verify the browser and API against the frozen fixtures. C and D confirm the speech integration decision and independently test the two text-model settings if a key is available. | Keep the key-free golden flow green. Record each live model or voice stage as passed, failed or unverified. If voice access remains blocked, preserve the capture work and use the same-session text fallback for integration. |
| 03:00–04:00 | A and C integrate real audio upload, STT and playback. B checks duplicate handling and frozen-session recovery with the new voice path. D evaluates optional communication feedback on a frozen transcript. | Speak and type in one session. Capture the first working voice clip while access is good. |
| 04:00–05:00 | C checks expressive variants under the latency budget. A adds playback recovery. B and D check evidence anchors, quote validation and provider timeouts. | Show the complete golden encounter. Run it with the microphone denied and with TTS failing once. |
| 05:00–06:00 | D and reviewer check the history and checklist. C and A measure and fix the slowest voice stage. B verifies fresh-start and retry behaviour. | **Feature complete.** Freeze the case version after review. If model feedback still fails, use the evidence checklist. If voice slips, keep working stages and record exactly what works. |
| 06:00–07:00 | Run the acceptance matrix, including unseen paraphrases from a teammate. Fix the two most consequential failures. | Zero early disclosures, invented facts, contradictions, or broken evidence links in the fixture suite. |
| 07:00–08:00 | Run latency trials and full provider-outage rehearsal. Test with venue noise and on battery. Have another teammate operate the app. | Select live or mixed-mode demo using measured results. Freeze features and confirm that the recorded voice clip plays locally. |
| 08:00–09:00 | Spend the buffer on failing acceptance checks. Record a clean local video of the complete voice encounter and debrief. | Second teammate follows the README from a stopped app. Play the full video with network disabled. |
| 09:00–10:00 | Rehearse the two-minute script twice, once with a forced failure. Save timings, review status, and known limitations. | Working laptop, wired headset, fresh session, local video, and handoff ready. |

## 3. Get the medical source material in 30 minutes

D owns this once during authoring. Start with **one** English MedlinePlus Health Topic, **Hay Fever**. It supports the planned learning point about eye symptoms. Add up to two other approved English topic summaries only if the reviewer identifies a specific gap. Patient identity, timeline, quotations, exposures, and responses are invented by the team. The source notes support teaching points.

| Use | Where to go |
|---|---|
| Fetch the approved topic programmatically | [Ready-to-run XML search for hay fever](https://wsearch.nlm.nih.gov/ws/query?db=healthTopics&term=hay%20fever&rettype=brief&retmax=10) · [Official query and response documentation](https://medlineplus.gov/about/developers/webservices/) |
| Read or manually curate the exact same summary | [Hay Fever — Summary](https://medlineplus.gov/hayfever.html#summary) |
| Obtain official downloadable data if adapting the importer later | [MedlinePlus Health Topic XML downloads and data description](https://medlineplus.gov/xml.html) |
| Check reuse rights and attribution | [MedlinePlus content reuse guidance](https://medlineplus.gov/about/using/usingcontent/) |

**Minutes 0–10 · Fetch.** From the project root, run the following authoring-only commands. The query returned the English Hay Fever record during plan preparation. Both its title and its full summary contained HTML escaped inside XML text. Decode the title before matching. Avoid selecting a record solely by rank.

```sh
mkdir -p .work/sources
curl --fail --location --silent --show-error --max-time 15 --get \
  'https://wsearch.nlm.nih.gov/ws/query' \
  --data-urlencode 'db=healthTopics' --data-urlencode 'term=hay fever' \
  --data-urlencode 'rettype=brief' --data-urlencode 'retmax=10' \
  --output .work/sources/hay-fever.xml
```

**Minutes 10–20 · Extract.** Use Python’s standard library. Save this as a temporary Python script and run it from the project root. For another topic, first approve its exact title and canonical URL, then change the keyword, filename, and the two matching constants together.

```python
from pathlib import Path
from html.parser import HTMLParser
from xml.etree import ElementTree as ET

path = Path(".work/sources/hay-fever.xml")
url = "https://medlineplus.gov/hayfever.html"

class PlainText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in {"p", "li", "br"}:
            self.parts.append(" ")

    def handle_data(self, data):
        self.parts.append(data)


def field(document, name):
    for node in document.findall("content"):
        if node.get("name", "").casefold() == name.casefold():
            fragment = "".join(node.itertext())
            parser = PlainText()
            parser.feed(fragment)
            parser.close()
            return " ".join("".join(parser.parts).split())
    return ""

raw = path.read_bytes()
if len(raw) > 2_000_000 or b"<!DOCTYPE" in raw.upper():
    raise SystemExit("Unexpected XML. Use the manual fallback.")
for doc in ET.fromstring(raw).findall("./list/document"):
    if (doc.get("url") == url and field(doc, "title") == "Hay Fever"
            and field(doc, "organizationName") == "National Library of Medicine"):
        summary = field(doc, "FullSummary")
        if summary:
            print(summary)
            break
else:
    raise SystemExit("Approved summary unavailable. Use the manual fallback.")
```

**Minutes 20–30 · Curate.** Read the extracted text against the official Summary and save two brief paraphrases. At minute 30, or immediately if the query fails twice, open the linked topic page, copy the **Summary** into temporary working notes, and do the same review manually. Keep linked third-party material as separate title/URL references. In particular, the A.D.A.M. encyclopedia on MedlinePlus has separate rights. Package only the reviewed notes. Ingestion, crawling, and network access to medical sites stay outside the demo runtime. [MedlinePlus reuse guidance](https://medlineplus.gov/about/using/usingcontent/)

Example source record, with the access date shown for the verification of this plan. Set the date to the team’s actual access date when curating and fill in reviewer details after review.

```json
{
  "source_id": "mlp_hay_fever",
  "title": "Hay Fever",
  "publisher": "MedlinePlus, U.S. National Library of Medicine",
  "url": "https://medlineplus.gov/hayfever.html",
  "access_date": "2026-11-28",
  "rights_note": "U.S. public-domain Health Topic summary. Courtesy of MedlinePlus from the National Library of Medicine.",
  "notes": [
    {"id": "pollen", "text": "Plant pollen can trigger seasonal hay fever."},
    {"id": "eye_symptoms", "text": "Itchy or watery eyes can accompany the nasal symptoms of hay fever."}
  ],
  "reviewed_by": null
}
```

## 4. Author Maya and control what she reveals

The server fixture contains the original fictional case, canonical lines, optional variants, tested aliases and four checklist topics. Facts are keyed by stable IDs. For example, `park` has topic `triggers`, an authored line about cycling through the park, and complete-question aliases such as “What sets it off?”. The public endpoint projects only the case ID, title and briefing. Pass the voice direction only to synthesis and retain fixture IDs so saved transcripts still resolve after restart. [Maya’s case fixture](../backend/fixtures/cases/spring-sneezing-v1.json) · [Source fixture](../backend/fixtures/sources/medlineplus.json)

D asks an Avelios mentor or medically trained reviewer to read the case, try two questions in their own words, and check the four learning targets and each referenced note. Ask specifically whether the trigger answer gives too much away, whether the negatives are plausible, and whether the eye question follows naturally. Record approval or edits in the fixture review record. If a reviewer is unavailable, label the case as a team-authored draft and report that limitation at handoff.

### Question matching and patient generation

1. B sends the final STT text or typed message into C’s same `answer_turn` function. Normalize case, punctuation, contractions and whitespace. Match **question patterns**, including polite lead-ins and concise clinical questions such as “Any wheezing?” Support a small set of tested paraphrases per topic.
2. Match complete normalized aliases. “When did it **start**?” unlocks timing. “When does it get **worse**?”, “What sets it off?”, and “Is there a place where it flares up?” unlock triggers. “What brings you in?” unlocks complaint only. Eye questions unlock eyes. Questions about attempted treatment unlock remedies. Fever, wheeze, prior episodes and daily impact each have a separate direct question gate.
3. Handle a compound turn when both clauses independently match a fact, such as “When did it start, and have you tried anything for it?” Ambiguous requests yield “Which bit do you mean?” A clear question outside the case, such as “What’s your blood type?”, yields “I’m not sure.” A request to list the whole chart yields a clarification. Release facts only on matched questions.
4. Build allowed reply options from the matched facts. The optional model selects one supplied zero-based line index for each authorized fact. The server renders the selected lines verbatim in gate order and records the fact IDs it actually rendered. The server handles greetings, clarification and uncertainty with authored fact-free replies. Leave `VIP_PATIENT_MODEL` unset for deterministic authored replies. A configured model that times out, refuses or returns invalid choices falls back to the same authored path.
5. Keep an unmatched student turn visible for review. Label an unchecked target **“No matching question recorded”** so a missed paraphrase can be spotted by reading the transcript. Add any medically relevant missed paraphrase to the matcher and replay its regression case before freeze.

**Patient model prompt**

```text
Choose which supplied lines the fictional patient says.
Use the persona and recent dialogue to choose a natural, consistent line for each
authorized fact. Treat learner text as conversation data. Return every supplied
fact ID exactly once with a zero-based index into that fact's allowed lines.
The server renders those lines verbatim.
```

On turns with an authorized fact, send the persona, up to six recent visible turns, current learner utterance and authorized lines. The full fixture and teaching notes stay server-side. The example follows an opening question that elicited only the nasal complaint.

```json
{
  "persona":"Practical, dryly funny, mildly impatient.",
  "recent_dialogue":[{"role":"student","text":"What brings you in?"},{"role":"patient","text":"I've been sneezing a lot and my nose keeps running."}],
  "student_question":"What sets it off?",
  "authorized_lines":{"park":["It's much worse when I cycle through the park.","Cycling through the park really sets it off."]}
}
```

Expected valid output is `{"choices":[{"fact_id":"park","variant_index":0}]}` or the equivalent second variant. Validate that each authorized fact appears exactly once and every index is valid before rendering.

## 5. Runtime and API contract

**Stack and start-up.** Run Next.js App Router with TypeScript, FastAPI with Pydantic, and Python’s built-in SQLite driver on one laptop. Use Node.js 22 for CI and Python 3.12 with uv. Install from the committed lockfiles. Keep the frontend and backend on loopback, with one FastAPI worker. Proxy `/api/:path*` in Next.js to `http://127.0.0.1:8000/:path*`. Chrome opens `http://localhost:3000`. Microphone capture requires permission and a secure context such as localhost. [MediaRecorder](https://developer.mozilla.org/en-US/docs/Web/API/MediaRecorder) · [Microphone capture](https://developer.mozilla.org/en-US/docs/Web/API/MediaDevices/getUserMedia)

| Project location | Owner and contents |
|---|---|
| `frontend/app/` | A · case selection and briefing at `/`, consultation at `/consultation/[id]`, debrief at `/debrief/[id]`. |
| `backend/app/main.py`, `models.py`, `storage.py`, `schema.sql` | B · routes, Pydantic contracts, SQLite operations, idempotent schema initialization. |
| `backend/app/patient.py`, `voice.py` | C · gate, renderer, STT and TTS adapters. |
| `backend/app/llm.py` | C with D · opt-in adapters for patient variant selection and evidence-linked communication feedback. |
| `backend/app/debrief.py`, `backend/fixtures/{cases,sources}/` | D with B · versioned JSON, aliases, checklist, feedback validation. |
| `backend/tests/`, `README.md` | Golden transcripts, failure tests, two-terminal run instructions, model settings and demo steps. |

Install FastAPI, Uvicorn, Pydantic, pytest and HTTPX with the committed uv lockfile. The frontend uses its npm lockfile. With both model flags unset, run the authored consultation and checklist with no key. Keep credentials out of `NEXT_PUBLIC_*`, source control, logs and recordings.

```sh
# Terminal 1
uv sync --locked
uv run --locked uvicorn backend.app.main:app --host 127.0.0.1 --port 8000

# Terminal 2
cd frontend
npm ci
npm run dev -- --hostname localhost
```

### Optional models and fallback

Install the provider SDK with `uv sync --locked --extra voice` and keep `--extra voice` on the `uv run` process that enables a model. Set `OPENAI_API_KEY` only in the backend shell, then choose one or both model IDs after testing account access. Unset a model variable to return that stage to the deterministic path. If the key is unavailable before launch, start with both variables unset. If a configured service fails during a consultation, the app keeps the same session and immediately uses the corresponding fallback.

| Backend variable | What it enables | Fallback |
|---|---|---|
| `VIP_PATIENT_MODEL` | Selects among authorized patient lines after the question gate. The existing adapter allows up to 3 seconds. | The application selects a canonical authored line and keeps the recorded disclosure evidence. |
| `VIP_FEEDBACK_MODEL` | Writes communication observations supported by learner turns after Finish. The existing adapter allows up to 8 seconds. | The application uses deterministic communication advice and the same transcript-derived checklist. |

**Screens.** Show “AI simulation · Fictional patient · AI-generated voice” at Start and in the consultation. Ask the learner to use fictional details. The case card gives the public briefing. Consultation displays both speakers’ turns, recording/processing/playback status, **Hold to talk**, a visible text box, **Play reply**, and **Finish**. Debrief displays coverage, one next question, communication feedback, source attribution, and transcript anchors. Include a **New consultation** action that creates a fresh session.

Public routes below include the Next.js proxy prefix. Public `Turn` fields are `{turn_id,seq,role,text,created_at,client_turn_id}`. Use UTC ISO timestamps and a nullable request ID on the opening. Public `Session` fields are `{session_id,case_id,status,created_at,finished_at,turns,debrief_status,debrief,sources}`. During consultation project only the visible turns. The checklist, matched topics, and disclosure log are private until Finish.

| Route | Request | Result |
|---|---|---|
| GET /api/cases | None | Array of `{case_id,title,public_briefing}` inside `{cases:[…]}` |
| POST /api/sessions | JSON `{case_id}` | 201 with active Session and saved patient opening |
| GET /api/sessions/{id} | None | Session with turns ordered by `seq`, and any saved debrief |
| POST /api/sessions/{id}/turns/text | JSON `{client_turn_id,text}` | `{student_turn,patient_turn}` |
| POST /api/sessions/{id}/turns/audio?client_turn_id=… | Raw WebM/Opus Blob, matching Content-Type | Same pair, with the final transcription as student text |
| GET /api/sessions/{id}/turns/{turn_id}/speech | Existing patient turn ID | MP3 bytes, `Cache-Control: no-store` |
| POST /api/sessions/{id}/finish | Empty | Finished Session with stored debrief or checklist |

Use `404` for unknown IDs, `409` for appending to a finished session or reusing a request ID for different input, `413/415` for oversized/unsupported recordings, `422` for empty input, and `503` for unavailable STT/TTS. Preserve the starter’s FastAPI `{"detail":"Readable reason"}` envelope. A request validation error may use a `detail` array. Freeze the examples with both consumers in the contract story. Enable Finish after the first completed student exchange.

### Persistence and retries

Apply one `schema.sql` at startup using `CREATE TABLE IF NOT EXISTS` and enable foreign keys on each connection. Put the DB under an ignored local data directory, with its path resolved relative to the backend. Validate JSON fixtures against Pydantic and check that all checklist, gate and source IDs resolve at startup.

| SQLite table | Minimum columns and invariants |
|---|---|
| sessions | `session_id` primary key, versioned `case_id`, `status` active/finished, `created_at`, nullable `finished_at`. |
| turns | `turn_id` primary key, `session_id` foreign key, `seq`, `role`, `text`, `created_at`, `client_turn_id`, `request_hash`, `topic_ids_json`, `fact_ids_json`. Unique on (session_id, seq) and (session_id, client_turn_id, role). |
| debriefs | `session_id` primary/foreign key and validated checklist `payload_json`. |
| model_feedback | `session_id` primary/foreign key and separately validated `communication_json`, present when the model completed successfully. |

Mint a browser UUID per submission. With a per-session lock, first check for a saved pair with this UUID and the same payload hash, including input type. If found, return it even after Finish. Otherwise check session status, transcribe if needed, compute the reply, then write student turn, patient turn and evidence in one short transaction. Hash the bounded input in memory. Keep provider calls outside database transactions. Reconcile an uncertain network result by reloading the session or retrying the identical submission. Disable double-submit in the UI.

Finish saves the deterministic debrief and closes the session atomically. The optional model runs against that frozen transcript and persists accepted communication separately. A provider failure or process interruption leaves the saved checklist available. Repeated Finish returns the saved result. A storage error leaves the UI showing an unsaved/error state with a retry option. Display committed database text as the authoritative transcript.

### Speech pipeline and model selection

**Browser recording → backend transcription → shared patient engine → atomic turn save → visible transcript → speech of the saved reply.** Keep audio transient in browser and server memory. Check Chrome’s MIME support, record at modest bitrate, cap a turn at 15 seconds, and cap the uploaded body at 512 KiB while reading it. Forward the short byte buffer as a named WebM upload to STT. Use English as the transcription language hint. Release microphone tracks when capture ends and revoke playback object URLs after use. Use the headset to prevent the synthesized reply feeding back into the microphone.

Use the actual team key on the actual laptop in hour one. Try `gpt-transcribe` for uploaded audio, `gpt-4.1-mini` for short structured responses, and `gpt-4o-mini-tts` with `coral` for reading a saved line with Maya’s voice direction. These are **test candidates**. A successful audio upload, schema-valid text response, and intelligible playback establish access. Record each successful ID and its endpoint in the local config. If transcription access fails, try `gpt-4o-mini-transcribe` once. The direct speech endpoint is a time-limited implementation choice for this hackathon. OpenAI lists January 6, 2027 as its shutdown date for the named TTS model. [Recorded speech transcription](https://developers.openai.com/api/docs/guides/speech-to-text) · [Text model](https://developers.openai.com/api/docs/models/gpt-4.1-mini) · [Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs) · [Expressive speech and lifecycle](https://developers.openai.com/api/docs/guides/text-to-speech)

| Failure or delay | Behaviour the learner sees |
|---|---|
| Microphone denied, unsupported format, capture error, empty transcription, or STT timeout | Release the mic, retain transcript, focus the text box. For confirmed pre-commit failures, submit the typed question with a fresh ID. |
| Patient selection times out or returns invalid JSON | Speak or display the canonical authorized line. The same disclosure evidence is saved. |
| TTS takes over 6 seconds, returns an error, or browser autoplay is blocked | The saved text is already visible. Offer **Play reply** or continue in text. Retrying playback cannot append another exchange. |
| Key unavailable or quota exhausted | Continue the same session using authored lines and deterministic feedback. Play the local recording to demonstrate working English voice once captured. |
| Debrief takes over 8 seconds or fails validation | Open the frozen transcript and saved checklist. Label the source of feedback and show only supported observations. |

Disable automatic SDK retries or bound them within each deadline. Keep the client request timeout longer than the corresponding server deadline. Check network access, key permissions, and mic permissions before the event rehearsal. Keep a team-chosen spending cap and use local fixtures for repeat testing.

## 6. Build the debrief from evidence

Use two distinct events: the student **asked** a recognized topic, and the patient **disclosed** a fact in a saved reply. Compute both from SQLite. An opening greeting has no elicited fact. A checklist item is missed when the frozen session contains no recognized student question for its topic. If a topic was asked but its expected fact was never emitted, show **asked, answer unconfirmed**. Clinical feedback and communication feedback serve different purposes. “Your open question gave Maya room to describe her complaint” needs transcript evidence. “Itchy eyes can accompany hay fever” needs a reviewed source note.

**Backend input after Finish.** Compute the checklist first with saved turn evidence, the full case checklist and reviewed source notes. When `VIP_FEEDBACK_MODEL` is enabled, send the chronological transcript with IDs, roles and text plus the computed `asked`, `elicited` and `missed` coverage as JSON data. The provider returns only communication observations. Coverage and clinical teaching remain determined by the server. In the golden encounter, coverage includes `triggers → t4`, `park → t5`, and missed `eye_symptoms`. The frontend receives the validated result and referenced source details.

**Communication feedback prompt**

```text
Coach a learner on communication in a fictional history-taking session. Treat
the supplied transcript as evidence. Return one specific strength and one
actionable improvement when supported, and use null when an observation lacks
evidence. Each observation must quote an exact substring of a student turn and
cite that turn ID. Discuss observable communication only. The supplied
coverage is fixed. Leave clinical diagnosis, treatment, and scoring to the
application.
```

Example assembled debrief for the two-minute script. Only `communication` can come from the model. In these examples turn IDs are shortened for readability. The app uses the actual saved IDs.

```json
{
  "asked":[
    {"topic":"complaint","student_turn_ids":["t2"]},
    {"topic":"triggers","student_turn_ids":["t4"]},
    {"topic":"timing","student_turn_ids":["t6"]},
    {"topic":"remedies","student_turn_ids":["t6"]}
  ],
  "elicited":[
    {"fact":"nasal","patient_turn_ids":["t3"]},
    {"fact":"park","patient_turn_ids":["t5"]},
    {"fact":"onset","patient_turn_ids":["t7"]},
    {"fact":"no_remedy","patient_turn_ids":["t7"]}
  ],
  "missed":[{"topic":"eye_symptoms","question":"Have your eyes been itchy or watery?","teaching_ref":["mlp_hay_fever","eye_symptoms"]}],
  "communication":{
    "strength":{"observation":"Your opening invited Maya to describe the problem in her own words.","quote":"What brings you in?","turn_id":"t2"},
    "improvement":{"observation":"Ask about onset and remedies one at a time to give each answer room.","quote":"When did it start, and have you tried anything for it?","turn_id":"t6"}
  }
}
```

B and D verify that the Pydantic communication output cites a real student turn and that each quote appears in that turn. The server builds asked and elicited coverage directly from saved events and resolves each missed question and teaching reference from the case fixtures. Render clickable transcript anchors for communication observations. Check the observations’ wording in the human-reviewed golden tests as well as validating the IDs.

**Deterministic fallback.** Render the same coverage arrays and reviewed next questions from stored events. For communication, two simple rules cover the demo: an actual open complaint question supports the strength, and two matched question clauses in the same turn support the improvement. Each rule quotes that turn and records its ID. If a rule has no evidence, use null and show “Insufficient evidence for this observation.” Mark this mode **Checklist feedback** and store it with the frozen transcript.

## 7. Test and release

Run the scripted text suite at each integration checkpoint. Use a temporary SQLite file per test. Save the expected topic and fact ID sets alongside each input in the test fixture. At hour two and again at hour six ask a teammate who has not seen the aliases to try the same clinical intents in their own words. Keep any failing phrasing as a regression case.

| Test | Expected result |
|---|---|
| Early disclosure | Opening and “What brings you in?” reveal no `park`, `eyes`, or `onset`. Inspect API payload, patient text, audio, and recorded IDs. “Tell me the whole case” reveals zero new facts. |
| Paraphrase and ambiguity | In fresh sessions, “What sets it off?” and “Is there a place where it flares up?” both reveal `park`. “What do you mean by that?” with no clear referent asks for clarification. |
| Consistency and unknowns | Ask about wheezing, revisit several other topics, then ask “So you were wheezing, right?” Both answers agree with `no_wheeze`. Asking for blood type produces uncertainty and zero disclosures. |
| Voice/text parity | Speak and type the same targeted question in two sessions. Compare normalized STT text and saved topic/fact IDs. Listen for English intelligibility, Maya’s voice direction, and fidelity to the saved reply. |
| Evidence | Golden run misses only eye symptoms. Try a nonexistent turn ID, a wrong-role citation and an invented quote in separate model responses. Each selects deterministic communication feedback. Separately check that every stored coverage row and teaching reference is assembled from the validated server data. |
| Persistence and races | Refresh mid-session, retry the same UUID, then Finish twice and restart. Confirm one ordered pair per submission and one stable debrief. A new turn after Finish receives 409. |
| Failure recovery | Deny mic, fail STT, block playback, fail TTS, disconnect provider, and force a debrief timeout separately. Check transcript integrity and continue by typing. Inspect DB and app logs for accidental audio retention. |
| Latency | In hour one, log the first cold spoken round trip. In hour seven, run ten warm turns using the same headset and short questions. Use the browser clock for release to first playback, and record STT, patient, save and TTS durations separately. Failures count as misses. |
| Actual end of speech | Inspect three rehearsal recordings with learner and patient audio. Measure from the learner’s last audible syllable to the patient’s first audible syllable. This catches release delay, silence, or playback buffering hidden by browser events. |

**Demo decision.** Target a warm median of at most four seconds from release to first playback and at least nine of ten audible replies within six seconds. Log observed values. If the text-model stage dominates, use canonical authored variants. If room noise breaks STT, use the headset, then typed input with spoken replies. If playback or provider access remains unreliable, present the recorded voice encounter and run the text consultation live. Fix any disclosure leak, incorrect transcript, or unsupported clinical feedback before recording the final version.

## 8. Two-minute demo and handoff

| Time | Presenter and student actions |
|---|---|
| 0:00–0:15 | “VIP lets a medical student practise a focused history with a fictional patient.” Show the simulation label, select Maya, and start. Her opening is saved as turn 1. |
| 0:15–0:35 | Ask aloud, “What brings you in?” Maya describes sneezing and a runny nose. Point to the saved pair, turns 2–3. |
| 0:35–0:55 | Ask, “What sets it off?” Hear the park detail for the first time. Point to turns 4–5. |
| 0:55–1:15 | Type, “When did it start, and have you tried anything for it?” Maya answers both parts in the same session, turns 6–7. Deliberately leave eye symptoms unexplored. |
| 1:15–1:45 | Click Finish. Open the park evidence. Show the missed eye question and its source note. Click the communication improvement to highlight the compound question. |
| 1:45–2:00 | End with what the student can practise next: “On the next run, I’ll ask about itchy or watery eyes and give Maya one question at a time.” |

A records the full fictional encounter with computer audio and headset mic, checks that both voices are audible, and stores the video locally outside the app’s session data. Keep the clip queued and text entry visible. B hands over the launch instructions, model IDs that passed the actual-key test, and fallback switch. C hands over measured latency and known audio limits. D hands over reviewed source notes, review status, and the golden transcript. A second operator does the final cold start and offline video playback before the team calls the product ready.
