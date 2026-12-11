"""Pair main's and this branch's spawn frames into one contact sheet per scene (docs/design/scene-density/).

  ROV_LOOKS_TAG=before ROV_LOOKS_OUT=DIR ... python tools/browser_spawn_looks.py   # against main
  ROV_LOOKS_TAG=after  ROV_LOOKS_OUT=DIR ... python tools/browser_spawn_looks.py   # against this branch
  python tools/scene_density_sheets.py DIR

Each sheet is main on the left and this branch on the right, each frame 1200 x 675 from the 1600 x 900 capture,
labelled, saved as JPEG at the highest quality that stays under 300 KB.
"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw

SCENES = ('open_water', 'wreck_survey', 'coral_reef', 'seagrass_meadow', 'jacket_inspection', 'monopile_current')
OUT = Path(__file__).resolve().parents[2] / 'docs/design/scene-density'
FRAME = (1200, 675)
LIMIT = 300 * 1024


def labelled(path, text):
    image = Image.open(path).convert('RGB').resize(FRAME, Image.LANCZOS)
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 150, 34), fill=(12, 20, 26))
    draw.text((12, 10), text, fill=(235, 238, 240))
    return image


def save_under_limit(image, path):
    for quality in range(88, 40, -4):
        image.save(path, 'JPEG', quality=quality, optimize=True, progressive=True)
        if path.stat().st_size <= LIMIT:
            return quality
    raise RuntimeError(f'{path} stays above {LIMIT} bytes')


def main():
    source = Path(sys.argv[1])
    OUT.mkdir(parents=True, exist_ok=True)
    for key in SCENES:
        before = source / f'{key}-before.jpg'
        after = source / f'{key}-after.jpg'
        if not (before.exists() and after.exists()):
            print('missing', key)
            continue
        sheet = Image.new('RGB', (FRAME[0] * 2 + 8, FRAME[1]), (12, 20, 26))
        sheet.paste(labelled(before, 'main'), (0, 0))
        sheet.paste(labelled(after, 'T1 branch'), (FRAME[0] + 8, 0))
        target = OUT / f'{key}.jpg'
        quality = save_under_limit(sheet, target)
        print(key, target.stat().st_size, 'quality', quality)


if __name__ == '__main__':
    main()
