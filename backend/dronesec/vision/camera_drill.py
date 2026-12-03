"""Frame-local badge and marked-prop observations for the optional fixed-camera drill."""
from __future__ import annotations

from collections import Counter
from typing import Literal

from ..auth import BadgeRegistry
from ..models import AuthStatus, CameraDrillResult, DrillBadge, PersonDetection
from .markers import marker_image

MarkerRole = Literal["staff", "visitor", "prop"]
Rect = tuple[float, float, float, float]


class CameraDrill:
    def __init__(self, registry: BadgeRegistry, badge_dictionary: str, *, zone: str,
                 staff_id: int, visitor_id: int, prop_dictionary: str, prop_id: int) -> None:
        if prop_dictionary == badge_dictionary:
            raise ValueError("The toy-prop drill needs a separate marker dictionary.")
        self.registry = registry
        self.zone = zone
        self.badge_dictionary = badge_dictionary
        self.prop_dictionary = prop_dictionary
        self.prop_id = prop_id
        self.markers = {"staff": (badge_dictionary, staff_id), "visitor": (badge_dictionary, visitor_id),
                        "prop": (prop_dictionary, prop_id)}
        self._detectors = {}

    def marker_png(self, role: MarkerRole) -> bytes:
        import cv2
        dictionary, marker_id = self.markers[role]
        ok, png = cv2.imencode(".png", marker_image(marker_id, dictionary))
        if not ok:
            raise RuntimeError("Could not encode the drill marker.")
        return png.tobytes()

    def _read_markers(self, gray, dictionary: str) -> list[tuple[int, Rect]]:
        import cv2
        if dictionary not in self._detectors:
            family = cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, dictionary))
            self._detectors[dictionary] = cv2.aruco.ArucoDetector(family)
        corners, ids, _ = self._detectors[dictionary].detectMarkers(gray)
        if ids is None:
            return []
        markers = []
        for quad, marker_id in zip(corners, ids.flatten()):
            x, y = quad.reshape(4, 2).T
            markers.append((int(marker_id), (float(x.min()), float(y.min()), float(x.max()), float(y.max()))))
        return markers

    def assess(self, frame, people: list[PersonDetection]) -> CameraDrillResult:
        import cv2
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        prop_visible = any(marker_id == self.prop_id for marker_id, _ in self._read_markers(gray, self.prop_dictionary))
        badges = []
        if people:
            markers = self._read_markers(gray, self.badge_dictionary)
            badges = self.associate_badges(people, markers)
        return CameraDrillResult(zone=self.zone, prop_visible=prop_visible, badges=badges)

    def associate_badges(self, people: list[PersonDetection], markers: list[tuple[int, Rect]]) -> list[DrillBadge]:
        """Require a unique, completely enclosed badge on exactly one current person."""
        badge_markers = [(marker_id, rect) for marker_id, rect in markers if 0 <= marker_id < 40]
        copies = Counter(marker_id for marker_id, _ in badge_markers)
        candidates: list[list[int | None]] = [[] for _ in people]
        for marker_id, (left, top, right, bottom) in badge_markers:
            touching = [i for i, person in enumerate(people)
                        if person.box[0] <= right and person.box[1] <= bottom
                        and person.box[2] >= left and person.box[3] >= top]
            for i in touching:
                x1, y1, x2, y2 = people[i].box
                contained = x1 <= left and y1 <= top and x2 >= right and y2 >= bottom
                unique = len(touching) == 1 and copies[marker_id] == 1
                candidates[i].append(marker_id if unique and contained else None)

        badges = []
        for i, matches in enumerate(candidates):
            marker_id = matches[0] if len(matches) == 1 else None
            status, _ = self.registry.check(marker_id, self.zone)
            if marker_id is None:
                reason = "ambiguous" if matches else "missing"
            elif status == AuthStatus.AUTHORIZED:
                reason = "allowed"
            else:
                reason = "wrong_zone" if marker_id in self.registry.badges else "unknown"
            badges.append(DrillBadge(person_index=i, status=status, reason=reason, marker_id=marker_id))
        return badges
