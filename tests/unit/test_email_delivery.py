from email.message import EmailMessage
from types import TracebackType

import pytest

from app.email_delivery.client import EmailConfigurationError, SMTPEmailSender
from core.config import Settings

pytestmark = pytest.mark.unit


class FakeSMTP:
    instances: list["FakeSMTP"] = []

    def __init__(self, host: str, port: int, timeout: int) -> None:
        self.host = host
        self.port = port
        self.timeout = timeout
        self.tls_started = False
        self.login_credentials: tuple[str, str] | None = None
        self.message: EmailMessage | None = None
        self.__class__.instances.append(self)

    def __enter__(self) -> "FakeSMTP":
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        return None

    def ehlo(self) -> None:
        return None

    def starttls(self, *, context: object) -> None:
        self.tls_started = True

    def login(self, username: str, password: str) -> None:
        self.login_credentials = (username, password)

    def send_message(self, message: EmailMessage) -> None:
        self.message = message


def test_smtp_sender_uses_tls_auth_and_configured_addresses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    FakeSMTP.instances.clear()
    monkeypatch.setattr("app.email_delivery.client.smtplib.SMTP", FakeSMTP)
    sender = SMTPEmailSender(
        Settings(
            smtp_host="smtp.example.test",
            smtp_port=587,
            smtp_username="smtp-user",
            smtp_password="smtp-password",
            smtp_from_email="verify@example.test",
            smtp_starttls=True,
        )
    )

    sender.send_verification_code(
        recipient="applicant@example.com",
        code="123456",
        expires_minutes=10,
    )

    smtp = FakeSMTP.instances[0]
    assert (smtp.host, smtp.port, smtp.timeout) == ("smtp.example.test", 587, 30)
    assert smtp.tls_started is True
    assert smtp.login_credentials == ("smtp-user", "smtp-password")
    assert smtp.message is not None
    assert smtp.message["To"] == "applicant@example.com"
    assert "123456" in smtp.message.get_content()


def test_smtp_sender_fails_closed_without_configuration() -> None:
    with pytest.raises(EmailConfigurationError, match="not configured"):
        SMTPEmailSender(Settings()).send_verification_code(
            recipient="applicant@example.com",
            code="123456",
            expires_minutes=10,
        )
