"""Human-operated stick input for a propeller-free KY UFO, on a single local socket."""
import socket
import time

from scripts.ky_ufo_bench import verify_peer
from scripts.ky_ufo_gl import AXES, CENTERED, MOTOR_STOP, control_packet, stick_axes
from scripts.ky_ufo_source import HEARTBEAT, KY_GL_IDS, KY_TC_IDS, VIDEO_PEER, camera_local_address


# Negative and positive direction on each wire axis, respectively.
KEYS_BY_AXIS = {
    "roll": ("KeyA", "KeyD"),
    "pitch": ("KeyS", "KeyW"),
    "throttle": ("ArrowDown", "ArrowUp"),
    "yaw": ("ArrowLeft", "ArrowRight"),
}
VALID_KEYS = frozenset(key for pair in KEYS_BY_AXIS.values() for key in pair)
CUTOFF_REPEATS = 4


class ManualLink:
    """Owned by one local input session. Each step consumes a fresh physical input sample."""

    def __init__(self):
        self.link = None
        self.neutral = control_packet()
        self.cutoff = control_packet(command=MOTOR_STOP)
        self.frames = 0
        self._cutoffs_pending = 0

    def open(self, *, address=None):
        if self.link is not None:
            raise RuntimeError("Manual control is already connected.")
        if address is None:
            address = camera_local_address()
        self.link = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.frames = 0
        self._cutoffs_pending = 0
        try:
            self.link.settimeout(0.5)
            self.link.bind((address, 0))
            self.link.connect(VIDEO_PEER)
            verify_peer(self.link)
            self.link.setblocking(False)
            self.last_reply = self.last_heartbeat = time.monotonic()
        except BaseException:
            self.close()
            raise

    def _check_peer(self, now):
        # Check elapsed time before consuming queued replies after a suspended PC.
        if now - self.last_reply >= 3:
            raise RuntimeError("Lost the GL 101 heartbeat. Switch the drone off if a shaft is spinning.")
        for _ in range(32):
            try:
                reply = self.link.recv(1024)
            except BlockingIOError:
                break
            if reply and reply[0] == 101:
                self.last_reply = now
            elif reply and (reply[0] in KY_GL_IDS or reply[0] in KY_TC_IDS):
                raise RuntimeError("Controller identifier changed. Manual control stopped.")
        else:
            raise RuntimeError("Excess queued drone replies. Manual control stopped.")
        if now - self.last_heartbeat >= 1:
            self.link.send(HEARTBEAT)
            self.last_heartbeat = now

    def transmit(self, packet):
        """Send one frame while the verified peer continues to answer."""
        self._check_peer(time.monotonic())
        self.link.send(packet)

    def stop_motors(self):
        """Try the cutoff even if the last heartbeat has expired."""
        self.link.send(self.cutoff)

    def step(self, keys, travel=25):
        if self.link is None:
            raise RuntimeError("Manual control is disconnected.")
        try:
            if (not isinstance(keys, list) or len(keys) > len(VALID_KEYS)
                    or any(not isinstance(key, str) or key not in VALID_KEYS for key in keys)):
                raise ValueError("Unsupported manual control keys.")
            if type(travel) is not int or travel not in (25, 50, 100):
                raise ValueError("Unsupported stick travel.")
            now = time.monotonic()
            self._check_peer(now)
            values = stick_axes(KEYS_BY_AXIS, keys, travel)

            if values != CENTERED:
                self._cutoffs_pending = CUTOFF_REPEATS
                self.link.send(control_packet(values))
                self.frames += 1
            elif self._cutoffs_pending:
                self.link.send(self.cutoff)
                self._cutoffs_pending -= 1
            elif not self.frames:
                self.link.send(self.neutral)
            return {"frames": self.frames, "axes": dict(zip(AXES, values)),
                    "reply_age_s": round(now - self.last_reply, 2)}
        except BaseException:
            self.close()
            raise

    def close(self):
        link, self.link = self.link, None
        if link is None:
            return
        try:
            for _ in range(self._cutoffs_pending):
                try:
                    link.send(self.cutoff)
                except OSError:
                    continue
        finally:
            self._cutoffs_pending = 0
            link.close()
