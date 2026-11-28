"""Verify autoplay in an isolated native_host.py instance, without user gestures.

Start native_host.py with a fresh DB/profile on ports 8884/8885, then run this.
CDP evaluations explicitly disable userGesture; no click is sent to the host.
"""
import asyncio
import json
import time
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[1]
BASE = 'http://127.0.0.1:8884'
CDP = 'http://127.0.0.1:8885'


async def main():
    async with async_playwright() as p:
        browser = await p.chromium.connect_over_cdp(CDP)
        host = next(page for page in browser.contexts[0].pages if BASE in page.url)
        cdp = await host.context.new_cdp_session(host)

        async def evaluate(expression):
            result = await cdp.send('Runtime.evaluate', {'expression': expression,
                'returnByValue': True, 'awaitPromise': True, 'userGesture': False})
            assert not result.get('exceptionDetails'), result
            return result['result'].get('value')

        async def poll(expression):
            deadline = time.monotonic() + 20
            latest = None
            while time.monotonic() < deadline:
                latest = await evaluate(expression)
                if latest:
                    return latest
                await asyncio.sleep(.05)
            raise AssertionError(f'Native audio check timed out: {expression}')

        gate = asyncio.Event()
        async def hold_database(route):
            await gate.wait()
            await route.continue_()
        try:
            await evaluate("localStorage.removeItem('race-audio-host')")
            await host.route('**/api/init/database', hold_database)
            await host.reload(wait_until='domcontentloaded')
            before = await poll('''(() => {
                const a=window.RaceAudio?.inspect();
                return a?.musicTime>.05&&!a.musicPaused ? {
                    audio:a, splashVisible:!document.getElementById('splash').hidden,
                    progress:document.getElementById('loading-percent').textContent,
                    userActivated:navigator.userActivation.hasBeenActive
                }:null;
            })()''')
            assert before['splashVisible'] and before['progress'] == '0%', before
            assert not before['audio']['gestureReceived'], before
            assert before['audio']['settings']['music'] == .25, before
            gate.set()
            await poll("document.getElementById('loading-percent').textContent==='100%'")
            continuous = await poll(f"RaceAudio.inspect().musicTime>{before['audio']['musicTime']+.1}")
            assert continuous
            await host.unroute('**/api/init/database')
            await evaluate("localStorage.setItem('race-audio-host',JSON.stringify({...RaceAudio.inspect().settings,muted:true}))")
            await host.reload(wait_until='domcontentloaded')
            await poll("document.getElementById('loading-percent').textContent==='100%'")
            muted = await evaluate('RaceAudio.inspect()')
            assert muted['settings']['muted'] and muted['musicPaused'] and muted['musicTime'] == 0, muted
            report = {'splash_autoplay': before, 'music_continues_through_loading': True,
                      'saved_mute_respected': True, 'injected_user_gestures': False}
            (ROOT/'test-results/splash_audio_report.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
            print('PASS: native music plays at 0% splash progress, continues through loading, and respects saved mute. No host clicks sent.')
        finally:
            gate.set()
            try:
                await evaluate("fetch('/api/shutdown',{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':document.querySelector('meta[name=csrf-token]').content},body:'{}'}).then(r=>r.ok)")
            except Exception:
                pass  # The isolated native window may close before replying.


if __name__ == '__main__':
    asyncio.run(main())
