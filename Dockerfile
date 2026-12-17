ARG PYTHON_IMAGE=python:3.11-slim-bookworm@sha256:ef56ae98435cc40d8a27020b0b32a9941515acd5840f0fba34858bb34dd362d1
FROM ${PYTHON_IMAGE} AS wheels

WORKDIR /build

COPY frankenstein_project/requirements.txt frankenstein_project/requirements.lock ./
RUN python -m pip install --no-cache-dir --upgrade "pip>=25.2,<26" && \
    python -m pip wheel --no-cache-dir --wheel-dir /wheels -r requirements.lock


FROM ${PYTHON_IMAGE}

ARG APP_VERSION=dev
ARG GIT_SHA=unknown

LABEL org.opencontainers.image.title="Label Kits" \
    org.opencontainers.image.description="Michaels, KeHE, MPL, Ti-Hi, B2B, and automatic customer-order document workflows" \
    org.opencontainers.image.source="https://github.com/JDI-Distribution/Merged-labelkit" \
    org.opencontainers.image.version="${APP_VERSION}" \
    org.opencontainers.image.revision="${GIT_SHA}"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    APP_NAME="Label Kits" \
    APP_VERSION="${APP_VERSION}" \
    GIT_SHA="${GIT_SHA}" \
    PORT=9000 \
    MICHAELS_TEMPORARY_BATCHES=1

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    poppler-utils \
    tesseract-ocr \
    && rm -rf /var/lib/apt/lists/*

RUN groupadd --system labelkit && useradd --system --gid labelkit --home-dir /app labelkit

# Wheels are mounted for installation, so no wheel archive layer ships at runtime.
RUN --mount=from=wheels,source=/wheels,target=/wheels \
    python -m pip install --no-cache-dir --no-compile /wheels/*

COPY --chown=labelkit:labelkit frankenstein_project/ ./
RUN mkdir -p /app/.local && chown labelkit:labelkit /app/.local

EXPOSE 9000

USER labelkit

STOPSIGNAL SIGTERM

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import os,urllib.request,sys; port=os.getenv('X_ZOHO_CATALYST_LISTEN_PORT') or os.getenv('PORT') or '9000'; sys.exit(0 if urllib.request.urlopen(f'http://127.0.0.1:{port}/health', timeout=4).getcode()==200 else 1)"

CMD ["sh", "-c", "uvicorn server:app --host 0.0.0.0 --port ${X_ZOHO_CATALYST_LISTEN_PORT:-${PORT:-9000}}"]
