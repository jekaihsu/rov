"""Prove dry stand-in clips: playback, caption sync, skip, language switch, live radio controls.

Generates beeps from the line inventory, imports them with EBU R128 normalisation, and plays them
through ?voicelab=1. The takes are not speech and are deleted afterwards.

Caption sync is judged on the audio clock: the clip position when the caption cleared and the
AudioContext time between the clip starting and the caption clearing. Wall-clock time is not used,
so a loaded machine cannot make the check pass or fail by itself. The menu uses the static stage
(?safe=1) so software WebGL behind the lab does not hold the main thread and delay the caption. The news broadcast line plays
with the broadcast colour, not the radio chain.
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
IDS = 'P1-001,P1-019,K1-N01'
LINE = 'P1-019'
BROADCAST = 'K1-N01'
# Audio-clock tolerances. The clip must be at its end when the caption clears.
END_POSITION_S = 0.05
SYNC_S = 0.8
SKIP_MARGIN_S = 0.3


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
    return by_id


def lab_state(page):
    return page.evaluate('''() => ({
      ready: document.readyState,
      lab: document.querySelector('#voiceLab')?.dataset?.phase || null,
      reason: document.querySelector('#voiceLab')?.dataset?.reason || '',
      voice: typeof window.__voiceLab
    })''')


SKIP_WHEN_PLAYING = '''async () => {
  const lab = document.querySelector('#voiceLab');
  const deadline = performance.now() + 15000;
  const voice = await import('./audio/voice.js');
  function heard() {
    const position = voice.installVoice().clock().position;
    return lab.dataset.phase === 'playing' && lab.dataset.colour && position !== null && position >= 0.5;
  }
  while (!heard()) {
    if (performance.now() > deadline) return {timeout: true, phase: lab.dataset.phase};
    await new Promise(function wait(resolve) { setTimeout(resolve, 10); });
  }
  const live = await voice.installVoice().debug();
  const shown = window.__voiceLab.debug();
  document.querySelector('#voiceLabSkip').click();
  return {live, lab: shown};
}'''


def run():
    lines = prepare()
    expected = lines[LINE]
    broadcast_line = lines[BROADCAST]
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
        page.goto(f'{http_base(8092)}/?nointro&safe=1&voicelab=1&lang=zh-Hant&ws={ws_base(8792)}')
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
        assert done['reason'] == 'ended', done
        assert done['colour'] == 'radio', done
        assert done['position'] is not None and done['position'] >= done['duration'] - END_POSITION_S, done
        assert done['elapsed'] is not None and abs(done['elapsed'] - done['duration']) < SYNC_S, done

        page.evaluate("(id) => window.__voiceLab.select(id)", BROADCAST)
        page.click('#voiceLabPlay')
        news = page.evaluate(SKIP_WHEN_PLAYING)
        assert not news.get('timeout'), news
        assert news['lab']['id'] == BROADCAST, news
        assert news['lab']['text'] == broadcast_line['texts']['zh-TW'], news
        assert news['lab']['colour'] == 'broadcast', news
        assert news['live']['colour'] == 'broadcast', news
        assert news['live']['radio']['clicks'] is False, news['live']['radio']
        assert news['live']['radio']['noise'] == 0, news['live']['radio']
        assert news['live']['radio']['lowpass'] > 7000, news['live']['radio']
        assert news['live']['radio']['highpass'] < 150, news['live']['radio']
        page.wait_for_function(
            "() => document.querySelector('#voiceLab').dataset.phase === 'skipped'",
            timeout=timeout(5000),
        )
        skipped = page.evaluate('() => window.__voiceLab.debug()')
        assert skipped['text'] == '', skipped
        assert skipped['reason'] == 'stopped', skipped
        assert skipped['position'] is not None, skipped
        assert skipped['position'] < skipped['duration'] - SKIP_MARGIN_S, skipped
        assert skipped['elapsed'] is not None and skipped['elapsed'] < skipped['duration'] - SKIP_MARGIN_S, skipped
        after_news = page.evaluate("import('./audio/voice.js').then(m => m.installVoice().debug())")
        assert after_news['colour'] == 'radio', after_news

        page.evaluate("(id) => window.__voiceLab.select(id)", LINE)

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
        f'Voice smoke passed: audio-clock sync {done["elapsed"]:.3f}s, clip end {done["position"]:.3f}s '
        f'of {done["duration"]:.3f}s; news skipped at {skipped["position"]:.2f}s of {skipped["duration"]:.2f}s '
        f'(broadcast colour); en {english["duration"]:.2f}s vs zh {zh:.2f}s'
    )


if __name__ == '__main__':
    try:
        run()
    finally:
        if LAB.exists():
            shutil.rmtree(LAB, ignore_errors=True)
