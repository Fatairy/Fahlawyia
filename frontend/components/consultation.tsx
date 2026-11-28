"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { api, ApiError, readableError, type CaseGuide, type Session, type Turn } from "../lib/api";
import { MAX_RECORDING_MS, playPatient, startRecording, stopPlayback, voiceInputSupported, type Recorder } from "../lib/voice";
import { Transcript } from "./transcript";

type TextSubmission = { kind: "text"; id: string; text: string };
type RecordingSubmission = { kind: "audio"; id: string; blob: Blob };
type DiagnosisSubmission = { diagnosis: string; student_name: string };

export function Consultation({ id }: { id: string }) {
  const router = useRouter();
  const [session, setSession] = useState<Session | null>(null);
  const [guide, setGuide] = useState<CaseGuide | null>(null);
  const [guideError, setGuideError] = useState("");
  const [text, setText] = useState("");
  const [showDiagnosisBox, setShowDiagnosisBox] = useState(false);
  const [diagnosis, setDiagnosis] = useState("");
  const [studentName, setStudentName] = useState("Student");
  const [busy, setBusy] = useState<"send" | "finish" | "refresh" | null>(null);
  const [error, setError] = useState("");
  const [micEnabled, setMicEnabled] = useState(false);
  const [recording, setRecording] = useState<"opening" | "active" | null>(null);
  const [retryAudio, setRetryAudio] = useState<RecordingSubmission | null>(null);
  const [voiceOutputEnabled, setVoiceOutputEnabled] = useState(true);
  const [speakingTurnId, setSpeakingTurnId] = useState<string | null>(null);

  const inFlight = useRef(false);
  const lastText = useRef<TextSubmission | null>(null);
  const recorder = useRef<Recorder | null>(null);
  const recorderAttempt = useRef<symbol | null>(null);
  const recordingTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const activePlayback = useRef<{ turnId: string } | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    api.session(id, signal).then(async (saved) => {
      if (signal.aborted) return;
      setSession(saved);
      if (saved.participant_role === "doctor") {
        try {
          const caseGuide = await api.caseGuide(id, signal);
          if (!signal.aborted) setGuide(caseGuide);
        } catch (cause) {
          if (!signal.aborted) setGuideError(readableError(cause));
        }
      }
    }).catch((cause) => {
      if (!signal.aborted) setError(readableError(cause));
    });
    if (voiceInputSupported()) {
      api.voiceStatus(signal).then(({ enabled }) => {
        if (!signal.aborted) setMicEnabled(enabled);
      }).catch(() => {
        if (!signal.aborted) setMicEnabled(false);
      });
    }
    return () => {
      controller.abort();
      recorderAttempt.current = null;
      if (recordingTimer.current) clearTimeout(recordingTimer.current);
      recorder.current?.cancel();
      recorder.current = null;
      activePlayback.current = null;
      stopPlayback();
    };
  }, [id]);

  function stopAudio() {
    activePlayback.current = null;
    stopPlayback();
    setSpeakingTurnId(null);
  }

  function speakTurn(turn: Turn) {
    if (activePlayback.current?.turnId === turn.turn_id) {
      stopAudio();
      return;
    }
    const playback = { turnId: turn.turn_id };
    activePlayback.current = playback;
    setSpeakingTurnId(turn.turn_id);
    void playPatient(api.speechUrl(id, turn.turn_id), turn.text, session?.language).finally(() => {
      if (activePlayback.current === playback) {
        activePlayback.current = null;
        setSpeakingTurnId(null);
      }
    });
  }

  function begin(action: "send" | "finish" | "refresh") {
    if (inFlight.current) return false;
    inFlight.current = true;
    setBusy(action);
    setError("");
    stopAudio();
    return true;
  }

  function complete() {
    inFlight.current = false;
    setBusy(null);
  }

  async function sendTurn(submission: TextSubmission | RecordingSubmission) {
    if (!begin("send")) return;
    try {
      const pair = submission.kind === "text"
        ? await api.exchange(id, submission.id, submission.text)
        : await api.audioExchange(id, submission.id, submission.blob);
      setSession((current) => {
        if (!current) return current;
        const turns = new Map(current.turns.map((turn) => [turn.turn_id, turn]));
        turns.set(pair.student_turn.turn_id, pair.student_turn);
        turns.set(pair.patient_turn.turn_id, pair.patient_turn);
        return { ...current, turns: [...turns.values()].sort((left, right) => left.seq - right.seq) };
      });
      if (submission.kind === "text") {
        lastText.current = null;
        setText("");
      } else {
        setRetryAudio(null);
      }
      if (voiceOutputEnabled) speakTurn(pair.patient_turn);
    } catch (cause) {
      setError(readableError(cause));
      if (submission.kind === "audio") {
        const rejected = cause instanceof ApiError && (cause.status < 500 || cause.status === 503);
        setRetryAudio(rejected ? null : submission);
      }
    } finally {
      complete();
    }
  }

  function sendMessage() {
    const question = text.trim();
    if (!question || recording || retryAudio || inFlight.current) return;
    const previous = lastText.current;
    const submission: TextSubmission = previous?.text === question
      ? previous
      : { kind: "text", id: crypto.randomUUID(), text: question };
    lastText.current = submission;
    void sendTurn(submission);
  }

  async function finishRecording() {
    const active = recorder.current;
    if (!active) return;
    if (recordingTimer.current) clearTimeout(recordingTimer.current);
    recorder.current = null;
    const attempt = recorderAttempt.current;
    const blob = await active.stop();
    if (recorderAttempt.current !== attempt) return;
    recorderAttempt.current = null;
    setRecording(null);
    if (!blob) {
      setError("The recording was too short. Try again or type your question.");
      return;
    }
    await sendTurn({ kind: "audio", id: crypto.randomUUID(), blob });
  }

  async function toggleRecording() {
    if (recorder.current) {
      await finishRecording();
      return;
    }
    if (!micEnabled || inFlight.current || recorderAttempt.current || retryAudio) return;
    const attempt = Symbol();
    recorderAttempt.current = attempt;
    setRecording("opening");
    setError("");
    stopAudio();
    try {
      const active = await startRecording();
      if (recorderAttempt.current !== attempt) {
        active.cancel();
        return;
      }
      recorder.current = active;
      setRecording("active");
      recordingTimer.current = setTimeout(() => void finishRecording(), MAX_RECORDING_MS);
    } catch {
      if (recorderAttempt.current !== attempt) return;
      recorderAttempt.current = null;
      setRecording(null);
      setError("Microphone access is unavailable. You can type your question below.");
    }
  }

  async function reloadTranscript() {
    if (!begin("refresh")) return;
    try {
      setSession(await api.session(id));
      setRetryAudio(null);
    } catch (cause) {
      setError(readableError(cause));
    } finally {
      complete();
    }
  }

  async function finishConsultation(submission?: DiagnosisSubmission) {
    if (!begin("finish")) return;
    try {
      await api.finish(id, submission);
      router.push("/debrief/" + id);
    } catch (cause) {
      setError(readableError(cause));
      complete();
    }
  }

  function submitDiagnosis(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (diagnosis.trim() && studentName.trim()) {
      void finishConsultation({ diagnosis: diagnosis.trim(), student_name: studentName.trim() });
    }
  }

  const isDoctor = session?.participant_role === "doctor";
  const hasAskedQuestion = session?.turns.some((turn) => turn.role === "student") ?? false;
  const composerLocked = busy !== null || recording !== null || retryAudio !== null;

  return (
    <>
      <section className="page-header">
        <Link className="back-link" href={isDoctor ? "/doctor" : "/student"}>
          {isDoctor ? "← Back to Doctor Dashboard" : "← Back to Patient List"}
        </Link>
        <h1>{session?.patient_name ? `Interview: ${session.patient_name}` : "Patient Consultation"}</h1>
        <p>Speak or type questions to the simulated patient. Both are saved in your transcript.</p>
      </section>

      {isDoctor && (
        <details className="panel" open>
          <summary>Doctor Case Guide</summary>
          {guideError && <p className="error" role="alert">{guideError}</p>}
          {!guide && !guideError && <p role="status">Loading case guide…</p>}
          {guide && (
            <>
              <h3>Patient findings</h3>
              <ul>{guide.findings.map(({ topic, text: finding }, index) => <li key={index}>{topic.replaceAll("_", " ")} — {finding}</li>)}</ul>
              <h3>Questions to explore</h3>
              <ul>{guide.checklist.map(({ topic, question }) => <li key={topic}>{question ?? topic.replaceAll("_", " ")}</li>)}</ul>
            </>
          )}
        </details>
      )}

      {session ? (
        <section className="chat-shell">
          <div className="chat-topbar">
            <div style={{ display: "flex", alignItems: "center", gap: "0.6rem" }}>
              <span className="live-dot" aria-hidden="true" />
              <strong style={{ fontSize: "0.94rem", color: "var(--navy)" }}>{session.patient_name ?? "Virtual Patient"}</strong>
              {speakingTurnId && <span className="badge primary">Patient speaking…</span>}
            </div>
            <div style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
              <button
                type="button"
                className={`voice-toggle ${voiceOutputEnabled ? "active" : ""}`}
                disabled={recording !== null || busy !== null}
                onClick={() => {
                  if (voiceOutputEnabled) stopAudio();
                  setVoiceOutputEnabled((previous) => !previous);
                }}
              >
                {voiceOutputEnabled ? "🔊 Patient Voice: ON" : "🔇 Patient Voice: OFF"}
              </button>
              <span className="badge">{session.turns.length} messages</span>
            </div>
          </div>

          <Transcript turns={session.turns} onSpeakTurn={recording ? undefined : speakTurn} speakingTurnId={speakingTurnId} />

          {session.status === "finished" ? (
            <div className="composer"><Link className="button" href={"/debrief/" + id}>View Assessment →</Link></div>
          ) : showDiagnosisBox ? (
            <form className="diagnosis-box" onSubmit={submitDiagnosis}>
              <h3>Submit Final Diagnosis</h3>
              <div className="form-grid">
                <div className="field">
                  <label htmlFor="diagnosis">Suspected Disease</label>
                  <input id="diagnosis" value={diagnosis} onChange={(event) => setDiagnosis(event.target.value)}
                    maxLength={160} disabled={busy !== null} required autoFocus />
                </div>
                <div className="field">
                  <label htmlFor="studentName">Student Name</label>
                  <input id="studentName" value={studentName} onChange={(event) => setStudentName(event.target.value)}
                    maxLength={100} disabled={busy !== null} required />
                </div>
              </div>
              <div className="button-row">
                <button type="submit" disabled={!diagnosis.trim() || !studentName.trim() || busy !== null}>
                  {busy === "finish" ? "Evaluating Consultation…" : "Submit Diagnosis & Get Score"}
                </button>
                <button type="button" className="secondary" disabled={busy !== null} onClick={() => void finishConsultation()}>
                  Finish Without Scoring
                </button>
                <button type="button" className="secondary" disabled={busy !== null} onClick={() => setShowDiagnosisBox(false)}>
                  Resume Conversation
                </button>
              </div>
            </form>
          ) : (
            <form className="composer" onSubmit={(event) => { event.preventDefault(); sendMessage(); }}>
              {recording && (
                <div className="voice-status-bar listening" role="status">
                  {recording === "opening" ? "Opening microphone…" : "Listening… Select Stop Speaking to send."}
                </div>
              )}
              {retryAudio && (
                <div className="button-row">
                  <button type="button" disabled={busy !== null} onClick={() => void sendTurn(retryAudio)}>Retry Recording</button>
                  <button type="button" disabled={busy !== null} className="secondary" onClick={() => void reloadTranscript()}>
                    Reload Saved Transcript
                  </button>
                </div>
              )}
              <textarea id="question" aria-label="Your question" rows={2} maxLength={2000} placeholder="Type your question here…"
                value={text} onChange={(event) => setText(event.target.value)} disabled={composerLocked}
                onKeyDown={(event) => {
                  if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
                    event.preventDefault();
                    sendMessage();
                  }
                }} />
              <div className="button-row" style={{ justifyContent: "space-between" }}>
                <button type="button" className={`mic-button ${recording === "active" ? "recording" : ""}`}
                  onClick={() => void toggleRecording()}
                  disabled={busy !== null || !micEnabled || recording === "opening" || retryAudio !== null}
                  title={micEnabled ? "Record your question" : "Microphone input is unavailable. You can type your question."}>
                  {recording === "active" ? "⏹ Stop Speaking" : "🎙️ Speak"}
                </button>
                <div className="button-row">
                  <button className="secondary" type="button" disabled={composerLocked || !hasAskedQuestion}
                    onClick={() => {
                      if (isDoctor || session.can_score_diagnosis === false) void finishConsultation();
                      else { stopAudio(); setError(""); setShowDiagnosisBox(true); }
                    }}>
                    {isDoctor ? "Finish Preview" : session.can_score_diagnosis === false ? "Finish & Review" : "End Conversation"}
                  </button>
                  <button type="submit" disabled={!text.trim() || composerLocked}>
                    {busy === "send" ? "Patient replying…" : "Send Message"}
                  </button>
                </div>
              </div>
            </form>
          )}
        </section>
      ) : !error && <p role="status">Connecting to patient…</p>}

      {error && <p className="error" role="alert">{error}</p>}
    </>
  );
}
