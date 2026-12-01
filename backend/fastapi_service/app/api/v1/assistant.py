"""POST /assistant/chat: the platform assistant (floating widget on every page).

Auth policy: the former AI Mentor required sign-in plus the accepted user agreement for every
call. The assistant keeps that as the full tier (``ASSISTANT_USER_MAX_PER_HOUR`` per user) but also
answers anonymous visitors with a small quota (``ASSISTANT_ANON_MAX_PER_HOUR`` per client IP), so
the demo works without the Django auth service. A missing, invalid or unverifiable token simply
falls back to the anonymous tier. A global per-minute cap protects the LLM budget.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from collections import deque
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, Field, field_validator, model_validator

from app.core import config
from app.deps import bearer_scheme, get_authz_context
from app.services import assistant
from app.services.authz import AuthzContext
from app.services.llm_client import ChatClient, OpenAICompatibleClient

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/assistant", tags=["assistant"])

MAX_MESSAGES = 12
MAX_MESSAGE_CHARS = 2000
MAX_TOTAL_CHARS = 12000
MAX_PAGE_STATE_CHARS = 4000
WINDOW_SECONDS = 3600.0


# ── Schemas ───────────────────────────────────────────────────────────────────


class AssistantMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1, max_length=MAX_MESSAGE_CHARS)


class AssistantPage(BaseModel):
    route: str = Field(..., min_length=1, max_length=200)
    title: Optional[str] = Field(default=None, max_length=200)
    language: str = Field(default="en", max_length=5)
    state: Optional[dict] = None

    @field_validator("state")
    @classmethod
    def _small_state(cls, v):
        if v is not None and len(json.dumps(v, ensure_ascii=False)) > MAX_PAGE_STATE_CHARS:
            raise ValueError(f"page state must be at most {MAX_PAGE_STATE_CHARS} characters of JSON")
        return v


class AssistantChatRequest(BaseModel):
    messages: list[AssistantMessage] = Field(..., min_length=1, max_length=MAX_MESSAGES)
    page: AssistantPage

    @model_validator(mode="after")
    def _shape(self):
        if self.messages[-1].role != "user":
            raise ValueError("the last message must come from the user")
        if sum(len(m.content) for m in self.messages) > MAX_TOTAL_CHARS:
            raise ValueError(f"conversation must be at most {MAX_TOTAL_CHARS} characters")
        return self


# ── Dependencies ──────────────────────────────────────────────────────────────


def get_assistant_client() -> ChatClient:
    """The proxy-backed client, or 503 when no key is configured (tests override this)."""
    if not config.OPENAI_API_KEY:
        raise HTTPException(
            status_code=503,
            detail="The assistant is not configured on this server (no LLM credentials).",
        )
    return OpenAICompatibleClient(
        max_tokens=config.ASSISTANT_MAX_TOKENS,
        timeout=max(30.0, config.OPENAI_TIMEOUT_SECONDS * 3),
        max_attempts=config.ASSISTANT_MAX_ATTEMPTS,
        temperature=0.2,
    )


def get_optional_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
) -> Optional[AuthzContext]:
    """Signed-in user with the accepted agreement, else None (anonymous tier)."""
    if not credentials or not credentials.credentials:
        return None
    try:
        ctx = get_authz_context(credentials.credentials)
    except HTTPException:
        return None
    return ctx if ctx.agreement_accepted else None


# ── Quotas (in-process sliding windows) ───────────────────────────────────────

_LOCK = threading.Lock()
_CLIENT_CALLS: dict[str, deque] = {}
_GLOBAL_CALLS: deque = deque()


def reset_quotas() -> None:
    with _LOCK:
        _CLIENT_CALLS.clear()
        _GLOBAL_CALLS.clear()


def _too_many(detail: str, retry: float) -> HTTPException:
    return HTTPException(status_code=429, detail=detail, headers={"Retry-After": str(max(1, int(retry)))})


def _take_quota(key: str, limit: int) -> int:
    """Record one call for ``key``; return the calls left in the window, or raise 429."""
    now = time.monotonic()
    with _LOCK:
        while _GLOBAL_CALLS and now - _GLOBAL_CALLS[0] > 60.0:
            _GLOBAL_CALLS.popleft()
        if len(_GLOBAL_CALLS) >= config.ASSISTANT_MAX_PER_MINUTE:
            raise _too_many("The assistant is busy. Try again in a minute.", 60 - (now - _GLOBAL_CALLS[0]))
        calls = _CLIENT_CALLS.setdefault(key, deque())
        while calls and now - calls[0] > WINDOW_SECONDS:
            calls.popleft()
        if len(calls) >= limit:
            raise _too_many(
                f"Assistant limit reached ({limit} questions per hour). Try again later"
                + (" or sign in for a larger quota." if key.startswith("ip:") else "."),
                WINDOW_SECONDS - (now - calls[0]),
            )
        calls.append(now)
        _GLOBAL_CALLS.append(now)
        if len(_CLIENT_CALLS) > 5000:  # drop idle clients so the dict cannot grow without bound
            for k in [k for k, v in _CLIENT_CALLS.items() if not v or now - v[-1] > WINDOW_SECONDS]:
                _CLIENT_CALLS.pop(k, None)
        return limit - len(calls)


# ── Route ─────────────────────────────────────────────────────────────────────


@router.post("/chat")
def assistant_chat(
    body: AssistantChatRequest,
    request: Request,
    client: ChatClient = Depends(get_assistant_client),
    user: Optional[AuthzContext] = Depends(get_optional_user),
):
    if user is not None:
        tier, key, limit = "user", f"user:{user.user_id}", config.ASSISTANT_USER_MAX_PER_HOUR
    else:
        host = request.client.host if request.client else "unknown"
        tier, key, limit = "anonymous", f"ip:{host}", config.ASSISTANT_ANON_MAX_PER_HOUR
    remaining = _take_quota(key, limit)

    language = assistant.normalize_language(body.page.language)
    t0 = time.monotonic()
    try:
        answer = assistant.answer(
            messages=[m.model_dump() for m in body.messages],
            route=body.page.route,
            page_title=body.page.title,
            page_state=body.page.state,
            language=language,
            signed_in=user is not None,
            client=client,
            history_limit=config.ASSISTANT_HISTORY_LIMIT,
            kb_dir=config.KNOWLEDGE_BASE_DIR,
        )
    except Exception as exc:  # network, proxy or model failure: never echo details (may contain URLs)
        logger.warning("assistant chat failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=503,
            detail="The assistant is temporarily unavailable. Try again later.",
        ) from None
    return {
        "answer": answer,
        "language": language,
        "model": config.OPENAI_MODEL,
        "seconds": round(time.monotonic() - t0, 1),
        "tier": tier,
        "quota": {"limit": limit, "remaining": remaining, "window_seconds": int(WINDOW_SECONDS)},
        "context": {"route": body.page.route, "title": body.page.title},
    }
