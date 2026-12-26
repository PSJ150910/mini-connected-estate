# Learning journal

## Module 10: Ship it live

**Date:** 25 Dec 2026
**Goal:** a stranger can run the whole project with one command, GitHub tests every change by itself, and anyone can open the twin in a browser.

**Result:** online. Dashboard: https://greenfield-academy-twin.streamlit.app · API: https://mini-connected-estate-api.onrender.com/docs

---

### 1. The story of this module

Until now the project was like a home-cooked meal: wonderful, but only in my kitchen, and only when I stand at the stove with three windows open. This module turns it into a food parcel:

- **Packed** so it tastes the same in every kitchen (Docker).
- **Tasted by an inspector** before it leaves (GitHub Actions).
- **Delivered** to a place where everybody can try it (free hosting).

### 2. Concepts I learned

**Container and image.** "It works on my computer" is the oldest excuse in software. A *container* is a small sealed computer with our code, the right Python and all libraries inside. An *image* is the frozen parcel; a container is the parcel opened and running. The recipe for the image is the `Dockerfile`.

**Layers.** Docker remembers every step of the recipe. Libraries change rarely and take long, so they come first. Our code changes often, so it comes later. After a code change, only the last steps run again.

**Docker Compose.** One container is one musician. *Compose* is the conductor: `docker-compose.yml` lists all the players and the order in which they start.

| Service | Job | Before Module 10 |
|---|---|---|
| `api` | gives the data | window 2 |
| `dashboard` | the screen | window 3 |
| `mqtt` | post office for sensor messages | `docker compose up -d mqtt` |
| `listener` | stores live readings, raises alerts | one more window |
| `sensors` | plays 3 school days in 10 minutes | one more window |
| `db` | PostgreSQL, optional | `docker compose up -d` |

**Health check.** "Started" is not "ready". Every 5 seconds Docker asks the API `/health`. The dashboard starts only after the API has answered.

**Volume.** A container forgets everything when it is thrown away. A *volume* is a drawer outside it that is kept. Ours holds the database file.

**CI/CD.** *Continuous integration*: on every push, GitHub starts a fresh computer, installs everything and runs all tests. Green tick = safe, red cross = broken. *Continuous deployment*: when the ticks are green, the website is updated by itself.

**Environment variables and secrets.** The same code runs on my laptop and on the internet. What differs (addresses, passwords) comes from outside, in *environment variables*. Passwords go in a file `.env`, which `.gitignore` keeps out of GitHub. `.env.example` shows others which names to fill in, without the real values.

**Deployment and free hosting.** The two halves live in two places:

