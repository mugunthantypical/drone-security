import os
import pytest

from dronesec.storage import camera_secrets as secrets


def test_local_credentials_survive_reopening_and_are_independent(tmp_path, monkeypatch):
    pytest.importorskip("cryptography")
    monkeypatch.setenv("DRONESEC_VAULT_PASSPHRASE", "example test passphrase")
    path = tmp_path / "profile" / "credentials.sqlite3"
    monkeypatch.setattr(secrets, "DATABASE", path)
    assert secrets.get_password("camera") is None
    secrets.set_password("camera", "first")
    secrets.set_password("speaker:camera", "separate")
    secrets.set_password("camera", "updated")
    assert secrets.get_password("camera") == "updated"
    secrets.remove_password("camera")
    assert secrets.get_password("camera") is None
    assert secrets.get_password("speaker:camera") == "separate"
    assert b"separate" not in path.read_bytes()
    monkeypatch.setenv("DRONESEC_VAULT_PASSPHRASE", "another passphrase")
    with pytest.raises(secrets.CameraSecretsUnavailable):
        secrets.set_password("speaker:camera", "replacement")
    if os.name == "posix":
        assert path.stat().st_mode & 0o077 == 0


def test_default_storage_is_session_only(tmp_path, monkeypatch):
    monkeypatch.delenv("DRONESEC_VAULT_PASSPHRASE", raising=False)
    monkeypatch.setattr(secrets, "DATABASE", tmp_path / "unused")
    monkeypatch.setattr(secrets, "_session", {})
    secrets.set_password("camera", "sample")
    assert secrets.get_password("camera") == "sample"
    secrets.remove_password("camera")
    assert secrets.get_password("camera") is None
    assert not list(tmp_path.iterdir())
