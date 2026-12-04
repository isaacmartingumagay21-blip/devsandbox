"""Sensitive data automatic desensitization gateway for enterprise norms & briefs."""

import re
from typing import Dict, List

DESENSITIZE_RULES = [
    ("API_KEY", re.compile(r"\bsk-[A-Za-z0-9_-]{8,}\b"), "[REDACTED_KEY]"),
    (
        "DB_URL",
        re.compile(r"\b(?:mysql|postgres|postgresql|mongodb|redis)://[^\s'\"`]+", re.IGNORECASE),
        "[REDACTED_DB_URL]",
    ),
    ("PHONE", re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"), "[REDACTED_PHONE]"),
    (
        "PRIVATE_IP",
        re.compile(
            r"\b(?:10\.\d{1,3}\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})\b"
        ),
        "[REDACTED_PRIVATE_IP]",
    ),
    (
        "EMAIL",
        re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
        "[REDACTED_EMAIL]",
    ),
]


def sanitize_text(text: str) -> Dict:
    """Replace sensitive tokens/PII before saving or sending to external LLM APIs."""
    if not text:
        return {"sanitized_text": "", "replacements_count": 0, "detections": []}

    sanitized = text
    total_count = 0
    detections: List[Dict] = []

    for label, pattern, replacement in DESENSITIZE_RULES:
        matches = pattern.findall(sanitized)
        if matches:
            total_count += len(matches)
            detections.append({"type": label, "count": len(matches), "placeholder": replacement})
            sanitized = pattern.sub(replacement, sanitized)

    return {
        "sanitized_text": sanitized,
        "replacements_count": total_count,
        "detections": detections,
    }
