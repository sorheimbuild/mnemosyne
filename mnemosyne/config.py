"""Configuration: where data lives, the encryption key, and runtime policy."""

from __future__ import annotations

import json
import os
from pathlib import Path

DEFAULTS = {
    # Where the whole data directory lives (holds memory/ and secrets/ subdirs)
    "data_dir": "~/.mnemosyne/data",
    # Path to the Fernet key used for the sensitive tier (created on first use).
    # Leave None to default to <data_dir>/secrets/secret.key
    "sensitive_key_path": None,
    # When to silently prune deleted memories (0 = disabled)
    "prune_after_days": 30,
    # Memory-extraction backend: "rule" (no keys, no network) or "llm"
    "extractor": "rule",
}


class Config:
    def __init__(self, path=None):
        self.path = Path(path) if path else Path.home() / ".mnemosyne" / "config.json"
        self._cfg = json.loads(json.dumps(DEFAULTS))
        if self.path.exists():
            self._cfg.update(json.loads(self.path.read_text()))

    @property
    def data_dir(self) -> Path:
        return Path(os.path.expanduser(self._cfg["data_dir"])).resolve()

    @property
    def sensitive_key_path(self) -> Path:
        key = self._cfg["sensitive_key_path"]
        if key:
            return Path(os.path.expanduser(key)).resolve()
        return self.data_dir / "secrets" / "secret.key"

    @property
    def tier_dirs(self):
        """The two tiers: 'memory' (plain, human-readable) and 'secrets' (encrypted)."""
        base = self.data_dir
        return {
            "usual": base / "memory",
            "sensitive": base / "secrets",
        }

    @property
    def prune_after_days(self) -> int:
        return int(self._cfg["prune_after_days"])

    @property
    def vault(self):
        """Lazily-built SecretVault, or None when the crypto extra is unavailable."""
        from mnemosyne.encrypt import SecretVault

        try:
            return SecretVault(self.sensitive_key_path)
        except Exception:
            return None

    @property
    def extractor(self) -> str:
        return self._cfg["extractor"]

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self._cfg, indent=2) + "\n")

    def reset(self):
        """Discard stored data (keys and blobs are deleted separately)."""
        import shutil
        if self.data_dir.exists():
            shutil.rmtree(self.data_dir)
        self.path.unlink(missing_ok=True)
