"""Public business-contact extraction."""

from __future__ import annotations

import re
from urllib.parse import urlparse
from .models import Contact

EMAIL_RE = re.compile(r"(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b")
NIGERIAN_PHONE_RE = re.compile(r"(?<!\d)(?:\+234|0)(?:70|71|80|81|90|91)\d{8}(?!\d)")


def extract_contacts(text: str, source: str, source_url: str = "") -> list[Contact]:
    contacts: list[Contact] = []
    seen = set()
    for email in EMAIL_RE.findall(text or ""):
        key = email.lower()
        if key not in seen:
            contacts.append(Contact("email", email, source, source_url, True))
            seen.add(key)
    for phone in NIGERIAN_PHONE_RE.findall(text or ""):
        key = re.sub(r"\D", "", phone)
        if key not in seen:
            contacts.append(Contact("phone", phone, source, source_url, True))
            seen.add(key)
    return contacts


def is_external_url(value: str) -> bool:
    try:
        return urlparse(value).scheme in {"http", "https"}
    except Exception:
        return False
