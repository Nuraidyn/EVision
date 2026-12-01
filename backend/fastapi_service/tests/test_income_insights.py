"""
Tests for POST /api/v1/income/chat (income advisor chat) and its profile schema.

Groups:
  TestRequestValidation  — Pydantic validation of the income profile
  TestProviderSelection  — openai / gemini / groq / fallback routing
  TestEndpointContract   — API response shape and HTTP codes
"""
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db import Base, get_db
from app.deps import get_authz_context
from app.schemas import IncomeChatRequest, IncomeInsightsRequest
from app.services.authz import AuthzContext
from app.services.income_insights import _resolve_provider, generate_income_chat

import app.models            # noqa: F401
import app.models_ingestion  # noqa: F401


# ── shared fixtures ──────────────────────────────────────────────────────────

_VALID_PAYLOAD = {
    "age": 30,
    "country": "Kazakhstan",
    "profession": "Software Engineer",
    "experience_years": 5,
    "monthly_income": 3000.0,
    "monthly_expenses": 1800.0,
    "yearly_growth_percent": 10.0,
    "currency": "USD",
    "comparison_countries": ["Germany", "Canada"],
    "period_years": 1,
    "inflation_adjusted": False,
}

_VALID_REQ = IncomeInsightsRequest(**_VALID_PAYLOAD)

_CHAT_PAYLOAD = {
    "profile": _VALID_PAYLOAD,
    "messages": [{"role": "user", "content": "How can I save more?"}],
    "language": "en",
}

_CHAT_REQ = IncomeChatRequest(**_CHAT_PAYLOAD)


def _make_client():
    import tempfile, os
    from app.main import app

    tmp = tempfile.TemporaryDirectory()
    engine = create_engine(
        f"sqlite:///{os.path.join(tmp.name, 'test.db')}",
        future=True,
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def _db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    def _admin():
        return AuthzContext(user_id=1, role="admin", agreement_accepted=True)

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_authz_context] = _admin
    return TestClient(app), app, engine, tmp


# ── TestRequestValidation ────────────────────────────────────────────────────

class TestRequestValidation(unittest.TestCase):
    def test_valid_payload_accepted(self):
        req = IncomeInsightsRequest(**_VALID_PAYLOAD)
        self.assertEqual(req.age, 30)

    def test_age_below_minimum_rejected(self):
        from pydantic import ValidationError
        with self.assertRaises(ValidationError):
            IncomeInsightsRequest(**{**_VALID_PAYLOAD, "age": 10})

    def test_age_above_maximum_rejected(self):
        from pydantic import ValidationError
        with self.assertRaises(ValidationError):
            IncomeInsightsRequest(**{**_VALID_PAYLOAD, "age": 150})

    def test_negative_income_rejected(self):
        from pydantic import ValidationError
        with self.assertRaises(ValidationError):
            IncomeInsightsRequest(**{**_VALID_PAYLOAD, "monthly_income": -100})

    def test_negative_expenses_rejected(self):
        from pydantic import ValidationError
        with self.assertRaises(ValidationError):
            IncomeInsightsRequest(**{**_VALID_PAYLOAD, "monthly_expenses": -50})

    def test_growth_above_100_rejected(self):
        from pydantic import ValidationError
        with self.assertRaises(ValidationError):
            IncomeInsightsRequest(**{**_VALID_PAYLOAD, "yearly_growth_percent": 200})

    def test_period_years_out_of_range_rejected(self):
        from pydantic import ValidationError
        with self.assertRaises(ValidationError):
            IncomeInsightsRequest(**{**_VALID_PAYLOAD, "period_years": 10})

    def test_empty_profession_rejected(self):
        from pydantic import ValidationError
        with self.assertRaises(ValidationError):
            IncomeInsightsRequest(**{**_VALID_PAYLOAD, "profession": ""})

    def test_defaults_applied(self):
        minimal = {k: v for k, v in _VALID_PAYLOAD.items()
                   if k not in ("currency", "comparison_countries", "period_years", "inflation_adjusted")}
        req = IncomeInsightsRequest(**minimal)
        self.assertEqual(req.currency, "USD")
        self.assertEqual(req.comparison_countries, [])
        self.assertEqual(req.period_years, 1)
        self.assertFalse(req.inflation_adjusted)


# ── TestProviderSelection ────────────────────────────────────────────────────

_SVC = "app.services.income_insights"


