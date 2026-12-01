"""
Password reset helpers.

Dev mode: settings route the console backend to the file backend, so every
outgoing email is written to ``backend/django_service/sent_emails/``; the reset
URL is also logged at INFO level.

Prod mode: EMAIL_BACKEND=smtp (see .env.example) — standard SMTP.
"""
import logging
import uuid as _uuid_module
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone

from .emails import build_email
from .models import PasswordResetToken

logger = logging.getLogger(__name__)

_TTL_MINUTES = lambda: int(getattr(settings, "PASSWORD_RESET_TTL_MINUTES", 60))  # noqa: E731
_FRONTEND_URL = lambda: getattr(settings, "FRONTEND_URL", "http://localhost:5173").rstrip("/")  # noqa: E731


def _is_dev_backend() -> bool:
    backend = getattr(settings, "EMAIL_BACKEND", "")
    return "console" in backend or "filebased" in backend or "locmem" in backend


def create_reset_token(user) -> PasswordResetToken:
    expires_at = timezone.now() + timedelta(minutes=_TTL_MINUTES())
    return PasswordResetToken.objects.create(user=user, expires_at=expires_at)


def send_reset_email(user, token: PasswordResetToken, language: str | None = None) -> None:
    reset_url = f"{_FRONTEND_URL()}/reset-password?token={token.token}"
    subject, body = build_email(
        "reset", language, username=user.username, url=reset_url, ttl=_TTL_MINUTES()
    )

    if _is_dev_backend():
        logger.info("[DEV] Password reset link for '%s': %s", user.username, reset_url)

    try:
        send_mail(
            subject=subject,
            message=body,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[user.email],
            fail_silently=False,
        )
    except Exception as exc:  # noqa: BLE001
        logger.error("send_reset_email failed for user id=%s: %s", user.id, exc, exc_info=True)


def _invalidate_refresh_tokens(user) -> None:
    """Blacklist every outstanding refresh token so old sessions cannot renew."""
    try:
        from rest_framework_simplejwt.token_blacklist.models import (
            BlacklistedToken,
            OutstandingToken,
        )
    except Exception:  # noqa: BLE001 — blacklist app not installed
        return
    for outstanding in OutstandingToken.objects.filter(user=user):
        BlacklistedToken.objects.get_or_create(token=outstanding)


def reset_password(token_str: str, new_password: str):
    """
    Validate and consume a password reset token, then set the new password.
    Returns (ok, user_or_None, error_code_or_None) for callers that need only
    the code; use ``reset_password_detailed`` to also get validator messages.
    error_code: "invalid" | "expired" | "already_used" | "weak_password"
    """
    ok, user, code, _messages = reset_password_detailed(token_str, new_password)
    return ok, user, code


def reset_password_detailed(token_str: str, new_password: str):
    """Like ``reset_password`` but also returns the password validator messages."""
    try:
        parsed = _uuid_module.UUID(str(token_str))
    except (ValueError, AttributeError):
        return False, None, "invalid", []

    with transaction.atomic():
        try:
            token = (
                PasswordResetToken.objects.select_for_update()
                .select_related("user__profile")
                .get(token=parsed)
            )
        except PasswordResetToken.DoesNotExist:
            return False, None, "invalid", []

        if token.used_at is not None:
            return False, None, "already_used", []

        if timezone.now() >= token.expires_at:
            return False, None, "expired", []

        user = token.user
        if not user.is_active:
            return False, None, "invalid", []

        try:
            validate_password(new_password, user=user)
        except DjangoValidationError as exc:
            return False, None, "weak_password", list(exc.messages)

        user.set_password(new_password)
        user.save(update_fields=["password"])

        now = timezone.now()
        profile = getattr(user, "profile", None)
        if profile:
            profile.password_changed_at = now
            fields = ["password_changed_at"]
            # Opening the link proves ownership of the mailbox.
            if not profile.is_email_verified:
                profile.is_email_verified = True
                fields.append("is_email_verified")
            profile.save(update_fields=fields)

        token.consume()
        # Any other reset links for this user stop working.
        PasswordResetToken.objects.filter(user=user, used_at__isnull=True).update(used_at=now)
        _invalidate_refresh_tokens(user)

    logger.info("Password reset completed for user id=%s at %s", user.id, now.isoformat())
    return True, user, None, []
