import json
import subprocess

from scripts import issue_context


def issue(number, title, dependencies="None", state="open", **details):
    return {
        "number": number,
        "title": title,
        "state": state,
        "body": f"## Dependencies\n\n{dependencies}\n\n## File templates\n\n- app.py — stub",
        "html_url": f"https://github.com/sample/vip/issues/{number}",
        "assignees": [],
        **details,
    }


def fake_github(monkeypatch, pages, single_issues=None, native=None):
    responses = {
        ("repo", "view", "--json", "nameWithOwner"): {"nameWithOwner": "sample/vip"},
        ("api", "--paginate", "--slurp", "repos/sample/vip/issues?state=open&per_page=100"): pages,
    }
    for item in [*sum(pages, []), *(single_issues or [])]:
        responses[("api", f"repos/sample/vip/issues/{item['number']}")] = item
        path = f"repos/sample/vip/issues/{item['number']}/dependencies/blocked_by?per_page=100"
        responses[("api", "--paginate", "--slurp", path)] = [(native or {}).get(item["number"], [])]

    def gh(command, *, capture_output, text, check, timeout):
        assert command[0] == "gh"
        response = responses.get(tuple(command[1:]))
        if response is None:
            raise subprocess.CalledProcessError(1, command, stderr="issue unavailable")
        return subprocess.CompletedProcess(command, 0, stdout=json.dumps(response))

    monkeypatch.setattr(issue_context.subprocess, "run", gh)


def test_exact_title_reads_all_pages_and_ignores_pull_requests(monkeypatch, capsys):
    fake_github(
        monkeypatch,
        [[issue(1, "Wire voice playback", pull_request={})], [issue(4, "Wire voice", assignees=[{"login": "owner"}])]],
    )

    assert issue_context.main(["Wire voice"]) == 0
    output = capsys.readouterr().out
    assert "sample/vip#4" in output
    assert "@owner" in output
    assert "app.py — stub" in output


def test_duplicate_title_asks_for_an_issue_number(monkeypatch, capsys):
    fake_github(monkeypatch, [[issue(1, "Wire voice"), issue(4, "Wire voice")]])

    assert issue_context.main(["Wire voice"]) == 1
    assert "#1, #4. Use an issue number." in capsys.readouterr().err


def test_number_uses_live_dependency_state_and_reports_unknown(monkeypatch, capsys):
    task = issue(4, "Wire voice", "- [x] #1\n- [ ] #2\n- [ ] #3")
    abandoned = issue(2, "Abandoned", state="closed", state_reason="not_planned")
    fake_github(monkeypatch, [], [task, issue(1, "In progress"), abandoned])

    assert issue_context.main(["#4", "--repo", "sample/vip"]) == 2
    output = capsys.readouterr().out
    assert "Readiness: blocked or needs clarification" in output
    assert "/issues/1) — open" in output
    assert "/issues/2) — closed as not planned" in output
    assert "#3 — status unavailable" in output


def test_next_picks_lowest_ready_issue_with_file_templates(monkeypatch, capsys):
    completed = issue(1, "Audio stub", state="closed", state_reason="completed")
    blocked = issue(2, "Playback", "- [ ] #8")
    ready = issue(3, "Transcription", "- [ ] #1")
    no_template = issue(4, "Unplanned", body="## Dependencies\nNone")
    fake_github(monkeypatch, [[issue(8, "Future"), ready, blocked, no_template]], [completed])

    assert issue_context.main(["--next"]) == 0
    assert "sample/vip#3" in capsys.readouterr().out


def test_next_skips_assigned_issues_and_can_include_them(monkeypatch, capsys):
    assigned = issue(1, "Assigned", assignees=[{"login": "owner"}])
    unassigned = issue(2, "Unassigned")
    fake_github(monkeypatch, [[assigned, unassigned]])

    assert issue_context.main(["--next"]) == 0
    assert "sample/vip#2" in capsys.readouterr().out
    assert issue_context.main(["--next", "--include-assigned"]) == 0
    assert "sample/vip#1" in capsys.readouterr().out


def test_next_filters_by_owner_label_and_keeps_number_order(monkeypatch, capsys):
    fake_github(monkeypatch, [[
        issue(3, "Later UI", labels=[{"name": "owner: frontend"}]),
        issue(1, "Backend", labels=[{"name": "owner: backend"}]),
        issue(2, "First UI", labels=[{"name": "owner: frontend"}]),
    ]])

    assert issue_context.main(["--next", "--role", "Owner: FRONTEND"]) == 0
    assert "sample/vip#2" in capsys.readouterr().out


def test_exact_issue_number_resumes_assigned_issue(monkeypatch, capsys):
    assigned = issue(1, "Assigned", assignees=[{"login": "owner"}])
    fake_github(monkeypatch, [], [assigned])

    assert issue_context.main(["1"]) == 0
    assert "@owner" in capsys.readouterr().out


def test_missing_dependency_metadata_is_not_ready(monkeypatch, capsys):
    task = issue(2, "Unplanned", body="## File templates\nNone")
    fake_github(monkeypatch, [[task]])

    assert issue_context.main(["Unplanned"]) == 2
    assert "Add a Dependencies section" in capsys.readouterr().out


def test_native_blocker_and_owner_label_are_reported(monkeypatch, capsys):
    task = issue(4, "Wire voice", labels=[{"name": "owner: frontend"}])
    fake_github(monkeypatch, [[task]], native={4: [issue(6, "Native blocker")]})

    assert issue_context.main(["Wire voice"]) == 2
    output = capsys.readouterr().out
    assert "Owner role: owner: frontend" in output
    assert "/issues/6) — open" in output
