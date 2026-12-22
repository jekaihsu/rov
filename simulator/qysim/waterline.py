"""The hull at the waterline: which part is under water, and what the dry part takes with it.

A submerged vehicle has a fixed displacement and centre of buoyancy, and nothing here acts on it. Near the
surface the hull is split into upright cells in two layers. The upper layer is the buoyant one: the split is
chosen so that all cells together give the displaced volume and the centre of buoyancy of the submerged vehicle.
A cell that rises out of the water loses its share of buoyancy, drag and added mass. So the vehicle floats with
only its reserve buoyancy showing, bobs and rolls with the waves, and has to be pushed under.

The cell boxes come from ``motion_fits.WATERLINE``. Entry slam, water carried on deck and trapped inside the
frame are not modelled. Reference: docs/reference/real-flight.md.
"""
from __future__ import annotations

import numpy as np

from .motion_fits import WATERLINE_FITS

COLUMNS = (3, 2)            # cells along and across the hull


class Waterline:
    def __init__(self, vehicle):
        fit = WATERLINE_FITS[vehicle.model_id]
        rows, files = COLUMNS
        forward = ((np.arange(rows) + 0.5) / rows - 0.5) * fit.length
        across = ((np.arange(files) + 0.5) / files - 0.5) * fit.beam
        split = fit.top + fit.buoyant
        middle = (0.5 * (fit.top + split), 0.5 * (split + fit.bottom))
        # Lever rule: the two layers balance at the centre of buoyancy, ``gm`` above the origin.
        upper = (middle[1] + vehicle.p.gm) / (middle[1] - middle[0])
        thickness = (fit.buoyant, fit.bottom - split)
        height = fit.bottom - fit.top
        cells = rows * files
        self.cells = np.array([(x, y, z) for z in middle for x in forward for y in across])
        self.volume = np.repeat((upper / cells, (1.0 - upper) / cells), cells)
        self.bulk = np.repeat((thickness[0] / height / cells, thickness[1] / height / cells), cells)
        self.half = 0.5 * np.array([(fit.length / rows, fit.beam / files, t) for t in np.repeat(thickness, cells)])
        # Deeper than this, no attitude brings a corner of the hull to a flat surface.
        self.clear_depth = float(np.linalg.norm([fit.length / 2, fit.beam / 2, max(-fit.top, fit.bottom)]))
        self.surface = None         # down coordinate of the water surface above each cell; None: flat at zero

    def places(self, position, rotation):
        """World positions of the cell centres."""
        return position + self.cells @ rotation.T

    def exposed(self, position, rotation):
        """Dry fraction of every cell, or None when the whole hull is under water."""
        if self.surface is None and position[2] >= self.clear_depth:
            return None
        depth = position[2] + self.cells @ rotation[2]
        if self.surface is not None:
            depth = depth - self.surface
        reach = self.half @ np.abs(rotation[2])
        dry = 0.5 - 0.5 * depth / reach
        if dry.max() <= 0.0:
            return None
        return dry.clip(0.0, 1.0)

    def lost(self, dry, up_body, weight):
        """(force, moment, wet share of the displacement, wet share of the hull) for dry fractions ``dry``.

        ``weight`` is the buoyancy of the submerged vehicle in N, ``up_body`` the world up direction.
        """
        gone = self.volume * dry
        total = float(gone.sum())
        lever = gone @ self.cells
        force = up_body * (-weight * total)
        moment = np.array([lever[1] * up_body[2] - lever[2] * up_body[1],
                           lever[2] * up_body[0] - lever[0] * up_body[2],
                           lever[0] * up_body[1] - lever[1] * up_body[0]]) * -weight
        return force, moment, 1.0 - total, 1.0 - float(self.bulk @ dry)
