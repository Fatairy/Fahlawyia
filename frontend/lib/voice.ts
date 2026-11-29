// Browser-side voice helpers: push-to-talk recording and patient playback.

import { pcmWave, PCM_SAMPLE_RATE, prepareLiveAudio } from "./live-speech";

export type Recorder = {
  streamed: boolean;
  /** Stop and return the recording. Resolves to null if it was too short to be speech. */
  stop: () => Promise<Blob | null>;
  /** Stop and throw the audio away. */
  cancel: () => void;
};

export type LiveRecordingOptions = {
  maxBytes: number;
  open: () => boolean;
  append: (chunk: ArrayBuffer) => void;
  cancel: () => void;
};

export type SilenceHandlers = {
  /** The student spoke and then went quiet: send the turn. */
  onSilence: () => void;
  /** Nobody spoke at all: throw the recording away. */
  onNoSpeech: () => void;
};

const MIN_RECORDING_MS = 500;
const SILENCE_AFTER_SPEECH_MS = 900;
const SPEECH_CONFIRM_MS = 150;
const NO_SPEECH_TIMEOUT_MS = 8_000;
const VAD_INTERVAL_MS = 50;

/**
 * Watch microphone loudness and call back when the student finishes speaking.
 * Thresholds follow the room's background level, so a quiet room and a noisy one both work.
 */
function watchSilence(stream: MediaStream, handlers: SilenceHandlers): () => void {
  const context = prepareLiveAudio();
  if (!context) return () => {};
  let source: MediaStreamAudioSourceNode;
  const analyser = context.createAnalyser();
  const muted = context.createGain();
  analyser.fftSize = 1024;
  muted.gain.value = 0;
  try {
    source = context.createMediaStreamSource(stream);
    source.connect(analyser).connect(muted).connect(context.destination);
  } catch {
    return () => {};
  }
  const samples = new Float32Array(analyser.fftSize);
  const startedAt = performance.now();
  let floor: number | undefined;
  let loudMs = 0;
  let quietMs = 0;
  let heardSpeech = false;
  let done = false;

  const timer = setInterval(() => {
    if (done) return;
    analyser.getFloatTimeDomainData(samples);
    let sum = 0;
    for (const value of samples) sum += value * value;
    const level = Math.sqrt(sum / samples.length);
    floor = floor === undefined ? level : level < floor * 2 ? floor * 0.95 + level * 0.05 : floor;
    const speaking = level > Math.max(0.015, floor * 3);
    const quiet = level < Math.max(0.01, floor * 2);
    if (!heardSpeech) {
      loudMs = speaking ? loudMs + VAD_INTERVAL_MS : 0;
      if (loudMs >= SPEECH_CONFIRM_MS) heardSpeech = true;
      else if (performance.now() - startedAt > NO_SPEECH_TIMEOUT_MS) finish(handlers.onNoSpeech);
      return;
    }
    quietMs = quiet ? quietMs + VAD_INTERVAL_MS : 0;
    if (quietMs >= SILENCE_AFTER_SPEECH_MS) finish(handlers.onSilence);
  }, VAD_INTERVAL_MS);

  function stop() {
    if (done) return;
    done = true;
    clearInterval(timer);
    source.disconnect();
    analyser.disconnect();
    muted.disconnect();
  }

  function finish(callback: () => void) {
    stop();
    callback();
  }

  return stop;
}
export const MAX_RECORDING_MS = 15_000;
const workletModules = new WeakMap<AudioContext, Promise<void>>();

function pickMimeType(): string | undefined {
  // Chrome and Firefox give WebM/Opus (small and cheap to transcribe); Safari gives MP4.
  return ["audio/webm;codecs=opus", "audio/webm", "audio/mp4"].find((type) =>
    MediaRecorder.isTypeSupported(type),
  );
}

export function voiceInputSupported(): boolean {
  return typeof window !== "undefined" && !!navigator.mediaDevices?.getUserMedia && "MediaRecorder" in window;
}

