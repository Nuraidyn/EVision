"""
Localized transactional emails (password reset, email verification).

The language comes from the request: the frontend sends its UI language in the
``Accept-Language`` header (``en`` / ``ru`` / ``kz``). Kazakh is accepted as
``kk`` or ``kz``. When no supported language is found, the email is sent in
English and Russian together so every user can read it.

Only the subject and the plain-text body are built here; sending stays in
``password_reset.py`` and ``email_verification.py``.
"""
from __future__ import annotations

SUPPORTED = ("en", "ru", "kk")

_ALIASES = {"kz": "kk"}

_TEXTS = {
    "reset": {
        "en": {
            "subject": "Reset your password: EVision",
            "body": (
                "Hello, {username}!\n\n"
                "We received a request to reset the password of your EVision account "
                "(username: {username}).\n"
                "Open this link to set a new password:\n"
                "{url}\n\n"
                "The link works once and expires in {ttl} minutes.\n"
                "If you did not request a password reset, ignore this email: "
                "your password stays the same."
            ),
        },
        "ru": {
            "subject": "Восстановление пароля: EVision",
            "body": (
                "Здравствуйте, {username}!\n\n"
                "Мы получили запрос на сброс пароля для вашего аккаунта EVision "
                "(имя пользователя: {username}).\n"
                "Чтобы задать новый пароль, откройте ссылку:\n"
                "{url}\n\n"
                "Ссылка одноразовая и действует {ttl} минут.\n"
                "Если вы не запрашивали сброс пароля, просто проигнорируйте это письмо: "
                "пароль останется прежним."
            ),
        },
        "kk": {
            "subject": "Құпиясөзді қалпына келтіру: EVision",
            "body": (
                "Сәлеметсіз бе, {username}!\n\n"
                "EVision аккаунтыңыздың құпиясөзін қалпына келтіру сұрауын алдық "
                "(пайдаланушы аты: {username}).\n"
                "Жаңа құпиясөз орнату үшін мына сілтемені ашыңыз:\n"
                "{url}\n\n"
                "Сілтеме бір рет қана жұмыс істейді және {ttl} минут жарамды.\n"
                "Егер сіз құпиясөзді қалпына келтіруді сұрамаған болсаңыз, бұл хатты "
                "елемеңіз: құпиясөзіңіз өзгермейді."
            ),
        },
    },
    "verify": {
        "en": {
            "subject": "Confirm your email: EVision",
            "body": (
                "Hello, {username}!\n\n"
                "Open this link to confirm your email address:\n"
                "{url}\n\n"
                "The link expires in {ttl} hours.\n"
                "If you did not register on EVision, ignore this email."
            ),
        },
        "ru": {
            "subject": "Подтвердите email: EVision",
            "body": (
                "Здравствуйте, {username}!\n\n"
                "Чтобы подтвердить адрес электронной почты, откройте ссылку:\n"
                "{url}\n\n"
                "Ссылка действует {ttl} ч.\n"
                "Если вы не регистрировались на EVision, проигнорируйте это письмо."
            ),
        },
        "kk": {
            "subject": "Email-ді растаңыз: EVision",
            "body": (
                "Сәлеметсіз бе, {username}!\n\n"
                "Электрондық пошта мекенжайыңызды растау үшін мына сілтемені ашыңыз:\n"
                "{url}\n\n"
                "Сілтеме {ttl} сағат жарамды.\n"
                "Егер сіз EVision-да тіркелмеген болсаңыз, бұл хатты елемеңіз."
            ),
        },
    },
}


def language_from_request(request) -> str | None:
    """Return the first supported language from Accept-Language, or None."""
    if request is None:
        return None
    header = request.META.get("HTTP_ACCEPT_LANGUAGE", "") or ""
    for part in header.split(","):
        code = part.split(";")[0].strip().lower().replace("_", "-").split("-")[0]
        code = _ALIASES.get(code, code)
        if code in SUPPORTED:
            return code
    return None


def build_email(kind: str, language: str | None, **params) -> tuple[str, str]:
    """Build (subject, body) for ``kind`` ("reset" or "verify")."""
    texts = _TEXTS[kind]
    language = _ALIASES.get(language or "", language)
    if language in texts:
        entry = texts[language]
        return entry["subject"], entry["body"].format(**params)

    # Unknown language: English first, then Russian, in one email.
    en, ru = texts["en"], texts["ru"]
    subject = f"{en['subject']} / {ru['subject']}"
    body = (
        en["body"].format(**params)
        + "\n\n---\n\n"
        + ru["body"].format(**params)
    )
    return subject, body
