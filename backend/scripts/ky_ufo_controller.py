"""Local KY UFO GL keyboard controller and optional RTSP preview."""
from __future__ import annotations

import argparse
from contextlib import ExitStack, contextmanager
from http.client import HTTPException
from pathlib import Path
from queue import Empty, SimpleQueue
from subprocess import TimeoutExpired
import sys
import threading
import time

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.ky_ufo_bench import viewer_request
from scripts.ky_ufo_gl import (
    CENTER, CENTERED, GYRO_CORRECTION, MOTOR_STOP, ONE_KEY_ACTION, control_packet, stick_axes,
)
from scripts.ky_ufo_manual import CUTOFF_REPEATS, ManualLink
from scripts.ky_ufo_source import HOST, VIDEO_PEER, KyUfoCameraSource, drone_network


KEYS_BY_AXIS = {
    "roll": ("left", "right"),
    "pitch": ("down", "up"),
    "throttle": ("s", "w"),
    "yaw": ("a", "d"),
}
STICK_KEYS = frozenset(key for pair in KEYS_BY_AXIS.values() for key in pair) | {"v"}
TURN_KEYS = {"q": "a", "e": "d"}
ACTION_KEYS = frozenset("gtlmy") | TURN_KEYS.keys()
INTERVAL = 0.05  # GL stick cadence of the reference controller.
COMMAND_FRAMES = 20
INPUT_TIMEOUT = 0.3
PITCH_ROLL_TRAVEL = 40
FORWARD_PITCH_LIMIT = 168
THROTTLE_TRAVEL = 50
YAW_TRAVEL = 65
DESCENT_TRAVEL = 60
CAMERA_ORIENTATIONS = {0: "Original", 90: "90° clockwise", 180: "180°", 270: "90° counterclockwise"}


def verified_route():
    adapter, address, gateway = drone_network()
    if gateway != HOST:
        raise ValueError(f"{adapter} uses {gateway}:8800. That is a separate native session protocol.")
    return adapter, address


class OperatorInput:
    """Share the current pressed keys and new command presses with the sender."""

    def __init__(self):
        self._lock = threading.Lock()
        self._keys = set()
        self._actions = set()
        self._updated = time.monotonic()

    def key(self, key, pressed):
        with self._lock:
            if pressed:
                if key in ACTION_KEYS and key not in self._keys:
                    self._actions.add(key)
                self._keys.add(key)
            else:
                self._keys.discard(key)

    def refresh(self):
        with self._lock:
            self._updated = time.monotonic()

    def clear(self):
        with self._lock:
            self._keys.clear()
            self._actions.clear()

    def read(self, now):
        with self._lock:
            if now - self._updated >= INPUT_TIMEOUT:
                raise RuntimeError("Keyboard updates stopped.")
            actions, self._actions = self._actions, set()
            return self._keys & STICK_KEYS, actions


