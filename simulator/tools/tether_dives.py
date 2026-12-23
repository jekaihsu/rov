"""What the cable does to the vehicle in a whole dive, for one version of the simulator.

    python tools/tether_dives.py idle aquaculture_pen harbor_inspection
    python tools/tether_dives.py sticks open_water --solver <simulator folder of another checkout>

idle     nobody touches the sticks; the second half of 20 s
sticks   40 s of the same stick inputs: ahead, back into the slack, sideways, turning

One line per scene: mean and largest pull on the vehicle, and the largest change from one tick (10 ms) to the next.
The whole simulator runs, so two checkouts differ in everything they contain, not only in the cable. Results and
what they mean: docs/reference/tether-improvement.md. The cable alone: tether_scenes.py.
"""
import argparse
import sys
from pathlib import Path

import numpy as np

IDLE_S = 20.0
STICKS_S = 40.0
CENTRE = 1500
# channel: (from s, to s, stick)
PROGRAMME = {"right_ud": ((8.0, 14.0, 1750), (16.0, 22.0, 1250)), "right_wave": ((24.0, 28.0, 1700),),
             "left_lr": ((30.0, 36.0, 1650),)}


def sticks_at(now):
    """Stick positions of the programme at a time in s."""
    return {channel: next((stick for start, end, stick in moves if start < now < end), CENTRE)
            for channel, moves in PROGRAMME.items()}


def dive(simulator, scene, seconds, seed, programme=None):
    """Pull of the cable on the vehicle, one row (north, east, down in N) per tick. Sticks stay locked without a
    programme."""
    sim = simulator(scene, seed=seed, model_id="x1")
    if programme is not None:
        sim.rc_physical.rc_lock = 0
    pulls = []
    while sim.t < seconds:
        if programme is not None:
            for channel, stick in programme(sim.t).items():
                setattr(sim.rc_physical, channel, stick)
        sim.step()
        pulls.append(np.array(sim.tether.force_on_rov, float))
    return np.array(pulls)


def summary(pulls):
    """(mean pull, largest pull, largest change in one tick), N."""
    size = np.linalg.norm(pulls, axis=1)
    return size.mean(), size.max(), np.linalg.norm(np.diff(pulls, axis=0), axis=1).max()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=("idle", "sticks"))
    parser.add_argument("scenes", nargs="+")
    parser.add_argument("--solver", default=str(Path(__file__).resolve().parents[1]))
    args = parser.parse_args()
    sys.path.insert(0, args.solver)
    from qysim.engine import Simulator
    for scene in args.scenes:
        if args.action == "idle":
            pulls = dive(Simulator, scene, IDLE_S, seed=42)
            pulls = pulls[len(pulls) // 2:]
        else:
            pulls = dive(Simulator, scene, STICKS_S, seed=5, programme=sticks_at)
        mean, most, jump = summary(pulls)
        print(f"{scene:20s} pull mean {mean:7.3f} N  max {most:7.2f} N  largest change per tick {jump:8.4f} N",
              flush=True)


if __name__ == "__main__":
    main()
