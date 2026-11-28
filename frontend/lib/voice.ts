// Browser-side voice helpers: push-to-talk recording and patient playback.

export type Recorder = {
  /** Stop and return the recording. Resolves to null if it was too short to be speech. */
  stop: () => Promise<Blob | null>;
  /** Stop and throw the audio away. */
  cancel: () => void;
};

const MIN_RECORDING_MS = 500;
export const MAX_RECORDING_MS = 15_000;

function pickMimeType(): string | undefined {
  // Chrome and Firefox give WebM/Opus (small and cheap to transcribe); Safari gives MP4.
  return ["audio/webm;codecs=opus", "audio/webm", "audio/mp4"].find((type) =>
    MediaRecorder.isTypeSupported(type),
  );
}

export function voiceInputSupported(): boolean {
  return typeof window !== "undefined" && !!navigator.mediaDevices?.getUserMedia && "MediaRecorder" in window;
}

export async function startRecording(): Promise<Recorder> {
  // Echo cancellation keeps Maya's own voice out of the next recording on speakers.
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 },
  });
  const mimeType = pickMimeType();
  // Low bitrate: speech needs very little, and fewer bytes mean a faster upload.
  const recorder = new MediaRecorder(stream, { ...(mimeType ? { mimeType } : {}), audioBitsPerSecond: 24_000 });
  const chunks: Blob[] = [];
  const startedAt = Date.now();
  recorder.ondataavailable = (event) => event.data.size && chunks.push(event.data);
  recorder.start();

  const release = () => stream.getTracks().forEach((track) => track.stop());
  const finished = new Promise<Blob | null>((resolve) => {
    recorder.onstop = () => {
      release();
      const long = Date.now() - startedAt >= MIN_RECORDING_MS;
      resolve(long && chunks.length ? new Blob(chunks, { type: recorder.mimeType || mimeType }) : null);
    };
  });
  const halt = () => recorder.state !== "inactive" && recorder.stop();

  return {
    stop: () => {
      halt();
      return finished;
    },
    cancel: () => {
      chunks.length = 0;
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
 * (no key, outage, budget used up) it falls back to the browser's built-in voice so the
 * consultation never goes silent.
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
