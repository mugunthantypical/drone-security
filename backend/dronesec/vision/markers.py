"""Generate printable ArUco markers for badges (ids 0-39) and checkpoints (ids 40-49)."""
from __future__ import annotations

from pathlib import Path


def marker_image(marker_id: int, dictionary: str, px: int = 600):
    """Render a square marker with a white quiet zone for printing or display."""
    import cv2
    d = cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, dictionary))
    img = cv2.aruco.generateImageMarker(d, marker_id, px)
    margin = max(1, px // 10)
    return cv2.copyMakeBorder(img, margin, margin, margin, margin, cv2.BORDER_CONSTANT, value=255)


def generate(ids: list[int], out: Path, dictionary: str = "DICT_4X4_50", px: int = 600) -> list[Path]:
    import cv2
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    for i in ids:
        p = out / f"aruco_{dictionary}_{i}.png"
        cv2.imwrite(str(p), marker_image(i, dictionary, px))
        paths.append(p)
    return paths
