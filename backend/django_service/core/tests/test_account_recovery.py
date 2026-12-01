"""
End-to-end account recovery tests (forgot -> email -> reset -> login), plus
resend-verification and the password rules shared with registration.

Emails go to Django's locmem outbox; links are parsed out of the body exactly
as a user would copy them.
"""
import re
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient
from rest_framework.throttling import ScopedRateThrottle

from core.emails import build_email, language_from_request
from core.models import EmailVerificationToken, PasswordResetToken

User = get_user_model()

FRONTEND = "http://frontend.test:5173"

SETTINGS = {
    "EMAIL_BACKEND": "django.core.mail.backends.locmem.EmailBackend",
    "FRONTEND_URL": FRONTEND,
    "DEFAULT_FROM_EMAIL": "noreply@evision.test",
    "PASSWORD_RESET_TTL_MINUTES": 60,
    "REST_FRAMEWORK": {
        "DEFAULT_AUTHENTICATION_CLASSES": (
            "rest_framework_simplejwt.authentication.JWTAuthentication",
        ),
        "DEFAULT_PERMISSION_CLASSES": (
            "rest_framework.permissions.IsAuthenticatedOrReadOnly",
        ),
        "DEFAULT_THROTTLE_CLASSES": [],
        "DEFAULT_THROTTLE_RATES": {},
    },
}

RESET_LINK = re.compile(re.escape(FRONTEND) + r"/reset-password\?token=([0-9a-f-]{36})")
VERIFY_LINK = re.compile(re.escape(FRONTEND) + r"/verify-email\?token=([0-9a-f-]{36})")


def _make_user(username="alice", email="alice@example.com", password="OldPass123!", verified=True):
    user = User.objects.create_user(username=username, email=email, password=password)
    profile = user.profile
    profile.is_email_verified = verified
    profile.save(update_fields=["is_email_verified"])
    return user


