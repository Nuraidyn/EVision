import os
import warnings
from datetime import timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

# Load the project-root .env (and an optional service-level .env) the same way
# FastAPI does, so both services share DJANGO_SECRET_KEY (JWT signing) and the
# email settings. Real environment variables always win (override=False).
try:
    from dotenv import load_dotenv

    load_dotenv(BASE_DIR.parent.parent / ".env", override=False)
    load_dotenv(BASE_DIR / ".env", override=False)
except ImportError:  # python-dotenv is in requirements-django.txt
    pass

SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "dev-secret-key")
DEBUG = os.getenv("DJANGO_DEBUG", "0") == "1"

_INSECURE_DEFAULTS = {"dev-secret-key", "secret", "changeme", ""}
_APP_ENV = os.getenv("APP_ENV", "development")
if _APP_ENV == "production" and SECRET_KEY in _INSECURE_DEFAULTS:
    raise RuntimeError(
        "SECURITY: DJANGO_SECRET_KEY is set to an insecure default value. "
        "Set a strong random secret in your .env before running in production."
    )
if SECRET_KEY in _INSECURE_DEFAULTS:
    warnings.warn(
        "DJANGO_SECRET_KEY is using the insecure default 'dev-secret-key'. "
        "Set a real secret key via the DJANGO_SECRET_KEY environment variable.",
        stacklevel=1,
    )
ALLOWED_HOSTS = os.getenv("DJANGO_ALLOWED_HOSTS", "*").split(",")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "rest_framework_simplejwt",
    "rest_framework_simplejwt.token_blacklist",
    "core",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "config.simple_cors.SimpleCORSMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": os.getenv("DJANGO_DB_ENGINE", "django.db.backends.sqlite3"),
        "NAME": os.getenv("DJANGO_DB_NAME", BASE_DIR / "db.sqlite3"),
        "USER": os.getenv("DJANGO_DB_USER", ""),
        "PASSWORD": os.getenv("DJANGO_DB_PASSWORD", ""),
        "HOST": os.getenv("DJANGO_DB_HOST", ""),
        "PORT": os.getenv("DJANGO_DB_PORT", ""),
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
# STATICFILES_DIRS = [BASE_DIR / "static"]
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ── SimpleJWT ─────────────────────────────────────────────────────────────────
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=int(os.getenv("JWT_ACCESS_TTL_MINUTES", "15"))),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=int(os.getenv("JWT_REFRESH_TTL_DAYS", "7"))),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": False,
    "ALGORITHM": "HS256",
    "SIGNING_KEY": SECRET_KEY,
    "AUTH_HEADER_TYPES": ("Bearer",),
    "USER_ID_FIELD": "id",
    "USER_ID_CLAIM": "user_id",
    "TOKEN_OBTAIN_SERIALIZER": "core.tokens.CustomTokenObtainPairSerializer",
}

# ── Refresh-token cookie ───────────────────────────────────────────────────────
# The refresh token is issued as an httpOnly cookie scoped to /api/auth/.
# The access token is returned in the JSON body only (in-memory on the client).
REFRESH_COOKIE_NAME = os.getenv("REFRESH_COOKIE_NAME", "ewp_refresh")
REFRESH_COOKIE_PATH = "/api/auth/"
REFRESH_COOKIE_HTTPONLY = True
REFRESH_COOKIE_SAMESITE = os.getenv("REFRESH_COOKIE_SAMESITE", "Lax")
# Secure=True requires HTTPS; set to False only in local dev.
REFRESH_COOKIE_SECURE = _APP_ENV == "production"
REFRESH_COOKIE_MAX_AGE = int(os.getenv("JWT_REFRESH_TTL_DAYS", "7")) * 24 * 60 * 60

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.IsAuthenticatedOrReadOnly",
    ),
    "DEFAULT_THROTTLE_CLASSES": (
        "rest_framework.throttling.ScopedRateThrottle",
    ),
    "DEFAULT_THROTTLE_RATES": {
        # Protect login/register from brute-force / abuse
        "auth": os.getenv("DJANGO_THROTTLE_AUTH", "20/min"),
        # Protect agreement acceptance endpoint from spam
        "agreements": os.getenv("DJANGO_THROTTLE_AGREEMENTS", "60/min"),
        # Prevent verification email flooding
        "resend_verification": os.getenv("DJANGO_THROTTLE_RESEND", "3/hour"),
        # Prevent password reset email flooding
        "forgot_password": os.getenv("DJANGO_THROTTLE_FORGOT_PASSWORD", "5/hour"),
    },
}

