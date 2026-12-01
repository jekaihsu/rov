"""Deck character GLBs: one CC0-derived file per person, inside the LOD0 budget, no photo textures."""
import json
import struct
import unittest
from pathlib import Path

VIEWER = Path(__file__).resolve().parents[1] / 'viewer'
CREW = VIEWER / 'models' / 'crew'
EXPECTED = ('lin_cen', 'zhou_kai', 'fang_qing', 'ma_li', 'yeh_li', 'weng_ci')
PONYTAIL = {'fang_qing', 'yeh_li', 'weng_ci'}
MATERIALS = (
    'Skin', 'Eyes', 'Hair', 'Shirt', 'Pants', 'Boots', 'Gloves', 'Tape',
    'Helmet', 'HatBand', 'Vest', 'VestTape',
)
# File names keep the Quaternius dots. GLTFLoader strips them (Foot.L -> FootL) to match humanoid.js.
BONES = ('Head', 'UpperArm.L', 'UpperArm.R', 'Foot.L', 'Foot.R', 'Body')
MAX_TRIANGLES = 15_000
MAX_BYTES = 2 * 1024 * 1024


def read_glb(path):
    data = path.read_bytes()
    magic, version, total = struct.unpack_from('<4sII', data, 0)
    if magic != b'glTF' or version != 2 or total != len(data):
        raise AssertionError(f'{path.name} is not a glTF 2 GLB')
    length, chunk_type = struct.unpack_from('<I4s', data, 12)
    if chunk_type != b'JSON':
        raise AssertionError(f'{path.name} JSON chunk missing')
    return json.loads(data[20:20 + length])


def triangle_count(document):
    total = 0
    for mesh in document.get('meshes', []):
        for primitive in mesh.get('primitives', []):
            if primitive.get('mode', 4) != 4:
                continue
            index = primitive.get('indices')
            if index is None:
                continue
            total += document['accessors'][index]['count'] // 3
    return total


class CrewModelTest(unittest.TestCase):
    def test_each_character_is_a_small_original_dressed_rig(self):
        credits = (VIEWER / 'models' / 'CREDITS.md').read_text(encoding='utf-8')
        self.assertIn('crew/*.glb', credits)
        self.assertIn('no photographs', credits.lower())
        shirts = {}
        triangles = {}
        for name in EXPECTED:
            path = CREW / f'{name}.glb'
            self.assertTrue(path.is_file(), name)
            self.assertLessEqual(path.stat().st_size, MAX_BYTES, name)
            document = read_glb(path)
            self.assertFalse(document.get('images'), f'{name} must not embed a texture')
            self.assertFalse(document.get('textures'), f'{name} must not reference a texture')
            extras = document['scenes'][0]['extras']
            self.assertEqual(extras['character'], name)
            counted = triangle_count(document)
            self.assertEqual(counted, extras['lod0Triangles'], name)
            self.assertLessEqual(counted, MAX_TRIANGLES, name)
            self.assertGreater(counted, 1000, name)
            triangles[name] = counted
            names = {item['name'] for item in document['materials']}
            for material in MATERIALS:
                self.assertIn(material, names, name)
            for material in document['materials']:
                pbr = material.get('pbrMetallicRoughness', {})
                self.assertNotIn('baseColorTexture', pbr, material['name'])
                if material['name'] == 'Shirt':
                    shirts[name] = tuple(pbr['baseColorFactor'])
            nodes = {node.get('name') for node in document['nodes']}
            for bone in BONES:
                self.assertIn(bone, nodes, name)
            self.assertTrue(document.get('skins'), name)
        self.assertEqual(len(set(shirts.values())), len(EXPECTED))
        for name in PONYTAIL:
            self.assertGreater(triangles[name], triangles['lin_cen'], name)


if __name__ == '__main__':
    unittest.main()
