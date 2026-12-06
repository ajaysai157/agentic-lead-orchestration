"""PII masking helpers to keep logs and error outputs privacy-safe."""

import re
from typing import Any

_EMAIL_RE = re.compile(r"([a-zA-Z0-9._%+\-]{1,64})@([a-zA-Z0-9.\-]+\.[a-zA-Z]{2,})")
_PHONE_RE = re.compile(r"(?<!\w)(\+?\d[\d\s\-()]{6,}\d)(?!\w)")


def mask_email(email: str | None) -> str | None:
    """Mask local part of an email address (e.g. a***@example.com)."""
    if not email:
        return email
    match = _EMAIL_RE.fullmatch(email.strip())
    if not match:
        return "***"
    local, domain = match.group(1), match.group(2)
    visible = local[0] if len(local) >= 1 else "*"
    return f"{visible}***@{domain}"


def mask_phone(phone: str | None) -> str | None:
    """Mask all but the last 3 digits of a phone number."""
    if not phone:
        return phone
    digits = re.sub(r"\D", "", phone)
    if len(digits) <= 3:
        return "***"
    return f"***{digits[-3:]}"


def mask_text_pii(text: str) -> str:
    """Redact inline email addresses and phone numbers from arbitrary text."""
    if not text:
        return text
    masked = _EMAIL_RE.sub(lambda m: f"{m.group(1)[0]}***@{m.group(2)}", text)
    masked = _PHONE_RE.sub(lambda m: mask_phone(m.group(1)) or "***", masked)
    return masked


def mask_dict_pii(payload: Any) -> Any:
    """Recursively mask sensitive keys and inline PII in dicts/lists for logging."""
    sensitive_keys = {"email", "phone", "mobile", "contact_email", "contact_phone", "password", "api_key", "secret", "token"}
    if isinstance(payload, dict):
        result = {}
        for key, value in payload.items():
            lowered = str(key).lower()
            if lowered in {"password", "api_key", "secret", "token", "smtp_password", "admin_api_key"}:
                result[key] = "[REDACTED]"
            elif lowered in {"email", "contact_email"} and isinstance(value, str):
                result[key] = mask_email(value)
            elif lowered in {"phone", "mobile", "contact_phone"} and isinstance(value, str):
                result[key] = mask_phone(value)
            elif lowered in sensitive_keys and isinstance(value, str):
                result[key] = "[MASKED]"
            else:
                result[key] = mask_dict_pii(value)
        return result
    if isinstance(payload, list):
        return [mask_dict_pii(item) for item in payload]
    if isinstance(payload, str):
        return mask_text_pii(payload)
    return payload