@override_settings(**SETTINGS)
class RecoveryFlowTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.user = _make_user()

    def _forgot(self, email, **extra):
        return self.client.post(reverse("forgot_password"), {"email": email}, format="json", **extra)

    def _reset(self, token, password):
        return self.client.post(
            reverse("reset_password"), {"token": token, "new_password": password}, format="json"
        )

    def _login(self, username, password):
        return self.client.post(
            reverse("token"), {"username": username, "password": password}, format="json"
        )

    def _token_from_last_email(self):
        match = RESET_LINK.search(mail.outbox[-1].body)
        self.assertIsNotNone(match, "reset email must contain FRONTEND_URL/reset-password?token=")
        return match.group(1)

    def test_full_flow_forgot_email_reset_login(self):
        resp = self._forgot("alice@example.com")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["alice@example.com"])
        self.assertIn("alice", mail.outbox[0].body)  # username reminder

        token = self._token_from_last_email()
        self.assertTrue(PasswordResetToken.objects.filter(token=token, user=self.user).exists())

        resp = self._reset(token, "BrandNew#2026")
        self.assertEqual(resp.status_code, 200)

        self.assertEqual(self._login("alice", "OldPass123!").status_code, 401)
        resp = self._login("alice", "BrandNew#2026")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("access", resp.data)

    def test_token_is_single_use(self):
        self._forgot("alice@example.com")
        token = self._token_from_last_email()
        self.assertEqual(self._reset(token, "BrandNew#2026").status_code, 200)
        resp = self._reset(token, "Another#2026x")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.data["code"], "already_used")

    def test_reset_invalidates_other_outstanding_links(self):
        self._forgot("alice@example.com")
        first = self._token_from_last_email()
        self._forgot("alice@example.com")
        second = self._token_from_last_email()
        self.assertNotEqual(first, second)
        self.assertEqual(self._reset(second, "BrandNew#2026").status_code, 200)
        resp = self._reset(first, "Another#2026x")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.data["code"], "already_used")

    def test_expired_token_rejected(self):
        self._forgot("alice@example.com")
        token = self._token_from_last_email()
        from datetime import timedelta

        from django.utils import timezone

        PasswordResetToken.objects.filter(token=token).update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )
        resp = self._reset(token, "BrandNew#2026")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.data["code"], "expired")
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("OldPass123!"))

    def test_no_user_enumeration(self):
        known = self._forgot("alice@example.com")
        unknown = self._forgot("nobody@example.com")
        malformed = self._forgot("not-an-email")
        self.assertEqual(known.status_code, unknown.status_code)
        self.assertEqual(known.status_code, malformed.status_code)
        self.assertEqual(known.data, unknown.data)
        self.assertEqual(known.data, malformed.data)
        self.assertEqual(len(mail.outbox), 1)  # only the real account got mail

    def test_email_lookup_is_case_insensitive(self):
        self._forgot("ALICE@Example.COM")
        self.assertEqual(len(mail.outbox), 1)

    def test_duplicate_emails_do_not_crash_and_each_account_gets_a_link(self):
        _make_user(username="alice2", email="alice@example.com")
        resp = self._forgot("alice@example.com")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(mail.outbox), 2)
        bodies = " ".join(m.body for m in mail.outbox)
        self.assertIn("alice2", bodies)

    def test_inactive_user_gets_no_email(self):
        self.user.is_active = False
        self.user.save(update_fields=["is_active"])
        self.assertEqual(self._forgot("alice@example.com").status_code, 200)
        self.assertEqual(len(mail.outbox), 0)

    def test_weak_password_returns_code_and_messages(self):
        self._forgot("alice@example.com")
        token = self._token_from_last_email()
        for weak in ("short1!", "12345678", "password123"):
            resp = self._reset(token, weak)
            self.assertEqual(resp.status_code, 400, weak)
            self.assertEqual(resp.data["code"], "weak_password", weak)
            self.assertTrue(resp.data["messages"], weak)
        # Validator messages follow the UI language
        resp = self.client.post(
            reverse("reset_password"),
            {"token": token, "new_password": "12345678"},
            format="json",
            HTTP_ACCEPT_LANGUAGE="ru",
        )
        self.assertRegex(" ".join(resp.data["messages"]), "[А-Яа-я]")
        # Token survives a rejected attempt
        self.assertEqual(self._reset(token, "BrandNew#2026").status_code, 200)

    def test_reset_verifies_unverified_email_so_login_works(self):
        _make_user(username="bob", email="bob@example.com", verified=False)
        self.assertEqual(self._login("bob", "OldPass123!").status_code, 403)
        self._forgot("bob@example.com")
        token = self._token_from_last_email()
        self.assertEqual(self._reset(token, "BrandNew#2026").status_code, 200)
        self.assertEqual(self._login("bob", "BrandNew#2026").status_code, 200)

    def test_reset_revokes_existing_refresh_cookie(self):
        self.assertEqual(self._login("alice", "OldPass123!").status_code, 200)
        self.assertEqual(
            self.client.post(reverse("token_refresh")).status_code, 200,
            "refresh must work before the reset",
        )
        self._forgot("alice@example.com")
        token = self._token_from_last_email()
        self.assertEqual(self._reset(token, "BrandNew#2026").status_code, 200)
        self.assertEqual(self.client.post(reverse("token_refresh")).status_code, 401)

    def test_email_language_follows_accept_language(self):
        self._forgot("alice@example.com", HTTP_ACCEPT_LANGUAGE="ru")
        self.assertIn("Восстановление пароля", mail.outbox[-1].subject)
        self._forgot("alice@example.com", HTTP_ACCEPT_LANGUAGE="kz")
        self.assertIn("Құпиясөзді", mail.outbox[-1].subject)
        self._forgot("alice@example.com", HTTP_ACCEPT_LANGUAGE="en-US,en;q=0.9")
        self.assertTrue(mail.outbox[-1].subject.startswith("Reset your password"))
        self.assertNotIn("Восстановление", mail.outbox[-1].subject)
        # Unknown language: English + Russian in one email
        self._forgot("alice@example.com", HTTP_ACCEPT_LANGUAGE="de")
        self.assertIn("Reset your password", mail.outbox[-1].subject)
        self.assertIn("Восстановление пароля", mail.outbox[-1].subject)
        self.assertIsNotNone(RESET_LINK.search(mail.outbox[-1].body))


