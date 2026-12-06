"""Daylight deck portraits, full-cycle skin checks and a four-LOD0 scene budget.

Uses the production boat, daylight, crew loader, shared maps and animation/IK in
crew_portrait.html. Old GLBs can be supplied with --before-dir for same-camera
comparisons. Normal runs never replace the reviewed baseline.

    python tools/run_browser_checks.py browser_crew_portraits
"""
import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

from _browser import http_base, launch, timeout

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'docs' / 'design' / 'crew-y7'
PEOPLE = ('lin_cen', 'zhou_kai', 'fang_qing', 'ma_li', 'yeh_li', 'weng_ci')
ACTIONS = ('idle', 'cable', 'screen', 'point', 'radio', 'grab')
WORK = dict(zip(PEOPLE, ('radio', 'cable', 'grab', 'screen', 'point', 'radio')))
VIEW = {'width': 1600, 'height': 900}
PROBE = (Path(__file__).parent / 'perf_probe.js').read_text(encoding='utf-8')


def save(page, target):
    page.screenshot(path=str(target), type='jpeg', quality=90)
    with Image.open(target) as image:
        assert image.size == (1600, 900), target


def validate(info, who, action):
    label = f'{who}/{action}'
    assert info['triangles'] <= 25000, (label, info['triangles'])
    assert info['textured'] >= 4, (label, 'cloth normal maps missing')
    assert info['textureEdge'] <= 1024, (label, info['textureEdge'])
    assert info['invalid'] == 0, (label, 'non-finite skinned vertices')
    assert info['vestArmWeights'] == 0, (label, 'vest still follows an arm')
    assert info['maxVestStretch'] < 1.65, (label, 'vest tear', info['maxVestStretch'])
    assert info['maxY'] - info['minY'] < 2.05, (label, 'deformed body bounds')
    assert abs(info['minY'] - info['deck']) < 0.006, (label, 'feet leave deck')
    if action == 'idle':
        for hand in info['hands']:
            assert hand[1] < 1.05 and abs(hand[0]) < 0.45, (label, 'standby becomes T-pose', hand)
    if action == 'screen':
        contact = info['screenContact']
        assert info['seatContact']['insideSeat'] == 0, (label, 'trousers intersect stool seat')
        assert info['seatContact']['triangleIntersections'] == 0, (label, 'trousers cross seat surface')
        assert info['seatContact']['lowest'][0][1] >= 0.475, (label, 'pelvis passes below stool top')
        assert info['seatContact']['supportGap'] <= 0.01, (label, 'pelvis hovers above stool')
        assert contact['contactVertices'] > 0, (label, 'hands do not reach keyboard')
        assert contact['keyboardTop'] < contact['lowestGlove'], (label, 'fingers penetrate keyboard')


