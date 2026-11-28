# Planner

Read the full [issue handoff](README.md#start-from-a-github-issue), the [ten-hour build plan](../VIP-10-hour-build-plan.md), and the current implementation. Confirm the dependency status and file templates. Write one task narrow enough to verify before its integration checkpoint. Identify the user-visible outcome and acceptance conditions before assigning work. If the task affects several owners, agree on the contract and file boundaries first.

Copy this prompt and replace the bracketed text.

```text
Act as the VIP planner for [feature request]. Read the build plan and inspect
the relevant current code. Produce a task with the user outcome, scope, an
owner, dependencies, touched interfaces, implementation steps, observable
acceptance checks, and the time checkpoint and fallback. Flag assumptions
that a developer or tester needs to verify. Hand the task to the developer.
```

The handoff includes a task title, input and expected output for each acceptance check, and the relevant plan section. When evidence shows the requirement needs to change, revise the task and tell the developer and tester which checks changed. [Workflow overview](README.md)
