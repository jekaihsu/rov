// Input shaping and mapping regressions, independent of browser globals.
import test from "node:test";
import assert from "node:assert/strict";
import { radial, curve, bindingValue, centeredForResume } from "../viewer/input/actions.js";
import { deviceKey, normalize, padSelection } from "../viewer/input/devices.js";
import { BINDINGS } from "../viewer/input/bindings.js";

test("automatic resume respects radial dead zones, trigger travel and rebound flight axes", () => {
  const snapshot = { axes: [0.05, 0, 0.075, 0.075, -1], buttons: Array(8).fill(0) };
  assert.equal(centeredForResume(snapshot, BINDINGS, 0.08, 0.08), false);
  assert.equal(centeredForResume(snapshot, BINDINGS, 0.08, 0.12), true);
  assert.equal(centeredForResume(snapshot, BINDINGS, 0.04, 0.12), false);
  snapshot.axes.fill(0);
  snapshot.buttons[7] = 0.08;
  assert.equal(centeredForResume(snapshot, BINDINGS, 0.08, 0.08), false);
  snapshot.buttons[7] = 0;
  snapshot.axes[4] = 0.5;
  const rebound = [{ axis: true, pad: "-a4" }];
  assert.equal(centeredForResume(snapshot, rebound, 0.08, 0.08), false);
  snapshot.axes[4] = 0;
  assert.equal(centeredForResume(snapshot, rebound, 0, 0), true);
  // A worn pad at rest: slight drift with the dead zone set to zero, trigger resting at 1/255.
  snapshot.axes[0] = 0.02;
  snapshot.buttons[7] = 1 / 255;
  assert.equal(centeredForResume(snapshot, BINDINGS, 0, 0), true);
  snapshot.axes[0] = 0.04;
  assert.equal(centeredForResume(snapshot, BINDINGS, 0, 0), false);
  snapshot.axes[0] = 0;
  snapshot.rawAxes = [0, 0, 1, 0];
  assert.equal(centeredForResume(snapshot, BINDINGS, 0.08, 0.08), false, "masked stick is still held");
});

test("opposing inputs cannot cancel each other to resume flight", () => {
  const snapshot = { axes: [0, 0, 0, 0], buttons: Array(8).fill(0) };
  snapshot.buttons[6] = snapshot.buttons[7] = 0.08;
  assert.equal(centeredForResume(snapshot, BINDINGS, 0.08, 0.08), false);
  snapshot.buttons.fill(0);
  snapshot.axes.push(1, 1);
  const rebound = [{ axis: true, pad: ["a4", "a5"] }];
  assert.equal(centeredForResume(snapshot, rebound, 0.08, 0.08), false);
  snapshot.axes.fill(0);
  assert.equal(centeredForResume(snapshot, rebound, 0.08, 0.08), true);
});

