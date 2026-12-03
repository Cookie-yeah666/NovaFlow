from __future__ import annotations

import os
from pathlib import Path

import pytest

from app.learning.secrets import SecretStore


def test_secret_store_encrypts_and_round_trips_without_plaintext(tmp_path) -> None:
    store = SecretStore(tmp_path / "secrets" / "keys.json")
    encrypted = store.protect("sk-very-secret-value")

    assert encrypted.startswith("sfkey:v2:")
    assert "sk-very-secret-value" not in encrypted
    assert store.unprotect(encrypted) == "sk-very-secret-value"
    if os.name != "nt":
        assert (tmp_path / "secrets" / "keys.json").stat().st_mode & 0o077 == 0


def test_secret_store_wrong_keyring_cannot_decrypt(tmp_path) -> None:
    first = SecretStore(tmp_path / "first.json")
    second = SecretStore(tmp_path / "second.json")
    encrypted = first.protect("sk-owner-one")

    with pytest.raises(ValueError, match="无法解密"):
        second.unprotect(encrypted)


def test_secret_store_rotation_keeps_old_ciphertext_readable(tmp_path) -> None:
    store = SecretStore(tmp_path / "keys.json")
    old_cipher = store.protect("old-secret")
    rotated = store.rotate()
    new_cipher = store.protect("new-secret")

    assert rotated["active_key_id"] != "key-1"
    assert store.unprotect(old_cipher) == "old-secret"
    assert store.unprotect(new_cipher) == "new-secret"


def test_learning_service_uses_cross_platform_secret_store(tmp_path) -> None:
    from app.config import Settings
    from app.learning.service import LearningService
    from app.learning.store import LearningStore

    settings = Settings(
        data_dir=tmp_path / "data",
        secret_key_file="secrets/master.json",
    )
    service = LearningService(settings, LearningStore(settings.learning_db_path))

    assert service._secret_store.protect("sk-service") != "sk-service"
    assert settings.secret_key_path == tmp_path / "data" / "secrets" / "master.json"
