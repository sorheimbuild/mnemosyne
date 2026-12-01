"""Mnemosyne — local, two-tier persistent memory for AI agents.

Mnemosyne gives an agent something stateless agents usually lack: a durable,
searchable memory that survives restarts and sessions, split cleanly into a
human-readable "usual" tier and an encrypted "sensitive" tier.

Run as a module:  python -m mnemosyne
Or install:       pip install -e .
Then:             mnemosyne <command>
"""

__version__ = "0.1.0"
__author__ = "Mnemosyne contributors"
__email__ = "maintainers@example.com"

# Public API shim
from .extractors import get_backend

__all__ = ["get_backend"]
