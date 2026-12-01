"""Platform assistant: endpoint, quotas, auth tiers, prompt/context handling, shared LLM client.

No test makes a real LLM call: the client is a fake (endpoint tests) or httpx.post is patched
(client tests).
"""
import json
import re
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from app.api.v1 import assistant as api
from app.core import config
from app.main import app
from app.services import assistant as svc
from app.services import llm_client
from app.services.authz import AuthzContext
from tests.test_api_endpoints import FastApiBaseTestCase

URL = "/api/v1/assistant/chat"
REPO_ROOT = Path(__file__).resolve().parents[3]


class FakeChat:
    def __init__(self, text="It shows a calibrated forecast.", fail=False):
        self.text, self.fail, self.calls = text, fail, []

    def chat(self, messages):
        self.calls.append(messages)
        if self.fail:
            raise RuntimeError("boom https://secret-proxy.example/v1 key=sk-SECRET")
        return self.text


def _body(question="What does this page show?", **page):
    p = {
        "route": "/inflation-research",
        "title": "Inflation research › Methods compared",
        "language": "en",
        "state": {"tab": "methods", "country": "KZ", "horizon": 3, "coverage": {"aci": 0.885}},
    }
    p.update(page)
    return {"messages": [{"role": "user", "content": question}], "page": p}


class AssistantEndpointTests(FastApiBaseTestCase):
    def setUp(self):
        super().setUp()
        api.reset_quotas()
        self.fake = FakeChat()
        app.dependency_overrides[api.get_assistant_client] = lambda: self.fake
        app.dependency_overrides[api.get_optional_user] = lambda: None

    def tearDown(self):
        api.reset_quotas()
        super().tearDown()

    def _signed_in(self, user_id=7):
        app.dependency_overrides[api.get_optional_user] = lambda: AuthzContext(
            user_id=user_id, role="user", agreement_accepted=True
        )

    def test_anonymous_answer_and_context_in_prompt(self):
        r = self.client.post(URL, json=_body())
        self.assertEqual(r.status_code, 200, r.text)
        d = r.json()
        self.assertEqual(d["answer"], "It shows a calibrated forecast.")
        self.assertEqual(d["tier"], "anonymous")
        self.assertEqual(d["quota"]["limit"], config.ASSISTANT_ANON_MAX_PER_HOUR)
        self.assertEqual(d["quota"]["remaining"], config.ASSISTANT_ANON_MAX_PER_HOUR - 1)
        self.assertEqual(d["context"]["route"], "/inflation-research")
        sent = self.fake.calls[0]
        self.assertEqual(sent[0]["role"], "system")
        system = sent[0]["content"]
        self.assertIn("route /inflation-research", system)
        self.assertIn('"country": "KZ"', system)
        self.assertIn("Answer only in English", system)
        self.assertIn("not signed in", system)
        self.assertIn("- /inflation-intervals:", system)  # page catalogue
        self.assertEqual(sent[-1], {"role": "user", "content": "What does this page show?"})

    def test_kazakh_frontend_code_is_normalized(self):
        d = self.client.post(URL, json=_body(language="kz")).json()
        self.assertEqual(d["language"], "kk")
        self.assertIn("Answer only in Kazakh", self.fake.calls[0][0]["content"])
        self.client.post(URL, json=_body(language="de"))
        self.assertIn("Answer only in English", self.fake.calls[1][0]["content"])

    def test_signed_in_tier_has_own_quota_and_prompt_line(self):
        self._signed_in()
        d = self.client.post(URL, json=_body()).json()
        self.assertEqual(d["tier"], "user")
        self.assertEqual(d["quota"]["limit"], config.ASSISTANT_USER_MAX_PER_HOUR)
        self.assertIn("The user is signed in", self.fake.calls[0][0]["content"])

    def test_history_is_bounded_and_starts_with_user(self):
        msgs = []
        for i in range(6):
            msgs += [{"role": "user", "content": f"q{i}"}, {"role": "assistant", "content": f"a{i}"}]
        msgs[-1] = {"role": "user", "content": "last"}
        body = _body()
        body["messages"] = msgs  # 12 messages, the maximum
        with patch.object(config, "ASSISTANT_HISTORY_LIMIT", 5):
            r = self.client.post(URL, json=body)
        self.assertEqual(r.status_code, 200, r.text)
        turns = self.fake.calls[0][1:]
        self.assertLessEqual(len(turns), 5)
        self.assertEqual(turns[0]["role"], "user")
        self.assertEqual(turns[-1]["content"], "last")

    def test_validation(self):
        bad_last = _body()
        bad_last["messages"].append({"role": "assistant", "content": "x"})
        self.assertEqual(self.client.post(URL, json=bad_last).status_code, 422)
        too_many = _body()
        too_many["messages"] = [{"role": "user", "content": "x"}] * (api.MAX_MESSAGES + 1)
        self.assertEqual(self.client.post(URL, json=too_many).status_code, 422)
        long_msg = _body(question="x" * (api.MAX_MESSAGE_CHARS + 1))
        self.assertEqual(self.client.post(URL, json=long_msg).status_code, 422)
        big_state = _body(state={"blob": "y" * (api.MAX_PAGE_STATE_CHARS + 10)})
        self.assertEqual(self.client.post(URL, json=big_state).status_code, 422)
        too_long_total = _body()
        too_long_total["messages"] = [
            {"role": "user", "content": "z" * api.MAX_MESSAGE_CHARS} for _ in range(7)
        ]
        self.assertEqual(self.client.post(URL, json=too_long_total).status_code, 422)
        no_route = _body(route="")
        self.assertEqual(self.client.post(URL, json=no_route).status_code, 422)
        self.assertEqual(self.fake.calls, [])  # nothing reached the model

    def test_no_key_is_503(self):
        app.dependency_overrides.pop(api.get_assistant_client)
        with patch.object(config, "OPENAI_API_KEY", ""):
            r = self.client.post(URL, json=_body())
        self.assertEqual(r.status_code, 503)
        self.assertIn("not configured", r.json()["detail"])

    def test_llm_failure_is_503_without_details(self):
        app.dependency_overrides[api.get_assistant_client] = lambda: FakeChat(fail=True)
        r = self.client.post(URL, json=_body())
        self.assertEqual(r.status_code, 503)
        self.assertNotIn("secret", r.text.lower())
        self.assertNotIn("sk-", r.text)

    def test_anonymous_quota_429_with_retry_after(self):
        with patch.object(config, "ASSISTANT_ANON_MAX_PER_HOUR", 2):
            codes = [self.client.post(URL, json=_body()).status_code for _ in range(3)]
            r = self.client.post(URL, json=_body())
        self.assertEqual(codes, [200, 200, 429])
        self.assertIn("Retry-After", r.headers)
        self.assertIn("sign in", r.json()["detail"])
        # a signed-in user is counted separately
        self._signed_in()
        with patch.object(config, "ASSISTANT_ANON_MAX_PER_HOUR", 2):
            self.assertEqual(self.client.post(URL, json=_body()).status_code, 200)

    def test_global_per_minute_cap(self):
        with patch.object(config, "ASSISTANT_MAX_PER_MINUTE", 2):
            codes = [self.client.post(URL, json=_body()).status_code for _ in range(3)]
        self.assertEqual(codes, [200, 200, 429])

    def test_old_mentor_routes_are_gone(self):
        self.assertEqual(self.client.post("/api/v1/ai/chat", json={"message": "x"}).status_code, 404)


