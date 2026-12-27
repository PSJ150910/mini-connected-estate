# Learning journal

## Module 11: My own AI, that talks

**Date:** 26 Dec 2026
**Goal:** a chat that talks freely like a real AI assistant, runs on my own PC, and can listen and speak.

**Result:** (we fill this in when it runs on the real website)

---

### 1. The story of this module

Until now the chat was like a helpful **signboard**: fast and correct, but it only knows what is written on it. Now we hire a real **receptionist**. The receptionist lives in my house (my PC, because the graphics card is there), and the school is somewhere else (the website, on free servers).

So we need three things:
1. The receptionist: an open AI model on my PC.
2. A phone line between the school and my house: a *tunnel*.
3. A door with a lock, so strangers cannot walk into my house: a small *gateway* program with a secret key.

And when I am not at home (PC off), the signboard still works.

```
visitor --> website (Streamlit) --> Tailscale Funnel --> home_ai.py --> Ollama --> graphics card
                  |                   the phone line       the door       the receptionist
                  |
                  +--> PC off? --> quick answers without AI (Module 10)
```

### 2. Which model? The research

I wanted an open model that is as good as Claude Opus 5.6. On 26 December 2026 there is none:

| Model | Score* | Memory it needs | On my PC? |
|---|---|---|---|
| Claude Opus 5.6 (not open) | 65 | Cannot be downloaded | No |
| Kimi K3.1 Pro, the best open model | 43 | About 1,560 GB | No |
| Qwen4 35B | 24 | 21 to 25 GB when squeezed | Too tight |
| MiMo-V2.6 9B | not found | 6.6 GB | Yes. About equal to Qwen3.5 9B in one small test |
| Gemma 4 12B | not found | 7.2 to 7.6 GB | Almost no room left for the conversation |
| **Qwen3.5 9B** | not found | 6.6 GB | **Yes, chosen** |

