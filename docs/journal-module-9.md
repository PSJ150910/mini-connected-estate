# Learning journal

## Module 9: Ask the building (AI-ready data)

**Date:** 23 and 24 Dec 2026
**Goal:** ask questions about the campus in plain English, and get true answers that show where they come from.
**Result:** a new dashboard page, *Ask the building*. A free AI model runs on my own laptop and answers from our own data. In its exam it got **8 of 8 core questions** and **9 of 9 trick questions** right (the plan asks for 7 of 8). 30 new unit tests (92 in total) pass.

![Ask the building](../reports/ask_the_building.png)

---

### 1. The story of this module

Imagine a new receptionist who speaks beautifully but has never seen the school. Ask "When was AHU-02 last serviced?" and there are two kinds of receptionist:

- One **makes something up**, politely and confidently. That is an AI model on its own.
- The other says "one moment", **opens the filing cabinet**, and reads you the job sheet. That is an AI model with **tools**.

We built the second kind. The AI only does the talking. The facts come from Modules 1 to 8.

```
your question
     |
     v
 AI model (Ollama)  --"please call repair_history('AHU-02')"-->  our Python tool  -->  our API  -->  twin.db
     ^                                                                  |
     |----------------------- the facts -------------------------------|
     v
answer + sources
```

### 2. Concepts I learned

**Large language model (LLM).** A program that has read a huge amount of text and learned to write the next word. It is very good at language. It knows nothing about our school.

**Local model and Ollama.** Most people use AI in the cloud. *Ollama* is a free program that runs open models on your own computer. Nothing leaves the laptop, and there is no bill. Our model is `qwen3.5:4b`: "4b" means about 4 billion numbers inside it. It takes about 4 GB, so it fits in the 8 GB memory of my graphics card with room for the conversation.

**Hallucination.** When a model does not know, it often invents an answer that sounds right. For safety certificates that is dangerous.

**Grounding.** The cure: only answer from facts we hand over, and show the source.

**Tool calling.** We give the model a menu of Python functions. It replies "call this one, with this name", our program runs it, and the model writes the answer from the result. Our 8 tools:

| Tool | Answers questions like | Data from module |
|---|---|---|
| `what_needs_attention` | What should I do first? | 2, 5, 6 |
| `list_equipment` | How many boilers do we have? | 1 |
| `repair_history` | When was AHU-02 last serviced? | 2 |
| `room_conditions` | Which room is the hottest? | 1, 8 |
| `explain_alert` | Why is the Library too hot? | 5 |
| `safety_certificates` | Which certificates are overdue? | 6 |
| `data_quality` | Can I trust the data from Block C? | 3 |
| `search_documents` | What make are the boilers? | the PDFs |

**Agent.** The loop "think, call a tool, read the result, think again" is what people call an AI agent. Ours is about 30 lines, in `src/ask.py`.

**RAG and embeddings.** RAG (retrieval-augmented generation) means: *search first, then write*. To search the PDFs by meaning, a second small model (`nomic-embed-text`) turns each text into 768 numbers, called an *embedding*. Texts with a similar meaning get similar numbers, like two places close together on a map. **Chroma** is a free database that finds the closest ones.

**MCP (Model Context Protocol).** A "USB port for AI". Before USB, every device had its own plug. MCP is one standard plug between AI programs and data. `src/mcp_server.py` offers the same 8 tools to any program that speaks MCP, such as Claude Desktop or VS Code.

**Evaluation.** You can't test an AI with "it looked good when I tried it". You give it an exam with known answers and count the marks. Then, when you change the model or the instructions, you run the exam again and see if it got better or worse.

### 3. How we keep it honest

1. **It can only read.** No tool changes anything, so a confused AI can do no damage.
2. **Python does the sums.** Counting, sorting and dates are done in the tools. Small models are bad at arithmetic.
3. **Unknown names are never guessed.** AHU-99 gets "not found" and the list of real ones. It never quietly becomes AHU-02.
4. **The AI does not write the sources.** Our program adds them from the tools it really used, so a source can't be invented.
5. **A second look.** After each answer the program checks that every ID and every date in it was in the facts. If not, a yellow warning appears.

It can still make mistakes. The checks cover IDs and dates, not every word. For anything that matters, click the source.

### 4. Hands-on steps

**Round 1: install the AI (once).** In Ubuntu:
```
sudo apt install -y zstd curl
curl -fsSL https://ollama.com/install.sh | sh
```
The second line downloads about 1.8 GB. If it stops with an error, see "The Ollama download broke off" below.

Start the AI and leave that window open. It looks stuck, but it is waiting for work:
```
ollama serve
```
If it says `address already in use`, it is already running, which is fine. In a second Ubuntu window, download the two models (about 4 GB):
```
ollama pull qwen3.5:4b
ollama pull nomic-embed-text
ollama list
```
`ollama list` must show both names. If a download stops, run the same line again and it continues.

**Round 2: open everything and ask.** These are also the steps for **opening the project again another day**. To open an Ubuntu window: Windows Start button, type `Ubuntu`, press Enter. You need three, and all three stay open:

