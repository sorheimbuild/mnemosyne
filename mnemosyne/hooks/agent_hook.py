"""Hook that watches a transcription log and auto-saves new messages as
memories. Feed it the path of a Hermes/other chat transcript that is appended to
as the conversation continues. Best-effort daemon: it tails the file and writes
new lines, then exits.
"""

from __future__ import annotations

import time
from pathlib import Path

from .config import Config
from .extractors import get_backend
from .store import Store


def tail(path: Path, *, interval: float = 2.0) -> None:
    store = Store(Config())
    backend = get_backend(store.config.extractor)
    known = set()
    try:
        last = path.stat().st_size
    except FileNotFoundError:
        last = 0
    while True:
        try:
            size = path.stat().st_size
        except FileNotFoundError:
            time.sleep(interval)
            continue
        if size < last:  # rotated/truncated
            last = 0
        with path.open("r", encoding="utf-8", errors="replace") as fh:
            fh.seek(last)
            for line in fh:
                line = line.strip()
                if not line.startswith("+"):
                    continue
                msg = line[1:].strip()
                if not msg or msg in known:
                    continue
                known.add(msg)
                result = backend["classify"](msg)
                store.add(
                    text=result["redacted_text"],
                    tier=result["tier"],
                    tags=["auto", "from-tail"],
                    source="tail-hook",
                    confidence=result["confidence"],
                )
            last = size
        time.sleep(interval)


if __name__ == "__main__":  # pragma: no cover
    import sys
    if len(sys.argv) != 2:
        print(f"usage: {sys.argv[0]} <transcript.log>", file=sys.stderr)
        sys.exit(2)
    tail(Path(sys.argv[1]))
