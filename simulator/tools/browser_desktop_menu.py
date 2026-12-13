"""Desktop menu geometry and keyboard navigation across languages, independent of the 3D GPU smoke."""
from playwright.sync_api import sync_playwright

from _browser import http_base, launch, timeout
from _menu import open_main, soft_click, wait_screen


def check_home(page, width, height):
    page.set_viewport_size({'width': width, 'height': height})
    problems = page.evaluate("""() => {
      const box = selector => document.querySelector(selector).getBoundingClientRect();
      const actions = [...document.querySelectorAll('.field-action')];
      const header = box('.menu-header');
      const title = box('.field-title');
      const footer = box('.menu-footer');
      const errors = [];
      if (box('.field-location').top < header.bottom || title.bottom > box('.field-progress').top)
        errors.push('clipped heading');
      if (box('.field-actions').bottom > footer.top) errors.push('footer touches actions');
      for (const item of actions) {
        if (item.scrollWidth > item.clientWidth + 1) errors.push(item.id);
        const r = item.getBoundingClientRect();
        if (!item.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2)))
          errors.push('blocked ' + item.id);
      }
      return errors;
    }""")
    assert not problems, (width, height, problems)


def expect_selected(page, entry):
    page.wait_for_function("""entry => {
      const highlighted = [...document.querySelectorAll('.field-action')]
        .filter(el => getComputedStyle(el).backgroundColor !== 'rgba(0, 0, 0, 0)');
      return highlighted.length === 1 && highlighted[0].id === entry && document.activeElement.id === entry;
    }""", arg=entry, timeout=timeout(5000))


def check_settings(page):
    soft_click(page, '#menuSettings-tab-audio')
    controls = page.locator('#menuSettings-pane-audio :is(input, select):visible:enabled')
    assert controls.count() >= 8
    for index in range(controls.count()):
        page.keyboard.press('ArrowDown')
        current = controls.nth(index)
        assert current.evaluate('el => el === document.activeElement'), index
    assert current.get_attribute('type') == 'checkbox'
    before = current.is_checked()
    page.keyboard.press('Enter')
    assert current.is_checked() != before
    soft_click(page, '#menuSettings-tab-fidelity')
    pane = page.locator('#menuSettings-pane-fidelity')
    assert pane.is_visible()
    assert pane.evaluate("el => el.closest('.menu-tab-body').scrollTop === 0")


def exercise(browser, language):
    page = browser.new_page(viewport={'width': 1600, 'height': 900}, reduced_motion='reduce')
    page.goto(f'{http_base()}/?safe&lang={language}')
    open_main(page)
    page.mouse.move(1, 1)
    expect_selected(page, 'entry-resume')
    for width, height in [(1600, 900), (2560, 1080), (1024, 768), (1280, 720)]:
        check_home(page, width, height)
    for action in ['story', 'training', 'settings']:
        page.keyboard.press('ArrowDown')
        expect_selected(page, 'entry-' + action)
    page.keyboard.press('Enter')
    wait_screen(page, 'settings')
    check_settings(page)
    page.close()
    print(language, 'desktop controls passed', flush=True)


def main():
    with sync_playwright() as playwright:
        browser = launch(playwright)
        for language in ['zh-Hant', 'zh-Hans', 'en', 'ja']:
            exercise(browser, language)
        browser.close()


if __name__ == '__main__':
    main()