class BenchCommands:
    def __init__(self, turn_times=None):
        self.calibration_sent = False
        self.takeoff_requested = False
        self.flag = 0
        self.remaining = 0
        self.sticks = CENTERED
        self.turn_times = turn_times or {}
        self.turn_key = None
        self.turn_until = 0.0
        self.descent_latched = False

    def sticks_for(self, keys):
        descent = "v" in keys
        if descent:
            keys = {"s"}
        roll, pitch, _, _ = stick_axes(KEYS_BY_AXIS, keys, PITCH_ROLL_TRAVEL)
        if pitch > CENTER:
            pitch = FORWARD_PITCH_LIMIT
        _, _, throttle, _ = stick_axes(KEYS_BY_AXIS, keys, DESCENT_TRAVEL if descent else THROTTLE_TRAVEL)
        _, _, _, yaw = stick_axes(KEYS_BY_AXIS, keys, YAW_TRAVEL)
        target = (roll, pitch, throttle, yaw)
        axes = []
        for current, requested in zip(self.sticks, target):
            if requested == CENTER or (current - CENTER) * (requested - CENTER) < 0:
                # Release or reversal should not carry the previous command forward.
                axes.append(CENTER)
            else:
                # Ease into the requested deflection in steps of four units at 20 Hz.
                axes.append(current + max(-4, min(4, requested - current)))
        self.sticks = tuple(axes)
        return self.sticks

    def frame(self, keys, actions, *, now=None):
        """Return the axes, flag and any status from this operator sample."""
        actions = actions - {"m"}
        if "y" in actions and not self.descent_latched:
            self.descent_latched = True
            self.turn_key = None
            self.remaining = 0
            self.flag = 0
            self.sticks = (CENTER, CENTER, min(self.sticks[2], CENTER), CENTER)
            return self.sticks_for({"v"}), 0, "Y descent locked on. Press Space once fully down and still."
        if self.descent_latched:
            return self.sticks_for({"v"}), 0, ""
        landing_disabled = "l" in actions
        status = "L is disabled. This controller has no verified landing command." if landing_disabled else ""
        if self.remaining:
            self.sticks = CENTERED
            return CENTERED, self.flag, status
        if self.flag:
            self.flag = 0
            return CENTERED, 0, status  # Separate consecutive one-key sequences.
        if self.turn_key is not None:
            if now is None:
                now = time.monotonic()
            if not keys and now < self.turn_until:
                return self.sticks_for({self.turn_key}), 0, status
            self.turn_key = None
            self.sticks = CENTERED
            return self.sticks_for(keys), 0, "Turn ended. Manual control available."
        if actions and not keys and not landing_disabled:
            if actions in ({"q"}, {"e"}):
                action = next(iter(actions))
                duration = self.turn_times.get(action)
                if duration is None:
                    status = "Quarter-turn timing is unset. Measure a 90-degree A or D hold first."
                elif not self.takeoff_requested:
                    status = "Timed turns are available after the takeoff request."
                else:
                    self.turn_key = TURN_KEYS[action]
                    self.turn_until = (time.monotonic() if now is None else now) + duration
                    self.sticks = CENTERED
                    return self.sticks_for({self.turn_key}), 0, "Timed turn active. Any direction key cancels it."
            elif actions == {"g"} and not self.takeoff_requested:
                self.calibration_sent = False
                self.flag = GYRO_CORRECTION
                status = "Sending GL gyro correction."
            elif actions == {"t"} and self.calibration_sent and not self.takeoff_requested:
                self.takeoff_requested = True
                self.flag = ONE_KEY_ACTION
                status = "Sending takeoff request. Check the aircraft's response."
            else:
                status = "Use G before T with the drone on the ground."
            if self.flag:
                self.sticks = CENTERED
                self.remaining = COMMAND_FRAMES
                return CENTERED, self.flag, status
        return self.sticks_for(keys), 0, status

    def sent(self):
        if self.remaining:
            self.remaining -= 1
            if self.remaining == 0 and self.flag == GYRO_CORRECTION:
                self.calibration_sent = True


class ForwardTiming:
    """Measure outgoing forward input and the first operator mark in each hold."""

    def __init__(self):
        self.started = None
        self.mark = None

    def observe(self, now, *, forward, marked):
        if self.started is None:
            if not forward:
                return None
            self.started = now
            self.mark = None

        elapsed = now - self.started
        if forward and marked and self.mark is None:
            self.mark = elapsed
        mark_text = "" if self.mark is None else f"   Slowdown marked at {self.mark:.2f} s"
        if forward:
            return f"Forward hold {elapsed:.1f} s{mark_text}"
        self.started = None
        return f"Last forward hold {elapsed:.2f} s{mark_text}"


@contextmanager
def pause_viewer(stop, updates):
    """Keep the old viewer paused until the combined session releases RTSP."""
    try:
        lease = viewer_request("pause")
    except ConnectionRefusedError:
        yield
        return
    token = lease.get("token")
    if not isinstance(token, str) or not token:
        raise RuntimeError("The browser viewer did not return a camera lease.")
    renewal_stop = threading.Event()

    def renew():
        while not renewal_stop.wait(5):
            try:
                viewer_request("pause", token, timeout=2)
            except (OSError, HTTPException, RuntimeError, ValueError):
                updates.put(("status", "Lost the browser camera lease. Ending the session."))
                stop.set()
                return

    renewal = None
    try:
        viewer_request("pause", token, timeout=2)
        renewal = threading.Thread(target=renew)
        renewal.start()
        yield
    finally:
        renewal_stop.set()
        if renewal is not None:
            renewal.join()
        try:
            viewer_request("resume", token)
        except (OSError, HTTPException, RuntimeError, ValueError):
            updates.put(("status", "The browser viewer will retry when its camera lease expires."))


