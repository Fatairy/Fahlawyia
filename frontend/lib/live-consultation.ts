import { ApiError, type Exchange, type Turn } from "./api";
import type { SpeechPlayer, SpeechFormat } from "./live-speech";

const CONNECT_TIMEOUT_MS = 2500;
const TURN_TIMEOUT_MS = 45_000;
const SPEECH_TIMEOUT_MS = 30_000;

export type LiveStatus = "connecting" | "ready" | "fallback";
export type ConsultationSubmission =
  | { kind: "text"; id: string; text: string }
  | { kind: "audio"; id: string; blob: Blob; streamed?: boolean; transcript?: string };

export class LiveTransportError extends Error {}

type SavedEvent = Exchange & { type: "turn.saved"; client_turn_id: string };
type SpeechEvent = { turn_id: string } & (
  | { type: "speech.start"; format: SpeechFormat; sample_rate?: number }
  | { type: "speech.end" }
);
type LiveEvent = SavedEvent | SpeechEvent
  | { type: "transcript.delta"; client_turn_id: string; text: string }
  | { type: "ready"; session_id: string; live_transcription?: boolean; max_pcm_bytes?: number }
  | { type: "error"; code: number; detail: string; client_turn_id?: string; turn_id?: string; retry_http?: boolean };

type PendingCommand = {
  clientTurnId?: string;
  turnId?: string;
  player?: SpeechPlayer;
  save?: (pair: Exchange) => SpeechPlayer | undefined;
  fail?: (error: Error) => void;
};

function socketUrl(sessionId: string) {
  const url = new URL("/api/sessions/" + encodeURIComponent(sessionId) + "/live", window.location.href);
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  return url;
}

/** Owns one ordered stream of turn acknowledgements and audio frames for a consultation. */
export class LiveConsultation {
  private socket?: WebSocket;
  private connection?: Promise<void>;
  private command?: PendingCommand;
  private timeout?: ReturnType<typeof setTimeout>;
  private pcmLimit = 0;
  private recordingId?: string;
  private onPartial?: (text: string) => void;
  private disposed = false;

  constructor(private readonly sessionId: string, private readonly setStatus: (status: LiveStatus) => void) {}

  connect(): Promise<void> {
    if (this.disposed) return Promise.reject(new LiveTransportError());
    if (this.connection) return this.connection;
    this.setStatus("connecting");
    let socket: WebSocket;
    try {
      socket = new WebSocket(socketUrl(this.sessionId));
    } catch {
      this.setStatus("fallback");
      return Promise.reject(new LiveTransportError());
    }
    socket.binaryType = "arraybuffer";
    this.socket = socket;
    this.connection = new Promise<void>((resolve, reject) => {
      let ready = false;
      const timeout = setTimeout(disconnect, CONNECT_TIMEOUT_MS);
      const client = this;
      function disconnect() {
        clearTimeout(timeout);
        if (client.socket !== socket) return;
        client.socket = undefined;
        client.connection = undefined;
        client.recordingId = undefined;
        client.pcmLimit = 0;
        if (socket.readyState < WebSocket.CLOSING) socket.close();
        if (!client.disposed) client.setStatus("fallback");
        const error = new LiveTransportError();
        if (!ready) reject(error);
        client.failCommand(error);
      }
      socket.onclose = disconnect;
      socket.onerror = disconnect;
      socket.onmessage = ({ data }: MessageEvent<string | ArrayBuffer>) => {
        if (this.disposed || this.socket !== socket) return;
        if (data instanceof ArrayBuffer) {
          this.command?.player?.write(data);
          return;
        }
        let event: LiveEvent;
        try {
          event = JSON.parse(data) as LiveEvent;
        } catch {
          disconnect();
          return;
        }
        if (!event || typeof event.type !== "string") {
          disconnect();
          return;
        }
        if (event.type === "ready" && event.session_id === this.sessionId) {
          ready = true;
          this.pcmLimit = event.live_transcription ? event.max_pcm_bytes ?? 720_000 : 0;
          clearTimeout(timeout);
          this.setStatus("ready");
          resolve();
        } else if (ready) {
          this.receive(event);
        }
      };
    });
    return this.connection;
  }

  get maxPcmBytes() {
    return this.pcmLimit;
  }

  startRecording(clientTurnId: string, speech: boolean, onPartial?: (text: string) => void) {
    if (!this.pcmLimit || this.command || this.recordingId) return false;
    if (!this.send({ type: "turn.audio.start", client_turn_id: clientTurnId, speech })) return false;
    this.recordingId = clientTurnId;
    this.onPartial = onPartial;
    return true;
  }

