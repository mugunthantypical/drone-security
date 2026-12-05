import { useEffect, useId, useRef, useState } from "react";
import "./remote-stick.css";

type AxisValue = number | null;
type Stick = "left" | "right";

interface DeviceSample {
  key: string;
  index: number;
  name: string;
  standard: boolean;
  axes: AxisValue[];
}

interface AxisMapping {
  horizontal: number | null;
  vertical: number | null;
  reverseX: boolean;
  reverseY: boolean;
}

interface Reading {
  devices: DeviceSample[];
  selectedKey: string;
  autoSelect: boolean;
  disconnected: boolean;
  stick: Stick;
  mapping: AxisMapping;
}

const noMapping: AxisMapping = { horizontal: null, vertical: null, reverseX: false, reverseY: false };
const initialReading: Reading = {
  devices: [], selectedKey: "", autoSelect: true, disconnected: false, stick: "left", mapping: noMapping,
};

function sampleDevices(): DeviceSample[] {
  return Array.from(navigator.getGamepads()).flatMap((device) => {
    if (!device?.connected) return [];
    const { index, id, mapping, axes } = device;
    return [{
      key: JSON.stringify([index, id, mapping, axes.length]),
      index,
      name: id || `Controller ${index + 1}`,
      standard: mapping === "standard",
      axes: Array.from(axes, (axis) => Number.isFinite(axis) ? axis : null),
    }];
  });
}

function sameDevices(previous: DeviceSample[], next: DeviceSample[]) {
  return previous.length === next.length && next.every((sample, index) =>
    previous[index].key === sample.key && sample.axes.every((axis, axisIndex) => axis === previous[index].axes[axisIndex]));
}

function updateDevices(reading: Reading, devices: DeviceSample[]): Reading {
  if (sameDevices(reading.devices, devices)) return reading;
  const lost = Boolean(reading.selectedKey) && !devices.some((device) => device.key === reading.selectedKey);
  return {
    ...reading,
    devices,
    selectedKey: lossAwareSelection(reading, devices, lost),
    autoSelect: reading.autoSelect && devices.length === 0,
    disconnected: reading.disconnected || lost,
    mapping: lost ? noMapping : reading.mapping,
    stick: lost ? "left" : reading.stick,
  };
}

function lossAwareSelection(reading: Reading, devices: DeviceSample[], lost: boolean) {
  if (lost) return "";
  return reading.selectedKey || (reading.autoSelect && devices.length === 1 ? devices[0].key : "");
}

function readStick(device: DeviceSample | undefined, stick: Stick, mapping: AxisMapping) {
  if (!device) return null;

  const standardOffset = stick === "left" ? 0 : 2;
  const horizontal = device.standard ? standardOffset : mapping.horizontal;
  const vertical = device.standard ? standardOffset + 1 : mapping.vertical;
  if (horizontal == null || vertical == null || horizontal === vertical) return null;

  const x = device.axes[horizontal];
  const y = device.axes[vertical];
  if (x == null || y == null) return null;
  return {
    x: !device.standard && mapping.reverseX ? -x : x,
    y: !device.standard && mapping.reverseY ? -y : y,
  };
}

function formatAxis(value: AxisValue) {
  return value == null ? "—" : value.toFixed(2);
}

function position(value: number) {
  return `${50 + Math.max(-1, Math.min(1, value)) * 42}%`;
}

