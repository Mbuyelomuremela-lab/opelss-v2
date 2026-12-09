"""Outgoing SMS.

SMS_BACKEND picks the gateway:

- console:   written to the server log (development, or until a gateway account is set up)
- smsportal: SMSPortal (South Africa). SMS_USERNAME = Client ID, SMS_PASSWORD = API secret.
- bulksms:   BulkSMS.com. SMS_USERNAME / SMS_PASSWORD = API token ID / token secret (or account login).
- twilio:    Twilio. SMS_USERNAME = Account SID, SMS_PASSWORD = Auth token, SMS_SENDER = the Twilio number
             or Messaging Service SID (MG...).

Numbers are sent in international (E.164) form. Local numbers such as 071 234 5678 get SMS_COUNTRY_CODE
(default 27, South Africa) in place of the leading 0.

SMS_REDIRECT_TO (optional) sends every SMS to that one number instead, while testing.

`send_sms` never raises: a failure is logged and False is returned.
"""
import base64
import json
import re
import urllib.error
import urllib.parse
import urllib.request

from flask import current_app

TIMEOUT = 15


def to_e164(number, country_code="27"):
    """'071 234 5678' -> '+27712345678'; '+27 71 234 5678' / '0027712345678' -> '+27712345678'.
    Returns None when it doesn't look like a phone number."""
    digits = re.sub(r"[^\d+]", "", str(number or ""))
    if digits.startswith("+"):
        digits = digits[1:]
    elif digits.startswith("00"):
        digits = digits[2:]
    elif digits.startswith("0"):
        digits = country_code + digits[1:]
    if not digits.isdigit() or not 8 <= len(digits) <= 15:
        return None
    return "+" + digits


def _log_console(number, text):
    banner = "=" * 60
    current_app.logger.warning("\n%s\nSMS to: %s\n\n%s\n%s", banner, number, text, banner)
    print(f"\n{banner}\nSMS to: {number}\n\n{text}\n{banner}\n", flush=True)


def _basic(user, secret):
    return "Basic " + base64.b64encode(f"{user}:{secret}".encode()).decode()


def _post(url, headers, data, form=False):
    body = urllib.parse.urlencode(data).encode() if form else json.dumps(data).encode()
    headers = {"Accept": "application/json",
               "Content-Type": "application/x-www-form-urlencoded" if form else "application/json", **headers}
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code} from gateway: {e.read().decode('utf-8', 'replace')[:300]}") from None


def _smsportal(cfg, number, text):
    # https://docs.smsportal.com - Basic auth with ClientID:APISecret
    status, body = _post("https://rest.smsportal.com/v1/bulkmessages",
                         {"Authorization": _basic(cfg["SMS_USERNAME"], cfg["SMS_PASSWORD"])},
                         {"messages": [{"content": text, "destination": number}]})
    return status, body


def _bulksms(cfg, number, text):
    # https://www.bulksms.com/developer/json/v1/ - Basic auth with token id:secret
    data = {"to": number, "body": text}
    if cfg.get("SMS_SENDER"):
        data["from"] = cfg["SMS_SENDER"]
    return _post("https://api.bulksms.com/v1/messages",
                 {"Authorization": _basic(cfg["SMS_USERNAME"], cfg["SMS_PASSWORD"])}, data)


def _twilio(cfg, number, text):
    sid, sender = cfg["SMS_USERNAME"], cfg.get("SMS_SENDER") or ""
    if not sender:
        raise ValueError("SMS_SENDER (Twilio number or Messaging Service SID) is not set")
    data = {"To": number, "Body": text}
    data["MessagingServiceSid" if sender.startswith("MG") else "From"] = sender
    return _post(f"https://api.twilio.com/2010-04-01/Accounts/{urllib.parse.quote(sid)}/Messages.json",
                 {"Authorization": _basic(sid, cfg["SMS_PASSWORD"])}, data, form=True)


GATEWAYS = {"smsportal": _smsportal, "bulksms": _bulksms, "twilio": _twilio}


def send_sms(number, text):
    """Send one SMS. Returns True when the gateway accepted it, False otherwise."""
    cfg = current_app.config
    backend = (cfg.get("SMS_BACKEND") or "console").lower()
    target = cfg.get("SMS_REDIRECT_TO") or number
    dest = to_e164(target, str(cfg.get("SMS_COUNTRY_CODE") or "27"))
    if dest is None:
        current_app.logger.warning("SMS not sent: '%s' is not a valid phone number", target)
        return False
    if backend == "console":
        _log_console(dest, text)
        return True
    try:
        gateway = GATEWAYS.get(backend)
        if gateway is None:
            raise ValueError(f"Unknown SMS_BACKEND '{backend}' (use console, smsportal, bulksms or twilio)")
        if not cfg.get("SMS_USERNAME") or not cfg.get("SMS_PASSWORD"):
            raise ValueError("SMS_USERNAME and SMS_PASSWORD must be set")
        status, _ = gateway(cfg, dest, text)
        if not 200 <= status < 300:
            raise RuntimeError(f"gateway answered HTTP {status}")
        current_app.logger.info("SMS sent to %s via %s", dest, backend)
        return True
    except Exception:  # noqa: BLE001 - a gateway problem must not break the request
        current_app.logger.exception("SMS to %s via %s failed", dest, backend)
        return False
