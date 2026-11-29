"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { api, readableError, type ScoreBreakdown, type Session, type Turn } from "../lib/api";
import { scoreBand, SKILL_LABELS, topicLabel, type SkillKey } from "../lib/labels";
import { difficultyLabel } from "./difficulty";
import { Transcript } from "./transcript";

const SKILL_HELP: Record<SkillKey, string> = {
  diagnosis: "Whether your final diagnosis matched the case.",
  history_coverage: "How many of the key history topics you asked about.",
  facts_elicited: "How much of the patient's story you uncovered.",
  question_technique: "Opening with an open question, then following up on what you heard.",
};

const TECHNIQUES = {
  open_question: {
    label: "Opened with an open question",
    tip: "Start with something like “What brings you in today?” so the patient can tell their story.",
  },
  focused_follow_up: {
    label: "Followed up on a detail",
    tip: "When the patient mentions something, ask one focused question about it before moving on.",
  },
} as const;

function ScoreRing({ score }: { score: number | null }) {
  const radius = 52;
  const circumference = 2 * Math.PI * radius;
  const filled = score === null ? 0 : (Math.max(0, Math.min(100, score)) / 100) * circumference;
  return (
    <div className="score-ring" role="img" aria-label={score === null ? "Not scored" : `Score ${score} out of 100`}>
      <svg viewBox="0 0 120 120" aria-hidden="true">
        <circle className="score-ring-track" cx="60" cy="60" r={radius} />
        {score !== null && (
          <circle
            className="score-ring-fill"
            cx="60" cy="60" r={radius}
            strokeDasharray={`${filled} ${circumference}`}
            transform="rotate(-90 60 60)"
          />
        )}
      </svg>
      <div className="score-ring-text" aria-hidden="true">
        {score === null ? <span className="score-ring-small">Practice</span> : (
          <>
            <strong>{score}</strong>
            <span>/ 100</span>
          </>
        )}
      </div>
    </div>
  );
}

function Quote({ text, turn, onShow }: { text: string; turn?: Turn; onShow: (turnId: string) => void }) {
  return (
    <blockquote className="quote">
      <span>“{text}”</span>
      {turn && (
        <button type="button" className="link-button" onClick={() => onShow(turn.turn_id)}>
          Turn {turn.seq}
        </button>
      )}
    </blockquote>
  );
}

function scoreParts(score: ScoreBreakdown) {
  return (Object.keys(SKILL_LABELS) as SkillKey[]).map((key) => ({ key, ...score[key] }));
}

