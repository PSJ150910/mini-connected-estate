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

**Monitoring.** A website can break while nobody looks. Once a day GitHub asks our `/health` address if it is fine, and sends an email if not.

### 3. What is different on the public website

1. **Visitors can look, but not change anything.** The API refuses to close alerts, and uploads are limited to 5 MB. Render switches this on with `PUBLIC_DEMO=1`.
2. **The chat shows saved answers.** My AI model needs a graphics card, and free hosting has none. The website offers six questions with the real answers of my model, saved in a file, and says so clearly. On my laptop you can still ask anything.
3. **There is no live stream,** only recorded days.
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

**Round 4: monitoring.** On GitHub: Settings, Secrets and variables, Actions, tab **Variables**, New repository variable. Name `LIVE_API_URL`, value = the Render address.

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
| Online, the 3D view first said "Could not read this IFC model" and drew the school seconds later | The internet is slower than my laptop. The page asked for a second drawing while the IFC reader was still downloading | All drawings now wait for the same download. Lesson: test with a slow connection too |

### 8. New files

`Dockerfile`, `.dockerignore`, `docker-compose.yml` (rewritten), `.env.example`, `render.yaml`, `.github/workflows/ci.yml`, `.github/workflows/uptime.yml`, `src/check_module10.py`, `src/save_answers.py`, `dashboard/saved_answers.json`, `tests/test_public_demo.py`, and a new API address `/health`.
