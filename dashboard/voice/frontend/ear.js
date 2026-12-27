// Runs beside the page, in the browser's sound thread. It packs the microphone sound into small pieces for my PC:
// 16,000 numbers a second, 16 bits each, 64 ms in one piece.
class Ear extends AudioWorkletProcessor {
  constructor() {
    super();
    this.piece = new Int16Array(1024);
    this.filled = 0;
  }
  process([input]) {
    for (const x of input[0] || []) {
      this.piece[this.filled++] = Math.max(-1, Math.min(1, x)) * 32767;
      if (this.filled === this.piece.length) {
        this.port.postMessage(this.piece.buffer, [this.piece.buffer]);
        this.piece = new Int16Array(1024);
        this.filled = 0;
      }
    }
    return true;
  }
}
registerProcessor("ear", Ear);
