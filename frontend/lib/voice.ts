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

const MIN_RECORDING_MS = 500;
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

export async function startRecording(live?: LiveRecordingOptions): Promise<Recorder> {
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 },
  });
  const release = () => stream.getTracks().forEach((track) => track.stop());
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
