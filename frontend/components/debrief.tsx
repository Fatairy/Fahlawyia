"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api, readableError, type Session } from "../lib/api";
import { topicLabel } from "../lib/topics";
import { DoctorCaseGuide } from "./doctor-case-guide";
import { Transcript } from "./transcript";

export function DebriefView({ id }: { id: string }) {
  const [session, setSession] = useState<Session | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    api.session(id, controller.signal).then(setSession).catch((cause) => {
      if (!controller.signal.aborted) setError(readableError(cause));
    });
    return () => controller.abort();
  }, [id]);

  const debrief = session?.debrief;

  function evidence(ids: string[]) {
    return ids.map((turnId) => {
      const turn = session?.turns.find((item) => item.turn_id === turnId);
      return turn && <a key={turnId} href={"#turn-" + turnId}>Turn {turn.seq}</a>;
    });
  }

  return (
    <>
      <section className="page-intro compact">
        <h1>Consultation debrief</h1>
        {session?.debrief_status === "checklist" && <p>Checklist feedback based on the saved consultation.</p>}
      </section>
      {error && <p className="error" role="alert">{error}</p>}
      {!session && !error && <p role="status">Loading debrief…</p>}
      {session && !debrief && (
        <section className="panel">
          <p>Finish the consultation to see the debrief.</p>
          <Link className="button" href={"/consultation/" + id}>Open consultation</Link>
        </section>
      )}
      {session && debrief && (
        <div className="debrief-grid">
          <section className="panel">
            <h2>Topics you asked about</h2>
            {debrief.asked.length ? (
              <ul className="evidence-list">
                {debrief.asked.map(({ topic, student_turn_ids }) => (
                  <li key={topic}>{topicLabel(topic)} <span className="evidence-links">{evidence(student_turn_ids)}</span></li>
                ))}
              </ul>
            ) : <p>No matching questions recorded.</p>}
          </section>
          <section className="panel">
            <h2>Facts you elicited</h2>
            {debrief.elicited.length ? (
              <ul className="evidence-list">
                {debrief.elicited.map(({ fact, patient_turn_ids, display_text }) => {
                  const citedReply = session.turns.find((turn) => patient_turn_ids.includes(turn.turn_id));
                  return (
                    <li key={fact}>
                      {display_text ?? citedReply?.text ?? topicLabel(fact)}{" "}
                      <span className="evidence-links">{evidence(patient_turn_ids)}</span>
                    </li>
                  );
                })}
              </ul>
            ) : <p>No case facts were elicited.</p>}
          </section>
          <section className="panel">
            <h2>Questions to try next</h2>
            {debrief.missed.length ? (
              <ul className="evidence-list">
                {debrief.missed.map(({ topic, question, teaching_ref }) => {
                  const source = session.sources?.find((item) => item.source_id === teaching_ref?.[0]);
                  const note = source?.notes?.find((item) => item.id === teaching_ref?.[1]);
                  return (
                    <li key={topic}>
                      <span>{question ?? topicLabel(topic)}</span>
                      {note && <p className="note">{note.text}</p>}
                      {source && <a className="source-link" href={source.url}>{source.title} · {source.publisher}</a>}
                    </li>
                  );
                })}
              </ul>
            ) : <p>You covered every question in the checklist.</p>}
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
                  ) : <p>Insufficient transcript evidence.</p>}
                </div>
              );
            })}
          </section>
          {session.participant_role === "doctor" && <DoctorCaseGuide key={id} id={id} />}
          <section className="panel full-width">
            <h2>Saved transcript</h2>
            <Transcript turns={session.turns} />
            <Link className="button secondary" href="/">New consultation</Link>
          </section>
        </div>
      )}
    </>
  );
}
