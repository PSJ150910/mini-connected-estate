# Mini Connected Estate: a digital twin of a school campus

A learning project where I build a working digital twin of a small school campus (3 buildings), using free, industry-standard tools.

## What it will do
- Connect messy building data: a BIM model (IFC), sensor readings (BMS), repair jobs (CAFM) and compliance documents
- Check the data can be trusted, with a data quality score
- Study classroom temperatures and how rooms are used
- Spot faults early and explain the likely cause
- Track fire and safety certificates (the golden thread)
- Check a BIM model against handover requirements
- Show it all on a dashboard and answer questions with a local AI assistant

## Status
Modules 0 to 8 of 10 done. Latest: Module 8, a web dashboard with a clickable 3D model of the campus, live alerts, data quality, compliance and handover pages. See `docs/journal-module-8.md`.

![Dashboard](reports/dashboard.png)

## Tech stack
Python 3.12, uv, FastAPI, SQLite, MQTT, IfcOpenShell, Streamlit, Plotly, web-ifc and three.js, Docker, Git and GitHub, Ruff

## Try it
Run `uv run python src/hello.py` to print the warmest and coldest rooms from `data/rooms.csv`.

Run the dashboard (two terminals, after `uv sync` and `uv run python src/rebuild.py`), then open http://localhost:8501:
```
uv run python -m uvicorn api:app --app-dir src
uv run streamlit run dashboard/app.py
```

## Author
Sai Jaswanth Palakaviti