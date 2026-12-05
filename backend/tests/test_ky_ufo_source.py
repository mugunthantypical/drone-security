import sys
import threading
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

from scripts import ky_ufo_source as ky


@pytest.fixture
def camera_io(monkeypatch):
    monkeypatch.setenv("OPENCV_FFMPEG_CAPTURE_OPTIONS", "")
    udp = MagicMock()
    udp.recvfrom.side_effect = TimeoutError
    udp.__enter__.return_value = udp
    socket_factory = Mock(return_value=udp)
    monkeypatch.setattr(ky.socket, "socket", socket_factory)
    monkeypatch.setattr(ky, "camera_local_address", lambda: "192.168.1.2")

    cv2 = MagicMock()
    cv2.error = RuntimeError
    monkeypatch.setitem(sys.modules, "cv2", cv2)
    return udp, socket_factory, cv2


def test_one_or_conflicting_recognized_ids_do_not_identify_a_family():
    source = ky.KyUfoCameraSource()
    for packet, sender in [(b"", ky.VIDEO_PEER), (bytes([101]), ("192.168.1.2", 7099)),
                           (bytes([101]), (ky.HOST, 6000)), (bytes([102]), ky.VIDEO_PEER)]:
        source._observe_status(packet, sender)
    assert source.controller_profile() == {
        "state": "unknown", "family": None, "observed_ids": [], "last_unknown_id": 102,
    }
    source._observe_status(bytes([101]), ky.VIDEO_PEER)
    assert source.controller_profile()["state"] == "candidate"
    assert source.controller_profile()["family"] is None
    source._observe_status(bytes([19]), ky.VIDEO_PEER)
    source._observe_status(bytes([19]), ky.VIDEO_PEER)
    assert source.controller_profile()["state"] == "ambiguous"
    assert source.controller_profile()["family"] is None
    assert source.controller_profile()["observed_ids"] == [19, 101]


@pytest.mark.parametrize("identifier,family", [(19, "TC"), (101, "GL")])
def test_existing_video_socket_collects_profile_without_control_packets(camera_io, identifier, family):
    udp, _, cv2 = camera_io
    cv2.VideoCapture.return_value.isOpened.return_value = True
    replies = iter([(bytes([identifier, 0]), ky.VIDEO_PEER)] * 2)
    collected = threading.Event()

    def recvfrom(size):
        try:
            return next(replies)
        except StopIteration:
            collected.set()
            raise TimeoutError from None

    udp.recvfrom.side_effect = recvfrom
    source = ky.KyUfoCameraSource()
    try:
        assert source.open()
        assert collected.wait(timeout=2)
    finally:
        source.close()
    assert source.controller_profile() == {
        "state": "identified", "family": family, "observed_ids": [identifier], "last_unknown_id": None,
    }
    assert udp.sendto.call_count >= 1
    assert all(args == (ky.HEARTBEAT, ky.VIDEO_PEER) for args, _ in udp.sendto.call_args_list)


