# Fahlawyia · Virtual Interview Patient

VIP is a history-taking practice tool for medical students. The starter runs an English, typed consultation with Maya, a fictional patient. It saves the transcript in SQLite and produces an evidence-linked debrief when the learner finishes.

The backend supports a doctor workspace for setting up and publishing fictional cases. Published case summaries appear in the existing case list, and consultations use the selected case. [Case authoring endpoints and payload](docs/case-authoring.md) · [Patient creation and scoring endpoints](docs/patient-scoring-api.md) · [Knowledge catalog and feedback fields](docs/knowledge-catalog.md)

## Run locally

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and Node.js 22. From the repository root, start the API in one terminal.

```sh
uv python install
uv sync --locked
uv run --locked uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Start the frontend in a second terminal.

```sh
cd frontend
npm ci
npm run dev -- --hostname localhost
```

Open [VIP on localhost](http://localhost:3000). The frontend proxies API requests to FastAPI on port 8000. Set `VIP_API_URL` in the frontend process if you run FastAPI on a different port. Set `VIP_DB_PATH` in the backend process if you want a separate session database. A local text run uses authored replies and deterministic feedback without an API key. [Voice setup](docs/voice.md)

## Test the endpoints

Use the fictional [JSON fixture](examples/endpoint-test-data.json) with the [curl examples](docs/endpoint-testing.md). With the API running in key-free mode, run the full exercise from the repository root.

```sh
uv run --locked python scripts/smoke_endpoints.py
```

## Enable the two model stages

The patient model runs during the consultation. The server checks what the learner asked, then sends the relevant case facts, patient persona, and recent dialogue. The model writes a reply and a second model call checks the draft against the authorized facts. The feedback model runs after Finish and receives the saved transcript and recorded coverage. The server verifies each feedback quote against its cited student turn.

To opt in, install the provider SDK from the existing extra and supply your API key in the server environment. Configure either or both model IDs. The values below are examples to verify with your key.

```sh
uv sync --locked --extra voice
export VIP_PATIENT_MODEL=gpt-4.1-mini
export VIP_FEEDBACK_MODEL=gpt-5-mini
uv run --locked --extra voice uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Set `OPENAI_API_KEY` in the backend environment before starting. Unset the key and both model variables for key-free testing. With only the key set, the voice provider's configured text model can write and check patient replies. A failed or rejected generation falls back to the authored reply. The FastAPI log records `patient_reply mode=generated` or `mode=authored_fallback` for matched questions with a model configured. Use fictional practice data. [OpenAI Docs for Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs)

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
