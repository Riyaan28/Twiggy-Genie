# Stage 1: Build React SPA
FROM node:22-alpine AS frontend-build

WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json* ./
RUN if [ -f package-lock.json ]; then npm ci; else npm install; fi
COPY frontend/ ./
ARG VITE_ENABLE_DEV=false
ENV VITE_ENABLE_DEV=${VITE_ENABLE_DEV}
RUN npm run build

# Stage 2: Python runtime
FROM python:3.13-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app/backend

RUN adduser --disabled-password --gecos "" appuser

COPY backend/requirements.lock ./
RUN pip install --require-hashes -r requirements.lock

COPY backend/ ./
COPY data/ /app/data/
COPY deployment/start.sh /app/deployment/start.sh
COPY --from=frontend-build /build/frontend/dist ./app/static/

RUN chmod +x /app/deployment/start.sh && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

CMD ["/app/deployment/start.sh"]
