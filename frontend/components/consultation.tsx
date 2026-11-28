"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, type KeyboardEvent, useCallback, useEffect, useRef, useState } from "react";
import { api, type Exchange, readableError, type Session, type Turn } from "../lib/api";
import {
  MAX_RECORDING_MS,
  playPatient,
  type Recorder,
  startRecording,
  stopPlayback,
  voiceInputSupported,
} from "../lib/voice";
import { Transcript } from "./transcript";

type Phase = "idle" | "recording" | "working" | "speaking";

const PHASE_LABEL: Record<Phase, string> = {
  idle: "Hold the button and speak, or type below.",
  recording: "Listening… release when you have finished your question.",
  working: "The patient is thinking…",
  speaking: "The patient is speaking…",
};

export function Consultation({ id }: { id: string }) {
  const router = useRouter();
  const [session, setSession] = useState<Session | null>(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState<"send" | "finish" | null>(null);
  const [phase, setPhase] = useState<Phase>("idle");
  const [aloud, setAloud] = useState(true);
  const [canTalk, setCanTalk] = useState(false);
  const [error, setError] = useState("");
  const language = session?.language ?? "en";
  const lastRequest = useRef<{ id: string; text: string } | null>(null);
  const recorder = useRef<Recorder | null>(null);
  const holding = useRef(false);
  const limit = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => setCanTalk(voiceInputSupported()), []);

  useEffect(() => {
    const controller = new AbortController();
    api.session(id, controller.signal).then(setSession).catch((cause) => {
      if (!controller.signal.aborted) setError(readableError(cause));
    });
    return () => controller.abort();
  }, [id]);

  useEffect(
    () => () => {
      holding.current = false;
      recorder.current?.cancel();
      stopPlayback();
    },
    [],
  );

  const addPair = useCallback((pair: Exchange) => {
    setSession((current) => {
      if (!current) return current;
      const turns = new Map(current.turns.map((turn) => [turn.turn_id, turn]));
      turns.set(pair.student_turn.turn_id, pair.student_turn);
      turns.set(pair.patient_turn.turn_id, pair.patient_turn);
      return { ...current, turns: [...turns.values()].sort((a, b) => a.seq - b.seq) };
    });
  }, []);

  const speak = useCallback(
    async (turn: Turn) => {
      setPhase("speaking");
      await playPatient(api.speechUrl(id, turn.turn_id), turn.text, language);
      setPhase((current) => current === "speaking" ? "idle" : current);
    },
    [id, language],
  );

  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const question = text.trim();
    if (!question || busy || phase !== "idle") return;

    const previous = lastRequest.current;
    const request = previous?.text === question ? previous : { id: crypto.randomUUID(), text: question };
    lastRequest.current = request;
    setBusy("send");
    setError("");

    let reply: Turn | null = null;
    try {
      const pair = await api.exchange(id, request.id, question);
      addPair(pair);
      reply = pair.patient_turn;
      lastRequest.current = null;
      setText("");
    } catch (cause) {
      setError(readableError(cause));
    } finally {
      setBusy(null);
    }
    if (reply && aloud) await speak(reply);
  }

  async function startTalking() {
    // Pressing the button while Maya is talking interrupts her, like cutting in on a person.
    if ((phase !== "idle" && phase !== "speaking") || busy) return;
    holding.current = true;
    stopPlayback();
    setError("");
    try {
      const started = await startRecording();
      if (!holding.current) return started.cancel(); // released before the mic opened
      recorder.current = started;
      setPhase("recording");
      limit.current = setTimeout(stopTalking, MAX_RECORDING_MS);
    } catch {
      holding.current = false;
      setError("The microphone is not available. Allow microphone access, or type your question.");
    }
  }

  async function stopTalking() {
    holding.current = false;
    if (limit.current) clearTimeout(limit.current);
    const active = recorder.current;
    recorder.current = null;
    if (!active) return;

    setPhase("working");
    const recording = await active.stop();
    if (!recording) {
      setError("That was too short. Hold the button while you speak.");
      setPhase("idle");
      return;
    }
    try {
      const pair = await api.audioExchange(id, crypto.randomUUID(), recording);
      addPair(pair);
      if (aloud) await speak(pair.patient_turn);
      else setPhase("idle");
    } catch (cause) {
      setError(readableError(cause));
      setPhase("idle");
    }
  }

  function talkKey(event: KeyboardEvent<HTMLButtonElement>) {
    if (event.key !== " " || event.repeat) return;
    event.preventDefault();
    if (event.type === "keydown") void startTalking();
    else void stopTalking();
  }

  async function finish() {
    setBusy("finish");
    setError("");
    stopPlayback();
    try {
      await api.finish(id);
      router.push("/debrief/" + id);
    } catch (cause) {
      setError(readableError(cause));
      setBusy(null);
    }
  }

  const lastPatient = session?.turns.findLast((turn) => turn.role === "patient");
  const locked = busy !== null || phase !== "idle";

  return (
    <>
      <section className="page-intro compact">
        <h1>Consultation</h1>
        <p>Ask one question at a time. Use fictional information throughout the exercise.</p>
        <p className="note">AI simulation · Fictional patient · AI-generated voice</p>
      </section>
      {session ? (
        <section className="panel">
          <h2>Transcript</h2>
          <Transcript turns={session.turns} />
          {session.status === "finished" ? (
            <Link className="button" href={"/debrief/" + id}>Open debrief</Link>
          ) : (
            <>
              <div className="voice-controls">
                {canTalk && (
                  <button
                    type="button"
                    className={"talk" + (phase === "recording" ? " recording" : "")}
                    disabled={busy !== null || phase === "working"}
                    onPointerDown={(event) => {
                      event.currentTarget.setPointerCapture(event.pointerId);
                      void startTalking();
                    }}
                    onPointerUp={() => void stopTalking()}
                    onPointerCancel={() => void stopTalking()}
                    onKeyDown={talkKey}
                    onKeyUp={talkKey}
                    aria-pressed={phase === "recording"}
                  >
                    {phase === "recording" ? "Release to send" : "Hold to talk"}
                  </button>
                )}
                <button
                  className="secondary"
                  type="button"
                  disabled={!lastPatient || locked}
                  onClick={() => lastPatient && void speak(lastPatient)}
                >
                  Play reply
                </button>
                <label>
                  <input type="checkbox" checked={aloud} onChange={(event) => setAloud(event.target.checked)} />
                  {" "}Read patient replies aloud
                </label>
                <p role="status" aria-live="polite">{PHASE_LABEL[phase]}</p>
              </div>
              <form className="composer" onSubmit={send}>
                <label htmlFor="question">Your question</label>
                <textarea id="question" rows={2} maxLength={2000} value={text}
                  onChange={(event) => setText(event.target.value)} disabled={locked} />
                <div className="button-row">
                  <button type="submit" disabled={!text.trim() || locked}>
                    {busy === "send" ? "Sending…" : "Send question"}
                  </button>
                  <button className="secondary" type="button" onClick={finish}
                    disabled={locked || !session.turns.some((turn) => turn.role === "student")}>
                    {busy === "finish" ? "Finishing…" : "Finish consultation"}
                  </button>
                </div>
              </form>
            </>
          )}
        </section>
      ) : !error && <p role="status">Loading consultation…</p>}
      {error && <p className="error" role="alert">{error}</p>}
    </>
  );
}
