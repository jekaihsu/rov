"""Build the numeric table from paired runs. Always compare with the saved image as well."""
import csv
import json
from statistics import median

import numpy as np
from PIL import Image


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + '\n', encoding='utf-8')


def read_rgb(path):
    with Image.open(path) as image:
        return np.array(image.convert('RGB'), dtype=np.int16)


def difference(left, right, path):
    if left.shape != right.shape:
        raise ValueError(f'Image sizes differ at {path.name}: {left.shape} vs {right.shape}')
    delta = np.abs(right - left)
    peak = delta.max(axis=2)
    Image.fromarray(np.minimum(delta * 8, 255).astype('uint8')).save(path)
    return {'pixels': int(np.count_nonzero(peak)), 'percent': round(100 * np.count_nonzero(peak) / peak.size, 5),
            'max': int(peak.max()), 'mae': round(float(delta.mean()), 5)}


def visual_change(row, strict=False):
    # Keep raw pixel counts even when two software rasterizations differ only by tiny rounding noise.
    for label in ('diff', 'pair'):
        if strict and row[label + '_pixels']:
            return True
        if row[label + '_max'] > 8 or row[label + '_percent'] > 0.01:
            return True
    return False


def summarize(runs):
    if len(runs) < 3 or not all(runs):
        raise ValueError('Need at least three non-empty measurement rounds per version')
    return {key: median(median(frame[key] for frame in run) for run in runs) for key in ('ms', 'calls', 'triangles')}


def compare(site, pair, output, baseline):
    name = site + '.png'
    before, after = [read_rgb(output / side / name) for side in ('before', 'after')]
    golden = read_rgb(baseline / name)
    result = {'site': site}
    for label, left, right in [('diff', golden, after), ('pair', before, after), ('drift', golden, before)]:
        stats = difference(left, right, output / label / name)
        result.update({f'{label}_{key}': value for key, value in stats.items()})
    old, new = [summarize(row['runs']) for row in pair]
    for key in old:
        result[key + '_before'] = round(old[key], 3)
        result[key + '_after'] = round(new[key], 3)
        result[key + '_delta'] = round(new[key] - old[key], 3)
    result['ms_delta_percent'] = round(100 * (new['ms'] / old['ms'] - 1), 2)
    for side, row in zip(('before', 'after'), pair):
        result['errors_' + side] = len(row['errors'])
    return result


def write_table(path, rows):
    with path.open('w', encoding='utf-8', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
