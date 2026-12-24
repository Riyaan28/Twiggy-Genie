# Deployment runbook

Phase 11 targets one Render free web service and one Neon PostgreSQL project.
The same Docker image is used locally and in production.

## Render setup

1. Create a Neon database and copy its TLS connection string into
   `DATABASE_URL` using the `postgresql+psycopg://` scheme.
2. Create the Render service from `render.yaml`.
3. Set `DATABASE_URL`, `ALLOWED_ORIGINS`, `PUBLIC_BASE_URL`, and
   `RENDER_EXTERNAL_HOSTNAME` in the Render dashboard.
4. Add at least one configured LLM provider key and its model ID. Provider
   order remains `gemini,groq,openrouter` unless the dashboard overrides it.
5. Keep `ENABLE_TEST_HOOKS=false` in production. Render generates
   `TOKEN_PEPPER`; do not rotate it after users receive tokens.

`deployment/start.sh` runs migrations, performs the idempotent seed, and starts
one Uvicorn worker. Render's health check uses `/healthz`, which does not touch
Neon. Use `/readyz` manually before a demo to wake and verify the database.

## Cold-start measurement

Record UTC timestamps for the first `/healthz` and `/readyz` requests after at
least 15 minutes idle. Record the elapsed `/readyz` time in `docs/progress.md`
and keep the result labelled as an observation, not a platform guarantee.

## Local fallback

```bash
docker compose up --build
curl http://localhost:8000/healthz
curl http://localhost:8000/readyz
```

If production fails twice during the walkthrough, switch to this local stack
and use the same API and demo script.
