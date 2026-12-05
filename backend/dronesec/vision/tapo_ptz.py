"""Small, operator-requested position changes on a saved Tapo ONVIF camera."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import math
import os
import time
from datetime import datetime, timezone
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

import httpx

from ..models import CameraDirection, CameraPosition
from .tapo import TapoCameraAccount


NS = {
    "s": "http://www.w3.org/2003/05/soap-envelope",
    "tds": "http://www.onvif.org/ver10/device/wsdl",
    "trt": "http://www.onvif.org/ver10/media/wsdl",
    "ptz": "http://www.onvif.org/ver20/ptz/wsdl",
    "tt": "http://www.onvif.org/ver10/schema",
}
WSSE = "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-"
POSITION_SPACE = "http://www.onvif.org/ver10/tptz/PanTiltSpaces/PositionGenericSpace"


class PanTiltUnavailable(RuntimeError):
    pass


class PanTiltBusy(RuntimeError):
    pass


class TapoPanTilt:
    def __init__(self, account: TapoCameraAccount, *, pan_step: float = 0.04, tilt_step: float = 0.10,
                 interval_s: float = 0.55, timeout_s: float = 3):
        if not (0 < pan_step <= 0.1 and 0 < tilt_step <= 0.15 and interval_s > 0 and timeout_s > 0):
            raise ValueError("Invalid camera pan/tilt step or timeout.")
        self.account = account
        self.pan_step, self.tilt_step = pan_step, tilt_step
        self.interval_s, self.timeout_s = interval_s, timeout_s
        self._service = ""
        self._token = ""
        self._lock = asyncio.Lock()
        self._move_lock = asyncio.Lock()
        self._last_move = float("-inf")

    def _header(self) -> str:
        nonce = os.urandom(16)
        created = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        password = self.account.password.get_secret_value().encode()
        # WS-Security UsernameToken PasswordDigest is defined by the ONVIF profile.
        digest = base64.b64encode(hashlib.sha1(nonce + created.encode() + password).digest()).decode()
        return (f'<s:Header><w:Security xmlns:w="{WSSE}wssecurity-secext-1.0.xsd" '
                f'xmlns:u="{WSSE}wssecurity-utility-1.0.xsd"><w:UsernameToken>'
                f'<w:Username>{escape(self.account.username)}</w:Username>'
                f'<w:Password Type="{WSSE}username-token-profile-1.0#PasswordDigest">{digest}</w:Password>'
                f'<w:Nonce EncodingType="{WSSE}soap-message-security-1.0#Base64Binary">'
                f'{base64.b64encode(nonce).decode()}</w:Nonce><u:Created>{created}</u:Created>'
                '</w:UsernameToken></w:Security></s:Header>')

    async def _call(self, client: httpx.AsyncClient, path: str, method: str, body: str = ""):
        namespaces = " ".join(f'xmlns:{name}="{uri}"' for name, uri in NS.items())
        xml = (f'<s:Envelope {namespaces}>{self._header()}<s:Body>'
               f'<{method}>{body}</{method}></s:Body></s:Envelope>')
        try:
            response = await client.post(path, content=xml.encode(), headers={"Content-Type": "application/soap+xml"})
            doc = ET.fromstring(response.content)
            response.raise_for_status()
        except (httpx.HTTPError, ET.ParseError):
            raise PanTiltUnavailable("Camera movement is unavailable. Check its ONVIF Camera Account and connection.") from None
        if doc.find(".//s:Fault", NS) is not None:
            raise PanTiltUnavailable("The camera declined the pan/tilt operation.")
        return doc

    def _path(self, address: str | None) -> str:
        url = urlsplit(address or "")
        if (url.scheme == "http" and url.hostname == str(self.account.ip) and url.port == 2020
                and not url.username and not url.password and url.path.startswith("/") and not url.path.startswith("//")
                and not url.query and not url.fragment):
            return url.path
        raise PanTiltUnavailable("The saved camera did not advertise a local pan/tilt service.")

    async def _discover(self, client: httpx.AsyncClient) -> None:
        if self._token:
            return
        caps = await self._call(client, "/onvif/device_service", "tds:GetCapabilities", "<tds:Category>All</tds:Category>")
        media = self._path(caps.findtext(".//tt:Media/tt:XAddr", namespaces=NS))
        service = self._path(caps.findtext(".//tt:PTZ/tt:XAddr", namespaces=NS))
        profiles = await self._call(client, media, "trt:GetProfiles")
        for profile in profiles.findall(".//trt:Profiles", NS):
            space = profile.findtext("tt:PTZConfiguration/tt:DefaultAbsolutePantTiltPositionSpace", namespaces=NS)
            if profile.get("token") and space == POSITION_SPACE:
                self._service, self._token = service, escape(profile.attrib["token"])
                return
        raise PanTiltUnavailable("This camera does not advertise bounded pan/tilt positioning.")

    async def _position(self, client: httpx.AsyncClient) -> CameraPosition:
        await self._discover(client)
        status = await self._call(client, self._service, "ptz:GetStatus", self._profile())
        axes = status.find(".//tt:Position/tt:PanTilt", NS)
        if axes is not None and axes.get("space", POSITION_SPACE) == POSITION_SPACE:
            try:
                x, y = float(axes.attrib["x"]), float(axes.attrib["y"])
                if all(math.isfinite(v) and -1 <= v <= 1 for v in (x, y)):
                    return CameraPosition(pan=x, tilt=y)
            except (KeyError, ValueError):
                pass
        raise PanTiltUnavailable("The camera could not report its current position.")

    def _client(self):
        return httpx.AsyncClient(base_url=f"http://{self.account.ip}:2020", trust_env=False,
                                 follow_redirects=False, timeout=self.timeout_s)

    def _profile(self):
        return f"<ptz:ProfileToken>{self._token}</ptz:ProfileToken>"

    async def position(self) -> CameraPosition:
        async with self._lock, self._client() as client:
            return await self._position(client)

    async def move(self, direction: CameraDirection) -> CameraPosition:
        if self._move_lock.locked() or time.monotonic() - self._last_move < self.interval_s:
            raise PanTiltBusy("A camera step is already in progress.")
        offsets = {"left": (-self.pan_step, 0), "right": (self.pan_step, 0),
                   "up": (0, self.tilt_step), "down": (0, -self.tilt_step)}
        dx, dy = offsets[direction]
        # Reserve the manual step while it waits behind a position read.
        async with self._move_lock, self._lock, self._client() as client:
            position = await self._position(client)
            target = CameraPosition(pan=max(-1, min(1, position.pan + dx)), tilt=max(-1, min(1, position.tilt + dy)))
            if target != position:
                self._last_move = time.monotonic()
                body = (self._profile() + f'<ptz:Position><tt:PanTilt x="{target.pan:.6f}" y="{target.tilt:.6f}" '
                        f'space="{POSITION_SPACE}"/></ptz:Position>')
                await self._call(client, self._service, "ptz:AbsoluteMove", body)
            return target
