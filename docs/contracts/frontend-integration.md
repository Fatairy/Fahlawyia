# Use the VIP API from the frontend

Use relative `/api` URLs in browser code. Next.js proxies them to FastAPI. Run the text starter with the existing setup instructions, or serve the fixtures below from a mock before a voice endpoint is available. [Local setup](../../README.md#run-locally) · [API contract](vip-v1.md)

## Run the existing text flow

The current `frontend/lib/api.ts` exports the calls below. Generate a new ID when the learner starts a new submission. Retain that ID while retrying the same text.

```ts
const session = await api.start("spring-sneezing-v1", "student");
const requestId = crypto.randomUUID();
const pair = await api.exchange(session.session_id, requestId, "What sets it off?");
const saved = await api.session(session.session_id, new AbortController().signal);
const finished = await api.finish(session.session_id);
```

Append the student and patient turns from `pair` by `turn_id` and display them in `seq` order. The session GET response supplies the saved transcript after reload. Use the debrief evidence IDs to link each observation to the matching transcript turn. Prefer `display_text` for an elicited fact, with the cited patient turn as a fallback for older sessions. A debrief may be null, so check that it exists before reading its fields.

Once the session loads, use its saved `participant_role` to decide whether to show the doctor guide. For a doctor session, call `api.caseGuide(session.session_id, signal)` when the guide opens. The server returns `403` for a student session.

## Mock responses during development

| Action | Status and fixture |
|---|---|
| Submit a typed or recorded trigger question | `200` with [turn-pair.json](../../contracts/vip-v1/turn-pair.json) |
| Fetch or finish the completed session | `200` with [session.json](../../contracts/vip-v1/session.json) |

Use these fixtures as raw response bodies, with their existing field names. The same patient turn ID appears in the saved session and the debrief’s park-trigger evidence. For a full live exercise, use the separate request fixture and curl examples. [Endpoint testing](../endpoint-testing.md)

```sh
npm --prefix frontend ci
node contracts/vip-v1/check-frontend.mjs
```

The check compiles both fixtures against the current TypeScript client types without editing the frontend.

## Wire recording and playback when the voice routes land

1. Record a WebM/Opus clip of up to 15 seconds and check that it fits the 512 KiB upload limit. On release, create a UUID and retain it with the blob until the submission outcome is known.
2. POST the raw blob to `/api/sessions/{id}/turns/audio?client_turn_id={uuid}`. Use the recorder’s `audio/webm` or `audio/webm;codecs=opus` MIME type. Send the blob itself as the request body.
3. On success, render the returned `TurnPair` through the same path as typed input. Request speech using the committed patient turn ID.
4. Fetch `/api/sessions/{id}/turns/{patient_turn_id}/speech`. Read the success body as a blob and play it with an object URL. Revoke the URL after playback or when replacing the reply. A replay requests speech for the same saved turn.
5. If a known audio failure happened before a turn was committed, offer text input with a new submission ID. For an uncertain upload outcome, retry the same bytes under the same ID or reload. If playback fails, leave the saved answer visible and allow typing.

```ts
const route = "/api/sessions/" + encodeURIComponent(sessionId);
const upload = await fetch(
  route + "/turns/audio?" + new URLSearchParams({ client_turn_id: recordingId }),
  { method: "POST", headers: { "Content-Type": blob.type }, body: blob }
);
if (!upload.ok) {
  const error = await upload.json().catch(() => null);
  const message = typeof error?.detail === "string" ? error.detail : "Recording could not be submitted.";
  throw new Error(message);
}
const pair = await upload.json();
// Render the saved pair before attempting synthesis.
appendSavedPair(pair);

try {
  const reply = await fetch(route + "/turns/" + encodeURIComponent(pair.patient_turn.turn_id) + "/speech");
  if (!reply.ok) throw new Error("Speech request failed.");
  // Pass this URL to the audio player and revoke it on replacement or disposal.
  const audioUrl = URL.createObjectURL(await reply.blob());
  showReplyPlayer(audioUrl);
} catch {
  showTextFallback();
}
```

The existing starter produces `not_started`, `checklist`, and `ready` debrief statuses. A future implementation may introduce `pending`. A client adding that status should show progress while keeping the saved transcript available. Use `checklist` for deterministic feedback and `ready` for validated model-assisted observations. [Status and error reference](vip-v1.md)
