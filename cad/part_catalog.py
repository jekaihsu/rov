"""Tag editable Blender assemblies and export an offline parts list without loading meshes into the game.

blender -b -t 2 --factory-startup --python-exit-code 1 -P cad/part_catalog.py
IDs are local to their source file. A copied part must receive a new ID before a catalogue can be published.
"""
import csv
import math
import sys
from pathlib import Path

import bpy

CAD = Path(__file__).resolve().parent
OUT = CAD.parent / 'simulator/output/blender'
SOURCES = ['cable_ship', 'inspection_tools', 'coastal_fish', 'wind_service', 'crew_zhou_kai',
           'observation_rov', 'compact_rov']
FIELDS = ['part_id', 'assembly', 'function', 'connected_to', 'material']


def tag_parts(objects, prefix):
    """Identify local transforms and functions. Exclude studio, lighting, camera and water from the part count."""
    for obj in objects:
        if obj.type not in ('MESH', 'EMPTY', 'CURVE', 'ARMATURE'):
            continue
        group = obj.users_collection[0].name
        if group.startswith(('Studio (', '06  Review')) or obj.name == 'Water datum':
            continue
        if 'part_id' not in obj:
            obj['part_id'] = prefix + '.' + obj.name.replace(' ', '_')
        if 'assembly' not in obj:
            obj['assembly'] = obj.get('species', group)
        if 'function' not in obj:
            obj['function'] = obj.get('component', obj.get('part', obj.name))
        if 'material' not in obj:
            obj['material'] = ' / '.join(m.name for m in obj.material_slots) or 'assembly'
        if 'pivot_m' not in obj:
            obj['pivot_m'] = tuple(obj.location)
    for obj in objects:
        if 'part_id' in obj:
            obj['connected_to'] = obj.parent['part_id'] if obj.parent else ''


def inventory(source):
    bpy.ops.wm.open_mainfile(filepath=str(source))
    if bpy.context.scene.unit_settings.scale_length != 1:
        raise ValueError(f'{source.name} uses non-metric scale')
    parts = [obj for obj in bpy.context.scene.objects if 'part_id' in obj]
    ids = {obj['part_id'] for obj in parts}
    if not ids or len(ids) != len(parts):
        raise ValueError(f'No parts or duplicate identifiers in {source.name}')
    for obj in sorted(parts, key=lambda o: o['part_id']):
        values = [obj[field] for field in FIELDS]
        pivot = obj['pivot_m']
        if len(pivot) != 3 or not all(math.isfinite(value) for value in pivot):
            raise ValueError(f'{obj.name} has an invalid local pivot')
        if obj['connected_to'] != (obj.parent['part_id'] if obj.parent else ''):
            raise ValueError(f'Parent mismatch on {obj.name}')
        if not all((obj['part_id'], obj['assembly'], obj['function'], obj['material'])):
            raise ValueError(f'Missing metadata on {obj.name}')
        layer = obj.get('source', '') if source.stem == 'wind_service' else ''
        yield [source.name, obj.name, obj.type, *values, *[round(v, 7) for v in pivot], layer]
    print(f'{source.name}: {len(parts)} uniquely identified objects')


def main():
    if not bpy.app.background:
        raise RuntimeError('Open a background session to protect the working file.')
    paths = [Path(name).resolve() for name in sys.argv[sys.argv.index('--') + 1:]] if '--' in sys.argv else []
    rows = []
    for source in paths or [CAD / (name + '.blend') for name in SOURCES]:
        rows.extend(inventory(source))
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / 'parts.csv').open('w', newline='', encoding='utf-8-sig') as file:
        writer = csv.writer(file)
        writer.writerow(['file', 'object', 'type', *FIELDS, 'pivot_x_m', 'pivot_y_m', 'pivot_z_m', 'wind_layer'])
        writer.writerows(rows)
    print(len(rows), 'entries in', OUT / 'parts.csv')


if __name__ == '__main__':
    main()
