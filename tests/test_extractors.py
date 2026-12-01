import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from mnemosyne import get_backend

BACKEND = get_backend("rule")


def test_usual_is_plain():
    r = BACKEND["classify"]("hello world")
    assert r["tier"] == "usual"
    assert r["redacted"] is False
    assert r["redacted_text"] == "hello world"


def test_phone_redacted():
    r = BACKEND["classify"]("call 9876543210 now")
    assert r["tier"] == "sensitive"
    assert r["redacted"] is True
    assert "[REDACTED:phone]" in r["redacted_text"]
    assert "9876543210" not in r["redacted_text"]


def test_email_redacted():
    r = BACKEND["classify"]("email me at alice@example.com")
    assert r["tier"] == "sensitive"
    assert "alice@example.com" not in r["redacted_text"]


def test_api_key_redacted():
    r = BACKEND["classify"]("api_key=sk-abc123def4567890")
    assert r["tier"] == "sensitive"
    assert "sk-abc123def4567890" not in r["redacted_text"]


def test_unknown_backend_raises():
    try:
        get_backend("nope")
    except ValueError as exc:
        assert "nope" in str(exc)
    else:
        raise AssertionError("expected ValueError")
