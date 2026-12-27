// The chat bar: type, dictate or talk. Runs in the visitor's browser.
//   Listening: my PC, when it is on (phone.js). Otherwise the browser's own SpeechRecognition.
//   Speaking:  the browser's own speechSynthesis (every modern browser has it).
const $ = (id) => document.getElementById(id);
const [box, mic, talk, send, note] = ["box", "mic", "talk", "send", "note"].map($);
const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
const voice = window.speechSynthesis;
const LANGUAGE = "en-IN"; // understands Indian English best, and other accents too

let mode = "type"; // type, dictate or talk
let ears = null; // the recognition that is running now
let waiting = false; // in talk mode: we sent a question and wait for the answer
let spokenN = null; // the last answer that was read aloud
let phone = null; // the direct line, while talking with the AI on the PC
let line = null, history = []; // sent by Python
let failures = 0; // stops talk mode when it hears nothing again and again

// ----- talking with Streamlit (Python) -----
const post = (type, data) => window.parent.postMessage({ isStreamlitMessage: true, type, ...data }, "*");
const fit = () => {
  box.style.height = "40px";
  box.style.height = Math.min(box.scrollHeight, 120) + "px";
  post("streamlit:setFrameHeight", { height: document.body.scrollHeight + 4 });
};
const say = (text) => { note.textContent = text; fit(); };

function sendText(spoken) {
  const text = box.value.trim();
  if (!text) return;
  post("streamlit:setComponentValue", { value: { text, n: Date.now(), spoken }, dataType: "json" });
  box.value = "";
  fit();
  followAnswer();
}

// ----- keep the newest words in view, until the visitor scrolls -----
let messages = 0; // how many messages the chat has
let follow = null;
function toTheEnd() {
  try {
    const page = window.parent.document.querySelector('[data-testid="stMain"]');
    page.scrollTo({ top: page.scrollHeight });
    return page;
  } catch { return null; } // the page may not allow it, then nothing scrolls
}
function followAnswer() {
  clearInterval(follow);
  const page = toTheEnd();
  const stop = () => { clearInterval(follow); follow = null; };
  for (const move of ["wheel", "touchmove"]) page?.addEventListener(move, stop, { once: true, passive: true });
  follow = setInterval(toTheEnd, 300);
}

// ----- listening -----
function listen(onEnd) {
  const before = box.value ? box.value.trimEnd() + " " : "";
  const me = (ears = new Recognition());
  let problem = "";
  me.lang = LANGUAGE;
  me.interimResults = true; // show the words while they are spoken
  me.continuous = mode === "dictate"; // in talk mode a short silence means: I am finished
  me.onresult = (event) => {
    box.value = (before + [...event.results].map((r) => r[0].transcript).join(" ").replace(/\s+/g, " ").trim())
      .slice(0, box.maxLength);
    fit();
  };
  me.onerror = (event) => { problem = event.error; };
  me.onend = () => { if (ears === me) { ears = null; onEnd(problem); } };
  me.start();
}
function stopListening() {
  const old = ears;
  ears = null; // first forget it, so its onend does nothing
  old?.abort();
}
const reason = (problem) =>
  ({
    "not-allowed": "The microphone is blocked. Allow it in your browser (the icon next to the address), then try again.",
    "service-not-allowed": "This browser does not allow speech. Try Chrome, Edge or Safari.",
    "audio-capture": "No microphone was found.",
    network: "The browser's speech service is not reachable. You can still type.",
  })[problem];

// ----- speaking -----
function speak(text, onDone) {
  voice.cancel();
  // Short pieces: some browsers stop in the middle of a long text
  const pieces = text.match(/[^.!?]+(?:[.!?]+(?=\s|$)|$|[.!?])/g) || [];
  const voices = voice.getVoices();
  const chosen = voices.find((v) => v.lang.replace("_", "-") === LANGUAGE) || voices.find((v) => v.lang.startsWith("en"));
  const next = () => {
    if (mode !== "talk") return;
    const piece = pieces.shift();
    if (!piece) return onDone();
    const words = new SpeechSynthesisUtterance(piece.trim());
    words.lang = LANGUAGE;
    if (chosen) words.voice = chosen;
    words.onend = next;
    words.onerror = (event) => { if (!["canceled", "interrupted"].includes(event.error)) onDone(); };
    voice.speak(words);
  };
  next();
}

// ----- the three ways to ask -----
function setMode(next, message = "") {
  stopListening();
  voice?.cancel();
  const old = phone;
  phone = null;
  old?.hangUp();
  $("live").hidden = true;
  mode = next;
  waiting = false;
  failures = 0;
  mic.classList.toggle("on", mode === "dictate");
  talk.classList.toggle("on", mode === "talk");
  talk.innerHTML = mode === "talk" ? "■ <span>Stop</span>" : "🗣️ <span>Talk</span>";
  mic.disabled = mode === "talk";
  say(message);
}

const SPEAK_NOW = "Listening. Speak now, and press 🎤 again when you are finished.";
const check = () => (box.value ? "Check your words, then press send." : "I heard nothing. Try again.");

function dictateInBrowser() {
  if (!Recognition) return setMode("type", "This browser can't listen. Try Chrome, Edge or Safari, or type your question.");
  say(SPEAK_NOW);
  const before = box.value;
  listen((problem) => {
    if (reason(problem)) return setMode("type", reason(problem));
    failures = box.value === before ? failures + 1 : 0;
    if (failures >= 3) return setMode("type", check());
    dictateInBrowser(); // browsers stop after a silence. You are finished when YOU press the button
  });
}

