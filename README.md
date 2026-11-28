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

## Test the endpoints

Use the fictional [JSON fixture](examples/endpoint-test-data.json) with the [curl examples](docs/endpoint-testing.md). With the patient model enabled, run the full exercise from the repository root. The automated backend tests exercise the same routes with simulated providers and require no key.

```sh
uv run --locked python scripts/smoke_endpoints.py
```

## Enable the two model stages

The patient model generates the opening greeting and every new consultation reply. The server matches learner questions to authorized case facts and gives the model only those facts, the patient persona, and recent dialogue. A separate model call checks the draft. If a verified reply is unavailable, the API returns a retryable `503` and saves no exchange. GPT-6.2 Sol generates communication feedback after Finish using the saved transcript and recorded coverage. The server verifies each feedback quote against its cited student turn.

Set model overrides in the backend environment if needed. The values below are examples to verify with your key.

```sh
uv sync --locked --extra voice
export VIP_PATIENT_MODEL=gpt-4.1-mini
export VIP_FEEDBACK_MODEL=gpt-6.2-sol
uv run --locked --extra voice uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Set `OPENAI_API_KEY` before starting. If `VIP_PATIENT_MODEL` is unset, patient generation uses the OpenAI model list configured by `VIP_LLM_MODEL`. To run with checklist feedback only, set `VIP_FEEDBACK_MODEL=`. The FastAPI log records model and token usage for Responses API requests. Use fictional practice data. [OpenAI Docs for Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs)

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
