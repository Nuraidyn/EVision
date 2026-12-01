# System Architecture

## Overview

EVision is an economic analysis platform with two backends and one database. It is also the
practical part of a master's thesis on calibrated prediction intervals for inflation forecasts
(`docs/thesis/`).

- **Frontend**: React 18 + Vite + Tailwind CSS + Chart.js, React Router 7, three UI languages (en, ru, kz)
- **Django service** (:8000): users, roles, JWT auth (SimpleJWT), Google sign-in, email verification,
  password reset, legal agreements, saved presets, admin UI
- **FastAPI service** (:8001): indicator catalog, World Bank ingestion and cache, analytics,
  forecasting, the inflation module (thesis), the platform assistant, income advisor chat, news

## Data flow

1. The user signs in via Django and receives a short-lived JWT access token plus an httpOnly refresh cookie.
2. The frontend calls FastAPI with the Bearer JWT. FastAPI verifies it with the shared secret and, for
   the live role and agreement state, introspects Django's `/api/auth/introspect` (strict mode
   fails closed when Django is down; non-strict is allowed in dev).
3. `/observations` serves from the database cache and falls back to a live World Bank fetch,
   persisted in the background. On startup FastAPI seeds a baseline country × indicator set.
4. The inflation module reads offline monthly CPI snapshots (IMF, `scripts/thesis/data/snapshot.json`
   and `confirmatory.json`) and a precomputed benchmark (`app/data/thesis_benchmark.json`, built by
   `scripts/thesis/build_demo_data.py`). It does not call external data APIs at request time.
5. LLM calls (assistant, inflation explainer) go through one OpenAI-compatible client
   (`app/services/llm_client.py`; `OPENAI_BASE_URL`, `OPENAI_MODEL`). The income advisor chat can
   also use Gemini or Groq (`INCOME_CHAT_PROVIDER`). Every LLM feature degrades gracefully without a key.

## Service boundaries

- **Django** owns users, roles (`user` / `researcher` / `admin`), agreements, presets, verification and
  reset tokens, audit logs and the admin UI. In dev, emails are written to `backend/django_service/sent_emails/`
  (file backend); production requires `EMAIL_BACKEND=smtp`. A password reset revokes active sessions.
- **FastAPI** owns the indicator catalog, observation cache, analytics, forecasts, ingestion runs,
  inflation intervals, the assistant, income chat, news proxy and the world map snapshot.

## FastAPI routers (`/api/v1`)

| Router | Endpoints | Access |
|---|---|---|
| catalog | `/countries`, `/indicators` | public |
| observations | `/observations` (JWT + agreement), `/observations/world` (public map snapshot) | mixed |
| analytics | `/correlation`, `/lorenz`, `/gini` | JWT + agreement |
| inequality | `/inequality/gini/trend`, `/inequality/gini/ranking` | JWT + agreement |
| forecast | `POST /forecast`, `/forecast/latest` | JWT + agreement |
| ingestion | `POST /ingest/world-bank`, `/ingest/runs` | researcher / admin |
| inflation | `/inflation/countries`, `/inflation/calibrated-forecast`, `/inflation/compare`, `/inflation/benchmark`, `POST /inflation/explain` | public, in-process cap on explain |
| assistant | `POST /assistant/chat` | public, per-user / per-IP / global quotas |
| income | `POST /income/chat` | public, stateless |
| news | `/news` | public, cached |
| health | `/health` | public |

## Infrastructure

| Component | Tech | Purpose |
|---|---|---|
| Database | PostgreSQL 16 (Docker) / SQLite (local) | Shared store for both services |
| Rate limit | Redis 7 | Token-bucket limiter in FastAPI (5 RPS, burst 20); permissive without Redis in dev |
| Auth | Django SimpleJWT + FastAPI verify/introspect | Issued by Django, checked by FastAPI |
| LLM | OpenAI-compatible endpoint (LiteLLM proxy) | Assistant, inflation explainer; Gemini/Groq optional for income chat |

## Frontend

- Contexts: `AuthContext` (JWT + silent refresh), `AnalysisContext`, `AssistantContext` (each page
  publishes its state for the assistant), `I18nContext`, `ThemeContext`, `UIContext`.
- API clients: `djangoClient` and `fastapiClient`, both with a 401 → refresh interceptor.
- Routes: `/`, `/compare`, `/income-analysis`, `/forecast`, `/inflation-intervals`,
  `/inflation-research` (thesis demo, four tabs), `/saved`, `/verify-email`, `/forgot-password`,
  `/reset-password`, `/terms`, `/privacy`; `/ai-mentor` redirects home and opens the assistant.
- The floating assistant widget is mounted on every page. Details: `docs/ai-architecture.md`.

## Docker Compose

`docker compose up -d --build` starts `redis`, `db` (Postgres), `django` (:8000) and `fastapi` (:8001).
The FastAPI container gets `knowledge_base/` and the two CPI snapshots as read-only mounts
(`/thesis_data/*.json`, paths set via `INFLATION_SNAPSHOT_PATH` / `INFLATION_CONFIRMATORY_PATH`).
The frontend runs separately with `npm run dev` (:5173), or use `bash dev.sh` for all three services.
