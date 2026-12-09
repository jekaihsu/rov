"""Fly the three season-end watches using touch sticks and the onboard shutter, including both endings."""
import argparse
import time
from pathlib import Path

from playwright.sync_api import sync_playwright
from _browser import http_base, launch, skip_render, timeout, ws_base
from browser_cold_open_smoke import contact_sheet


def capture(page, path):
    # Draw a single frame. The compositor retains it while the touch input heartbeat keeps running.
    page.evaluate("""() => new Promise(resolve => requestAnimationFrame(() => {
      const {renderer, scene, camera} = window.__viewer;
      renderer.render(scene,camera);
      resolve();
    }))""")
    page.screenshot(path=str(path), type='jpeg', quality=82)


OUT = Path(__file__).resolve().parents[2] / 'docs/design/chapter3-u1'
# Shoot a beat only once the host's campaign node and the stage agree. Settle on the server
# clock, and take a beat that is about to end as soon as they agree, so a wall-clock pause
# cannot pair the previous node with the next caption.
SERVER_SNAPSHOT = '''() => {
  const state = window.__viewer?.S || {};
  const campaign = state.campaign || {};
  const beat = campaign.node?.id || '';
  const shown = document.querySelector('#windWatch')?.dataset.beat || '';
  const since = campaign.beat_since ?? state.t ?? 0;
  const age = (state.t || 0) - since;
  const limit = campaign.node?.limit || 0;
  return {
    beat, shown, age, limit, remain: limit - age, status: campaign.status || '',
    broken: !!state.tether?.broken, tension: state.tether?.tension_rov || 0,
    completed: !!state.mission?.targets?.[0]?.completed, t: state.t || 0,
    locked: !!state.locked, p: state.pos || null,
  };
}'''
SERVER_READY = '''() => {
  const state = window.__viewer?.S;
  const campaign = state?.campaign;
  if (!campaign) return false;
  if (campaign.status === 'completed') return true;
  const beat = campaign.node?.id || '';
  const shown = document.querySelector('#windWatch')?.dataset.beat || '';
  if (!beat || beat !== shown || beat === window.windCapturedBeat) return false;
  const age = state.t - (campaign.beat_since ?? state.t);
  const limit = campaign.node?.limit || 0;
  const remain = limit - age;
  return remain < 1 || limit <= 2 || age >= 0.25;
}'''
LICENCE_READY = '''() => {
  const beat = window.__viewer?.S?.campaign?.node?.id;
  return beat === 'licence' && !!document.querySelector('.brand-licence[data-grade="grade1"]');
}'''
END_READY = '''() => {
  const beat = window.__viewer?.S?.campaign?.node?.id;
  const title = document.querySelector('.brand-card-title');
  return beat === 'end' && !!title && title.textContent === '完';
}'''
ROUTES = {
    'wind_set': 'window transitMark station logged',
    'wind_shadow': 'veil standby edge evidence',
    'wind_return': 'slack anode north catch reverse clear sign licence end film',
}
# Drive the viewer's touch channels. Positions, camera evidence, hooks and failure all come back from the host.
FLY = """async hard => {
  const {axisChannel} = await import('/input/bindings.js');
  const v = window.__viewer, s = v.S, beat = s.campaign.node?.id;
  const clip = (x, limit) => Math.min(limit, Math.max(-limit, x));
  const axes = {surge:0, sway:0, heave:0, yaw:0};
  const target = s.mission.targets?.[0];
  if (target && ['station','edge','anode','north','reverse'].includes(beat)) {
    if (s.locked) v.rc.rc_lock = s.input_latched ? 1 : 0;
    v.rc.keep_depth = 1;
    const transit = beat === 'north' || (beat === 'reverse' && hard);
    let [n,e,d] = transit ? s.mission.targets[1].point : target.point;
    if (beat === 'reverse' && !hard && (window.pastAnode || Math.hypot(n-s.pos[0],e-s.pos[1]) < 1.8)) {
      window.pastAnode = true;
      [n,e] = [-12,-9];
    }
    const heading = s.euler[2] * Math.PI / 180;
    const dn = n-s.pos[0];
    // Accumulate a small cross-current trim from observed station error.
    if (beat === 'station' && !s.locked && Math.hypot(dn,e-s.pos[1]) < 3) {
      const dt = clip(s.t - (window.trimTime ?? s.t),.3);
      window.eastTrim = clip((window.eastTrim || 0) + (e-s.pos[1])*dt*.16,1.4);
    }
    window.trimTime = s.t;
    const de = e-s.pos[1] + (beat === 'station' ? window.eastTrim || 0 : 0);
    const [fn,fe] = target.face_point;
    const want = transit ? Math.atan2(de,dn) : beat === 'reverse' ? 0 : Math.atan2(fe-s.pos[1],fn-s.pos[0]);
    axes.yaw = clip(Math.atan2(Math.sin(want-heading), Math.cos(want-heading))*.85,.7);
    axes.heave = clip((s.pos[2]-d)*.55,.4);
    axes.surge = clip((Math.cos(heading)*dn + Math.sin(heading)*de)*.36,.55);
    axes.sway = clip((-Math.sin(heading)*dn + Math.cos(heading)*de)*.36,.55);
    if (beat === 'north') {
      axes.surge = clip(axes.surge,.30);
      axes.sway = clip(axes.sway,.30);
    }
    if (hard && beat === 'reverse') axes.surge=1;
    if (window.framedBeat === beat && target.ready && !target.completed && performance.now() > (window.lastShot || 0)+1500) {
      window.lastShot = performance.now();
      v.takePhoto();
    }
  }
  for (const [axis,value] of Object.entries(axes)) {
    const {channel,sign} = axisChannel(axis,s.operation_mode);
    v.touch[channel] = s.locked ? 0 : sign*value;
  }
  return {beat, status:s.campaign.status, p:s.pos, target:target?.point, ready:target?.ready,
          broken:s.tether.broken, tension:s.tether.tension_rov, completed:target?.completed, t:s.t, locked:s.locked};
}"""


