"""Session credentials by default, with optional passphrase-encrypted persistence."""
import base64
import hashlib
import os
import sqlite3
from contextlib import closing, contextmanager
from functools import lru_cache
from pathlib import Path


DATABASE = Path.home() / ".dronesec" / "encrypted.sqlite3"
_session: dict[str, str] = {}


class CameraSecretsUnavailable(RuntimeError):
    pass


@lru_cache(maxsize=1)
def _cipher(passphrase: str, salt: bytes):
    from cryptography.fernet import Fernet
    key = hashlib.pbkdf2_hmac("sha256", passphrase.encode(), salt, 600_000)
    return Fernet(base64.urlsafe_b64encode(key))


@contextmanager
def _storage(passphrase: str):
    try:
        from cryptography.fernet import InvalidToken
    except ImportError:
        raise CameraSecretsUnavailable("Install requirements-camera.txt for encrypted login storage.") from None
    try:
        DATABASE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.close(os.open(DATABASE, os.O_CREAT | os.O_RDWR, 0o600))
        with closing(sqlite3.connect(DATABASE)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS vault (id INTEGER PRIMARY KEY, salt BLOB, verifier BLOB)")
            db.execute("CREATE TABLE IF NOT EXISTS credentials (name TEXT PRIMARY KEY, value BLOB NOT NULL)")
            header = db.execute("SELECT salt, verifier FROM vault WHERE id=1").fetchone()
            salt = header[0] if header else os.urandom(16)
            cipher = _cipher(passphrase, salt)
            if header:
                cipher.decrypt(header[1])
            else:
                db.execute("INSERT INTO vault VALUES (1, ?, ?)", (salt, cipher.encrypt(b"dashboard")))
            yield db, cipher
    except InvalidToken:
        raise CameraSecretsUnavailable("Cannot unlock saved logins. Check DRONESEC_VAULT_PASSPHRASE.") from None
    except (OSError, sqlite3.Error):
        raise CameraSecretsUnavailable("Cannot access the local credentials file. Check write access to ~/.dronesec.") from None


def get_password(camera_id: str) -> str | None:
    passphrase = os.environ.get("DRONESEC_VAULT_PASSPHRASE")
    if not passphrase:
        return _session.get(camera_id)
    with _storage(passphrase) as (db, cipher):
        row = db.execute("SELECT value FROM credentials WHERE name = ?", (camera_id,)).fetchone()
        return cipher.decrypt(row[0]).decode() if row else None


def set_password(camera_id: str, password: str) -> None:
    passphrase = os.environ.get("DRONESEC_VAULT_PASSPHRASE")
    if not passphrase:
        _session[camera_id] = password
        return
    with _storage(passphrase) as (db, cipher):
        db.execute("INSERT INTO credentials(name, value) VALUES (?, ?) "
                   "ON CONFLICT(name) DO UPDATE SET value = excluded.value", (camera_id, cipher.encrypt(password.encode())))


def remove_password(camera_id: str) -> None:
    passphrase = os.environ.get("DRONESEC_VAULT_PASSPHRASE")
    if not passphrase:
        _session.pop(camera_id, None)
        return
    with _storage(passphrase) as (db, _):
        db.execute("DELETE FROM credentials WHERE name = ?", (camera_id,))
