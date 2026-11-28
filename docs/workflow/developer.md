# Developer

Start from the ready GitHub issue, its file templates, and the planner’s acceptance checks. Confirm the issue ID in your handoff. Implement the smallest complete change through the project’s normal entry points. Keep disclosure decisions on the server and use the existing local fixture and API conventions for project changes. Raise a contract or scope change with the planner so the tester receives the updated checks.

Copy this prompt and replace the bracketed text.

```text
Act as the VIP developer for [task and acceptance checks]. Read the relevant
code and build plan. Implement the task on a feature branch. Run the affected
checks and record their results. Hand the tester the exact commit, changed
behavior, setup details, test commands, and any remaining limitations.
```

Include the changed files, command outcomes, and a small reproducible example in the handoff. If a tester reports a failure, reproduce it, update the change, and identify the new commit and checks to rerun. [Workflow overview](README.md)
