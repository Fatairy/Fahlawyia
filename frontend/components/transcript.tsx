"use client";

import { useEffect, useRef } from "react";
import type { Turn } from "../lib/api";

export type VideoTextProgress = { turnId: string; fraction: number };

export type PendingExchange = {
  studentText: string | null;
  interim?: boolean;
  thinking: boolean;
};

type TranscriptProps = {
  turns: Turn[];
  onPlayTurn?: (turn: Turn) => void;
  activeVideoTurnId?: string | null;
  videoTextProgress?: VideoTextProgress | null;
  pending?: PendingExchange | null;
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

function revealedTextEnd(text: string, fraction: number): number {
  const words = [...text.matchAll(/\S+\s*/gu)];
  const lastWord = words[Math.ceil(fraction * words.length) - 1];
  return lastWord ? lastWord.index + lastWord[0].length : 0;
}

export function Transcript({ turns, onPlayTurn, activeVideoTurnId, videoTextProgress, pending, highlightTurnId }: TranscriptProps) {
  const listRef = useRef<HTMLOListElement | null>(null);
  const studentText = pending?.studentText ?? "";

  useEffect(() => {
    const el = listRef.current;
    if (el) {
      el.scrollTop = el.scrollHeight;
    }
  }, [turns.length, pending?.thinking, studentText]);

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
        const isVideoActive = activeVideoTurnId === turn.turn_id;
        const textEnd = videoTextProgress?.turnId === turn.turn_id
          ? revealedTextEnd(turn.text, videoTextProgress.fraction)
          : turn.text.length;
        return (
          <li className={"turn " + turn.role + (highlightTurnId === turn.turn_id ? " highlighted" : "")}
            key={turn.turn_id} id={"turn-" + turn.turn_id}>
            <div className="turn-header">
              <span className="turn-label">
                {turn.role === "student" ? "You (Student)" : "Virtual Patient"} · #{turn.seq}
              </span>
              {turn.role === "patient" && onPlayTurn && (
                <button
                  type="button"
                  className="speak-replay-btn"
                  onClick={() => onPlayTurn(turn)}
                  title={isVideoActive ? "Stop patient video" : "Play patient video"}
                >
                  {isVideoActive ? "Stop" : "Play"}
                </button>
              )}
            </div>
            <p>
              {turn.text.slice(0, textEnd)}
              {textEnd < turn.text.length && (
                <span className="unrevealed-turn-text" aria-hidden="true">{turn.text.slice(textEnd)}</span>
              )}
            </p>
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
