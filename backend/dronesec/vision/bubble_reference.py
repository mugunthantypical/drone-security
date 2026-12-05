"""Local visual matching for the user's cyan and dark-blue bubble toy."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np


@dataclass
class _Features:
    points: np.ndarray
    descriptors: np.ndarray


class BubbleReference:
    def __init__(self, directory: str | Path, *, min_inliers: int = 7) -> None:
        self.directory = Path(directory)
        if min_inliers < 4:
            raise ValueError("Reference matching requires at least four inliers")
        self.min_inliers = min_inliers
        self._sources: tuple = ()
        self._templates: list[_Features] = []
        self._sift = None

    def _chips(self, frame):
        import cv2
        import numpy as np

        # Coarse color gating narrows the search. Geometry and surface features
        # decide the match. Keep skin, walls and furniture out of descriptors.
        scale = min(1.0, 800 / max(frame.shape[:2]))
        if scale < 1:
            frame = cv2.resize(frame, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        cyan = cv2.inRange(hsv, (84, 85, 35), (107, 255, 255))
        navy = cv2.inRange(hsv, (108, 85, 30), (132, 255, 255))
        blue = cv2.bitwise_or(cyan, navy)
        joined = cv2.morphologyEx(blue, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
        contours, _ = cv2.findContours(joined, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for contour in sorted(contours, key=cv2.contourArea, reverse=True)[:8]:
            x, y, w, h = cv2.boundingRect(contour)
            if min(w, h) < 20 or cv2.contourArea(contour) < 300:
                continue
            region = np.zeros((h, w), np.uint8)
            cv2.drawContours(region, [contour], -1, 255, cv2.FILLED, offset=(-x, -y))
            nc = cv2.countNonZero(cv2.bitwise_and(cyan[y:y+h, x:x+w], region))
            nn = cv2.countNonZero(cv2.bitwise_and(navy[y:y+h, x:x+w], region))
            if min(nc, nn) < 0.045 * (nc + nn) or min(nc, nn) < 12:
                continue
            gray = cv2.cvtColor(frame[y:y+h, x:x+w], cv2.COLOR_BGR2GRAY)
            gray[region == 0] = 128
            ratio = 256 / max(w, h)
            size = (max(1, round(w * ratio)), max(1, round(h * ratio)))
            yield cv2.resize(gray, size), cv2.resize(region, size, interpolation=cv2.INTER_NEAREST)

    def _features(self, gray, mask) -> _Features | None:
        import cv2
        import numpy as np

        if self._sift is None:
            self._sift = cv2.SIFT_create(nfeatures=220)
        points, descriptors = self._sift.detectAndCompute(gray, mask)
        if descriptors is None or len(points) < self.min_inliers:
            return None
        return _Features(np.float32([point.pt for point in points]), descriptors)

    def _load(self, paths: list[Path]) -> list[_Features]:
        import cv2

        templates = []
        for path in paths:
            frame = cv2.imread(str(path))
            if frame is None:
                continue
            for gray, mask in self._chips(frame):
                # The bubble toy has similar molded details on both sides.
                for image, region in ((gray, mask), (cv2.flip(gray, 1), cv2.flip(mask, 1))):
                    features = self._features(image, region)
                    if features is not None:
                        templates.append(features)
                break
        return templates

    def _aligned(self, reference: _Features, candidate: _Features) -> bool:
        import cv2
        import numpy as np

        pairs = cv2.BFMatcher(cv2.NORM_L2).knnMatch(reference.descriptors, candidate.descriptors, k=2)
        matches = [a for a, b in pairs if a.distance < 0.80 * b.distance]
        # SIFT can repeat the same corner at several orientations. Count distinct
        # correspondences so a cluster of repeated dots cannot establish a match.
        src, dst = [], []
        used_src, used_dst = set(), set()
        for match in sorted(matches, key=lambda m: m.distance):
            a, b = reference.points[match.queryIdx], candidate.points[match.trainIdx]
            key_a, key_b = tuple(a.round()), tuple(b.round())
            if key_a not in used_src and key_b not in used_dst:
                src.append(a)
                dst.append(b)
                used_src.add(key_a)
                used_dst.add(key_b)
        if len(dst) < self.min_inliers:
            return False
        matrix, inliers = cv2.estimateAffinePartial2D(np.float32(src), np.float32(dst),
                                                     ransacReprojThreshold=7.5, maxIters=400)
        if matrix is None or int(inliers.sum()) < self.min_inliers:
            return False
        support = np.float32(dst)[inliers.ravel().astype(bool)]
        return cv2.contourArea(cv2.convexHull(support)) >= 450

    def matches(self, frame) -> bool:
        try:
            sources = tuple((p, p.stat().st_mtime_ns) for p in sorted(self.directory.iterdir())
                            if p.suffix.lower() in {".jpg", ".jpeg", ".png"})
        except (FileNotFoundError, NotADirectoryError):
            sources = ()
        if sources != self._sources:
            self._templates = self._load([p for p, _ in sources]) if sources else []
            self._sources = sources
        if not self._templates:
            return False
        for gray, mask in self._chips(frame):
            candidate = self._features(gray, mask)
            if candidate and any(self._aligned(ref, candidate) for ref in self._templates):
                return True
        return False
