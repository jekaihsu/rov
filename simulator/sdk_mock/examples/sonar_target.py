"""Subscribe as an observer and locate the echo cluster around the strongest first return inside the sonar range."""
import argparse
import json
import time

from websockets.sync.client import connect

from _common import print_result

# Neighbouring beams whose slant ranges differ by less than this belong to the same target.
CLUSTER_STEP_M = 0.5


def beam_bearing(frame, beam):
    """Bearing of one beam in degrees, negative to port."""
    return frame["fov_deg"] * (beam / (frame["beams"] - 1) - 0.5)


def echo_cluster(frame, seed):
    """Return the first and last beam of the contiguous echo around the seed beam."""
    distances = frame["distance_m"]
    first = seed
    while first > 0 and 0 < distances[first - 1] < frame["range_m"] and \
            abs(distances[first - 1] - distances[first]) < CLUSTER_STEP_M:
        first -= 1
    last = seed
    while last < frame["beams"] - 1 and 0 < distances[last + 1] < frame["range_m"] and \
            abs(distances[last + 1] - distances[last]) < CLUSTER_STEP_M:
        last += 1
    return first, last


def strongest(frame):
    """Locate the target holding the strongest return.

    The strongest single beam lands wherever the face is most perpendicular to the beam (an edge of an
    oblique face) and moves between scans with the receiver noise, so the target is reported at the
    centre of its contiguous echo instead: the beam extent does not depend on the noise.
    """
    distances = frame["distance_m"]
    hits = [i for i, d in enumerate(distances) if 0 < d < frame["range_m"] and frame["intensity"][i] > 0]
    if not hits:
        return None
    peak = max(hits, key=frame["intensity"].__getitem__)
    first, last = echo_cluster(frame, peak)
    centre = (first + last) // 2
    return {"bearing_deg": (beam_bearing(frame, first) + beam_bearing(frame, last)) / 2,
            "range_m": distances[centre], "intensity": frame["intensity"][peak],
            "width_deg": beam_bearing(frame, last) - beam_bearing(frame, first)}


def search(url, timeout):
    with connect(url, max_size=None) as ws:
        ws.send(json.dumps({"type": "operation", "action": "sonar_subscribe", "enabled": True}))
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            packet = json.loads(ws.recv(timeout=max(0, deadline - time.monotonic())))
            if packet.get("type") == "error":
                raise RuntimeError(packet)
            if packet.get("sonar"):
                return strongest(packet["sonar"])
    raise TimeoutError("No sonar frame received")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="ws://127.0.0.1:8765")
    args = parser.parse_args()
    print_result({"target": search(args.url, 30)})
