"""Vehicle power: supply resistance, protected thruster allocation and vehicle electrical loads.

Tether-powered vehicles (X1) have no battery. A topside source with a current limit feeds the vehicle
through the paid-out conductor loop (V = E - IR). Accessories (camera, recording, gimbal, sensors,
remaining electronics, lamps) are served first; thrusters share what is left. Every limit (shared
budget, topside current, per-thruster branch current, converter low-voltage derate) scales all thruster
commands by one non-negative factor, so the commanded thrust direction is preserved. A power trip
(ground fault / insulation monitor, instructor injection) removes all power until it is reset.

Battery vehicles keep a state of charge, now integrated from the total supply current, with a loaded
low-voltage cutoff and restart hysteresis.

All numbers are provisional engineering assumptions, labelled with their source. X1 supply voltage,
power, conductor resistance and protection thresholds are unpublished; see
``docs/reference/x1-measurement-checklist.md`` (PF section).
"""
from __future__ import annotations

import math

import numpy as np

ASSUMED_THRUST_PER_WATT = 0.115    # N/W at full thrust for small electric thrusters (assumption)
LIGHT_LEVELS = (0.0, 0.55, 1.0)    # right_switch 0/1/2, same fractions as the viewer's lamps
BATTERY_RESTART_PERCENT = 2.0      # cutoff hysteresis (assumption)

_ASSUMPTION = "暫定工程假設；非實測"
POWER_PROFILES = {
    "x1": {
        "type": {"value": "tether", "source": "real-rov-research.md: X1 由纜線供電、無電池"},
        "available_w": {"value": 4800.0, "source": _ASSUMPTION + "：X1 供電功率未公開；約可同時供應燈光、"
                                                      "電子負載與全部推進器滿推力的 60%"},
        "thruster_full_w": {"value": 1290.0, "source": _ASSUMPTION + "：暫定推力 148 N ÷ 約 0.115 N/W"},
        "light_w": {"value": 60.0, "source": _ASSUMPTION + "：每盞 6000 lm（經銷商）÷ 約 100 lm/W"},
        "lights": {"value": 2, "source": "經銷商：兩盞 LED"},
        "hotel_w": {"value": 50.0, "source": _ASSUMPTION + "：相機、電子艙、通訊模組"},
    },
    "falcon": {
        "type": {"value": "tether", "source": _ASSUMPTION + "：此類電動觀察／輕作業級 ROV 多由水面供電"},
        "available_w": {"value": 3000.0, "source": _ASSUMPTION},
        "thruster_full_w": {"value": 960.0, "source": _ASSUMPTION + "：推力 110 N ÷ 約 0.115 N/W"},
        "light_w": {"value": 60.0, "source": _ASSUMPTION},
        "lights": {"value": 2, "source": _ASSUMPTION},
        "hotel_w": {"value": 60.0, "source": _ASSUMPTION},
    },
    "bluerov2_heavy": {
        "type": {"value": "battery", "source": "電池供電機型（研究報告：電池型 ROV 操作）"},
        "thruster_full_w": {"value": 430.0, "source": _ASSUMPTION + "：推力 50 N ÷ 約 0.115 N/W"},
        "light_w": {"value": 15.0, "source": _ASSUMPTION},
        "lights": {"value": 2, "source": _ASSUMPTION},
        "hotel_w": {"value": 20.0, "source": _ASSUMPTION},
        "voltage_empty": {"value": 12.0, "source": "研究報告：4S 鋰電池低於 12.0 V 有損壞風險"},
        "voltage_full": {"value": 16.8, "source": _ASSUMPTION + "：4S 滿電 4.2 V/cell"},
    },
}


def loaded_voltage(source, resistance, watts):
    """High-voltage operating point of P = V (E - V) / R, or zero on collapse."""
    discriminant = source * source - 4.0 * resistance * watts
    return (source + math.sqrt(discriminant)) / 2.0 if discriminant >= 0 else 0.0


