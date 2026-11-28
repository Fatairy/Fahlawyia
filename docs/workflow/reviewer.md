# Reviewer

Read the proposed diff, acceptance checks, and tester’s evidence for the commit under review. Check that behavior works along the intended path, that failures preserve the transcript where applicable, and that patient responses and debrief claims remain consistent with the server’s evidence. Confirm the patch advances the build plan and stays within the task scope.

Copy this prompt and replace the bracketed text.

```text
Act as the VIP reviewer for [task and commit]. Review the diff against the
planner's acceptance checks and the tester's report. Verify that the report
covers the reviewed commit. Report actionable findings with location, impact,
and the behaviour to correct. Record approve or changes requested. Send code
findings to the developer, evidence gaps to the tester, and scope questions
to the planner.
```

Record which commit you approved and any limitations the demo operator should know. Recheck changed lines and affected evidence if fixes land after review. [Workflow overview](README.md)
