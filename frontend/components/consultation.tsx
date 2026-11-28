"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { api, readableError, type Session } from "../lib/api";
import { DoctorCaseGuide } from "./doctor-case-guide";
import { Transcript } from "./transcript";

export function Consultation({ id }: { id: string }) {
  const router = useRouter();
  const [session, setSession] = useState<Session | null>(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState<"send" | "finish" | null>(null);
  const [error, setError] = useState("");
  const lastRequest = useRef<{ id: string; text: string } | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    api.session(id, controller.signal).then(setSession).catch((cause) => {
      if (!controller.signal.aborted) setError(readableError(cause));
    });
    return () => controller.abort();
  }, [id]);

  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const question = text.trim();
    if (!question || busy) return;

    const previous = lastRequest.current;
    const request = previous?.text === question ? previous : { id: crypto.randomUUID(), text: question };
    lastRequest.current = request;
    setBusy("send");
    setError("");

    try {
      const pair = await api.exchange(id, request.id, question);
      setSession((current) => {
        if (!current) return current;
        const turns = new Map(current.turns.map((turn) => [turn.turn_id, turn]));
        turns.set(pair.student_turn.turn_id, pair.student_turn);
        turns.set(pair.patient_turn.turn_id, pair.patient_turn);
        return { ...current, turns: [...turns.values()].sort((a, b) => a.seq - b.seq) };
      });
      lastRequest.current = null;
      setText("");
    } catch (cause) {
      setError(readableError(cause));
    } finally {
      setBusy(null);
    }
  }

  async function finish() {
    setBusy("finish");
    setError("");
    try {
      await api.finish(id);
      router.push("/debrief/" + id);
    } catch (cause) {
      setError(readableError(cause));
      setBusy(null);
    }
  }

  return (
    <>
      <section className="page-intro compact">
        <h1>Consultation</h1>
        <p>
          {session && (session.participant_role === "doctor" ? "Doctor session · " : "Student session · ")}
          Ask the simulated patient one question at a time.
        </p>
      </section>
      {session ? (
        <div className="consultation-layout">
          {session.participant_role === "doctor" && <DoctorCaseGuide key={id} id={id} />}
          <section className="panel">
            <h2>Transcript</h2>
            <Transcript turns={session.turns} />
            {session.status === "finished" ? (
              <Link className="button" href={"/debrief/" + id}>Open debrief</Link>
            ) : (
              <form className="composer" onSubmit={send}>
                <label htmlFor="question">Your question</label>
                <textarea id="question" rows={2} maxLength={2000} value={text}
                  onChange={(event) => setText(event.target.value)} disabled={busy !== null} />
                <div className="button-row">
                  <button type="submit" disabled={!text.trim() || busy !== null}>
                    {busy === "send" ? "Sending…" : "Send question"}
                  </button>
                  <button className="secondary" type="button" onClick={finish}
                    disabled={busy !== null || !session.turns.some((turn) => turn.role === "student")}>
                    {busy === "finish" ? "Finishing…" : "Finish consultation"}
                  </button>
                </div>
              </form>
            )}
          </section>
        </div>
      ) : !error && <p role="status">Loading consultation…</p>}
      {error && <p className="error" role="alert">{error}</p>}
    </>
  );
}
