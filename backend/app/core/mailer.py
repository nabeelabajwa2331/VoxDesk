"""Outgoing email over SMTP (Brevo by default), or printed to the log in development.

MAIL_BACKEND=console (default) logs each message, links included, so sign-up and invite
flows can be tested without an email account. MAIL_BACKEND=smtp sends through SMTP_HOST
with STARTTLS. Credentials are never logged.

Messages are sent after the database commit (FastAPI BackgroundTasks), so a slow or
failing mail server never slows or breaks the request; failures are logged and the user
can ask for the email again.
"""

import logging
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import make_msgid

from app.core.config import get_settings

log = logging.getLogger("voxdesk.mail")


@dataclass(frozen=True)
class Mail:
    to: str
    subject: str
    text: str
    html: str | None = None


# Tests swap this for a list collector (see tests/conftest.py).
outbox: list[Mail] | None = None


def _message(mail: Mail) -> EmailMessage:
    s = get_settings()
    msg = EmailMessage()
    msg["From"] = s.mail_from
    msg["To"] = mail.to
    msg["Subject"] = mail.subject
    msg["Message-ID"] = make_msgid(domain=s.mail_from.rsplit("@", 1)[-1].rstrip(">") or None)
    msg.set_content(mail.text)
    if mail.html:
        msg.add_alternative(mail.html, subtype="html")
    return msg


def send(mail: Mail) -> None:
    """Deliver one message. Never raises: email is best-effort and the user can resend."""
    if outbox is not None:
        outbox.append(mail)
        return
    s = get_settings()
    if s.mail_backend != "smtp":
        log.warning("EMAIL (console backend; set MAIL_BACKEND=smtp to send)\nTo: %s\nSubject: %s\n\n%s", mail.to, mail.subject, mail.text)
        return
    try:
        with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=20) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            if s.smtp_user:
                smtp.login(s.smtp_user, s.smtp_password)
            smtp.send_message(_message(mail))
        log.info("Email sent to %s: %s", mail.to, mail.subject)
    except (smtplib.SMTPException, OSError) as exc:
        # The exception text can include the server's reply but never our credentials.
        log.error("Email to %s failed (%s): %s", mail.to, type(exc).__name__, exc)