class CameraPreview:
    def __init__(self, people=None, *, rotation_degrees=0):
        self.frame = None
        self.people = people
        self.rotation_degrees = rotation_degrees

    def run(self, stop, updates, *, external_keepalive=True):
        try:
            import cv2
        except ImportError:
            updates.put(("camera", "OpenCV is required for the RTSP preview."))
            return

        rotation_codes = {90: cv2.ROTATE_90_CLOCKWISE, 180: cv2.ROTATE_180, 270: cv2.ROTATE_90_COUNTERCLOCKWISE}
        previous_rotation = self.rotation_degrees
        source = KyUfoCameraSource(external_keepalive=external_keepalive)
        try:
            while not stop.is_set():
                if source.open():
                    while not stop.is_set():
                        frame = source.read_frame()
                        if frame is None:
                            break
                        rotation = self.rotation_degrees
                        if rotation != previous_rotation:
                            if self.people is not None:
                                self.people.reset()
                            previous_rotation = rotation
                        if rotation:
                            frame = cv2.rotate(frame, rotation_codes[rotation])
                        height, width = frame.shape[:2]
                        scale = min(640 / width, 360 / height, 1)
                        if scale < 1:
                            frame = cv2.resize(frame, (max(1, int(width * scale)), max(1, int(height * scale))),
                                               interpolation=cv2.INTER_AREA)
                        ok, ppm = cv2.imencode(".ppm", frame)
                        if ok:
                            self.frame = ppm.tobytes()
                        if self.people is not None:
                            self.people.submit(frame)
                self.frame = None
                if self.people is not None:
                    self.people.reset()
                updates.put(("camera", source.message))
                stop.wait(1)
        finally:
            self.frame = None
            if self.people is not None:
                self.people.reset()
            source.close()


def camera_only(preview, stop, updates):
    try:
        with pause_viewer(stop, updates):
            preview.run(stop, updates, external_keepalive=False)
    except (OSError, HTTPException, ValueError, RuntimeError, TimeoutExpired) as exc:
        updates.put(("ended", str(exc) or type(exc).__name__))
    else:
        updates.put(("ended", "Camera closed."))
    finally:
        stop.set()


