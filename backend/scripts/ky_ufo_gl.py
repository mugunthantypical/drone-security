"""The 21-byte CooingDV GL packet observed on the KY UFO Wi-Fi link."""
from functools import reduce
from operator import xor

AXES = ("roll", "pitch", "throttle", "yaw")
CENTER = 128
CENTERED = (CENTER,) * len(AXES)
MIN_STICK = 50
MAX_STICK = 200
ONE_KEY_ACTION = 0x01
MOTOR_STOP = 0x02
GYRO_CORRECTION = 0x04
FIXED_HEIGHT = 0x02


def control_packet(axes=CENTERED, command=0):
    """Encode GL sticks, one command bit, and the observed fixed-height flag."""
    body = bytes((*axes, command, FIXED_HEIGHT))
    return b"\x03\x66\x14" + body + bytes(10) + bytes((reduce(xor, body), 0x99))


def stick_axes(mapping, keys, travel):
    """Scale each pair of opposing keys into the existing bounded stick range."""
    offsets = {
        -1: -((CENTER - MIN_STICK) * travel // 100),
        0: 0,
        1: (MAX_STICK - CENTER) * travel // 100,
    }
    return tuple(CENTER + offsets[int(positive in keys) - int(negative in keys)]
                 for negative, positive in (mapping[axis] for axis in AXES))
