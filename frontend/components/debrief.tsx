"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api, readableError, type Session } from "../lib/api";
import { difficultyLabel } from "./difficulty";
import { Transcript } from "./transcript";

const labels: Record<string, string> = {
  complaint: "Presenting complaint",
  timing: "Onset",
  triggers: "Triggers",
  remedies: "Remedies tried",
  eye_symptoms: "Eye symptoms",
  previous_episodes: "Previous episodes",
  daily_impact: "Impact on daily activities",
};

const scoreLabels = {
  diagnosis: "Diagnosis",
  history_coverage: "History topics covered",
  facts_elicited: "Distinct facts gathered",
  question_technique: "Question technique",
} as const;

const techniqueLabels = {
  open_question: "Start with an open question about the main concern",
  focused_follow_up: "Use a focused follow-up to gather a new fact",
} as const;

function label(value: string): string {
  return labels[value] ?? value.replaceAll("_", " ");
}

export function DebriefView({ id }: { id: string }) {
  const [session, setSession] = useState<Session | null>(null);
  const [error, setError] = useState("");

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

  const feedback = session?.consultation_feedback;
  const score = session?.score_breakdown;

  function evidence(ids: string[]) {
    return ids.map((turnId) => {
      const turn = session?.turns.find((item) => item.turn_id === turnId);
      return (
        turn && (
          <a key={turnId} href={"#turn-" + turnId}>
            Turn {turn.seq}
          </a>
        )
      );
    });
  }

  return (
    <>
      <section className="page-intro compact">
        <h1>Consultation Assessment</h1>
        <p>Review your diagnosis, the questions you asked, and how you gathered information.</p>
      </section>

      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {!session && !error && <p role="status">Loading assessment…</p>}

      {session && !feedback && (
        <section className="panel">
          <p>{session.status === "finished" ? "Feedback is being prepared." : "Finish the consultation to see your assessment."}</p>
          <Link className="button" href={"/consultation/" + id}>
            Open consultation
          </Link>
        </section>
      )}

      {session && feedback && (
        <>
          <section className="score-banner" aria-label="Score summary">
            <div>
              <span className="turn-label">{score ? "Consultation Score" : "Diagnosis Score"}</span>
              <div className="score-number">{session.score === null ? "Ungraded" : `${session.score} / 100`}</div>
              {session.guessed_disease && (
                <p style={{ marginTop: "0.4rem", marginBottom: 0 }}>
                  <strong>Your diagnosis:</strong> {session.guessed_disease}
                </p>
              )}
            </div>

            <span className="badge">Difficulty: {difficultyLabel(session.difficulty)}</span>
            {session.diagnosis_matched !== null && (
              <span className={`badge ${session.diagnosis_matched ? "success" : "danger"}`}>
                {score?.diagnosis_match_method === "typo" ? "Diagnosis accepted with a spelling correction"
                  : session.diagnosis_matched ? "Correct Diagnosis" : "Incorrect Diagnosis"}
              </span>
            )}
          </section>
          {session.feedback_status === "checklist" && <p className="note">Checklist feedback based on the saved consultation.</p>}

          <div className="debrief-grid">
            {score && (
              <section className="panel full-width">
                <h2>How your score was earned</h2>
                <ul className="evidence-list">
                  {(Object.keys(scoreLabels) as (keyof typeof scoreLabels)[]).map((key) => (
                    <li key={key}>
                      <strong>{scoreLabels[key]}</strong> {score[key].points} / {score[key].max_points}{" "}
                      {key !== "question_technique" && (
                        <span className="evidence-links">{evidence(score[key].evidence_turn_ids)}</span>
                      )}
                    </li>
                  ))}
                </ul>
                <h3>Question technique</h3>
                <ul className="evidence-list">
                  {score.techniques.map((item) => (
                    <li key={item.criterion}>
                      {techniqueLabels[item.criterion]} {item.points} / {item.max_points}{" "}
                      <span className="evidence-links">{evidence(item.evidence_turn_ids)}</span>
                    </li>
                  ))}
                </ul>
              </section>
            )}

            <section className="panel">
              <h2>Topics you asked about</h2>
              {feedback.topics_asked_about.length ? (
                <ul className="evidence-list">
                  {feedback.topics_asked_about.map(({ topic_name, student_question_turn_ids }) => (
                    <li key={topic_name}>
                      <strong>{label(topic_name)}</strong>
                      {student_question_turn_ids.map((turnId) => {
                        const turn = session.turns.find((item) => item.turn_id === turnId);
                        return turn ? (
                          <div key={turnId}>
                            <q>{turn.text}</q>{" "}
                            <span className="evidence-links">{evidence([turnId])}</span>
                          </div>
                        ) : null;
                      })}
                    </li>
                  ))}
                </ul>
              ) : (
                <p>No matching questions recorded.</p>
              )}
            </section>

            <section className="panel">
              <h2>Facts you elicited</h2>
              {feedback.patient_facts_revealed.length ? (
                <ul className="evidence-list">
                  {feedback.patient_facts_revealed.map(({ patient_fact_id, patient_reply_turn_ids, patient_statement }) => (
                    <li key={patient_fact_id}>
                      {patient_statement ?? session.turns.find((turn) => turn.turn_id === patient_reply_turn_ids[0])?.text ?? label(patient_fact_id)}{" "}
                      <span className="evidence-links">{evidence(patient_reply_turn_ids)}</span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p>No case facts were elicited.</p>
              )}
            </section>

            <section className="panel">
              <h2>Questions to try next</h2>
              {feedback.topics_to_review.length ? (
                <ul className="evidence-list">
                  {feedback.topics_to_review.map(({ topic, question }) => (
                    <li key={topic}>{question ?? label(topic)}</li>
                  ))}
                </ul>
              ) : (
                <p>You covered every question in the checklist.</p>
              )}
            </section>

            <section className="panel">
              <h2>Communication</h2>
              {(["strength", "improvement"] as const).map((kind) => {
                const observation = feedback.communication_feedback[kind];
                return (
                  <div className="observation" key={kind}>
                    <h3>{kind === "strength" ? "One strength" : "One improvement"}</h3>
                    {observation ? (
                      <>
                        <p>{observation.observation}</p>
                        <span className="evidence-links">{evidence([observation.turn_id])}</span>
                      </>
                    ) : (
                      <p>Insufficient transcript evidence.</p>
                    )}
                  </div>
                );
              })}
            </section>

            <section className="panel full-width">
              <h2>Saved transcript</h2>
              <Transcript turns={session.turns} />
              <div className="button-row">
                <Link className="button" href={session.participant_role === "doctor" ? "/doctor" : "/student"}>
                  {session.participant_role === "doctor" ? "Back to Doctor Dashboard" : "Interview another patient"}
                </Link>
              </div>
            </section>
          </div>
        </>
      )}
    </>
  );
}
