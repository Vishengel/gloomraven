FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.12.5 /uv /bin/uv

ENV PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH"

# SoX plays the sounds on the Pi's audio output, straight to ALSA or through PipeWire's PulseAudio server
RUN apt-get update \
    && apt-get install --no-install-recommends -y sox libsox-fmt-mp3 libsox-fmt-pulse \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Dependencies first, so a code change doesn't reinstall them
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

COPY gloomraven ./gloomraven
RUN uv sync --locked --no-dev

# phue keeps the Hue bridge username in $HOME/.python_hue, so HOME is the persistent data volume
# The audio group may use the sound card the compose file passes in
RUN useradd --system --home-dir /data --create-home --groups audio gloomraven
USER gloomraven
ENV HOME=/data \
    LIGHT_SELECTION_PATH=/data/light_selection.json \
    SETTINGS_PATH=/data/settings.json \
    SPOTIFY_TOKEN_PATH=/data/spotify_token.json \
    LOG_PATH=/data/logs/gloomraven.jsonl \
    SOUNDS_PATH=/data/sounds \
    CAMPAIGN_REMINDERS_PATH=/data/campaign_reminders.json
VOLUME /data

ENTRYPOINT ["python", "-m", "gloomraven.main"]