def fly(browser, chapter, hard=False):
    page = browser.new_page(viewport={'width': 1600, 'height': 900})
    print('launch', chapter, 'hard pull' if hard else 'survey', flush=True)
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.add_init_script("""window.__skipRender=true; localStorage.setItem('rov.campaign.v1',JSON.stringify({
      completed:['prologue','harbor','hull','harbor_signoff','wind_set','wind_shadow']}))""")
    page.goto(f'{http_base()}/?play=1&mission=campaign&chapter={chapter}&scenario={chapter}&nointro'
              f'&room=wind{time.time_ns()}&quality=performance&ws={ws_base()}', wait_until='commit')
    page.wait_for_function('document.querySelector("#windWatch")', polling=50, timeout=timeout(90000))
    skip_render(page)
    folder = OUT / chapter
    folder.mkdir(parents=True, exist_ok=True)
    controller = '''hard => {
      const drive = DRIVE_FUNCTION;
      async function tick() { window.windFlightState = await drive(hard); }
      setInterval(tick, 100);
      return tick();
    }'''
    page.evaluate(controller.replace('DRIVE_FUNCTION', FLY), hard)
    frames = []
    expected = ROUTES[chapter].split()
    if hard:
        expected = expected[:5] + ['parted', 'end', 'film']
    seen = []
    next_sample = 0
    deadline = time.monotonic() + timeout(240000) / 1000
    while time.monotonic() < deadline:
        remaining = deadline - time.monotonic()
        page.wait_for_function(SERVER_READY, timeout=max(1000, int(remaining * 1000)))
        state = page.evaluate(SERVER_SNAPSHOT)
        if state['t'] > next_sample:
            print('pilot', state, flush=True)
            next_sample = state['t'] + 10
        beat = state['beat']
        agreed = bool(beat) and state['shown'] == beat and beat not in seen
        if not agreed:
            if state['status'] == 'completed':
                break
            page.wait_for_timeout(50)
            continue
        seen.append(beat)
        print(chapter, state, flush=True)
        assert seen == expected[:len(seen)], seen
        if beat == 'licence':
            page.wait_for_function(LICENCE_READY, timeout=timeout(8000))
            assert page.locator('.brand-licence[data-grade="grade1"]').count()
        if beat == 'end':
            page.wait_for_function(END_READY, timeout=timeout(8000))
            assert page.locator('.brand-card-title').last.inner_text() == '完'
        confirmed = page.evaluate(SERVER_SNAPSHOT)
        assert confirmed['shown'] == beat and confirmed['beat'] == beat, confirmed
        assert page.locator('#windWatch').get_attribute('data-beat') == beat
        page.evaluate('name => { window.windCapturedBeat = name; }', beat)
        suffix = '-pull' if hard else ''
        path = folder / f'{len(seen):02}-{beat}{suffix}.jpg'
        capture(page, path)
        page.evaluate('name => { window.framedBeat = name; }', beat)
        frames.append((path, beat))
    assert seen == expected and state['status'] == 'completed' and state['completed'], state
    assert state['broken'] == hard, state
    campaign = page.evaluate('window.__viewer.S.campaign')
    result = campaign['results'][-1]
    assert result['outcome'] == ('aborted' if hard else 'signed'), result
    assert result['photos_accepted'] == result['photos_required'] == 1, result
    assert ('wind_grade1' in campaign['rewards']) == (chapter == 'wind_return' and not hard)
    assert not errors, errors
    page.close()
    return frames


def main(chapters):
    with sync_playwright() as pw:
        browser = launch(pw)
        for chapter in chapters:
            frames = fly(browser, chapter)
            if chapter == 'wind_return':
                frames.extend(fly(browser, chapter, True)[-3:])
            reference = OUT.parent / 'cold-open/05-snag-incident-1600x900-none.jpg'
            contact_sheet([(reference, 'Cold open / snag')] + frames, OUT / chapter / 'contact-sheet.jpg')
        browser.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument("--chapter", choices=ROUTES)
    chapter = parser.parse_args().chapter
    main([chapter] if chapter else ROUTES)
