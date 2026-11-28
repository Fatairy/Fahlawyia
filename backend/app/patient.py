import logging
import re
from dataclasses import dataclass

from .llm import PatientModel
from .models import CaseFile, Turn

logger = logging.getLogger(__name__)

# Complete question matches keep isolated keywords from disclosing facts.
CLARIFICATION = "Which bit do you mean?"
UNCERTAINTY = "I'm not sure."
SOCIAL_REPLY = "Hi. Go ahead."
POLITE_LEAD_IN = re.compile(r"^(?:please )?(?:(?:could|can|would) you tell me )?")
QUESTION_START = re.compile(r"^(?:what|when|where|why|who|how|do|does|did|is|are|was|were|have|has|can|could|any|tell me)\b")
GERMAN_QUESTION_START = re.compile(r"^(?:was|wie|wann|wo|warum|seit wann|haben|hatten|gibt|nehmen|sind|ist|können|macht|wird)\b")
GERMAN_GREETING = {"hallo", "guten morgen", "guten tag", "guten abend"}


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
    fact_ids = [aliases[question]] if question in aliases else []
    if not fact_ids:
        clause_separator = r"\?\s+|,?\s+und\s+" if german else r"\?\s+|,?\s+and\s+"
        clauses = re.split(clause_separator, text.strip(), flags=re.IGNORECASE)
        if len(clauses) == 2:
            first, second = (aliases.get(question_key(clause)) for clause in clauses)
            if first and second:
                fact_ids = list(dict.fromkeys([first, second]))

    if not fact_ids and (question_start.match(question) or text.rstrip().endswith("?")):
        words = f" {question} "
        matches = [
            fact_id for fact_id, fact in case.facts.items()
            if any(f" {term} " in words for term in fact.match_terms)
        ]
        if len(matches) <= 2:
            fact_ids = matches
        else:
            return PatientReply(clarification, [], [])

    if fact_ids:
        facts = {fact_id: case.facts[fact_id] for fact_id in fact_ids}
        allowed = {fact_id: [fact.line, *fact.variants] for fact_id, fact in facts.items()}
        choices = select_variants(case, text, recent_turns, allowed, patient_model)
        return PatientReply(
            text=" ".join(lines[choices.get(fact_id, 0)] for fact_id, lines in allowed.items()),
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


def select_variants(
    case: CaseFile,
    text: str,
    recent_turns: list[Turn],
    allowed: dict[str, list[str]],
    model: PatientModel | None,
) -> dict[str, int]:
    if model is None:
        return {}
    try:
        choices = model(
            case.persona, recent_turns, text, {fact_id: lines.copy() for fact_id, lines in allowed.items()}
        )
    except Exception as error:
        logger.warning("VIP patient model fallback (%s)", type(error).__name__)
        return {}
    if not isinstance(choices, dict) or choices.keys() != allowed.keys():
        return {}
    if any(
        type(index) is not int or not 0 <= index < len(allowed[fact_id])
        for fact_id, index in choices.items()
    ):
        return {}
    return choices
