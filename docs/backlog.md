# VIP GitHub backlog

Start with the three stories in the first row of the table. The API contract fixes the public boundary for later work. Case review and the actual-key voice spike can proceed alongside it. GitHub’s **Blocked by** links track the prerequisites for each later story. [Open VIP stories](https://github.com/Fatairy/Fahlawyia/issues?q=is%3Aissue+is%3Aopen+label%3A%22user+story%22)

| When | Issue and primary owner | Requires |
|---|---|---|
| Start | [#1 Freeze the frontend and backend API contract](https://github.com/Fatairy/Fahlawyia/issues/1) · Backend<br>[#2 Review Maya’s case, sources, and disclosure tests](https://github.com/Fatairy/Fahlawyia/issues/2) · Clinical<br>[#3 Prove speech provider access and measure the first round trip](https://github.com/Fatairy/Fahlawyia/issues/3) · Patient and voice | These three can start together |
| Implement | [#4 Implement bounded transcription and saved-reply speech](https://github.com/Fatairy/Fahlawyia/issues/4) · Patient and voice<br>[#5 Add push-to-talk and same-session text fallback](https://github.com/Fatairy/Fahlawyia/issues/5) · Frontend | #1 for both. Use its fixtures to develop and test the browser work before the live endpoints are ready |
| Verify feedback | [#6 Add validated communication feedback with checklist fallback](https://github.com/Fatairy/Fahlawyia/issues/6) · Clinical | #1 and #2. Start with the opt-in adapters already in the repository and verify evidence validation and fallback before changing storage |
| Integrate | [#7 Verify the integrated voice and text consultation](https://github.com/Fatairy/Fahlawyia/issues/7) · Integration | #2, #3, #4 and #5. The saved checklist covers the initial demo while #6 is in progress |
| Rehearse | [#8 Rehearse and package the two-minute demo](https://github.com/Fatairy/Fahlawyia/issues/8) · Integration | #7 |

Every story includes an owner label, implementation boundaries, a **File templates** section with paths and starter shapes, and acceptance criteria. A teammate can claim the issue with their GitHub account once the team has agreed who holds the role. The issue body carries the contract and prerequisites to the Planner. The PR carries the implementation, test evidence, and review decision. [Issue workflow](workflow/README.md) · [New issue template](../.github/ISSUE_TEMPLATE/vip-task.md)

From the repository root with an authenticated GitHub CLI, load a specific story by its exact title or number. `--next` selects the earliest unassigned ready story. Add `--role` to filter by the corresponding `owner: …` label. Use the exact title or number to resume an assigned story.

```sh
uv run --locked python scripts/issue_context.py "VIP 01 · Freeze the frontend and backend API contract"
uv run --locked python scripts/issue_context.py --next
uv run --locked python scripts/issue_context.py --next --role frontend
```

Frontend and backend both consume the fixtures from #1. When a later issue requires a contract change, update the shared fixture and both consumers in the same PR or agree on a short compatibility window with both owners. Preserve existing text behaviour while introducing the audio endpoints.
