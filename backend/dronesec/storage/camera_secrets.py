"""Camera passwords live in the operating system's credential store."""
import sys
from contextlib import contextmanager


SERVICE = "Drone Security Agent Tapo"


class CameraSecretsUnavailable(RuntimeError):
    pass


@contextmanager
def native_vault():
    try:
        if sys.platform == "win32":
            from keyring.backends.Windows import WinVaultKeyring as Keyring
        elif sys.platform == "darwin":
            from keyring.backends.macOS import Keyring
        else:
            from keyring.backends.SecretService import Keyring
        yield Keyring()
    except Exception:
        raise CameraSecretsUnavailable("The OS credential store is unavailable. Check requirements-camera.txt and unlock your keyring.") from None


def get_password(camera_id: str) -> str | None:
    with native_vault() as vault:
        return vault.get_password(SERVICE, camera_id)


def set_password(camera_id: str, password: str) -> None:
    with native_vault() as vault:
        vault.set_password(SERVICE, camera_id, password)


def remove_password(camera_id: str) -> None:
    with native_vault() as vault:
        if vault.get_password(SERVICE, camera_id) is not None:
            vault.delete_password(SERVICE, camera_id)
