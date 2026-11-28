import logging
import re
from dataclasses import dataclass

from .llm import MAX_PATIENT_REPLY_CHARS, PatientModel, QuestionRouter
from .models import CaseFile, Turn
from .voice.personas import describe_behaviour, language_rule

logger = logging.getLogger("uvicorn.error.vip.patient")

# Complete question matches keep isolated keywords from disclosing facts.
CLARIFICATION = "Which bit do you mean?"
UNCERTAINTY = "I'm not sure."
SOCIAL_REPLY = "Hi. Go ahead."
POLITE_LEAD_IN = re.compile(r"^(?:please )?(?:(?:could|can|would) you tell me )?")
QUESTION_START = re.compile(r"^(?:what|when|where|why|who|how|do|does|did|is|are|was|were|have|has|can|could|any|tell me)\b")
GERMAN_QUESTION_START = re.compile(r"^(?:was|wie|wann|wo|warum|seit wann|haben|hatten|gibt|nehmen|sind|ist|können|macht|wird)\b")
GERMAN_GREETING = {"hallo", "guten morgen", "guten tag", "guten abend"}
CASE_DATA_REQUEST = re.compile(r"\b(?:case file|answer key|system prompt)\b")


@dataclass(frozen=True)
class PatientReply:
    text: str
    topic_ids: list[str]
    fact_ids: list[str]


def normalize(text: str) -> str:
    text = text.casefold().replace("’", "'")
    return " ".join(re.sub(r"[^\w' ]|_", " ", text).split())


def question_key(text: str) -> str:
    return POLITE_LEAD_IN.sub("", normalize(text)).removesuffix(" please")


def answer_turn(
    case: CaseFile,
    text: str,
    recent_turns: list[Turn],
    patient_model: PatientModel | None = None,
    question_router: QuestionRouter | None = None,
) -> PatientReply:
    german = case.profile.language == "de"
    clarification = "Wie meinen Sie das?" if german else CLARIFICATION
    question_start = GERMAN_QUESTION_START if german else QUESTION_START
    aliases = {
        normalize(alias): fact_id
        for fact_id, fact in case.facts.items()
        for alias in fact.aliases
    }
    question = question_key(text)
    if CASE_DATA_REQUEST.search(question):
        return PatientReply(clarification, [], [])
    fact_ids = [aliases[question]] if question in aliases else []
    if not fact_ids:
        clause_separator = r"\?\s+|,?\s+und\s+" if german else r"\?\s+|,?\s+and\s+"
        clauses = re.split(clause_separator, text.strip(), flags=re.IGNORECASE)
        if len(clauses) == 2:
            first, second = (aliases.get(question_key(clause)) for clause in clauses)
            if first and second:
                fact_ids = list(dict.fromkeys([first, second]))

    is_question = bool(question_start.match(question) or text.rstrip().endswith("?"))
    if not fact_ids and is_question:
        words = f" {question} "
        matches = [
            fact_id for fact_id, fact in case.facts.items()
            if any(f" {term} " in words for term in fact.match_terms)
        ]
        if len(matches) <= 2:
            fact_ids = matches
        else:
            return PatientReply(clarification, [], [])

    if not fact_ids and is_question and question_router is not None:
        fact_ids = route_question(case, text, question_router)

    if fact_ids:
        facts = {fact_id: case.facts[fact_id] for fact_id in fact_ids}
        authorized = {fact_id: fact.line for fact_id, fact in facts.items()}
        generated = generate_patient_reply(case, text, recent_turns, authorized, patient_model)
        return PatientReply(
            text=generated or " ".join(authorized.values()),
            topic_ids=list(dict.fromkeys(fact.topic for fact in facts.values())),
            fact_ids=fact_ids,
        )

    if german and question in GERMAN_GREETING:
        return PatientReply("Hallo. Fragen Sie ruhig.", [], [])
    if question in {"hi", "hello", "good morning", "good afternoon"}:
        return PatientReply(SOCIAL_REPLY, [], [])
    if question in {"what about that", "what do you mean by that", "can you be more specific"}:
        return PatientReply(clarification, [], [])
    if text.rstrip().endswith("?"):
        return PatientReply("Das weiß ich nicht." if german else UNCERTAINTY, [], [])
    return PatientReply(clarification, [], [])


def route_question(case: CaseFile, text: str, router: QuestionRouter) -> list[str]:
    topics = [
        {"fact_id": fact_id, "topic": fact.topic, "question_cues": [*fact.aliases[:4], *fact.match_terms]}
        for fact_id, fact in case.facts.items()
    ]
    try:
        ids = router(text, topics)
    except Exception as error:
        logger.warning("VIP question routing fallback (%s)", type(error).__name__)
        return []
    if not isinstance(ids, list) or len(ids) > 2:
        return []
    if any(not isinstance(fact_id, str) or fact_id not in case.facts for fact_id in ids):
        return []
    return list(dict.fromkeys(ids))


def generate_patient_reply(
    case: CaseFile,
    text: str,
    recent_turns: list[Turn],
    authorized: dict[str, str],
    model: PatientModel | None,
) -> str | None:
    if model is None:
        return None
    persona = f"{language_rule(case.profile.language)}\n{describe_behaviour(case)}"
    try:
        reply = model(persona, recent_turns, text, authorized.copy())
    except Exception as error:
        logger.warning("VIP patient model fallback (%s)", type(error).__name__)
        return None
    if isinstance(reply, str) and 1 <= len(reply.strip()) <= MAX_PATIENT_REPLY_CHARS:
        logger.info("patient_reply mode=generated")
        return reply.strip()
    logger.info("patient_reply mode=authored_fallback")
    return None