  appendRecording(clientTurnId: string, chunk: ArrayBuffer) {
    if (this.recordingId !== clientTurnId) return;
    try {
      if (this.socket?.readyState !== WebSocket.OPEN) throw new LiveTransportError();
      this.socket.send(chunk);
    } catch {
      this.recordingId = undefined;
      this.socket?.close();
    }
  }

  cancelRecording(clientTurnId: string) {
    if (this.recordingId !== clientTurnId) return;
    this.recordingId = undefined;
    this.send({ type: "turn.audio.cancel", client_turn_id: clientTurnId });
  }

  async sendTurn(
    submission: ConsultationSubmission,
    makePlayer?: (turn: Turn) => SpeechPlayer,
  ): Promise<Exchange> {
    const streamed = submission.kind === "audio" && submission.streamed;
    if (streamed) {
      if (this.recordingId !== submission.id) throw new LiveTransportError();
      this.recordingId = undefined;
    } else {
      this.stopPendingSpeech();
      await this.connect();
    }
    return new Promise<Exchange>((resolve, reject) => {
      this.setCommand({
        clientTurnId: submission.id,
        save: (pair) => {
          const player = makePlayer?.(pair.patient_turn);
          resolve(pair);
          return player;
        },
        fail: reject,
      }, TURN_TIMEOUT_MS);
      const common = { client_turn_id: submission.id, speech: !!makePlayer };
      if (streamed) {
        this.send({ type: "turn.audio.commit", client_turn_id: submission.id });
        return;
      }
      this.send(submission.kind === "text"
        ? { type: "turn.text", ...common, text: submission.text }
        : { type: "turn.audio", ...common, content_type: submission.blob.type || "audio/webm" },
      submission.kind === "audio" ? submission.blob : undefined);
    });
  }

  async requestSpeech(turnId: string, player: SpeechPlayer) {
    this.stopPendingSpeech();
    await this.connect();
    if (player.stopped()) return;
    this.setCommand({ turnId, player }, SPEECH_TIMEOUT_MS);
    this.send({ type: "speech.request", turn_id: turnId });
  }

  close() {
    this.disposed = true;
    this.stopPendingSpeech();
    this.failCommand(new LiveTransportError());
    this.socket?.close();
  }

  private stopPendingSpeech() {
    if (!this.command?.player) return;
    this.command.player.stop();
    this.clearCommand();
    // The server stops streaming but keeps the connection. Audio frames already in flight are
    // ignored, because a new reply's player only accepts audio after its own speech.start.
    if (this.socket?.readyState === WebSocket.OPEN) {
      try {
        this.socket.send(JSON.stringify({ type: "speech.cancel" }));
      } catch {
        this.socket.close();
      }
    }
  }

  private send(event: object, recording?: Blob) {
    try {
      if (this.socket?.readyState !== WebSocket.OPEN) throw new LiveTransportError();
      this.socket.send(JSON.stringify(event));
      if (recording) this.socket.send(recording);
      return true;
    } catch {
      this.failCommand(new LiveTransportError());
      this.socket?.close();
      return false;
    }
  }

  private setCommand(command: PendingCommand, timeoutMs: number) {
    this.clearCommand();
    this.command = command;
    this.timeout = setTimeout(() => {
      this.socket?.close();
      this.failCommand(new LiveTransportError());
    }, timeoutMs);
  }

  private clearCommand() {
    const command = this.command;
    this.command = undefined;
    clearTimeout(this.timeout);
    return command;
  }

  private failCommand(error: Error) {
    const command = this.clearCommand();
    command?.fail?.(error);
    command?.player?.fail();
  }

  private receive(event: LiveEvent) {
    if (event.type === "transcript.delta") {
      if (event.client_turn_id === this.recordingId) this.onPartial?.(event.text);
      return;
    }
    if (event.type === "error" && this.recordingId && event.client_turn_id === this.recordingId) {
      this.recordingId = undefined;
    }
    const command = this.command;
    if (!command) return;
    if (event.type === "turn.saved" && event.client_turn_id === command.clientTurnId && command.save) {
      const pair = { student_turn: event.student_turn, patient_turn: event.patient_turn };
      const player = command.save(pair);
      if (player) this.setCommand({ turnId: pair.patient_turn.turn_id, player }, SPEECH_TIMEOUT_MS);
      else this.clearCommand();
    } else if (event.type === "speech.start" && event.turn_id === command.turnId) {
      command.player?.start(event.format, event.sample_rate);
    } else if (event.type === "speech.end" && event.turn_id === command.turnId) {
      this.clearCommand()?.player?.end();
    } else if (event.type === "error") {
      if (event.client_turn_id && event.client_turn_id !== command.clientTurnId) return;
      if (event.turn_id && event.turn_id !== command.turnId) return;
      this.failCommand(event.retry_http ? new LiveTransportError() : new ApiError(event.code, event.detail));
    }
  }
}