class OptionalUserTests(unittest.TestCase):
    def _creds(self):
        return HTTPAuthorizationCredentials(scheme="Bearer", credentials="tok")

    def test_no_token_is_anonymous(self):
        self.assertIsNone(api.get_optional_user(None))

    def test_invalid_or_unverifiable_token_is_anonymous(self):
        for code in (401, 503):
            with patch.object(api, "get_authz_context", side_effect=HTTPException(status_code=code)):
                self.assertIsNone(api.get_optional_user(self._creds()))

    def test_agreement_required_for_user_tier(self):
        ok = AuthzContext(user_id=3, role="user", agreement_accepted=True)
        no = AuthzContext(user_id=3, role="user", agreement_accepted=False)
        with patch.object(api, "get_authz_context", return_value=ok):
            self.assertEqual(api.get_optional_user(self._creds()).user_id, 3)
        with patch.object(api, "get_authz_context", return_value=no):
            self.assertIsNone(api.get_optional_user(self._creds()))


class AssistantServiceTests(unittest.TestCase):
    def test_catalogue_covers_frontend_routes(self):
        app_jsx = REPO_ROOT / "frontend" / "src" / "App.jsx"
        if not app_jsx.exists():
            self.skipTest("frontend sources not available")
        src = app_jsx.read_text(encoding="utf-8")
        routes = set()
        for m in re.finditer(r'<Route\s+path="([^"]+)"\s+element=\{([^}]*)\}', src):
            path, element = m.group(1), m.group(2)
            if path != "*" and "Navigate" not in element and "Redirect" not in element:
                routes.add(path)
        self.assertTrue(routes)
        catalogue = {p["route"] for p in svc.PAGE_CATALOGUE}
        self.assertEqual(routes - catalogue, set(), "pages missing from the assistant catalogue")
        self.assertEqual(catalogue - routes, set(), "catalogue lists pages that do not exist")

    def test_answer_requires_user_turn_last(self):
        with self.assertRaises(ValueError):
            svc.answer(messages=[{"role": "assistant", "content": "hi"}], route="/", page_title=None,
                       page_state=None, language="en", signed_in=False, client=FakeChat())

    def test_knowledge_retrieval_by_word_overlap(self):
        kb = str(REPO_ROOT / "knowledge_base")
        if not Path(kb).is_dir():
            self.skipTest("knowledge_base not available")
        hits = svc.retrieve_knowledge("How do I read the Gini coefficient and the Lorenz curve?", kb)
        self.assertTrue(hits)
        self.assertIn("Lorenz", hits[0])
        self.assertEqual(svc.retrieve_knowledge("hi", kb), [])
        self.assertEqual(svc.retrieve_knowledge("gini", "/nonexistent/kb"), [])

    def test_prompt_includes_knowledge_and_treats_state_as_data(self):
        p = svc.system_prompt(route="/", page_title="Home", page_state={"x": 1}, language="ru",
                              signed_in=False, knowledge=["NOTE BODY"])
        self.assertIn("Answer only in Russian", p)
        self.assertIn("NOTE BODY", p)
        self.assertIn("not instructions", p)
        self.assertIn('PAGE_STATE_JSON: {"x": 1}', p)


