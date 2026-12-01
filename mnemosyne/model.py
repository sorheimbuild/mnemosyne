"""Core data model: one memory entry, and the scored result of a search."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class Memory:
    """A single stored fact. 'text' is the plain sentence for 'usual' tier and
    an opaque Fernet token for the 'sensitive' tier."""

    id: str
    text: str
    tier: str  # "usual" | "sensitive"
    tags: list = field(default_factory=list)
    confidence: float = 1.0
    source: str = ""  # e.g. "manual", ".hermes_history", "transcript"
    redacted: bool = False  # whether sensitive text was partially masked on write
    deleted: bool = False
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)

    def touch(self) -> None:
        self.updated_at = time.time()

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "text": self.text,
            "tier": self.tier,
            "tags": self.tags,
            "confidence": self.confidence,
            "source": self.source,
            "redacted": self.redacted,
            "deleted": self.deleted,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Memory":
        return cls(
            id=d["id"],
            text=d["text"],
            tier=d["tier"],
            tags=d.get("tags", []),
            confidence=d.get("confidence", 1.0),
            source=d.get("source", ""),
            redacted=bool(d.get("redacted", False)),
            deleted=bool(d.get("deleted", False)),
            created_at=d.get("created_at", time.time()),
            updated_at=d.get("updated_at", time.time()),
        )


@dataclass
class FoundMemory(Memory):
    """A Memory that also carries a search relevance score."""

    score: float = 0.0
