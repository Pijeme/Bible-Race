"""Offline host/controller audio integration with a disposable DB and clock.

Run using the project virtualenv. Uses installed Chrome; never the live game.
"""
import asyncio
import logging
import os
from pathlib import Path
import sys
import threading
import time

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import create_app

BASE = 'http://127.0.0.1:8882'
PHONE_BASE = os.environ.get('RACE_QA_PHONE_ORIGIN', BASE)


class Clock:
    value = time.time()
    def __call__(self):
        return self.value


async def main():
    out = ROOT/'test-results'
    out.mkdir(exist_ok=True)
    clock = Clock()
    app, io = create_app(out/f'audio-{time.time_ns()}.db', testing=True, clock=clock)
    app.config['RUNNING_PORT'] = 8882
    runtime = app.extensions['race']
    logging.getLogger('werkzeug').setLevel(logging.ERROR)
    threading.Thread(target=lambda: io.run(app, host='0.0.0.0', port=8882,
                     allow_unsafe_werkzeug=True, use_reloader=False, log_output=False), daemon=True).start()

    def broadcast():
        with runtime.lock:
            for sid, client in list(runtime.clients.items()):
                io.emit('state_snapshot', runtime.engine.snapshot(client.get('pid'), client['operator']), to=sid)

    def advance():
        with runtime.lock:
            clock.value = runtime.engine.match['phase_deadline']
            assert runtime.engine.tick()
            broadcast()

    errors, external, failures = [], [], []
    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path=r'C:\Program Files\Google\Chrome\Application\chrome.exe',
            headless=True, args=['--autoplay-policy=document-user-activation-required', '--disable-background-networking'])
        async def make_page(mobile=False):
            ctx = await browser.new_context(viewport={'width': 390 if mobile else 1440, 'height': 844 if mobile else 900},
                                            is_mobile=mobile, has_touch=mobile)
            async def route(req):
                if not req.request.url.startswith((BASE, PHONE_BASE, 'data:')):
                    external.append(req.request.url)
                    return await req.abort()
                await req.continue_()
            await ctx.route('**/*', route)
            page = await ctx.new_page()
            if mobile:
                await page.add_init_script('''
                  const NativeContext=window.AudioContext||window.webkitAudioContext;
                  window.audioContextGestures=[];
                  window.AudioContext=class extends NativeContext {
                    constructor(...args){
                      window.audioContextGestures.push(navigator.userActivation.isActive);
                      if(!navigator.userActivation.isActive)throw new DOMException('User gesture required','NotAllowedError');
                      super(...args);window.qaAudioContext=this;
                    }
                    createMediaElementSource(element){
                      if(!element.src)throw new Error('Empty media element cannot initialize phone audio');
                      return super.createMediaElementSource(element);
                    }
                  };
                ''')
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.on('response', lambda r: failures.append((r.status, r.url)) if r.status >= 400 else None)
            return page
        host = await make_page()
        key = (ROOT/'data/.operator-key').read_text(encoding='ascii').strip()
        startup_gate = asyncio.Event()
        async def hold_startup(route):
            await startup_gate.wait()
            await route.continue_()
        await host.route('**/api/init/database', hold_startup)
        await host.goto(f'{BASE}/operator?key={key}')
        await host.locator('#splash-enable-music').wait_for(state='visible')
        assert await host.evaluate('RaceAudio.inspect().musicPaused')
        await host.locator('#splash-enable-music').click()
        await host.wait_for_function('() => RaceAudio.inspect().musicTime>0 && !RaceAudio.inspect().musicPaused')
        assert await host.locator('#loading-percent').inner_text() == '0%'
        startup_gate.set()
        await host.locator('#splash').wait_for(state='hidden', timeout=45000)
        await host.unroute('**/api/init/database')
        assert await host.evaluate('RaceAudio.inspect().settings.music') == .25
        assert not await host.evaluate('RaceAudio.inspect().musicPaused')
        # Main Settings and the quick panel edit the same saved mixer state.
        await host.get_by_role('button', name='Settings', exact=True).click()
        music_slider = host.locator('.audio-preferences [data-audio-volume=music]')
        await music_slider.evaluate("el=>{el.value='.35';el.dispatchEvent(new Event('input',{bubbles:true}));}")
        assert await host.evaluate('RaceAudio.inspect().settings.music') == .35
        assert await host.locator('.audio-controls [data-audio-volume=music]').input_value() == '0.35'
        await host.locator('.audio-controls summary').click()
        await host.locator('.audio-controls [data-audio-volume=effects]').evaluate("el=>{el.value='.42';el.dispatchEvent(new Event('input',{bubbles:true}));}")
        assert await host.locator('.audio-preferences [data-audio-volume=effects]').input_value() == '0.42'
        await host.reload()
        await host.locator('#splash').wait_for(state='hidden', timeout=45000)
        await host.get_by_role('button', name='Settings', exact=True).click()
        assert await music_slider.input_value() == '0.35'
        assert await host.locator('.audio-preferences [data-audio-volume=effects]').input_value() == '0.42'
        await host.locator('.audio-preferences [data-audio-reset]').click()
        assert await music_slider.input_value() == '0.25'
        assert await host.locator('.audio-preferences [data-audio-output=effects]').inner_text() == '55%'
        await host.screenshot(path=str(out/'audio-settings.png'), full_page=True)
        await host.locator('#settings-screen [data-action=back]').click()
        await host.get_by_role('button', name='How to Play', exact=True).click()
        instructions = await host.locator('#tutorial-cards').text_content()
        for rule in ('Three missed answers', 'Earn a random refresh', 'Sunday School Teacher', 'five seconds', 'Set your sound level'):
            assert rule in instructions
        await host.locator('#tutorial-screen [data-action=back]').click()
        await host.locator('.audio-controls summary').click()
        await host.wait_for_function('() => !RaceAudio.inspect().musicPaused')
        await host.locator('.audio-controls summary').click()
        await host.get_by_role('button', name='Host Game', exact=True).click()
        await host.locator('#network-no').click()
        await host.wait_for_function("() => !document.getElementById('network-refresh').disabled")
        assert not await host.locator('#network-wifi-tools').is_visible()
        assert 'wi-fi' not in (await host.locator('#network-details').inner_text()).lower()
        assert await host.locator('#network-refresh').inner_text() == 'Refresh hotspot'
        await host.screenshot(path=str(out/'network-hotspot-clean.png'))
        await host.locator('#network-back').click()
        await host.locator('#network-yes').click()
        await host.locator('#confirm-yes').click()
        assert await host.locator('#network-wifi-tools').is_visible()
        await host.wait_for_function("() => !document.getElementById('network-continue').disabled")
        await host.locator('#network-continue').click()
        await host.locator('#lobby-screen').wait_for(state='visible')
        code = await host.locator('#room-code').inner_text()
        phones = []
        for name, animal in [('Miriam','donkey'), ('Joel','lion'), ('Ruth','lamb')]:
            phone = await make_page(True)
            await phone.goto(f'{PHONE_BASE}/join?room={code}')
            await phone.locator('#controller-join').wait_for(state='visible')
            assert await phone.evaluate('RaceAudio.inspect().contextState') == 'not-created'
            assert await phone.evaluate('audioContextGestures.length') == 0
            await phone.locator('[name=nickname]').fill(name)
            await phone.locator(f'[data-character={animal}]').first.click()
            await phone.locator('#join-button').click()
            await phone.locator('#controller-lobby').wait_for(state='visible')
            assert await phone.locator('.phone-sound-check,#phone-sound-check').count() == 0
            assert await phone.locator('#race-music').count() == 0
            if not phones:
                await phone.wait_for_function("() => RaceAudio.inspect().unlocked")
                await phone.evaluate('qaAudioContext.suspend()')
                await phone.wait_for_function("() => !RaceAudio.inspect().unlocked")
            await phone.locator('#ready-button').click()
            await phone.wait_for_function("() => RaceAudio.inspect().contextState==='running'")
            assert await phone.evaluate('RaceAudio.inspect().musicPaused')
            if not phones:
                await phone.screenshot(path=str(out/'phone-lobby-clean.png'))
            assert all(await phone.evaluate('audioContextGestures'))
            phones.append(phone)
        await phones[0].get_by_label('Sound settings', exact=True).click()
        await phones[0].get_by_role('slider', name='Sound effects volume', exact=True).evaluate("el=>{el.value='.27';el.dispatchEvent(new Event('input',{bubbles:true}));}")
        await phones[0].get_by_role('slider', name='Phone volume', exact=True).evaluate("el=>{el.value='.6';el.dispatchEvent(new Event('input',{bubbles:true}));}")
        assert await phones[0].evaluate('RaceAudio.inspect().settings.effects') == .27
        assert await phones[1].evaluate('RaceAudio.inspect().settings.effects') == .55
        await phones[0].screenshot(path=str(out/'audio-phone-volume.png'))
        await phones[0].reload()
        await phones[0].locator('#controller-lobby').wait_for(state='visible')
        assert await phones[0].evaluate('RaceAudio.inspect().settings.effects') == .27
        assert await phones[0].evaluate('RaceAudio.inspect().settings.master') == .6
        await host.wait_for_function("() => !document.getElementById('start-match').disabled")
        await host.locator('#start-match').click()
        await host.locator('#game-screen').wait_for(state='visible')
        for phone in phones:
            assert await phone.evaluate('RaceAudio.inspect().musicPaused')
            assert await phone.locator('#powerup-refill-count').inner_text() == '0/5 correct'
        await host.wait_for_function("() => RaceAudio.inspect().musicMode==='race' && !RaceAudio.inspect().musicPaused")
        await phones[0].locator('[data-powerup=freeze]').click()
        await phones[0].locator('[data-target]').filter(has_text='Joel').click()
        # Private selection never reaches host audio or another controller.
        assert 'powerup_selected' not in await host.evaluate('RaceAudio.inspect().log.map(e=>e.name)')
        await phones[0].wait_for_function("() => RaceAudio.inspect().log.some(e=>e.name==='powerup_selected')")
        before_music = await host.evaluate('RaceAudio.inspect().musicTime')
        advance()  # Power-ups resolve; host projectile and target attack warning.
        await phones[1].wait_for_function("() => document.body.classList.contains('under-freeze')")
        await phones[1].wait_for_function("() => RaceAudio.inspect().log.some(e=>e.name==='freeze_impact')")
        assert 'freeze_impact' not in await phones[2].evaluate('RaceAudio.inspect().log.map(e=>e.name)')
        await host.wait_for_function("() => RaceAudio.inspect().log.some(e=>e.name==='freeze_impact')")
        count = await host.evaluate("RaceAudio.inspect().log.filter(e=>e.name==='freeze_launch').length")
        broadcast(); broadcast()
        await asyncio.sleep(.25)
        assert await host.evaluate("RaceAudio.inspect().log.filter(e=>e.name==='freeze_launch').length") == count
        advance()  # Question.
        await phones[0].locator('[data-answer="0"]').wait_for(state='visible')
        answer = runtime.engine.match['round']['question']['correct_index']
        for index in (0,2):
            clicks = await phones[index].evaluate("RaceAudio.inspect().log.filter(e=>e.name==='button_click').length")
            await phones[index].locator(f'[data-answer="{answer}"]').click()
            await phones[index].wait_for_function("n=>RaceAudio.inspect().log.filter(e=>e.name==='button_click').length>n", arg=clicks)
        await phones[0].wait_for_function("() => RaceAudio.inspect().log.some(e=>e.name==='answer_selected')")
        assert 'answer_selected' not in await host.evaluate('RaceAudio.inspect().log.map(e=>e.name)')
        advance()  # Reveal.
        await host.locator('#round-reveal').wait_for(state='visible')
        await host.wait_for_function("() => RaceAudio.inspect().log.some(e=>e.name==='correct_celebration')")
        await phones[0].locator('#powerup-refill-count').get_by_text('1/5 correct', exact=True).wait_for()
        assert await host.evaluate("RaceAudio.inspect().log.filter(e=>e.name==='correct_celebration').length") == 1
        assert await host.evaluate('RaceAudio.inspect().musicTime') >= before_music
        assert await host.evaluate('RaceAudio.inspect().musicIndex') == 0
        advance(); advance()  # Movement then fresh power-up phase.
        await phones[1].wait_for_function("() => !document.body.classList.contains('under-freeze')")
        await phones[1].wait_for_function("() => RaceAudio.inspect().log.some(e=>e.name==='freeze_release')")
        await phones[0].locator('[data-powerup=shield]').click()
        await phones[1].locator('[data-powerup=backward]').click()
        await phones[1].locator('[data-target]').filter(has_text='Miriam').click()
        advance()
        await phones[0].wait_for_function("() => RaceAudio.inspect().log.some(e=>e.name==='shield_block')")
        assert not await phones[0].evaluate("document.body.classList.contains('under-backward')")
        assert 'backward_impact' not in await phones[0].evaluate('RaceAudio.inspect().log.map(e=>e.name)')
        advance()
        # Last-five-second ticks must stop as soon as the question ends.
        clock.value = runtime.engine.match['phase_deadline'] - 5
        broadcast()
        await host.wait_for_function("() => RaceAudio.inspect().active.includes('timer_urgent')")
        for phone in phones:
            await phone.wait_for_function("() => RaceAudio.inspect().active.includes('timer_urgent')")
        await phones[0].get_by_label('Sound settings', exact=True).click()
        await phones[0].get_by_label('Countdown sounds', exact=True).uncheck()
        assert 'timer_urgent' not in await phones[0].evaluate('RaceAudio.inspect().active')
        assert await phones[1].evaluate('RaceAudio.inspect().settings.ticking')
        await phones[0].get_by_label('Sound settings', exact=True).click()
        await host.locator('.audio-controls summary').click()
        await host.locator('#audio-ticking').uncheck()
        assert 'timer_urgent' not in await host.evaluate('RaceAudio.inspect().active')
        await host.locator('.audio-controls summary').click()
        advance()
        await host.locator('#round-reveal').wait_for(state='visible')
        assert 'timer_urgent' not in await host.evaluate('RaceAudio.inspect().active')
        await phones[1].wait_for_function("() => RaceAudio.inspect().log.some(e=>e.name==='time_up')")
        advance(); advance()
        await phones[0].locator('[data-powerup=backward]').click()
        await phones[0].locator('[data-target]').filter(has_text='Joel').click()
        advance()
        await phones[1].wait_for_function("() => RaceAudio.inspect().log.some(e=>e.name==='backward_impact')")
        await host.wait_for_function("() => RaceAudio.inspect().log.some(e=>e.name==='backward_slide')")
        # A fifth correct answer refills a spent power-up and starts the next
        # five-answer counter. Fixtures remain in the isolated test game.
        player = runtime.engine.room['players'][0]
        player['correct'] = 4
        broadcast()
        await phones[0].locator('#powerup-refill-count').get_by_text('4/5 correct', exact=True).wait_for()
        advance()
        await phones[0].locator('[data-answer="0"]').wait_for(state='visible')
        correct = runtime.engine.match['round']['question']['correct_index']
        await phones[0].locator(f'[data-answer="{correct}"]').click()
        await phones[0].locator(f'[data-answer="{correct}"][aria-pressed=true]').wait_for()
        advance()
        await phones[0].locator('#powerup-refill-count').get_by_text('0/5 correct', exact=True).wait_for()
        assert player['correct'] == 5 and player['refreshed_powerup']
        assert await phones[0].locator('#powerup-inventory .refreshed').count() == 1
        assert await phones[1].locator('#powerup-inventory .refreshed').count() == 0
        await phones[0].screenshot(path=str(out/'phone-refill-counter.png'))
        advance(); advance()  # Close the timed reveal before testing controls.
        # Music cycles 1->2->3->1 without restarting at a round transition.
        for expected in (1,2,0):
            await host.wait_for_function("() => Number.isFinite(document.getElementById('race-music').duration)")
            await host.evaluate("{const audio=document.getElementById('race-music');audio.currentTime=audio.duration-.08;}")
            await host.wait_for_function('value=>RaceAudio.inspect().musicIndex===value',arg=expected)
        await host.locator('.audio-controls summary').click()
        await host.locator('#audio-toggle').click()
        assert await host.evaluate('RaceAudio.inspect().settings.muted')
        assert await host.evaluate('RaceAudio.inspect().musicPaused')
        await host.locator('#audio-toggle').click()
        await host.wait_for_function('() => !RaceAudio.inspect().musicPaused')
        await host.locator('.audio-controls summary').click()
        await host.locator('[data-action=end]').click()
        await host.locator('#confirm-yes').click()
        await host.locator('#results-screen').wait_for(state='visible')
        await host.wait_for_function("() => RaceAudio.inspect().log.some(e=>e.name==='victory')")
        broadcast()
        await asyncio.sleep(.15)
        assert await host.evaluate("RaceAudio.inspect().log.filter(e=>e.name==='victory').length") == 1
        # A controller reload never repeats a resolved attack/result sound.
        await phones[1].reload()
        await phones[1].locator('#controller-results').wait_for(state='visible')
        assert await phones[1].evaluate('RaceAudio.inspect().log.length') == 0
        # Missing audio is optional: failed assets cannot block the splash/home.
        missing = await browser.new_page()
        missing.on('pageerror', lambda e: errors.append(str(e)))
        await missing.route('**/static/assets/audio/sfx/menu/button_hover.mp3*', lambda route: route.abort())
        await missing.goto(f'{BASE}/operator?key={key}')
        await missing.locator('#splash').wait_for(state='hidden', timeout=45000)
        await missing.locator('#home-screen').wait_for(state='visible')
        await missing.close()
        await phones[0].screenshot(path=str(out/'audio-phone.png'))
        await host.screenshot(path=str(out/'audio-host.png'))
        assert not errors, errors
        assert not external, external
        assert not failures, failures
        print('PASS: offline playback, 25% music playlist, device routing, private choices, Freeze/Backward/Shield timing, duplicate prevention, countdown cancellation, thaw, mute, results, reconnect silence and missing-audio startup.')
        await browser.close()


if __name__ == '__main__':
    asyncio.run(main())