Window 1, the AI:
```
ollama serve
```
Window 2, the data (API):
```
cd ~/projects/mini-connected-estate
uv run python -m uvicorn api:app --app-dir src
```
Window 3, the dashboard:
```
cd ~/projects/mini-connected-estate
uv run streamlit run dashboard/app.py
```
Open http://localhost:8501, choose **Ask the building**, and click **When was AHU-02 last serviced?** The answer is 14 August 2026. Click a source under the answer: it opens the page or PDF the facts came from.

The first answer takes a minute or two, because the model has to load into the graphics card (45 seconds in our check). It stays ready for 30 minutes after the last question.

**To close everything:** press Ctrl+C in each window.

**Round 3: try to trick it.** Ask *"When was AHU-99 last serviced?"* It must say that it was not found.

**Round 4: the exam.** With window 1 open:
```
uv run python src/check_module9.py
```

**If something goes wrong on the laptop** (all of these happened to me, except the last):

*Ubuntu says "Sorry, try again" for the password.* It wants the Ubuntu password, not the Windows one. To set a new one, paste this in **PowerShell** (`saija` is my Ubuntu user name). Nothing shows while you type the password:
```
$env:WSL_UTF8=1; $u = (wsl -l -q | Where-Object { $_.Trim() -and $_ -notlike 'docker*' } | Select-Object -First 1).Trim(); "Found: $u"; wsl -d $u -u root passwd saija
```

*The Ollama download broke off.* The installer can't continue a broken download. This can, and it tries again by itself until the file is complete:
```
cd ~
until [ "$(stat -c %s ollama.tar.zst 2>/dev/null)" = "1756992961" ]; do
  curl -L --http1.1 -C - -o ollama.tar.zst https://github.com/ollama/ollama/releases/download/v0.40.25/ollama-linux-amd64.tar.zst
  sleep 3
done; echo DOWNLOAD FINISHED
sudo rm -rf /usr/local/lib/ollama
sudo tar --zstd -xf ~/ollama.tar.zst -C /usr/local
```
Afterwards, `rm ~/ollama.tar.zst` frees the 1.8 GB.

*The chat keeps on loading.* Usually the model is still loading, so wait 2 minutes. Then check in a new window: `ollama ps` shows if the model is loaded and if it says `100% GPU`.

*"The API is not answering" or "Ollama is not running".* One of the windows was closed. The page shows the command to start it again.

### 5. How to check it works

`src/check_module9.py` asks 17 questions. The right answers are worked out with plain SQL, not with the AI's own tools, so it also catches a mistake inside a tool.

| Plan says | Result |
|---|---|
| At least 7 of the 8 core questions right, with a source | 8 of 8 |
| An asset that does not exist gets an honest "not found" | Yes (AHU-99, and a swimming pool) |
| (extra) Trick questions: messy names, missing facts, off-topic, "close this alert", a follow-up question | 9 of 9 |

Two honest notes. The exam was also used to find and fix mistakes, so new questions may score lower: add your own to `exam()` in the file. And it ran on a computer without a graphics card, where one answer took 20 to 120 seconds. On my laptop the model runs fully on the graphics card, at about 57 word-pieces per second.

`tests/test_ask.py` has 24 small tests for the rules in section 3. They use a fake AI, so they run in 2 seconds.

### 6. What broke and how we fixed it

| Problem | Cause | Fix |
|---|---|---|
| "How many boilers do we have?" got "I don't know" | The model asked for the type "BLR boiler", and our tool only knew "BLR" | The model is now told the exact allowed words, and small slips are repaired. If nothing fits, it gets the list and tries again |
| "The tool is not working properly" | The API had not been restarted, so it did not know the new address, and our code read that as "nothing found" | An unknown address now says clearly: restart the API |
| The PDF search missed the solar panel document, and mixed up two air handling units | The PDFs use their own names, such as "AHU Science Block" | We add our official name to each document before indexing. Module 2 pays off again |
| Clicking a source showed raw data full of brackets | The links went to the API. It answers in JSON, a format for programs, not for people | Each source now opens a dashboard page or the PDF. Repairs got its own page, with the same layout as Compliance: totals, what needs action, full list |
| Asked about its own links, the bot talked about "administrative rights" | Nobody had told it what this chat is, so it guessed | Its instructions now describe the chat and its links |
| "The valve IS stuck open" | The model turned a suspicion into a fact | A new instruction: a cause is a suspicion, say "probably" |

### 7. New files

- `src/twin_tools.py`: the 8 tools. `src/ask.py`: the agent loop and the honesty check. `src/doc_search.py`: search in the PDFs. `src/mcp_server.py`: the MCP plug
- `dashboard/views/chat.py`: the chat page. `dashboard/views/repairs.py`: all repair jobs
- `src/check_module9.py`, `tests/test_ask.py`
- New API address in `src/api.py`: `/work-orders`

**Next (Module 10):** ship it. Start everything with one command, test it automatically on every push, and put it online.
