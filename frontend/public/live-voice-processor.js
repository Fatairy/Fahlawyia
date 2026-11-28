class VipVoiceProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.blockBytes = 4_800; // 100 ms at 24 kHz
    this.block = new DataView(new ArrayBuffer(this.blockBytes));
    this.position = 0;
    this.active = true;
    this.port.onmessage = ({ data }) => {
      if (data !== "flush") return;
      this.active = false;
      if (this.position) this.sendBlock();
      this.port.postMessage("finished");
    };
  }

  sendBlock() {
    const output = this.position === this.blockBytes
      ? this.block.buffer
      : this.block.buffer.slice(0, this.position);
    this.port.postMessage(output, [output]);
    this.block = new DataView(new ArrayBuffer(this.blockBytes));
    this.position = 0;
  }

  process(inputs) {
    if (!this.active) return false;
    const channel = inputs[0]?.[0];
    if (!channel) return true;
    for (const value of channel) {
      const sample = Math.max(-1, Math.min(1, value));
      this.block.setInt16(this.position, Math.round(sample * (sample < 0 ? 32768 : 32767)), true);
      this.position += 2;
      if (this.position === this.blockBytes) this.sendBlock();
    }
    return true;
  }
}

registerProcessor("vip-live-voice", VipVoiceProcessor);
