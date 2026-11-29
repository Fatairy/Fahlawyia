from typing import Annotated, Literal

from pydantic import AliasChoices, BaseModel, Field, StringConstraints, computed_field, model_validator

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
RequestID = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]
ParticipantRole = Literal["student", "doctor"]
Difficulty = Literal["easy", "medium", "hard"]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
DiseaseName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]


class CaseSummary(BaseModel):
    case_id: str
    title: str
    public_briefing: str
    name: str | None = None
    age: int | None = None
    gender: str | None = None


class DoctorCaseSummary(CaseSummary):
    disease: DiseaseName | None = None
    disease_id: int | None = None


class Disease(BaseModel):
    disease_id: int
    disease_name: str
    source_url: str
    source_collected_at: str
    attribution: str = "Contains public sector information licensed under the Open Government Licence v3.0."


class Symptom(BaseModel):
    symptom_id: int
    symptom_name: str


class DiseaseSymptoms(BaseModel):
    disease: Disease
    symptoms: list[Symptom]


class Fact(BaseModel):
    topic: str
    line: str
    aliases: list[str] = Field(default_factory=list)
    variants: list[str] = Field(default_factory=list)
    match_terms: list[str] = Field(default_factory=list)


class ChecklistItem(BaseModel):
    topic: str
    question: str | None = None


class PatientProfile(BaseModel):
    """Structured acting and voice settings for a fictional patient."""

    name: str | None = None
    age: int | None = Field(default=None, ge=0, le=130)
    gender: Literal["female", "male"] | None = None
    language: Literal["en", "de"] = "en"
    occupation: str | None = None
    personality: list[str] = Field(default_factory=list)
    emotional_state: str | None = None
    situation: str | None = None
    accent: str | None = None
    speech_style: str | None = None
    voice: str | None = None
    speech_pace: Literal["slow", "natural", "brisk"] | None = None
    speech_intensity: Literal["subtle", "natural", "expressive"] | None = None


class CaseFile(CaseSummary):
    opening_line: str
    persona: str
    voice_direction: str = ""
    profile: PatientProfile = Field(default_factory=PatientProfile)
    facts: dict[str, Fact]
    checklist: list[ChecklistItem]
    disease: DiseaseName | None = None
    diagnosis_aliases: list[DiseaseName] = Field(default_factory=list)
    disease_id: int | None = None

    @model_validator(mode="after")
    def populate_profile_from_case(self) -> "CaseFile":
        if self.profile.name is None:
            self.profile.name = self.name
        if self.profile.age is None and self.age is not None and 0 <= self.age <= 120:
            self.profile.age = self.age
        if self.profile.gender is None and self.gender in ("female", "male"):
            self.profile.gender = self.gender
        return self


class GuideFinding(BaseModel):
    topic: str
    text: str


class GuideQuestion(BaseModel):
    topic: str
    question: str | None = None


class CaseGuide(BaseModel):
    case_id: str
    title: str
    profile: PatientProfile
    disease_id: int | None = None
    findings: list[GuideFinding]
    checklist: list[GuideQuestion]


class NewSession(BaseModel):
    case_id: str
    participant_role: ParticipantRole = "student"
    difficulty: Difficulty = "medium"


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
    disease_id: int | None = Field(default=None, ge=1)
    profile: PatientProfile = Field(default_factory=PatientProfile)


class NewPatient(BaseModel):
    name: ShortText
    age: Annotated[int, Field(strict=True, ge=0, le=130)]
    gender: ShortText
    disease: DiseaseName | None = None
    disease_id: int | None = Field(default=None, ge=1)
    public_briefing: Text | None = None
    profile: PatientProfile = Field(default_factory=PatientProfile)

    @model_validator(mode="after")
    def require_disease(self) -> "NewPatient":
        if self.disease is None and self.disease_id is None:
            raise ValueError("Supply a disease name or disease_id.")
        return self


class PatientScenario(BaseModel):
    presenting_complaint: Text
    facts: list[NewCaseFact] = Field(min_length=1, max_length=12)


class DiagnosisSubmission(BaseModel):
    student_name: ShortText
    diagnosis: DiseaseName


ScorePoints = Annotated[int, Field(ge=0, le=100)]
DiagnosisMatchMethod = Literal["exact", "alias", "typo", "none"]


class ScoreComponent(BaseModel):
    points: ScorePoints
    max_points: ScorePoints
    evidence_turn_ids: list[str] = Field(default_factory=list)


class QuestionTechnique(ScoreComponent):
    criterion: Literal["open_question", "focused_follow_up"]


class ScoreBreakdown(BaseModel):
    diagnosis: ScoreComponent
    history_coverage: ScoreComponent
    facts_elicited: ScoreComponent
    question_technique: ScoreComponent
    techniques: list[QuestionTechnique]
    diagnosis_match_method: DiagnosisMatchMethod

    @property
    def total(self) -> int:
        return self.diagnosis.points + self.history_coverage.points + self.facts_elicited.points + self.question_technique.points


class ScoreEntry(BaseModel):
    student_name: str
    patient_name: str
    guessed_disease: str
    actual_disease: str
    score: ScorePoints
    diagnosis_matched: bool
    difficulty: Difficulty = "easy"


