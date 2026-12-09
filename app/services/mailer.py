"""Outgoing e-mail.

MAIL_BACKEND picks how messages leave the app:

- console: written to the server log (development, or until a mail account is set up)
- smtp:    sent through an SMTP server (UNISA / Office 365, Gmail, or a service such as SendGrid,
           Mailgun or Amazon SES over SMTP). Settings: MAIL_SERVER, MAIL_PORT, MAIL_USE_TLS / MAIL_USE_SSL,
           MAIL_USERNAME, MAIL_PASSWORD, MAIL_DEFAULT_SENDER (see .env.example).

MAIL_REDIRECT_TO (optional) sends every message to that one address instead, with the real recipient in the
subject: handy while testing with made-up accounts.

`send_email` never raises: a failure is logged and False is returned, so a mail outage can't break the
page a person is on. Callers that must know (one-time codes) check the result.
"""
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formatdate, make_msgid, parseaddr

from flask import current_app


def _log_console(to, subject, body):
    banner = "=" * 60
    current_app.logger.warning("\n%s\nEMAIL to: %s\nSubject: %s\n\n%s\n%s", banner, to, subject, body, banner)
    print(f"\n{banner}\nEMAIL to: {to}\nSubject: {subject}\n\n{body}\n{banner}\n", flush=True)


def _build(cfg, to, subject, body, html=None):
    sender = cfg.get("MAIL_DEFAULT_SENDER") or cfg.get("MAIL_USERNAME")
    if not sender:
        raise ValueError("MAIL_DEFAULT_SENDER is not set")
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = to
    msg["Subject"] = subject
    msg["Date"] = formatdate(localtime=True)  # a missing Date header is a spam signal
    if cfg.get("MAIL_REPLY_TO"):
        msg["Reply-To"] = cfg["MAIL_REPLY_TO"]
    domain = parseaddr(sender)[1].partition("@")[2] or None
    msg["Message-ID"] = make_msgid(domain=domain)
    footer = "\n\n--\nOPELSS · UNISA College of Education\nThis is an automated message."
    msg.set_content(body + footer)
    if html:
        msg.add_alternative(html, subtype="html")  # mail apps show this; the text part is the fallback
    return msg


def _send_smtp(cfg, msg):
    host, port = cfg["MAIL_SERVER"], int(cfg.get("MAIL_PORT") or 587)
    if not host:
        raise ValueError("MAIL_SERVER is not set")
    timeout = int(cfg.get("MAIL_TIMEOUT") or 15)
    context = ssl.create_default_context()
    if cfg.get("MAIL_USE_SSL"):
        server = smtplib.SMTP_SSL(host, port, timeout=timeout, context=context)
    else:
        server = smtplib.SMTP(host, port, timeout=timeout)
    with server:
        server.ehlo()
        if cfg.get("MAIL_USE_TLS") and not cfg.get("MAIL_USE_SSL"):
            server.starttls(context=context)
            server.ehlo()
        if cfg.get("MAIL_USERNAME"):
            server.login(cfg["MAIL_USERNAME"], cfg.get("MAIL_PASSWORD") or "")
        server.send_message(msg)


def send_email(to, subject, body, html=None):
    """Send an e-mail: plain text, plus an HTML version when given (see app/services/emails.py).
    Returns True when it was handed over, False when it failed."""
    cfg = current_app.config
    backend = (cfg.get("MAIL_BACKEND") or "console").lower()
    if not to:
        return False
    redirect = cfg.get("MAIL_REDIRECT_TO")
    if redirect and redirect.lower() != str(to).lower():
        subject = f"[to {to}] {subject}"
        to = redirect
    if backend == "console":
        _log_console(to, subject, body)
        return True
    try:
        if backend != "smtp":
            raise ValueError(f"Unknown MAIL_BACKEND '{backend}' (use console or smtp)")
        _send_smtp(cfg, _build(cfg, to, subject, body, html))
        current_app.logger.info("E-mail sent to %s: %s", to, subject)
        return True
    except Exception:  # noqa: BLE001 - any SMTP / network / config error must not break the request
        current_app.logger.exception("E-mail to %s failed (%s)", to, subject)
        return False
