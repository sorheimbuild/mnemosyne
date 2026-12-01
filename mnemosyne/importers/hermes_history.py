"""Import from the Hermes chat log (Hermes home: <user_home>/.hermes_history).

Format understood (from that file):
    # 2026-11-27 22:48:17.312288   <- timestamp line
    +<message>                    <- one message

Only non-empty `+` lines become memories. Each message is run through the
rule-based classifier so sensitive content lands in the 'sensitive' tier.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable

from ..config import Config
from ..extractors import get_backend
from ..store import Store

PLUS = re.compile(r"^\+(.*)$")
TS = re.compile(r"^#\s+(.+)$")


def parse(path: Path) -> Iterable[tuple[float | None, str]]:
    """Yield (timestamp, message) for every non-empty message line."""
    ts: float | None = None
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = TS.match(line.strip())
        if m:
            try:
                ts = float(m.group(1).replace(" ", " ").split(".")[0])
            except ValueError:
                ts = None
            continue
        m = PLUS.match(line.strip())
        if m and m.group(1).strip() and ts is not None:
            yield ts, m.group(1).strip()


def import_file(store: Store, cfg: Config, path: Path, tier_hint: str = "usual") -> int:
    backend = get_backend(cfg.extractor)
    count = 0
    for ts, message in parse(path):
        result = backend["classify"](message)
        mem = store.add(
            text=result["redacted_text"],
            tier=result["tier"],
            tags=["import", "hermes-history"],
            source=".hermes_history",
            confidence=result["confidence"],
        )
        count += 1
    return count
