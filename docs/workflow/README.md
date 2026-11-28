# Planner → Developer → Tester → Reviewer

Use this workflow for one deliverable at a time. The team can run several deliverables in parallel when the planner identifies independent file ownership and a shared interface. Keep each deliverable’s handoffs together in its issue, pull request, or team handoff document. [Ten-hour build plan](../VIP-10-hour-build-plan.md) · [Local setup](../../README.md)

Any teammate or agent can take a role. Use the role guide as a checklist for a person or copy its prompt into the agent your team chooses. The Markdown task, repository, and recorded evidence are the inputs for each handoff.

## How to run it

1. **Planner** reads the feature request, current project, and [build plan](../VIP-10-hour-build-plan.md). They write a small task with a defined outcome, acceptance checks, dependencies, and a fallback if the delivery time slips. [Planner guide](planner.md)
2. **Developer** implements the task on a feature branch and records the changed files, relevant decisions, and checks run. A pull request can carry the handoff. [Developer guide](developer.md)
3. **Tester** runs the acceptance checks against the exact commit and records pass, fail, or blocked for each check. A failure goes back to the developer with reproduction steps. Retest the updated commit and any affected flow. [Tester guide](tester.md)
4. **Reviewer** reads the diff, the plan, and the test evidence. Approve or request changes with an actionable issue and its impact. Return code issues to the developer, evidence gaps to the tester, and scope changes to the planner. When the commit changes, refresh any affected evidence before completing review. [Reviewer guide](reviewer.md)

Use the [pull request template](../../.github/pull_request_template.md) as the shared record. If one person covers several roles, complete the handoffs in order and have a teammate review the final change when available.

## Resume with a different agent or teammate

1. Update the shared record with the active role, issue or pull request, branch and latest commit, and the acceptance checks still open. If work is uncommitted, include the working directory and a brief summary of the diff or share the patch with the next person.
2. Give the next agent or teammate the role guide, the relevant build-plan section, the shared record, and the latest test results. Ask them to inspect the named commit and current diff before resuming the open check.
3. Append the new evidence and next action to the same record. If the commit or acceptance checks change, record the change and rerun affected checks.

## Shared checks

From the repository root, install the locked dependencies and run the backend checks. Then check the frontend from its directory.

```sh
uv sync --locked
uv run pytest
cd frontend
npm ci
npm run typecheck
npm run build
```

Run the normal browser flow for changes that affect a learner’s interaction. Use the gate and evidence tests that apply to the task. Mark a voice or model check as blocked when it needs a key or hardware unavailable to the tester and include the device or credential needed to finish it.

## Example handoff

**Task** · A typed follow-up about symptom triggers should reveal Maya’s park detail. A broad opening keeps it hidden.

| Role | Handoff |
|---|---|
| Planner | Define two cases in fresh sessions. “What brings you in?” keeps the park detail hidden. “What sets it off?” reveals it and associates the fact with the saved patient turn. |
| Developer | Add the reviewed wording to the gate fixture, exercise the text endpoint, and record the final commit and test command. |
| Tester | Run both cases and refresh each consultation. Record the observed reply and verify the debrief links the elicited fact to the patient turn in the targeted case. |
| Reviewer | Check that the backend authorizes only the trigger fact for the targeted prompt and that the test covers premature disclosure. Record the decision on the commit tested. |
