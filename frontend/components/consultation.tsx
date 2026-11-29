"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { api, ApiError, readableError, type CaseGuide, type Session, type Turn } from "../lib/api";
import { LiveConsultation, LiveTransportError, type ConsultationSubmission, type LiveStatus } from "../lib/live-consultation";
import { MAX_RECORDING_MS, startRecording, voiceInputSupported, type Recorder } from "../lib/voice";
import { difficultyLabel } from "./difficulty";
import { PatientAvatar } from "./patient-avatar";
import { Transcript, type PendingExchange, type VideoTextProgress } from "./transcript";

type TextSubmission = Extract<ConsultationSubmission, { kind: "text" }>;
type RecordingSubmission = Extract<ConsultationSubmission, { kind: "audio" }>;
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
  const [autoPlayVideo, setAutoPlayVideo] = useState(true);
  const [videoEnabled, setVideoEnabled] = useState(false);
  const [video, setVideo] = useState<{ url: string; turnId: string } | null>(null);
  const [loadingVideoTurnId, setLoadingVideoTurnId] = useState<string | null>(null);
  const [speakingTurnId, setSpeakingTurnId] = useState<string | null>(null);
  const [videoTextProgress, setVideoTextProgress] = useState<VideoTextProgress | null>(null);
  const [liveStatus, setLiveStatus] = useState<LiveStatus>("connecting");
  const [pending, setPending] = useState<PendingExchange | null>(null);
  const [handsFree, setHandsFree] = useState(false);
  const [notice, setNotice] = useState("");

  const inFlight = useRef(false);
  const lastText = useRef<TextSubmission | null>(null);
  const recorder = useRef<Recorder | null>(null);
  const recorderAttempt = useRef<string | null>(null);
  const recordingTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const videoRequest = useRef<AbortController | null>(null);
  const videoElement = useRef<HTMLVideoElement>(null);
  const live = useRef<LiveConsultation | null>(null);
  const resumeAfterVideo = useRef(false);
  const handsFreeOn = useRef(false);
  const partialText = useRef("");
  const toggleRecordingRef = useRef<() => Promise<void>>(async () => {});

  useEffect(() => {
    if (video) return () => URL.revokeObjectURL(video.url);
  }, [video]);

  useEffect(() => {
    setVideo(null);
    setVideoTextProgress(null);
    const controller = new AbortController();
    const { signal } = controller;
    api.session(id, signal).then(async (saved) => {
      if (signal.aborted) return;
      setSession(saved);
      if (saved.status === "active") {
        const client = new LiveConsultation(id, (status) => {
          if (!signal.aborted) setLiveStatus(status);
        });
        live.current = client;
        void client.connect().catch(() => {});
      }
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
    api.voiceStatus(signal).then(({ enabled, video_avatar_enabled }) => {
      if (!signal.aborted) {
        setMicEnabled(enabled && voiceInputSupported());
        setVideoEnabled(video_avatar_enabled);
      }
    }).catch(() => {});
    return () => {
      controller.abort();
      inFlight.current = false;
      recorderAttempt.current = null;
      if (recordingTimer.current) clearTimeout(recordingTimer.current);
      recorder.current?.cancel();
      recorder.current = null;
      live.current?.close();
      live.current = null;
      videoRequest.current?.abort();
      videoRequest.current = null;
      handsFreeOn.current = false;
    };
  }, [id]);

  function stopVideo() {
    videoRequest.current?.abort();
    videoRequest.current = null;
    resumeAfterVideo.current = false;
    videoElement.current?.pause();
    setSpeakingTurnId(null);
    setLoadingVideoTurnId(null);
    setVideoTextProgress(null);
  }

  function listenAgain() {
    if (!handsFreeOn.current || recorder.current || recorderAttempt.current || inFlight.current) return;
    void toggleRecordingRef.current();
  }

  function setHandsFreeMode(enabled: boolean, message = "") {
    handsFreeOn.current = enabled;
    setHandsFree(enabled);
    setNotice(message);
  }

  function finishVideo() {
    const shouldResume = resumeAfterVideo.current;
    stopVideo();
    if (shouldResume) listenAgain();
  }

  function playVideo(turn: Turn, resumeListening = false) {
    stopVideo();
    resumeAfterVideo.current = resumeListening;
    setError("");
    setLoadingVideoTurnId(turn.turn_id);
    setVideoTextProgress({ turnId: turn.turn_id, fraction: 0 });
    const controller = new AbortController();
    videoRequest.current = controller;
    void api.patientVideo(id, turn.turn_id, controller.signal).then((blob) => {
      if (videoRequest.current !== controller) return;
      setVideo({ url: URL.createObjectURL(blob), turnId: turn.turn_id });
    }).catch((cause) => {
      if (videoRequest.current === controller) {
        setVideoTextProgress(null);
        setError(readableError(cause));
        if (resumeAfterVideo.current && handsFreeOn.current) {
          setHandsFreeMode(false, "Hands-free paused after a video error. Select it again to continue.");
        }
        resumeAfterVideo.current = false;
      }
    }).finally(() => {
      if (videoRequest.current !== controller) return;
      videoRequest.current = null;
      setLoadingVideoTurnId(null);
    });
  }

  function toggleTurnVideo(turn: Turn) {
    if ((loadingVideoTurnId ?? speakingTurnId) === turn.turn_id) {
      stopVideo();
      return;
    }
    const player = videoElement.current;
    if (player && video?.turnId === turn.turn_id && player.readyState > 0) {
      const shouldResume = resumeAfterVideo.current;
      stopVideo();
      resumeAfterVideo.current = shouldResume;
      setError("");
      player.currentTime = 0;
      void player.play().catch(() => {
        setError("The patient video could not be played. Select Play to try again.");
      });
      return;
    }
    playVideo(turn);
  }

  function begin(action: "send" | "finish" | "refresh") {
    if (inFlight.current) return false;
    inFlight.current = true;
    setBusy(action);
    setError("");
    stopVideo();
    return true;
  }

  function complete() {
    inFlight.current = false;
    setBusy(null);
  }

  async function sendTurn(submission: ConsultationSubmission) {
    if (!begin("send")) return;
    const client = live.current;
    setPending({ studentText: submission.kind === "text" ? submission.text : submission.transcript ?? null, thinking: true });
    if (submission.kind === "text") setText("");
    try {
      const overHttp = () => submission.kind === "text"
        ? api.exchange(id, submission.id, submission.text)
        : api.audioExchange(id, submission.id, submission.blob);
      const pair = client
        ? await client.sendTurn(submission).catch((cause) => {
          if (!(cause instanceof LiveTransportError) || live.current !== client) throw cause;
          return overHttp();
        })
        : await overHttp();
      if (live.current !== client) return;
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
      if (autoPlayVideo && videoEnabled) playVideo(pair.patient_turn, true);
      else setTimeout(listenAgain, 0);
    } catch (cause) {
      if (live.current !== client) return;
      setError(readableError(cause));
      // Do not keep reopening the microphone after a failed turn.
      if (handsFreeOn.current) setHandsFreeMode(false, "Hands-free paused after an error. Select it again to continue.");
      // Put an unsent question back so the student can retry it with the same request ID.
      if (submission.kind === "text") setText((current) => current || submission.text);
      if (submission.kind === "audio") {
        const rejected = cause instanceof ApiError && (cause.status < 500 || cause.status === 503);
        setRetryAudio(rejected ? null : submission);
      }
    } finally {
      if (live.current === client) {
        setPending(null);
        complete();
      }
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
    if (!attempt || recorderAttempt.current !== attempt) return;
    recorderAttempt.current = null;
    setRecording(null);
    const transcript = partialText.current.trim() || undefined;
    partialText.current = "";
    if (!blob) {
      setPending(null);
      setError("The recording was too short. Try again or type your question.");
      if (handsFreeOn.current) setHandsFreeMode(false);
      return;
    }
    await sendTurn({ kind: "audio", id: attempt, blob, streamed: active.streamed, transcript });
  }

  function abandonRecording(attempt: string) {
    if (recorderAttempt.current !== attempt) return;
    if (recordingTimer.current) clearTimeout(recordingTimer.current);
    recorder.current?.cancel();
    recorder.current = null;
    recorderAttempt.current = null;
    partialText.current = "";
    setPending(null);
    setRecording(null);
  }

  async function toggleRecording() {
    if (recorder.current) {
      await finishRecording();
      return;
    }
    if (!micEnabled || inFlight.current || recorderAttempt.current || retryAudio) return;
    const attempt = crypto.randomUUID();
    recorderAttempt.current = attempt;
    partialText.current = "";
    setRecording("opening");
    setError("");
    stopVideo();
    try {
      const client = live.current;
      const active = await startRecording(client?.maxPcmBytes ? {
        maxBytes: client.maxPcmBytes,
        open: () => client.startRecording(attempt, false, (words) => {
          if (recorderAttempt.current !== attempt) return;
          // Show the student's words as they speak.
          partialText.current = words;
          setPending({ studentText: words, interim: true, thinking: false });
        }),
        append: (chunk) => client.appendRecording(attempt, chunk),
        cancel: () => client.cancelRecording(attempt),
      } : undefined, {
        // Send as soon as the student stops talking, instead of waiting for a click.
        onSilence: () => {
          if (recorderAttempt.current === attempt) void finishRecording();
        },
        onNoSpeech: () => {
          abandonRecording(attempt);
          if (handsFreeOn.current) setHandsFreeMode(false, "Hands-free paused because no speech was heard.");
        },
      });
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
      partialText.current = "";
      setPending(null);
      setRecording(null);
      setError("Microphone access is unavailable. You can type your question below.");
      if (handsFreeOn.current) setHandsFreeMode(false);
    }
  }
  toggleRecordingRef.current = toggleRecording;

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
        <div className="interview-heading">
          {session && (
            <div className="interview-avatar">
              {video ? (
                <video
                  ref={videoElement}
                  className="interview-avatar-video"
                  src={video.url}
                  aria-label={`Video reply from ${session.patient_name ?? "the patient"}`}
                  autoPlay
                  playsInline
                  onPlay={() => {
                    setSpeakingTurnId(video.turnId);
                    setVideoTextProgress((current) => current?.turnId === video.turnId
                      ? current
                      : { turnId: video.turnId, fraction: 0 });
                  }}
                  onPause={() => setSpeakingTurnId(null)}
                  onEnded={finishVideo}
                  onTimeUpdate={(event) => {
                    const { currentTime, duration } = event.currentTarget;
                    if (currentTime >= 10) {
                      finishVideo();
                    } else if (Number.isFinite(duration) && duration > 0) {
                      const fraction = Math.min(1, currentTime / duration);
                      setVideoTextProgress((current) => current?.turnId === video.turnId
                        ? { turnId: video.turnId, fraction }
                        : current);
                    }
                  }}
                  onError={() => {
                    if (resumeAfterVideo.current && handsFreeOn.current) {
                      setHandsFreeMode(false, "Hands-free paused after a video error. Select it again to continue.");
                    }
                    stopVideo();
                    setVideo(null);
                    setError("The patient video could not be played. Select Play to try again.");
                  }}
                />
              ) : <PatientAvatar key={session.case_id} caseId={session.case_id} name={session.patient_name ?? ""} />}
              <div className="interview-video-status" role="status">
                {loadingVideoTurnId && (
                  <>
                    <span className="interview-video-spinner" aria-hidden="true" />
                    <span className="interview-video-status-text">Generating patient video</span>
                  </>
                )}
              </div>
            </div>
          )}
          <div>
            <h1>{session?.patient_name ? `Interview: ${session.patient_name}` : "Patient Consultation"}</h1>
            <p>Speak or type questions to the simulated patient. Both are saved in your transcript.</p>
          </div>
        </div>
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
              {liveStatus === "ready" && session.status === "active" && <span className="live-dot" aria-hidden="true" />}
              <strong style={{ fontSize: "0.94rem", color: "var(--navy)" }}>{session.patient_name ?? "Virtual Patient"}</strong>
              {session.status === "active" && <span className="badge" role="status">
                {liveStatus === "ready" ? "Live connected" : liveStatus === "fallback" ? "Standard connection" : "Connecting live…"}
              </span>}
              <span className="badge">{difficultyLabel(session.difficulty)}</span>
              {speakingTurnId && <span className="badge primary">Patient speaking…</span>}
            </div>
            <div style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
              {videoEnabled && <button
                type="button"
                className={`voice-toggle ${autoPlayVideo ? "active" : ""}`}
                aria-pressed={autoPlayVideo}
                disabled={recording !== null || busy !== null}
                onClick={() => {
                  if (autoPlayVideo) stopVideo();
                  setAutoPlayVideo((previous) => !previous);
                }}
              >
                {`Patient Video: ${autoPlayVideo ? "ON" : "OFF"}`}
              </button>}
              <span className="badge">{session.turns.length} messages</span>
            </div>
          </div>

          <Transcript
            turns={session.turns}
            onPlayTurn={videoEnabled && !recording && !busy ? toggleTurnVideo : undefined}
            activeVideoTurnId={loadingVideoTurnId ?? speakingTurnId}
            videoTextProgress={videoTextProgress}
            pending={pending}
          />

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
                  {recording === "opening" ? "Opening microphone…" : "Listening… It sends when you pause."}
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
                <div className="button-row">
                <button type="button" className={`mic-button ${recording === "active" ? "recording" : ""}`}
                  onClick={() => void toggleRecording()}
                  disabled={busy !== null || !micEnabled || recording === "opening" || retryAudio !== null}
                  title={micEnabled ? "Record your question" : "Microphone input is unavailable. You can type your question."}>
                  {recording === "active" ? "⏹ Send Now" : "🎙️ Speak"}
                </button>
                <button type="button" className={`voice-toggle ${handsFree ? "active" : ""}`}
                  aria-pressed={handsFree} disabled={!micEnabled || retryAudio !== null}
                  title="Listen automatically after each patient reply"
                  onClick={() => {
                    const enabled = !handsFree;
                    setHandsFreeMode(enabled);
                    if (enabled && !speakingTurnId && !loadingVideoTurnId && !videoTextProgress) listenAgain();
                  }}>
                  {handsFree ? "🎧 Hands-free: ON" : "🎧 Hands-free: OFF"}
                </button>
                </div>
                <div className="button-row">
                  <button className="secondary" type="button" disabled={composerLocked || !hasAskedQuestion}
                    onClick={() => {
                      if (isDoctor || session.can_score_diagnosis === false) void finishConsultation();
                      else { stopVideo(); setError(""); setShowDiagnosisBox(true); }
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

      {notice && <p className="note" role="status">{notice}</p>}
      {error && <p className="error" role="alert">{error}</p>}
    </>
  );
}
