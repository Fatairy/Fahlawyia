# Tester

Check out the developer’s exact commit. Run the [shared checks](README.md#shared-checks) and try the acceptance examples through the relevant API or browser flow. Include a negative case when a change affects selective disclosure, persistence, or transcript attribution.

Copy this prompt and replace the bracketed text.

```text
Act as the VIP tester for [task] at [commit]. Read the planner's acceptance
checks and reproduce them with the developer's setup. For each check, record
the command or steps, expected and observed behavior, and pass, fail, or
blocked. For failures include the smallest reproducible example and its impact.
Return failures to the developer and send the verified evidence to the reviewer.
```

Record the tested commit and environment with the evidence. For browser or audio results, include the browser, microphone, and whether the run used a live provider or the offline path. Rerun affected checks after a fix. [Workflow overview](README.md)