# Current limits refer to the vehicle input bus, including equivalent branch currents
# upstream of the onboard converters. Cable resistance is for BOTH conductors per paid-out metre.
#
# Tether sizing rule (provisional, X1 data pending): the published X1 operating range is a 350 m
# tether with full performance. The source voltage and topside current limit are therefore the
# smallest round values that still deliver ``available_w`` through 350 m of the assumed conductor
# while the vehicle bus stays above the converter derate threshold. A 300 V source cannot: its
# maximum transfer through 6.3 ohm is 3.6 kW, and the vehicle would lose most thrust at full
# tether, which the published 4 kn current-holding claim contradicts.
#
# Battery vehicles have no command derate band and no separate pack current limit. The published
# propeller map is the place where bus voltage changes thrust, and it stays on its nominal sheet
# (``bus_v`` is left None, see PowerSystem.__init__); a command derate here would invent a second,
# unpublished voltage effect. Only the loaded low-voltage cutoff remains.
for model, profile in POWER_PROFILES.items():
    battery = profile["type"]["value"] == "battery"
    full_w = profile["thruster_full_w"]["value"]
    if battery:
        estimates = {
            "cutoff_v": 12.0,
            "derate_v": 12.0,
            "restart_margin_v": 0.1,
            # Never binds above cutoff; the published map limits thrust at low voltage.
            "branch_limit_a": full_w / 12.0,
            "total_limit_a": None,
            "camera_w": 6.0,
            "sensors_w": 5.0,
            "internal_ohm": 0.010,
        }
    else:
        estimates = {
            "cutoff_v": 200.0,
            "derate_v": 240.0,
            "restart_margin_v": 10.0,
            # A full single thruster is deliverable down to the start of the derate band.
            "branch_limit_a": math.ceil(10.0 * full_w / 240.0) / 10.0,
            "total_limit_a": 17.0 if model == "x1" else 11.0,
            "camera_w": 12.0,
            "sensors_w": 10.0,
            "source_v": 400.0,
            "loop_ohm_m": 0.018,
        }
    estimates.update(record_w=2.0, gimbal_w=2.0)
    for key, value in estimates.items():
        profile[key] = {"value": value, "source": _ASSUMPTION + "；見 x1-measurement-checklist.md PF"}
    if battery:
        # Match 0.004 percent/s at the legacy full-charge, lamps-off idle operating point
        # (pinned by test_power). See the PF checklist for the endurance question this leaves open.
        idle = profile["hotel_w"]["value"]
        idle_bus = loaded_voltage(profile["voltage_full"]["value"], estimates["internal_ohm"], idle)
        capacity = (idle / idle_bus) * 100 / (0.004 * 3600)
        profile["capacity_ah"] = {"value": capacity, "source": _ASSUMPTION + "：以舊版怠速耗電率校準"}


def profile_values(model_id: str) -> dict:
    profile = POWER_PROFILES.get(model_id, POWER_PROFILES["bluerov2_heavy"])
    return {key: item["value"] for key, item in profile.items()}


