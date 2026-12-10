"""Before/after review sheets for the Steam store images (docs/design/store-x1).

Reads the earlier images from a git revision and the regenerated ones from the working tree, so the comparison
can be rebuilt after `generate.sh` without keeping the old binaries around.

  python simulator/tools/store_shots/compare.py --before 6b7efcf4
"""
import argparse
import io
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from art import ASSETS, FONT, INK, ORANGE, ROOT, WHITE

OUT = ROOT / 'docs/design/store-x1'
# Earlier shot id -> shot that now fills the same store slot.
SLOTS = [
    ('01-jacket', '01-jacket'),
    ('02-tether', '02-tether'),
    ('03-piles', '03-piles'),
    ('04-wreck', '04-wreck'),
    ('05-pen', '05-pen'),
    ('06-deck', '06-deck'),
    ('07-menu', '07-menu'),
    ('08-guide', '08-tear'),
    ('09-results', '09-results'),
    ('10-gamepad', '10-gamepad'),
    ('11-reef', '11-reef'),
    ('12-stick', '12-stick'),
]
CAPSULES = ['main', 'header', 'small', 'vertical', 'library-capsule', 'page-background', 'library-hero']


def earlier(revision, path):
    """Open an image as committed at the given revision."""
    relative = path.relative_to(ROOT).as_posix()
    blob = subprocess.run(['git', 'show', f'{revision}:{relative}'], cwd=ROOT, capture_output=True, check=True)
    return Image.open(io.BytesIO(blob.stdout)).convert('RGB')


def fitted(img, size):
    return img.resize(size, Image.Resampling.LANCZOS)


def heading(pen, revision, width, pad):
    face = ImageFont.truetype(FONT, 20)
    pen.text((pad, 6), f'before ({revision})', fill=WHITE, font=face)
    pen.text((2 * pad + width, 6), 'after (working tree)', fill=WHITE, font=face)
    return face


def shot_sheet(revision):
    width, height, pad, label = 640, 360, 12, 34
    sheet = Image.new('RGB', (pad + 2 * (width + pad), label + len(SLOTS) * (height + label + pad)), INK)
    pen = ImageDraw.Draw(sheet)
    face = heading(pen, revision, width, pad)
    for row, (before, after) in enumerate(SLOTS):
        top = label + row * (height + label + pad)
        title = before if before == after else f'{before}  ->  {after}'
        pen.text((pad, top + 4), title, fill=ORANGE, font=face)
        old = earlier(revision, ASSETS / 'shots' / f'{before}.jpg')
        new = Image.open(ASSETS / 'shots' / f'{after}.jpg').convert('RGB')
        sheet.paste(fitted(old, (width, height)), (pad, top + label))
        sheet.paste(fitted(new, (width, height)), (2 * pad + width, top + label))
    sheet.save(OUT / 'shots-before-after.jpg', quality=84, optimize=True)


def capsule_sheet(revision):
    width, pad, label = 760, 12, 34
    rows = []
    for name in CAPSULES:
        old = earlier(revision, ASSETS / 'capsules' / f'{name}.jpg')
        new = Image.open(ASSETS / 'capsules' / f'{name}.jpg').convert('RGB')
        scale = min(width / old.width, 420 / old.height)
        size = (round(old.width * scale), round(old.height * scale))
        rows.append((name, fitted(old, size), fitted(new, size)))
    total = label + sum(label + old.height + pad for _, old, _ in rows)
    sheet = Image.new('RGB', (pad + 2 * (width + pad), total), INK)
    pen = ImageDraw.Draw(sheet)
    face = heading(pen, revision, width, pad)
    top = label
    for name, old, new in rows:
        pen.text((pad, top + 4), name, fill=ORANGE, font=face)
        sheet.paste(old, (pad, top + label))
        sheet.paste(new, (2 * pad + width, top + label))
        top += label + old.height + pad
    sheet.save(OUT / 'capsules-before-after.jpg', quality=86, optimize=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--before', required=True, help='git revision holding the earlier store images')
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    shot_sheet(args.before)
    capsule_sheet(args.before)
    for path in sorted(OUT.glob('*.jpg')):
        print(path.name, path.stat().st_size)


if __name__ == '__main__':
    main()
