"""Minimal glTF 2.0 binary writer for cad/pack_detailed_models.py (static nodes, WebP textures, extras)."""
from __future__ import annotations

import json
import struct
from pathlib import Path

import numpy as np

FLOAT = 5126
UNSIGNED_INT = 5125


class GlbWriter:
    """Collects buffers, then writes one file. Meshes hold a single indexed primitive."""

    def __init__(self, generator: str):
        self.blob = bytearray()
        self.doc = {'asset': {'version': '2.0', 'generator': generator}, 'scene': 0, 'scenes': [{'nodes': []}],
                    'nodes': [], 'meshes': [], 'materials': [], 'textures': [], 'images': [], 'samplers': [
                        {'magFilter': 9729, 'minFilter': 9987, 'wrapS': 33071, 'wrapT': 33071}],
                    'accessors': [], 'bufferViews': [], 'extensionsUsed': []}

    def view(self, data: bytes) -> int:
        while len(self.blob) % 4:
            self.blob.append(0)
        self.doc['bufferViews'].append({'buffer': 0, 'byteOffset': len(self.blob), 'byteLength': len(data)})
        self.blob += data
        return len(self.doc['bufferViews']) - 1

    def accessor(self, array: np.ndarray, kind: str, component: int) -> int:
        entry = {'bufferView': self.view(array.tobytes()), 'componentType': component, 'count': len(array),
                 'type': kind}
        if kind == 'VEC3':
            entry['min'] = array.min(0).tolist()
            entry['max'] = array.max(0).tolist()
        self.doc['accessors'].append(entry)
        return len(self.doc['accessors']) - 1

    def texture(self, path: Path, name: str) -> int:
        """Add an image file and return its texture index."""
        kind = {'.webp': 'image/webp', '.png': 'image/png', '.jpg': 'image/jpeg'}[path.suffix]
        self.doc['images'].append({'name': name, 'mimeType': kind, 'bufferView': self.view(path.read_bytes())})
        source = len(self.doc['images']) - 1
        texture = {'sampler': 0, 'name': name}
        if kind == 'image/webp':
            texture['extensions'] = {'EXT_texture_webp': {'source': source}}
            for key in ('extensionsUsed', 'extensionsRequired'):
                names = self.doc.setdefault(key, [])
                if 'EXT_texture_webp' not in names:
                    names.append('EXT_texture_webp')
        else:
            texture['source'] = source
        self.doc['textures'].append(texture)
        return len(self.doc['textures']) - 1

    def atlas_material(self, name: str, sheets: dict) -> int:
        """Opaque PBR material from baked base colour, normal and occlusion-roughness-metalness files."""
        orm = self.texture(sheets['orm'], name + '_orm')
        base = self.texture(sheets['base'], name + '_base')
        return self.material({
            'name': name,
            'pbrMetallicRoughness': {'baseColorTexture': {'index': base}, 'metallicRoughnessTexture': {'index': orm}},
            'normalTexture': {'index': self.texture(sheets['normal'], name + '_normal')},
            'occlusionTexture': {'index': orm},
        })

    def material(self, definition: dict) -> int:
        self.doc['materials'].append(definition)
        return len(self.doc['materials']) - 1

    def mesh(self, name: str, material: int, points, normals, faces, uv=None, colour=None) -> int:
        attributes = {'POSITION': self.accessor(np.asarray(points, '<f4'), 'VEC3', FLOAT),
                      'NORMAL': self.accessor(np.asarray(normals, '<f4'), 'VEC3', FLOAT)}
        if uv is not None:
            attributes['TEXCOORD_0'] = self.accessor(np.asarray(uv, '<f4'), 'VEC2', FLOAT)
        if colour is not None:
            attributes['COLOR_0'] = self.accessor(np.asarray(colour, '<f4'), 'VEC3', FLOAT)
        indices = self.accessor(np.asarray(faces, '<u4').reshape(-1), 'SCALAR', UNSIGNED_INT)
        primitive = {'attributes': attributes, 'indices': indices, 'material': material}
        self.doc['meshes'].append({'name': name, 'primitives': [primitive]})
        return len(self.doc['meshes']) - 1

    def node(self, name: str, parent: int | None = None, **fields) -> int:
        self.doc['nodes'].append({'name': name, **fields})
        index = len(self.doc['nodes']) - 1
        if parent is None:
            self.doc['scenes'][0]['nodes'].append(index)
        else:
            self.doc['nodes'][parent].setdefault('children', []).append(index)
        return index

    def anchors(self, places: dict, rest: list, height: float = 0) -> None:
        """Empty nodes at the physics reference points, ``height`` above the file's origin. ``rest``: the boxes a cable
        over the hull lies on, [half width, top, aft end, fore end] from the outlet (viewer/tether/hull_lift.js)."""
        for name, (x, y, z) in places.items():
            extras = {'extras': {'cable_rest': rest}} if name == 'tether_outlet' else {}
            self.node(name, translation=[x, round(y + height, 6), z], **extras)

    def write(self, path: Path) -> None:
        doc = {key: value for key, value in self.doc.items() if value or key == 'scene'}
        while len(self.blob) % 4:
            self.blob.append(0)
        doc['buffers'] = [{'byteLength': len(self.blob)}]
        text = json.dumps(doc, separators=(',', ':')).encode()
        text += b' ' * (-len(text) % 4)
        total = 12 + 8 + len(text) + 8 + len(self.blob)
        path.write_bytes(struct.pack('<4sII', b'glTF', 2, total) + struct.pack('<I4s', len(text), b'JSON') + text
                         + struct.pack('<I4s', len(self.blob), b'BIN\0') + bytes(self.blob))


def plain_webp_sources(path: Path) -> None:
    """Point textures straight at their WebP image, as the other models here do. Every target browser decodes WebP."""
    data = path.read_bytes()
    length = struct.unpack_from('<I', data, 12)[0]
    doc = json.loads(data[20:20 + length])
    for texture in doc.get('textures', []):
        webp = texture.pop('extensions', {}).get('EXT_texture_webp')
        if webp:
            texture['source'] = webp['source']
    if 'extensionsRequired' in doc:
        doc['extensionsRequired'] = [name for name in doc['extensionsRequired'] if name != 'EXT_texture_webp']
    text = json.dumps(doc, separators=(',', ':'), ensure_ascii=False).encode()
    text += b' ' * (-len(text) % 4)
    rest = data[20 + length:]
    path.write_bytes(struct.pack('<4sII', b'glTF', 2, 20 + len(text) + len(rest))
                     + struct.pack('<I4s', len(text), b'JSON') + text + rest)