def comparisons():
    sheet = Image.new('RGB', (1600, 6 * 260 + 40), '#192025')
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype('DejaVuSans.ttf', 20)
        pair_font = ImageFont.truetype('DejaVuSans.ttf', 24)
    except OSError:
        font = pair_font = ImageFont.load_default()
    draw.text((12, 9), 'OLD / REVISED — identical deck, camera, daylight and action', fill='white', font=font)
    for row, who in enumerate(PEOPLE):
        for column, shot in enumerate(('full', 'work')):
            before = OUT / 'before' / f'{who}-{shot}.jpg'
            after = OUT / f'{who}-{shot}.jpg'
            if not before.is_file():
                raise AssertionError(f'missing same-angle baseline: {before}')
            pair = Image.new('RGB', (3200, 940), '#192025')
            pair.paste(Image.open(before), (0, 40))
            pair.paste(Image.open(after), (1600, 40))
            label = ImageDraw.Draw(pair)
            label.text((20, 6), f'{who} / {shot} — old PR #166', fill='white', font=pair_font)
            label.text((1620, 6), 'revised', fill='white', font=pair_font)
            pair.save(OUT / f'{who}-{shot}-comparison.jpg', quality=88, optimize=True)
            sheet.paste(pair.resize((800, 235)), (column * 800, 40 + row * 260))
            draw.text((column * 800 + 12, 275 + row * 260), f'{who} / {shot}', fill='white', font=font)
    sheet.save(OUT / 'contact-sheet.jpg', quality=90, optimize=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--before-dir', type=Path, help='directory containing the previous six GLBs')
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    destination = OUT / 'before' if args.before_dir else OUT
    destination.mkdir(exist_ok=True)
    results = {}
    with sync_playwright() as playwright:
        browser = launch(playwright)
        page = browser.new_page(viewport=VIEW)
        page.add_init_script(PROBE)
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        if args.before_dir:
            def old_model(route):
                path = args.before_dir / route.request.url.rsplit('/', 1)[-1]
                route.fulfill(path=path, content_type='model/gltf-binary')
            page.route('**/models/crew/*.glb', old_model)
            # Old meshes lack UVs; preserve their old shared worker materials exactly.
            def old_maps(route):
                source = (ROOT / 'simulator/viewer/crew/stage.js').read_text(encoding='utf-8')
                source = source.replace('applyClothNormal(lib, await clothNormal(base));', '')
                route.fulfill(body=source, content_type='text/javascript')
            page.route('**/crew/stage.js', old_maps)
        for who in PEOPLE:
            page.goto(f'{http_base()}/crew_portrait.html?id={who}&shot=full&sky=clear&quality=medium')
            page.wait_for_function('window.__crewReady || window.__crewError', timeout=timeout(90000))
            error = page.evaluate('window.__crewError || ""')
            if error:
                raise RuntimeError(f'{who}: {error}')
            assert not errors, errors
            if not args.before_dir:
                info = page.evaluate('window.__crewReady')
                floor = page.evaluate('window.__crewFloor()')
                for foot in floor:
                    assert foot and abs(info['minY'] - foot[0]['y']) < 0.006, (who, 'sole misses deck mesh', foot)
                clip = page.evaluate('window.__crewClipRepeat()')
                assert clip[0] == clip[1], (who, 'static animation track lost on repeated mixer update')
                for hands in clip:
                    assert all(hand[1] < 1.1 for hand in hands), (who, 'raw Idle clip returns to T-pose', hands)
            for shot, action in (('full', 'idle'), ('work', WORK[who])):
                info = page.evaluate('a => window.__crewFrame(a, 0.85)', action)
                if not args.before_dir:
                    validate(info, who, action)
                save(page, destination / f'{who}-{shot}.jpg')
            if args.before_dir:
                continue
            samples = page.evaluate('''actions => actions.flatMap(action =>
              Array.from({length: 9}, (_, i) => ({action, time: i * Math.PI / (4 * 3.1),
                ...window.__crewFrame(action, i * Math.PI / (4 * 3.1), false)})))''', ACTIONS)
            for sample in samples:
                validate(sample, who, sample['action'])
            first = page.evaluate("() => window.__crewFrame('idle', 0.85, false)")
            repeated = page.evaluate("() => window.__crewFrame('idle', 0.85, false)")
            assert first['hands'] == repeated['hands'], (who, 'held clip pose changes without time')
            results[who] = samples
            maximum = max(sample['maxVestStretch'] for sample in samples)
            print(f'{who}: {info["triangles"]} triangles, {info["textureEdge"]}px, '
                  f'54 action frames; maximum vest edge stretch {maximum:.3f}x; PASS', flush=True)
        if not args.before_dir:
            four = page.evaluate('() => window.__crewFour()')
            assert four['people'] == 4 and four['skinnedMeshes'] >= 12, four
            profile = four['profile']
            budget = json.loads((Path(__file__).parent / 'perf_budgets.json').read_text())[
                'scenes']['dive:open_water:medium:third']
            for key in ('draws', 'triangles', 'textureMB'):
                assert profile[key] <= budget[key], (key, profile[key], budget[key])
            print('four full rigs + production deck:', json.dumps(four), 'PASS', flush=True)
            save(page, OUT / 'four-crew-deck.jpg')
            results['four'] = four
            page.evaluate('() => window.__crewLaunch()')
            launch_frames = []
            for time in (0, 0.5, 0.85, 1.2, 2.2, 3.2, 4.2, 6.9):
                cast = page.evaluate('time => window.__crewLaunchFrame(time)', time)
                assert len(cast) == 4, cast
                for member in cast:
                    assert member['invalid'] == 0, member
                    assert member['vestArmWeights'] == 0, member
                    assert member['maxVestStretch'] < 1.65, member
                launch_frames.extend(cast)
                if time in (0.85, 2.2, 4.2):
                    save(page, OUT / f'launch-{time}.jpg')
            results['launch'] = launch_frames
            print('production DeployIntro: 4 real rigs x 8 launch times; skin checks PASS', flush=True)
        browser.close()
    if not args.before_dir:
        comparisons()
        (OUT / 'validation.json').write_text(json.dumps(results, indent=2) + '\n', encoding='utf-8')
    print('browser_crew_portraits PASS', flush=True)


if __name__ == '__main__':
    main()
