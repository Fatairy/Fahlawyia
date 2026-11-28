"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, type KeyboardEvent, useCallback, useEffect, useRef, useState } from "react";
import { api, readableError, type Session, type Turn } from "../lib/api";
import { Transcript } from "./transcript";

interface SpeechRecognitionAlternativeLike {
  transcript: string;
}

interface SpeechRecognitionResultLike {
  isFinal: boolean;
  0: SpeechRecognitionAlternativeLike;
}

interface SpeechRecognitionEventLike {
  resultIndex: number;
  results: ArrayLike<SpeechRecognitionResultLike>;
}

interface SpeechRecognitionErrorEventLike {
  error: string;
}

interface BrowserSpeechRecognition {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onstart: (() => void) | null;
  onresult: ((event: SpeechRecognitionEventLike) => void) | null;
  onerror: ((event: SpeechRecognitionErrorEventLike) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

type SpeechRecognitionConstructor = new () => BrowserSpeechRecognition;

function getSpeechRecognitionConstructor(): SpeechRecognitionConstructor | null {
  if (typeof window === "undefined") return null;
  const win = window as unknown as {
    SpeechRecognition?: SpeechRecognitionConstructor;
    webkitSpeechRecognition?: SpeechRecognitionConstructor;
  };
  return win.SpeechRecognition ?? win.webkitSpeechRecognition ?? null;
}

function selectPatientVoice(gender?: string): SpeechSynthesisVoice | null {
  if (typeof window === "undefined" || !("speechSynthesis" in window)) return null;
  const voices = window.speechSynthesis.getVoices();
  const englishVoices = voices.filter((v) => v.lang.toLowerCase().startsWith("en"));
  if (englishVoices.length === 0) return null;

  const g = (gender ?? "").toLowerCase();
  if (g === "female") {
    const match = englishVoices.find((v) =>
      /(female|samantha|victoria|karen|zira|aria|jenny|libby|sonia|google uk english female)/i.test(
        v.name
      )
    );
    if (match) return match;
  } else if (g === "male") {
    const match = englishVoices.find((v) =>
      /(male|daniel|david|alex|mark|guy|ryan|thomas|google uk english male)/i.test(v.name)
    );
    if (match) return match;
  }
  return englishVoices[0];
}

export function Consultation({ id }: { id: string }) {
  const router = useRouter();
  const [session, setSession] = useState<Session | null>(null);
  const [text, setText] = useState("");
  const [showDiagnosisBox, setShowDiagnosisBox] = useState(false);
  const [diagnosis, setDiagnosis] = useState("");
  const [studentName, setStudentName] = useState("Student");
  const [busy, setBusy] = useState<"send" | "finish" | null>(null);
  const [error, setError] = useState("");

  // Voice states
  const [speechSupported, setSpeechSupported] = useState(false);
  const [isListening, setIsListening] = useState(false);
  const [autoSendVoice, setAutoSendVoice] = useState(true);
  const [voiceOutputEnabled, setVoiceOutputEnabled] = useState(true);
  const [speakingTurnId, setSpeakingTurnId] = useState<string | null>(null);
  const [voiceNotice, setVoiceNotice] = useState("");

  const lastRequest = useRef<{ id: string; text: string } | null>(null);
  const recognitionRef = useRef<BrowserSpeechRecognition | null>(null);
  const spokenTurnIdsRef = useRef<Set<string>>(new Set());
  const transcriptBufferRef = useRef("");

  const stopAudio = useCallback(() => {
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
    setSpeakingTurnId(null);
  }, []);

  const speakTurn = useCallback(
    (turn: Turn, gender?: string) => {
      if (typeof window === "undefined" || !("speechSynthesis" in window)) return;

      // Toggle off if the user clicks Stop on the currently playing turn
      if (speakingTurnId === turn.turn_id) {
        stopAudio();
        return;
      }

      window.speechSynthesis.cancel();
      const utterance = new SpeechSynthesisUtterance(turn.text);
      utterance.lang = "en-US";
      utterance.rate = 1.0;

      const chosenVoice = selectPatientVoice(gender ?? session?.patient_gender);
      if (chosenVoice) {
        utterance.voice = chosenVoice;
      }

      utterance.onstart = () => setSpeakingTurnId(turn.turn_id);
      utterance.onend = () => setSpeakingTurnId((curr) => (curr === turn.turn_id ? null : curr));
      utterance.onerror = () => setSpeakingTurnId((curr) => (curr === turn.turn_id ? null : curr));

      window.speechSynthesis.speak(utterance);
    },
    [session?.patient_gender, speakingTurnId, stopAudio]
  );

  useEffect(() => {
    setSpeechSupported(Boolean(getSpeechRecognitionConstructor()));
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      // Preload browser voices
      window.speechSynthesis.getVoices();
    }
    return () => {
      recognitionRef.current?.stop();
      stopAudio();
    };
  }, [stopAudio]);

  useEffect(() => {
    const controller = new AbortController();
    api
      .session(id, controller.signal)
      .then((loaded) => {
        setSession(loaded);
        // Speak the initial patient greeting automatically if voice output is enabled
        const latestPatientTurn = [...loaded.turns]
          .reverse()
          .find((turn) => turn.role === "patient");
        if (
          latestPatientTurn &&
          loaded.status === "active" &&
          !spokenTurnIdsRef.current.has(latestPatientTurn.turn_id)
        ) {
          spokenTurnIdsRef.current.add(latestPatientTurn.turn_id);
          if (voiceOutputEnabled) {
            speakTurn(latestPatientTurn, loaded.patient_gender);
          }
        }
      })
      .catch((cause) => {
        if (!controller.signal.aborted) setError(readableError(cause));
      });
    return () => controller.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);

  const sendMessage = useCallback(
    async (overrideText?: string) => {
      const question = (overrideText ?? text).trim();
      if (!question || busy) return;

      stopAudio();
      const previous = lastRequest.current;
      const request =
        previous?.text === question ? previous : { id: crypto.randomUUID(), text: question };
      lastRequest.current = request;
      setBusy("send");
      setError("");
      setVoiceNotice("");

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

        if (voiceOutputEnabled && !spokenTurnIdsRef.current.has(pair.patient_turn.turn_id)) {
          spokenTurnIdsRef.current.add(pair.patient_turn.turn_id);
          speakTurn(pair.patient_turn);
        }
      } catch (cause) {
        setError(readableError(cause));
      } finally {
        setBusy(null);
      }
    },
    [busy, id, speakTurn, stopAudio, text, voiceOutputEnabled]
  );

  function toggleListening() {
    if (isListening) {
      recognitionRef.current?.stop();
      return;
    }

    const RecognitionCtor = getSpeechRecognitionConstructor();
    if (!RecognitionCtor) {
      setVoiceNotice("Speech recognition is not supported in this browser. Use Chrome or Edge, or type below.");
      return;
    }

    stopAudio();
    setError("");
    setVoiceNotice("");

    const recognition = new RecognitionCtor();
    recognition.lang = "en-US";
    recognition.continuous = false;
    recognition.interimResults = true;
    recognitionRef.current = recognition;

    const basePrefix = text.trim() ? text.trim() + " " : "";
    transcriptBufferRef.current = "";

    recognition.onstart = () => {
      setIsListening(true);
    };

    recognition.onresult = (event: SpeechRecognitionEventLike) => {
      let combined = "";
      for (let i = 0; i < event.results.length; i++) {
        combined += event.results[i][0].transcript;
      }
      transcriptBufferRef.current = combined.trim();
      setText(basePrefix + combined);
    };

    recognition.onerror = (event: SpeechRecognitionErrorEventLike) => {
      setIsListening(false);
      if (event.error === "no-speech") {
        setVoiceNotice("No speech detected. Click Speak and try again.");
      } else if (event.error === "not-allowed") {
        setError("Microphone permission was blocked. Allow microphone access in your browser settings.");
      } else if (event.error !== "aborted") {
        setVoiceNotice(`Microphone stopped (${event.error}). You can try again or type your message.`);
      }
    };

    recognition.onend = () => {
      setIsListening(false);
      const finalSpoken = (basePrefix + transcriptBufferRef.current).trim();
      if (autoSendVoice && finalSpoken) {
        void sendMessage(finalSpoken);
      }
    };

    recognition.start();
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void sendMessage();
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      void sendMessage();
    }
  }