async function dictateToThePC() {
  let written = box.value.trimEnd();
  const show = (words) => { box.value = [written, words].filter(Boolean).join(" ").slice(0, box.maxLength); fit(); };
  const mine = (phone = new Phone({
    status: () => say(SPEAK_NOW),
    words: show,
    dictated: (words) => { show(words); written = box.value; },
    ended: (message) => setMode("type", reason(message) || message),
  }, LANGUAGE, Recognition));
  say("Starting the microphone...");
  try {
    await mine.start(line, []);
  } catch (error) {
    if (phone !== mine) return;
    mine.hangUp();
    phone = null;
    if (error.name === "NotAllowedError") return setMode("type", reason("not-allowed"));
    if (error.name === "NotFoundError") return setMode("type", reason("audio-capture"));
    dictateInBrowser();
  }
}

async function endDictation() {
  const mine = phone;
  if (mine?.pcEars) {
    say("Writing your last words...");
    await mine.lastWordsPlease();
    if (phone !== mine) return false; // something else was pressed in the meantime
  }
  setMode("type", check());
  return true;
}

mic.onclick = () => {
  if (mode === "dictate") return endDictation();
  setMode("dictate");
  if (line && window.AudioContext && navigator.mediaDevices) return dictateToThePC();
  dictateInBrowser();
};

function hearQuestion() {
  waiting = false;
  box.value = "";
  say("🎙️ Listening. Ask your question.");
  listen((problem) => {
    if (reason(problem)) return setMode("type", reason(problem));
    if (box.value.trim()) {
      failures = 0;
      waiting = true;
      say("Thinking...");
      return sendText(true);
    }
    failures += 1;
    if (failures >= 3) return setMode("type", "I heard nothing, so I stopped listening. Press Talk to start again.");
    hearQuestion();
  });
}

// The direct line: it listens and speaks at the same time (phone.js)
async function callThePC() {
  const mine = (phone = new Phone({
    status: say,
    words: (text) => { box.value = text; fit(); },
    answer: (question, text) => {
      $("live").hidden = false;
      $("asked").textContent = question.replaceAll("**", "");
      $("answer").textContent = text.replaceAll("**", "");
      $("live").scrollTop = $("live").scrollHeight;
      fit();
    },
    turn: (turn) => { // finished: Python shows it in the chat, with its sources
      $("live").hidden = true;
      post("streamlit:setComponentValue", { value: { turn, n: Date.now() }, dataType: "json" });
      followAnswer();
    },
    ended: (message) => setMode("type", reason(message) || message),
  }, LANGUAGE, Recognition));
  say("Calling the AI...");
  try {
    await mine.start(line, history);
  } catch (error) {
    if (phone !== mine) return; // Stop was pressed while we were calling
    mine.hangUp();
    phone = null;
    if (error.name === "NotAllowedError") return setMode("type", reason("not-allowed"));
    if (error.name === "NotFoundError") return setMode("type", reason("audio-capture"));
    if (!Recognition) return setMode("type", "This browser can't talk. Try Chrome, Edge or Safari, or type your question.");
    hearQuestion(); // no direct line: talk the slower way, over the website
  }
}

talk.onclick = () => {
  if (mode === "talk") return setMode("type");
  if (!voice || (!Recognition && !line)) return say("This browser can't talk. Try Chrome, Edge or Safari, or type your question.");
  setMode("talk");
  // iPhones only allow speech that starts with a tap, so "wake up" the voice during this tap
  voice.speak(new SpeechSynthesisUtterance(" "));
  if (line && window.AudioContext && navigator.mediaDevices) return callThePC();
  hearQuestion();
};

const typed = async () => {
  if (mode === "dictate" && !(await endDictation())) return;
  if (phone) { // typing during a call works too
    const text = box.value.trim();
    if (text) { if (phone.speaking() || phone.busy) phone.interrupt(); phone.forget(); phone.ask(text); }
    return;
  }
  if (mode === "talk") { stopListening(); voice.cancel(); waiting = true; say("Thinking..."); }
  sendText(mode === "talk");
};
send.onclick = typed;
box.oninput = fit;
box.onkeydown = (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    typed();
  }
};
window.addEventListener("pagehide", () => { phone?.hangUp(); stopListening(); voice?.cancel(); });

// ----- Python sends new values after every run -----
window.addEventListener("message", (event) => {
  if (event.data?.type !== "streamlit:render") return;
  const { args, theme } = event.data;
  if (theme) {
    const style = document.documentElement.style;
    style.setProperty("--main", theme.primaryColor);
    style.setProperty("--text", theme.textColor);
    style.setProperty("--box", theme.backgroundColor);
  }
  box.maxLength = args.max_chars;
  if (args.messages !== messages) {
    // The answer is complete: one last look at the end, then the visitor may scroll freely
    if (follow && args.messages > messages) setTimeout(() => { if (follow) toTheEnd(); clearInterval(follow); follow = null; }, 500);
    messages = args.messages;
  }
  line = args.line;
  history = args.history || [];
  if (phone && line) phone.line = line; // a fresh ticket
  const answer = args.speak;
  if (answer && answer.n !== spokenN) {
    spokenN = answer.n;
    if (mode === "talk" && waiting) {
      waiting = false;
      say("🔊 Speaking. Press Stop to end.");
      speak(answer.text, hearQuestion);
    }
  }
  fit();
});
post("streamlit:componentReady", { apiVersion: 1 });
fit();
