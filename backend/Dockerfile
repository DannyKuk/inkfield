# amd64 on purpose: Blender.org ships no Linux arm64 build. The demo target needs no Blender.
ARG PLATFORM=linux/amd64
FROM --platform=${PLATFORM} python:3.14-slim-trixie AS base

# Blender and the libraries it links against, plus Mesa's software GL (no GPU in the container).
FROM base AS blender
ARG BLENDER_VERSION=5.3.1
ARG BLENDER_SHA256=32949925325bb85ee4273ea4c05841aa7abad81c5549c1543409f6824bc182fe

RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates curl xz-utils libegl1 libgl1 libgl1-mesa-dri libxi6 libxxf86vm1 \
        libxfixes3 libxrender1 libxkbcommon0 libsm6 libx11-6 libxext6 \
    && rm -rf /var/lib/apt/lists/*

RUN curl -fsSL -o /tmp/blender.tar.xz \
        "https://download.blender.org/release/Blender${BLENDER_VERSION%.*}/blender-${BLENDER_VERSION}-linux-x64.tar.xz" \
    && echo "${BLENDER_SHA256}  /tmp/blender.tar.xz" | sha256sum -c - \
    && tar -xJf /tmp/blender.tar.xz -C /opt \
    && ln -s "/opt/blender-${BLENDER_VERSION}-linux-x64/blender" /usr/local/bin/blender \
    && rm /tmp/blender.tar.xz

# The app and its packages, without Blender.
FROM base AS app
COPY --from=ghcr.io/astral-sh/uv:0.12 /uv /usr/local/bin/uv

WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
ENV PATH="/app/backend/.venv/bin:${PATH}"

# The app reads prompts/ and config/ from the repo root.
COPY prompts /app/prompts
COPY config /app/config
COPY backend/app ./app

ENV DATA_DIR=/data
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

# The public demo: read-only, the saved runs inside the image, no Blender and no recordings.
FROM app AS demo
ENV DEMO=on MODEL_MODE=replay FIX_ROUNDS=stub FIX_MEMORY=off
# The app reads its sample layouts and stub answers from the fixtures when it starts.
COPY backend/tests/fixtures/*.layout.json ./tests/fixtures/
COPY backend/tests/fixtures/pipeline ./tests/fixtures/pipeline
COPY demo/seed /data

# The default target: the whole app, with Blender and the recorded answers.
FROM blender AS full
WORKDIR /app/backend
COPY --from=app /app/backend/.venv ./.venv
ENV PATH="/app/backend/.venv/bin:${PATH}"
COPY prompts /app/prompts
COPY config /app/config
COPY backend/app ./app
COPY backend/tests/fixtures ./tests/fixtures
ENV DATA_DIR=/data
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
