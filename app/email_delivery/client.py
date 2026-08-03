"""SMTP delivery for applicant email ownership challenges."""

import smtplib
import ssl
from email.message import EmailMessage

from core.config import Settings, get_settings


class EmailDeliveryError(Exception):
    """Controlled email-provider failure."""


class EmailConfigurationError(EmailDeliveryError):
    """SMTP configuration is incomplete."""


class SMTPEmailSender:
    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()

    def send_verification_code(
        self, *, recipient: str, code: str, expires_minutes: int
    ) -> None:
        if not self._settings.smtp_host or not self._settings.smtp_from_email:
            raise EmailConfigurationError("SMTP host and from address are not configured")
        if self._settings.smtp_username and not self._settings.smtp_password:
            raise EmailConfigurationError("SMTP password is not configured")
        if any(character in recipient for character in "\r\n"):
            raise EmailDeliveryError("recipient address contains invalid characters")

        message = EmailMessage()
        message["Subject"] = "Your degree verification email code"
        message["From"] = self._settings.smtp_from_email
        message["To"] = recipient
        message.set_content(
            "Your degree verification code is "
            f"{code}. It expires in {expires_minutes} minutes. "
            "Do not share this code."
        )
        try:
            with smtplib.SMTP(
                self._settings.smtp_host,
                self._settings.smtp_port,
                timeout=30,
            ) as smtp:
                smtp.ehlo()
                if self._settings.smtp_starttls:
                    smtp.starttls(context=ssl.create_default_context())
                    smtp.ehlo()
                if self._settings.smtp_username:
                    smtp.login(
                        self._settings.smtp_username,
                        self._settings.smtp_password,
                    )
                smtp.send_message(message)
        except (OSError, smtplib.SMTPException) as exc:
            raise EmailDeliveryError("SMTP delivery failed") from exc