/** Reads a browser-visible input device. It has no camera or aircraft command path. */
export function RemoteStick({ visible = true }: { visible?: boolean }) {
  const element = useRef<HTMLDivElement>(null);
  const id = useId();
  const [reading, setReading] = useState(initialReading);
  const [enabled, setEnabled] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!enabled) return;
    let frame = 0;

    function suspend(errorMessage = "") {
      window.cancelAnimationFrame(frame);
      setEnabled(false);
      setReading(initialReading);
      setError(errorMessage);
    }

    function hidden() {
      return !visible || document.hidden || !element.current || !!element.current.closest("[hidden], [inert]");
    }

    function poll() {
      if (hidden()) {
        suspend();
        return;
      }
      try {
        const devices = sampleDevices();
        setReading((previous) => updateDevices(previous, devices));
        frame = window.requestAnimationFrame(poll);
      } catch {
        suspend("This browser is blocking controller readings.");
      }
    }

    function disconnected(event: GamepadEvent) {
      const index = event.gamepad.index;
      setReading((previous) => updateDevices(previous, previous.devices.filter((device) => device.index !== index)));
    }

    function checkVisibility() {
      if (hidden()) suspend();
    }

    if (hidden()) {
      suspend();
      return;
    }

    document.addEventListener("visibilitychange", checkVisibility);
    window.addEventListener("gamepaddisconnected", disconnected);
    frame = window.requestAnimationFrame(poll);
    return () => {
      window.cancelAnimationFrame(frame);
      document.removeEventListener("visibilitychange", checkVisibility);
      window.removeEventListener("gamepaddisconnected", disconnected);
    };
  }, [enabled, visible]);

  function start() {
    if (!visible || document.hidden || element.current?.closest("[hidden], [inert]")) return;
    if (typeof navigator.getGamepads !== "function") {
      setError("This browser does not expose game controller input.");
      return;
    }
    try {
      setReading(updateDevices(initialReading, sampleDevices()));
      setError("");
      setEnabled(true);
    } catch {
      setError("This browser is blocking controller readings.");
    }
  }

  function stop() {
    setEnabled(false);
    setReading(initialReading);
    setError("");
  }

  const device = reading.devices.find(({ key }) => key === reading.selectedKey);
  const axes = enabled && visible ? readStick(device, reading.stick, reading.mapping) : null;
  const canMap = !!device && !device.standard && device.axes.length >= 2;
  const message = error || (
    !enabled ? "Read-only stick input." :
    reading.disconnected && !device ? "Controller disconnected. Select a controller to resume." :
    reading.devices.length === 0 ? "Connect a controller, then press a button or move a stick." :
    !device ? "Select a controller." :
    device.axes.length < 2 ? "This controller reports fewer than two axes." :
    !axes && !device.standard ? "Choose two different axes for this stick." :
    !axes ? "This stick has no axis readings." : ""
  );

  return (
    <div className="remote-stick" ref={element}>
      <h4>Physical remote</h4>
      {enabled
        ? <button type="button" className="remote-stick-action" onClick={stop}>Stop reading</button>
        : <button type="button" className="remote-stick-action" onClick={start}>Read controller</button>}
      {message && <p className="remote-stick-status" role="status">{message}</p>}
      {enabled && reading.devices.length > 0 && (
        <div className="remote-stick-field">
          <label htmlFor={`${id}-controller`}>Controller</label>
          <select id={`${id}-controller`} value={reading.selectedKey} onChange={(event) => {
            const selectedKey = event.target.value;
            setReading((previous) => ({
              ...previous, selectedKey, autoSelect: false, disconnected: false, mapping: noMapping, stick: "left",
            }));
          }}>
            <option value="">Choose controller</option>
            {reading.devices.map((sample) => (
              <option value={sample.key} key={sample.key}>{sample.name} · {sample.index + 1}</option>
            ))}
          </select>
        </div>
      )}
      {device?.standard && (
        <div className="remote-stick-field">
          <label htmlFor={`${id}-stick`}>Stick</label>
          <select id={`${id}-stick`} value={reading.stick} onChange={(event) => {
            const stick: Stick = event.target.value === "right" ? "right" : "left";
            setReading((previous) => ({ ...previous, stick }));
          }}>
            <option value="left">Left stick</option>
            <option value="right" disabled={device.axes.length < 4}>Right stick</option>
          </select>
        </div>
      )}
      <div className="remote-stick-plot" aria-hidden="true">
        {axes && <span className="remote-stick-marker" style={{ left: position(axes.x), top: position(axes.y) }} />}
      </div>
      <dl className="remote-stick-values" aria-label="Stick readings">
        <div><dt>Horizontal</dt><dd>{formatAxis(axes?.x ?? null)}</dd></div>
        <div><dt>Vertical</dt><dd>{formatAxis(axes?.y ?? null)}</dd></div>
      </dl>
      {canMap && (
        <div className="remote-stick-mapping" role="group" aria-label="Assign stick axes">
          {(["horizontal", "vertical"] as const).map((axis) => {
            const horizontal = axis === "horizontal";
            const otherAxis = horizontal ? "vertical" : "horizontal";
            const reverse = horizontal ? "reverseX" : "reverseY";
            return (
              <div className="remote-stick-map-row" key={axis}>
                <label className="remote-stick-field" htmlFor={`${id}-${axis}`}>{horizontal ? "Horizontal axis" : "Vertical axis"}</label>
                <select id={`${id}-${axis}`} value={reading.mapping[axis] ?? ""} onChange={(event) => {
                  const value = event.target.value === "" ? null : Number(event.target.value);
                  setReading((previous) => ({ ...previous, mapping: { ...previous.mapping, [axis]: value } }));
                }}>
                  <option value="">Choose axis</option>
                  {device.axes.map((_, index) => (
                    <option value={index} key={index} disabled={index === reading.mapping[otherAxis]}>Axis {index + 1}</option>
                  ))}
                </select>
                <label className="remote-stick-check">
                  <input type="checkbox" checked={reading.mapping[reverse]} onChange={(event) => {
                    const checked = event.target.checked;
                    setReading((previous) => ({ ...previous, mapping: { ...previous.mapping, [reverse]: checked } }));
                  }} />
                  {horizontal ? "Reverse horizontal" : "Reverse vertical"}
                </label>
              </div>
            );
          })}
          <details>
            <summary>Raw axis values</summary>
            <dl className="remote-stick-raw">
              {device.axes.map((axis, index) => (
                <div key={index}><dt>Axis {index + 1}</dt><dd>{formatAxis(axis)}</dd></div>
              ))}
            </dl>
          </details>
        </div>
      )}
    </div>
  );
}
