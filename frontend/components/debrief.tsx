"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api, readableError, type Session } from "../lib/api";
import { Transcript } from "./transcript";

const labels: Record<string, string> = {
  complaint: "Presenting complaint",
  timing: "Onset",
  triggers: "Triggers",
  remedies: "Remedies tried",
  eye_symptoms: "Eye symptoms",
  previous_episodes: "Previous episodes",
  daily_impact: "Impact on daily activities",
  nasal: "Sneezing and runny nose",
  onset: "Symptoms began three weeks ago",
  park: "Symptoms worsen while cycling through the park",
  eyes: "Itchy and watery eyes",
  no_remedy: "No remedies tried",
  no_fever: "No fever",
  no_wheeze: "No wheezing",
  previous_spring: "Similar symptoms last spring",
  impact: "Interruptions while cycling to work",
};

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

  const debrief = session?.debrief;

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
        <p>Review your diagnostic accuracy and history-taking coverage.</p>
      </section>

      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {!session && !error && <p role="status">Loading assessment…</p>}

      {session && !debrief && (
        <section className="panel">
          <p>End the consultation and submit a diagnosis to see your assessment.</p>
          <Link className="button" href={"/consultation/" + id}>
            Open consultation
          </Link>
        </section>
      )}

      {session && debrief && (
        <>
          <section className="score-banner" aria-label="Score summary">
            <div>
              <span className="turn-label">Overall Assessment Score</span>
              <div className="score-number">{session.score ?? 0} / 100</div>
              {session.guessed_disease && (
                <p style={{ marginTop: "0.4rem", marginBottom: 0 }}>
                  <strong>Your diagnosis:</strong> {session.guessed_disease}
                  {session.actual_disease && (
                    <>
                      {" "}
                      · <strong>Actual disease:</strong> {session.actual_disease}
                    </>
                  )}
                </p>
              )}
            </div>

            {typeof session.diagnosis_correct === "boolean" && (
              <span className={`badge ${session.diagnosis_correct ? "success" : "danger"}`}>
                {session.diagnosis_correct ? "Correct Diagnosis" : "Incorrect Diagnosis"}
              </span>
            )}
          </section>

          <div className="debrief-grid">
            <section className="panel">
              <h2>Topics you asked about</h2>
              {debrief.asked.length ? (
                <ul className="evidence-list">
                  {debrief.asked.map(({ topic, student_turn_ids }) => (
                    <li key={topic}>
                      {label(topic)}{" "}
                      <span className="evidence-links">{evidence(student_turn_ids)}</span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p>No matching questions recorded.</p>
              )}
            </section>

            <section className="panel">
              <h2>Facts you elicited</h2>
              {debrief.elicited.length ? (
                <ul className="evidence-list">
                  {debrief.elicited.map(({ fact, patient_turn_ids }) => (
                    <li key={fact}>
                      {label(fact)}{" "}
                      <span className="evidence-links">{evidence(patient_turn_ids)}</span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p>No case facts were elicited.</p>
              )}
            </section>

            <section className="panel">
              <h2>Questions to try next</h2>
              {debrief.missed.length ? (
                <ul className="evidence-list">
                  {debrief.missed.map(({ topic, question, teaching_ref }) => {
                    const source = session.sources?.find(
                      (item) => item.source_id === teaching_ref?.[0]
                    );
                    const note = source?.notes?.find((item) => item.id === teaching_ref?.[1]);
                    return (
                      <li key={topic}>
                        <span>{question}</span>
                        {note && <p className="note">{note.text}</p>}
                        {source && (
                          <a className="source-link" href={source.url}>
                            {source.title} · {source.publisher}
                          </a>
                        )}
                      </li>
                    );
                  })}
                </ul>
              ) : (
                <p>You covered every question in the checklist.</p>
              )}
            </section>

            <section className="panel">
              <h2>Communication</h2>
              {(["strength", "improvement"] as const).map((kind) => {
                const observation = debrief.communication[kind];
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
                <Link className="button" href="/student">
                  Interview another patient
                </Link>
              </div>
            </section>
          </div>
        </>
      )}
    </>
  );
}