  async function submitDiagnosis(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!diagnosis.trim() || busy) return;

    recognitionRef.current?.stop();
    stopAudio();
    setBusy("finish");
    setError("");
    try {
      await api.finish(id, diagnosis, studentName);
      router.push("/debrief/" + id);
    } catch (cause) {
      setError(readableError(cause));
      setBusy(null);
    }
  }

  const hasAskedQuestion = Boolean(session?.turns.some((turn) => turn.role === "student"));

  return (
    <>
      <section className="page-header">
        <Link className="back-link" href="/student">← Back to Patient List</Link>
        <h1>{session?.patient_name ? `Interview: ${session.patient_name}` : "Patient Consultation"}</h1>
        <p>Talk with your microphone or type questions — both are saved in your written transcript.</p>
      </section>

      {session ? (
        <section className="chat-shell">
          <div className="chat-topbar">
            <div style={{ display: "flex", alignItems: "center", gap: "0.6rem" }}>
              <span className="live-dot" aria-hidden="true" />
              <strong style={{ fontSize: "0.94rem", color: "var(--navy)" }}>
                {session.patient_name ?? "Virtual Patient"}
              </strong>
              {speakingTurnId && <span className="badge primary">Patient speaking…</span>}
            </div>

            <div style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
              <button
                type="button"
                className={`voice-toggle ${voiceOutputEnabled ? "active" : ""}`}
                onClick={() => {
                  if (voiceOutputEnabled) stopAudio();
                  setVoiceOutputEnabled((prev) => !prev);
                }}
              >
                {voiceOutputEnabled ? "🔊 Patient Voice: ON" : "🔇 Patient Voice: OFF"}
              </button>
              <span className="badge">{session.turns.length} messages</span>
            </div>
          </div>

          <Transcript
            turns={session.turns}
            onSpeakTurn={(turn) => speakTurn(turn)}
            speakingTurnId={speakingTurnId}
          />

          {session.status === "finished" ? (
            <div className="composer">
              <Link className="button" href={"/debrief/" + id}>
                View Assessment & Score →
              </Link>
            </div>
          ) : showDiagnosisBox ? (
            <form className="diagnosis-box" onSubmit={submitDiagnosis}>
              <div>
                <h3 style={{ marginBottom: "0.25rem" }}>Submit Final Diagnosis</h3>
                <p style={{ color: "var(--muted)", fontSize: "0.9rem", marginBottom: 0 }}>
                  Enter the condition or disease you suspect based on your interview.
                </p>
              </div>

              <div className="form-grid">
                <div className="field">
                  <label htmlFor="diagnosis">Suspected Disease</label>
                  <input
                    id="diagnosis"
                    type="text"
                    placeholder="e.g. Allergic rhinitis"
                    value={diagnosis}
                    onChange={(event) => setDiagnosis(event.target.value)}
                    disabled={busy !== null}
                    required
                    autoFocus
                  />
                </div>

                <div className="field">
                  <label htmlFor="studentName">Student Name</label>
                  <input
                    id="studentName"
                    type="text"
                    value={studentName}
                    onChange={(event) => setStudentName(event.target.value)}
                    disabled={busy !== null}
                  />
                </div>
              </div>

              <div className="button-row">
                <button type="submit" disabled={!diagnosis.trim() || busy !== null}>
                  {busy === "finish" ? "Evaluating Consultation…" : "Submit Diagnosis & Get Score"}
                </button>
                <button
                  className="secondary"
                  type="button"
                  onClick={() => setShowDiagnosisBox(false)}
                  disabled={busy !== null}
                >
                  Resume Conversation
                </button>
              </div>
            </form>
          ) : (
            <form className="composer" onSubmit={handleSubmit}>
              {isListening && (
                <div className="voice-status-bar listening" role="status">
                  <span>🎙️ Listening… Speak your question clearly now.</span>
                  <span>Click &ldquo;Stop Speaking&rdquo; when finished</span>
                </div>
              )}

              {voiceNotice && !isListening && (
                <div className="voice-status-bar" role="status">
                  <span>{voiceNotice}</span>
                </div>
              )}

              <textarea
                id="question"
                rows={2}
                maxLength={2000}
                placeholder="Speak using the microphone button or type your question here… (Enter to send)"
                value={text}
                onChange={(event) => setText(event.target.value)}
                onKeyDown={handleKeyDown}
                disabled={busy !== null}
              />

              <div className="button-row" style={{ justifyContent: "space-between" }}>
                <div className="button-row">
                  <button
                    type="button"
                    className={`mic-button ${isListening ? "recording" : ""}`}
                    onClick={toggleListening}
                    disabled={busy !== null || !speechSupported}
                    title={
                      speechSupported
                        ? "Speak your question to the patient"
                        : "Voice input requires Chrome or Edge"
                    }
                  >
                    {isListening ? "⏹ Stop Speaking" : "🎙️ Speak"}
                  </button>

                  {speechSupported && (
                    <label className="checkbox-inline">
                      <input
                        type="checkbox"
                        checked={autoSendVoice}
                        onChange={(e) => setAutoSendVoice(e.target.checked)}
                      />
                      Auto-send after speaking
                    </label>
                  )}
                </div>

                <div className="button-row">
                  <button
                    className="secondary"
                    type="button"
                    onClick={() => {
                      recognitionRef.current?.stop();
                      stopAudio();
                      setShowDiagnosisBox(true);
                    }}
                    disabled={busy !== null || !hasAskedQuestion}
                  >
                    End Conversation
                  </button>
                  <button type="submit" disabled={!text.trim() || busy !== null || isListening}>
                    {busy === "send" ? "Patient replying…" : "Send Message"}
                  </button>
                </div>
              </div>
            </form>
          )}
        </section>
      ) : (
        !error && <p role="status">Connecting to patient…</p>
      )}

      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </>
  );
}