*[Artificial Analysis Intelligence Index](https://artificialanalysis.ai/models). Other sources: [open models](https://www.morphllm.com/best-open-source-llm), [Qwen 4](https://www.betterclaw.io/blog/qwen-4-vs-qwen-3-8), [models for 8 GB](https://www.betterclaw.io/blog/best-local-llm-8gb-vram), [MiMo against Qwen](https://digialps.com/mimo-v2-6-9b-vs-qwen3-5-9b-8gb-gpu-tested/).

**Lesson: memory decides, not wishes.** A model is only fast when it fits completely in the memory of the graphics card (VRAM). Mine has 8 GB. The best open models need about 200 graphics cards like mine.

**Did I build my own LLM?** Honest answer: no, and no small team does it from zero, because that needs huge amounts of text and thousands of expensive graphics cards. I run an open model on my own hardware and built the assistant around it: the tools, the rules, the checks, the door and the voice. That is what most companies do too.

### 3. Concepts I learned

**Parameters and quantization.** "9B" means 9 billion numbers inside the model. Normally each takes 2 bytes, which is 18 GB. *Quantization* rounds them to about 4 bits, so 18 GB becomes about 5.6 GB. It is like saving a photo as JPEG: much smaller, and nearly as good.

**Context window.** How much the model can keep in mind at once: our rules, the tool results and the conversation. We use 16,384 *tokens* (a token is about 3/4 of a word). More would not fit on the card.

**Tunnel.** My PC at home has no public address, and opening a port in the router is risky. A tunnel turns it around: my PC calls out to Tailscale and keeps the line open. Tailscale gives it a public https address, and visitors reach my PC through that line. Tailscale says it cannot read what goes through it.

**Gateway.** Ollama has no password. If I put it on the internet, anybody could use my graphics card or delete my models. So `src/home_ai.py` stands in front of it:

| Danger | What the door does |
|---|---|
| A stranger finds the address | Without the secret key it says 401, "wrong key" |
| Somebody tries other commands, such as delete | Only *chat* exists. Everything else is 404 |
| Somebody asks for another model or giant settings | The door always fills in its own |
| Very long texts to block the card | Refused above 200,000 letters |
| A hundred people at once | One answer at a time and 8 people in the queue. The next one gets the quick answers |

**Streaming.** The model writes word by word. We show every word at once, like somebody typing. The answer is not finished sooner, but the waiting feels much shorter.

**Fallback.** Plan B, chosen by the program itself. Every 30 seconds at most, the website asks the PC "are you awake?". No answer within 4 seconds means: use the quick answers.

**Speech to text, text to speech.** Two different jobs: ears and a mouth. The visitor's own browser can do both, so it is free, and it works when my PC is off. (Since section 7, my PC does both when it is on.) We tell it to expect Indian English (`en-IN`).

**No limit?** There is no daily quota any more. But it is one graphics card, so when many people ask together, they wait for each other.

### 4. What the chat may say now

- **About the campus:** every fact must still come from our data, with its source. The checks of Modules 9 and 10 are still there.
- **About everything else:** it answers from its own knowledge, and the page says so: "It can be wrong".
- It has no internet, so it does not know today's news or weather, and must say so.

### 5. Hands-on steps

**Round 1: the model.** In Ubuntu, with `ollama serve` running in another window:
```
ollama pull qwen3.5:9b
ollama run qwen3.5:9b --think=false --verbose "Explain a digital twin in 5 lines"
ollama ps
```
`eval rate` is the speed in tokens per second. `ollama ps` should say `100% GPU`.

**Round 2: talk to it on my own PC.** After the pull request is merged:
```
cd ~/projects/mini-connected-estate
git switch main
git pull
uv sync --group voice
uv run --group voice python src/home_ai.py
```
It must end with "The door is open on port 8100". Leave this window open. Start the API and the dashboard in two more windows, as in Module 9, and open http://localhost:8501. The chat page must say **The AI is online**. Try typing, 🎤 and 🗣️.

**Round 3: the phone line.**
1. Install Tailscale for **Windows** (not in Ubuntu) from https://tailscale.com/download and sign in. The Personal plan is free.
2. Open **PowerShell** and run:
```
tailscale funnel --bg 8100
```
The first time it may show a link to switch Funnel on. Open it, agree, and run the line again. Then it shows an address like `https://laptop-name.something.ts.net`. That is the address of my door. A new address can take 10 minutes to work everywhere.

**Round 4: give the website the address and the key.** Show the key in Ubuntu:
```
uv run python src/home_ai.py key
```
Open https://share.streamlit.io, three dots next to the app, **Settings**, **Secrets**, and add two lines:
```
HOME_AI_URL = "https://laptop-name.something.ts.net"
HOME_AI_KEY = "paste the key here"
```
The key is a password. Never put it on GitHub, in a chat or in a screenshot. Then reboot the app.

**Round 5: start with Windows.** Copy `windows/start-my-ai.bat` to the Startup folder: press Windows+R, type `shell:startup`, press Enter, and paste the file there. From Ubuntu, this opens the folder that has the file:
```
explorer.exe windows
```
Now the AI comes online when I switch on my PC and sign in. It goes offline when the PC sleeps, so check **Settings, System, Power** too.

**To close the phone line completely:** `tailscale funnel reset` in PowerShell. **If the key leaks:** delete the file `.home_ai_key`, start `home_ai.py` again, and put the new key in Streamlit.

### 6. Full duplex: talking like on the phone

**The idea.** A walkie-talkie is *half duplex*: one person talks, the other waits. A telephone is *full duplex*: both can talk and listen at the same time. My first voice chat was a walkie-talkie. It waited until the complete answer was written, and could not hear me while it spoke.

**Two ways to build it:**

| | One full duplex model (Moshi, PersonaPlex) | A full duplex chain (chosen) |
|---|---|---|
| How | Sound goes in, sound comes out, one model does all | Ears, brain and mouth are separate, but all work at the same time |
| Speed | Best, about 0.2 seconds | About 1 to 2 seconds |
| Memory | Usually 16 GB or more. My card has 8 GB | Fits: the brain is on the graphics card, the mouth on the processor |
| Brain | The model must do its own thinking. Moshi knows little and cannot use tools | Our Qwen3.5 9B with all 8 tools and the sources |

Sources: [comparison of open speech models](https://vdf.ai/blog/open-source-speech-to-speech-models/), [three to download](https://singularitybyte.com/news/block-dessa-open-full-duplex-speech-models.html), [a full duplex chain, research paper](https://arxiv.org/pdf/2609.20995).

**What makes it feel fast:**
1. **A direct line.** A *WebSocket* is an open phone line between the browser and my PC. The words no longer travel through the website.
2. **Speaking while writing.** The first sentence is spoken while the second is still being written (`src/speech_text.py` cuts the sentences).
3. **"Let me check."** When the AI must look something up, it says so at once, like a person.
4. **Knowing when I am finished.** At first, 0.6 seconds of silence was enough. That was too short, see section 7.

**Barge-in** means interrupting. The microphone stays open while the AI speaks. When it hears a voice it speaks softer, and when it hears real words it stops. Its own voice must not count: the browser removes the echo, and words that the AI is just saying are ignored.

**The voice** was Kokoro's "George" at first. Now there is a menu, see section 8.

**Tickets.** The browser talks to my PC directly, but may never see the secret key, because every visitor can read what is in a browser. So the website signs a ticket that works for 15 minutes and only for talking (`src/voice_ticket.py`).

### 7. Better ears: no stopping in the middle

**The problem.** Talking stopped in the middle, and it did not always understand me. I looked for the reasons in the code:
- 0.6 seconds of silence meant "finished". But people stop to think.
- Two wrongly heard words, from noise or from its own voice, counted as an interruption.
- An answer was cut after 600 letters.
- The browser's speech recognition cannot learn our words, such as "AHU-02".

**The new ears** are three small models on my PC (`src/ears.py`). The sound goes through them one after the other:

| Step | Model | What it does |
|---|---|---|
| 1. Is this a voice? | Silero VAD, 2 MB | Throws away the fan, the keyboard and the door. VAD means *voice activity detection* |
| 2. Is the sentence finished? | Smart Turn v3.2, 9 MB | Listens to the melody of the voice. Surely finished: wait 0.5 seconds. Maybe: 1 second. Not finished: 2.5 seconds |
| 3. Which words are this? | Parakeet v2, 630 MB (first Qwen3-ASR) | Writes the words. ASR means *automatic speech recognition* |

They run on the processor, because the graphics card is full with the big model.

**Which model for the words? First I chose by reading, then by measuring.** I first took Qwen3-ASR 0.6B, because [a study](https://arxiv.org/html/2604.21276v1) said 11.1% of its words are wrong for Indian English, and 19.0% for the famous Whisper large-v3. But it made many mistakes with my voice. So we tested on 160 [recordings of real Indian teachers](https://github.com/AI4Bharat/NPTEL2020-Indian-English-Speech-Dataset), where people had written down the correct words:

| Model | Wrong words (*WER*, word error rate) | Time for one sentence |
|---|---|---|
| Qwen3-ASR 0.6B (before) | 14.7% | 1.51 s |
| Cohere Transcribe 2B | 12.6% | 0.87 s |
| **Parakeet v2 (now)** | **12.9%** | **0.38 s** |

With noise added (40 recordings): Parakeet 17.9%, Qwen3-ASR 23.7%. Parakeet is as good as Cohere, but it is much smaller and faster. These recordings are hard: they are cut in the middle of sentences and full of science words. The times are from a computer with 4 processor cores.

**The lesson:** a number from a paper is a good start, but test with data that looks like your own.

**Too early.** Smart Turn thought that 1 of 3 half sentences of these teachers was finished. So now it must be 95% sure for the short wait.

**Our own names** are repaired by a small rule: "AHU 02" becomes "AHU-02", and "in Black Sea" becomes "in Block C". The AI also gets the list of names, and is told that a word can be heard wrongly.

**Echo.** Words that the AI just said are taken away from what the microphone heard. "Okay", "hmm" and "yes" do not interrupt it. "Stop" and real sentences do.

**When the internet line breaks,** the browser calls again by itself, and the conversation goes on.

**🎤 Dictation** uses the same ears, and stops only when I press the button.

**Get the new ears:** stop `home_ai.py` with Ctrl+C, then:
```
git switch main
git pull
uv sync --group voice
uv run --group voice python src/home_ai.py
```
The first start downloads 0.5 GB and unpacks it. The old model is deleted. It must say "The ears are ready". Restart the dashboard too, and reload the page.

### 8. A menu of voices

George did not sound convincing. The makers of Kokoro give each voice [a school grade](https://huggingface.co/hexgrad/Kokoro-82M/blob/main/VOICES.md), and George has only a C. "Heart" has an A, so it is the new standard voice.

Under the chat box I can now choose a voice, and press ▶ to hear it. The browser remembers my choice.

| Voices | From | Good to know |
|---|---|---|
| Heart, Bella, Emma, Michael, Fenrir, George | Kokoro, on my PC | Free (Apache licence) |
| 10 more, for example "Man, warm storyteller" | Supertonic 3, on my PC | Free (OpenRAIL licence, it forbids harmful use). About twice as fast as Kokoro |
| The voices of the browser | Microsoft Edge has natural ones | Free, but the text of the answer goes to Microsoft |

I tried Indian voices too, but did not like how they sounded, so they are not in the menu.

**What I looked at but did not take:** Pocket TTS sounds good on paper and can copy a voice from a short recording. It was slower in our test, and the example recordings I could get had no clear licence. Chatterbox and Qwen3-TTS want the graphics card, which is full. Copying the voice of a real person needs that person's permission.

**Quantization** means making a model smaller by rounding its numbers. I used the small Kokoro (92 MB) because I thought it was faster. We measured it: the full one (326 MB) is just as fast, so it took its place. The program deletes the old file.

**To change the standard voice for everybody:** `TWIN_VOICE=m5 uv run --group voice python src/home_ai.py`. The ids are in `src/voices.py`.

### 9. "Hey Nova": a wake word

A *wake word* is the name that switches the listening on, like "Hey Google". Mine is **"Hey Nova"**.

1. Press 🗣️ Talk once. Browsers never open the microphone without a click, so this first click has to stay.
2. It sleeps: 💤. My PC still gets the sound, because otherwise it could not hear its name. But every other word is forgotten at once. It does not reach the screen, the AI or a file.
3. Say "Hey Nova, which room is the hottest?" in one go, or say only "Hey Nova", wait for the beep, and then ask.
4. For 20 seconds after an answer I can go on without the name. Then it sleeps again. "Goodbye" sends it to sleep at once.

**Why "Nova"?** I let six computer voices say five names. "Hey Nova" was heard right every time. "Campus" became "campers" once, and "Atlas" became "Adlers". Another name: `TWIN_NAME=Atlas uv run --group voice python src/home_ai.py`.

**Words and voice together.** The model writes much faster than anybody can speak, so the text was always ahead. Now the words appear on the screen as they are spoken, like subtitles. When the voice has finished, the complete answer with its sources goes into the chat.

**Faster.** The first piece of an answer is now shorter: it may end where a person would take a breath, for example before "because". And the new ears need less time for each sentence.

**When my PC is off,** the browser listens, and there is no wake word.

### 10. How to check it works

| Check | Result |
|---|---|
| `uv run python -m pytest tests/test_home_ai.py`: the lock, the queue, plan B, the voice text | 32 of 32 pass |
| `uv run python src/check_module9.py`: the exam, now with 4 general questions | 21 of 21 right, in two parts. Tested on a computer without a graphics card, so each answer took 20 to 100 seconds there |
| Typing, dictating, talking, and "PC off", in an automatic browser | All four worked. The browser used a pretend microphone, so a real voice still needs a test |
| Talking on the direct line, with the real Kokoro voice, a pretend microphone and a pretend AI | The first sound came 0.8 to 1.4 seconds after the question was sent. Interrupting stopped the voice at once |
| `uv run python -m pytest tests/test_ears.py`: pauses, clicks, long talks, the button | 10 of 10 pass |
| Computer-made voices (two of them Hindi voices speaking English) through the real ears | A pause of 1.5 seconds in the middle, a noisy room and a talk of 18 seconds came out as one complete question. Typing sounds were ignored. A few short words came out wrong ("hottest" as "hardest" in one run). Real people still need a test |
| All 16 voices say one sentence, and the ears write it down | 16 of 16 were understood. Whether they sound nice, only a person can judge |
| A complete talk in an automatic browser, with real ears and voice, and a pretend AI | Without the name it heard nothing. After "Hey Nova" it answered, 0.7 to 1.1 seconds after the question was sent. "Hey Nova, stop" stopped it, and 20 seconds later it slept |
| Speed on my graphics card | (we fill this in) |

### 11. What broke and how we fixed it

| Problem | Cause | Fix |
|---|---|---|
| The checker would call every date in a history question "not in our data" | It was made for campus questions only | It now checks dates only when a tool was used or a campus thing is named. An invented service date is still caught |
| New answers appeared below the screen | Our own chat bar does not scroll down like Streamlit's own | The bar now follows the answer, and stops when the visitor scrolls |
| The PDF search could push the chat model off the graphics card | Two models do not fit in 8 GB together | The small search model runs on the processor now |
| Once in a while the ears wrote my whole word list ("Greenfield Academy Block A Block B...") instead of what was said | Qwen3-ASR repeats the list when a sound is short or not clear. It happened in 5 of 30 tests | The new model does not use such a list |
| It made many mistakes with my real voice | It was tested with computer voices only, and they speak too clearly | Tested with real Indian speakers, and changed the model |

### 12. New files

`src/home_ai.py` (the door, on my PC), `src/home_model.py` (the website's side), `dashboard/voice/` (the chat bar with microphone), `windows/start-my-ai.bat`, `tests/test_home_ai.py`. For full duplex: `src/voice_line.py`, `src/voice_ticket.py`, `src/speech_text.py`, `dashboard/voice/frontend/phone.js`, `tests/test_voice_line.py`. For the ears: `src/ears.py`, `dashboard/voice/frontend/ear.js`, `tests/test_ears.py`. For the voice menu: `src/voices.py`, `dashboard/voice/frontend/voices.js`. Changed: `src/ask.py` (new rules, streaming), `dashboard/views/chat.py`, `src/check_module9.py`.
