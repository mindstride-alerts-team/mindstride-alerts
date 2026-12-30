"""Local settings with explicit, independent service checks."""

import os
import re
from dataclasses import dataclass, field, fields
from pathlib import Path

from dotenv import dotenv_values

DISCLAIMER = (
    "Hackathon prototype. Not a medical device. "
    "It gives no medical advice and uses made-up data only."
)


@dataclass(frozen=True, repr=False)
class Config:
    """Unvalidated settings kept out of object representations."""

    openai_api_key: str = field(default="", repr=False)
    openai_model: str = ""
    smtp_host: str = ""
    smtp_port: str = ""
    smtp_username: str = ""
    smtp_password: str = field(default="", repr=False)
    smtp_security: str = ""
    smtp_from: str = ""
    test_email_recipient: str = ""

    def validate_openai(self) -> None:
        """Require both AI settings only when AI is requested."""
        if not self.openai_api_key.strip() or not self.openai_model.strip():
            raise ValueError("Set OPENAI_API_KEY and OPENAI_MODEL")

    def validate_smtp(self) -> None:
        """Require TLS and one dedicated test address before SMTP use."""
        if not all(v.strip() for v in (self.smtp_host, self.smtp_username, self.smtp_password)):
            raise ValueError("Set SMTP_HOST, SMTP_USERNAME and SMTP_PASSWORD")
        if self.smtp_security.lower() not in {"ssl", "starttls"}:
            raise ValueError("SMTP_SECURITY must be ssl or starttls")
        if not re.fullmatch(r"[0-9]{1,5}", self.smtp_port) or not 1 <= int(self.smtp_port) <= 65535:
            raise ValueError("Invalid SMTP_PORT")
        for address in (self.smtp_from, self.test_email_recipient):
            if not re.fullmatch(r"[^\s@,;<>]+@[^\s@,;<>]+", address):
                raise ValueError("Set single SMTP_FROM and TEST_EMAIL_RECIPIENT addresses")


def load_config(path: Path = Path(".env")) -> Config:
    """Load optional local defaults without changing process variables."""
    local = dotenv_values(path, interpolate=False)
    values = {}
    for item in fields(Config):
        key = item.name.upper()
        values[item.name] = os.environ.get(key, local.get(key) or "")
    return Config(**values)
