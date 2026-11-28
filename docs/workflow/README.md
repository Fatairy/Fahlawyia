# Planner → Developer → Tester → Reviewer

Use this workflow for one deliverable at a time. The team can run several deliverables in parallel when the planner identifies independent file ownership and a shared interface. Keep each deliverable’s handoffs together in its issue, pull request, or team handoff document. [Ten-hour build plan](../VIP-10-hour-build-plan.md) · [Local setup](../../README.md)

Any teammate or agent can take a role. Use the role guide as a checklist for a person or copy its prompt into the agent your team chooses. The Markdown task, repository, and recorded evidence are the inputs for each handoff.

## Start from a GitHub issue

From the repository root, load the issue by its exact title or number. The command uses an authenticated GitHub CLI to read the issue, show its owner label and assignees, and check both GitHub’s dependency links and the prerequisites named in the issue body. [Install the GitHub CLI](https://cli.github.com/) · [Authenticate](https://cli.github.com/manual/gh_auth_login)

```sh
uv run --locked python scripts/issue_context.py "VIP 01 · Freeze the frontend and backend API contract"
uv run --locked python scripts/issue_context.py 1
uv run --locked python scripts/issue_context.py --next
uv run --locked python scripts/issue_context.py --next --role frontend
```

Use `--repo Fatairy/Fahlawyia` when you need to identify the remote explicitly. With `--next`, the command chooses the lowest-numbered unassigned open issue whose prerequisites are complete and whose body includes a `File templates` section. Use `--role frontend` to match the `owner: frontend` GitHub label. Owner labels identify delivery workstreams. Each issue still follows the four-role handoff. Add `--include-assigned` to deliberately consider already claimed issues. Look up an exact title or number when resuming an assigned issue or when team priorities differ. If a predecessor is still open, inaccessible, or closed as not planned, the named lookup prints the handoff as blocked and exits with status 2. For duplicate titles, use the issue number.

Give the issue handoff to a teammate or paste this starting prompt into any agent. Replace the bracketed text.

```text
Work on [exact GitHub issue title or #number] in [owner/repository]. Fetch the
full issue body and verify its dependency status. Read the linked build-plan
section and inspect the repository. Follow docs/workflow/README.md. As Planner,
confirm the scope and checks. For a ready issue, act as Developer and complete
the task on a feature branch within the file boundaries. Run the acceptance
checks and record the commit and evidence for the Tester and Reviewer. If the
issue is blocked, report the prerequisite and wait. Leave the merge decision
with the repository maintainers.
```

If the CLI is unavailable, open the issue in GitHub or fetch its full body through a connected GitHub tool. Include its number and URL, assignees, and current dependency states when passing the text to the next role. To pick the earliest ready issue manually, inspect unassigned open issues by ascending issue number and apply the same owner and dependency checks.

## Write an issue handoff

Use the [VIP task issue template](../../.github/ISSUE_TEMPLATE/vip-task.md). The planner records the user-visible outcome, relevant build-plan section, expected files, reproducible acceptance checks, and any prerequisite issues before implementation. Use these exact headings for machine-readable selection.

```markdown
## Dependencies

- [ ] #123

## File templates

- `backend/app/voice.py` — add the audio adapter with a callable that accepts
  bounded audio bytes and returns final transcript text.
- `backend/tests/test_voice.py` — include an invalid-upload case and a provider-timeout case.
```

Use `None` on its own line for a section with no entries. GitHub issue numbers in `Dependencies` refer to this repository. Keep the body and GitHub’s **Blocked by** links in sync. The live issue state is authoritative even when the checkbox has already been ticked. File templates describe the expected path, responsibility, and starter structure. Treat them as proposed implementation boundaries and reconcile them with the actual checkout in the Planner step. [Backlog and start order](../backlog.md)

## How to run it

1. **Planner** reads the issue, current project, and [build plan](../VIP-10-hour-build-plan.md). They confirm or refine the outcome, acceptance checks, dependencies, file templates, and fallback. [Planner guide](planner.md)
2. **Developer** implements the ready task on a feature branch and records the changed files, relevant decisions, and checks run. Include the source issue in the pull request. [Developer guide](developer.md)
3. **Tester** runs the acceptance checks against the exact commit and records pass, fail, or blocked for each check. A failure goes back to the developer with reproduction steps. Retest the updated commit and any affected flow. [Tester guide](tester.md)
4. **Reviewer** reads the diff, the plan, and the test evidence. Approve or request changes with an actionable issue and its impact. Return code issues to the developer, evidence gaps to the tester, and scope changes to the planner. When the commit changes, refresh any affected evidence before completing review. [Reviewer guide](reviewer.md)

Use the [pull request template](../../.github/pull_request_template.md) as the shared record. If one person covers several roles, complete the handoffs in order and have a teammate review the final change when available. The repository maintainers make the merge decision after review.

## Resume with a different agent or teammate

1. Update the shared record with the active role, issue or pull request, branch and latest commit, and the acceptance checks still open. If work is uncommitted, include the working directory and a brief summary of the diff or share the patch with the next person. The next agent loads that issue by number or exact title to pick up the same assignment.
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