export function DebriefView({ id }: { id: string }) {
  const [session, setSession] = useState<Session | null>(null);
  const [error, setError] = useState("");
  const [transcriptOpen, setTranscriptOpen] = useState(false);
  const [highlight, setHighlight] = useState<string | null>(null);
  const pendingScroll = useRef<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    api
      .session(id, controller.signal)
      .then(setSession)
      .catch((cause) => {
        if (!controller.signal.aborted) setError(readableError(cause));
      });
    return () => controller.abort();
  }, [id]);

  // Scroll after the transcript has rendered open.
  useEffect(() => {
    const turnId = pendingScroll.current;
    if (!transcriptOpen || !turnId) return;
    pendingScroll.current = null;
    document.getElementById("turn-" + turnId)?.scrollIntoView({ behavior: "smooth", block: "center" });
    const timer = setTimeout(() => setHighlight(null), 2200);
    return () => clearTimeout(timer);
  }, [transcriptOpen, highlight]);

  function showTurn(turnId: string) {
    pendingScroll.current = turnId;
    setHighlight(turnId);
    setTranscriptOpen(true);
  }

  const turnById = (turnId: string) => session?.turns.find((turn) => turn.turn_id === turnId);

  function TurnLinks({ ids }: { ids: string[] }) {
    const turns = ids.map(turnById).filter((turn): turn is Turn => !!turn);
    if (!turns.length) return null;
    return (
      <span className="turn-links">
        {turns.slice(0, 4).map((turn) => (
          <button key={turn.turn_id} type="button" className="link-button" onClick={() => showTurn(turn.turn_id)}>
            Turn {turn.seq}
          </button>
        ))}
      </span>
    );
  }

  const feedback = session?.consultation_feedback;
  const score = session?.score_breakdown ?? null;

  if (error) return <p className="error" role="alert">{error}</p>;
  if (!session) return <p role="status">Loading your feedback…</p>;
  if (!feedback) {
    return (
      <section className="panel">
        <h1>Feedback</h1>
        <p>{session.status === "finished" ? "Your feedback is being prepared." : "Finish the consultation to see your feedback."}</p>
        <Link className="button" href={"/consultation/" + id}>Back to the consultation</Link>
      </section>
    );
  }

  const questionsAsked = session.turns.filter((turn) => turn.role === "student").length;
  const covered = feedback.topics_asked_about;
  const missed = feedback.topics_to_review;
  const checklistSize = covered.length + missed.length;
  const { strength, improvement } = feedback.communication_feedback;
  const band = session.score === null ? null : scoreBand(session.score);
  const isDoctor = session.participant_role === "doctor";

  return (
    <div className="debrief">
      <Link className="back-link" href={isDoctor ? "/doctor" : "/student"}>
        {isDoctor ? "← Back to Doctor Dashboard" : "← Back to patients"}
      </Link>

      <section className={"debrief-hero" + (band ? ` tone-${band.tone}` : "")} aria-label="Summary">
        <ScoreRing score={session.score} />
        <div className="debrief-hero-body">
          <span className="eyebrow">
            Consultation with {session.patient_name ?? "the patient"} · {difficultyLabel(session.difficulty)}
          </span>
          <h1>{band ? band.label : "Practice consultation"}</h1>
          <p className="debrief-summary">
            You asked {questionsAsked} {questionsAsked === 1 ? "question" : "questions"} and covered {covered.length} of{" "}
            {checklistSize} key history {checklistSize === 1 ? "topic" : "topics"}.
            {session.score === null && " This consultation was not scored."}
          </p>
          <div className="hero-chips">
            {session.diagnosis_matched !== null && (
              <span className={`chip ${session.diagnosis_matched ? "chip-success" : "chip-danger"}`}>
                <span aria-hidden="true">{session.diagnosis_matched ? "✓" : "✕"}</span>
                {session.diagnosis_matched
                  ? `Correct diagnosis: ${session.guessed_disease}`
                  : `“${session.guessed_disease}” was not the diagnosis`}
                {score?.diagnosis_match_method === "typo" && " (spelling corrected)"}
              </span>
            )}
            <span className="chip">{covered.length} topics covered</span>
            <span className="chip">{feedback.patient_facts_revealed.length} facts uncovered</span>
          </div>
        </div>
      </section>

      <section className="takeaways" aria-label="Key takeaways">
        <article className="takeaway takeaway-good">
          <div className="takeaway-icon" aria-hidden="true">✓</div>
          <h2>What went well</h2>
          {strength ? (
            <>
              <p>{strength.observation}</p>
              <Quote text={strength.quote} turn={turnById(strength.turn_id)} onShow={showTurn} />
            </>
          ) : <p className="muted">Not enough of the conversation to point to a specific strength yet.</p>}
        </article>
        <article className="takeaway takeaway-focus">
          <div className="takeaway-icon" aria-hidden="true">↗</div>
          <h2>Focus for next time</h2>
          {improvement ? (
            <>
              <p>{improvement.observation}</p>
              <Quote text={improvement.quote} turn={turnById(improvement.turn_id)} onShow={showTurn} />
            </>
          ) : missed.length ? (
            <p>Cover more of the history. You missed {missed.length} key {missed.length === 1 ? "topic" : "topics"}; see the questions to try.</p>
          ) : <p className="muted">No specific improvement stood out. Keep it up.</p>}
        </article>
        <article className="takeaway takeaway-next">
          <div className="takeaway-icon" aria-hidden="true">?</div>
          <h2>Questions to try next time</h2>
          {missed.length ? (
            <ul className="try-list">
              {missed.slice(0, 3).map(({ topic, question }) => (
                <li key={topic}>
                  <strong>{topicLabel(topic)}</strong>
                  {question && <span>{question}</span>}
                </li>
              ))}
              {missed.length > 3 && <li className="muted">and {missed.length - 3} more below</li>}
            </ul>
          ) : <p>You covered every key topic. Great history-taking.</p>}
        </article>
      </section>
      {session.feedback_status === "checklist" && (
        <p className="note">Detailed coaching wasn&apos;t available for this consultation, so this feedback is based on the checklist.</p>
      )}

      {score && (
        <section className="panel" aria-labelledby="breakdown-title">
          <h2 id="breakdown-title">How your score was earned</h2>
          <div className="score-parts">
            {scoreParts(score).map((part) => (
              <div className="score-part" key={part.key}>
                <div className="score-part-head">
                  <strong>{SKILL_LABELS[part.key]}</strong>
                  <span className="score-part-points">{part.points} / {part.max_points}</span>
                </div>
                <div className="meter" role="meter" aria-valuemin={0} aria-valuemax={part.max_points} aria-valuenow={part.points}
                  aria-label={SKILL_LABELS[part.key]}>
                  <div style={{ width: `${part.max_points ? (part.points / part.max_points) * 100 : 0}%` }} />
                </div>
                <p className="muted">
                  {SKILL_HELP[part.key]} {part.key !== "question_technique" && <TurnLinks ids={part.evidence_turn_ids} />}
                </p>
                {part.key === "question_technique" && (
                  <ul className="technique-list">
                    {score.techniques.map((item) => {
                      const done = item.points > 0;
                      return (
                        <li key={item.criterion} className={done ? "done" : "todo"}>
                          <span className="technique-mark" aria-hidden="true">{done ? "✓" : "○"}</span>
                          <div>
                            <strong>{TECHNIQUES[item.criterion].label}</strong>
                            {done ? <TurnLinks ids={item.evidence_turn_ids} /> : <p className="muted">{TECHNIQUES[item.criterion].tip}</p>}
                          </div>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </div>
            ))}
          </div>
        </section>
      )}

      <section className="panel" aria-labelledby="history-title">
        <h2 id="history-title">History checklist</h2>
        <div className="checklist-columns">
          <div>
            <h3>Covered <span className="count">{covered.length}</span></h3>
            {covered.length ? (
              <ul className="checklist">
                {covered.map(({ topic_name, student_question_turn_ids }) => {
                  const asked = turnById(student_question_turn_ids[0]);
                  return (
                    <li key={topic_name} className="covered">
                      <span className="technique-mark" aria-hidden="true">✓</span>
                      <div>
                        <strong>{topicLabel(topic_name)}</strong>
                        {asked && <span className="muted">You asked: “{asked.text}”</span>}
                      </div>
                      <TurnLinks ids={student_question_turn_ids} />
                    </li>
                  );
                })}
              </ul>
            ) : <p className="muted">No key topics were covered yet.</p>}
          </div>
          <div>
            <h3>Missed <span className="count">{missed.length}</span></h3>
            {missed.length ? (
              <ul className="checklist">
                {missed.map(({ topic, question }) => (
                  <li key={topic} className="missed">
                    <span className="technique-mark" aria-hidden="true">○</span>
                    <div>
                      <strong>{topicLabel(topic)}</strong>
                      {question && <span className="muted">Try: “{question}”</span>}
                    </div>
                  </li>
                ))}
              </ul>
            ) : <p className="muted">Nothing missed. Every key topic was covered.</p>}
          </div>
        </div>

        {feedback.patient_facts_revealed.length > 0 && (
          <>
            <h3 className="facts-title">What the patient told you</h3>
            <ul className="facts-list">
              {feedback.patient_facts_revealed.map(({ patient_fact_id, patient_reply_turn_ids, patient_statement }) => (
                <li key={patient_fact_id}>
                  <span>{patient_statement ?? turnById(patient_reply_turn_ids[0])?.text ?? topicLabel(patient_fact_id)}</span>
                  <TurnLinks ids={patient_reply_turn_ids.slice(0, 1)} />
                </li>
              ))}
            </ul>
          </>
        )}
      </section>

      <details
        className="panel transcript-panel"
        open={transcriptOpen}
        onToggle={(event) => setTranscriptOpen((event.target as HTMLDetailsElement).open)}
      >
        <summary>
          <span>Full transcript</span>
          <span className="muted">{session.turns.length} messages</span>
        </summary>
        <div className={highlight ? "transcript-highlight" : undefined} data-highlight={highlight ?? undefined}>
          <Transcript turns={session.turns} highlightTurnId={highlight} />
        </div>
      </details>

      <div className="button-row debrief-actions">
        <Link className="button" href={isDoctor ? "/doctor" : "/student"}>
          {isDoctor ? "Back to Doctor Dashboard" : "Interview another patient"}
        </Link>
      </div>
    </div>
  );
}
