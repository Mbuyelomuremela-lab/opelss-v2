"""Outgoing SMS.

No SMS gateway is configured yet, so messages are written to the server log (SMS_BACKEND=console),
the same way e-mail works. Plug a gateway (e.g. Clickatell, BulkSMS, Twilio) into `send_sms` later.
"""
from flask import current_app


def send_sms(number, text):
    backend = current_app.config.get("SMS_BACKEND", "console")
    if backend == "console":
        banner = "=" * 60
        current_app.logger.warning("\n%s\nSMS to: %s\n\n%s\n%s", banner, number, text, banner)
        print(f"\n{banner}\nSMS to: {number}\n\n{text}\n{banner}\n", flush=True)
        return True
    raise RuntimeError(f"Unknown SMS_BACKEND '{backend}'")
