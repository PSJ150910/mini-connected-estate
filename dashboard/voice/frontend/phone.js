// THE PHONE: full duplex talking with the AI on my PC (the other end is src/voice_line.py).
// It listens ALL the time, also while the AI speaks. So you can interrupt it, like a person.
//
// Who listens? Best: my PC (src/ears.py). The browser sends the microphone sound, and gets the words back.
// If the ears of the PC are not there, the browser's own speech recognition listens.
//
// The hard part is that the microphone also hears the AI's own voice from the loudspeaker. Three defences:
//   1. Echo cancellation: the browser removes what it plays itself from the microphone sound.
//   2. Only a voice that is clearly there for a moment counts, not a click or a cough.
//   3. Words that the AI is saying at this moment are not counted as your words.
const QUIET = 1000; // ms of silence after your words: you are finished (only when the browser listens)
const THINKING = 2500; // ms, when your last word shows that more is coming ("and", "because")
const MORE_COMES = /\b(and|or|but|because|so|the|a|an|of|to|in|for|with|is|are|um|uh|hmm)$/i;
// "Stop" is short, so it is often heard a bit wrongly
const STOP_WORDS = /^(?:it'?s |the )?(stop|stopp?ed|st[aou]b|dub|wait|okay stop|ok stop|hold on|no|enough|quiet)\b/i;
const NODDING = /^((hm+|m+|mhm|uh|huh|um|ah|oh|okay|ok|yeah|yes|right|wow|nice|i see|got it)[\s.,!?]*)+$/i; // "go on"
const NOTHING = /^((hm+|m+|mhm|uh|huh|um|ah|oh)[\s.,!?]*)*$/i;
const wordsOf = (text) => text.toLowerCase().replace(/[^\p{L}\p{N}\s]/gu, "").split(/\s+/).filter(Boolean);

const GOODBYE = /^\W*(good ?bye|bye( bye)?|that'?s all|that is all|go to sleep|stop listening)\W*(thank you|thanks|bye)?\W*$/i;
const AWAKE_FOR = 20000; // ms after the last word. Then it sleeps again, until it hears its name

class Phone {
  // on = { status(text), words(text), answer(text), turn({question, answer, result}), ended(message) }
  // on.dictated(text): then it only writes your words down, and asks nothing
  constructor(on, language, Recognition) {
    Object.assign(this, { on, language, Recognition });
    this.n = 0; // number of the question. Sound for an older question is thrown away
    this.playing = []; // pieces of sound that are planned or playing
    this.turns = []; // what was said in this call
    this.said = []; // what the AI said in the last seconds
    this.alive = true;
  }

  async start(line, history) {
    this.line = line;
    this.turns = history;
    this.audio = new AudioContext(); // must be made during the tap, otherwise phones stay silent
    this.volume = this.audio.createGain();
    this.volume.connect(this.audio.destination);
    this.audio.resume();
    this.ear = new AudioContext({ sampleRate: 16000 }); // the ears of my PC want 16,000 numbers a second
    this.ear.resume();
    this.mic = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
    if (!this.alive) return this.hangUp();
    await this.connect();
    if (!this.alive) return this.hangUp();
    this.pcEars = await this.askForEars();
    if (!this.alive) return this.hangUp();
    if (this.pcEars) {
      await this.ear.audioWorklet.addModule("ear.js");
      if (!this.alive) return this.hangUp();
      const ear = new AudioWorkletNode(this.ear, "ear", { numberOfOutputs: 0, channelCount: 1, channelCountMode: "explicit" });
      ear.port.onmessage = ({ data }) => {
        if (this.socket.readyState === 1 && this.socket.bufferedAmount < 320000) this.socket.send(data);
      };
      this.ear.createMediaStreamSource(this.mic).connect(ear);
      if (!this.on.dictated) this.timer = setInterval(() => this.pcTick(), 60);
      return this.on.status(this.on.dictated ? "" : this.waitingText());
    }
    if (this.on.dictated || !this.Recognition) throw new Error("no ears");
    this.meter = this.audio.createAnalyser();
    this.meter.fftSize = 1024;
    this.audio.createMediaStreamSource(this.mic).connect(this.meter);
    this.noise = 0.01;
    this.lastVoice = this.voiceSince = 0;
    this.timer = setInterval(() => { this.tick(); this.showSpoken(); }, 50);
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
      socket.onclose = (event) => { if (this.alive && socket === this.socket) this.closed(event.code); };
    });
  }
  askForEars() {
    return new Promise((ready) => {
      this.earsAnswer = ready;
      this.socket.send(JSON.stringify({ type: "listen", ticket: this.line.ticket, named: !this.on.dictated, awake: !!this.awake }));
      setTimeout(() => ready(false), 3000);
    });
  }
  async callAgain() {
    // The internet line broke. Call again, so the conversation does not stop in the middle
    this.on.status("The line broke. Calling again...");
    for (const wait of [300, 1000, 2000, 4000]) {
      await new Promise((done) => setTimeout(done, wait));
      if (!this.alive) return;
      try {
        await this.connect();
        if (!(await this.askForEars())) continue;
      } catch { continue; }
      if (!this.alive) return this.socket.close();
      this.calling = this.talking = false;
      if (this.busy && !this.text) { this.busy = false; return this.ask(this.question); }
      if (this.busy) this.interrupt();
      return this.on.status(this.awake ? "🎙️ I am back. Just talk." : this.waitingText());
    }
    this.end("The connection to the AI was lost. Press Talk to try again.");
  }
  closed(code) {
    if (this.pcEars) {
      if (code === 4000) return this.end("Nobody talked for half an hour, so I stopped listening. Press Talk to start again.");
      if (code === 1008) return this.end("This call was open for a long time. Press Talk to start again.");
      if (!this.calling) { this.calling = true; this.callAgain(); }
      return;
    }
    // After some minutes of silence my PC hangs up. Then we simply call again with the next question
    this.offline = true;
    if (this.busy) this.end("The connection to the AI was lost. Press Talk to try again.");
  }

  // ----- your side, when my PC listens -----
  waitingText() { return `💤 Say "Hey ${this.name}" to wake me up.`; }
  wake() {
    this.cutIn = this.speaking() || !!this.busy;
    if (this.cutIn) this.interrupt();
    this.awake = true;
    this.maybeEcho = false;
    this.lastActive = performance.now();
    this.beep();
    this.on.status("🎙️ Yes? I am listening.");
  }
  sleep() { if (this.socket.readyState === 1) this.socket.send(JSON.stringify({ type: "sleep" })); }
  beep() {
    const [tone, soft] = [this.audio.createOscillator(), this.audio.createGain()];
    const now = this.audio.currentTime;
    tone.frequency.setValueAtTime(660, now);
    tone.frequency.setValueAtTime(880, now + 0.08);
    soft.gain.setValueAtTime(0.08, now);
    soft.gain.exponentialRampToValueAtTime(0.001, now + 0.2);
    tone.connect(soft).connect(this.audio.destination);
    tone.start(now);
    tone.stop(now + 0.2);
  }
  pcTick() {
    this.showSpoken();
    const now = performance.now();
    if (this.speaking() || this.busy) this.lastActive = now;
    if (this.awake && !this.talking && now - this.lastActive > AWAKE_FOR && now - (this.askedToSleep || 0) > 2000) {
      this.askedToSleep = now;
      this.sleep();
    }
  }
  voiceStarts() {
    this.cutIn = false;
    this.talking = true;
    // Only a voice that starts while the AI speaks can be its echo. Later you may repeat its words
    this.maybeEcho = this.speaking() || (this.saidEnd && performance.now() - this.saidEnd < 800);
  }
  withoutEcho(text) {
    // Take away every run of 2 or more words that the AI just said, for example "the library is the hottest"
    if (!this.maybeEcho) return text;
    const said = ` ${wordsOf(this.said.map((s) => s.text).join(" ")).join(" ")} `;
    const mine = text.split(/\s+/).filter((word) => wordsOf(word).length);
    const plain = mine.map((word) => wordsOf(word)[0]);
    const echo = plain.map((word, i) => [i - 1, i].some((from) => plain[from] && plain[from + 1] && said.includes(` ${plain[from]} ${plain[from + 1]} `)));
    if (mine.length === 1 && !STOP_WORDS.test(text) && said.includes(` ${plain[0]} `)) return "";
    const left = mine.filter((_, i) => !echo[i]);
    // One or two words that were understood a bit differently do not make it your sentence
    if (left.length < 0.4 * mine.length) return "";
    return mine.slice(echo.indexOf(false)).join(" ");
  }
  heardByPc({ text, done }) {
    const words = this.withoutEcho(text);
    if (done) this.talking = false;
    if (words) this.lastActive = performance.now();
    if (this.on.dictated) {
      if (done) { this.on.dictated(words); this.finished?.(); } else this.on.words(words);
      return;
    }
    const answering = this.speaking() || (this.busy && this.firstSound !== null);
    if (answering) {
      const enough = STOP_WORDS.test(words) || (wordsOf(words).length >= 2 && !NODDING.test(words));
      if (!enough) return;
      this.interrupt();
      this.cutIn = true;
    } else if (this.busy && !NOTHING.test(words)) {
      // You go on talking before the answer has started: wait, and make one question of both parts
      this.firstPart = this.question;
      this.socket.send(JSON.stringify({ type: "stop" }));
      this.n += 1;
      this.busy = false;
      this.text = "";
      this.on.status("🎙️ I am listening.");
    }
    if (!done) return this.on.words([this.firstPart, words].filter(Boolean).join(" "));
    this.on.words("");
    const first = this.firstPart;
    this.firstPart = "";
    if (this.cutIn && STOP_WORDS.test(words) && wordsOf(words).length <= 2) return this.on.status("🎙️ Listening. Just talk.");
    if (GOODBYE.test(words) && !first) return this.sleep();
    if (!NOTHING.test(words) || first) this.ask([first, words].filter(Boolean).join(" "));
  }
  lastWordsPlease() {
    // The button was pressed: ask for the last words, but do not wait forever
    return new Promise((ready) => {
      this.finished = ready;
      setTimeout(ready, 4000);
      if (this.socket?.readyState !== 1) return ready();
      this.socket.send(JSON.stringify({ type: "finish" }));
    });
  }

  // ----- your side, when the browser listens -----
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
    // What it says now, and the last short pieces before that: the echo comes a moment later
    const over = (this.spoken || []).filter((piece) => piece.over).slice(-3).map((piece) => piece.text);
    const said = new Set(wordsOf([...over, this.saying].join(" ")));
    const mine = wordsOf(words);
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
    if (this.pcEars) return this.on.words("");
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
    this.finishSpoken();
    this.spoken = [];
    this.shown = "";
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
    if (!this.alive || n !== this.n || this.calling) return; // calling: callAgain() asks it later
    const { ticket } = this.line;
    this.socket.send(JSON.stringify({ type: "ask", n, text, ticket, voice: chosenForPc(), history: this.turns.slice(-8) }));
  }

  interrupt() {
    if (this.socket.readyState === 1) this.socket.send(JSON.stringify({ type: "stop" }));
    this.quiet();
    if (this.result) this.finishSpoken(); // all of it was written already
    else if (this.text) this.finish({ unproven: [], mixed: [], steps: [], sources: [] }, true);
    this.n += 1; // whatever still arrives belongs to the past
    this.busy = false;
    this.on.status("🎙️ I am listening.");
  }

  // ----- the AI's side -----
  receive(message) {
    if (message.type === "ears") { this.name = message.name; return this.earsAnswer(message.on); }
    if (message.type === "wake") return this.wake();
    if (message.type === "asleep") { this.awake = false; return this.on.status(this.waitingText()); }
    if (message.type === "voice") return this.voiceStarts();
    if (message.type === "heard") return this.heardByPc(message);
    if (message.n !== this.n) return;
    // The words appear together with the voice (showSpoken), not before it
    if (message.type === "text") this.text = message.text;
    if (message.type === "say") this.play(message);
    if (message.type === "done") {
      this.text = message.result.answer;
      this.result = message.result; // the chat shows it when the voice has finished
      this.busy = false;
      if (!this.speaking()) { this.finishSpoken(); this.on.status("🎙️ Your turn."); }
    }
    if (message.type === "problem") { this.busy = false; this.on.status("Sorry, that did not work. Please ask again."); }
  }
  finishSpoken() { if (this.result) this.finish(this.result, false); }
  finish(result, interrupted) {
    const answer = interrupted ? `${this.spokenText() || this.text} …` : this.text;
    this.result = null;
    this.turns = [...this.turns, { role: "user", content: this.question }, { role: "assistant", content: answer }].slice(-8);
    this.on.turn({ question: this.question, answer, result });
    this.text = "";
  }

  // The words that the voice has said until now. Inside a sentence we go on word by word, as fast as the voice
  spokenText() {
    const now = performance.now();
    return (this.spoken || []).map((piece) => {
      if (piece.over) return piece.text;
      const from = piece.from === undefined ? piece.began : now - (this.audio.currentTime - piece.from) * 1000;
      if (from === undefined || now < from) return "";
      const words = piece.text.split(" ");
      return words.slice(0, Math.ceil((words.length * (now - from + 150)) / (piece.length * 1000))).join(" ");
    }).filter(Boolean).join(" ");
  }
  showSpoken() {
    if (!this.busy && !this.speaking()) return;
    const text = this.spokenText();
    if (text !== this.shown) this.on.answer(this.question, (this.shown = text));
  }

  speaking() { return this.playing.length > 0; }
  play({ text, sound, rate }) {
    if (this.firstSound === null) {
      this.firstSound = performance.now() - this.askedAt;
      this.on.status(`🔊 Speaking. Interrupt me any time. (started after ${(this.firstSound / 1000).toFixed(1)} s)`);
    }
    const piece = { text, length: text.length / 14 }; // seconds, about
    this.spoken = [...(this.spoken || []), piece];
    const now = performance.now();
    this.said = [...this.said.filter((s) => now - s.at < 60000), { text, at: now }];
    const done = () => {
      if (!this.playing.includes(piece)) return;
      piece.over = true;
      this.playing = this.playing.filter((p) => p !== piece);
      this.saying = this.playing.length ? this.playing.map((p) => p.text).join(" ") : text;
      if (!this.playing.length) { this.saidEnd = performance.now(); this.volume.gain.value = 1; if (!this.busy) { this.finishSpoken(); this.on.status("🎙️ Your turn."); } }
    };
    if (sound) {
      const buffer = toBuffer(this.audio, sound, rate);
      const player = this.audio.createBufferSource();
      player.buffer = buffer;
      player.connect(this.volume);
      const from = Math.max(this.audio.currentTime + 0.02, this.playing.length ? this.planned || 0 : 0);
      player.start(from); // exactly behind the sentence before it
      this.planned = from + buffer.duration;
      Object.assign(piece, { from, length: buffer.duration });
      player.onended = done;
      piece.stop = () => player.stop();
    } else { // no natural voice on the PC: use the browser's own
      const words = new SpeechSynthesisUtterance(text);
      dress(words, this.language);
      words.onstart = () => { piece.began = performance.now(); };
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
    if (this.audio?.state !== "closed") this.audio?.close();
    if (this.ear?.state !== "closed") this.ear?.close();
  }
}
