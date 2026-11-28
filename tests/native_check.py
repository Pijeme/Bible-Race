"""Verify the real embedded WebView2 desktop with two browser controllers.

Run tests/native_host.py first against its isolated database. The debugging
port is enabled only by that QA host, never by the normal desktop launcher.
"""
import asyncio
import json
import sys
from pathlib import Path

from playwright.async_api import async_playwright

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'test-results'
BASE=sys.argv[1]if len(sys.argv)>1 else'http://127.0.0.1:8877'
CDP=sys.argv[2]if len(sys.argv)>2 else'http://127.0.0.1:8878'


async def main():
    errors=[]
    async with async_playwright()as p:
        desktop=await p.chromium.connect_over_cdp(CDP)
        context=desktop.contexts[0]
        host=next(page for page in context.pages if BASE in page.url)
        host.on('pageerror',lambda error:errors.append(str(error)))
        await host.locator('#splash').wait_for(state='hidden',timeout=45000)
        assert await host.locator('meta[name="desktop-mode"]').get_attribute('content')=='true'
        assert await host.evaluate('() => !!window.chrome.webview')
        await host.get_by_role('button',name='Host Game',exact=True).dispatch_event('click')
        await host.locator('#network-dialog').wait_for(state='visible')
        await host.locator('#network-no').dispatch_event('click')
        await host.locator('#network-hotspot-help').wait_for(state='visible')
        await host.locator('#network-back').dispatch_event('click')
        await host.locator('#network-yes').dispatch_event('click')
        await host.wait_for_function("() => !document.getElementById('network-continue').disabled")
        await host.locator('#network-continue').dispatch_event('click')
        await host.locator('#lobby-screen').wait_for(state='visible')
        code=await host.locator('#room-code').inner_text()
        phones=await p.chromium.launch(executable_path=r'C:\Program Files\Google\Chrome\Application\chrome.exe',headless=True)
        controllers=[]
        for i,animal in enumerate(('donkey','ant')):
            phone_context=await phones.new_context(viewport={'width':390,'height':844},is_mobile=True,has_touch=True)
            phone=await phone_context.new_page();phone.on('pageerror',lambda error:errors.append(str(error)))
            await phone.goto(f'{BASE}/join?room={code}')
            await phone.locator('#controller-join').wait_for(state='visible')
            await phone.locator('[name="nickname"]').fill(f'Native Racer{i}')
            await phone.locator(f'#character-gallery [data-character="{animal}"]').click()
            await phone.get_by_role('button',name='Join the Race',exact=True).click()
            await phone.locator('#controller-lobby').wait_for(state='visible')
            await phone.locator('#ready-button').click()
            controllers.append(phone)
        await host.wait_for_function("() => !document.getElementById('start-match').disabled")
        assert '2 / 8 joined' in await host.locator('#player-count').inner_text()
        assert await host.locator('.player-slot.empty').count()==6
        async with host.expect_response('**/api/desktop/fullscreen')as fullscreen:
            await host.locator('#lobby-screen [data-action="fullscreen"]').dispatch_event('click')
        assert (await fullscreen.value).ok
        # Restore the app window before continuing.
        await host.locator('#lobby-screen [data-action="fullscreen"]').dispatch_event('click')
        await host.locator('#start-match').dispatch_event('click')
        await host.locator('#game-screen').wait_for(state='visible')
        for phone in controllers:await phone.locator('#controller-game').wait_for(state='visible')
        await host.get_by_role('button',name='End match',exact=True).dispatch_event('click')
        await host.locator('#confirm-yes').dispatch_event('click')
        await host.locator('#results-screen').wait_for(state='visible')
        assert await host.locator('#results-table tr').count()==2
        await host.get_by_role('button',name='Main Menu',exact=True).dispatch_event('click')
        await host.get_by_role('button',name='Exit Game',exact=True).dispatch_event('click')
        await host.locator('#confirm-yes').dispatch_event('click')
        await host.wait_for_event('close',timeout=15000)
        await phones.close()
        assert not errors,errors
    report={'native_window':'Actual embedded Microsoft Edge WebView2 via pywebview',
            'checks':['Splash and home loaded inside the native window',
                      'Host Game prompts for shared Wi-Fi or laptop hotspot',
                      'Hotspot instructions and live Wi-Fi adapter selection displayed',
                      'Exactly two ready players enabled Start with six empty character slots',
                      'Native fullscreen toggle worked',
                      'Two controllers entered gameplay and results',
                      'Exit Game closed the native application'],
            'javascript_errors':errors,
            'limitations':['Physical phone-to-laptop Wi-Fi and hotspot connections were not tested.','The hotspot settings launcher was verified by a unit test without changing Windows settings.']}
    (OUT/'native_report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,indent=2))


if __name__=='__main__':asyncio.run(main())
