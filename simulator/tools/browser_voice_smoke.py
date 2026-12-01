"""Prove dry stand-in clips: playback, caption sync, skip, language switch, live radio controls.

Generates beeps from the line inventory, imports them with EBU R128 normalisation, and plays them
through ?voicelab=1. The takes are not speech and are deleted afterwards.
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

from _browser import http_base, launch, timeout, ws_base
from _menu import open_settings_tab

SIMULATOR = Path(__file__).resolve().parents[1]
REPO = SIMULATOR.parent
LAB = SIMULATOR / 'viewer' / 'audio' / 'voice' / 'lab'
VOICE = SIMULATOR / 'tools' / 'voice'
IDS = 'P1-001,P1-019'
LINE = 'P1-019'


def run_tool(script, *args):
    result = subprocess.run(
        [sys.executable, str(VOICE / script), *args],
        cwd=REPO, capture_output=True, text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f'{script} failed\n{result.stdout}\n{result.stderr}')
    return result.stdout


def prepare():
    if LAB.exists():
        shutil.rmtree(LAB)
    inbox = LAB.parent / '_lab_inbox'
    if inbox.exists():
        shutil.rmtree(inbox)
    run_tool('fake_voice.py', '--ids', IDS, '-o', str(inbox))
    run_tool(
        'import_audio.py', '--inbox', str(inbox), '-o', str(LAB),
        '--ids', IDS, '--format', 'wav', '--session',
    )
    shutil.rmtree(inbox)
    session = json.loads((LAB / 'session.json').read_text(encoding='utf-8'))
    by_id = {line['id']: line for line in session['lines']}
    if set(by_id) != set(IDS.split(',')):
        raise RuntimeError(f'session ids {sorted(by_id)}')
    return by_id[LINE]


def lab_state(page):
    return page.evaluate('''() => ({
      ready: document.readyState,
      lab: document.querySelector('#voiceLab')?.dataset?.phase || null,
      reason: document.querySelector('#voiceLab')?.dataset?.reason || '',
      voice: typeof window.__voiceLab
    })''')


def run():
    expected = prepare()
    zh = expected['durations']['zh-TW']
    en = expected['durations']['en']
    if abs(zh - en) < 0.15:
        raise RuntimeError(f'language durations are too close: {zh} {en}')
    errors = []
    console = []
    with sync_playwright() as playwright:
        browser = launch(playwright, headless=True)
        page = browser.new_page(viewport={'width': 1280, 'height': 720})
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.on('console', lambda message: console.append(f'{message.type}: {message.text}'))
        page.goto(f'{http_base(8092)}/?nointro&voicelab=1&lang=zh-Hant&ws={ws_base(8792)}')
        try:
            page.wait_for_function(
                "() => window.__voiceLab && document.querySelector('#voiceLab')?.dataset.phase === 'idle'",
                timeout=timeout(90000),
            )
        except Exception as error:
            state = lab_state(page)
            detail = f'{error} state={state} errors={errors} console={console[-12:]}'
            raise RuntimeError(detail) from error
        page.evaluate("(id) => window.__voiceLab.select(id)", LINE)
        page.click('#voiceLabPlay')
        page.wait_for_function(
            "() => document.querySelector('#voiceLab').dataset.phase === 'playing'",
            timeout=timeout(15000),
        )
        playing = page.evaluate('() => window.__voiceLab.debug()')
        assert playing['text'] == expected['texts']['zh-TW'], playing
        assert playing['lang'] == 'zh-TW', playing
        assert abs(playing['duration'] - zh) < 0.2, playing
        page.wait_for_function(
            "() => document.querySelector('#voiceLab').dataset.phase === 'idle'",
            timeout=timeout(20000),
        )
        done = page.evaluate('() => window.__voiceLab.debug()')
        assert done['text'] == '', done
        assert done['elapsed'] is not None and abs(done['elapsed'] - done['duration']) < 0.8, done

        page.click('#voiceLabPlay')
        page.wait_for_function(
            "() => document.querySelector('#voiceLab').dataset.phase === 'playing'",
            timeout=timeout(15000),
        )
        page.click('#voiceLabSkip')
        page.wait_for_function(
            "() => document.querySelector('#voiceLab').dataset.phase === 'skipped'",
            timeout=timeout(5000),
        )
        skipped = page.evaluate('() => window.__voiceLab.debug()')
        assert skipped['text'] == '', skipped
        assert skipped['reason'] == 'stopped', skipped
        assert skipped['elapsed'] is not None and skipped['elapsed'] < skipped['duration'] - 0.3, skipped

        page.click('[data-lang="en"]')
        page.wait_for_function(
            "() => document.querySelector('#voiceLab').dataset.phase === 'playing'"
            " && document.querySelector('#voiceLab').dataset.lang === 'en'",
            timeout=timeout(15000),
        )
        english = page.evaluate('() => window.__voiceLab.debug()')
        assert english['text'] == expected['texts']['en'], english
        assert abs(english['duration'] - en) < 0.2, english
        assert abs(english['duration'] - zh) > 0.1, english
        page.click('#voiceLabSkip')

        open_settings_tab(page, 'audio')
        page.wait_for_selector('input[aria-label="頻寬限制"]')
        page.wait_for_selector('select[aria-label="無線電場景"]')
        page.evaluate('''() => {
          const bandwidth = document.querySelector('input[aria-label="頻寬限制"]');
          bandwidth.value = '1';
          bandwidth.dispatchEvent(new Event('input', {bubbles: true}));
        }''')
        narrow = page.evaluate("import('./audio/voice.js').then(m => m.installVoice().debug())")
        assert narrow['radio']['lowpass'] < 2500, narrow['radio']
        assert narrow['radio']['highpass'] > 400, narrow['radio']
        page.evaluate('''() => {
          const scene = document.querySelector('select[aria-label="無線電場景"]');
          scene.value = 'deck';
          scene.dispatchEvent(new Event('change', {bubbles: true}));
        }''')
        deck = page.evaluate("import('./audio/voice.js').then(m => m.installVoice().debug())")
        assert deck['radio']['lowpass'] > 5000, deck['radio']
        assert deck['radio']['clicks'] is True, deck['radio']
        page.evaluate('''() => {
          const scene = document.querySelector('select[aria-label="無線電場景"]');
          scene.value = 'dry';
          scene.dispatchEvent(new Event('change', {bubbles: true}));
        }''')
        dry = page.evaluate("import('./audio/voice.js').then(m => m.installVoice().debug())")
        assert dry['radio']['clicks'] is False, dry['radio']
        assert dry['radio']['lowpass'] > 10000, dry['radio']
        assert not errors, errors
        browser.close()
    print(
        f'Voice smoke passed: sync {done["elapsed"]:.2f}s vs {done["duration"]:.2f}s, '
        f'skip {skipped["elapsed"]:.2f}s, en {english["duration"]:.2f}s vs zh {zh:.2f}s'
    )


if __name__ == '__main__':
    try:
        run()
    finally:
        if LAB.exists():
            shutil.rmtree(LAB, ignore_errors=True)
