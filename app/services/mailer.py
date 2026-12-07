"""Outgoing e-mail.

No mail provider is configured yet, so messages are written to the server log
(MAIL_BACKEND=console). Plug an SMTP or API provider in `send_email` later.
"""
from flask import current_app


def send_email(to, subject, body):
    backend = current_app.config.get("MAIL_BACKEND", "console")
    if backend == "console":
        banner = "=" * 60
        current_app.logger.warning("\n%s\nEMAIL to: %s\nSubject: %s\n\n%s\n%s", banner, to, subject, body, banner)
        print(f"\n{banner}\nEMAIL to: {to}\nSubject: {subject}\n\n{body}\n{banner}\n", flush=True)
        return True
    raise RuntimeError(f"Unknown MAIL_BACKEND '{backend}'")
