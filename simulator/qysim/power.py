"""Vehicle power: supply resistance, protected thruster allocation and vehicle electrical loads.

Tether-powered vehicles (X1) have no battery. A topside source with a current limit feeds the vehicle
through the paid-out conductor loop (V = E - IR). Accessories (camera, recording, gimbal, sensors,
remaining electronics, lamps) are served first; thrusters share what is left. Every limit (shared
budget, topside current, per-thruster branch current, converter low-voltage derate) scales all thruster
commands by one non-negative factor, so the commanded thrust direction is preserved. A power trip
(ground fault / insulation monitor, instructor injection) removes all power until it is reset.

Battery vehicles keep a state of charge, now integrated from the total supply current, with a loaded
low-voltage cutoff and restart hysteresis.

X1's total subsea power and its supply voltage range come from the maker's data sheet (claims, not
measurements). Everything else is a provisional engineering assumption, labelled with its source: motor
input power, conductor resistance and protection thresholds are unpublished; see
``docs/reference/x1-measurement-checklist.md`` (PF section).
"""
from __future__ import annotations

import math

import numpy as np

ASSUMED_THRUST_PER_WATT = 0.115    # N/W at full thrust for small electric thrusters (assumption)
LIGHT_LEVELS = (0.0, 0.55, 1.0)    # right_switch 0/1/2, same fractions as the viewer's lamps
BATTERY_RESTART_PERCENT = 2.0      # cutoff hysteresis (assumption)

_ASSUMPTION = "暫定工程假設；非實測"
_SHEET = "官方規格書（2026-03-17），廠商宣稱、非實測"
POWER_PROFILES = {
    "x1": {
        "type": {"value": "tether", "source": "real-rov-research.md: X1 由纜線供電、無電池"},
        "available_w": {"value": 1800.0, "source": _SHEET + "：水下端最大總功率 1.8 kW，燈與電子負載含在內"},
        "thruster_full_w": {"value": 750.0, "source": _ASSUMPTION + "：由官方前進 30 kgf 與 1.8 kW 反推，縱向推進器"
                                                      "滿推力 148 N 約 750 W（關燈時剛好用完）。同尺寸公開推進器"
                                                      "（114.5 mm 槳、16.1 kgf、1044 W）換算約 950 W，故屬偏樂觀的上限"},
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
# X1: the sheet gives 700-800 V DC into the vehicle, at most 1.8 kW there and at most 2.2 kW topside.
# The source sits at the middle of that range. The topside current limit is what 2.2 kW leaves after an
# assumed 85 % conversion, and it still delivers the full 1.8 kW through 350 m of the assumed conductor.
# Converter dropout and derating stay at the assumed 50 % and 60 % of the nominal source.
#
# Battery vehicles have no command derate band and no separate pack current limit. The published
# propeller map is the place where bus voltage changes thrust, and it stays on its nominal sheet
# (``bus_v`` is left None, see PowerSystem.__init__); a command derate here would invent a second,
# unpublished voltage effect. Only the loaded low-voltage cutoff remains.
TETHER_SUPPLY = {      # nominal source volts, topside current limit in amperes
    "x1": (750.0, 2.48),
    "falcon": (400.0, 11.0),
}
SUPPLY_SOURCES = {
    "source_v": _SHEET + "：水下端輸入 700–800 V DC，取中值",
    "total_limit_a": _ASSUMPTION + "：岸端最大 2.2 kW（官方）× 假設轉換效率 0.85 ÷ 750 V",
}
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
        source_v, topside_limit_a = TETHER_SUPPLY[model]
        derate_v = 0.6 * source_v
        estimates = {
            "cutoff_v": 0.5 * source_v,
            "derate_v": derate_v,
            "restart_margin_v": 10.0,
            # A full single thruster is deliverable down to the start of the derate band.
            "branch_limit_a": math.ceil(10.0 * full_w / derate_v) / 10.0,
            "total_limit_a": topside_limit_a,
            "camera_w": 12.0,
            "sensors_w": 10.0,
            "source_v": source_v,
            "loop_ohm_m": 0.018,
        }
    estimates.update(record_w=2.0, gimbal_w=2.0)
    for key, value in estimates.items():
        source = SUPPLY_SOURCES.get(key) if model == "x1" else None
        profile[key] = {"value": value, "source": source or _ASSUMPTION + "；見 x1-measurement-checklist.md PF"}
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

    @staticmethod
    def _branch_size(sim):
        """Rated input of each motor over ``thruster_full_w``, or None when all motors are alike.

        Bollard input power goes with T^1.5 / D, so a half-size thruster draws less than half.
        """
        fit = getattr(getattr(sim, "vehicle", None), "fit", None)
        if fit is None or fit.rating is None:
            return None
        return np.array(fit.rating) ** 1.5 / np.array(fit.bore)

    @staticmethod
    def _motor_reach(sim, thr):
        """The demand each motor driver passes on: a thruster that is weaker astern runs out there."""
        limit = getattr(getattr(sim, "vehicle", None), "deliverable", None)
        return thr if limit is None else limit(thr)

    @staticmethod
    def _motor_load(sim, thr):
        """Input power of each motor over its own rating at the commanded force.

        A propeller that is weaker astern turns at rated speed and draws rated power to give its reduced
        thrust: published bollard sheets list one current for both directions at full throttle.
        """
        magnitude = np.abs(thr)
        reach = getattr(getattr(sim, "vehicle", None), "reach", None)
        if reach is not None:
            magnitude = magnitude / np.where(thr < 0.0, -reach[0], reach[1])
        return magnitude ** 1.5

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
        thr = self._motor_reach(sim, thr)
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
        self.motor_load = self._motor_load(sim, thr)
        size = self._branch_size(sim)
        input_load = self.motor_load if size is None else self.motor_load * size
        branch_peak = peak if size is None else float(input_load.max()) ** (2.0 / 3.0)
        requested = full_w * float(np.sum(input_load))
        self.thruster_w = min(requested, max(0.0, budget - auxiliary))

        if requested:
            # All branch powers scale together. Find the largest feasible motor power
            # below the shared budget. Lower power raises bus voltage monotonically.
            def feasible(watts):
                voltage = loaded_voltage(source, resistance, auxiliary + watts)
                share = (watts / requested) ** (2.0 / 3.0)
                branch_ok = full_w * (branch_peak * share) ** 1.5 <= voltage * p["branch_limit_a"]
                return peak * share <= self._voltage_cap(voltage), branch_ok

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
