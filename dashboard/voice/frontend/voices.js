// THE VOICE MENU: which voice speaks? The voices of my PC (src/voices.py), and the voices of this browser.
// Microsoft Edge has very natural ones. The choice is remembered in this browser.
const menu = document.getElementById("voice");
const BROWSER = "browser:";
let pcVoices = [];
let example = null; // the example that is playing

const remembered = () => { try { return localStorage.getItem("twin-voice") || ""; } catch { return ""; } };
let wanted = remembered();

function browserVoices() {
  const score = (v) => (/natural/i.test(v.name) ? 0 : 1);
  return (window.speechSynthesis?.getVoices() || [])
    .filter((v) => v.lang.startsWith("en") && !/IN$/.test(v.lang)) // the owner did not like the Indian ones
    .sort((a, b) => score(a) - score(b))
    .slice(0, 12);
}
function showVoices(line) {
  if (line !== undefined) pcVoices = line?.voices || [];
  const group = (label, options) => {
    if (!options.length) return [];
    const box = document.createElement("optgroup");
    box.label = label;
    box.append(...options.map(([id, name]) => new Option(name, id)));
    return [box];
  };
  const mine = browserVoices().map((v) => [
    BROWSER + v.name,
    v.name.replace(/^(Microsoft|Google) /, "").replace("Online (Natural) - ", "") + (v.localService ? "" : " · online"),
  ]);
  const all = JSON.stringify([pcVoices, mine]);
  if (menu.dataset.all !== all) { // only when something changed, otherwise an open menu would close
    menu.dataset.all = all;
    menu.replaceChildren(...group("On the project's PC", pcVoices.map((v) => [v.id, v.name])), ...group("In your browser", mine));
  }
  // The wanted voice can be away for a while (PC off). Then the first one speaks, but we do not forget the wish
  menu.value = wanted;
  if (menu.selectedIndex < 0) menu.selectedIndex = 0;
  document.getElementById("choice").hidden = !menu.options.length;
}
menu.onchange = () => {
  wanted = menu.value;
  try { localStorage.setItem("twin-voice", wanted); } catch {}
  stopExample();
};
// Browsers load their voices a moment later
window.speechSynthesis?.addEventListener?.("voiceschanged", () => { showVoices(); if (typeof fit === "function") fit(); });

const chosenForPc = () => (menu.value.startsWith(BROWSER) ? "browser" : menu.value);

// Give the words the chosen browser voice, or a fitting one
function dress(words, language) {
  const voices = window.speechSynthesis.getVoices();
  const plain = (v) => v.lang.replace("_", "-");
  words.lang = language;
  const voice = voices.find((v) => BROWSER + v.name === menu.value) || voices.find((v) => plain(v) === language) || voices.find((v) => v.lang.startsWith("en"));
  if (voice) { words.voice = voice; words.lang = plain(voice); }
}

// 16-bit numbers in a text message -> something the browser can play
function toBuffer(audio, sound, rate) {
  const bytes = Uint8Array.from(atob(sound), (c) => c.charCodeAt(0));
  const numbers = Float32Array.from(new Int16Array(bytes.buffer), (x) => x / 32768);
  const buffer = audio.createBuffer(1, numbers.length, rate || 24000);
  buffer.copyToChannel(numbers, 0);
  return buffer;
}

function stopExample() {
  const old = example;
  example = null;
  old?.stop();
}
function hearExample(line, language, say) {
  stopExample();
  if (menu.value.startsWith(BROWSER)) {
    const words = new SpeechSynthesisUtterance("Hello! This is my voice. The Library is a little warm today. Shall I tell you why?");
    dress(words, language);
    window.speechSynthesis.cancel();
    window.speechSynthesis.speak(words);
    example = { stop: () => window.speechSynthesis.cancel() };
    return;
  }
  const audio = new AudioContext(); // must be made during the tap
  const socket = new WebSocket(line.url);
  const mine = (example = { stop: () => { socket.close(); if (audio.state !== "closed") audio.close(); } });
  const failed = () => { if (example === mine) { stopExample(); say("This voice is not reachable just now."); } };
  const slow = setTimeout(failed, 15000);
  say("Getting the voice...");
  socket.onopen = () => socket.send(JSON.stringify({ type: "example", voice: menu.value, ticket: line.ticket }));
  socket.onerror = socket.onclose = () => { clearTimeout(slow); if (!mine.playing) failed(); };
  socket.onmessage = ({ data }) => {
    const message = JSON.parse(data);
    if (message.type !== "example" || example !== mine) return;
    clearTimeout(slow);
    mine.playing = true;
    const player = audio.createBufferSource();
    player.buffer = toBuffer(audio, message.sound, message.rate);
    player.connect(audio.destination);
    player.onended = () => { if (example === mine) stopExample(); };
    player.start();
    socket.close();
    say("");
  };
}
