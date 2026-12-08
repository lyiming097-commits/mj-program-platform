// Only microphone PCM crosses this port. No network or persistent storage here.
class SpeechRecorder extends AudioWorkletProcessor {
  constructor() {
    super();
    this.sum = 0; this.weight = 0;
    this.ratio = sampleRate / 16000;
    this.buffer = new Int16Array(4096); this.length = 0;
    this.port.onmessage = event => {
      if (event.data === 'flush') { this.flush(); this.port.postMessage('flushed'); }
    };
  }
  flush() {
    if (!this.length) return;
    const pcm = this.buffer.slice(0, this.length);
    this.port.postMessage(pcm.buffer, [pcm.buffer]); this.length = 0;
  }
  process(inputs) {
    const input = inputs[0]?.[0];
    if (!input) return true;
    for (const sample of input) {
      let remaining = 1;
      while (remaining > 0.00001) {
        const portion = Math.min(remaining, this.ratio - this.weight);
        this.sum += sample * portion; this.weight += portion; remaining -= portion;
        if (this.weight >= this.ratio - 0.00001) {
          const value = Math.max(-1, Math.min(1, this.sum / this.weight));
          this.buffer[this.length++] = Math.round(value * (value < 0 ? 32768 : 32767));
          this.sum = 0; this.weight = 0;
          if (this.length === this.buffer.length) this.flush();
        }
      }
    }
    return true;
  }
}
registerProcessor('proposal-speech-recorder', SpeechRecorder);
