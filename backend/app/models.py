from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
RequestID = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]
TeachingReference = tuple[str, str]
ParticipantRole = Literal["student", "doctor"]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
DiseaseName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]


class CaseSummary(BaseModel):
    case_id: str
    title: str
    public_briefing: str
    name: str | None = None
    age: int | None = None
    gender: str | None = None


class CaseList(BaseModel):
    cases: list[CaseSummary]


class Fact(BaseModel):
    topic: str
    line: str
    aliases: list[str]
    variants: list[str] = Field(default_factory=list)
    match_terms: list[str] = Field(default_factory=list)


class ChecklistItem(BaseModel):
    topic: str
    question: str | None = None
    teaching_ref: TeachingReference | None = None


class CaseFile(CaseSummary):
    opening_line: str
    persona: str
    voice_direction: str
    facts: dict[str, Fact]
    checklist: list[ChecklistItem]
    disease: DiseaseName | None = None


class GuideFinding(BaseModel):
    topic: str
    text: str


class GuideQuestion(BaseModel):
    topic: str
    question: str | None = None


class CaseGuide(BaseModel):
    case_id: str
    title: str
    findings: list[GuideFinding]
    checklist: list[GuideQuestion]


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
    participant_role: ParticipantRole = "student"


CaseTitle = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
TopicName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class NewCaseFact(BaseModel):
    topic: TopicName
    detail: Text
    terms: list[TopicName] = Field(default_factory=list, max_length=12)


class NewCase(BaseModel):
    title: CaseTitle
    public_briefing: Text
    persona: Text
    presenting_complaint: Text
    facts: list[NewCaseFact] = Field(min_length=1, max_length=20)
    disease: DiseaseName | None = None


class NewPatient(BaseModel):
    name: ShortText
    age: Annotated[int, Field(strict=True, ge=0, le=130)]
    gender: ShortText
    disease: DiseaseName


class PatientScenario(BaseModel):
    presenting_complaint: Text
    facts: list[NewCaseFact] = Field(min_length=1, max_length=8)


class DiagnosisSubmission(BaseModel):
    student_name: ShortText
    diagnosis: DiseaseName


class ScoreEntry(BaseModel):
    student_name: str
    patient_name: str
    guessed_disease: str
    actual_disease: str
    score: Literal[0, 100]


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
    display_text: str | None = None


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
    participant_role: ParticipantRole
    status: Literal["active", "finished"]
    created_at: str
    finished_at: str | None = None
    turns: list[Turn]
    debrief_status: Literal["not_started", "pending", "checklist", "ready"]
    debrief: Debrief | None = None
    sources: list[Source] = Field(default_factory=list)
    score: Literal[0, 100] | None = None
    diagnosis_matched: bool | None = None
