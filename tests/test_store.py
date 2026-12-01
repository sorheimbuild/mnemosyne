import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from mnemosyne.config import Config
from mnemosyne import get_backend
from mnemosyne.store import Store, SudoDeniedError

BACKEND = get_backend("rule")


def make_store():
    cfg = Config()
    cfg._cfg["data_dir"] = tempfile.mkdtemp()
    return Store(cfg)


def test_add_and_get():
    store = make_store()
    m = store.add("hello", "usual", tags=["x"], source="t", confidence=1.0)
    assert m.id.startswith("mnemo-")
    assert m.tier == "usual"
    got = store.get(m.id)
    assert got is not None
    assert got.text == "hello"


def test_list_filter():
    store = make_store()
    store.add("usual one", "usual", source="t")
    store.add("sensitive one", "sensitive", source="t")
    usual = store.list_memories(tier="usual")
    assert len(usual) == 1
    assert usual[0].tier == "usual"


def test_search():
    store = make_store()
    store.add("my phone is +919876543210", "usual", source="t")
    store.add("a plain fact", "usual", source="t")
    res = store.search("phone")
    assert len(res) == 1
    assert "phone" in res[0].text


def test_sensitive_encrypted_at_rest():
    store = make_store()
    m = store.add("secret phone 555", "sensitive", source="t", confidence=1.0)
    assert m.tier == "sensitive"
    # stored 'text' is an opaque Fernet token
    assert m.text.startswith("gAAAAA")


def test_sensitive_search_requires_sudo():
    store = make_store()
    m = store.add("secret phone 555", "sensitive", source="t", confidence=1.0)
    cfg = store.config
    cfg.set_sudo("secret-token")
    # without a code, confidential tier stays hidden on demand
    found = store.search("555", tier="sensitive", vault=store.vault)
    assert len(found) == 0
    # a wrong code is denied outright
    try:
        store.search("555", tier="sensitive", vault=store.vault, sudo_token="wrong-code")
        assert False, "expected SudoDeniedError"
    except SudoDeniedError:
        pass
    # a correct code reveals and decrypts
    found = store.search("555", tier="sensitive", vault=store.vault, sudo_token="secret-token")
    assert len(found) == 1
    assert "555" in found[0].text


def test_sensitive_search_decrypts_with_sudo() -> None:
    store = make_store()
    store.add("secret phone 555", "sensitive", source="t", confidence=1.0)
    store.config.set_sudo("tok")
    found = store.search("555", tier="sensitive", vault=store.vault, sudo_token="tok")
    assert len(found) == 1
    assert "555" in found[0].text


def test_tier_dirs_separate():
    store = make_store()
    store.add("plain", "usual", source="t")
    store.add("secret", "sensitive", source="t")
    usual = list(store.config.tier_dirs["usual"].glob("*.json"))
    secret = list(store.config.tier_dirs["sensitive"].glob("*.txt.enc"))
    assert len(usual) == 1
    assert len(secret) == 1


def test_prune():
    store = make_store()
    store.add("keep", "usual", source="t")
    store.add("dead", "usual", source="t")
    rid = store.add("dead too", "usual", source="t").id
    store.delete(rid)  # soft delete
    assert store.stats()["live"] == 2
    n = store.prune(after_days=0)
    assert n == 1
    assert store.stats()["total"] == 2  # the soft-deleted record is gone
    assert store.stats()["live"] == 2   # live count unchanged
    assert store.get(rid) is None


def test_forget_hard_deletes_blob():
    store = make_store()
    m = store.add("secret", "sensitive", source="t")
    path = store.config.tier_dirs["sensitive"] / f"{m.id}.txt.enc"
    assert path.exists()
    store.delete(m.id, hard=True)
    assert not path.exists()
