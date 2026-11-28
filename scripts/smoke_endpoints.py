"""Run the fictional consultation fixture against a running VIP API."""

import argparse
import json
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def send(base_url, method, route, expected_status, payload=None):
    body = json.dumps(payload).encode() if payload is not None else None
    request = Request(
        base_url + route,
        data=body,
        method=method,
        headers={"Content-Type": "application/json"} if body is not None else {},
    )
    try:
        with urlopen(request, timeout=35) as response:
            status = response.status
            content = json.load(response)
    except HTTPError as error:
        with error:
            status = error.code
            content = json.load(error)
    if status != expected_status:
        raise AssertionError(f"{method} {route}: expected {expected_status}, received {status}: {content}")
    print(f"{method} {route} → {status}")
    return content


def run(base_url, data):
    def call(method, route, status, payload=None):
        return send(base_url, method, route, status, payload)

    assert call("GET", "/health", 200) == {"status": "ok"}
    cases = call("GET", "/cases", 200)["cases"]
    public_case = next(case for case in cases if case["case_id"] == data["session"]["case_id"])
    assert {"case_id", "title", "public_briefing"} <= public_case.keys()
    assert {"disease", "disease_id", "facts"}.isdisjoint(public_case)

    negative = data["negative_examples"]
    call("POST", "/sessions", 404, negative["unknown_case"])
    session = call("POST", "/sessions", 201, data["session"])
    route = f"/sessions/{session['session_id']}"
    assert session["status"] == "active" and session["debrief"] is None
    assert [turn["role"] for turn in session["turns"]] == ["patient"]
    call("POST", f"{route}/finish", 409)
    call("POST", f"{route}/turns/text", 422, negative["blank_turn"])

    exchanges = []
    for turn in data["turns"]:
        pair = call("POST", f"{route}/turns/text", 200, turn["request"])
        reply = pair["patient_turn"]["text"].casefold()
        assert reply.strip(), turn["name"]
        assert all(value.casefold() not in reply for value in turn["reply_omits"]), turn["name"]
        exchanges.append(pair)

    trigger_index = data["expected_debrief"]["trigger_evidence_turn_index"]
    retry = call("POST", f"{route}/turns/text", 200, data["turns"][trigger_index]["request"])
    assert retry == exchanges[trigger_index]
    call("POST", f"{route}/turns/text", 409, negative["conflicting_retry"])
    active = call("GET", route, 200)
    assert active["status"] == "active" and active["consultation_feedback"] is None
    assert len(active["turns"]) == 1 + 2 * len(exchanges)

    finished = call("POST", f"{route}/finish", 200)
    assert finished["status"] == "finished"
    assert finished["turns"] == active["turns"]
    expected = data["expected_debrief"]
    assert finished["feedback_status"] in {"checklist", "ready"}
    feedback = finished["consultation_feedback"]
    assert [item["topic_name"] for item in feedback["topics_asked_about"]] == expected["asked_topics"]
    assert [item["topic"] for item in feedback["topics_to_review"]] == expected["missed_topics"]
    revealed_facts = {item["patient_fact_id"]: item for item in feedback["patient_facts_revealed"]}
    assert set(revealed_facts) == set(expected["elicited_facts"])
    replies = {pair["patient_turn"]["turn_id"]: pair["patient_turn"]["text"] for pair in exchanges}
    for fact in revealed_facts.values():
        assert fact["patient_statement"] and any(
            fact["patient_statement"] in replies[turn_id] for turn_id in fact["patient_reply_turn_ids"]
        )
    assert revealed_facts[expected["trigger_fact"]]["patient_reply_turn_ids"] == [retry["patient_turn"]["turn_id"]]
    assert call("POST", f"{route}/finish", 200) == finished
    call("POST", f"{route}/turns/text", 409, negative["late_turn"])
    assert call("GET", route, 200) == finished
    print("Endpoint smoke passed, including disclosure, retries, and evidence-linked feedback.")


def main():
    default_fixture = Path(__file__).resolve().parents[1] / "examples" / "endpoint-test-data.json"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--fixture", type=Path, default=default_fixture)
    args = parser.parse_args()
    try:
        run(args.base_url.rstrip("/"), json.loads(args.fixture.read_text(encoding="utf-8")))
    except URLError as error:
        raise SystemExit(f"Could not reach the VIP API at {args.base_url}: {error.reason}") from error


if __name__ == "__main__":
    main()
