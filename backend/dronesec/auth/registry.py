"""Simulated authorized-person registry keyed by badge (ArUco) id."""
from __future__ import annotations

from typing import Any

from ..models import AuthStatus


class BadgeRegistry:
    def __init__(self, data: dict[str, Any]) -> None:
        self.badges: dict[int, dict[str, Any]] = {int(k): v for k, v in (data.get("badges") or {}).items()}

    def check(self, marker_id: int | None, zone: str) -> tuple[AuthStatus, str]:
        """Missing badge => UNVERIFIED, never 'unauthorized'. A camera can simply miss it."""
        if marker_id is None:
            return AuthStatus.UNVERIFIED, "no badge visible"
        badge = self.badges.get(marker_id)
        if badge is None:
            return AuthStatus.UNREGISTERED, f"badge #{marker_id} is not in the registry"
        if zone not in badge.get("allowed_zones", []):
            return AuthStatus.UNREGISTERED, f"{badge['name']} is not cleared for {zone}"
        return AuthStatus.AUTHORIZED, f"{badge['name']} ({badge.get('role', '')}) cleared for {zone}"
