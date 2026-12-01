"""Command-line interface for Mnemosyne.

Usage:
    mnemosyne init
    mnemosyne add "my text" [--tier usual|sensitive] [--tags a,b]
    mnemosyne list [--tier usual|sensitive] [--limit N]
    mnemosyne search QUERY [--tier usual|sensitive] [--limit N]
    mnemosyne forget ID [--hard]
    mnemosyne prune [--after-days N] [--dry-run]
    mnemosyne stats
    mnemosyne import FILE [--tier usual|sensitive]
    mnemosyne export FILE [--tier all|usual|sensitive]
    mnemosyne freeze DIR
    mnemosyne hook FILE

Examples:
    mnemosyne init
    mnemosyne add "I prefer concise, direct answers"
    mnemosyne add "My phone number is +919876543210" --tier sensitive
    mnemosyne search "phone"
    mnemosyne import ~/.hermes_history
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

from mnemosyne.config import Config
from mnemosyne.extractors import get_backend
from mnemosyne.store import Store
from mnemosyne.importers.hermes_history import import_file


# ------------------------------------------------------------------ helpers
def _load_store() -> tuple[Config, Store]:
    cfg = Config()
    store = Store(cfg)
    return cfg, store


def _ensure_dirs(cfg: Config) -> None:
    for tier in ("usual", "sensitive"):
        cfg.tier_dirs[tier].mkdir(parents=True, exist_ok=True)


def _get_vault(cfg: Config):
    """Return an active SecretVault, or None when crypto is unavailable."""
    try:
        from mnemosyne.encrypt import SecretVault
        return SecretVault(cfg.sensitive_key_path)
    except Exception:
        return None


def _prompt_sudo() -> str:
    """Read a sudo code without echoing it on the terminal."""
    try:
        import termios, tty
        fd = sys.stdin.fileno()
        old = termios.tcgetattr(fd)
        try:
            tty.setraw(fd)
            return sys.stdin.readline().rstrip("\n")
        finally:
            termios.tcsetattr(fd, termios.TCSANOW, old)
    except Exception:
        import getpass
        return getpass.getpass("🔐 sudo code: ")


def _resolve_sudo(value: str | None) -> str | None:
    """Normalize the --sudo argument into a code; None means 'on demand'."""
    if value is None:
        return None
    if value is True:
        return _prompt_sudo().strip() or None
    return value.strip() or None


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="mnemosyne",
        description="Local, two-tier persistent memory for AI agents.",
    )
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser("init", help="Create data dir + default config + secret key")
    sub.add_parser("stats", help="Print memory statistics")

    a = sub.add_parser("add", help="Add a memory")
    a.add_argument("text", nargs="+", help="Text of the memory")
    a.add_argument("--tier", choices=["usual", "sensitive"], default=None,
                   help="Tier (default: auto-classify, sensitive if PII detected)")
    a.add_argument("--tags", default="", help="Comma-separated tags")
    a.add_argument("--source", default="manual", help="Source label")
    a.add_argument("--confidence", type=float, default=0.0,
                   help="Override confidence (0 = use classifier)")
    a.add_argument("--raw", action="store_true",
                   help="Store the exact text (no rule-based redaction); still "
                        "encrypted when tier=sensitive")

    a = sub.add_parser("list", help="List memories")
    a.add_argument("--tier", choices=["usual", "sensitive"], default=None)
    a.add_argument("--limit", type=int, default=50)
    a.add_argument("--sudo", nargs="?", const=True, default=None, metavar="CODE",
                   help="Unlock the confidential tier; prompt for CODE if omitted")

    a = sub.add_parser("search", help="Search memories")
    a.add_argument("query", help="Search query (substring match on text/tags)")
    a.add_argument("--tier", choices=["usual", "sensitive"], default=None)
    a.add_argument("--limit", type=int, default=20)
    a.add_argument("--sudo", nargs="?", const=True, default=None, metavar="CODE",
                   help="Unlock the confidential tier; prompt for CODE if omitted")

    a = sub.add_parser("forget", help="Delete a memory (soft by default)")
    a.add_argument("id", help="Memory id")
    a.add_argument("--hard", action="store_true", help="Permanently delete")

    a = sub.add_parser("prune", help="Remove soft-deleted memories older than N days")
    a.add_argument("--after-days", type=int, default=0, help="Days old (default 30)")
    a.add_argument("--dry-run", action="store_true")

    a = sub.add_parser("import", help="Import a chat log or JSONL")
    a.add_argument("path", help="Path to .hermes_history, .txt, or JSONL")
    a.add_argument("--tier", choices=["usual", "sensitive"], default=None,
                   help="Force tier for plain-text/JSONL imports")

    a = sub.add_parser("export", help="Dump memories to a JSONL file")
    a.add_argument("path", help="Output JSONL path")
    a.add_argument("--tier", choices=["all", "usual", "sensitive"], default="all")

    a = sub.add_parser("freeze", help="Snapshot data dir to a dated folder")
    a.add_argument("dir", help="Snapshot directory name")

    a = sub.add_parser("hook", help="Tail a transcript log and auto-save messages")
    a.add_argument("path", help="Path to a transcription log (Hermes-style)")

    s = sub.add_parser("sudo", help="Manage the confidential-recall sudo gate")
    s.add_argument("action", choices=["on", "off"],
                   help="'on <token>' enables the gate; 'off' disables it")
    s.add_argument("token", nargs="?", default=None,
                   help="Sudo code/token; required with 'on'")
    return p


# --------------------------------------------------------------- commands
def cmd_init(args) -> int:
    cfg, store = _load_store()
    cfg.save()
    _ensure_dirs(cfg)
    vault = _get_vault(cfg)
    print(f"data dir  : {store.dir}")
    for tier, d in cfg.tier_dirs.items():
        print(f"  {tier:8s}: {d.absolute()}")
    if vault is not None:
        print(f"secret key: {cfg.sensitive_key_path}")
    else:
        print("secret key: n/a -- enable the sensitive tier with 'mnemosyne[crypto]'")
    print(f"memories  : {store.stats()['live']}")
    return 0


def _print_mem(mem) -> None:
    tags = ",".join(mem.tags) if mem.tags else "-"
    print(f"[{mem.id}] ({mem.tier:8s} conf={mem.confidence:.2f}) [{tags}]")
    print(f"    {mem.text[:160]}{'...' if len(mem.text) > 160 else ''}")


def cmd_list(args) -> int:
    cfg, store = _load_store()
    sudo_token = None
    if cfg.sudo_enabled:
        sudo_token = _resolve_sudo(args.sudo)
    for m in store.list_memories(tier=args.tier, limit=args.limit,
                                 sudo_token=sudo_token):
        _print_mem(m)
    return 0


def cmd_add(args) -> int:
    cfg, store = _load_store()
    text = " ".join(args.text).strip()
    if not text:
        print("nothing to add", file=sys.stderr)
        return 1

    backend = get_backend(cfg.extractor)
    if args.raw:
        stored_text = text
        tier = args.tier if args.tier else "usual"
        confidence = args.confidence if args.confidence > 0 else 1.0
    else:
        result = backend["classify"](text)
        stored_text = result["redacted_text"]
        tier = args.tier if args.tier else result["tier"]
        confidence = args.confidence if args.confidence > 0 else result["confidence"]

    vault = _get_vault(cfg)
    try:
        mem = store.add(
            text=stored_text,
            tier=tier,
            tags=[t.strip() for t in args.tags.split(",") if t.strip()]
                 if args.tags else [],
            source=args.source,
            confidence=confidence,
            vault=vault,
        )
    except Exception as exc:
        print(f"add failed: {exc}", file=sys.stderr)
        return 1
    _print_mem(mem)
    print(f"-> tier={mem.tier}  confidence={mem.confidence:.2f}")
    return 0


def cmd_search(args) -> int:
    cfg, store = _load_store()
    vault = _get_vault(cfg)
    sudo_token = None
    if cfg.sudo_enabled:
        sudo_token = _resolve_sudo(args.sudo)
    for m in store.search(args.query, tier=args.tier, vault=vault,
                          sudo_token=sudo_token):
        _print_mem(m)
        print(f"    score={m.score:.2f}")
    return 0


def cmd_forget(args) -> int:
    cfg, store = _load_store()
    ok = store.delete(args.id, hard=args.hard)
    print(f"forgotten={ok}")
    return 0 if ok else 1


def cmd_prune(args) -> int:
    cfg, store = _load_store()
    if args.dry_run:
        print(f"[dry-run] would remove {store.prune(0)} deleted entries")
        return 0
    n = store.prune(args.after_days)
    print(f"pruned={n}")
    return 0


def cmd_stats(args) -> int:
    cfg, store = _load_store()
    s = store.stats()
    print(f"total={s['total']}  live={s['live']}")
    for tier, info in s["by_tier"].items():
        print(f"  {tier:8s}: total={info['total']}  live={info['live']}")
    return 0


def cmd_import(args) -> int:
    cfg, store = _load_store()
    path = Path(args.path)
    if path.suffix in (".hermes_history", ".log", ".txt"):
        with open(path, encoding="utf-8", errors="replace") as fh:
            n = import_file(store, cfg, fh, tier_hint=args.tier)
    else:
        # Plain text or JSONL: one record per line.
        n = 0
        with open(path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                rec = None
                try:
                    rec = json.loads(line)
                except Exception:
                    rec = None
                if isinstance(rec, dict):
                    text = rec.get("text") or rec.get("content") or json.dumps(rec)
                    tier = rec.get("tier") or args.tier or "usual"
                    tags = rec.get("tags") or []
                    source = rec.get("source") or "import"
                else:
                    text, tier, tags, source = line, args.tier or "usual", [], "import"
                tier = tier if tier in ("usual", "sensitive") else "usual"
                store.add(
                    text=str(text), tier=tier, tags=tags or [],
                    source=str(source), confidence=1.0,
                )
                n += 1
    print(f"imported {n} memory(ies) into {store.dir}")
    return 0


def cmd_export(args) -> int:
    cfg, store = _load_store()
    tier = args.tier
    out = []
    for m in store.list_memories(tier=None if tier == "all" else tier):
        out.append(m.to_dict())
    Path(args.path).write_text(
        "".join(json.dumps(o, ensure_ascii=False) + "\n" for o in out),
        encoding="utf-8",
    )
    print(f"exported {len(out)} memory(ies) -> {args.path}")
    return 0


def cmd_freeze(args) -> int:
    cfg, store = _load_store()
    now = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    dest = cfg.data_dir.parent / "snapshots" / f"{now}_{args.dir}"
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copytree(cfg.data_dir, dest, dirs_exist_ok=True)
    print(f"frozen -> {dest}")
    return 0


def cmd_hook(args) -> int:
    from mnemosyne.hooks.agent_hook import tail
    tail(Path(args.path))
    return 0


def cmd_sudo(args) -> int:
    """Manage the confidential-recall sudo gate."""
    cfg, _ = _load_store()
    if args.action == "off":
        cfg._cfg["sudo_enabled"] = False
        cfg._cfg["sudo_salt"] = None
        cfg._cfg["sudo_hash"] = None
        cfg.save()
        print("sudo gate off")
        return 0
    if args.token is None:
        print("usage: mnemosyne sudo on <CODE>", file=sys.stderr)
        return 1
    cfg.set_sudo(args.token)
    cfg.save()
    print("sudo gate on -- confidential tier now needs a verified sudo code to recall")
    return 0


# ------------------------------------------------------------------- main
def main(argv=None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        return dispatch[args.command](args)
    except KeyboardInterrupt:
        return 130


dispatch = {
    "init": cmd_init,
    "stats": cmd_stats,
    "list": cmd_list,
    "add": cmd_add,
    "search": cmd_search,
    "forget": cmd_forget,
    "prune": cmd_prune,
    "import": cmd_import,
    "export": cmd_export,
    "freeze": cmd_freeze,
    "hook": cmd_hook,
    "sudo": cmd_sudo,
}


if __name__ == "__main__":
    sys.exit(main())