@override_settings(**SETTINGS)
class ResendVerificationTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()

    def _resend(self, **data):
        return self.client.post(reverse("resend_verification"), data, format="json")

    def test_resend_link_verifies_and_unblocks_login(self):
        _make_user(username="carol", email="carol@example.com", verified=False)
        resp = self.client.post(
            reverse("token"), {"username": "carol", "password": "OldPass123!"}, format="json"
        )
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.data["code"], "email_not_verified")

        self.assertEqual(self._resend(email="carol@example.com").status_code, 200)
        token = VERIFY_LINK.search(mail.outbox[-1].body).group(1)
        self.assertEqual(
            self.client.post(reverse("verify_email"), {"token": token}, format="json").status_code,
            200,
        )
        resp = self.client.post(
            reverse("token"), {"username": "carol", "password": "OldPass123!"}, format="json"
        )
        self.assertEqual(resp.status_code, 200)

    def test_resend_duplicate_emails_no_500(self):
        _make_user(username="d1", email="dup@example.com", verified=False)
        _make_user(username="d2", email="dup@example.com", verified=False)
        resp = self._resend(email="DUP@example.com")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(EmailVerificationToken.objects.count(), 2)

    def test_resend_same_response_for_unknown_and_verified(self):
        _make_user(username="v", email="v@example.com", verified=True)
        a = self._resend(email="v@example.com")
        b = self._resend(email="ghost@example.com")
        self.assertEqual(a.status_code, 200)
        self.assertEqual(a.data, b.data)
        self.assertEqual(len(mail.outbox), 0)


@override_settings(**SETTINGS)
class ThrottleTests(TestCase):
    """The forgot/resend endpoints are rate limited per client (scoped throttle)."""

    def setUp(self):
        cache.clear()
        self.client = APIClient()

    def _with_throttle(self, scope, rate):
        rf = dict(SETTINGS["REST_FRAMEWORK"])
        rf["DEFAULT_THROTTLE_CLASSES"] = ["rest_framework.throttling.ScopedRateThrottle"]
        rf["DEFAULT_THROTTLE_RATES"] = {scope: rate}
        return rf

    def test_forgot_password_is_throttled(self):
        rf = self._with_throttle("forgot_password", "2/hour")
        with override_settings(REST_FRAMEWORK=rf), patch.object(
            ScopedRateThrottle, "THROTTLE_RATES", {"forgot_password": "2/hour"}
        ):
            codes = [
                self.client.post(
                    reverse("forgot_password"), {"email": "x@example.com"}, format="json"
                ).status_code
                for _ in range(3)
            ]
        self.assertEqual(codes, [200, 200, 429])

    def test_resend_verification_is_throttled(self):
        rf = self._with_throttle("resend_verification", "1/hour")
        with override_settings(REST_FRAMEWORK=rf), patch.object(
            ScopedRateThrottle, "THROTTLE_RATES", {"resend_verification": "1/hour"}
        ):
            codes = [
                self.client.post(
                    reverse("resend_verification"), {"email": "x@example.com"}, format="json"
                ).status_code
                for _ in range(2)
            ]
        self.assertEqual(codes, [200, 429])


@override_settings(**SETTINGS)
class RegistrationPasswordRulesTests(TestCase):
    """Registration uses the same AUTH_PASSWORD_VALIDATORS as password reset."""

    def setUp(self):
        cache.clear()
        self.client = APIClient()

    def _register(self, username, password):
        return self.client.post(
            reverse("register"),
            {
                "username": username,
                "email": f"{username}@example.com",
                "password": password,
                "accept_agreement": True,
            },
            format="json",
        )

    def test_common_password_rejected(self):
        resp = self._register("erin", "password123")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("password", resp.data)

    def test_numeric_password_rejected(self):
        self.assertEqual(self._register("erin", "12345678").status_code, 400)

    def test_strong_password_accepted(self):
        self.assertEqual(self._register("erin", "BrandNew#2026").status_code, 201)

    def test_duplicate_username_is_400_not_500(self):
        self.assertEqual(self._register("erin", "BrandNew#2026").status_code, 201)
        resp = self._register("erin", "BrandNew#2026")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("username", resp.data)


class EmailContentTests(TestCase):
    def test_language_from_header(self):
        class Req:
            def __init__(self, header):
                self.META = {"HTTP_ACCEPT_LANGUAGE": header}

        self.assertEqual(language_from_request(Req("ru-RU,ru;q=0.9")), "ru")
        self.assertEqual(language_from_request(Req("kz")), "kk")
        self.assertEqual(language_from_request(Req("kk-KZ")), "kk")
        self.assertEqual(language_from_request(Req("fr, en;q=0.5")), "en")
        self.assertIsNone(language_from_request(Req("de")))
        self.assertIsNone(language_from_request(None))

    def test_every_language_contains_link_and_ttl(self):
        for lang in ("en", "ru", "kk", None):
            for kind in ("reset", "verify"):
                subject, body = build_email(kind, lang, username="u", url="URL-X", ttl=42)
                self.assertTrue(subject)
                self.assertIn("URL-X", body)
                self.assertIn("42", body)
