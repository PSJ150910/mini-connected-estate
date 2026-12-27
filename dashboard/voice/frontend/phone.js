// THE PHONE: full duplex talking with the AI on my PC (the other end is src/voice_line.py).
// It listens ALL the time, also while the AI speaks. So you can interrupt it, like a person.
//
// The hard part is that the microphone also hears the AI's own voice from the loudspeaker. Three defences:
//   1. Echo cancellation: the browser removes what it plays itself from the microphone sound.
//   2. Only a voice that is clearly there for a moment counts, not a click or a cough.
//   3. Words that the AI is saying at this moment are not counted as your words.
const QUIET = 600; // ms of silence after your words: you are finished
const THINKING = 1500; // ms, when your last word shows that more is coming ("and", "because")
const MORE_COMES = /\b(and|or|but|because|so|the|a|an|of|to|in|for|with|is|are|um|uh|hmm)$/i;
const STOP_WORDS = /^(stop|wait|okay stop|ok stop|hold on|no|enough|quiet)\b/i;

class Phone {
  // on = { status(text), words(text), answer(text), turn({question, answer, result}), ended(message) }
  constructor(on, language, Recognition) {
    Object.assign(this, { on, language, Recognition });
    this.n = 0; // number of the question. Sound for an older question is thrown away
    this.playing = []; // pieces of sound that are planned or playing
    this.turns = []; // what was said in this call
    this.alive = true;
  }

  async start(line, history) {
    this.line = line;
    this.turns = history;
    this.audio = new AudioContext(); // must be made during the tap, otherwise phones stay silent
    this.volume = this.audio.createGain();
    this.volume.connect(this.audio.destination);
    this.audio.resume();
    this.mic = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
    if (!this.alive) return this.hangUp();
    await this.connect();
    this.meter = this.audio.createAnalyser();
    this.meter.fftSize = 1024;
    this.audio.createMediaStreamSource(this.mic).connect(this.meter);
    this.noise = 0.01;
    this.lastVoice = this.voiceSince = 0;
    this.timer = setInterval(() => this.tick(), 50);
    this.listen();
    this.on.status("🎙️ Listening. Just talk.");
  }

  connect() {
    return new Promise((ready, failed) => {
      const socket = (this.socket = new WebSocket(this.line.url));
      const slow = setTimeout(() => failed(new Error("slow")), 5000);
      socket.onopen = () => { clearTimeout(slow); ready(); };
      socket.onerror = () => { clearTimeout(slow); failed(new Error("no connection")); };
      socket.onmessage = (event) => this.receive(JSON.parse(event.data));
      socket.onclose = () => { if (this.alive && socket === this.socket) this.closed(); };
    });
  }
  closed() {
    // After some minutes of silence my PC hangs up. Then we simply call again with the next question
    this.offline = true;
    if (this.busy) this.end("The connection to the AI was lost. Press Talk to try again.");
  }

  // ----- your side -----
  listen() {
    const ears = (this.ears = new this.Recognition());
    ears.lang = this.language;
    ears.continuous = ears.interimResults = true;
    this.used = this.results = 0; // results that were sent already
    this.unfinished = false;
    ears.onresult = (event) => {
      if (ears !== this.ears) return;
      const fresh = [...event.results].slice(this.used);
      this.results = event.results.length;
      this.unfinished = !event.results[this.results - 1].isFinal;
      const words = fresh.map((r) => r[0].transcript).join(" ").replace(/\s+/g, " ").trim();
      if (words !== this.words) this.lastWords = performance.now();
      this.words = words;
      this.heard();
    };
    ears.onerror = (event) => { this.problem = event.error; };
    ears.onend = () => { // browsers stop listening after a while: start again
      if (!this.alive || ears !== this.ears) return;
      if (["not-allowed", "service-not-allowed", "audio-capture"].includes(this.problem)) return this.end(this.problem);
      const wait = this.problem === "network" ? 1000 : 50;
      this.problem = "";
      setTimeout(() => { if (this.alive && ears === this.ears) { this.keep(); this.listen(); } }, wait);
    };
    const track = this.mic.getAudioTracks()[0];
    // Newer browsers can listen to OUR microphone sound, where the echo is removed. Older ones ignore the track
    try { ears.start(track); } catch { ears.start(); }
  }
  keep() { this.before = this.mine(); this.words = ""; } // do not lose half a sentence when listening starts again
  mine() { return `${this.before || ""} ${this.words || ""}`.trim(); }

  isEcho(words) {
    if (!this.saying) return false;
    const plain = (text) => text.toLowerCase().replace(/[^\p{L}\p{N}\s]/gu, "").split(/\s+/).filter(Boolean);
    const said = new Set(plain(this.saying));
    const mine = plain(words);
    return mine.filter((w) => said.has(w)).length >= 0.6 * mine.length;
  }

  heard() {
    const words = this.mine();
    if (!words) return;
    if (this.speaking()) {
      const enough = STOP_WORDS.test(words) || words.split(" ").length >= 2;
      if (this.isEcho(words) || !enough) return;
      this.interrupt();
    }
    this.on.words(words);
  }