# ── Email ────────────────────────────────────────────────────────────────────
# EMAIL_BACKEND accepts a short alias (smtp | console | file | locmem) or a
# full dotted path. Default: console.
#
# Development (APP_ENV=development or DJANGO_DEBUG=1): console and file are
# both written to EMAIL_FILE_PATH (default backend/django_service/sent_emails/,
# gitignored), one .log file per email, so password-reset and verification
# links can be opened without an SMTP server. Set EMAIL_DEV_TO_FILE=0 to keep
# the plain console backend.
#
# Production: EMAIL_BACKEND=smtp plus EMAIL_HOST / EMAIL_PORT / EMAIL_USE_TLS
# (or EMAIL_USE_SSL) / EMAIL_HOST_USER / EMAIL_HOST_PASSWORD /
# DEFAULT_FROM_EMAIL (see .env.example).
_EMAIL_BACKEND_ALIASES = {
    "smtp": "django.core.mail.backends.smtp.EmailBackend",
    "console": "django.core.mail.backends.console.EmailBackend",
    "file": "django.core.mail.backends.filebased.EmailBackend",
    "filebased": "django.core.mail.backends.filebased.EmailBackend",
    "locmem": "django.core.mail.backends.locmem.EmailBackend",
}
_email_backend_raw = (os.getenv("EMAIL_BACKEND", "") or "console").strip()
EMAIL_BACKEND = _EMAIL_BACKEND_ALIASES.get(_email_backend_raw.lower(), _email_backend_raw)
EMAIL_FILE_PATH = os.getenv("EMAIL_FILE_PATH", "") or str(BASE_DIR / "sent_emails")
_IS_DEV = _APP_ENV == "development" or DEBUG
if (
    _IS_DEV
    and os.getenv("EMAIL_DEV_TO_FILE", "1") == "1"
    and EMAIL_BACKEND == _EMAIL_BACKEND_ALIASES["console"]
):
    EMAIL_BACKEND = _EMAIL_BACKEND_ALIASES["file"]
if _APP_ENV == "production" and EMAIL_BACKEND != _EMAIL_BACKEND_ALIASES["smtp"]:
    warnings.warn(
        "EMAIL_BACKEND is not SMTP in production: password-reset and verification "
        "emails will not reach users. Set EMAIL_BACKEND=smtp and the EMAIL_* keys.",
        stacklevel=1,
    )
EMAIL_HOST = os.getenv("EMAIL_HOST", "") or "smtp.gmail.com"
EMAIL_PORT = int(os.getenv("EMAIL_PORT", "") or "587")
EMAIL_USE_SSL = os.getenv("EMAIL_USE_SSL", "0") == "1"
# TLS and SSL are mutually exclusive in Django; SSL wins when both are set.
EMAIL_USE_TLS = (os.getenv("EMAIL_USE_TLS", "") or "1") == "1" and not EMAIL_USE_SSL
EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")
EMAIL_TIMEOUT = int(os.getenv("EMAIL_TIMEOUT", "") or "10")
DEFAULT_FROM_EMAIL = os.getenv("DEFAULT_FROM_EMAIL", "") or "noreply@evision.app"

# ── Email verification ────────────────────────────────────────────────────────
# URL used to build the verification link sent to the user's inbox.
FRONTEND_URL = (os.getenv("FRONTEND_URL", "") or "http://localhost:5173").rstrip("/")
EMAIL_VERIFICATION_TTL_HOURS = int(os.getenv("EMAIL_VERIFICATION_TTL_HOURS", "24"))
PASSWORD_RESET_TTL_MINUTES = int(os.getenv("PASSWORD_RESET_TTL_MINUTES", "60"))

# ── Google OAuth2 ─────────────────────────────────────────────────────────────
GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "")

CORS_ALLOW_ALL_ORIGINS = os.getenv("DJANGO_CORS_ALLOW_ALL", "0") == "1"
CORS_ALLOWED_ORIGINS = [
    origin
    for origin in os.getenv(
        "DJANGO_CORS_ALLOWED_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173",
    ).split(",")
    if origin
]
