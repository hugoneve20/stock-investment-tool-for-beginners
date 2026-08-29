"""Digest delivery.

Three channels, all optional and all configured under [notify] in config.toml:

    console  — always on, prints the markdown
    email    — SMTP, credentials from the environment
    webhook  — POSTs the JSON payload (Slack, Discord, n8n, whatever)

Delivery failures are reported but never raise: a broken SMTP password should
not lose you the report, which is already on disk by the time this runs.
"""

from __future__ import annotations

import logging
import smtplib
import ssl
from email.message import EmailMessage

from .config import Config
from .http import request
from .pipeline import RunReport
from .report import subject, to_html, to_markdown

log = logging.getLogger(__name__)


def deliver(rep: RunReport, cfg: Config) -> list[str]:
    """Send the digest everywhere configured. Returns human-readable results."""
    results: list[str] = []
    notify = cfg.notify or {}

    if notify.get("email", {}).get("enabled"):
        results.append(_email(rep, cfg))
    if notify.get("webhook", {}).get("enabled"):
        results.append(_webhook(rep, cfg))

    if not results:
        results.append("no delivery channels enabled (report written to disk only)")
    return results


def _email(rep: RunReport, cfg: Config) -> str:
    conf = cfg.notify.get("email", {})
    host = conf.get("smtp_host", "smtp.gmail.com")
    port = int(conf.get("smtp_port", 587))
    sender = conf.get("from") or Config.secret("SMTP_USER")
    recipients = conf.get("to") or []
    if isinstance(recipients, str):
        recipients = [recipients]
    user = Config.secret("SMTP_USER")
    password = Config.secret("SMTP_PASSWORD")

    if not (sender and recipients and user and password):
        return ("email skipped: needs [notify.email] from/to in config and "
                "SMTP_USER/SMTP_PASSWORD in the environment")

    msg = EmailMessage()
    msg["Subject"] = subject(rep, cfg)
    msg["From"] = sender
    msg["To"] = ", ".join(recipients)
    msg.set_content(to_markdown(rep, cfg))
    msg.add_alternative(to_html(rep, cfg), subtype="html")

    try:
        context = ssl.create_default_context()
        if port == 465:
            with smtplib.SMTP_SSL(host, port, context=context, timeout=30) as smtp:
                smtp.login(user, password)
                smtp.send_message(msg)
        else:
            with smtplib.SMTP(host, port, timeout=30) as smtp:
                smtp.starttls(context=context)
                smtp.login(user, password)
                smtp.send_message(msg)
    except Exception as exc:
        log.exception("email delivery failed")
        return f"email FAILED: {exc}"
    return f"email sent to {', '.join(recipients)}"


def _webhook(rep: RunReport, cfg: Config) -> str:
    conf = cfg.notify.get("webhook", {})
    url = conf.get("url") or Config.secret("SCOUT_WEBHOOK_URL")
    if not url:
        return "webhook skipped: no url configured"

    payload = {
        "text": subject(rep, cfg),
        "markdown": to_markdown(rep, cfg),
        "picks": [o.to_row() for o in rep.picks],
    }
    try:
        request(url, method="POST", data=payload, retries=2)
    except Exception as exc:
        log.exception("webhook delivery failed")
        return f"webhook FAILED: {exc}"
    return "webhook delivered"
