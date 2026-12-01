"""Optional AES-128-Fernet encryption for the sensitive tier (lazy import).

The whole secret-store is only reachable when the `cryptography` package is
installed (``pip install mnemosyne[crypto]``). Fail-closed: if you enable the
sensitive tier without it, every write raises immediately instead of silently
persisting plaintext secrets.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

try:
    from cryptography.fernet import Fernet, InvalidToken
    _HAVE_CRYPTO = True
except Exception:  # pragma: no cover
    _HAVE_CRYPTO = False

__all__ = ["CryptoMissingError", "ensure_key", "SecretVault"]


class CryptoMissingError(RuntimeError):
    """Raised when the sensitive tier is enabled but the crypto library is absent."""


def _missing() -> CryptoMissingError:
    return CryptoMissingError(
        "The sensitive (encrypted) tier needs the `cryptography` package. "
        "Install it with:  pip install 'mnemosyne[crypto]'"
    )


def ensure_key(key_path: Path) -> bytes:
    """Create the Fernet key file if it does not exist. Returns the key bytes."""
    key_path = Path(key_path)
    key_path.parent.mkdir(parents=True, exist_ok=True)
    if not key_path.exists():
        key_path.write_bytes(Fernet.generate_key())
    return key_path.read_bytes().strip()


class SecretVault:
    """Encrypt/decrypt the sensitive tier. Fernet tokens are the stored 'text'
    for sensitive-tier memories."""

    def __init__(self, key_path: Path):
        if not _HAVE_CRYPTO:
            raise _missing()
        self.key = ensure_key(key_path)
        self._fernet = Fernet(self.key)

    def encrypt(self, plaintext: str) -> str:
        return self._fernet.encrypt(plaintext.encode("utf-8")).decode("ascii")

    def decrypt(self, token: str) -> str:
        return self._fernet.decrypt(token.encode("ascii")).decode("utf-8")

    def safe_store(self, plaintext: str) -> str:
        """Encrypt, refusing to continue if the key is unavailable."""
        return self.encrypt(plaintext)

    def safe_retrieve(self, token: str) -> str:
        """Decrypt; raises on a wrong/missing key so we never silently return
        plaintext secrets to an environment without the key."""
        try:
            return self.decrypt(token)
        except InvalidToken as exc:
            raise CryptoMissingError(
                "Sensitive-memory key missing or invalid — run 'mnemosyne init'."
            ) from exc
