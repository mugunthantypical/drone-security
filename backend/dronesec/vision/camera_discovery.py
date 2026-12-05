"""Find nearby ONVIF cameras with a single link-local discovery request."""
import socket
import time
from ipaddress import IPv4Address
from urllib.parse import unquote
from uuid import uuid4
from xml.etree import ElementTree

from .tapo import LAN_NETWORKS


def discover_cameras(timeout_s: float) -> list[dict[str, str]]:
    message_id = f"urn:uuid:{uuid4()}"
    probe = f"""<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope"
      xmlns:a="http://schemas.xmlsoap.org/ws/2004/08/addressing"
      xmlns:d="http://schemas.xmlsoap.org/ws/2005/04/discovery"
      xmlns:dn="http://www.onvif.org/ver10/network/wsdl">
      <s:Header><a:MessageID>{message_id}</a:MessageID>
        <a:To>urn:schemas-xmlsoap-org:ws:2005:04:discovery</a:To>
        <a:Action>http://schemas.xmlsoap.org/ws/2005/04/discovery/Probe</a:Action></s:Header>
      <s:Body><d:Probe><d:Types>dn:NetworkVideoTransmitter</d:Types></d:Probe></s:Body>
    </s:Envelope>"""
    found = {}
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)
        sock.sendto(probe.encode(), ("239.255.255.250", 3702))
        deadline = time.monotonic() + timeout_s
        while (remaining := deadline - time.monotonic()) > 0:
            sock.settimeout(remaining)
            try:
                payload, (ip, _) = sock.recvfrom(8192)
            except socket.timeout:
                break
            if message_id.encode() not in payload or not any(IPv4Address(ip) in net for net in LAN_NETWORKS):
                continue
            try:
                packet = ElementTree.fromstring(payload)
            except ElementTree.ParseError:
                continue
            match = packet.find(".//{*}ProbeMatch")
            if match is None:
                continue
            scopes = match.findtext("{*}Scopes", "").split()
            model = next((unquote(scope.removeprefix("onvif://www.onvif.org/hardware/"))
                          for scope in scopes if scope.startswith("onvif://www.onvif.org/hardware/")), "Camera")
            found[ip] = {"ip": ip, "name": model[:48]}
    return list(found.values())
