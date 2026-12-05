"""Download the pinned local appearance model using the Python standard library."""
import hashlib
import os
from pathlib import Path
import tempfile
from urllib.request import urlopen

MODEL_URL = (
    "https://huggingface.co/ECE-Software/t1-weapon-fp32/resolve/"
    "c7a093b53e59ce25abac9d35aa4fc1122915832f/model.onnx"
)
SHA256 = "d300e36bb5c1939e0ca0717e7523fcee93d8a4cb502ec407e21f596d26935068"
SIZE = 12_268_102
DESTINATION = Path(__file__).resolve().parents[2] / "data" / "models" / "prop-appearance.onnx"


def install() -> None:
    if (DESTINATION.is_file() and DESTINATION.stat().st_size == SIZE
            and hashlib.sha256(DESTINATION.read_bytes()).hexdigest() == SHA256):
        print(f"Verified {DESTINATION}")
        return

    # Verify size and content before replacing a previous model. Bound the download.
    with urlopen(MODEL_URL, timeout=60) as response:
        weights = response.read(SIZE + 1)
    if len(weights) != SIZE or hashlib.sha256(weights).hexdigest() != SHA256:
        raise ValueError("Downloaded model failed verification")

    DESTINATION.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(dir=DESTINATION.parent, delete=False) as stream:
            temporary_path = Path(stream.name)
            stream.write(weights)
        os.replace(temporary_path, DESTINATION)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
    print(f"Installed {DESTINATION}")


if __name__ == "__main__":
    install()
