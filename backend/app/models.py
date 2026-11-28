from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
RequestID = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]
TeachingReference = tuple[str, str]


class CaseSummary(BaseModel):
    case_id: str
    title: str
    public_briefing: str


class CaseList(BaseModel):
    cases: list[CaseSummary]


class Fact(BaseModel):
    topic: str
    line: str  # the ground truth, in the patient's own words
    aliases: list[str] = Field(default_factory=list)  # optional: only the authored fallback uses these


class ChecklistItem(BaseModel):
    topic: str
    question: str
    teaching_ref: TeachingReference | None = None


class PatientProfile(BaseModel):
    """Who the patient is and how they present. Every field is optional so the database can
    fill in as much or as little as it has; this is the shape to map a database row onto."""

    name: str | None = None
    age: int | None = Field(default=None, ge=0, le=120)
    gender: Literal["female", "male"] | None = None
    language: Literal["en", "de"] = "en"  # the language the patient speaks and understands
    occupation: str | None = None
    # Archetype keys (see voice/personas.py: shy, angry, anxious, chatty, downplaying,
    # stoic, vague_elderly) and/or free-text traits such as "mistrusts young doctors".
    personality: list[str] = Field(default_factory=list)
    emotional_state: str | None = None  # how they feel right now, e.g. "furious after a 90 minute wait"
    situation: str | None = None  # setting and what led up to the visit
    accent: str | None = None  # e.g. "light Bavarian accent"
    speech_style: str | None = None  # extra acting direction for the voice
    voice: str | None = None  # explicit provider voice; otherwise derived from gender and age


class CaseFile(CaseSummary):
    opening_line: str
    persona: str
    voice_direction: str = ""
    profile: PatientProfile = Field(default_factory=PatientProfile)
    facts: dict[str, Fact]
    checklist: list[ChecklistItem]


class SourceNote(BaseModel):
    id: str
    text: str


class Source(BaseModel):
    source_id: str
    title: str
    publisher: str
    url: str
    notes: list[SourceNote]


class NewSession(BaseModel):
    case_id: str


class NewTurn(BaseModel):
    client_turn_id: RequestID
    text: Text


class Turn(BaseModel):
    turn_id: str
    seq: int
    role: Literal["student", "patient"]
    text: str
    created_at: str
    client_turn_id: str | None = None


class RecordedTurn(Turn):
    topic_ids: list[str] = Field(default_factory=list)
    fact_ids: list[str] = Field(default_factory=list)


class TurnPair(BaseModel):
    student_turn: Turn
    patient_turn: Turn


class Asked(BaseModel):
    topic: str
    student_turn_ids: list[str]


class Elicited(BaseModel):
    fact: str
    patient_turn_ids: list[str]


class Observation(BaseModel):
    observation: str
    quote: str
    turn_id: str


class Communication(BaseModel):
    strength: Observation | None = None
    improvement: Observation | None = None


class Debrief(BaseModel):
    asked: list[Asked]
    elicited: list[Elicited]
    missed: list[ChecklistItem]
    communication: Communication


class Session(BaseModel):
    session_id: str
    case_id: str
    status: Literal["active", "finished"]
    created_at: str
    finished_at: str | None = None
    turns: list[Turn]
    debrief_status: Literal["not_started", "checklist"]
    debrief: Debrief | None = None
    sources: list[Source] = Field(default_factory=list)
    language: Literal["en", "de"] = "en"  # filled from the case so the browser can pick a voice