class SkillAverages(BaseModel):
    """Average share (0-100) of the available points students earned in each part of the score."""

    diagnosis: float | None = None
    history_coverage: float | None = None
    facts_elicited: float | None = None
    question_technique: float | None = None


class DifficultyStats(BaseModel):
    difficulty: Difficulty
    consultations: int
    average_score: float | None = None


class TopicMiss(BaseModel):
    topic: str
    question: str | None = None
    missed: int
    share: float


class WrongDiagnosis(BaseModel):
    diagnosis: str
    count: int


class CaseStats(BaseModel):
    case_id: str
    patient_name: str
    title: str
    disease: str | None = None
    consultations: int
    scored: int
    average_score: float | None = None
    best_score: int | None = None
    lowest_score: int | None = None
    diagnosis_accuracy: float | None = None
    average_questions: float | None = None
    average_minutes: float | None = None
    skills: SkillAverages
    by_difficulty: list[DifficultyStats]
    most_missed_topics: list[TopicMiss]
    wrong_diagnoses: list[WrongDiagnosis]


class StatsOverview(BaseModel):
    consultations: int
    scored: int
    students: int
    average_score: float | None = None
    diagnosis_accuracy: float | None = None
    average_questions: float | None = None
    average_minutes: float | None = None
    skills: SkillAverages
    by_difficulty: list[DifficultyStats]
    open_question_rate: float | None = None
    follow_up_rate: float | None = None


class DoctorStats(BaseModel):
    overview: StatsOverview
    cases: list[CaseStats]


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
    topics_asked_about: list[str] = Field(default_factory=list)
    revealed_patient_fact_ids: list[str] = Field(default_factory=list)


class TurnPair(BaseModel):
    student_turn: Turn
    patient_turn: Turn


class TopicAskedAbout(BaseModel):
    topic_name: str = Field(validation_alias=AliasChoices("topic_name", "topic"))
    student_question_turn_ids: list[str] = Field(
        validation_alias=AliasChoices("student_question_turn_ids", "student_turn_ids"),
    )


class RevealedPatientFact(BaseModel):
    patient_fact_id: str = Field(validation_alias=AliasChoices("patient_fact_id", "fact"))
    patient_reply_turn_ids: list[str] = Field(
        validation_alias=AliasChoices("patient_reply_turn_ids", "patient_turn_ids"),
    )
    patient_statement: str | None = Field(
        default=None, validation_alias=AliasChoices("patient_statement", "display_text"),
    )


class Observation(BaseModel):
    observation: str
    quote: str
    turn_id: str


class Communication(BaseModel):
    strength: Observation | None = None
    improvement: Observation | None = None


class ConsultationFeedback(BaseModel):
    topics_asked_about: list[TopicAskedAbout] = Field(
        validation_alias=AliasChoices("topics_asked_about", "asked"),
    )
    patient_facts_revealed: list[RevealedPatientFact] = Field(
        validation_alias=AliasChoices("patient_facts_revealed", "elicited"),
    )
    topics_to_review: list[ChecklistItem] = Field(
        validation_alias=AliasChoices("topics_to_review", "missed"),
    )
    communication_feedback: Communication = Field(
        validation_alias=AliasChoices("communication_feedback", "communication"),
    )


class Session(BaseModel):
    session_id: str
    case_id: str
    participant_role: ParticipantRole
    difficulty: Difficulty = "easy"
    status: Literal["active", "finished"]
    created_at: str
    finished_at: str | None = None
    turns: list[Turn]
    feedback_status: Literal["not_started", "pending", "checklist", "ready"] = Field(
        validation_alias=AliasChoices("feedback_status", "debrief_status"),
    )
    consultation_feedback: ConsultationFeedback | None = Field(
        default=None, validation_alias=AliasChoices("consultation_feedback", "debrief"),
    )
    language: Literal["en", "de"] = "en"
    patient_name: str | None = None
    can_score_diagnosis: bool = False
    score: ScorePoints | None = None
    score_breakdown: ScoreBreakdown | None = None
    diagnosis_matched: bool | None = None
    guessed_disease: str | None = None

    @computed_field(description="Legacy alias for feedback_status.")
    @property
    def debrief_status(self) -> str:
        return self.feedback_status

    @computed_field(description="Legacy feedback fields for existing clients. New clients use consultation_feedback.")
    @property
    def debrief(self) -> dict | None:
        feedback = self.consultation_feedback
        if feedback is None:
            return None
        return {
            "asked": [
                {"topic": item.topic_name, "student_turn_ids": item.student_question_turn_ids}
                for item in feedback.topics_asked_about
            ],
            "elicited": [
                {
                    "fact": item.patient_fact_id,
                    "patient_turn_ids": item.patient_reply_turn_ids,
                    "display_text": item.patient_statement,
                }
                for item in feedback.patient_facts_revealed
            ],
            # The existing frontend's legacy response type still requires this key.
            "missed": [
                {"topic": item.topic, "question": item.question, "teaching_ref": None}
                for item in feedback.topics_to_review
            ],
            "communication": feedback.communication_feedback.model_dump(mode="json"),
        }
