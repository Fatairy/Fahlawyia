"""Class statistics for the doctor: how students perform per case and overall."""

from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime
from statistics import mean

from .cases import diagnosis_key
from .models import (
    CaseFile,
    CaseStats,
    ConsultationFeedback,
    DifficultyStats,
    DoctorStats,
    ScoreBreakdown,
    SkillAverages,
    StatsOverview,
    TopicMiss,
    WrongDiagnosis,
)

DIFFICULTIES = ("easy", "medium", "hard")
SKILLS = ("diagnosis", "history_coverage", "facts_elicited", "question_technique")


@dataclass(frozen=True)
class ConsultationRecord:
    """One finished student consultation, as stored."""

    case_id: str
    difficulty: str
    created_at: str
    finished_at: str
    questions: int
    feedback: ConsultationFeedback
    student_name: str | None = None
    score: int | None = None
    diagnosis_matched: bool | None = None
    guessed_disease: str | None = None
    breakdown: ScoreBreakdown | None = None

    @property
    def minutes(self) -> float | None:
        try:
            elapsed = datetime.fromisoformat(self.finished_at) - datetime.fromisoformat(self.created_at)
        except ValueError:
            return None
        return max(0.0, elapsed.total_seconds() / 60)


def _average(values: Iterable[float | None], digits: int = 1) -> float | None:
    present = [value for value in values if value is not None]
    return round(mean(present), digits) if present else None


def _share(count: int, total: int) -> float | None:
    return round(count / total, 3) if total else None


def _skills(records: list[ConsultationRecord]) -> SkillAverages:
    """Average percentage of the available points earned in each part of the score."""
    scored = [record.breakdown for record in records if record.breakdown is not None]
    return SkillAverages(**{
        skill: _average(
            100 * getattr(breakdown, skill).points / getattr(breakdown, skill).max_points
            for breakdown in scored if getattr(breakdown, skill).max_points
        )
        for skill in SKILLS
    })


def _by_difficulty(records: list[ConsultationRecord]) -> list[DifficultyStats]:
    return [
        DifficultyStats(
            difficulty=level,
            consultations=len(group := [record for record in records if record.difficulty == level]),
            average_score=_average(record.score for record in group),
        )
        for level in DIFFICULTIES
    ]


def _technique_rate(records: list[ConsultationRecord], criterion: str) -> float | None:
    earned = [
        any(item.criterion == criterion and item.points for item in record.breakdown.techniques)
        for record in records if record.breakdown is not None
    ]
    return _share(sum(earned), len(earned))


def _case_stats(case_id: str, records: list[ConsultationRecord], case: CaseFile | None) -> CaseStats:
    scored = [record for record in records if record.score is not None]
    questions = {item.topic: item.question for item in case.checklist} if case else {}
    missed = Counter(item.topic for record in records for item in record.feedback.topics_to_review)
    wrong: Counter[str] = Counter()
    labels: dict[str, str] = {}
    for record in scored:
        if record.diagnosis_matched is False and record.guessed_disease:
            key = diagnosis_key(record.guessed_disease)
            labels.setdefault(key, record.guessed_disease.strip())
            wrong[key] += 1
    name = (case.name or case.profile.name or case.title) if case else case_id
    return CaseStats(
        case_id=case_id,
        patient_name=name,
        title=case.title if case else case_id,
        disease=case.disease if case else None,
        consultations=len(records),
        scored=len(scored),
        average_score=_average(record.score for record in scored),
        best_score=max((record.score for record in scored), default=None),
        lowest_score=min((record.score for record in scored), default=None),
        diagnosis_accuracy=_share(sum(bool(record.diagnosis_matched) for record in scored), len(scored)),
        average_questions=_average(record.questions for record in records),
        average_minutes=_average(record.minutes for record in records),
        skills=_skills(records),
        by_difficulty=_by_difficulty(records),
        most_missed_topics=[
            TopicMiss(topic=topic, question=questions.get(topic), missed=count, share=_share(count, len(records)) or 0)
            for topic, count in missed.most_common(5)
        ],
        wrong_diagnoses=[WrongDiagnosis(diagnosis=labels[key], count=count) for key, count in wrong.most_common(3)],
    )


def build_stats(records: list[ConsultationRecord], find_case: Callable[[str], CaseFile | None]) -> DoctorStats:
    by_case: dict[str, list[ConsultationRecord]] = defaultdict(list)
    for record in records:
        by_case[record.case_id].append(record)
    cases = [_case_stats(case_id, group, find_case(case_id)) for case_id, group in by_case.items()]
    # Cases with the lowest average first: they are where students need the most help.
    cases.sort(key=lambda item: (item.average_score is None, item.average_score or 0, item.patient_name))
    scored = [record for record in records if record.score is not None]
    return DoctorStats(
        overview=StatsOverview(
            consultations=len(records),
            scored=len(scored),
            students=len({record.student_name.strip().casefold() for record in scored if record.student_name}),
            average_score=_average(record.score for record in scored),
            diagnosis_accuracy=_share(sum(bool(record.diagnosis_matched) for record in scored), len(scored)),
            average_questions=_average(record.questions for record in records),
            average_minutes=_average(record.minutes for record in records),
            skills=_skills(records),
            by_difficulty=_by_difficulty(records),
            open_question_rate=_technique_rate(records, "open_question"),
            follow_up_rate=_technique_rate(records, "focused_follow_up"),
        ),
        cases=cases,
    )
