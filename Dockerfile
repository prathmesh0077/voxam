FROM docker.io/library/node:22-bookworm-slim AS frontend
WORKDIR /src/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm test && npm run build

FROM docker.io/library/python:3.13-slim-bookworm AS backend
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends \
    bubblewrap python3 util-linux poppler-utils tesseract-ocr tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*
COPY backend/pyproject.toml backend/requirements.lock /build/
COPY backend/voxam /build/voxam
RUN python -m pip install --no-cache-dir -r /build/requirements.lock
RUN python -m pip install --no-cache-dir --no-deps /build
COPY --from=frontend /src/frontend/dist ./frontend/dist
ENV SERVER_ADDRESS=0.0.0.0 VOXAM_DATA_DIR=/data SERVER_SERVLET_SESSION_COOKIE_SECURE=true
ENTRYPOINT ["python", "-m", "voxam.main"]

FROM backend AS tests
COPY backend/tests /tests
RUN python -m pip install --no-cache-dir '/build[test]'
ENTRYPOINT ["python", "-m", "pytest", "/tests"]

FROM backend AS production