| Part | Host | What "free" means |
|---|---|---|
| API | [Render](https://render.com/docs/free) | Sleeps after 15 minutes without visitors, and needs about a minute to wake up. 750 hours a month |
| Dashboard | [Streamlit Community Cloud](https://docs.streamlit.io/deploy/streamlit-community-cloud) | Sleeps after 12 hours without visitors. A visitor wakes it with a button |

**Monitoring.** A website can break while nobody looks. Four times a day GitHub opens our website like a visitor, and sends an email if it does not open. Asking only `/health` was not enough: the data server can be fine while the dashboard sleeps.

### 3. What is different on the public website

1. **Visitors can look, but not change anything.** The API refuses to close alerts, and uploads are limited to 5 MB. Render switches this on with `PUBLIC_DEMO=1`.
2. **The chat answers without AI first, and can borrow an AI model.** Normal code answers most questions at once, see section 10. A button asks an AI model. My own model needs a graphics card, and free hosting has none. So the website sends the question to a free service that runs open AI models: [Groq](https://console.groq.com) or [OpenRouter](https://openrouter.ai). Neither needs a bank card. When the free limit is used up, the page shows six saved answers of my own model instead. See section 9.
3. **"Live" is a simulation.** Our school is not real, so it has no real sensors. On the laptop a program sends old readings over MQTT. The free server is too small for that, so it plays one recorded school week (1 to 5 June 2026) with a clock: 1 second is 3 minutes, and nights are skipped (`src/demo_clock.py`). The page says that it is a simulation. New alerts are not raised there.
   In a real building only this part changes: real sensors would send to the MQTT broker from Module 5.
4. **It waits for a sleeping API.** The first visitor sees "Waking up the free server" and not an error.

### 4. Hands-on steps

**Round 1: one command.** Close all old Ubuntu windows, start Docker Desktop, then in Ubuntu:
```
cd ~/projects/mini-connected-estate
git switch main
git pull
docker compose up --build -d
docker compose exec api python src/check_module10.py
```
The first time downloads about 1 GB. The last line must say `4 of 4 checks passed`. Open http://localhost:8501 and choose **Live** in the sidebar. Stop with `docker compose down`.

For the chat page, `ollama serve` must also be running, as in Module 9. The AI stays outside Docker, because it needs the graphics card. If the page says that Ollama is not running, use the two-window way from the README for the chat.

**Round 2: the API online (Render).**
1. Make a free account on https://render.com with **GitHub**.
2. Open https://render.com/deploy?repo=https://github.com/PSJ150910/mini-connected-estate and confirm. Render reads `render.yaml` and builds our Docker image, which takes some minutes.
3. Copy the address of the service. It ends in `.onrender.com`. Add `/health` behind it in the browser: it must say `"status":"ok"`.

**Round 3: the dashboard online (Streamlit).**
1. Sign in on https://share.streamlit.io with **GitHub** and choose **Create app**, from GitHub.
2. Repository `PSJ150910/mini-connected-estate`, branch `main`, main file `dashboard/app.py`.
3. In **Advanced settings** choose Python **3.13**, and paste this in **Secrets** (with your own address):
```
API_URL = "https://YOUR-ADDRESS.onrender.com"
```
4. Click **Deploy**, and open the new address on your phone.

**Round 4: monitoring.** Nothing to do. Four times a day GitHub opens the website in a real browser (`src/check_website.py`) and sends an email if it does not open. To try it now: GitHub, **Actions**, **Is the website up?**, **Run workflow**.

**Round 5: see a red cross (optional).** On a new branch, change `18` to `19` in the first test of `tests/test_dashboard.py`, push it, and look at the **Actions** page. Then delete the branch.

### 5. The 2-minute demo video

Record with [OBS Studio](https://obsproject.com) (free): add the source **Window Capture**, choose your browser, click **Start Recording**. Open the pages once before, so everything is awake. Practise once, then record. Small mistakes are fine.

| Time | Show | Say |
|---|---|---|
| 0:00 | Estate overview | "This is a digital twin of a small school. The school is made up, but the problems are real ones. It joins the 3D model, the sensors, the repair jobs and the safety certificates." |
| 0:20 | Click the amber room | "One room is much warmer than the others: the Library, 27.9 degrees in March. One click shows its readings and its last repair." |
| 0:45 | Alerts, **Why?** on the Library alert | "The twin found this by itself. Only this room is hot, and it stays warm at night, so the likely cause is a heating valve that is stuck open." |
| 1:05 | Compliance | "It reads the safety certificates out of the PDFs, and shows what is overdue or missing." |
| 1:20 | Handover | "Before a new building is accepted, it checks if the contractor's model has all the data the maintenance team needs." |
| 1:35 | Ask the building, AHU-02 then AHU-99 | "I can also ask questions. It shows its sources, and when something does not exist, it says so." |
| 1:50 | GitHub page with the green badge | "Everything is built with free tools, tested on every change, and the code is on GitHub. Thank you for watching." |

### 6. How to check it works

| Plan says | How |
|---|---|
| Somebody else can run it with one command | GitHub does exactly that on every push: a fresh computer, `docker compose up`, then `src/check_module10.py` |
| A broken test turns the check red | Round 5 |
| The public link works on a phone | Round 3, step 4 |

### 7. What broke and how we fixed it

| Problem | Cause | Fix |
|---|---|---|
| The image was packed four times | Four services each had their own build order | Only `api` builds it, the others reuse it |
| PDFs would not open from the dashboard in Docker | Containers call the API `http://api:8000`, a name my browser does not know | A second address, `PUBLIC_API_URL`, for links |
| The plan's hosting tips are ageing | Free offers change: Hugging Face, a popular choice, now lists Docker Spaces as paid | Checked the limits of Render and Streamlit before building |
| Would the API fit in Render's 512 MB? | It loads pandas, a BIM library and 119 MB of data | Tested with a container limited to 512 MB. Every page and the handover check worked, at about 400 MB |
| **The chat gave a wrong date.** Asked for all 10 overdue certificates at once, it said that Block C's fire risk assessment ran out on 1 November 2026. That is Block A's date. Block C's ran out on 10 October 2025 | The small model mixed up two rows. The honesty check of Module 9 only tests that a date exists somewhere in the facts, not that it belongs to that asset | The program now checks that the ID and the date stand together in one fact. If not, the AI sees the right facts and must write its answer again. If it is still wrong, a yellow warning appears. I showed the real model a wrong answer on purpose, and it corrected both dates. The check covers IDs and dates, not every word |
| The website could not search the PDFs the way my laptop does | Search by meaning needs Ollama, the database and a lot of memory | On the website a small word search does it. For 10 test questions both ways put a right PDF on top, or found nothing when there was nothing |
| The chat page crashed after an update: `AttributeError` | Streamlit had fetched the new page, but still had an old copy of another file in its memory | **Reboot** the app at https://share.streamlit.io (three dots) after an update that changes files in `src` |
| OpenRouter did not answer, and the page said "busy or limit used up" | The three free models I chose first were probably overloaded or gone. The page used the same words for every problem | Other models are now the default, with `openrouter/free` as the last one. The page tells "overloaded" and "refused" apart, and the real reason is in the app's log |
| An answer took 90 seconds, also after I set a limit of 30 seconds | A service can send an empty "I am still here" signal while the model thinks, and every signal starts the clock of the library again. I think this is what happened here | The program now looks at its own clock too. A model that needs more than 40 seconds is skipped, and not asked again for 10 minutes |
| The fast chat still felt slow: the answer was found in 1 second, but the page needed some seconds more | Streamlit runs the whole page again after every click. Each time it asked the free server the same things: are you awake, which days are there, which alerts | A *cache*: the page remembers for some minutes what does not change. "Now" is never remembered |
| One morning the website stayed on "waking up" and did not open | Both free hosts let us sleep: Render after 15 minutes, Streamlit after 12 hours. I could not see afterwards which one was stuck. Streamlit also had to load all 1.4 GB of our libraries, although the dashboard needs only 5 of them | Four changes. (1) GitHub visits the website four times a day, so the dashboard does not reach 12 hours. (2) While the dashboard is awake, it asks the data server something every 10 minutes from 06:00 to midnight in India. (3) `dashboard/requirements.txt` is a short list: 445 MB. (4) The waiting page counts the seconds, and shows a **Try again** button after 4 minutes |
| The Live button came late on the website | Render did not start the new version by itself after the merge | **Manual Deploy**, then **Deploy latest commit**, on the Render page |
| Why do the recorded days stop on 31 August? | We made the sensor data in Module 1 for 1 March to 31 August 2026. That covers cold days with heating, hot days, holidays and the planted faults | Not a fault. The start and end dates are in `src/simulate_sensors.py` |
| Online, the 3D view first said "Could not read this IFC model" and drew the school seconds later | The internet is slower than my laptop. The page asked for a second drawing while the IFC reader was still downloading | All drawings now wait for the same download. Lesson: test with a slow connection too |

### 8. New files

`Dockerfile`, `.dockerignore`, `docker-compose.yml` (rewritten), `.env.example`, `render.yaml`, `.github/workflows/ci.yml`, `.github/workflows/uptime.yml`, `src/check_module10.py`, `src/save_answers.py`, `dashboard/saved_answers.json`, `tests/test_public_demo.py`, and a new API address `/health`.

Added later for live answers: `src/cloud_model.py` (talks to Groq or OpenRouter), `src/doc_words.py` and `data/doc_pages.json` (word search in the PDFs), `dashboard/fair_use.py` (limits for visitors), `tests/test_cloud_model.py`.

Added for the quick answers: `src/quick_answers.py`, `src/same_meaning.py` (the word list), `tests/test_quick_answers.py`.

Added against sleeping: `src/check_website.py`, `dashboard/requirements.txt`.

### 9. Live AI answers on the public website

**The idea.** On my laptop the model runs on my own graphics card. The website has none, so it asks a model on somebody else's computer, over the internet. This is called an *API for AI models*, and most companies use AI this way. Everything else is the same: the same 8 read-only tools, the same rules, the same sources and the same honesty check.

**API key.** Groq must know who is asking. A key is a long password for a program. It goes in Streamlit's **Secrets** box and nowhere else. If a key ever lands in the code, on GitHub or in a chat, delete it and make a new one.

**Rate limit.** Free means limited. In December 2026 [Groq's page](https://console.groq.com/docs/rate-limits) lists 10 requests a minute, 100 requests a day and 200,000 tokens a day for each model (a token is about 3/4 of a word). One question needs 2 or 3 requests and about 4,000 tokens. So the website is careful:

| Rule | Why |
|---|---|
| Three models in a row: when one is used up, the next one answers | Groq counts the limit for each model |
| The same first question on the same day is answered from memory | It costs nothing |
| 10 new answers for each visitor, and 80 a day for everybody (20 with OpenRouter) | One visitor cannot use up everything |
| Questions of at most 300 letters | Long texts eat tokens |
| Saved answers when nothing else works | A visitor always sees something |

**Which free service?** I compared four on 25 December 2026:

| Service | Free? | Result |
|---|---|---|
| Groq | Yes, no bank card, 100 requests a day for each model | First choice |
| OpenRouter | Yes, no bank card, 50 requests a day in total | Second choice. I added it because Groq's sign-in page failed for me |
| Google Gemini | Yes, but Google may use the questions to improve its products, and does not allow the free plan for visitors from Europe | Not for a public website |
| Ollama Cloud | No free plan any more, you pay for what you use | Not chosen |

**Privacy.** The question of a visitor goes to an outside company. The page says so, and asks people not to type personal information.

**Switch it on:**
1. Get a key from one service and copy it. Do not add a bank card, then it can never cost money.
   - Groq: https://console.groq.com/keys, **Create API Key**
   - OpenRouter: https://openrouter.ai/settings/keys, create a key
2. Open https://share.streamlit.io, click the three dots next to the app, then **Settings**, then **Secrets**. Keep the `API_URL` line and add this line under it:
```
GROQ_API_KEY = "paste your key here"
```
For OpenRouter the name is `OPENROUTER_API_KEY`.
3. Click **Save**, wait a minute, open **Ask the building** and type a question.

To switch it off, delete that line. If a free model is retired, `CLOUD_MODELS` in the same box gives the website other model names, without new code.

### 10. Quick answers without AI

**Why.** The free AI models needed between 90 seconds and several minutes for one answer, and they have a daily limit. But most questions about a building are simple: "how warm is the library", "when was the lift serviced". Normal code can answer those at once.

**The idea.** Think of a shopkeeper who does not speak your language well, but knows every product. He listens for the words he knows, and points at the right shelf. This is called a *rule-based chatbot*. Many companies use one first, and an AI or a person only for the difficult questions.

| Step | Example |
|---|---|
| 0. Say it in our own words | "cafeteria" becomes "canteen", "libary" becomes "library" |
| 1. Which things are named? | "boiler 2" is BLR-02 |
| 2. Which topic is it? | "hottest" is about rooms, "serviced" is about repairs |
| 3. Get the facts and fill in a sentence or a table | The same 8 read-only tools as the AI |

**Different words, same meaning.** People do not use our words. The list is in `src/same_meaning.py`: left our word, right the other ways to say it. To teach it a new word, add it on the right side. A test checks that every word in the list leads to something that the program knows.

**It never guesses.** When it meets a word that it does not know, it says which one, and gives no answer. "How long is the warranty on AHU-01?" gets "I don't know what this means here: long, warranty". A wrong answer would be worse than no answer.

**Rules or AI?**

| | Quick answers | AI model |
|---|---|---|
| Speed | About a second | Seconds on my laptop, up to minutes on the free website |
| Limit | None | 20 to 80 answers a day |
| Invents facts? | No, it only copies them | It can, so we check it |
| Understands new ways to ask | Only words in the list | Much better |
| Privacy | No AI company sees the question | The question goes to an outside company |

So the page does both: the quick answer comes first, and the button **Ask the AI** is there for the rest.

**Check it:** `uv run python src/check_module9.py quick` gives the same exam of 17 questions as for the AI in Module 9. GitHub runs it on every push. All 17 are right, but I knew the questions when the rules were made, so real visitors will find gaps. The fix is usually one more word in the list.
