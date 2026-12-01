# Mnemosyne

> **Mnemosyne** — local, two-tier persistent memory for AI agents.

A lightweight, self-hosted memory layer that lets your agent remember across
restarts and sessions — with the important part: a clear, encrypted separation
between **usual** facts and **sensitive** secrets.

No API key, no cloud, no lock-in. Install it and it just works.

---

## Why Mnemosyne

Agents are stateless by default: restart, disconnect, or sleep the machine and
they forget everything. Mnemosyne gives them something humans have (a name) but
machines lack — durable, searchable, **private** memory.

It ships with two non-negotiable guarantees:

1. **Separation.** Every memory is tagged `usual` (plain, human-readable) or
   `sensitive` (encrypted at rest). You decide what goes where.
2. **Encryption for the sensitive tier.** Sensitive memories are stored as
   opaque Fernet tokens, never plaintext on disk. The key lives in
   `data/secrets/secret.key` (git-ignored, never committed).

---

## Features

- **Two-tier storage** — `memory/` (plain JSON) and `secrets/` (encrypted blobs).
- **No API keys** — pure Python + SQLite. Works offline, on a 4 GB laptop.
- **Auto-classification** — rule-based PII detection auto-sorts things like phone
  numbers and emails into the sensitive tier. Hybridise with an optional LLM
  backend later.
- **Auto-redaction** — PII patterns (emails, phones, cards, IPs, API keys,
  private keys) are replaced with `[REDACTED:name]` before anything is written.
- **Hermes import** — one command turns your existing `.hermes_history` chat log
  into memories, classified and de-duplicated.
- **Tail hook** — feed it a transcript, it tail-watches it and saves new messages
  as they arrive.
- **Search** — case-insensitive text search across both tiers (sensitive content
  is decrypted on the fly, only when you hold the key).
- **Soft-delete + prune** — `forget` (undoable, keeps disk) and `prune` (purge
  old dead memories).
- **Git-friendly** — plain JSON + encrypted blobs, so you can `git log` your
  memory history and `snapshot` anytime.
- **Fully versioned** — semantic versioning, tagged releases on GitHub.

---

## Quick start

```bash
# 1. Install (from this repo)
pip install -e .

# 2. Initialise (creates ~/.mnemosyne/data + the secret key)
mnemosyne init

# 3. Add a usual memory
mnemosyne add "I prefer concise, direct answers" --tags personal,style

# 4. Add something sensitive (auto-classified)
mnemosyne add "My phone is +919876543210" --tier sensitive

# 5. Search
mnemosyne search "phone"
mnemosyne search "phone" --tier sensitive
```

---

## The two tiers

```
~/.mnemosyne/data/
├── mnemosyne.db          # index + search metadata
├── memory/               # "usual" tier — one readable .json per memory
│   └── <id>.json
└── secrets/              # "sensitive" tier — one encrypted blob per memory
    └── <id>.txt.enc
```

| Tier | At rest | Redacted? | Notes |
|---|---|---|---|
| `usual` | plaintext JSON | no | Human-readable, git-friendly |
| `sensitive` | Fernet-encrypted blob | yes* | *by default the rule engine redacts PII; use `--raw` to keep the exact value |

Sensitive content is **never** stored as plaintext. Only a local CLI that holds
the key can decrypt it. If you add something sensitive without the optional
`cryptography` extra installed, Mnemosyne refuses to continue instead of
silently losing the secret.

---

## Importing your existing memory

You mentioned you'd been running this manually. Mnemosyne can ingest it:

```bash
# Hermes chat log (from ~/.hermes_history)
mnemosyne import ~/.hermes_history
```

Each `+` line becomes a memory; the rule-based classifier decides the tier
(phone numbers, emails, API keys → sensitive; the rest → usual).

You can also tail a live transcript so new messages are auto-saved:

```bash
mnemosyne hook ~/.cache/telegram-transcript.log
```

---

## CLI reference

| Command | What it does |
|---|---|
| `init` | Create the data dir, default config and secret key |
| `add "text" [--tier usual\|sensitive] [--tags a,b] [--raw]` | Add a memory |
| `list [--tier]` | List memories |
|| `search QUERY [--tier] [--sudo <code>]` | Search (sensible for both tiers); `--sudo` unlocks confidential tier |
|| `list [--tier] [--sudo <code>]` | List memories; `--sudo` unlocks confidential tier |
|| `sudo on <CODE>` | Enable the confidential-recall sudo gate (stores salted hash) |
|| `sudo off` | Disable the sudo gate |
|| `forget ID [--hard]` | Soft-delete (recoverable) or hard-delete |
| `prune [--after-days N]` | Purge old dead memories (0 = everything soft-deleted) |
| `stats` | Memory statistics |
| `import FILE` | Ingest a Hermes log / `.txt` / `.jsonl` |
| `export FILE` | Dump memories to a JSONL file |
| `freeze DIR` | Snapshot the data dir to a dated folder |
| `hook FILE` | Tail a transcript and auto-save new messages |

---

## Security notes

- `secrets/` is encrypted at rest; the key is `data/secrets/secret.key` and
  **never** written to Git. Add `data/` to `.gitignore` and you're done.
- Search over sensitive content decrypts in-memory only; nothing leaks to disk.
- The rule engine redacts common PII by default. For truly private data you may
  want a dedicated secret manager alongside Mnemosyne — it complements, not
  replaces, that pattern.

---

## Confidential recall (sudo gate)

Sensitive-tier memories are stored as encrypted blobs, but by default the CLI will
still return them in search and list results (it only decrypts; it does not hide).
To prevent accidental disclosure of your most private data, Mnemosyne ships a
**sudo gate**:

- `mnemosyne sudo on <CODE>` — enable the gate. Stores a salted SHA-256 of `<CODE>`
  (never the raw code itself). The gate is now active.
- `mnemosyne search "query" [--sudo <code>]` — reveal `sensitive` memories only when
  `<code>` matches the stored sudo code. Without `--sudo`, or with a wrong code,
  sensitive memories are hidden on demand; a wrong code raises an explicit denial.
- `mnemosyne sudo off` — disable the gate.

Example:
```bash
mnemosyne sudo on your-secret-sudo-code
mnemosyne search "phone"
# -> only `usual` memories; the phone number stays hidden
mnemosyne search "phone" --sudo your-secret-sudo-code
# -> the phone number, decrypted and returned
```

The gate is enforced in the store itself, so any future backend that reads
confidential data inherits the boundary automatically.

## Project layout

```
mnemosyne/
├── pyproject.toml          # installable package + console script
├── README.md
├── LICENSE
├── mnemosyne/
│   ├── __init__.py         # version
│   ├── __main__.py         # CLI (argparse)
│   ├── config.py           # config loading
│   ├── model.py            # Memory dataclass
│   ├── store.py            # SQLite index + per-tier blobs
│   ├── encrypt.py          # Fernet secret vault (optional)
│   ├── extractors/         # rule-based + (stub) LLM backends
│   ├── importers/          # Hermes chat-log importer
│   └── hooks/              # tail-watch agent hook
└── scripts/
    └── import_hermes_history.py   # stand-alone importer entry point
```

---

## Development

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest
```

---

## Changelog

### v0.1.0 — 2026-12-01
- Initial release. Two-tier (usual/sensitive) memory store, rule-based extraction
  + redaction, Hermes `.hermes_history` importer, tail hook, CLI, SQLite-backed
  search.
