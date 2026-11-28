"""Viewport/attack UI checks against an isolated eight-player game, never live data."""
import asyncio
import json
import logging
from pathlib import Path
import sys
import threading
import time

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import create_app
from config import ANIMALS

BASE = 'http://127.0.0.1:8890'
OUT = ROOT / 'test-results' / 'screen-fit'


class Clock:
    value = time.time()
    def __call__(self):
        return self.value


async def main():
    OUT.mkdir(parents=True, exist_ok=True)
    clock = Clock()
    app, io = create_app(OUT / f'layout-{time.time_ns()}.db', testing=True, clock=clock)
    app.config['RUNNING_PORT'] = 8890
    logging.getLogger('werkzeug').setLevel(logging.ERROR)
    threading.Thread(target=lambda: io.run(app, host='127.0.0.1', port=8890,
        allow_unsafe_werkzeug=True, use_reloader=False, log_output=False), daemon=True).start()
    runtime = app.extensions['race']

    def broadcast():
        with runtime.lock:
            for sid, client in list(runtime.clients.items()):
                io.emit('state_snapshot', runtime.engine.snapshot(client.get('pid'), client['operator']), to=sid)

    def advance():
        with runtime.lock:
            clock.value = runtime.engine.match['phase_deadline']
            assert runtime.engine.tick()
            broadcast()

    errors, problems, checked = [], [], []
    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path=r'C:\Program Files\Google\Chrome\Application\chrome.exe', headless=True)
        host = await browser.new_page(viewport={'width': 1366, 'height': 768})
        ctx = await browser.new_context(viewport={'width': 390, 'height': 650}, is_mobile=True, has_touch=True)
        phone = await ctx.new_page()
        for page in (host, phone):
            page.on('pageerror', lambda error: errors.append(str(error)))

        async def check(page, label, selectors):
            await asyncio.sleep(.12)
            result = await page.evaluate('''selectors => {
              const failures=[], height=visualViewport.height, width=visualViewport.width;
              if(document.documentElement.scrollHeight>height+2||document.documentElement.scrollWidth>width+2)failures.push('document overflow');
              for(const selector of selectors)for(const node of document.querySelectorAll(selector)){
                if(!node.checkVisibility())continue;
                const r=node.getBoundingClientRect();
                if(r.top< -1||r.left< -1||r.bottom>height+1||r.right>width+1)failures.push(`${selector} outside viewport: ${JSON.stringify(r.toJSON())}`);
                if(node.matches('.phone-answer,.host-question,.host-leaderboard,.round-reveal,.settings-card,.tutorial-card,.player-slot,.join-panel,.phone-result-card,.network-dialog,.audio-settings') && (node.scrollHeight>node.clientHeight+2||node.scrollWidth>node.clientWidth+2))failures.push(`${selector} clipped content ${node.scrollHeight}/${node.clientHeight}, ${node.scrollWidth}/${node.clientWidth}`);
                if(node.matches('.phone-answer')){
                  const t=node.lastElementChild.getBoundingClientRect();
                  if(t.top<r.top||t.bottom>r.bottom)failures.push('answer text outside button');
                }
                if(node.matches('#character-gallery .character-option')){
                  if(Math.abs(r.width-r.height)>1)failures.push('character card is not square');
                  if(node.scrollHeight>node.clientHeight+2)failures.push('character card content clipped');
                }
              }
              const warning=document.getElementById('phone-attack-warning');
              if(warning?.checkVisibility()){
                const r=warning.getBoundingClientRect();
                for(const button of document.querySelectorAll('[data-answer]')){
                  const b=button.getBoundingClientRect();
                  if(Math.min(r.right,b.right)>Math.max(r.left,b.left)&&Math.min(r.bottom,b.bottom)>Math.max(r.top,b.top))failures.push('attack notification covers an answer');
                }
              }
              const frozen=document.querySelector('.under-freeze .phone-freeze-badge');
              if(frozen?.checkVisibility()){
                const hero=frozen.getBoundingClientRect(), timer=document.querySelector('.controller-round').getBoundingClientRect();
                const answers=document.querySelector('.phone-answers')?.getBoundingClientRect();
                if(hero.height<timer.bottom-document.getElementById('controller-game').getBoundingClientRect().top-2)failures.push('frozen avatar does not cover upper area');
                if(answers&&Math.min(hero.right,answers.right)>Math.max(hero.left,answers.left)&&Math.min(hero.bottom,answers.bottom)>Math.max(hero.top,answers.top))failures.push('frozen avatar covers answers');
                if(Number(getComputedStyle(frozen).zIndex)>=Number(getComputedStyle(document.querySelector('.controller-round')).zIndex))failures.push('timer is behind frozen avatar');
                const image=frozen.querySelector('img'), art=image.getBoundingClientRect();
                if(art.top<hero.top||art.bottom>hero.bottom||art.left<hero.left||art.right>hero.right)failures.push('frozen full-body artwork exceeds its area');
                if(getComputedStyle(image).objectFit!=='contain')failures.push('frozen artwork can crop the body');
              }
              return failures;
            }''', selectors)
            checked.append(label)
            problems.extend(f'{label}: {problem}' for problem in result)
            (OUT/'report.json').write_text(json.dumps({'checks':len(checked),'problems':problems,'javascript_errors':errors},indent=2),encoding='utf-8')

        async def host_sizes(label, selectors):
            for width, height in ((1024,600),(1366,640),(1920,1080)):
                await host.set_viewport_size({'width':width,'height':height})
                await check(host, f'{label} {width}x{height}', selectors)

        async def phone_sizes(label, selectors):
            for width, height in ((320,480),(360,600),(390,650),(430,800),(720,360)):
                await phone.set_viewport_size({'width':width,'height':height})
                await check(phone, f'{label} {width}x{height}', selectors)
            await phone.set_viewport_size({'width':390,'height':650})

        key = (ROOT / 'data/.operator-key').read_text(encoding='ascii').strip()
        await host.goto(f'{BASE}/operator?key={key}')
        await host.locator('#splash').wait_for(state='hidden', timeout=45000)
        await host_sizes('home', ['.home-art','.home-hit'])
        await host.locator('.audio-controls summary').click()
        await host_sizes('host sound controls', ['.audio-settings','.audio-settings button','.audio-settings input'])
        await host.locator('.audio-controls summary').click()
        await host.get_by_role('button', name='Settings', exact=True).click()
        await host.locator('#settings-screen').wait_for(state='visible')
        assert await host.locator('#settings-screen [role=tab]').count()==0
        assert await host.locator('.settings-card:visible').count()==4
        await host_sizes('original settings', ['.settings-card','#settings-screen button','#settings-screen input','#settings-screen select'])
        await host.locator('#settings-screen [data-action=back]').click()
        await host.get_by_role('button', name='How to Play', exact=True).click()
        assert await host.locator('.tutorial-card:visible').count()==13
        await host_sizes('original instructions', ['.tutorial-card','.tutorial-card h2','.tutorial-card p'])
        await host.locator('#tutorial-screen [data-action=back]').click()
        await host.get_by_role('button', name='Host Game', exact=True).click()
        await host_sizes('network choice', ['.network-dialog','.network-dialog button'])
        hotspot_reply={'ok':True,'available':True,'enabled':True,'connected':0,'capacity':8}
        await host.route('**/api/network/hotspot',lambda route:route.fulfill(json=hotspot_reply))
        await host.locator('#network-no').click()
        await host.wait_for_function("() => !document.getElementById('network-refresh').disabled")
        await host.locator('#hotspot-device-count').get_by_text('Hotspot devices: 0 / 8 connected',exact=True).wait_for()
        hotspot_reply['connected']=3
        await host.locator('#hotspot-device-count').get_by_text('Hotspot devices: 3 / 8 connected',exact=True).wait_for(timeout=7000)
        await host.screenshot(path=str(OUT/'hotspot-connected-count.png'))
        hotspot_reply.update(available=False,connected=None,enabled=None)
        await host.locator('#network-refresh').click()
        await host.wait_for_function("() => document.getElementById('hotspot-device-count').textContent.includes('Count unavailable')")
        await host_sizes('hotspot', ['.network-dialog','.network-dialog button','.network-dialog select'])
        await host.wait_for_function("() => !document.getElementById('network-refresh').disabled")
        await host.locator('#network-back').click()
        await host.locator('#network-yes').click()
        assert 'LAN cable' in await host.locator('#confirm-message').inner_text()
        await host.locator('#confirm-yes').click()
        assert await host.locator('#hotspot-device-count').is_hidden()
        await host.wait_for_function("() => !document.getElementById('network-continue').disabled")
        await host_sizes('wifi setup', ['.network-dialog','.network-dialog button','.network-dialog select'])
        await host.locator('#network-test summary').click()
        await host_sizes('wifi phone test', ['.network-dialog','.network-dialog button','.network-dialog select'])
        await host.locator('#network-continue').click()
        await host.locator('#lobby-screen').wait_for(state='visible')
        code = await host.locator('#room-code').inner_text()
        await phone.goto(f'{BASE}/join?room={code}')
        await phone.locator('#controller-join').wait_for(state='visible')
        assert await phone.locator('[name=nickname]').evaluate('e=>parseFloat(getComputedStyle(e).fontSize)')>=16
        await phone.locator('[name=nickname]').focus()
        assert await phone.evaluate('visualViewport.scale')==1
        await asyncio.sleep(.1)
        before=await phone.locator('#character-gallery').bounding_box()
        # iOS-like keyboard viewport shrink: leave layout viewport untouched.
        await phone.evaluate("""() => {
          Object.defineProperty(visualViewport,'height',{configurable:true,get:()=>330});
          visualViewport.dispatchEvent(new Event('resize'));
        }""")
        await asyncio.sleep(.1)
        assert await phone.locator('#character-gallery .character-option:visible').count()==8
        assert await phone.locator('#character-gallery').bounding_box()==before
        assert await phone.evaluate("document.documentElement.style.getPropertyValue('--app-height')")=='650px'
        await phone.evaluate("() => {delete visualViewport.height;visualViewport.dispatchEvent(new Event('resize'));}")
        await phone.locator('[name=nickname]').blur()
        await phone.screenshot(path=str(OUT/'mobile-join-original.png'))
        await phone_sizes('join', ['#controller-join input','#controller-join button','.controller-intro','#join-help'])
        await phone.locator('.audio-controls summary').click()
        await phone_sizes('phone sound controls', ['.audio-settings','.audio-settings button','.audio-settings input'])
        await phone.locator('.audio-controls summary').click()
        await phone.locator('[name=nickname]').fill('Pijeme')
        await phone.locator('#character-gallery [data-character=lion]').click()
        await phone.locator('#join-button').click()
        await phone.locator('#controller-lobby').wait_for(state='visible')
        await phone.screenshot(path=str(OUT/'mobile-waiting-original.png'))
        await phone_sizes('waiting', ['#ready-button','.controller-player','.waiting-title','#change-character summary','.controller-chat','#chat-form input','#chat-form button'])
        assert await phone.locator('#controller-lobby [role=tab]').count()==0
        await phone.locator('#change-character summary').click()
        await phone_sizes('inline character selection', ['#change-gallery button','#chat-form input','#chat-form button'])
        await phone.locator('#change-character summary').click()
        await phone.locator('#ready-button').click()
        engine = runtime.engine
        for i, animal in enumerate(a for a in ANIMALS if a!='lion'):
            joined = engine.act('join_room', {'nickname':('Daisy','Micah','Ruth','Joel','Hannah','Levi','Noah')[i], 'character':animal, 'room_code':code})
            engine.act('player_ready', {'ready':True}, joined['player_id'])
        broadcast()
        await host.wait_for_function("() => document.querySelectorAll('.player-slot.ready').length===8")
        await host_sizes('eight player lobby', ['.join-panel','.player-slot','.lobby-start button','.lobby-start select'])
        await host.locator('#start-match').click()
        await host.locator('#game-screen').wait_for(state='visible')
        await phone.locator('#controller-game').wait_for(state='visible')
        old_match = runtime.engine.match['id']
        restart=host.locator('[data-action=restart]'); end=host.locator('[data-action=end]')
        assert (await restart.bounding_box())['y'] < (await end.bounding_box())['y']
        await restart.click()
        await host.locator('#confirm-no').click()
        assert runtime.engine.match['id']==old_match
        await restart.click()
        await host.locator('#confirm-yes').click()
        for _ in range(100):
            if runtime.engine.match['id']!=old_match: break
            await asyncio.sleep(.05)
        assert runtime.engine.match['id']!=old_match and len(runtime.engine.room['players'])==8
        await phone.wait_for_function("() => document.querySelectorAll('.phone-player').length===8")
        await phone_sizes('preparing', ['.phone-player','.powerup-button','#phone-status','#phone-timer'])
        await host_sizes('race', ['.game-hud button','.host-leaderboard','.standing'])
        players=engine.room['players']
        target, source = players[0], players[1]

        def power(kind):
            engine.act('powerup_selected', {'match_id':engine.match['id'], 'round_id':engine.match['round']['id'], 'type':kind, 'target':target['id']}, source['id'])
            broadcast()

        power('freeze'); advance()
        await phone.locator('#phone-attack-warning').wait_for(state='visible')
        assert 'Daisy used Freeze' in await phone.locator('#phone-attack-warning').inner_text()
        await check(phone, 'freeze notification', ['#phone-attack-warning','.phone-freeze-badge'])
        assert await phone.locator('#phone-attack-warning').evaluate("e=>getComputedStyle(e).position")=='fixed'
        assert (await phone.locator('#phone-attack-warning').bounding_box())['y']<70
        await phone.screenshot(path=str(OUT/'mobile-8-frozen.png'))
        advance()
        await phone.locator('[data-answer]').first.wait_for(state='visible')
        assert await phone.locator('[data-answer]:disabled').count()==4
        await phone_sizes('frozen question', ['.phone-player','.powerup-button','.phone-answer','.phone-freeze-badge'])
        await phone.screenshot(path=str(OUT/'mobile-8-frozen-answers.png'))
        await asyncio.sleep(4.1)
        assert await phone.locator('#phone-attack-warning').is_hidden()
        assert await phone.locator('.phone-freeze-badge').is_visible()
        await phone.screenshot(path=str(OUT/'mobile-8-frozen-large.png'))
        # Two-player upper-area geometry reproduces the reported phone layout.
        engine.room['players']=players[:2];broadcast()
        await phone.wait_for_function("() => document.querySelectorAll('.phone-player').length===2")
        await check(phone,'two-player frozen avatar',['.phone-freeze-badge','.phone-answer','#phone-timer'])
        timer_before=await phone.locator('.controller-round').bounding_box()
        await phone.locator('.phone-freeze-badge').evaluate("e=>e.style.visibility='hidden'")
        assert await phone.locator('.controller-round').bounding_box()==timer_before
        await phone.locator('.phone-freeze-badge').evaluate("e=>e.style.visibility='visible'")
        await phone.screenshot(path=str(OUT/'mobile-2-frozen-large.png'))
        engine.room['players']=players;broadcast()
        await phone.wait_for_function("() => document.querySelectorAll('.phone-player').length===8")
        broadcast()
        await asyncio.sleep(.1)
        assert await phone.locator('#phone-attack-warning').is_hidden()
        advance(); advance(); advance()
        await phone.wait_for_function("() => !document.body.classList.contains('under-freeze')")
        power('backward'); advance()
        await phone.locator('#phone-attack-warning').wait_for(state='visible')
        assert (await phone.locator('#phone-attack-warning').bounding_box())['y']<70
        await phone.screenshot(path=str(OUT/'mobile-8-backward.png'))
        advance()
        await phone.locator('[data-answer]').first.wait_for(state='visible')
        await phone_sizes('question', ['.phone-player','.powerup-button','.phone-answer'])
        await asyncio.sleep(4.1)
        assert await phone.locator('#phone-attack-warning').is_hidden()
        await phone.screenshot(path=str(OUT/'mobile-8-game.png'))
        correct=engine.match['round']['question']['correct_index']
        for player in players:
            engine.act('submit_answer', {'match_id':engine.match['id'],'round_id':engine.match['round']['id'],'choice':correct},player['id'])
        advance()
        await host.locator('#round-reveal').wait_for(state='visible')
        await host_sizes('eight correct reveal', ['.round-reveal','.round-racer','.round-answer-panel'])
        await phone_sizes('reveal', ['.phone-answer','.phone-reveal'])
        advance(); advance(); advance()
        # Actual longest bank choice; keep the fixture inside this disposable game.
        longest = max(engine.question_catalog.values(),key=lambda q:max(map(len,q['options'])))
        engine.match['round']['question']=dict(longest)
        advance()
        await phone.wait_for_function("() => document.querySelectorAll('[data-answer]').length===4")
        await phone_sizes('long answers', ['.phone-player','.powerup-button','.phone-answer'])
        await host_sizes('long question', ['.host-question','.host-answer','.host-leaderboard','.standing'])
        await phone.screenshot(path=str(OUT/'mobile-8-long-answers.png'))
        target['frozen']=True; broadcast()
        await phone.locator('.phone-freeze-badge').wait_for(state='visible')
        await phone_sizes('frozen long answers', ['.phone-player','.powerup-button','.phone-answer','.phone-freeze-badge'])
        target['frozen']=False; broadcast()
        advance(); advance(); advance(); advance(); advance()
        await phone.wait_for_function("() => document.getElementById('phone-round').textContent==='Round 4' && document.querySelectorAll('[data-answer]').length===4")
        await phone.screenshot(path=str(OUT/'mobile-8-game-normal.png'))
        engine.end_match(); broadcast()
        await host.locator('#results-screen').wait_for(state='visible')
        await phone.locator('#controller-results').wait_for(state='visible')
        await host_sizes('results', ['.result-table tr','.result-actions button','.winner-portraits'])
        assert await host.get_by_role('button',name='Rematch',exact=True).is_visible()
        assert await host.get_by_role('button',name='Back to Waiting Room',exact=True).is_visible()
        assert await phone.locator('#phone-results [role=tab]').count()==0
        await phone_sizes('original phone results', ['.phone-result-card','.phone-ranking','#phone-results > p'])
        broadcast()
        await host.screenshot(path=str(OUT/'host-results.png'))
        await ctx.close()
        await asyncio.sleep(.2)
        await host.set_viewport_size({'width':1536,'height':864})
        engine.act('return_lobby');engine.act('cancel_room');engine.act('create_room')
        for animal in ('lion','ant'):
            joined=engine.act('join_room', {'nickname':animal.title(),'character':animal,'room_code':engine.room['code']})
            engine.act('player_ready', {'ready':True}, joined['player_id'])
        engine.act('start_match');engine.end_match();broadcast()
        await host.wait_for_function("() => document.querySelectorAll('#results-table tr').length===2")
        await host_sizes('two-player results', ['.result-table tr','.result-actions button','.winner-portraits'])
        assert await host.locator('#results-table tr').first.evaluate('e=>e.getBoundingClientRect().height')<70
        await host.set_viewport_size({'width':1536,'height':864})
        await host.screenshot(path=str(OUT/'host-results-two-players.png'))
        old_match=engine.match['id']
        await host.get_by_role('button',name='Rematch',exact=True).click()
        for _ in range(100):
            if engine.match['id']!=old_match: break
            await asyncio.sleep(.05)
        assert engine.match['id']!=old_match and len(engine.room['players'])==2
        engine.end_match();broadcast()
        await host.locator('#results-screen').wait_for(state='visible')
        await host.get_by_role('button',name='Back to Waiting Room',exact=True).click()
        await host.locator('#lobby-screen').wait_for(state='visible')
        assert len(engine.room['players'])==2 and all(not p['ready'] for p in engine.room['players'])
        report={'checks':len(checked),'problems':problems,'javascript_errors':errors}
        (OUT/'report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
        print(json.dumps(report,indent=2))
        await browser.close()
        assert not problems and not errors, 'See test-results/screen-fit/report.json'


if __name__=='__main__':
    asyncio.run(main())
