"""Outgoing email. Resend in production (RESEND_API_KEY), console locally and in tests."""

import logging
from html import escape

import httpx
from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.core.mail.backends.base import BaseEmailBackend

log = logging.getLogger(__name__)


class ResendBackend(BaseEmailBackend):
    URL = "https://api.resend.com/emails"

    def send_messages(self, email_messages) -> int:
        sent = 0
        for m in email_messages:
            body = {"from": m.from_email, "to": list(m.to), "subject": m.subject, "text": m.body}
            for content, mimetype in getattr(m, "alternatives", []):
                if mimetype == "text/html":
                    body["html"] = content
            try:
                r = httpx.post(
                    self.URL,
                    json=body,
                    headers={"Authorization": f"Bearer {settings.RESEND_API_KEY}"},
                    timeout=15,
                )
                r.raise_for_status()
                sent += 1
            except httpx.HTTPError:
                log.exception("resend: sending to %s failed", m.to)
                if not self.fail_silently:
                    raise
        return sent


BUTTON_STYLE = (
    "background:#d4a24c;color:#111;padding:10px 18px;border-radius:8px;text-decoration:none;font-weight:bold"
)


def frontend_url(path: str) -> str:
    return settings.FRONTEND_URL.rstrip("/") + path


def send(to: str, subject: str, paragraphs: list[str], button: tuple[str, str] | None = None) -> None:
    """A plain RTL email: a few paragraphs and an optional (label, absolute url) button."""
    text = "\n\n".join(paragraphs)
    if button:
        text += f"\n\n{button[0]}: {button[1]}"
    text += "\n\n— كاشاد"
    html_parts = "".join(f'<p style="margin:0 0 14px">{escape(p)}</p>' for p in paragraphs)
    if button:
        html_parts += (
            f'<p style="margin:22px 0"><a href="{escape(button[1])}" style="{BUTTON_STYLE}">'
            f"{escape(button[0])}</a></p>"
        )
    html = (
        '<div dir="rtl" style="font-family:Tahoma,Arial,sans-serif;font-size:15px;line-height:1.8;'
        f'color:#111;max-width:560px;margin:auto">{html_parts}'
        '<p style="color:#777;font-size:12px;margin-top:28px">— كاشاد · KASHAD</p></div>'
    )
    msg = EmailMultiAlternatives(subject=subject, body=text, from_email=settings.DEFAULT_FROM_EMAIL, to=[to])
    msg.attach_alternative(html, "text/html")
    msg.send()
