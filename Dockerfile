# THE RECIPE for one container that holds our whole project (Module 10).
# The API, the dashboard and the live stream all use this same image; only their start command differs.
#   Build and start everything:  docker compose up --build -d

FROM python:3.13-slim
RUN pip install --no-cache-dir uv==0.14.0
WORKDIR /app
ENV UV_LINK_MODE=copy UV_HTTP_TIMEOUT=300 PATH="/app/.venv/bin:$PATH" MPLBACKEND=Agg PYTHONUNBUFFERED=1

# 1. The libraries. This is the slow part, so it comes first: Docker remembers it until uv.lock changes.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project --no-cache

# 2. Our code and the raw data.
COPY . .

# 3. Build the database now, so a new container is ready in seconds. It gets its own folder, because
#    docker-compose.yml shares that folder between the API and the live stream.
RUN python src/rebuild.py && mkdir store && mv data/twin.db store/twin.db
ENV DATABASE_URL=sqlite:////app/store/twin.db

# 4. Run as an ordinary user, not as the administrator (root).
RUN useradd --create-home twin && chown -R twin store data/processed
USER twin

# Hosting sites such as Render tell us which port to use in PORT.
CMD ["sh", "-c", "exec uvicorn api:app --app-dir src --host 0.0.0.0 --port ${PORT:-8000}"]
