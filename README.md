# Fahlawyia · Virtual Interview Patient

VIP is a history-taking practice tool for medical students. The starter runs an English, typed consultation with Maya, a fictional patient. It saves the transcript in SQLite and produces a separate checklist debrief with links to supporting turns.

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

Open [VIP on localhost](http://localhost:3000). The frontend proxies API requests to FastAPI on port 8000. Set `VIP_API_URL` in the frontend process if you run FastAPI on a different port. Set `VIP_DB_PATH` in the backend process if you want a separate session database. The starter uses authored replies and deterministic feedback, so a local run needs no API key. To talk to Maya by voice, see [Voice](docs/voice.md).

To try the golden consultation, ask “What brings you in?”, then “What sets it off?”, then “When did it start, and have you tried anything for it?” Choose **Finish**. The debrief should show when Maya disclosed the park detail and flag eye symptoms as a missed topic.

## Start a task

Use the [ten-hour implementation plan](docs/VIP-10-hour-build-plan.md) for the remaining product work, case authoring, and demo criteria. Use the [four-role workflow](docs/workflow/README.md) to hand work from Planner to Developer to Tester to Reviewer. Each role guide works as a checklist or a prompt. Continue from the recorded plan, commit and evidence when switching people or agents. [Ordered GitHub backlog](docs/backlog.md) · [Pull request template](.github/pull_request_template.md)

With an authenticated GitHub CLI, load an issue by number or exact title from the repository root. The command prints its full body, assignees, and live dependency status. Pass that handoff and the role guide to the person or agent implementing the issue. Use the GitHub browser or a connected GitHub tool for the same handoff if the CLI is unavailable. [Issue workflow and templates](docs/workflow/README.md#start-from-a-github-issue)

```sh
uv run --locked python scripts/issue_context.py "Exact issue title"
uv run --locked python scripts/issue_context.py 123
uv run --locked python scripts/issue_context.py --next
```

| Area | Starter responsibility |
|---|---|
| `frontend/app/` | Learner briefing, consultation, and separate debrief. |
| `backend/app/` | FastAPI contracts, question matching, saved turns, and checklist feedback. |
| `backend/fixtures/` | Original case, disclosure gates, and source notes. Use fictional data. |
| `backend/tests/` | API smoke coverage using temporary SQLite databases. |
| `scripts/issue_context.py` | Read-only GitHub issue lookup and dependency handoff. |
| `.github/workflows/checks.yml` | Backend tests and frontend build checks on pushes and pull requests. |

The plan covers speech input and playback, model-assisted feedback, clinical review, and headset rehearsal as subsequent work. The optional Python voice SDK can be installed with `uv sync --locked --extra voice` when implementing provider adapters.

## Verify changes

Run the backend tests from the root and the frontend checks from its directory.

```sh
uv run --locked pytest
cd frontend
npm ci
npm run typecheck
npm run build
```
