// Pure binding resolution and output shaping; PWM conversion stays with the transport.
// Default bindings for every action and context live in bindings.js.
export const CHANNELS = ["left_ud", "left_lr", "right_ud", "right_lr", "left_wave", "right_wave"];
export const PRESETS = {
  current: {
    left_lr: "a0",
    left_ud: "-a1",
    right_lr: "a2",
    right_ud: "-a3",
    left_wave: ["b7", "b6"],
    right_wave: ["b5", "b4"],
  },
  drone: {
    left_lr: "a0",
    left_ud: "-a1",
    right_lr: "a2",
    right_ud: "-a3",
    left_wave: ["b7", "b6"],
    right_wave: ["b5", "b4"],
  },
};
export function bindingValue(binding, snapshot) {
  if (Array.isArray(binding)) return bindingValue(binding[0], snapshot) - bindingValue(binding[1], snapshot);
  // Leading "+" is SDL positive half-axis notation: only the positive half of the raw value counts.
  const match = /^([+-]?)([ab])(\d+)(~?)$/.exec(binding || "");
  if (!match) return 0;
  const raw = (match[2] === "a" ? snapshot.axes : snapshot.buttons)[Number(match[3])] || 0;
  const value = match[1] === "+" ? Math.max(0, raw) : raw;
  const sign = match[1] === "-" ? -1 : 1;
  return sign * (match[4] ? (value > 0.5 ? 1 : 0) : value);
}
export function radial(x, y, inner = 0.08, outer = 0.02) {
  const length = Math.hypot(x, y);
  if (length <= inner) return [0, 0];
  const scale = Math.min(1, (length - inner) / Math.max(0.01, 1 - inner - outer)) / length;
  return [x * scale, y * scale];
}
export function curve(value, { expo = 0, sensitivity = 1, invert = false } = {}) {
  const magnitude = Math.min(1, Math.abs(value));
  return Math.max(
    -1,
    Math.min(1, Math.sign(value) * ((1 - expo) * magnitude + expo * magnitude ** 3) * sensitivity * (invert ? -1 : 1)),
  );
}

// Apply physical-stick preferences before the bindings route the axes to vehicle channels.
export function shapeStick(x, y, {inner, outer, expo, invert}) {
  const [horizontal, vertical] = radial(x, y, inner, outer);
  return [curve(horizontal, {expo}), curve(vertical, {expo, invert})];
}

// Resting sensor noise, below any deliberate travel. Without it a zero dead zone or a trigger
// resting at 1/255 would keep a reconnected pad locked out of the pause menu.
const REST_NOISE = 0.03;

// Auto-resume must not release a flight command. Check unmasked stick travel on unknown
// devices, then include analogue triggers and any additional axes rebound to flight.
export function centeredForResume(snapshot, rows, leftInner, rightInner) {
  if (!snapshot || !snapshot.buttons.every(value => value < 0.1)) return false;
  const axes = snapshot.rawAxes || snapshot.axes;
  const [lx = 0, ly = 0, rx = 0, ry = 0] = axes;
  const leftRest = Math.max(leftInner, REST_NOISE);
  const rightRest = Math.max(rightInner, REST_NOISE);
  if (!(Math.hypot(lx, ly) <= leftRest && Math.hypot(rx, ry) <= rightRest)) return false;
  const centered = {axes: axes.map((value, index) => index < 4 ? 0 : value), buttons: snapshot.buttons};
  return rows.every(row => !row.axis || [row.pad].flat().every(part =>
    Math.abs(bindingValue(part, centered)) <= REST_NOISE));
}

// Capability is advertised by telemetry, never inferred from the client defaults.
export function assistFields(state, controls) {
  const assist = state?.assist;
  if (!assist || typeof assist !== "object" || Array.isArray(assist)) return {};
  const fields = { assist: controls.assist, profile: controls.profile };
  if (assist.station_lock_supported === true) {
    fields.station_lock = controls.station_lock === true && controls.assist === 0 && !state.remote_control;
  }
  return fields;
}