def test_actual_ssid_guard_checks_connected_network_before_any_socket(monkeypatch):
    monkeypatch.setattr(ky, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(ky, "_windows_output", lambda *args: "    Name : Wi-Fi\n    SSID : pops\n")
    socket_factory = Mock(side_effect=AssertionError("socket on the wrong network"))
    monkeypatch.setattr(ky.socket, "socket", socket_factory)
    with pytest.raises(ValueError, match=ky.SSID):
        ky.camera_local_address()
    socket_factory.assert_not_called()


def test_overlapping_subnet_guard_rejects_route_through_other_adapter(monkeypatch):
    monkeypatch.setattr(ky, "os", SimpleNamespace(name="nt"))
    netsh = f"    Name : Wi-Fi 2\n    SSID : {ky.SSID}\n"
    ipconfig = ("Wireless LAN adapter Wi-Fi 2:\n   IPv4 Address: 192.168.1.3\n"
                "Ethernet adapter Ethernet:\n   IPv4 Address: 192.168.1.2\n")
    monkeypatch.setattr(ky, "_windows_output", Mock(side_effect=[netsh, ipconfig]))
    routing = MagicMock()
    routing.__enter__.return_value = routing
    routing.getsockname.return_value = ("192.168.1.2", 12345)
    monkeypatch.setattr(ky.socket, "socket", Mock(return_value=routing))
    with pytest.raises(ValueError, match="different adapter"):
        ky.camera_local_address()
    routing.sendto.assert_not_called()
    routing.send.assert_not_called()


@pytest.mark.parametrize("ssid", [ky.SSID, "FLOW-UFO-d4791c"])
def test_detects_configured_drone_gateway_on_second_wifi_not_internet_adapter(monkeypatch, ssid):
    monkeypatch.setattr(ky, "os", SimpleNamespace(name="nt"))
    netsh = f" Name : Wi-Fi\n SSID : pops\n Name : Wi-Fi 2\n SSID : {ssid}\n"
    ipconfig = ("Wireless LAN adapter Wi-Fi:\n   IPv4 Address: 192.168.0.2\n"
                "   Default Gateway : 192.168.0.1\n"
                "Wireless LAN adapter Wi-Fi 2:\n   IPv4 Address: 192.168.169.100(Preferred)\n"
                "   Default Gateway : fe80::1234\n                     192.168.169.1\n")
    monkeypatch.setattr(ky, "_windows_output", Mock(side_effect=[netsh, ipconfig]))
    routing = MagicMock()
    routing.__enter__.return_value = routing
    routing.getsockname.return_value = ("192.168.169.100", 12345)
    monkeypatch.setattr(ky.socket, "socket", Mock(return_value=routing))
    assert ky.drone_network() == ("Wi-Fi 2", "192.168.169.100", "192.168.169.1")
    routing.connect.assert_called_once_with(("192.168.169.1", 8800))
    routing.send.assert_not_called()


def test_requires_one_configured_drone_before_opening_a_socket(monkeypatch):
    monkeypatch.setattr(ky, "os", SimpleNamespace(name="nt"))
    netsh = f" Name : Wi-Fi\n SSID : {ky.SSID}\n Name : Wi-Fi 2\n SSID : FLOW-UFO-d4791c\n"
    monkeypatch.setattr(ky, "_windows_output", Mock(return_value=netsh))
    socket_factory = Mock()
    monkeypatch.setattr(ky.socket, "socket", socket_factory)
    with pytest.raises(ValueError, match="More than one configured KY UFO network"):
        ky.drone_network()
    socket_factory.assert_not_called()


def test_controller_owned_heartbeat_leaves_camera_socket_unused(camera_io):
    _, sockets, cv2 = camera_io
    cv2.VideoCapture.return_value.isOpened.return_value = True
    source = ky.KyUfoCameraSource(external_keepalive=True)
    try:
        assert source.open()
        cv2.VideoCapture.assert_called_once()
        sockets.assert_not_called()
    finally:
        source.close()


def test_other_wifi_opens_neither_socket_nor_camera(monkeypatch, camera_io):
    _, socket_factory, cv2 = camera_io
    monkeypatch.setattr(ky, "camera_local_address", Mock(side_effect=ValueError("Connect to drone Wi-Fi")))
    camera = ky.KyUfoCameraSource()
    try:
        assert not camera.open()
        assert "Wi-Fi" in camera.message
        socket_factory.assert_not_called()
        cv2.VideoCapture.assert_not_called()
    finally:
        camera.close()


def test_failed_video_open_releases_camera_and_stops_heartbeat(camera_io):
    udp, _, cv2 = camera_io
    capture = cv2.VideoCapture.return_value
    capture.isOpened.return_value = False
    camera = ky.KyUfoCameraSource()
    try:
        assert not camera.open()
        capture.release.assert_called()
        udp.close.assert_called_once()
        assert udp.sendto.call_args_list
        assert all(args == (b"\x01\x01", ("192.168.1.1", 7099))
                   for args, _ in udp.sendto.call_args_list)
    finally:
        camera.close()


def test_video_read_then_disconnect_does_not_reuse_last_frame(camera_io):
    udp, _, cv2 = camera_io
    capture = cv2.VideoCapture.return_value
    capture.isOpened.return_value = True
    capture.read.side_effect = [(True, object()), (False, None)]
    encoded = b"jpeg from the latest camera frame"
    cv2.imencode.return_value = True, memoryview(encoded)
    camera = ky.KyUfoCameraSource()
    try:
        assert camera.open()
        assert camera.read_jpeg() == encoded
        assert camera.read_jpeg() is None
        capture.release.assert_called_once()
        udp.close.assert_called_once()
        assert camera.read_jpeg() is None
    finally:
        camera.close()


def test_camera_pixels_become_a_decodable_jpeg(request):
    cv2 = pytest.importorskip("cv2")
    numpy = pytest.importorskip("numpy")
    _, _, camera_cv2 = request.getfixturevalue("camera_io")
    capture = camera_cv2.VideoCapture.return_value
    capture.isOpened.return_value = True
    frame = numpy.full((8, 16, 3), 80, dtype=numpy.uint8)
    capture.read.return_value = True, frame
    camera_cv2.imencode.side_effect = cv2.imencode
    camera = ky.KyUfoCameraSource()
    try:
        assert camera.open()
        encoded = camera.read_jpeg()
        assert isinstance(encoded, bytes)
        decoded = cv2.imdecode(numpy.frombuffer(encoded, dtype=numpy.uint8), cv2.IMREAD_COLOR)
        assert decoded.shape == frame.shape
        assert decoded.mean() == pytest.approx(80, abs=1)
    finally:
        camera.close()