class PowerSystem:
    def __init__(self, model_id: str = "x1"):
        self.values = profile_values(model_id)
        self.type = self.values["type"]
        self.tripped = False
        self.cutoff = False
        self.limited = False
        self.scale = 1.0
        self.demand_w = 0.0
        self.thruster_w = 0.0
        self.motor_load = None     # delivered electrical power per branch / rated input power
        self.lights_w = 0.0
        self.lights_on = True
        # Loaded bus for the propeller map. None until a supply model sets it.
        # voltage() stays the open-circuit estimate and is not a second thrust input.
        self.bus_v = None
        # Loaded vehicle input voltage of this supply model, reported as state.power.bus_v.
        # Not written to bus_v: feeding it to the published map changes Model O thrust and
        # needs its own review and P0 bench references.
        self.loaded_v = None
        self.current_a = 0.0
        self.aux_w = {}
        self.voltage_limited = False
        self.budget_w = None    # deliverable watts from the last apply(); None until powered

    @property
    def tether(self) -> bool:
        return self.type == "tether"

    def trip(self) -> None:
        self.tripped = True

    def reset(self) -> None:
        self.tripped = False

    def available_w(self, sim) -> float | None:
        if not self.tether:
            return None
        # A parted umbilical opens the conductor loop, independently of the instructor trip latch.
        if getattr(getattr(sim, "tether", None), "broken", False):
            return 0.0
        # An instructor "battery" injection on a tether vehicle sags the supply instead.
        supply = max(0.0, min(1.0, sim.battery / 100.0))
        return self.values["available_w"] * supply

    def apply(self, sim, thr: np.ndarray, rc) -> np.ndarray:
        """Reserve accessories first, then preserve signed thrust ratios under all limits."""
        p = self.values
        available = self.available_w(sim)
        if self.tether:
            source = p["source_v"] * available / p["available_w"]
            resistance = p["loop_ohm_m"] * getattr(getattr(sim, "tether", None), "length", 0.0)
        else:
            source = self.voltage(sim)
            resistance = p["internal_ohm"]

        recording = getattr(getattr(sim, "camera", None), "recording_since", None) is not None
        self.aux_w = {
            "camera": p["camera_w"] + recording * p["record_w"],
            "gimbal": p["gimbal_w"],
            "sensors": p["sensors_w"],
            "electronics": p["hotel_w"] - p["camera_w"] - p["gimbal_w"] - p["sensors_w"],
        }
        self.lights_w = p["light_w"] * p["lights"] * LIGHT_LEVELS[max(0, min(2, int(rc.right_switch)))]
        auxiliary = self.lights_w + sum(self.aux_w.values())
        idle_v = loaded_voltage(source, resistance, auxiliary)
        budget = self._budget(source, resistance, available)
        # Accessory priority cannot override the input current limit. If the base load
        # alone cannot be served, the converter must drop out before allocating motors.
        if idle_v <= p["cutoff_v"] or auxiliary > budget:
            self.cutoff = True
        elif (idle_v >= p["cutoff_v"] + p["restart_margin_v"]
              and (self.tether or sim.battery > BATTERY_RESTART_PERCENT)):
            self.cutoff = False
        self.lights_on = not (self.cutoff or self.tripped)
        self.voltage_limited = False
        self.scale = 1.0
        self.limited = False
        if not self.lights_on:
            self.loaded_v = 0.0 if self.tripped else source
            self.scale = 0.0
            self.limited = bool(np.any(thr))
            self.budget_w = 0.0
            self.aux_w = dict.fromkeys(self.aux_w, 0.0)
            self.current_a = 0.0
            self.thruster_w = 0.0
            self.motor_load = np.zeros_like(thr, dtype=float)
            self.demand_w = 0.0
            self.lights_w = 0.0
            return np.zeros_like(thr)

        magnitude = np.abs(thr)
        peak = float(magnitude.max())
        full_w = p["thruster_full_w"]
        self.motor_load = magnitude ** 1.5
        requested = full_w * float(np.sum(self.motor_load))
        self.thruster_w = min(requested, max(0.0, budget - auxiliary))

        if requested:
            # All branch powers scale together. Find the largest feasible motor power
            # below the shared budget. Lower power raises bus voltage monotonically.
            def feasible(watts):
                voltage = loaded_voltage(source, resistance, auxiliary + watts)
                fraction = peak * (watts / requested) ** (2.0 / 3.0)
                branch_ok = full_w * fraction ** 1.5 <= voltage * p["branch_limit_a"]
                return fraction <= self._voltage_cap(voltage), branch_ok

            voltage_ok, current_ok = feasible(self.thruster_w)
            if not (voltage_ok and current_ok):
                low, high = 0.0, self.thruster_w
                for _ in range(36):
                    mid = (low + high) / 2
                    if all(feasible(mid)):
                        low = mid
                    else:
                        high = mid
                self.voltage_limited = not feasible(high)[0]
                self.thruster_w = low
            power_fraction = self.thruster_w / requested
            self.motor_load *= power_fraction
            self.scale = power_fraction ** (2.0 / 3.0)
        self.limited = self.scale < 1.0
        self.demand_w = auxiliary + self.thruster_w
        self.loaded_v = loaded_voltage(source, resistance, self.demand_w)
        self.current_a = self.demand_w / self.loaded_v
        return thr * self.scale

    def _budget(self, source: float, resistance: float, available: float | None) -> float:
        """Watts deliverable at the vehicle bus: topside current limit and conductor drop, capped by ``available``."""
        limit_a = self.values["total_limit_a"]
        if resistance > 0:
            # Stay on the stable branch of the source load line.
            stable = source / (2.0 * resistance)
            limit_a = stable if limit_a is None else min(limit_a, stable)
        budget = math.inf if limit_a is None else limit_a * (source - limit_a * resistance)
        if available is not None:
            budget = min(budget, available)
        self.budget_w = budget
        return budget

    def _voltage_cap(self, voltage: float) -> float:
        """Largest thruster fraction allowed at this bus voltage; a step at cutoff without a derate band."""
        cutoff = self.values["cutoff_v"]
        band = self.values["derate_v"] - cutoff
        if band <= 0:
            return 1.0 if voltage > cutoff else 0.0
        return min(1.0, max(0.0, (voltage - cutoff) / band))

    def voltage(self, sim) -> float | None:
        """Open-circuit pack estimate. Not the propeller-map input.

        The map reads ``bus_v`` after ``apply`` when a supply model has published
        the loaded voltage. This estimate is only ``state.power.voltage_v``.
        """
        if self.tether:
            return None
        low = self.values["voltage_empty"]
        high = self.values["voltage_full"]
        return low + (high - low) * max(0.0, min(1.0, sim.battery / 100.0))

    def state(self, sim) -> dict:
        available = self.available_w(sim)
        if available is not None and self.budget_w is not None:
            # What the vehicle can draw now, after conductor drop and the topside current limit.
            available = min(available, self.budget_w)
        voltage = self.voltage(sim)
        return {
            "type": self.type,
            "available_w": None if available is None else round(available),
            "demand_w": round(self.demand_w),
            "thruster_w": round(self.thruster_w),
            "lights_w": round(self.lights_w),
            "limited": self.limited,
            "scale": round(self.scale, 3),
            "tripped": self.tripped,
            "cutoff": self.cutoff,
            "lights_on": self.lights_on,
            "voltage_v": None if voltage is None else round(voltage, 2),
            "bus_v": None if self.loaded_v is None else round(self.loaded_v, 3),
            "current_a": round(self.current_a, 3),
            "aux_w": self.aux_w.copy(),
            "voltage_limited": self.voltage_limited,
            "soc": None if self.tether else round(sim.battery, 1),
        }
