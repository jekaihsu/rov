"""Run from each version's simulator directory so imports and resources belong to that version."""
import json
import sys
import tempfile
from pathlib import Path


def main():
    sys.path.insert(0, str(Path.cwd()))
    from qysim.engine import Simulator
    from qysim.server import _json_default

    dest = Path(sys.argv[1])
    settings = json.load(sys.stdin)
    for site in settings['sites']:
        sim = Simulator(site, seed=settings['seed'])
        for _ in range(settings['ticks']):
            sim.step(0.01)
        frame = sim.viewer_state()
        for entry in frame.get('log', []):
            entry.pop('stamp', None)
        clip = {'key': site, 'title': site, 'world': sim.world_description(),
                'frames': [frame], 'script': []}
        data = json.dumps({'format': 1, 'hz': 100, 'clips': [clip]}, default=_json_default, allow_nan=False)
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=dest, delete=False) as temp:
            temp.write(data)
        Path(temp.name).replace(dest / f'{site}.json')


if __name__ == '__main__':
    main()
