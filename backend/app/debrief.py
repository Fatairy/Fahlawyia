import logging
from collections import defaultdict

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
            if turn.text.lower().lstrip().startswith(("what ", "how ")):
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
    if not isinstance(result, Communication) or not (result.strength or result.improvement):
        return None

    for item in (result.strength, result.improvement):
        if item is None:
            continue
        if (
            not item.observation.strip()
            or not item.quote.strip()
            or item.quote not in student_quotes.get(item.turn_id, "")
        ):
            return None

    return Communication(
        strength=result.strength or feedback.communication_feedback.strength,
        improvement=result.improvement or feedback.communication_feedback.improvement,
    )
