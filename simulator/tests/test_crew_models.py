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
MAX_TRIANGLES = 25_000
MAX_TEXTURE_EDGE = 1024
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
            # Shared procedural normal maps are allowed; portraits and photographic skin maps are not.
            images = document.get('images', [])
            self.assertTrue(images, f'{name} needs the cloth wrinkle normal map')
            for image in images:
                self.assertNotIn('bufferView', image, f'{name} must share textures rather than embed them')
                uri = image.get('uri', '')
                self.assertEqual(uri, 'cloth-normal.png', f'{name}: unexpected texture source')
                data = (CREW / uri).read_bytes()
                self.assertEqual(data[:8], b'\x89PNG\r\n\x1a\n', uri)
                width, height = struct.unpack_from('>II', data, 16)
                self.assertLessEqual(max(width, height), MAX_TEXTURE_EDGE, uri)
                self.assertGreater(min(width, height), 1, uri)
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
            for primitive in (primitive for mesh in document['meshes'] for primitive in mesh['primitives']):
                kind = document['materials'][primitive['material']]['name']
                if kind in ('Shirt', 'Pants', 'Gloves', 'Vest'):
                    self.assertIn('TEXCOORD_0', primitive['attributes'], f'{name} {kind}: missing fabric UVs')
            for material in document['materials']:
                pbr = material.get('pbrMetallicRoughness', {})
                self.assertNotIn('baseColorTexture', pbr, material['name'])
                if material['name'] in ('Shirt', 'Pants', 'Vest'):
                    self.assertIn('normalTexture', material, f'{name} {material["name"]}: no wrinkles')
                    source = document['textures'][material['normalTexture']['index']]['source']
                    self.assertEqual(images[source]['uri'], 'cloth-normal.png')
                if material['name'] == 'Shirt':
                    shirts[name] = tuple(pbr['baseColorFactor'])
            nodes = {node.get('name') for node in document['nodes']}
            for bone in BONES:
                self.assertIn(bone, nodes, name)
            self.assertTrue(document.get('skins'), name)
        self.assertEqual(len(set(shirts.values())), len(EXPECTED))
        for name in PONYTAIL:
            self.assertGreater(triangles[name], triangles['lin_cen'], name)

    def test_distant_models_keep_a_real_skinned_silhouette_in_four_draws(self):
        for name in EXPECTED:
            path = CREW / f'{name}_lod2.glb'
            self.assertTrue(path.is_file(), name)
            self.assertLessEqual(path.stat().st_size, MAX_BYTES, name)
            document = read_glb(path)
            primitives = [primitive for mesh in document['meshes'] for primitive in mesh['primitives']]
            self.assertEqual(len(primitives), 1, f'{name}: distant crew must use one draw per person')
            self.assertEqual(len(document['materials']), 1, name)
            self.assertTrue(document.get('skins'), f'{name}: distant crew still needs the action rig')
            self.assertFalse(document.get('images'), f'{name}: distant crew adds no texture allocations')
            self.assertLessEqual(triangle_count(document), 1800, name)
            self.assertGreater(triangle_count(document), 500, f'{name}: must retain a human silhouette')
            for attribute in ('POSITION', 'NORMAL', 'COLOR_0', 'JOINTS_0', 'WEIGHTS_0'):
                self.assertIn(attribute, primitives[0]['attributes'], f'{name}: missing {attribute}')
            nodes = {node.get('name') for node in document['nodes']}
            for bone in BONES:
                self.assertIn(bone, nodes, name)


if __name__ == '__main__':
    unittest.main()
