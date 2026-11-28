import re
from collections.abc import Iterable

from .cases import diagnosis_key
from .models import (
    CaseFile,
    ConsultationFeedback,
    DiagnosisMatchMethod,
    QuestionTechnique,
    RecordedTurn,
    ScoreBreakdown,
    ScoreComponent,
)
from .patient import question_key


OPEN_QUESTION = re.compile(
    r"^(?:what|how|tell me|describe|was|wie|erzählen sie|beschreiben sie)\b"
)
DIAGNOSIS_JOINERS = re.compile(r"[-\u2010\u2011\u2012\u2013]")


def _grade_key(label: str) -> str:
    return diagnosis_key(DIAGNOSIS_JOINERS.sub(" ", label.rstrip(".").replace("’", "'")))


def _one_edit(guess: str, expected: str) -> bool:
    if len(guess) == len(expected):
        changed = [index for index, pair in enumerate(zip(guess, expected)) if pair[0] != pair[1]]
        if len(changed) == 1:
            return True
        if len(changed) == 2:
            first, second = changed
            return second == first + 1 and guess[first:second + 1] == expected[first:second + 1][::-1]
        return False
    if abs(len(guess) - len(expected)) != 1:
        return False
    longer, shorter = sorted((guess, expected), key=len, reverse=True)
    mismatch = next((index for index, pair in enumerate(zip(longer, shorter)) if pair[0] != pair[1]), len(shorter))
    return longer[:mismatch] + longer[mismatch + 1:] == shorter


def _minor_typo(guess: str, expected: str) -> bool:
    guess_words, expected_words = guess.split(), expected.split()
    if len(guess_words) != len(expected_words):
        return False
    changes = [(actual, target) for actual, target in zip(guess_words, expected_words) if actual != target]
    if len(changes) != 1:
        return False
    actual, target = changes[0]
    # Protect short abbreviations, numbers, and qualifiers such as type 1 vs type 2.
    return len(target) >= 5 and actual.isalpha() and target.isalpha() and _one_edit(actual, target)


def match_diagnosis(case: CaseFile, diagnosis: str, catalog: Iterable[str]) -> DiagnosisMatchMethod:
    if case.disease is None:
        return "none"
    guess = _grade_key(diagnosis)
    canonical = _grade_key(case.disease)
    aliases = {_grade_key(value) for value in case.diagnosis_aliases}
    if guess == canonical:
        return "exact"
    if guess in aliases:
        return "alias"
    # Require one plausible spelling correction and reject a competing catalog diagnosis.
    accepted = {canonical, *aliases}
    if any(_minor_typo(guess, label) for label in accepted):
        other_diagnoses = {_grade_key(label) for label in catalog} - accepted
        if all(guess != label and not _minor_typo(guess, label) for label in other_diagnoses):
            return "typo"
    return "none"


def _ordered_evidence(turns: list[RecordedTurn], turn_ids: set[str]) -> list[str]:
    return [turn.turn_id for turn in turns if turn.turn_id in turn_ids]


def _question_techniques(turns: list[RecordedTurn]) -> list[QuestionTechnique]:
    first_question = next((
        turn for turn in turns
        if turn.role == "student" and (turn.topics_asked_about or turn.text.endswith("?"))
    ), None)
    open_evidence = []
    if (
        first_question is not None
        and set(first_question.topics_asked_about) == {"complaint"}
        and OPEN_QUESTION.match(question_key(first_question.text))
    ):
        open_evidence = [first_question.turn_id]

    follow_up_evidence = []
    seen_facts: set[str] = set()
    last_reply = None
    for student, patient in zip(turns, turns[1:]):
        if student.role != "student" or patient.role != "patient":
            continue
        facts = set(patient.revealed_patient_fact_ids)
        topics = set(student.topics_asked_about)
        if last_reply and len(topics) == 1 and "complaint" not in topics and facts - seen_facts:
            follow_up_evidence = [last_reply, student.turn_id, patient.turn_id]
            break
        if facts:
            last_reply = patient.turn_id
            seen_facts.update(facts)

    return [
        QuestionTechnique(
            criterion="open_question", points=5 if open_evidence else 0,
            max_points=5, evidence_turn_ids=open_evidence,
        ),
        QuestionTechnique(
            criterion="focused_follow_up", points=5 if follow_up_evidence else 0,
            max_points=5, evidence_turn_ids=follow_up_evidence,
        ),
    ]


def grade_consultation(
    case: CaseFile,
    turns: list[RecordedTurn],
    feedback: ConsultationFeedback,
    diagnosis: str,
    catalog: Iterable[str],
) -> ScoreBreakdown:
    method = match_diagnosis(case, diagnosis, catalog)
    checklist_topics = {item.topic for item in case.checklist} or {fact.topic for fact in case.facts.values()}
    covered = [item for item in feedback.topics_asked_about if item.topic_name in checklist_topics]
    findings = [item for item in feedback.patient_facts_revealed if item.patient_fact_id in case.facts]
    question_ids = {turn_id for item in covered for turn_id in item.student_question_turn_ids}
    reply_ids = {turn_id for item in findings for turn_id in item.patient_reply_turn_ids}
    fact_evidence = reply_ids | {
        student.turn_id for student, patient in zip(turns, turns[1:])
        if student.role == "student" and patient.turn_id in reply_ids
    }
    techniques = _question_techniques(turns)
    return ScoreBreakdown(
        diagnosis=ScoreComponent(points=40 if method != "none" else 0, max_points=40),
        history_coverage=ScoreComponent(
            points=round(35 * len(covered) / max(1, len(checklist_topics))),
            max_points=35, evidence_turn_ids=_ordered_evidence(turns, question_ids),
        ),
        facts_elicited=ScoreComponent(
            points=round(15 * len(findings) / max(1, len(case.facts))),
            max_points=15, evidence_turn_ids=_ordered_evidence(turns, fact_evidence),
        ),
        question_technique=ScoreComponent(
            points=sum(item.points for item in techniques), max_points=sum(item.max_points for item in techniques),
            evidence_turn_ids=_ordered_evidence(turns, {turn_id for item in techniques for turn_id in item.evidence_turn_ids}),
        ),
        techniques=techniques,
        diagnosis_match_method=method,
    )