def send_loop(operator, stop, cutoff_requested, updates, *, live=False, preview=None, end_reason=lambda: "",
              turn_times=None):
    """Own the UDP socket and transmit current input at the GL cadence."""
    link = None
    camera = None
    armed = False
    movement_requested = False
    commands = BenchCommands(turn_times)
    measured_turn = None
    latest_log = None
    next_log = next_frame = time.monotonic()
    label = "TX" if live else "Preview"
    end_message = "Controls ended."
    reported_flag = 0
    reported_pitch = None
    forward_timing = ForwardTiming()
    reported_timing = None
    resources = ExitStack()
    try:
        if live:
            adapter, address = verified_route()
            resources.enter_context(pause_viewer(stop, updates))
            link = ManualLink()
            link.open(address=address)
            if stop.is_set():
                return
            operator.clear()
            updates.put(("status", f"GL 101 replied via {adapter} ({address}). Controls live."))
            if preview is not None:
                camera = threading.Thread(target=preview.run, args=(stop, updates), daemon=True)
                camera.start()
        else:
            updates.put(("status", "Preview active. No packets are sent."))
        armed = True
        while not stop.is_set():
            now = time.monotonic()
            keys, actions = operator.read(now)
            axes, flag, status = commands.frame(keys, actions, now=now)
            if status:
                updates.put(("status", status))
            packet = control_packet(axes, flag)
            movement_requested |= axes != CENTERED or flag == ONE_KEY_ACTION
            if link is not None:
                link.transmit(packet)
            if axes[1] != reported_pitch:
                reported_pitch = axes[1]
                updates.put(("pitch", f"{label} pitch {reported_pitch}"))
            timing = forward_timing.observe(now, forward="up" in keys and axes[1] > CENTER and not flag,
                                            marked="m" in actions)
            if timing is not None and timing != reported_timing:
                reported_timing = timing
                updates.put(("forward_timing", timing))
            commands.sent()
            manual_yaw = next(iter(keys)) if keys in ({"a"}, {"d"}) and axes[3] != CENTER and not flag else None
            if measured_turn is not None and manual_yaw != measured_turn[0]:
                key, start = measured_turn
                updates.put(("turn", f"Last {key.upper()} hold: {max(1, round((now - start) * 1000))} ms"))
                measured_turn = None
            if manual_yaw is not None and measured_turn is None:
                measured_turn = (manual_yaw, now)
            if flag != reported_flag:
                reported_flag = flag
                if flag:
                    action = "G gyro correction" if flag == GYRO_CORRECTION else "T takeoff request"
                    updates.put(("command", f"{label} {action}. {packet.hex(' ')}"))
            if flag == GYRO_CORRECTION and commands.remaining == 0:
                updates.put(("status", "G sequence complete. T is ready."))

            # Keep one representative packet per second. A command packet takes
            # precedence over stick motion, which takes precedence over idle.
            rank = 2 if flag else int(axes != CENTERED)
            if latest_log is None or rank >= latest_log[0]:
                descent = ""
                if axes[2] < CENTER:
                    if commands.descent_latched:
                        descent = " Y descent"
                    elif "v" in keys:
                        descent = " V descent"
                latest_log = (rank, f"{label}{descent}  {packet.hex(' ')}")
            if now >= next_log:
                updates.put(("packet", latest_log[1]))
                next_log = now + 1
                latest_log = None

            next_frame += INTERVAL
            after_send = time.monotonic()
            if next_frame <= after_send:
                next_frame = after_send + INTERVAL
            stop.wait(next_frame - after_send)
    except (OSError, HTTPException, ValueError, RuntimeError, TimeoutExpired) as exc:
        end_message = str(exc) or type(exc).__name__
    finally:
        if end_message == "Controls ended." and end_reason():
            end_message = end_reason()
        stop.set()
        if link is not None:
            if armed and (movement_requested or cutoff_requested.is_set()):
                sent = 0
                for _ in range(CUTOFF_REPEATS):
                    try:
                        link.stop_motors()
                        sent += 1
                    except OSError:
                        pass
                    time.sleep(INTERVAL)
                suffix = f" Cutoff frames sent: {sent}."
                if sent:
                    suffix += f" {link.cutoff.hex(' ')}"
                end_message += suffix
            link.close()
        if camera is not None:
            camera.join()
        resources.close()
        updates.put(("ended", end_message))