class TestProviderSelection(unittest.TestCase):
    def test_auto_prefers_groq_then_gemini_then_openai(self):
        with patch(f"{_SVC}.INCOME_CHAT_PROVIDER", "auto"),              patch(f"{_SVC}.GROQ_API_KEY", ""), patch(f"{_SVC}.GEMINI_API_KEY", "g"),              patch(f"{_SVC}.OPENAI_API_KEY", "o"):
            self.assertEqual(_resolve_provider(), "gemini")
        with patch(f"{_SVC}.INCOME_CHAT_PROVIDER", "auto"),              patch(f"{_SVC}.GROQ_API_KEY", ""), patch(f"{_SVC}.GEMINI_API_KEY", ""),              patch(f"{_SVC}.OPENAI_API_KEY", ""):
            self.assertEqual(_resolve_provider(), "fallback")

    def test_explicit_fallback_returns_localized_fallback(self):
        with patch(f"{_SVC}._resolve_provider", return_value="fallback"):
            ru = generate_income_chat(IncomeChatRequest(**{**_CHAT_PAYLOAD, "language": "ru"}))
        self.assertEqual(ru.provider, "fallback")
        self.assertIn("офлайн", ru.reply)

    def test_openai_key_present_calls_openai(self):
        with patch(f"{_SVC}._resolve_provider", return_value="openai"),              patch(f"{_SVC}.OPENAI_API_KEY", "sk-test"),              patch.dict(f"{_SVC}._CHAT_CALL_FNS", {"openai": lambda system, messages: "Save 10%."}):
            result = generate_income_chat(_CHAT_REQ)
        self.assertEqual(result.provider, "openai")
        self.assertEqual(result.reply, "Save 10%.")

    def test_system_prompt_carries_profile_numbers(self):
        captured = {}

        def fake(system, messages):
            captured["system"], captured["messages"] = system, messages
            return "ok"

        with patch(f"{_SVC}._resolve_provider", return_value="groq"),              patch(f"{_SVC}.GROQ_API_KEY", "k"),              patch.dict(f"{_SVC}._CHAT_CALL_FNS", {"groq": fake}):
            generate_income_chat(_CHAT_REQ)
        self.assertIn("Software Engineer", captured["system"])
        self.assertIn("1200", captured["system"])  # monthly savings 3000 - 1800
        self.assertEqual(captured["messages"][0]["role"], "user")

    def test_no_key_returns_fallback(self):
        with patch(f"{_SVC}._resolve_provider", return_value="openai"),              patch(f"{_SVC}.OPENAI_API_KEY", ""):
            result = generate_income_chat(_CHAT_REQ)
        self.assertEqual(result.provider, "fallback")

    def test_llm_exception_falls_back(self):
        def boom(system, messages):
            raise RuntimeError("timeout")

        with patch(f"{_SVC}._resolve_provider", return_value="openai"),              patch(f"{_SVC}.OPENAI_API_KEY", "sk-test"),              patch.dict(f"{_SVC}._CHAT_CALL_FNS", {"openai": boom}):
            result = generate_income_chat(_CHAT_REQ)
        self.assertEqual(result.provider, "fallback")


# ── TestEndpointContract ─────────────────────────────────────────────────────

class TestEndpointContract(unittest.TestCase):
    def setUp(self):
        self.client, self.app, self.engine, self.tmp = _make_client()

    def tearDown(self):
        self.client.close()
        self.app.dependency_overrides.clear()
        Base.metadata.drop_all(bind=self.engine)
        self.engine.dispose()
        self.tmp.cleanup()

    def test_valid_request_returns_reply_and_provider(self):
        with patch(f"{_SVC}._resolve_provider", return_value="fallback"):
            r = self.client.post("/api/v1/income/chat", json=_CHAT_PAYLOAD)
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["provider"], "fallback")
        self.assertTrue(body["reply"])

    def test_invalid_profile_returns_422(self):
        bad = {**_CHAT_PAYLOAD, "profile": {**_VALID_PAYLOAD, "age": 5}}
        r = self.client.post("/api/v1/income/chat", json=bad)
        self.assertEqual(r.status_code, 422)

    def test_empty_messages_returns_422(self):
        r = self.client.post("/api/v1/income/chat", json={**_CHAT_PAYLOAD, "messages": []})
        self.assertEqual(r.status_code, 422)

    def test_bad_role_returns_422(self):
        bad = {**_CHAT_PAYLOAD, "messages": [{"role": "system", "content": "x"}]}
        r = self.client.post("/api/v1/income/chat", json=bad)
        self.assertEqual(r.status_code, 422)

    def test_unauthenticated_returns_200(self):
        # The income advisor chat is a public endpoint — no auth required.
        from app.main import app
        app.dependency_overrides.clear()
        client = TestClient(app)
        with patch(f"{_SVC}._resolve_provider", return_value="fallback"):
            r = client.post("/api/v1/income/chat", json=_CHAT_PAYLOAD)
        self.assertEqual(r.status_code, 200)

    def test_removed_insights_endpoint_is_gone(self):
        r = self.client.post("/api/v1/income/insights", json=_VALID_PAYLOAD)
        self.assertIn(r.status_code, {404, 405})


if __name__ == "__main__":
    unittest.main()
