"""Optional Free Email SMTP Alert Client (e.g., Gmail App Password).

Runs on the Python backend when EMAIL_ENABLED=true in .env.
Credentials remain strictly in .env and are never exposed to the frontend.
"""

from __future__ import annotations

import asyncio
import logging
import smtplib
from email.message import EmailMessage
from typing import Optional, Tuple

logger = logging.getLogger(__name__)


class EmailAlertClient:
    """Async wrapper around standard-library SMTP_SSL / STARTTLS for urgent email alerts."""

    def __init__(
        self,
        *,
        enabled: bool = False,
        smtp_host: str = "smtp.gmail.com",
        smtp_port: int = 587,
        smtp_user: str = "",
        smtp_password: str = "",
        to_email: str = "",
    ) -> None:
        self.enabled = enabled
        self.smtp_host = smtp_host
        self.smtp_port = smtp_port
        self.smtp_user = smtp_user
        self.smtp_password = smtp_password
        self.to_email = to_email

    @property
    def is_configured(self) -> bool:
        return (
            self.enabled
            and bool(self.smtp_host)
            and bool(self.smtp_user)
            and bool(self.smtp_password)
            and bool(self.to_email)
        )

    def _send_sync(self, subject: str, body: str) -> None:
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = self.smtp_user
        msg["To"] = self.to_email
        msg.set_content(body)

        with smtplib.SMTP(self.smtp_host, self.smtp_port, timeout=15) as server:
            server.starttls()
            server.login(self.smtp_user, self.smtp_password)
            server.send_message(msg)

    async def send_email(self, subject: str, body: str) -> Tuple[str, Optional[str]]:
        if not self.is_configured:
            return "skipped_unconfigured", "Email alerts disabled or SMTP credentials not set"
        try:
            await asyncio.to_thread(self._send_sync, subject, body)
            return "sent", None
        except Exception as exc:
            logger.error("Email alert failed: %s", exc)
            return "failed", str(exc)
