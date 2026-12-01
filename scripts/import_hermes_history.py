#!/usr/bin/env python3
"""Standalone one-shot importer for a Hermes chat log.

Usage:
    python scripts/import_hermes_history.py <path-to-.hermes_history> [--tier all|usual|sensitive]

Reads the Hermes chat log, classifies each message, and imports it into a fresh
Mnemosyne store (created under the default data dir). Prints a import summary.
"""

from __future__ import annotations

import argparse
import sys

from mnemosyne.config import Config
from mnemosyne.importers.hermes_history import import_file
from mnemosyne.store import Store


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Import a Hermes chat log into Mnemosyne.")
    parser.add_argument("path", help="Path to a .hermes_history chat log")
    parser.add_argument(
        "--tier",
        choices=["usual", "sensitive"],
        default="usual",
        help="Force every imported message into this tier (default auto-classify)",
    )
    parser.add_argument("--data-dir", default=None, help="Override the data dir")
    args = parser.parse_args(argv)

    cfg = Config()
    if args.data_dir:
        cfg._cfg["data_dir"] = args.data_dir
    store = Store(cfg)

    with open(args.path, encoding="utf-8", errors="replace") as fh:
        count = import_file(store, cfg, fh, tier_hint=args.tier)

    print(f"imported {count} message(s) into {store.config.data_dir}")
    for tier, info in store.stats()["by_tier"].items():
        print(f"  tier={tier}: {info['live']} live memory(ies)")
    return 0
