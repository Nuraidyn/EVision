import os
from pathlib import Path

from dotenv import load_dotenv

# Load env files early so os.getenv values below can read them.
_THIS_FILE = Path(__file__).resolve()
_SERVICE_DIR = _THIS_FILE.parents[2]
# Try to find project root, but if it doesn't exist (e.g., in Docker), just use service dir
try:
    _PROJECT_ROOT = _THIS_FILE.parents[4]
    if not _PROJECT_ROOT.exists():
        _PROJECT_ROOT = _SERVICE_DIR
except IndexError:
    _PROJECT_ROOT = _SERVICE_DIR

load_dotenv(_PROJECT_ROOT / ".env", override=False)
load_dotenv(_SERVICE_DIR / ".env", override=False)

APP_ENV = os.getenv("APP_ENV", "development")
DJANGO_AUTH_URL = os.getenv("DJANGO_AUTH_URL", "http://127.0.0.1:8000")
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./fastapi.db")
JWT_SECRET = os.getenv("DJANGO_SECRET_KEY", os.getenv("JWT_SECRET", "dev-secret-key"))
JWT_ALGORITHM = os.getenv("JWT_ALGORITHM", "HS256")

# CORS
CORS_ALLOW_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ALLOW_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173",
    ).split(",")
    if origin.strip()
]

# AuthZ (live role/agreement) via Django introspection
AUTHZ_INTROSPECT_PATH = os.getenv("AUTHZ_INTROSPECT_PATH", "/api/auth/introspect")
AUTHZ_INTROSPECT_TIMEOUT_SECONDS = float(os.getenv("AUTHZ_INTROSPECT_TIMEOUT_SECONDS", "3.5"))
AUTHZ_CACHE_TTL_SECONDS = int(os.getenv("AUTHZ_CACHE_TTL_SECONDS", "60"))
AUTHZ_CACHE_MAXSIZE = int(os.getenv("AUTHZ_CACHE_MAXSIZE", "10000"))
# If strict, protected endpoints fail closed when Django introspection is unavailable.
AUTHZ_INTROSPECT_STRICT = os.getenv("AUTHZ_INTROSPECT_STRICT", "1") == "1"

# Rate limiting (Redis-based token bucket)
RATE_LIMIT_ENABLED = os.getenv("RATE_LIMIT_ENABLED", "1") == "1"
RATE_LIMIT_RPS = float(os.getenv("RATE_LIMIT_RPS", "5"))
RATE_LIMIT_BURST = int(os.getenv("RATE_LIMIT_BURST", "20"))
REDIS_URL = os.getenv("REDIS_URL", "")  # empty → Redis disabled, permissive fallback
# fail-open=1: allow requests when Redis is down (default for dev)
# fail-open=0: return 503 when Redis is down (recommended for prod)
_default_fail_open = "0" if APP_ENV == "production" else "1"
RATE_LIMIT_REDIS_FAIL_OPEN = os.getenv("RATE_LIMIT_REDIS_FAIL_OPEN", _default_fail_open) == "1"

# LLM providers. The OpenAI-compatible endpoint serves the assistant and the inflation explainer;
# the income advisor chat (/income/chat) can also use Gemini or Groq.
# INCOME_CHAT_PROVIDER: openai | gemini | groq | auto | fallback. CHART_EXPLAIN_PROVIDER is read
# as a legacy alias (the chart explainer it was named after has been removed).
INCOME_CHAT_PROVIDER = (
    os.getenv("INCOME_CHAT_PROVIDER") or os.getenv("CHART_EXPLAIN_PROVIDER") or "openai"
).strip().lower()
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
OPENAI_TIMEOUT_SECONDS = float(os.getenv("OPENAI_TIMEOUT_SECONDS", "20"))
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
GEMINI_BASE_URL = os.getenv("GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta")
GEMINI_TIMEOUT_SECONDS = float(os.getenv("GEMINI_TIMEOUT_SECONDS", "20"))
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_MODEL = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
GROQ_BASE_URL = os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1")
GROQ_TIMEOUT_SECONDS = float(os.getenv("GROQ_TIMEOUT_SECONDS", "20"))

# Platform assistant (floating chat widget; replaces the former AI Mentor). Calls only the
# OpenAI-compatible endpoint above (OPENAI_BASE_URL / OPENAI_API_KEY / OPENAI_MODEL).
# Quotas are in-process sliding windows: per signed-in user, per anonymous client IP, and a
# global per-minute cap across all clients.
ASSISTANT_USER_MAX_PER_HOUR = int(os.getenv("ASSISTANT_USER_MAX_PER_HOUR", "60"))
ASSISTANT_ANON_MAX_PER_HOUR = int(os.getenv("ASSISTANT_ANON_MAX_PER_HOUR", "10"))
ASSISTANT_MAX_PER_MINUTE = int(os.getenv("ASSISTANT_MAX_PER_MINUTE", "20"))
# Reasoning model: first attempt with this budget, one retry with twice the budget when the
# model stops on the token limit before producing a visible answer.
ASSISTANT_MAX_TOKENS = int(os.getenv("ASSISTANT_MAX_TOKENS", "3000"))
ASSISTANT_MAX_ATTEMPTS = int(os.getenv("ASSISTANT_MAX_ATTEMPTS", "2"))
ASSISTANT_HISTORY_LIMIT = int(os.getenv("ASSISTANT_HISTORY_LIMIT", "10"))

# Knowledge base (background notes for the assistant; relative to project root or absolute)
KNOWLEDGE_BASE_DIR = os.getenv(
    "KNOWLEDGE_BASE_DIR",
    str((_PROJECT_ROOT / "knowledge_base").resolve()),
)

# Inflation calibration (thesis module): offline monthly CPI snapshot.
# Default: <repo root>/scripts/thesis/data/snapshot.json
INFLATION_SNAPSHOT_PATH = os.getenv(
    "INFLATION_SNAPSHOT_PATH",
    str((_PROJECT_ROOT / "scripts" / "thesis" / "data" / "snapshot.json").resolve()),
)
# Second, later snapshot (IMF SDMX API) chained onto the first one at their overlap.
INFLATION_CONFIRMATORY_PATH = os.getenv(
    "INFLATION_CONFIRMATORY_PATH",
    str((_PROJECT_ROOT / "scripts" / "thesis" / "data" / "confirmatory.json").resolve()),
)

# Precomputed thesis benchmark served by /inflation/benchmark (built offline by
# scripts/thesis/build_demo_data.py). Default: app/data/thesis_benchmark.json
INFLATION_BENCHMARK_PATH = os.getenv(
    "INFLATION_BENCHMARK_PATH",
    str((_SERVICE_DIR / "app" / "data" / "thesis_benchmark.json").resolve()),
)
# Live LLM explanation endpoint: in-process cap (calls per minute, all clients) and token limit.
INFLATION_EXPLAIN_MAX_PER_MINUTE = int(os.getenv("INFLATION_EXPLAIN_MAX_PER_MINUTE", "20"))
INFLATION_EXPLAIN_MAX_TOKENS = int(os.getenv("INFLATION_EXPLAIN_MAX_TOKENS", "4000"))