def run_window(*, live, video, turn_times=None):
    import tkinter as tk
    from tkinter import ttk

    root = tk.Tk()
    root.title("KY UFO keyboard controller")
    root.minsize(520, 220)
    panel = ttk.Frame(root, padding=16)
    panel.pack(fill="both", expand=True)
    status = tk.StringVar(value="Ready for a propeller-free bench check." if live else "Ready for preview.")
    packet = tk.StringVar()
    last_command = tk.StringVar()
    turn_readout = tk.StringVar()
    pitch_readout = tk.StringVar()
    forward_readout = tk.StringVar(value="Hold ↑ to time forward input. Press M to mark the slowdown.")
    ttk.Label(panel, textvariable=status, wraplength=650).pack(anchor="w")
    ttk.Label(panel, text="W/S throttle   A/D yaw   ↑/↓ pitch   ←/→ roll").pack(anchor="w", pady=(6, 0))
    ttk.Label(panel, text="G calibrate   T takeoff request   L disabled   Space/Esc cutoff").pack(anchor="w")
    ttk.Label(panel, text="Hold V for manual descent. Once fully down and still, keep V held and press Space.",
              wraplength=650).pack(anchor="w", pady=(4, 0))
    ttk.Label(panel, text="Tap Y to keep descending after you release it. Once fully down and still, press Space.",
              wraplength=650).pack(anchor="w")
    ttk.Label(panel, text="Q/E replay measured left/right turns. Hold A/D and release to measure.",
              wraplength=650).pack(anchor="w")
    ttk.Label(panel, textvariable=turn_readout).pack(anchor="w")
    ttk.Label(panel, textvariable=pitch_readout).pack(anchor="w")
    ttk.Label(panel, textvariable=forward_readout).pack(anchor="w")
    ttk.Label(panel, textvariable=packet, font="TkFixedFont").pack(anchor="w", pady=(6, 0))
    ttk.Label(panel, textvariable=last_command, wraplength=650).pack(anchor="w")
    people = preview = None
    video_panel = ttk.Frame(panel)
    picture = ttk.Label(video_panel)
    people_panel = ttk.Frame(video_panel)
    people_status = tk.StringVar()
    ttk.Label(people_panel, textvariable=people_status, wraplength=320).pack(anchor="w")
    people_picture = ttk.Label(people_panel)
    people_picture.pack(anchor="w")
    if video:
        from dronesec.config import load_yaml
        from scripts.ky_ufo_people import build_people_preview

        settings = load_yaml("settings.yaml")
        rotation = settings.get("ky_ufo_camera", {}).get("rotation_degrees", 0)
        if rotation not in tuple(CAMERA_ORIENTATIONS):
            rotation = 0
        people = build_people_preview(settings)
        preview = CameraPreview(people, rotation_degrees=rotation)
        yolo_enabled = tk.BooleanVar(value=False)

        def toggle_people():
            enabled = yolo_enabled.get()
            people.enable(enabled)
            if enabled:
                people_panel.pack(side="left", anchor="n", padx=(12, 0))
            else:
                people_panel.pack_forget()

        def rotate_view():
            preview.rotation_degrees = (preview.rotation_degrees + 90) % 360
            rotate_button.configure(text=f"Rotate view · {CAMERA_ORIENTATIONS[preview.rotation_degrees]}")

        camera_options = ttk.Frame(panel)
        camera_options.pack(anchor="w", pady=(6, 0))
        rotate_button = ttk.Button(camera_options, text=f"Rotate view · {CAMERA_ORIENTATIONS[rotation]}",
                                   command=rotate_view, takefocus=False)
        rotate_button.pack(side="left", padx=(0, 12))
        ttk.Checkbutton(camera_options, text="YOLO people", variable=yolo_enabled,
                        command=toggle_people, takefocus=False).pack(side="left")
        video_panel.pack(anchor="w", pady=(8, 0))
        picture.pack(side="left", anchor="n")
    operator, stop, cutoff = OperatorInput(), threading.Event(), threading.Event()
    updates = SimpleQueue()
    worker = None
    controlling = False
    image_bytes = None
    people_bytes = None
    reason = ""
    closing = False

    def stop_session(message):
        nonlocal reason
        if not stop.is_set():
            reason = message
            stop.set()

    def start():
        nonlocal worker, operator, stop, cutoff, reason, controlling
        if worker is not None and worker.is_alive():
            return
        operator, stop, cutoff = OperatorInput(), threading.Event(), threading.Event()
        controlling = True
        reason = ""
        packet.set("")
        last_command.set("")
        turn_readout.set("")
        pitch_readout.set("")
        forward_readout.set("Hold ↑ to time forward input. Press M to mark the slowdown.")
        status.set("Connecting to the drone…" if live else "Starting keyboard preview…")
        start_button.configure(state="disabled")
        if preview is not None:
            camera_button.configure(state="disabled")
        root.focus_set()
        operator.refresh()
        worker = threading.Thread(target=send_loop, args=(operator, stop, cutoff, updates),
                                  kwargs={"live": live, "preview": preview, "end_reason": lambda: reason,
                                          "turn_times": turn_times})
        worker.start()

    def toggle_camera():
        nonlocal worker, stop, controlling
        if worker is not None:
            if not controlling:
                stop.set()
                status.set("Closing camera…")
                camera_button.configure(state="disabled")
            return
        stop = threading.Event()
        controlling = False
        status.set("Camera only.")
        picture.configure(text="Connecting to the camera…")
        start_button.configure(state="disabled")
        camera_button.configure(text="Stop camera")
        worker = threading.Thread(target=camera_only, args=(preview, stop, updates))
        worker.start()

    def key(event, pressed):
        if worker is None or not controlling or stop.is_set():
            return None
        name = event.keysym.lower()
        if pressed and name in {"space", "escape"}:
            cutoff.set()
            stop_session("Cutoff key pressed.")
            return "break"
        if name in STICK_KEYS or name in ACTION_KEYS:
            operator.key(name, pressed)
            return "break"
        return None

    def update():
        nonlocal image_bytes, people_bytes, worker
        if worker is not None and controlling and not stop.is_set():
            if root.focus_get() is None or root.state() == "iconic":
                stop_session("Controller window lost focus. Click Enable bench controls to try again." if live else
                             "Preview window lost focus. Click Start keyboard preview to try again.")
            else:
                operator.refresh()
        while True:
            try:
                kind, message = updates.get_nowait()
            except Empty:
                break
            if kind == "packet":
                packet.set(message)
                print(message, flush=True)
            elif kind == "command":
                last_command.set(message)
                print(message, flush=True)
            elif kind == "camera":
                picture.configure(text=message)
            elif kind == "turn":
                turn_readout.set(message)
                print(message, flush=True)
            elif kind == "pitch":
                pitch_readout.set(message)
            elif kind == "forward_timing":
                forward_readout.set(message)
            else:
                status.set(message)
                print(message, flush=True)
                if kind == "ended":
                    pitch_readout.set("")
                    if not controlling:
                        picture.configure(text="")
        if worker is not None and not worker.is_alive() and not closing:
            worker = None
            start_button.configure(state="normal")
            if preview is not None:
                camera_button.configure(text="Start camera", state="normal")
        if preview is not None and (frame := preview.frame) is not image_bytes:
            image_bytes = frame
            picture.image = tk.PhotoImage(data=frame, format="PPM") if frame else None
            picture.configure(image=picture.image or "", text="")
        if people is not None:
            sample, caption = people.read()
            if caption != people_status.get():
                people_status.set(caption)
            if sample is not people_bytes:
                people_bytes = sample
                people_picture.image = tk.PhotoImage(data=sample, format="PPM") if sample else None
                people_picture.configure(image=people_picture.image or "")
        root.after(25, update)

    def close():
        nonlocal closing
        closing = True
        stop_session("Controller window closed.")
        if worker is not None and worker.is_alive():
            status.set("Closing the session…")
            root.after(50, close)
        else:
            root.destroy()

    buttons = ttk.Frame(panel)
    buttons.pack(anchor="w", pady=(10, 0))
    if preview is not None:
        camera_button = ttk.Button(buttons, text="Start camera", command=toggle_camera)
        camera_button.pack(side="left", padx=(0, 8))
    start_button = ttk.Button(buttons, text="Enable bench controls" if live else "Start keyboard preview", command=start)
    start_button.pack(side="left")
    root.bind("<KeyPress>", lambda event: key(event, True))
    root.bind("<KeyRelease>", lambda event: key(event, False))
    root.protocol("WM_DELETE_WINDOW", close)
    root.after(25, update)
    try:
        root.mainloop()
    finally:
        stop.set()
        if people is not None:
            people.close()
        if worker is not None:
            worker.join()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="verify the adapter and GL heartbeat only")
    mode.add_argument("--live", action="store_true", help="enable the option to start a propeller-free bench session")
    parser.add_argument("--no-video", action="store_true", help="use the live controls without opening RTSP")
    parser.add_argument("--left-turn-ms", type=int, help="measured A hold in milliseconds for Q")
    parser.add_argument("--right-turn-ms", type=int, help="measured D hold in milliseconds for E")
    args = parser.parse_args(argv)
    if args.check:
        adapter, address = verified_route()
        link = ManualLink()
        try:
            link.open(address=address)
            print(f"{adapter} {address} -> {VIDEO_PEER[0]}:{VIDEO_PEER[1]}. GL 101 replied.")
        finally:
            link.close()
        return
    turn_times = {}
    for key, milliseconds in (("q", args.left_turn_ms), ("e", args.right_turn_ms)):
        if milliseconds is not None:
            if not 100 <= milliseconds <= 5000:
                parser.error("Measured turn time must be between 100 and 5000 ms.")
            turn_times[key] = milliseconds / 1000
    run_window(live=args.live, video=args.live and not args.no_video, turn_times=turn_times)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, TimeoutExpired, KeyboardInterrupt) as exc:
        raise SystemExit(str(exc)) from None
