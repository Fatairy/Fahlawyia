import logging
import re
from collections import defaultdict

from .grading import OPEN_QUESTION
from .llm import FeedbackModel
from .models import (
    CaseFile,
    Communication,
    ConsultationFeedback,
    Observation,
    RecordedTurn,
    RevealedPatientFact,
    TopicAskedAbout,
    Turn,
)
from .patient import question_key

logger = logging.getLogger(__name__)


def build_consultation_feedback(case: CaseFile, turns: list[RecordedTurn]) -> ConsultationFeedback:
    questions_by_topic: dict[str, list[str]] = defaultdict(list)
    replies_by_fact: dict[str, list[str]] = defaultdict(list)
    first_statement_by_fact: dict[str, str] = {}
    communication = Communication()

    for turn in turns:
        for topic in turn.topics_asked_about:
            questions_by_topic[topic].append(turn.turn_id)
        for fact_id in turn.revealed_patient_fact_ids:
            replies_by_fact[fact_id].append(turn.turn_id)
            if fact_id not in first_statement_by_fact and (fact := case.facts.get(fact_id)):
                lines = [fact.line, *fact.variants]
                first_statement_by_fact[fact_id] = next((line for line in lines if line in turn.text), turn.text)
        if not communication.strength and "complaint" in turn.topics_asked_about:
            if OPEN_QUESTION.match(question_key(turn.text)):
                communication.strength = Observation(
                    observation="Your open question gave the patient room to describe the problem.",
                    quote=turn.text,
                    turn_id=turn.turn_id,
                )
        if not communication.improvement and len(turn.topics_asked_about) > 1:
            communication.improvement = Observation(
                observation="Ask one question at a time to give each answer room.",
                quote=turn.text,
                turn_id=turn.turn_id,
            )

    return ConsultationFeedback(
        topics_asked_about=[
            TopicAskedAbout(topic_name=topic, student_question_turn_ids=turn_ids)
            for topic, turn_ids in questions_by_topic.items()
        ],
        patient_facts_revealed=[
            RevealedPatientFact(
                patient_fact_id=fact_id,
                patient_reply_turn_ids=turn_ids,
                patient_statement=first_statement_by_fact.get(fact_id),
            )
            for fact_id, turn_ids in replies_by_fact.items()
        ],
        topics_to_review=[item for item in case.checklist if item.topic not in questions_by_topic],
        communication_feedback=communication,
    )


def quote_key(text: str) -> str:
    """Compare quotes without failing on case, curly quotes, or spacing."""
    text = text.casefold().replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    return " ".join(re.sub(r"[^\w' ]", " ", text).split())


def verified_observation(item: Observation | None, student_quotes: dict[str, str]) -> Observation | None:
    if item is None or not item.observation.strip() or not item.quote.strip():
        return None
    said = student_quotes.get(item.turn_id)
    if said is None or not quote_key(item.quote) or quote_key(item.quote) not in quote_key(said):
        return None
    return item


def coach_communication(
    transcript: list[Turn], feedback: ConsultationFeedback, model: FeedbackModel
) -> Communication | None:
    student_quotes = {turn.turn_id: turn.text for turn in transcript if turn.role == "student"}
    public_turns = [Turn.model_validate(turn.model_dump()) for turn in transcript]
    try:
        result = model(public_turns, feedback.model_copy(deep=True))
    except Exception as error:
        logger.warning("VIP feedback model fallback (%s)", type(error).__name__)
        return None
    if not isinstance(result, Communication):
        return None

    # Keep each observation that cites a real student turn; fall back per item otherwise.
    strength = verified_observation(result.strength, student_quotes)
    improvement = verified_observation(result.improvement, student_quotes)
    if strength is None and improvement is None:
        return None
    return Communication(
        strength=strength or feedback.communication_feedback.strength,
        improvement=improvement or feedback.communication_feedback.improvement,
    )