async function streamRecording(stream: MediaStream, release: () => void, live: LiveRecordingOptions): Promise<Recorder | null> {
  const context = prepareLiveAudio();
  if (context?.sampleRate !== PCM_SAMPLE_RATE || !context.audioWorklet) return null;

  let worklet: AudioWorkletNode;
  try {
    const loading = workletModules.get(context)
      ?? context.audioWorklet.addModule("/live-voice-processor.js");
    workletModules.set(context, loading);
    await loading;
    if (context.state !== "running") return null;
    worklet = new AudioWorkletNode(context, "vip-live-voice", { channelCount: 1 });
  } catch {
    workletModules.delete(context);
    return null;
  }

  const source = context.createMediaStreamSource(stream);
  const muted = context.createGain();
  muted.gain.value = 0;
  try {
    source.connect(worklet).connect(muted).connect(context.destination);
    if (!live.open()) {
      source.disconnect();
      worklet.disconnect();
      muted.disconnect();
      return null;
    }
  } catch {
    source.disconnect();
    worklet.disconnect();
    muted.disconnect();
    return null;
  }

  const startedAt = Date.now();
  const chunks: ArrayBuffer[] = [];
  const limit = live.maxBytes - (live.maxBytes % 2);
  let bytes = 0;
  let settled = false;
  let flushTimeout: ReturnType<typeof setTimeout> | undefined;
  let finish: (cancelled: boolean) => void;
  const finished = new Promise<Blob | null>((resolve) => {
    finish = (cancelled) => {
      if (settled) return;
      settled = true;
      clearTimeout(flushTimeout);
      source.disconnect();
      worklet.disconnect();
      worklet.port.close();
      muted.disconnect();
      release();
      const recorded = !cancelled && Date.now() - startedAt >= MIN_RECORDING_MS && bytes >= 1500;
      if (!recorded) live.cancel();
      resolve(recorded ? pcmWave(chunks) : null);
      chunks.length = 0;
    };
  });

  worklet.port.onmessage = ({ data }: MessageEvent<ArrayBuffer | "finished">) => {
    if (settled) return;
    if (data === "finished") return finish(false);
    if (!(data instanceof ArrayBuffer) || bytes >= limit) return;
    const chunk = data.byteLength <= limit - bytes ? data : data.slice(0, limit - bytes);
    bytes += chunk.byteLength;
    chunks.push(chunk);
    live.append(chunk);
  };
  worklet.onprocessorerror = () => finish(true);

  return {
    streamed: true,
    stop: () => {
      if (!settled && !flushTimeout) {
        worklet.port.postMessage("flush");
        flushTimeout = setTimeout(() => finish(false), 300);
      }
      return finished;
    },
    cancel: () => finish(true),
  };
}

export async function startRecording(live?: LiveRecordingOptions, silence?: SilenceHandlers): Promise<Recorder> {
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 },
  });
  let stopWatching = () => {};
  const release = () => {
    stopWatching();
    stream.getTracks().forEach((track) => track.stop());
  };
  if (silence) stopWatching = watchSilence(stream, silence);
  if (live) {
    const recording = await streamRecording(stream, release, live);
    if (recording) return recording;
  }
  const mimeType = pickMimeType();
  let recorder: MediaRecorder;
  try {
    recorder = new MediaRecorder(stream, { ...(mimeType ? { mimeType } : {}), audioBitsPerSecond: 24_000 });
  } catch (error) {
    release();
    throw error;
  }
  const chunks: Blob[] = [];
  const startedAt = Date.now();
  let cancelled = false;
  recorder.ondataavailable = (event) => event.data.size && chunks.push(event.data);

  const finished = new Promise<Blob | null>((resolve) => {
    recorder.onerror = () => {
      release();
      resolve(null);
    };
    recorder.onstop = () => {
      release();
      const long = Date.now() - startedAt >= MIN_RECORDING_MS;
      resolve(!cancelled && long && chunks.length ? new Blob(chunks, { type: recorder.mimeType || mimeType }) : null);
    };
  });
  try {
    recorder.start();
  } catch (error) {
    release();
    throw error;
  }
  const halt = () => recorder.state !== "inactive" && recorder.stop();

  return {
    streamed: false,
    stop: () => {
      halt();
      return finished;
    },
    cancel: () => {
      cancelled = true;
      halt();
      release();
    },
  };
}

let current: { stop: () => void } | null = null;

export function stopPlayback() {
  const playback = current;
  current = null;
  playback?.stop();
  if (typeof speechSynthesis !== "undefined") speechSynthesis.cancel();
}

/**
 * Play the patient's line. Uses the server's synthesised voice; if that is unavailable
 * it falls back to browser speech when available.
 */
export function playPatient(url: string, text: string, language: "en" | "de" = "en"): Promise<void> {
  stopPlayback();
  return new Promise((resolve) => {
    const audio = new Audio(url);
    let fallbackStarted = false;
    const finish = () => {
      if (current === playback) current = null;
      resolve();
    };
    const playback = { stop: () => {
      audio.pause();
      finish();
    } };
    current = playback;
    const fallback = () => {
      if (current !== playback || fallbackStarted) return;
      fallbackStarted = true;
      audio.pause();
      if (typeof speechSynthesis === "undefined") return finish();
      const utterance = new SpeechSynthesisUtterance(text);
      utterance.lang = language === "de" ? "de-DE" : "en-GB";
      utterance.onend = utterance.onerror = finish;
      speechSynthesis.speak(utterance);
    };
    audio.onended = finish;
    audio.onerror = fallback;
    audio.play().catch(fallback);
  });
}
