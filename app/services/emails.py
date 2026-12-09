"""Nicely laid-out e-mails.

Every message is described by the same parts and sent as HTML (for mail apps) plus a matching plain-text
version (fallback, and what the console backend prints):

    send_message(to, subject,
                 heading="Your micro-teaching lesson is booked",
                 greeting="Dear Thandi,",
                 intro=["Your booking is confirmed."],
                 details=[("Reference", "MT-1234"), ("Date", "Wednesday 10 December 2026")],
                 callout="Need to change it? Use the button below.", tone="info",
                 steps=["Open the link", "Enter the code"],
                 code="123456",
                 button=("Manage my booking", url),
                 outro=["If you did not ask for this, ignore this e-mail."])

All text is escaped in the HTML, so names and notes typed by people are safe to pass.
"""
from flask import render_template

from app.services.mailer import send_email

TONES = {  # callout box colours: (background, border, text)
    "info": ("#eef5fb", "#0d3b66", "#0d3b66"),
    "success": ("#eaf6f4", "#2a9d8f", "#1d6f65"),
    "warning": ("#fff5ea", "#f4a261", "#8a4b12"),
    "danger": ("#fdeeee", "#c0392b", "#8e2a20"),
}


def _clean_details(details):
    return [(label, str(value)) for label, value in (details or []) if value not in (None, "")]


def render_text(heading, greeting=None, intro=None, details=None, code=None, code_note=None, steps=None,
                callout=None, button=None, secondary=None, outro=None, **_):
    out = [heading, "=" * min(len(heading), 60), ""]
    if greeting:
        out += [greeting, ""]
    for p in intro or []:
        out += [p, ""]
    if code:
        out += [f"    Your code:  {code}", ""]
        if code_note:
            out += [code_note, ""]
    rows = _clean_details(details)
    if rows:
        width = max(len(label) for label, _ in rows) + 1
        pad = "\n" + " " * (width + 4)  # keep second lines of e.g. an address under the value column
        out += [f"  {(label + ':').ljust(width)}  {pad.join(value.splitlines())}" for label, value in rows] + [""]
    if callout:
        out += [f"* {callout}", ""]
    if steps:
        out += [f"  {i}. {s}" for i, s in enumerate(steps, 1)] + [""]
    if button:
        out += [f"{button[0]}: {button[1]}", ""]
    if secondary:
        out += [f"{secondary[0]}: {secondary[1]}", ""]
    for p in outro or []:
        out += [p, ""]
    return "\n".join(out).rstrip()


def render_html(subject, heading, tone="info", **parts):
    bg, border, ink = TONES.get(tone, TONES["info"])
    return render_template("email/message.html", subject=subject, heading=heading,
                           details=_clean_details(parts.pop("details", None)),
                           callout_style={"bg": bg, "border": border, "ink": ink}, **parts)


def send_message(to, subject, **parts):
    """Send a laid-out e-mail. Returns True when it was handed over (see mailer.send_email)."""
    text = render_text(**parts)
    html = render_html(subject, **parts)
    return send_email(to, subject, text, html=html)