test("radial deadzone preserves direction and saturates diagonally", () => {
  assert.deepEqual(radial(0.02, 0.03), [0, 0]);
  const [x, y] = radial(1, 1);
  assert.ok(Math.abs(Math.hypot(x, y) - 1) < 1e-10);
  assert.equal(x, y);
});
test("curve preserves neutral, supports inversion and bounds output", () => {
  assert.equal(curve(0), 0);
  assert.equal(curve(0.5, { expo: 1 }), 0.125);
  assert.equal(curve(1, { invert: true }), -1);
  assert.equal(curve(1, { sensitivity: 2 }), 1);
});
test("bindings handle signed axes, trigger buttons and absent HOTAS controls", () => {
  const snapshot = { axes: [0.75], buttons: [0.8, 0.2] };
  assert.equal(bindingValue("-a0", snapshot), -0.75);
  assert.ok(Math.abs(bindingValue(["b0", "b1"], snapshot) - 0.6) < 1e-10);
  assert.equal(bindingValue("b0~", snapshot), 1);
  assert.equal(bindingValue("a50", snapshot), 0);
});
test("standard, database and custom mappings use explicit paths", () => {
  const pad = { id: "Vendor: 1234 Product: abcd", axes: [0.2, 0.4], buttons: [{ value: 1 }] };
  assert.equal(deviceKey(pad.id), "1234:abcd");
  const db = { "1234:abcd": { axes: ["-a1"], buttons: ["b0"] } };
  assert.equal(normalize(pad, db).axes[0], -0.4);
  assert.equal(normalize({ ...pad, mapping: "standard" }, db).axes[0], 0.2);
  assert.equal(normalize({ ...pad, id: "unknown" }, db).known, false);
  assert.equal(normalize(pad, db, { [pad.id]: { axes: ["a0"], buttons: [] } }).axes[0], 0.2);
});
import { createDevices } from "../viewer/input/devices.js";
import { createHaptics } from "../viewer/input/haptics.js";
test("active device follows movement, explicit selection, hot unplug", () => {
  let pads = [0, 1].map((index) => ({
    index,
    id: String(index),
    connected: true,
    mapping: "standard",
    axes: [0, 0, 0, 0],
    buttons: [],
  }));
  Object.defineProperty(globalThis, "navigator", { configurable: true, value: { getGamepads: () => pads } });
  const devices = createDevices({}, {});
  assert.equal(devices.poll().pad.index, 0);
  pads[1].axes[0] = 0.7;
  assert.equal(devices.poll().pad.index, 1);
  assert.equal(devices.poll("0").pad.index, 0);
  assert.equal(devices.poll("keyboard").pad, null);
  const selected = pads[0];
  pads = [null, pads[1]];
  assert.equal(devices.poll("0").pad, null, "activity on another pad cannot replace a selected device");
  assert.equal(devices.poll("0").snapshot, null);
  assert.equal(devices.poll().pad.index, 1, "automatic selection still follows the active pad");
  const choice = padSelection(selected);
  pads[0] = { ...selected, id: "replacement" };
  assert.equal(devices.poll(choice).pad, null, "a new controller may reuse the vacant slot");
  pads[0] = selected;
  assert.equal(devices.poll(choice).pad, selected);
  assert.equal(devices.poll("0").pad, selected);
  pads = [];
  assert.equal(devices.poll().pad, null);
});
test("haptics ignores unsupported devices and respects strength", async () => {
  createHaptics(() => null, {}).pulse("photo");
  let effect;
  const settings = { strength: 0.5 };
  // padHaptics on; motionComfort off — a blanket `() => true` would also scale strength for comfort.
  const fidelity = {
    get(id) {
      return id !== "motionComfort";
    },
  };
  const haptics = createHaptics(
    () => ({
      vibrationActuator: {
        playEffect: (...args) => {
          effect = args;
        },
      },
    }),
    settings,
    fidelity,
  );
  haptics.pulse("unlock");
  assert.equal(effect[1].strongMagnitude, 0.15);
  const felt = {};
  for (const name of ["lock", "unlock", "photo", "touch", "hard", "tension", "snag", "broken"]) {
    haptics.pulse(name);
    felt[name] = `${effect[1].duration}:${effect[1].strongMagnitude}`;
  }
  assert.equal(new Set(Object.values(felt)).size, 8, "each event has its own rumble");
  fidelity.get = () => false;
  effect = null;
  haptics.pulse("hard");
  assert.equal(effect, null);
});

import { assistFields } from "../viewer/input/actions.js";
import { readHUDButtons } from "../viewer/hud/flight_hud.js";
test("legacy RC omits auxiliary fields until an assist object is advertised", () => {
  const controls = { assist: 2, profile: "normal" };
  for (const state of [null, {}, { assist: null }, { assist: 2 }, { assist: [] }]) {
    assert.deepEqual(assistFields(state, controls), {});
  }
  assert.deepEqual(assistFields({ assist: {} }, controls), controls);
  assert.deepEqual(assistFields({ assist: { level: 1 } }, controls), controls);
});
test("HUD consumes semantic directions without polling a device", () => {
  Object.defineProperty(globalThis, "navigator", {
    configurable: true,
    value: {
      getGamepads() {
        throw Error("HUD must not poll");
      },
    },
  });
  assert.deepEqual(readHUDButtons({ up: 1, right: 0.8 }), [true, false, true, false]);
  assert.deepEqual(readHUDButtons(), [false, false, false, false]);
});
