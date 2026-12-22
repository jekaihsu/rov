"""Small motions that nobody asked for: wake shedding on the hull and motors that are not quite even.

A real vehicle never flies on rails. Two causes are modelled here, both as loads, so they reach the pilot only
through the mass, the damping and the control loops:

  hull     Behind a blunt body the wake sheds in cells of about its own height. The loads scale with rho U^2 A,
           their pace with the Strouhal frequency St U / L, and the wake left behind catches up after a stop.
  motors   Each one has its own strength, a thrust that flickers with the water it breathes, a delay between
           demand and drive, and a slowest speed below which it stops.

The engine installs one instance per vehicle. A bare ``Vehicle`` has none and stays deterministic to the bit.
All randomness comes from a generator of its own, seeded by the scenario seed and the vehicle id, so no other
random stream shifts. Coefficients and their sources: ``motion_fits.WOBBLE``; docs/reference/real-flight.md.
"""
from __future__ import annotations

import math
import zlib

import numpy as np

from .motion_fits import UNSTEADY_FITS

BLOCK = 128                 # ticks of noise drawn at once
STREAM = 0x3A7E             # keeps this generator apart from the sensor, silt and turbulence streams


class Unsteadiness:
    def __init__(self, vehicle, seed, vehicle_id, dt):
        fit = UNSTEADY_FITS[vehicle.model_id]
        self.fit = fit
        self.motors = len(vehicle.thrusters)
        self.rng = np.random.default_rng([int(seed or 0), STREAM, zlib.crc32(str(vehicle_id).encode())])
        area = fit.frontal_area
        self._load = 0.5 * np.concatenate((np.array(fit.force) * area, np.array(fit.moment) * area * fit.length))
        self._sway = np.zeros(6, complex)
        self.wake_speed = 0.0
        # The same vehicle pulls to the same side on every dive, whatever the site.
        built = np.random.default_rng([STREAM, zlib.crc32(str(vehicle_id).encode())])
        self.strength = 1.0 + fit.mismatch * built.standard_normal(self.motors).clip(-2.0, 2.0)
        self._flicker = self.rng.standard_normal(self.motors)
        self._flicker_keep = math.exp(-dt / fit.flicker_s)
        self._flicker_kick = fit.flicker * math.sqrt(1.0 - self._flicker_keep ** 2)
        self._flicker *= fit.flicker
        self._pending = np.zeros((max(1, round(fit.delay_s / dt)), self.motors))
        self._slot = 0
        self._row = BLOCK
        self._eddies = self._unevenness = None

    def _next_row(self):
        """Index of this tick's row in the noise drawn for the current block."""
        if self._row == BLOCK:
            draws = self.rng.standard_normal((BLOCK, 12 + self.motors))
            self._eddies = draws[:, :6] + 1j * draws[:, 6:12]
            self._unevenness = self._flicker_kick * draws[:, 12:]
            self._row = 0
        row = self._row
        self._row += 1
        return row

    def received(self, command):
        """The command the motor drivers get now, ``delay_s`` after the controller sent it."""
        now = self._pending[self._slot].copy()
        self._pending[self._slot] = command
        self._slot = (self._slot + 1) % len(self._pending)
        return now

    def turned(self, command):
        """The command the propellers follow: none below their slowest speed."""
        return np.where(np.abs(command) < self.fit.stall, 0.0, command)

    def step(self, dt, speed, density):
        """Advance one tick at relative water ``speed``. Returns (hull wrench in N and N m, thrust factors)."""
        row = self._next_row()
        self._flicker = self._flicker_keep * self._flicker + self._unevenness[row]
        reach = self.fit.wake_lengths * self.fit.length
        if speed >= self.wake_speed:
            self.wake_speed += (speed - self.wake_speed) * -math.expm1(-speed * dt / reach)
        else:
            # Grid-turbulence decay, u' ~ 1/t: the wake washes over the hull for a while after a stop.
            self.wake_speed = max(speed, self.wake_speed / (1.0 + self.wake_speed * dt / reach))
        phase = 2.0 * math.pi * self.fit.strouhal * self.wake_speed * dt / self.fit.length
        keep = math.exp(-self.fit.breadth * phase)
        kick = math.sqrt(1.0 - keep * keep)
        turn = keep * complex(math.cos(phase), math.sin(phase))
        self._sway = turn * self._sway + kick * self._eddies[row]
        wrench = self._load * (density * self.wake_speed ** 2) * self._sway.real
        return wrench, self.strength * (1.0 + self._flicker)
