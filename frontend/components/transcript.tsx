"use client";

import { useEffect, useRef, useState } from "react";
import type { Turn } from "../lib/api";

/** Roughly how fast the patient voice speaks, so typed text keeps pace with the audio. */
const SPOKEN_CHARS_PER_SECOND = 15;

export type PendingExchange = {
  /** The student's words before the server saves them; null while a recording is processed. */
  studentText: string | null;
  /** Live words while the student is still speaking. */
  interim?: boolean;
  thinking: boolean;
};

export type RevealState = { turnId: string; phase: "waiting" | "typing" };

type TranscriptProps = {
  turns: Turn[];
  onSpeakTurn?: (turn: Turn) => void;
  speakingTurnId?: string | null;
  pending?: PendingExchange | null;
  reveal?: RevealState | null;
  /** Briefly emphasise a turn the reader jumped to. */
  highlightTurnId?: string | null;
};

function ThinkingDots({ label }: { label: string }) {
  return (
    <span className="thinking-dots" role="status" aria-label={label}>
      <span />
      <span />
      <span />
    </span>
  );
}

function TypedText({ text }: { text: string }) {
  const [shown, setShown] = useState(0);
  useEffect(() => {
    const started = performance.now();
    const timer = setInterval(() => {
      const next = Math.ceil(((performance.now() - started) / 1000) * SPOKEN_CHARS_PER_SECOND);
      setShown(Math.min(text.length, next));
      if (next >= text.length) clearInterval(timer);
    }, 40);
    return () => clearInterval(timer);
  }, [text]);
  return (
    <p aria-label={text}>
      <span aria-hidden="true">{text.slice(0, shown)}</span>
    </p>
  );
}

export function Transcript({ turns, onSpeakTurn, speakingTurnId, pending, reveal, highlightTurnId }: TranscriptProps) {
  const listRef = useRef<HTMLOListElement | null>(null);
  const studentText = pending?.studentText ?? "";

  useEffect(() => {
    const el = listRef.current;
    if (el) {
      el.scrollTop = el.scrollHeight;
    }
  }, [turns.length, pending?.thinking, studentText, reveal?.phase]);

  return (
    <ol className="transcript" ref={listRef} aria-label="Consultation transcript">
      {turns.length === 0 && !pending && (
        <li className="empty-chat">
          <strong>Start the interview</strong>
          <p style={{ marginTop: "0.35rem", fontSize: "0.9rem" }}>
            Click <strong>Speak</strong> to talk with your microphone or type a message below.
          </p>
        </li>
      )}
      {turns.map((turn) => {
        const isSpeakingThis = speakingTurnId === turn.turn_id;
        const revealing = reveal?.turnId === turn.turn_id ? reveal.phase : null;
        return (
          <li className={"turn " + turn.role + (highlightTurnId === turn.turn_id ? " highlighted" : "")}
            key={turn.turn_id} id={"turn-" + turn.turn_id}>
            <div className="turn-header">
              <span className="turn-label">
                {turn.role === "student" ? "You (Student)" : "Virtual Patient"} · #{turn.seq}
              </span>
              {turn.role === "patient" && onSpeakTurn && !revealing && (
                <button
                  type="button"
                  className="speak-replay-btn"
                  onClick={() => onSpeakTurn(turn)}
                  title={isSpeakingThis ? "Stop audio" : "Listen to patient response"}
                >
                  {isSpeakingThis ? "⏹ Stop" : "🔊 Listen"}
                </button>
              )}
            </div>
            {revealing === "waiting" ? (
              <p><ThinkingDots label="The patient is about to answer" /></p>
            ) : revealing === "typing" ? (
              <TypedText text={turn.text} />
            ) : (
              <p>{turn.text}</p>
            )}
          </li>
        );
      })}
      {pending && (
        <li className={"turn student pending" + (pending.interim ? " interim" : "")} aria-live="polite">
          <div className="turn-header">
            <span className="turn-label">
              You (Student) · {pending.interim ? "listening…" : "sending…"}
            </span>
          </div>
          {pending.studentText ? <p>{pending.studentText}</p> : <p><ThinkingDots label="Processing your recording" /></p>}
        </li>
      )}
      {pending?.thinking && (
        <li className="turn patient pending">
          <div className="turn-header">
            <span className="turn-label">Virtual Patient</span>
          </div>
          <p><ThinkingDots label="The patient is thinking" /></p>
        </li>
      )}
    </ol>
  );
}
