from playwright.sync_api import sync_playwright
from pathlib import Path
import argparse

parser = argparse.ArgumentParser()
parser.add_argument('--site', type=Path, required=True)
parser.add_argument('--screenshots', type=Path, required=True)
parser.add_argument('--axe', type=Path)
args = parser.parse_args()
args.screenshots.mkdir(parents=True, exist_ok=True)
with sync_playwright() as p:
    browser=p.chromium.launch()
    for lang in ('en','ru'):
        for width,height in [(1440,1000),(768,1024),(390,844),(320,700)]:
            page=browser.new_page(viewport={'width':width,'height':height},device_scale_factor=1, reduced_motion='reduce')
            errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            file=(args.site.resolve() / ('ru/index.html' if lang=='ru' else 'index.html')).as_uri()
            page.goto(file)
            page.screenshot(path=str(args.screenshots / f'dbd-{lang}-{width}.png'),full_page=True)
            page.screenshot(path=str(args.screenshots / f'dbd-{lang}-{width}-top.png'))
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), f'overflow {lang} {width}'
            assert page.locator('[role=tabpanel]:visible').count()==1
            page.locator('#tab-stats').focus()
            page.keyboard.press('ArrowRight')
            assert page.locator('#tab-history').get_attribute('aria-selected')=='true'
            page.keyboard.press('End')
            assert page.locator('#panel-perks').is_visible()
            page.locator('[data-open-tab=players]').click()
            assert page.locator('#panel-players').is_visible()
            page.locator('summary').first.click()
            assert page.locator('details').first.get_attribute('open') is not None
            assert not errors, errors
            assert page.locator('a.primary').first.get_attribute('href').startswith('https://github.com/awsyoo/dbd-tracker/releases/')
            assert page.locator('html').get_attribute('lang')==lang
            assert page.locator('img').evaluate_all('(imgs)=>imgs.every(i=>i.complete && i.naturalWidth>0)')
            if args.axe:
                page.add_script_tag(path=str(args.axe.resolve()))
                violations=page.evaluate("async () => (await axe.run(document, {runOnly: {type: 'tag', values: ['wcag2a','wcag2aa','wcag21a','wcag21aa','wcag22aa']}})).violations.map(v=>({id:v.id, targets:v.nodes.map(n=>n.target)}))")
                assert not violations, (lang,width,violations)
            page.locator('footer a[href="./privacy.html"]').click()
            assert page.locator('html').get_attribute('lang') == lang
            assert page.locator('main h1').count() == 1
            assert page.locator('main h2').count() >= 4
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), f'privacy overflow {lang} {width}'
            page.screenshot(path=str(args.screenshots / f'privacy-{lang}-{width}.png'),full_page=True)
            if args.axe:
                page.add_script_tag(path=str(args.axe.resolve()))
                violations=page.evaluate("async () => (await axe.run(document, {runOnly: {type: 'tag', values: ['wcag2a','wcag2aa','wcag21a','wcag21aa','wcag22aa']}})).violations.map(v=>({id:v.id, targets:v.nodes.map(n=>n.target)}))")
                assert not violations, (lang,width,violations)
            print(lang,width,'PASS')
            page.close()
    browser.close()
