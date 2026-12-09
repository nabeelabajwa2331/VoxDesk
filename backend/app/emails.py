"""The emails VoxDesk sends: plain text plus a simple HTML version."""

from html import escape

from app.core.mailer import Mail

ROLE_LABEL = {"RECEPTIONIST": "receptionist", "STAFF": "team member", "OWNER": "owner"}


def _html(heading: str, paragraphs: list[str], button: tuple[str, str] | None = None, footer: str = "") -> str:
    body = "".join(f'<p style="margin:0 0 16px">{p}</p>' for p in paragraphs)
    if button:
        label, url = button
        body += (
            f'<p style="margin:24px 0"><a href="{escape(url)}" style="background:#111827;color:#ffffff;'
            f'padding:12px 20px;border-radius:8px;text-decoration:none;font-weight:600">{escape(label)}</a></p>'
            f'<p style="margin:0 0 16px;color:#6b7280;font-size:13px">Or paste this link into your browser:<br>{escape(url)}</p>'
        )
    if footer:
        body += f'<p style="margin:24px 0 0;color:#6b7280;font-size:13px">{footer}</p>'
    return (
        '<div style="font-family:Arial,Helvetica,sans-serif;font-size:15px;line-height:1.5;color:#111827;max-width:520px">'
        f'<p style="margin:0 0 24px;font-weight:700">VoxDesk AI</p><h1 style="font-size:20px;margin:0 0 16px">{escape(heading)}</h1>'
        f"{body}</div>"
    )


def verify_email(to: str, name: str, business_name: str, url: str) -> Mail:
    return Mail(
        to=to,
        subject="Confirm your email for VoxDesk AI",
        text=(
            f"Hi {name},\n\nThanks for creating {business_name} on VoxDesk AI. Confirm your email to open your dashboard:\n\n"
            f"{url}\n\nThis link works once and expires in 24 hours. If you didn't sign up, ignore this email."
        ),
        html=_html(
            "Confirm your email",
            [f"Hi {escape(name)},", f"Thanks for creating <strong>{escape(business_name)}</strong> on VoxDesk AI. Confirm your email to open your dashboard."],
            ("Confirm email", url),
            "This link works once and expires in 24 hours. If you didn't sign up, ignore this email.",
        ),
    )


def already_registered(to: str, login_url: str, forgot_url: str) -> Mail:
    return Mail(
        to=to,
        subject="You already have a VoxDesk AI account",
        text=(
            "Someone (hopefully you) tried to create a VoxDesk AI account with this email, but it already has one.\n\n"
            f"Sign in here: {login_url}\nForgot your password? Reset it here: {forgot_url}\n\n"
            "If this wasn't you, you can ignore this email; nothing has changed."
        ),
        html=_html(
            "You already have an account",
            [
                "Someone (hopefully you) tried to create a VoxDesk AI account with this email, but it already has one.",
                f'Forgot your password? <a href="{escape(forgot_url)}">Reset it here</a>.',
            ],
            ("Sign in", login_url),
            "If this wasn't you, you can ignore this email; nothing has changed.",
        ),
    )


def reset_password(to: str, name: str, url: str) -> Mail:
    return Mail(
        to=to,
        subject="Reset your VoxDesk AI password",
        text=(
            f"Hi {name},\n\nUse this link to choose a new password:\n\n{url}\n\n"
            "It works once and expires in 1 hour. If you didn't ask for this, ignore this email; your password stays the same."
        ),
        html=_html(
            "Reset your password",
            [f"Hi {escape(name)},", "Use the button below to choose a new password."],
            ("Choose a new password", url),
            "It works once and expires in 1 hour. If you didn't ask for this, ignore this email; your password stays the same.",
        ),
    )


def invitation(to: str, name: str | None, business_name: str, inviter: str, role: str, url: str) -> Mail:
    who = ROLE_LABEL.get(role, "team member")
    greeting = f"Hi {name}," if name else "Hi,"
    return Mail(
        to=to,
        subject=f"{inviter} invited you to {business_name} on VoxDesk AI",
        text=(
            f"{greeting}\n\n{inviter} invited you to join {business_name} on VoxDesk AI as a {who}.\n\n"
            f"Accept the invitation and set your password here:\n\n{url}\n\n"
            "This link expires in 7 days. If you weren't expecting it, ignore this email."
        ),
        html=_html(
            f"Join {business_name}",
            [escape(greeting), f"{escape(inviter)} invited you to join <strong>{escape(business_name)}</strong> on VoxDesk AI as a {who}."],
            ("Accept invitation", url),
            "This link expires in 7 days. If you weren't expecting it, ignore this email.",
        ),
    )
