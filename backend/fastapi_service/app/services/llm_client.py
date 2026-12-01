"""Shared client for the OpenAI-compatible chat endpoint (the LiteLLM proxy).

All new LLM features call the model through this module: OPENAI_BASE_URL, OPENAI_API_KEY and
OPENAI_MODEL from app.core.config. The configured model is a reasoning model, so:

* the visible answer may arrive wrapped after a ``<think>...</think>`` block, which is stripped;
* the model can spend the whole ``max_tokens`` budget on thinking and return empty content with
  ``finish_reason == "length"``; the call is then retried with a doubled budget, up to
  ``max_attempts`` calls in total.

Any object with ``chat(messages) -> str`` (or ``complete(system, user) -> str``) can stand in for
this client in tests, so no test makes a real network call.
"""
from __future__ import annotations

import re
from typing import Protocol

_THINK_BLOCK = re.compile(r"<think>.*?</think>", flags=re.S)


class ChatClient(Protocol):
    def chat(self, messages: list[dict]) -> str: ...


def strip_reasoning(text: str) -> str:
    """Remove ``<think>`` blocks; an unterminated block means no visible answer was produced."""
    text = _THINK_BLOCK.sub("", text or "").strip()
    if text.startswith("<think>"):
        return ""
    return text


def is_configured() -> bool:
    from app.core import config

    return bool(config.OPENAI_API_KEY)


class OpenAICompatibleClient:
    """POST {OPENAI_BASE_URL}/chat/completions with the configured key and model."""

    def __init__(
        self,
        max_tokens: int = 8000,
        timeout: float = 300.0,
        max_attempts: int = 3,
        temperature: float = 0.0,
    ) -> None:
        self.max_tokens = max_tokens
        self.timeout = timeout
        self.max_attempts = max(1, max_attempts)  # 1 = never raise the token budget
        self.temperature = temperature

    def chat(self, messages: list[dict]) -> str:
        import httpx

        from app.core import config

        if not config.OPENAI_API_KEY:
            raise RuntimeError("OPENAI_API_KEY is not configured")
        budget = self.max_tokens
        finish = None
        for _ in range(self.max_attempts):
            r = httpx.post(
                f"{config.OPENAI_BASE_URL.rstrip('/')}/chat/completions",
                headers={"Authorization": f"Bearer {config.OPENAI_API_KEY}"},
                json={
                    "model": config.OPENAI_MODEL,
                    "messages": messages,
                    "temperature": self.temperature,
                    "max_tokens": budget,
                },
                timeout=self.timeout,
            )
            r.raise_for_status()
            choice = r.json()["choices"][0]
            finish = choice.get("finish_reason")
            text = strip_reasoning((choice.get("message") or {}).get("content") or "")
            if text and finish != "length":
                return text
            if finish != "length":
                break
            budget *= 2
        raise RuntimeError(f"LLM returned no usable answer (finish_reason={finish}, max_tokens={budget})")

    def complete(self, system_prompt: str, user_prompt: str) -> str:
        return self.chat(
            [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}]
        )
