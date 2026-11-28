"""Print a GitHub issue handoff for the next VIP workflow role."""

import argparse
import json
import re
import subprocess
import sys


def gh_json(*args):
    try:
        result = subprocess.run(
            ["gh", *args], capture_output=True, text=True, check=True, timeout=30
        )
        return json.loads(result.stdout)
    except FileNotFoundError:
        raise ValueError("GitHub CLI is unavailable. Use the manual issue handoff.") from None
    except subprocess.TimeoutExpired:
        raise ValueError("GitHub CLI timed out. Retry or use the manual issue handoff.") from None
    except subprocess.CalledProcessError as error:
        raise ValueError(error.stderr.strip() or "GitHub CLI request failed.") from None
    except json.JSONDecodeError:
        raise ValueError("GitHub CLI did not return a JSON response.") from None


def section(body, title):
    sections = re.split(r"(?m)^##[ \t]+", body)
    for block in sections[1:]:
        heading, _, content = block.partition("\n")
        if heading.strip().casefold() == title.casefold():
            return content.strip()
    return ""


def dependencies(body):
    content = section(body, "Dependencies")
    if content.lower().rstrip(".") in {"none", "- none"}:
        return []
    if not content:
        raise ValueError("Add a Dependencies section with issue numbers or None.")
    numbers = []
    for line in filter(str.strip, content.splitlines()):
        item = re.fullmatch(r"\s*- \[[ xX]\] #([1-9][0-9]*)\s*", line)
        if item is None:
            raise ValueError("Use one '- [ ] #123' entry per dependency in the same repository.")
        number = int(item.group(1))
        if number not in numbers:
            numbers.append(number)
    return numbers


class RepositoryIssues:
    def __init__(self, repository):
        self.endpoint = f"repos/{repository}/issues"
        self.cache = {}

    def get(self, number):
        if number not in self.cache:
            self.cache[number] = gh_json("api", f"{self.endpoint}/{number}")
        issue = self.cache[number]
        if "pull_request" in issue:
            raise ValueError(f"#{number} is a pull request. Use an issue number.")
        return issue

    def open(self):
        pages = gh_json("api", "--paginate", "--slurp", f"{self.endpoint}?state=open&per_page=100")
        issues = [issue for page in pages for issue in page if "pull_request" not in issue]
        self.cache.update((issue["number"], issue) for issue in issues)
        return sorted(issues, key=lambda issue: issue["number"])

    def dependency_status(self, issue):
        body = issue.get("body") or ""
        try:
            numbers = dependencies(body)
        except ValueError as error:
            return False, [str(error)]
        if not section(body, "File templates"):
            return False, ["Add a File templates section."]

        items = []
        ready = True
        endpoint = f"{self.endpoint}/{issue['number']}/dependencies/blocked_by?per_page=100"
        try:
            native_pages = gh_json("api", "--paginate", "--slurp", endpoint)
        except ValueError:
            return False, ["GitHub dependency links could not be verified."]

        predecessors = {entry["html_url"]: entry for page in native_pages for entry in page}
        for number in numbers:
            try:
                predecessor = self.get(number)
            except ValueError:
                ready = False
                items.append(f"#{number} — status unavailable")
                continue
            predecessors[predecessor["html_url"]] = predecessor

        for url, predecessor in predecessors.items():
            number = predecessor["number"]
            state = predecessor["state"]
            reason = predecessor.get("state_reason")
            completed = state == "closed" and reason in {None, "completed"}
            ready = ready and completed
            label = f"closed as {reason.replace('_', ' ')}" if state == "closed" and not completed else state
            items.append(f"[#{number}]({url}) — {label}")
        return ready, items or ["None."]


def select_issue(issues, query):
    if re.fullmatch(r"#?[1-9][0-9]*", query):
        issue = issues.get(int(query.lstrip("#")))
        if issue["state"] != "open":
            raise ValueError(f"Issue #{issue['number']} is closed.")
        return issue
    matches = [issue for issue in issues.open() if issue["title"] == query]
    if len(matches) == 1:
        return matches[0]
    if matches:
        numbers = ", ".join(f"#{issue['number']}" for issue in matches)
        raise ValueError(f"Multiple open issues have that exact title: {numbers}. Use an issue number.")
    raise ValueError("No open issue has that exact title. Check the title or use an issue number.")


def owner_labels(issue):
    return [label["name"] for label in issue.get("labels", []) if label["name"].casefold().startswith("owner: ")]


def print_handoff(repository, issue, ready, details):
    owners = ", ".join(f"@{user['login']}" for user in issue.get("assignees", []))
    labels = ", ".join(owner_labels(issue))
    print(f"# {repository}#{issue['number']} · {issue['title']}\n")
    print(f"- Issue: {issue['html_url']}")
    print(f"- Owner role: {labels or 'Unspecified'}")
    print(f"- GitHub assignees: {owners or 'Unassigned'}")
    print(f"- Readiness: {'ready' if ready else 'blocked or needs clarification'}")
    print("\n## Live dependency status\n")
    for detail in details:
        print(f"- {detail}")
    print("\n## Next handoff\n")
    if ready:
        print("Planner confirms scope and acceptance checks, then hands off to Developer. See docs/workflow/README.md.")
    else:
        print("Planner records the dependency or missing detail before assigning implementation.")
    print(f"\n## Issue body\n\n{(issue.get('body') or '').rstrip()}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("issue", nargs="?", help="Open issue number or exact title")
    selection.add_argument("--next", action="store_true", help="Earliest ready, unassigned issue")
    parser.add_argument("--role", help="With --next, match an owner label, for example frontend")
    parser.add_argument("--include-assigned", action="store_true", help="With --next, also consider assigned issues")
    parser.add_argument("--repo", help="GitHub owner/repo, defaulting to the current checkout")
    args = parser.parse_args(argv)
    if not args.next and (args.role is not None or args.include_assigned):
        parser.error("--role and --include-assigned apply to --next. Use the issue title or number to resume work.")
    try:
        repository = args.repo or gh_json("repo", "view", "--json", "nameWithOwner")["nameWithOwner"]
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
            raise ValueError("Use owner/repo for --repo.")
        issues = RepositoryIssues(repository)
        if args.next:
            role = args.role.strip().casefold().removeprefix("owner:").strip() if args.role is not None else None
            for issue in issues.open():
                if issue.get("assignees") and not args.include_assigned:
                    continue
                if role is not None and f"owner: {role}" not in {label.casefold() for label in owner_labels(issue)}:
                    continue
                ready, details = issues.dependency_status(issue)
                if ready:
                    print_handoff(repository, issue, ready, details)
                    return 0
            raise ValueError("No ready issue matches the selection. Use its title or number to resume an issue.")
        issue = select_issue(issues, args.issue)
        ready, details = issues.dependency_status(issue)
        print_handoff(repository, issue, ready, details)
        return 0 if ready else 2
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