  tick() {
    const wave = new Float32Array(this.meter.fftSize);
    this.meter.getFloatTimeDomainData(wave);
    const loud = Math.sqrt(wave.reduce((sum, x) => sum + x * x, 0) / wave.length);
    const now = performance.now();
    const voice = loud > Math.max(0.015, 3 * this.noise);
    if (!voice) this.noise = 0.95 * this.noise + 0.05 * loud; // learn how loud the room is
    if (voice) { this.voiceSince ||= now; this.lastVoice = now; }
    else if (now - this.lastVoice > 200) this.voiceSince = 0;

    if (this.speaking()) {
      // Somebody seems to talk: speak softer at once, and wait for the words to be sure
      const talking = this.voiceSince && now - this.voiceSince > 250;
      this.volume.gain.setTargetAtTime(talking ? 0.25 : 1, this.audio.currentTime, 0.05);
      return;
    }
    const words = this.mine();
    if (!words) return;
    if (this.saidEnd && now - this.saidEnd < 1500 && this.isEcho(words)) return this.forget(); // the last echo
    const wait = MORE_COMES.test(words) ? THINKING : QUIET;
    // A noisy room never gets quiet. Then 1.5 seconds without a new word is the end too
    if (now - this.lastWords > wait && (now - this.lastVoice > wait || now - this.lastWords > 1500)) {
      this.forget();
      if (STOP_WORDS.test(words) && words.split(" ").length <= 2) return this.on.status("🎙️ Listening. Just talk.");
      this.ask(words);
    }
  }
  forget() {
    this.used = this.results || 0;
    this.words = this.before = "";
    this.on.words("");
    if (this.unfinished) { // the browser may still change these words, and send them again: start with clean ears
      const old = this.ears;
      this.listen();
      old.abort();
    }
  }

  async ask(text) {
    // You went on talking before the answer came: then both parts are one question
    if (this.busy && !this.text) text = `${this.question} ${text}`;
    else if (this.busy) this.interrupt();
    this.quiet();
    this.busy = true;
    this.question = text;
    this.text = "";
    this.askedAt = performance.now();
    this.firstSound = null;
    const n = ++this.n;
    this.on.status("Thinking...");
    this.on.answer(text, "");
    if (this.offline) {
      try { await this.connect(); this.offline = false; }
      catch { return this.end("The AI is not reachable just now. You can still type."); }
    }
    if (!this.alive || n !== this.n) return;
    const { ticket } = this.line;
    this.socket.send(JSON.stringify({ type: "ask", n, text, ticket, history: this.turns.slice(-8) }));
  }

  interrupt() {
    if (this.socket.readyState === 1) this.socket.send(JSON.stringify({ type: "stop" }));
    this.quiet();
    if (this.text) this.finish({ unproven: [], mixed: [], steps: [], sources: [] }, true);
    this.n += 1; // whatever still arrives belongs to the past
    this.busy = false;
    this.on.status("🎙️ I am listening.");
  }

  // ----- the AI's side -----
  receive(message) {
    if (message.n !== this.n) return;
    if (message.type === "text") { this.text = message.text; this.on.answer(this.question, message.text); }
    if (message.type === "say") this.play(message);
    if (message.type === "done") {
      this.text = message.result.answer;
      this.finish(message.result, false);
      this.busy = false;
      if (!this.speaking()) this.on.status("🎙️ Your turn.");
    }
    if (message.type === "problem") { this.busy = false; this.on.status("Sorry, that did not work. Please ask again."); }
  }
  finish(result, interrupted) {
    const answer = this.text + (interrupted ? " …" : "");
    this.turns = [...this.turns, { role: "user", content: this.question }, { role: "assistant", content: answer }].slice(-8);
    this.on.turn({ question: this.question, answer, result });
    this.text = "";
  }

  speaking() { return this.playing.length > 0; }
  play({ text, sound }) {
    if (this.firstSound === null) {
      this.firstSound = performance.now() - this.askedAt;
      this.on.status(`🔊 Speaking. Interrupt me any time. (started after ${(this.firstSound / 1000).toFixed(1)} s)`);
    }
    const piece = { text };
    const done = () => {
      if (!this.playing.includes(piece)) return;
      this.playing = this.playing.filter((p) => p !== piece);
      this.saying = this.playing.length ? this.playing.map((p) => p.text).join(" ") : text;
      if (!this.playing.length) { this.saidEnd = performance.now(); this.volume.gain.value = 1; if (!this.busy) this.on.status("🎙️ Your turn."); }
    };
    if (sound) {
      const bytes = Uint8Array.from(atob(sound), (c) => c.charCodeAt(0));
      const numbers = Float32Array.from(new Int16Array(bytes.buffer), (x) => x / 32768);
      const buffer = this.audio.createBuffer(1, numbers.length, 24000);
      buffer.copyToChannel(numbers, 0);
      const player = this.audio.createBufferSource();
      player.buffer = buffer;
      player.connect(this.volume);
      const from = Math.max(this.audio.currentTime + 0.02, this.playing.length ? this.planned || 0 : 0);
      player.start(from); // exactly behind the sentence before it
      this.planned = from + buffer.duration;
      player.onended = done;
      piece.stop = () => player.stop();
    } else { // no natural voice on the PC: use the browser's own
      const words = new SpeechSynthesisUtterance(text);
      words.lang = this.language;
      words.onend = words.onerror = done;
      window.speechSynthesis.speak(words);
      piece.stop = () => window.speechSynthesis.cancel();
    }
    this.playing.push(piece);
    this.saying = this.playing.map((p) => p.text).join(" ");
  }
  quiet() {
    const old = this.playing;
    this.playing = [];
    if (old.length) this.saidEnd = performance.now();
    old.forEach((piece) => { try { piece.stop(); } catch {} });
    if (this.volume) this.volume.gain.value = 1;
  }

  end(message = "") { this.hangUp(); this.on.ended(message); }
  hangUp() {
    this.alive = false;
    clearInterval(this.timer);
    this.quiet();
    const ears = this.ears;
    this.ears = null;
    ears?.abort();
    this.mic?.getTracks().forEach((track) => track.stop()); // the red microphone light goes off
    this.socket?.close();
    this.audio?.close();
  }
}
