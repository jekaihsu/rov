"""Optional presentation weather for a scenario (world.scenario.weather; simulator/PROTOCOL.md).

Weather only changes what the viewer draws: sky, sea surface, natural light under water. Current, tether and
vehicle physics stay with the scenario's own parameters. Only story scenarios carry weather in their own
data (harbor_shallows.py, chapter1.py, chapter2 variants in scenarios.py, wind_watch.py, cold_open.py,
cable_repair.py);
training and free dive use the viewer's default clear morning unless the free-dive card sends a choice with
the optional ``weather`` member of the ``scenario`` command (``parse_weather``).

Every number here is a presentation assumption, not measured site data.
"""
from __future__ import annotations

import math

TIMES_OF_DAY = ("dawn", "morning", "day", "dusk", "night")
FIELDS = ("time_of_day", "cloud_cover", "sea_state", "rain")


def story_weather(time_of_day: str, cloud_cover: float, sea_state: int, rain: float = 0.0) -> dict:
    """A validated weather dict for scenario data."""
    return parse_weather({"time_of_day": time_of_day, "cloud_cover": cloud_cover,
                          "sea_state": sea_state, "rain": rain})


def _unit(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"weather.{name} must be a number from 0 to 1")
    if not 0 <= value <= 1:
        raise ValueError(f"weather.{name} must be a number from 0 to 1")
    return float(value)


def parse_weather(value) -> dict:
    """Validate an optional weather object. Members may be omitted; unknown members are rejected."""
    if not isinstance(value, dict):
        raise ValueError("weather must be an object")
    unknown = sorted(set(value) - set(FIELDS))
    if unknown:
        raise ValueError(f"unknown weather member {unknown[0]!r}")
    out = {}
    if "time_of_day" in value:
        if value["time_of_day"] not in TIMES_OF_DAY:
            raise ValueError("weather.time_of_day must be one of " + ", ".join(TIMES_OF_DAY))
        out["time_of_day"] = value["time_of_day"]
    if "cloud_cover" in value:
        out["cloud_cover"] = _unit(value["cloud_cover"], "cloud_cover")
    if "sea_state" in value:
        state = value["sea_state"]
        if isinstance(state, bool) or not isinstance(state, int) or not 0 <= state <= 9:
            raise ValueError("weather.sea_state must be an integer from 0 to 9")
        out["sea_state"] = state
    if "rain" in value:
        out["rain"] = _unit(value["rain"], "rain")
    return out
