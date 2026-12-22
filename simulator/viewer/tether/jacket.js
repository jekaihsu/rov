// Measures of the real cable that the viewer draws. Kept in step with X1_TETHER_PARAMETERS in qysim/vehicles.py.

export const CABLE_RADIUS_M = 0.00475;      // half of `diameter`, the 9.5 mm jacket
export const CABLE_EI = 0.03;               // N m2, as `ei` there: provisional, not measured on this cable
export const CLAMP_BEND_M = 0.08;           // the clamp's sleeve spreads a bend over at least this length (assumed)
