from __future__ import annotations
import smtplib
import ssl
from email.message import EmailMessage

from loguru import logger

from ._recipients import check_override, resolve_recipients

DEFAULT_PORTS = {"starttls": 587, "ssl": 465}


class SmtpNotifier:
    """Send email via SMTP (AWS SES or any other provider) over TLS."""

    def __init__(
        self,
        host: str,
        from_address: str,
        port: int | None = None,
        username: str | None = None,
        password: str | None = None,
        security: str = "starttls",
        ssl_context: ssl.SSLContext | None = None,
        timeout: float = 30,
        to: str | None = None,
        dev_override: str | None = None,
    ):
        if not host:
            raise ValueError("SmtpNotifier requires a host")
        if not from_address:
            raise ValueError("SmtpNotifier requires a from_address")
        if security not in DEFAULT_PORTS:
            raise ValueError(
                f"Invalid security {security!r}.  Must be 'starttls' or 'ssl'"
            )
        if (username is None) != (password is None):
            raise ValueError("Provide both username and password, or neither")

        self.host = host
        self.from_address = from_address
        self.port = DEFAULT_PORTS[security] if port is None else port
        self.username = username
        self.__password = password
        self.security = security
        self.ssl_context = ssl_context or ssl.create_default_context()
        self.timeout = timeout
        self.to = to
        self.dev_override = check_override(dev_override)

    def notify(
        self, subject: str, msg: str, to: str | None = None, is_html: bool = False
    ) -> bool:
        recipients = resolve_recipients(to, self.to, self.dev_override)

        message = EmailMessage()
        message["From"] = self.from_address
        message["To"] = ", ".join(recipients)
        message["Subject"] = " ".join(subject.splitlines())
        message.set_content(
            msg,
            subtype="html" if is_html else "plain",
            cte="quoted-printable",
        )

        refused = None  # set once the server has accepted the message
        try:
            with self.__connect() as smtp:
                if self.security == "starttls":
                    smtp.starttls(context=self.ssl_context)
                if self.username is not None:
                    smtp.login(self.username, self.__password)
                refused = smtp.send_message(message)
        except (smtplib.SMTPException, OSError) as e:
            if refused is None:
                logger.error(f"Failed to send email via {self.host}:{self.port}:  {e}")
                return False
            # reporting failure here would cause callers to send duplicates
            logger.warning(f"Email sent, but closing the connection failed:  {e}")

        if refused:
            logger.warning(f"Email rejected for recipients:  {', '.join(refused)}")
        return True

    def __connect(self) -> smtplib.SMTP:
        if self.security == "ssl":
            return smtplib.SMTP_SSL(
                self.host, self.port, timeout=self.timeout, context=self.ssl_context
            )
        return smtplib.SMTP(self.host, self.port, timeout=self.timeout)
