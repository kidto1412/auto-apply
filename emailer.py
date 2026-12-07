from __future__ import annotations

import smtplib
from email.message import EmailMessage
from pathlib import Path
from config import APPLICANT, SMTP_HOST, SMTP_PASSWORD, SMTP_PORT, SMTP_USER


def can_send_email() -> bool:
    return bool(SMTP_HOST and SMTP_USER and SMTP_PASSWORD)


def send_application_email(
    to_email: str,
    subject: str,
    body: str,
    cv_path: Path,
) -> tuple[bool, str]:
    """
    Send an application email with the matched CV PDF attached.
    Returns (success, message).
    """
    if not can_send_email():
        return False, "SMTP credentials not configured in .env (SMTP_PASSWORD missing)."

    if not cv_path.exists():
        return False, f"CV file missing: {cv_path}"

    msg = EmailMessage()
    msg["From"] = f"{APPLICANT['name']} <{SMTP_USER}>"
    msg["To"] = to_email
    msg["Subject"] = subject
    msg.set_content(body)

    pdf_bytes = cv_path.read_bytes()
    msg.add_attachment(
        pdf_bytes,
        maintype="application",
        subtype="pdf",
        filename=cv_path.name,
    )

    try:
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=30) as server:
            server.starttls()
            server.login(SMTP_USER, SMTP_PASSWORD)
            server.send_message(msg)
        return True, f"Email sent to {to_email} with {cv_path.name}"
    except Exception as exc:
        return False, f"SMTP error: {exc}"
