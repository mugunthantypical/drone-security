"""Human-operated stick input for a propeller-free KY UFO, on a single local socket."""
import socket
import time

from scripts.ky_ufo_bench import GL_FIXED_HEIGHT, gl_encoder_model, verify_peer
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
        self.frames = 0
        self._cutoffs_pending = 0

    def open(self):
        if self.link is not None:
            raise RuntimeError("Manual control is already connected.")
        address = camera_local_address()
        self.encoder, self.model = gl_encoder_model()
        self.neutral = self.encoder.build_control_packet(self.model)
        self.model.emergency_stop()
        self.cutoff = self.encoder.build_control_packet(self.model)
        if (len(self.neutral) != 21 or len(self.cutoff) != 21
                or self.neutral[3:9] != bytes([128, 128, 128, 128, 0, GL_FIXED_HEIGHT])
                or self.cutoff[3:9] != bytes([128, 128, 128, 128, 2, GL_FIXED_HEIGHT])):
            raise RuntimeError("Unexpected GL stick encoder. Manual control cancelled.")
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
            center = self.model.center_value
            higher = (self.model.max_control_value - center) * travel // 100
            lower = (center - self.model.min_control_value) * travel // 100
            axes = {}
            for axis, (negative, positive) in KEYS_BY_AXIS.items():
                direction = int(positive in keys) - int(negative in keys)
                value = center + direction * (higher if direction > 0 else lower)
                setattr(self.model, axis, value)
                axes[axis] = value

            if any(value != center for value in axes.values()):
                self._cutoffs_pending = CUTOFF_REPEATS
                self.link.send(self.encoder.build_control_packet(self.model))
                self.frames += 1
            elif self._cutoffs_pending:
                self.link.send(self.cutoff)
                self._cutoffs_pending -= 1
            elif not self.frames:
                self.link.send(self.neutral)
            return {"frames": self.frames, "axes": axes, "reply_age_s": round(now - self.last_reply, 2)}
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
