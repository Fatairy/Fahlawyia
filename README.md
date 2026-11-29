# Fahlawyia · Virtual Interview Patient

VIP is a history-taking practice tool for medical students. The starter runs an English, typed consultation with Maya, a fictional patient. It saves the transcript in SQLite and produces an evidence-linked debrief when the learner finishes.

The backend supports a doctor workspace for setting up and publishing fictional cases. Published case summaries appear in the existing case list, and consultations use the selected case. [Case authoring endpoints and payload](docs/case-authoring.md) · [Patient creation and scoring endpoints](docs/patient-scoring-api.md) · [Knowledge catalog and feedback fields](docs/knowledge-catalog.md)

## Run locally

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and Node.js 22. Set `OPENAI_API_KEY` in the backend terminal, then start the API from the repository root.

```sh
uv python install
uv sync --locked --extra voice
uv run --locked --extra voice uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Start the frontend in a second terminal.

```sh
cd frontend
npm ci
npm run dev -- --hostname localhost
```

The frontend proxies API requests to FastAPI on port 8000. Set `VIP_API_URL` in the frontend process if you run FastAPI on a different port. Set `VIP_DB_PATH` in the backend process if you want a separate session database. Both typed and spoken consultations require an OpenAI key. [VIP on localhost](http://localhost:3000) · [Voice setup](docs/voice.md)

## Enable patient avatars

Install the image and video dependencies (including a bundled FFmpeg) into the uv environment:

```bash
uv sync --extra voice --extra avatar
uv run --extra voice --extra avatar uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Without uv, `pip install -r backend/requirements-avatar.txt` installs the same packages.

Set `HF_TOKEN` in `.env` using a Hugging Face access token with Inference Providers permission. See `.env.example` for the model and provider settings. Load `.env` into the backend process as usual and restart the backend. The student patient cards request 512 × 512 portraits on first view and reuse the cached PNGs on subsequent visits. Cards show initials if an image is unavailable.

## Enable talking patient video

Install the avatar dependencies above. The backend uses `ffmpeg` from PATH if present, otherwise the copy bundled with `imageio-ffmpeg`. Set
`PRUNA_API_KEY` in the backend environment and restart it. The interview uses Pruna's
`p-video-2-pro-avatar` at 480p for patient replies. It sends the generated patient portrait and
saved reply text to Pruna, which supplies both the motion and the audio. The app caches each
reply video and limits playback to 10 seconds. You can turn off automatic video playback
using **Patient Video** in the interview. Pruna bills generation separately.

A render starts after a new patient reply is saved, or when **Play** is selected for an
uncached reply. The app keeps the previous video frame visible while the new clip renders.
Each Pruna prediction attempt saves its visual and voice instructions under
`backend/.data/patient-videos/prompts/` by default. Replaying a cached clip uses the existing
video without starting a new prediction.

## Test the endpoints

Use the fictional [JSON fixture](examples/endpoint-test-data.json) with the [curl examples](docs/endpoint-testing.md). With the patient model enabled, run the full exercise from the repository root. The automated backend tests exercise the same routes with simulated providers and require no key.

```sh
uv run --locked python scripts/smoke_endpoints.py
```

## Enable the two model stages

GPT-5.4 mini generates the opening greeting and consultation replies. The server matches learner questions to authorized case facts and supplies only those facts, the patient persona, and relevant dialogue. Repeated questions can produce fresh wording while preserving the facts. A separate model call checks the draft. If a verified reply is unavailable, the API returns a retryable `503` and saves no exchange. GPT-6.2 Sol generates evidence-linked communication feedback after Finish. [GPT-5.4 mini](https://developers.openai.com/api/docs/models/gpt-5.4-mini)

Set model overrides in the backend environment if needed. The values below are examples to verify with your key.

```sh
uv sync --locked --extra voice
export VIP_PATIENT_MODEL=gpt-5.4-mini
export VIP_FEEDBACK_MODEL=gpt-6.2-sol
uv run --locked --extra voice uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Set `OPENAI_API_KEY` before starting. Set `VIP_PATIENT_MODEL` to select a different model. If it is unset and you supply a `VIP_LLM_MODEL` list, the patient uses that ordered list. To run with checklist feedback only, set `VIP_FEEDBACK_MODEL=`. The FastAPI log records model and token usage for Responses API requests. Use fictional practice data. [OpenAI Docs for Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs)

## Live voice and personas

The browser opens a consultation WebSocket. Select **Speak** to stream microphone audio and **Stop Speaking** to submit the turn. The server saves the completed exchange and renders the reply with GPT-Realtime-2.1 mini. The student can switch to text if microphone input is unavailable. In **Doctor → Persona and voice**, combine archetypes and set a voice, accent, pace, and expression when creating a patient. [Voice setup and WebSocket protocol](docs/voice.md)

## Start a task

Use the [frontend views and API handoff](docs/frontend-views.md) to map exposed endpoints to screens, forms, and controls.

Use the [ten-hour implementation plan](docs/VIP-10-hour-build-plan.md) for the remaining product work, case authoring, and demo criteria. Use the [four-role workflow](docs/workflow/README.md) to hand work from Planner to Developer to Tester to Reviewer. Each role guide works as a checklist or a prompt. Continue from the recorded plan, commit and evidence when switching people or agents. [Ordered GitHub backlog](docs/backlog.md) · [Pull request template](.github/pull_request_template.md)

With an authenticated GitHub CLI, load an issue by number or exact title from the repository root. The command prints its full body, assignees, and live dependency status. Pass that handoff and the role guide to the person or agent implementing the issue. Use the GitHub browser or a connected GitHub tool for the same handoff if the CLI is unavailable. [Issue workflow and templates](docs/workflow/README.md#start-from-a-github-issue)

```sh
uv run --locked python scripts/issue_context.py "Exact issue title"
uv run --locked python scripts/issue_context.py 123
uv run --locked python scripts/issue_context.py --next
uv run --locked python scripts/issue_context.py --next --role frontend
```

| Area | Starter responsibility |
|---|---|
| `frontend/app/` | Learner briefing, consultation, and separate debrief. |
| `backend/app/` | FastAPI contracts, question matching, saved turns, and checklist feedback. |
| `backend/fixtures/` | Original fictional case, disclosure gates, and disease catalog snapshot. |
| `backend/tests/` | API smoke coverage using temporary SQLite databases. |
| `scripts/issue_context.py` | Read-only GitHub issue lookup and dependency handoff. |
| `.github/workflows/checks.yml` | Backend tests and frontend build checks. |

The plan covers live-key verification, clinical review, and headset rehearsal.

## Verify changes

Run the backend tests from the root and the frontend checks from its directory.

```sh
uv run --locked pytest
cd frontend
npm ci
npm run typecheck
npm run build
```
