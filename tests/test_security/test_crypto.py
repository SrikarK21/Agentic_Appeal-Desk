"""Encryption: round-trip, wrong key fails, ciphertext differs from plaintext."""
import os
import pytest

from src.security.crypto import decrypt, encrypt, is_encrypted


def test_roundtrip():
    plain = "Patient: Jane Smith | DOB: 1990-03-15"
    assert decrypt(encrypt(plain)) == plain


def test_ciphertext_differs():
    plain = "sensitive text"
    ct = encrypt(plain)
    assert ct != plain
    assert plain not in ct


def test_different_nonces_per_call():
    plain = "same input"
    assert encrypt(plain) != encrypt(plain)


def test_wrong_key_fails(monkeypatch):
    plain = "secret"
    ct = encrypt(plain)
    # Corrupt last byte of key
    good_key = os.environ["ENCRYPTION_KEY"]
    bad_key = good_key[:-2] + ("00" if good_key[-2:] != "00" else "ff")
    monkeypatch.setenv("ENCRYPTION_KEY", bad_key)
    with pytest.raises(ValueError, match="Decryption failed"):
        decrypt(ct)


def test_tampered_ciphertext_fails():
    ct = encrypt("hello")
    # Flip last character
    tampered = ct[:-1] + ("A" if ct[-1] != "A" else "B")
    with pytest.raises(ValueError, match="Decryption failed"):
        decrypt(tampered)


def test_is_encrypted_detects_token():
    assert is_encrypted(encrypt("test"))
    assert not is_encrypted("plain text string")
    assert not is_encrypted("")


def test_missing_key_raises(monkeypatch):
    monkeypatch.delenv("ENCRYPTION_KEY", raising=False)
    with pytest.raises(RuntimeError, match="ENCRYPTION_KEY not set"):
        encrypt("x")


def test_unicode_roundtrip():
    text = "Médicale — données sensibles: àéîõü"
    assert decrypt(encrypt(text)) == text
