"""Snapshot verification for the printed Team 38 Demo badge."""
import asyncio
import os
from functools import lru_cache
from pathlib import Path

from .scene_review import _decode
from .scene_review_client import SceneReviewClient, SceneReviewUnavailable


def _crop(jpeg: bytes, box: tuple[float, float, float, float]) -> bytes:
    import cv2

    frame = _decode(jpeg)
    height, width = frame.shape[:2]
    left, top, right, bottom = map(round, box)
    crop = frame[max(0, top):min(height, bottom), max(0, left):min(width, right)]
    if not crop.size:
        raise ValueError("Empty person crop")
    scale = 768 / max(crop.shape[:2])
    if scale < 1:
        crop = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    ok, encoded = cv2.imencode(".jpg", crop, [cv2.IMWRITE_JPEG_QUALITY, 88])
    if not ok:
        raise ValueError("Could not encode the badge snapshot")
    return encoded.tobytes()


class DoorwayBadgeVerifier:
    def __init__(self, model: str, timeout_s: float):
        self.clients = [
            SceneReviewClient(model, timeout_s, api_key=key)
            for key in dict.fromkeys(filter(None, (os.getenv("OPENAI_API_KEY"), os.getenv("OPENAI_API_KEY_FALLBACK"))))
        ]
        self.preferred = 0

    async def matches_printed_badge(self, jpeg, box):
        return await asyncio.to_thread(_match_reference, _decode(jpeg), box)

    async def verify(self, jpeg: bytes, box: tuple[float, float, float, float]) -> str:
        if not self.clients:
            raise SceneReviewUnavailable("OpenAI badge verification needs a configured API key.")
        snapshot = await asyncio.to_thread(_crop, jpeg, box)
        for index in (self.preferred, 1 - self.preferred) if len(self.clients) == 2 else (0,):
            client = self.clients[index]
            try:
                verdict = await client.verify_badge(snapshot)
            except Exception as exc:
                if getattr(exc, "status_code", None) in (401, 403, 404, 429):
                    continue
                raise SceneReviewUnavailable("OpenAI badge verification is unavailable.") from None
            self.preferred = index
            return verdict
        raise SceneReviewUnavailable("OpenAI rejected the badge review keys or quota is exhausted.")

    async def close(self):
        await asyncio.gather(*(client.close() for client in self.clients))


@lru_cache(maxsize=1)
def _references():
    import cv2
    import numpy as np

    directory = Path(__file__).with_name("badge_references")
    refs = []
    for name, title, team, number in (
        ("team38-2.jpg", (18, 15, 281, 171), (70, 305, 242, 358), (192, 316, 239, 351)),
        ("team38-3.jpg", (40, 40, 225, 153), (72, 253, 193, 295), (161, 258, 194, 288)),
    ):
        image = cv2.imread(str(directory / name), cv2.IMREAD_GRAYSCALE)
        # Use features from the title and the team number. The reference excludes the name.
        mask = np.zeros_like(image)
        for x, y, right, bottom in (title, team):
            mask[y:bottom, x:right] = 255
        points, descriptors = cv2.SIFT_create(450).detectAndCompute(image, mask)
        refs.append((image, points, descriptors, number))
    return refs


def _match_reference(frame, box):
    import cv2
    import numpy as np

    left, top, right, bottom = map(round, box)
    height, width = frame.shape[:2]
    x, y = max(0, left), max(0, top)
    person = frame[y:min(height, bottom), x:min(width, right)]
    if not person.size:
        return False
    references = _references()
    gray = cv2.cvtColor(person, cv2.COLOR_BGR2GRAY)
    hsv = cv2.cvtColor(person, cv2.COLOR_BGR2HSV)
    red = cv2.inRange(hsv, (0, 75, 50), (13, 255, 255)) | cv2.inRange(hsv, (166, 75, 50), (179, 255, 255))
    contours, _ = cv2.findContours(red, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    sift = cv2.SIFT_create(500, contrastThreshold=0.022)
    matcher = cv2.BFMatcher()
    for contour in sorted(contours, key=cv2.contourArea, reverse=True)[:5]:
        x, y, w, h = cv2.boundingRect(contour)
        if w < 15 or h < 8 or cv2.contourArea(contour) < 75:
            continue
        region = gray[max(0, y - 2 * w - h):y + h + w // 2, max(0, x - w // 2):x + 2 * w]
        scale = min(4., 245 / w)
        region = cv2.resize(region, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        points, descriptors = sift.detectAndCompute(region, None)
        if descriptors is None or len(descriptors) < 2:
            continue
        if any(_matches_number(region, points, descriptors, reference, matcher) for reference in references):
            return True
    return False


def _matches_number(region, points, descriptors, reference, matcher):
    import cv2
    import numpy as np

    image, reference_points, reference_descriptors, digits_box = reference
    pairs = matcher.knnMatch(reference_descriptors, descriptors, k=2)
    matches = [a for a, b in pairs if a.distance < .75 * b.distance]
    if len(matches) < 7:
        return False
    source = np.float32([reference_points[m.queryIdx].pt for m in matches])
    target = np.float32([points[m.trainIdx].pt for m in matches])
    transform, inliers = cv2.findHomography(target, source, cv2.RANSAC, 5)
    if transform is None or inliers.sum() < 7:
        return False
    supported = source[inliers.ravel() != 0]
    if np.ptp(supported[:, 0]) < 70 or np.ptp(supported[:, 1]) < 70:
        return False
    aligned = cv2.warpPerspective(region, transform, (image.shape[1], image.shape[0]))
    x, y, right, bottom = digits_box
    digits = image[y:bottom, x:right]
    search = aligned[y - 6:bottom + 6, x - 6:right + 6]
    _, score, _, (match_x, match_y) = cv2.minMaxLoc(cv2.matchTemplate(search, digits, cv2.TM_CCOEFF_NORMED))
    if score < .57:
        return False
    patch = search[match_y:match_y + digits.shape[0], match_x:match_x + digits.shape[1]]
    midpoint = digits.shape[1] // 2
    for region in (slice(0, midpoint), slice(midpoint, None)):
        expected = digits[:, region]
        actual = patch[:, region]
        if actual.std() < 10 or cv2.matchTemplate(actual, expected, cv2.TM_CCOEFF_NORMED)[0, 0] < .42:
            return False
    return True
