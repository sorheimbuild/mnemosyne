"""Rule-based memory extractor (no keys, no network).

Classifies a raw message into a tier and tries to redact personally-identifiable
information (PII) before it touches storage. Used by default; an LLM backend
can be added later for refinement.

Usage::

    from mnemosyne.extractors import get_backend
    backend = get_backend("rule")
    info = backend["classify"]("my message")
"""

from __future__ import annotations

import re

# (label, compiled_regex) - order matters: longer/more specific first
REDACTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("ssn", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("ip", re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")),
    ("credit_card", re.compile(r"\b(?:\d{4}[- ]?){3}\d{4}\b")),
    ("phone", re.compile(r"\b(?:\+?91[\-\s]?)?[6-9]\d{9}\b")),
    ("email", re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")),
    (
        "api_key",
        re.compile(r"(?i)\b(?:api[_-]?key|apikey|secret|password|passwd|token)\b\s*[:=]\s*['\"]?[A-Za-z0-9_\-]{12,}"),
    ),
    ("private_key", re.compile(r"(?is)-----BEGIN [A-Z ]*PRIVATE KEY-----")),
]

# Fallback: anything that looks like a long hex/number blob often used as keys
LONG_BLOB = re.compile(r"\b[a-f0-9]{32,}\b", re.IGNORECASE)

_MARK = "[REDACTED:%s]"


def classify(text: str) -> dict:
    """Return a dict with tier, confidence, redacted_text, redacted, detected."""
    detected: list[str] = []
    redacted = text

    def _swap(name: str, pattern: re.Pattern[str]) -> None:
        nonlocal redacted
        if pattern.search(redacted):
            redacted = pattern.sub(_MARK % name, redacted, count=0)
            detected.append(name)

    for name, pat in REDACTION_PATTERNS:
        _swap(name, pat)
    if LONG_BLOB.search(redacted):
        redacted = LONG_BLOB.sub(_MARK % "keyblob", redacted, count=0)
        detected.append("keyblob")

    if detected:
        confidence = min(0.95, 0.55 + 0.08 * len(detected))
        return {
            "tier": "sensitive",
            "confidence": confidence,
            "redacted_text": redacted,
            "redacted": True,
            "detected": detected,
        }

    # No PII found -> safe to keep plain.
    return {
        "tier": "usual",
        "confidence": 0.9,
        "redacted_text": text,
        "redacted": False,
        "detected": [],
    }
