# Mini Connected Estate: a digital twin of a school campus

[![Tests](https://github.com/PSJ150910/mini-connected-estate/actions/workflows/ci.yml/badge.svg)](https://github.com/PSJ150910/mini-connected-estate/actions/workflows/ci.yml)

A digital twin is a digital copy of a real building that stays connected to its data. This one covers a made-up school with 3 buildings. It joins four systems that normally never talk to each other, and answers questions such as *"Which room is too hot, why, and has anyone tried to fix it?"*

**[Try it live](https://greenfield-academy-twin.streamlit.app)** · [API](https://mini-connected-estate-api.onrender.com/docs) (free hosting: the first visit can take a minute to wake up)

![Dashboard](reports/dashboard.png)

## What it does

| | |
|---|---|
| **One ID for everything** | `AHU2 Blk A`, `B1_AHU2` and `AHU-02` are the same machine. The twin matches the messy names from the BIM model, the sensors, the repair jobs and the PDFs |
| **Data you can trust** | 11 automatic checks give every building a data quality score |
| **Early warning** | Finds faults in the sensor data, live or recorded, and explains the likely cause and cost |
| **Safety certificates** | Reads the PDFs and shows what is overdue or missing |
| **Handover check** | Tests a BIM model (IFC) against written requirements (IDS), pass or fail |
| **3D dashboard** | Click a room to see its temperature, repairs and documents |
| **Ask the building** | Type, dictate or talk. An open AI model on my own PC talks freely, and answers campus questions from our own data with sources. When the PC is off, normal code without AI still answers questions about the building |

## Run it with one command

You need [Git](https://git-scm.com) and [Docker Desktop](https://www.docker.com/products/docker-desktop/).

```
git clone https://github.com/PSJ150910/mini-connected-estate.git
cd mini-connected-estate
docker compose up --build -d
```

Then open http://localhost:8501 (the dashboard) or http://localhost:8000/docs (the API). The first start downloads about 1 GB and takes several minutes. For the first 10 minutes, *Live* in the sidebar shows sensor readings arriving. Stop everything with `docker compose down`.

**Optional, the AI chat:** install [Ollama](https://ollama.com) and run `ollama pull qwen3.5:9b` and `ollama pull nomic-embed-text`. Everything else works without it. The [Module 11 journal](docs/journal-module-11.md) explains how a public website can use the model on a PC at home safely.

## How it fits together

```mermaid
flowchart LR
    subgraph sources [Messy sources]
        BIM[BIM model<br/>IFC]
        BMS[Sensor history<br/>BMS]
        CAFM[Repair jobs<br/>CAFM]
        PDF[Certificates and<br/>manuals, PDF]
    end
    sources --> ETL[Match names,<br/>check quality,<br/>load]
    ETL --> DB[(Database)]
    LIVE[Live sensors] -- MQTT --> RULES[Early warning<br/>rules]
    RULES --> DB
    DB --> API[API<br/>FastAPI]
    API --> DASH[Dashboard and 3D viewer<br/>Streamlit, three.js]
    API --> TOOLS[8 read-only tools]
    TOOLS --> AI[AI model<br/>Ollama on my PC,<br/>or free cloud]
    AI --> DASH
```

The dashboard never opens the database itself. It asks the API for everything, so another program could use the same data.

## What I checked

- About 200 unit tests, plus an automatic check of each module's goals, run on every push to GitHub.
- The name matching is marked against an answer key ([Module 2 journal](docs/journal-module-2.md)).
- The AI chat passed an exam of 17 questions with known answers, trick questions included ([Module 9 journal](docs/journal-module-9.md)). That was the smaller local model of that time. The cloud models of the public website have not taken the exam. The exam was also used to fix mistakes, so new questions may score lower. The quick answers without AI pass the same 17 questions, on every push. They were built with these questions in view.

All data is made up. The faults in it were planted on purpose, to see if the twin finds them.

## Tech stack

Python 3.13, FastAPI, SQLite (or PostgreSQL with TimescaleDB), pandas, Pandera, scikit-learn, MQTT (Mosquitto), IfcOpenShell, IDS, Brick, Streamlit, Plotly, web-ifc, three.js, Ollama, MCP, Chroma, Docker, GitHub Actions, uv, Ruff. All free.

## Work on the code

```
uv sync                                                  # install the libraries
uv run python src/rebuild.py                             # build the database from the raw data
uv run python -m uvicorn api:app --app-dir src           # window 1: the API
uv run streamlit run dashboard/app.py                    # window 2: the dashboard
uv run python -m pytest                                  # the tests
```

I wrote a learning journal for each module in [docs](docs), with the ideas, the mistakes and the fixes.

## Author

Sai Jaswanth Palakaviti
