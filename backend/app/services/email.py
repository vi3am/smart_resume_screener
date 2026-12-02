from email.message import EmailMessage
import logging
import smtplib
import ssl

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

_PURPOSE_COPY = {
    "passwordless_login": (
        "Your Smart Resume Screener sign-in code",
        "Use this one-time verification code to sign in to your Smart Resume Screener account:",
    ),
    "passwordless_register": (
        "Verify your email to create your Smart Resume Screener account",
        "Use this one-time verification code to finish creating your account:",
    ),
    "register_verify": (
        "Verify your email for Smart Resume Screener",
        "Use this one-time verification code to confirm your email and activate your account:",
    ),
    "login_2fa": (
        "Your Smart Resume Screener 2FA verification code",
        "Use this two-factor verification code to complete signing in:",
    ),
    "enable_2fa": (
        "Confirm enabling two-factor authentication",
        "Use this verification code to enable email two-factor authentication on your account:",
    ),
    "disable_2fa": (
        "Confirm disabling two-factor authentication",
        "Use this verification code to disable email two-factor authentication on your account:",
    ),
    "password_reset": (
        "Reset your Smart Resume Screener password",
        "Use this one-time verification code to reset your Smart Resume Screener password:",
    ),
    "delete_account": (
        "Confirm deleting your Smart Resume Screener account",
        "Use this one-time verification code to permanently delete your Smart Resume Screener account:",
    ),
}


def send_otp_email(to_email: str, code: str, purpose: str, expires_minutes: int) -> None:
    """Deliver a 6-digit OTP verification code using the configured email provider."""
    subject, intro = _PURPOSE_COPY.get(
        purpose,
        (
            "Your Smart Resume Screener verification code",
            "Use this verification code to continue:",
        ),
    )
    body = (
        f"{intro}\n\n"
        f"{code}\n\n"
        f"This code expires in {expires_minutes} minute(s). "
        "If you did not request this code, you can safely ignore this email."
    )

    provider = (settings.EMAIL_PROVIDER or "console").strip().lower()
    if provider == "console":
        if settings.allow_console_otp:
            logger.warning(
                "[DEV EMAIL OTP] to=%s purpose=%s code=%s expires_min=%s",
                to_email,
                purpose,
                code,
                expires_minutes,
            )
            return
        raise RuntimeError(
            "EMAIL_PROVIDER='console' cannot deliver OTP emails when DEBUG=False "
            "unless ALLOW_CONSOLE_OTP=True; configure 'smtp' or 'resend'"
        )

    if provider == "smtp":
        host = (settings.SMTP_HOST or "").strip()
        if not host:
            raise RuntimeError("SMTP_HOST is not configured")
        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = settings.EMAIL_FROM
        message["To"] = to_email
        message.set_content(body)

        with smtplib.SMTP(host, settings.SMTP_PORT, timeout=10) as smtp:
            if settings.SMTP_USE_TLS:
                smtp.starttls(context=ssl.create_default_context())
            if settings.SMTP_USER and settings.SMTP_PASSWORD:
                smtp.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            smtp.send_message(message)
        return

    if provider == "resend":
        api_key = (settings.RESEND_API_KEY or "").strip()
        if not api_key:
            raise RuntimeError("RESEND_API_KEY is not configured")
        response = httpx.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "from": settings.EMAIL_FROM,
                "to": [to_email],
                "subject": subject,
                "text": body,
            },
            timeout=10.0,
        )
        response.raise_for_status()
        return

    raise RuntimeError(f"Unsupported EMAIL_PROVIDER: {provider}")
