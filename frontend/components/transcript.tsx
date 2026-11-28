"use client";

import { useEffect, useRef } from "react";
import type { Turn } from "../lib/api";

type TranscriptProps = {
  turns: Turn[];
  onSpeakTurn?: (turn: Turn) => void;
  speakingTurnId?: string | null;
};

export function Transcript({ turns, onSpeakTurn, speakingTurnId }: TranscriptProps) {
  const listRef = useRef<HTMLOListElement | null>(null);

  useEffect(() => {
    const el = listRef.current;
    if (el) {
      el.scrollTop = el.scrollHeight;
    }
  }, [turns.length]);

  return (
    <ol className="transcript" ref={listRef} aria-label="Consultation transcript">
      {turns.length === 0 && (
        <li className="empty-chat">
          <strong>Start the interview</strong>
          <p style={{ marginTop: "0.35rem", fontSize: "0.9rem" }}>
            Click <strong>Speak</strong> to talk with your microphone or type a message below.
          </p>
        </li>
      )}
      {turns.map((turn) => {
        const isSpeakingThis = speakingTurnId === turn.turn_id;
        return (
          <li className={"turn " + turn.role} key={turn.turn_id} id={"turn-" + turn.turn_id}>
            <div className="turn-header">
              <span className="turn-label">
                {turn.role === "student" ? "You (Student)" : "Virtual Patient"} · #{turn.seq}
              </span>
              {turn.role === "patient" && onSpeakTurn && (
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
            <p>{turn.text}</p>
          </li>
        );
      })}
    </ol>
  );
}