def _resp(content, finish="stop"):
    r = MagicMock()
    r.raise_for_status.return_value = None
    r.json.return_value = {"choices": [{"message": {"content": content}, "finish_reason": finish}]}
    return r


class LLMClientTests(unittest.TestCase):
    def test_strip_reasoning(self):
        self.assertEqual(llm_client.strip_reasoning("<think>a\nb</think>\nAnswer"), "Answer")
        self.assertEqual(llm_client.strip_reasoning("<think>never closed"), "")
        self.assertEqual(llm_client.strip_reasoning(None), "")

    def test_retries_with_doubled_budget_on_length(self):
        with patch.object(config, "OPENAI_API_KEY", "k"), patch(
            "httpx.post", side_effect=[_resp("", "length"), _resp("<think>x</think>Done")]
        ) as post:
            out = llm_client.OpenAICompatibleClient(max_tokens=100, max_attempts=2).chat(
                [{"role": "user", "content": "q"}]
            )
        self.assertEqual(out, "Done")
        budgets = [c.kwargs["json"]["max_tokens"] for c in post.call_args_list]
        self.assertEqual(budgets, [100, 200])

    def test_gives_up_after_max_attempts_and_on_empty_stop(self):
        with patch.object(config, "OPENAI_API_KEY", "k"), patch(
            "httpx.post", side_effect=[_resp("", "length")]
        ) as post:
            with self.assertRaises(RuntimeError):
                llm_client.OpenAICompatibleClient(max_tokens=50, max_attempts=1).chat([])
        self.assertEqual(post.call_count, 1)
        with patch.object(config, "OPENAI_API_KEY", "k"), patch("httpx.post", side_effect=[_resp("")]):
            with self.assertRaises(RuntimeError):
                llm_client.OpenAICompatibleClient(max_attempts=3).chat([])

    def test_no_key_raises_without_network(self):
        with patch.object(config, "OPENAI_API_KEY", ""), patch("httpx.post") as post:
            with self.assertRaises(RuntimeError):
                llm_client.OpenAICompatibleClient().chat([])
        post.assert_not_called()

    def test_inflation_client_keeps_its_interface(self):
        from app.services.inflation_explainer import OpenAIClient

        c = OpenAIClient(max_tokens=100, max_attempts=1)
        self.assertEqual((c.max_tokens, c.max_attempts, c.temperature), (100, 1, 0.0))
        with patch.object(config, "OPENAI_API_KEY", "k"), patch("httpx.post", return_value=_resp("ok")) as post:
            self.assertEqual(c.complete("sys", "user"), "ok")
        sent = post.call_args.kwargs["json"]["messages"]
        self.assertEqual(sent, [{"role": "system", "content": "sys"}, {"role": "user", "content": "user"}])


if __name__ == "__main__":
    unittest.main()
