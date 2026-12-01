"""Persistence: SQLite index + per-tier human blob files.

Layout (data_dir):
    memory/                 # the 'usual' tier: one readable JSON file per memory
        <id>.json
    secrets/                # the 'sensitive' tier: one encrypted blob per memory
        <id>.txt.enc
    mnemosyne.db            # index + search table

The SQLite DB is the single source of truth for metadata and for the on-disk
blob locations; the tier dirs hold the actual content (readable or encrypted).
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Optional

from .config import Config
from .model import Memory, FoundMemory

SEARCHABLE_FIELDS = ("text", "tags")


class SudoDeniedError(Exception):
    """Raised when a sudo code does not unlock confidential-tier recall."""


class Store:
    def __init__(self, config: Config | None = None):
        self.config = config or Config()
        self.dir = self.config.data_dir
        self.dir.mkdir(parents=True, exist_ok=True)  # ensure the DB file's directory exists
        self.vault = self.config.vault  # encrypted at-rest vault for sensitive tier
        self.conn = sqlite3.connect(self.dir / "mnemosyne.db", check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        self._init_schema()
        self._seed_tier_dirs()

    # ------------------------------------------------------------------ setup
    def _seed_tier_dirs(self) -> None:
        for tier in ("usual", "sensitive"):
            (self.config.tier_dirs[tier]).mkdir(parents=True, exist_ok=True)

    def _init_schema(self) -> None:
        self.conn.executescript(
            """
            create table if not exists memories (
                id         text primary key,
                text       text not null,
                tier       text not null check (tier in ('usual','sensitive')),
                blob_path  text not null,
                tags       text not null default '[]',
                confidence real not null default 1.0,
                source     text not null default '',
                redacted   integer not null default 0,
                deleted    integer not null default 0,
                created_at real not null,
                updated_at real not null
            );
            create index if not exists idx_tier on memories(tier);
            create index if not exists idx_deleted on memories(deleted);
            """
        )
        self.conn.commit()

    # ------------------------------------------------------------- public CRUD
    def add(self, text: str, tier: str, tags: list[str] | None = None,
            source: str = "manual", confidence: float = 1.0,
            vault=None) -> Memory:
        """Persist a memory. Secrets are encrypted through `vault` when present."""
        if tier not in ("usual", "sensitive"):
            raise ValueError(f"unknown tier {tier!r}; use 'usual' or 'sensitive'")

        rid = self._next_id()
        blob_name = f"{rid}.json" if tier == "usual" else f"{rid}.txt.enc"
        blob_path = (self.config.tier_dirs[tier] / blob_name).resolve()

        with self._lock:
            if tier == "sensitive" and vault is None:
                vault = self.vault
            if tier == "sensitive" and vault is not None:
                text = vault.safe_store(text)  # becomes the stored 'text'
            # If a blob for this id already exists from a previous session, reuse it
            existing = self._find_by_id(rid)
            if existing is not None and existing["blob_path"] == str(blob_path):
                return existing  # unchanged duplicate

            self._write_blob(rid, tier, text, blob_path)
            cur = self.conn.execute(
                """
                insert into memories
                    (id, text, tier, blob_path, tags, confidence, source,
                     redacted, deleted, created_at, updated_at)
                values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rid, text, tier, str(blob_path), json.dumps(tags or []),
                    confidence, source, 1 if tier == "sensitive" else 0,
                    0, time.time(), time.time(),
                ),
            )
            self.conn.commit()
            return self.get(rid)

    def _find_by_id(self, rid: str) -> Optional[sqlite3.Row]:
        return self.conn.execute(
            "select * from memories where id = ?", (rid,)
        ).fetchone()

    def _next_id(self) -> str:
        # deterministic but unique per new memory within a store
        with self._lock:
            cur = self.conn.execute("select coalesce(max(cast(substr(id, 8) as integer)), 0) from memories")
            n = cur.fetchone()[0] or 0
        return f"mnemo-{n + 1:08x}"

    def _write_blob(self, rid: str, tier: str, text: str, blob_path: Path) -> None:
        if blob_path.exists():
            return
        if tier == "usual":
            (self.config.tier_dirs["usual"] / f"{rid}.json").write_text(
                json.dumps({"id": rid, "tier": "usual", "text": text}, indent=2) + "\n"
            )
        else:
            (self.config.tier_dirs["sensitive"] / f"{rid}.txt.enc").write_bytes(
                text.encode("utf-8")  # 'text' is already an encrypted Fernet token
            )

    def get(self, rid: str) -> Optional[Memory]:
        row = self._find_by_id(rid)
        return self._row_to_mem(row) if row else None

    def list_memories(self, tier: str | None = None, limit: int = 100,
                      sudo_token: str | None = None) -> list[Memory]:
        sql = "select * from memories where deleted = 0"
        args: list[Any] = []
        if tier:
            sql += " and tier = ?"
            args.append(tier)
        sql += " order by updated_at desc limit ?"
        args.append(limit)
        rows = self.conn.execute(sql, args).fetchall()
        out: list[Memory] = []
        for r in rows:
            mem = self._row_to_mem(r)
            if mem.tier == "sensitive" and sudo_token is None:
                continue  # on-demand: confidential tier stays hidden until verified
            out.append(mem)
        return out

    def search(self, query: str, tier: str | None = None,
               limit: int = 20, vault=None,
               sudo_token: str | None = None) -> list[FoundMemory]:
        """Search non-deleted memories containing `query` (case-insensitive).

        Sensitive-tier rows are decrypted on the fly when a ``vault`` is supplied
        (local CLI always passes one); without a vault, sensitive rows are skipped.

        Confidential recall gate (on demand + sudo verification): sensitive-tier
        rows are returned only after a valid sudo code is supplied. Without a code,
        sensitive rows stay hidden on demand; a wrong code raises SudoDeniedError.
        """
        sql = "select * from memories where deleted = 0"
        args: list[Any] = []
        if tier:
            sql += " and tier = ?"
            args.append(tier)
        rows = self.conn.execute(sql, args).fetchall()

        out: list[FoundMemory] = []
        reveal_sensitive = False
        if sudo_token is not None:
            if not self.config.verify_sudo(sudo_token):
                raise SudoDeniedError("sudo verification failed")
            reveal_sensitive = True
        for r in rows:
            mem = self._row_to_mem(r)
            if mem.tier == "sensitive" and not reveal_sensitive:
                continue
            if mem.tier == "sensitive" and vault is not None:
                try:
                    mem.text = vault.safe_retrieve(mem.text)
                except Exception:
                    continue
            if query.lower() in mem.text.lower():
                mem.score = self._relevance(query, mem)
                out.append(mem)
                if len(out) >= limit:
                    break
        return out

    @staticmethod
    def _relevance(query: str, mem: Memory) -> float:
        score = 0.0
        q = query.lower()
        if q in mem.text.lower():
            score += 2.0
        for tag in mem.tags:
            if q in tag.lower():
                score += 1.0
        return score

    def delete(self, rid: str, hard: bool = False) -> bool:
        with self._lock:
            row = self._find_by_id(rid)
            if row is None:
                return False
            if not hard:
                self.conn.execute(
                    "update memories set deleted = 1, updated_at = ? where id = ?",
                    (time.time(), rid),
                )
            else:
                self.conn.execute("delete from memories where id = ?", (rid,))
                (self.config.tier_dirs[row["tier"]] / f"{rid}.json").unlink(missing_ok=True)
                (self.config.tier_dirs[row["tier"]] / f"{rid}.txt.enc").unlink(missing_ok=True)
            self.conn.commit()
        return True

    def prune(self, after_days: int | None = None) -> int:
        if after_days is None:
            after_days = self.config.prune_after_days
        if after_days < 0:
            return 0
        with self._lock:
            if after_days == 0:
                # 0 means "delete every soft-deleted record, regardless of age"
                cur = self.conn.execute("select count(*) from memories where deleted = 1")
                self.conn.execute("delete from memories where deleted = 1")
            else:
                threshold = time.time() - after_days * 86400
                cur = self.conn.execute(
                    "select count(*) from memories where deleted = 1 and updated_at < ?",
                    (threshold,),
                )
                self.conn.execute(
                    "delete from memories where deleted = 1 and updated_at < ?",
                    (threshold,),
                )
            n = cur.fetchone()[0]
            self.conn.commit()
        return n

    def stats(self) -> dict[str, Any]:
        with self._lock:
            rows = self.conn.execute(
                "select tier, count(*) as c, sum(case when deleted=0 then 1 else 0 end) as live "
                "from memories group by tier"
            ).fetchall()
            total = self.conn.execute("select count(*) from memories").fetchone()[0]
            live = self.conn.execute(
                "select count(*) from memories where deleted = 0"
            ).fetchone()[0]
        return {
            "total": total,
            "live": live,
            "by_tier": {r["tier"]: {"total": r["c"], "live": r["live"]} for r in rows},
        }

    # ------------------------------------------------------------ JSON helpers
    @staticmethod
    def _row_to_mem(r: sqlite3.Row) -> Memory:
        return Memory(
            id=r["id"],
            text=r["text"],
            tier=r["tier"],
            tags=json.loads(r["tags"] or "[]"),
            confidence=r["confidence"],
            source=r["source"],
            redacted=bool(r["redacted"]),
            deleted=bool(r["deleted"]),
            created_at=r["created_at"],
            updated_at=r["updated_at"],
        )
