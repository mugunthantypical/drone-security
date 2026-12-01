"""Generate printable ArUco markers for badges (ids 0-39) and checkpoints (ids 40-49)."""
from __future__ import annotations

from pathlib import Path


def generate(ids: list[int], out: Path, dictionary: str = "DICT_4X4_50", px: int = 600) -> list[Path]:
    import cv2
    out.mkdir(parents=True, exist_ok=True)
    d = cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, dictionary))
    paths = []
    for i in ids:
        img = cv2.aruco.generateImageMarker(d, i, px)
        img = cv2.copyMakeBorder(img, 60, 60, 60, 60, cv2.BORDER_CONSTANT, value=255)  # quiet zone
        p = out / f"aruco_{dictionary}_{i}.png"
        cv2.imwrite(str(p), img)
        paths.append(p)
    return paths
