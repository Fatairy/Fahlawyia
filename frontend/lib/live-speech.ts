export const PCM_SAMPLE_RATE = 24_000;
export type SpeechFormat = "pcm16" | "mp3";

export type SpeechPlayer = {
  start: (format: SpeechFormat, sampleRate?: number) => void;
  write: (chunk: ArrayBuffer) => void;
  end: () => void;
  fail: () => void;
  stop: () => void;
  stopped: () => boolean;
};

let context: AudioContext | undefined;

/** Unlock audio on the same gesture that sends, records, or replays a turn. */
export function prepareLiveAudio(): AudioContext | undefined {
  try {
    context ??= new AudioContext({ sampleRate: PCM_SAMPLE_RATE });
    if (context.state === "suspended") void context.resume().catch(() => {});
    return context;
  } catch {
    return undefined;
  }
}

export function pcmWave(chunks: ArrayBuffer[], sampleRate = PCM_SAMPLE_RATE): Blob {
  const size = chunks.reduce((total, chunk) => total + chunk.byteLength, 0);
  const header = new ArrayBuffer(44);
  const view = new DataView(header);
  view.setUint32(0, 0x52494646); // RIFF
  view.setUint32(4, size + 36, true);
  view.setUint32(8, 0x57415645); // WAVE
  view.setUint32(12, 0x666d7420); // format
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true); // PCM
  view.setUint16(22, 1, true); // mono
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  view.setUint32(36, 0x64617461); // data
  view.setUint32(40, size, true);
  return new Blob([header, ...chunks], { type: "audio/wav" });
}

/** Schedule PCM as it arrives. Buffer other formats or when Web Audio is unavailable. */
export function createSpeechPlayer({
  play, complete, interrupted, audible,
}: {
  play: (url?: string) => Promise<void>;
  complete: () => void;
  interrupted: () => void;
  /** Called once, when the patient can first be heard. */
  audible?: () => void;
}): SpeechPlayer {
  let format: SpeechFormat | undefined;
  let rate = PCM_SAMPLE_RATE;
  let audio: AudioContext | undefined;
  let firstStart: number | undefined;
  let nextStart = 0;
  let extraByte: number | undefined;
  let ended = false;
  let stopped = false;
  let heard = false;
  const chunks: ArrayBuffer[] = [];

  function markAudible() {
    if (heard) return;
    heard = true;
    audible?.();
  }
  const sources = new Set<AudioBufferSourceNode>();

  function finish() {
    if (stopped) return;
    stopped = true;
    complete();
  }

  function stop() {
    stopped = true;
    sources.forEach((source) => source.stop());
    sources.clear();
    chunks.length = 0;
  }

  function fail() {
    if (stopped) return;
    if (audio && firstStart !== undefined && audio.currentTime >= firstStart) {
      stop();
      interrupted();
      complete();
      return;
    }
    sources.forEach((source) => source.stop());
    sources.clear();
    chunks.length = 0;
    markAudible();
    void play().finally(finish);
  }

  return {
    start(recordingFormat, sampleRate) {
      if (stopped) return;
      format = recordingFormat;
      if (sampleRate) rate = sampleRate;
      if (format === "pcm16" && context?.state === "running") audio = context;
    },
    write(chunk) {
      if (stopped || !format) return;
      if (!audio) {
        chunks.push(chunk);
        return;
      }
      // A provider can split a 16-bit sample across wire frames.
      let input = new Uint8Array(chunk);
      if (extraByte !== undefined) {
        const joined = new Uint8Array(input.length + 1);
        joined[0] = extraByte;
        joined.set(input, 1);
        input = joined;
      }
      extraByte = input.length % 2 ? input[input.length - 1] : undefined;
      const samples = Math.floor(input.length / 2);
      if (!samples) return;
      const pcm = new DataView(input.buffer);
      const buffer = audio.createBuffer(1, samples, rate);
      const output = buffer.getChannelData(0);
      for (let i = 0; i < samples; i++) output[i] = pcm.getInt16(i * 2, true) / 32768;
      const player = audio.createBufferSource();
      player.buffer = buffer;
      player.connect(audio.destination);
      sources.add(player);
      const start = nextStart > audio.currentTime ? nextStart : audio.currentTime + 0.06;
      if (firstStart === undefined) {
        firstStart = start;
        // Reveal the text when the first sample actually plays, not when it is scheduled.
        setTimeout(markAudible, Math.max(0, (start - audio.currentTime) * 1000));
      }
      nextStart = start + buffer.duration;
      player.onended = () => {
        player.disconnect();
        sources.delete(player);
        if (ended && !sources.size) finish();
      };
      player.start(start);
    },
    end() {
      if (stopped) return;
      ended = true;
      if (audio && firstStart !== undefined) {
        if (!sources.size) finish();
        return;
      }
      if (!chunks.length) return fail();
      const clip = format === "pcm16" ? pcmWave(chunks, rate) : new Blob(chunks, { type: "audio/mpeg" });
      const url = URL.createObjectURL(clip);
      chunks.length = 0;
      markAudible();
      void play(url).finally(() => {
        URL.revokeObjectURL(url);
        finish();
      });
    },
    fail,
    stop,
    stopped: () => stopped,
  };
}
