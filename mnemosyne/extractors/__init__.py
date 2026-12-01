"""Extractor backend registry.

Supported backends:
    rule    -- pure-Python, regex-based classification, no keys, no network
    llm     -- (stub) a future LLM-backed classifier returning the same dict
               shape as :mod:`mnemosyne.extractors.rules.classify`.

Usage::

    from mnemosyne import get_backend
    backend = get_backend("rule")
    info = backend["classify"]("my message")
"""

from __future__ import annotations

from . import rules

_BACKENDS = {
    "rule": {"name": "rule-based rules", "classify": rules.classify},
    "llm": {"name": "LLM-backed (stub)", "classify": None},
}


def get_backend(name: str = "rule") -> dict:
    """Return the backend dict for ``name``. Raises ValueError on unknown names."""
    if name not in _BACKENDS:
        raise ValueError(
            f"unknown extractor backend {name!r}; available: {sorted(_BACKENDS)}"
        )
    return _BACKENDS[name]
