"""Replay bundles retain the nested assets requested by the production crew loader."""
import base64
import importlib.util
import json
import re
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SIM = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('build_showcase', SIM / 'tools/build_showcase.py')
showcase = importlib.util.module_from_spec(spec)
with mock.patch.object(sys, 'path', [str(SIM / 'tools'), *sys.path]):
    spec.loader.exec_module(showcase)


def runtime_assets():
    """Follow the roster, distance-LOD naming and actual GLB image references."""
    roster = (SIM / 'viewer/crew/roster.js').read_text()
    models = re.findall(r"file: '([^']+\.glb)'", roster)
    required = set(models)
    for model in models:
        path = Path(model)
        required.add(path.with_stem(path.stem + '_lod2').as_posix())
        raw = (SIM / 'viewer/models' / path).read_bytes()
        length = struct.unpack_from('<I', raw, 12)[0]
        document = json.loads(raw[20:20 + length])
        for image in document.get('images', []):
            if image.get('uri') and not image['uri'].startswith('data:'):
                required.add((path.parent / image['uri']).as_posix())
    return required


class ShowcaseCrewAssetsTest(unittest.TestCase):
    def check_bundle(self, artifact):
        expected = runtime_assets()
        self.assertGreaterEqual(len(expected), 13, 'roster must include six near/far rigs and cloth texture')
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'viewer'
            output = Path(directory) / 'bundle'
            source.mkdir()
            (source / 'index.html').write_text('<html lang="zh-TW"><head></head><body></body></html>')
            # Tiny identifiable fixture bytes keep this a packaging test, without
            # copying all the boat/fish/vendor assets for every unit-test run.
            for name in showcase.MODELS:
                file = source / 'models' / name
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(name.encode())
            with mock.patch.object(showcase, 'VIEWER', source), \
                    mock.patch.object(showcase, 'copy_vendor'), \
                    mock.patch('builtins.print'):
                showcase.build(output, glb_json=artifact)
            for name in expected:
                target = output / 'models' / name
                if artifact and target.suffix == '.glb':
                    target = target.with_suffix('.glb.json')
                    self.assertTrue(target.is_file(), name)
                    payload = base64.b64decode(json.loads(target.read_text())['glb'])
                else:
                    self.assertTrue(target.is_file(), name)
                    payload = target.read_bytes()
                self.assertEqual(payload, name.encode(), name)

    def test_static_bundle_contains_every_crew_model_and_external_image(self):
        self.check_bundle(artifact=False)

    def test_json_artifact_preserves_nested_crew_paths_and_external_image(self):
        self.check_bundle(artifact=True)


if __name__ == '__main__':
    unittest.main()
