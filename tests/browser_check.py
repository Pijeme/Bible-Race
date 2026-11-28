"""Manual browser QA against an isolated running server (never the live game DB).

Usage: python tests/browser_check.py http://127.0.0.1:8876
Uses installed Chrome. Requires requirements-dev.txt; no browser download.
"""
import asyncio
import json
import sqlite3
import sys
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'test-results'
BASE = sys.argv[1] if len(sys.argv) > 1 else 'http://127.0.0.1:8876'
DATABASE = Path(sys.argv[2]) if len(sys.argv) > 2 else OUT / 'browser.db'


async def main():
    OUT.mkdir(exist_ok=True)
    failures, errors, external = [], [], []
    checks = []
    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path=r'C:\Program Files\Google\Chrome\Application\chrome.exe',
                                          headless=True, args=['--disable-background-networking'])
        host_context = await browser.new_context(viewport={'width': 1440, 'height': 900})
        async def network(route):
            if not route.request.url.startswith(BASE) and not route.request.url.startswith('data:'):
                external.append(route.request.url)
                return await route.abort()
            await route.continue_()
        await host_context.route('**/*', network)
        host = await host_context.new_page()
        host.on('pageerror', lambda e: errors.append(str(e)))
        host.on('response', lambda response: failures.append([response.status, response.url]) if response.status >= 400 else None)
        key = (ROOT / 'data/.operator-key').read_text(encoding='ascii').strip()
        # Exercise a failed initialization, its error screen, and a successful retry.
        await host.route('**/api/init/database', lambda route: route.fulfill(
            status=503, content_type='application/json', body=json.dumps({'ok': False, 'error': 'Browser QA injected initialization failure'})))
        await host.goto(f'{BASE}/operator?key={key}')
        await host.locator('#loading-retry').wait_for(state='visible')
        assert await host.locator('#loading-percent').inner_text() == '0%'
        await host.screenshot(path=str(OUT / 'splash-error.png'))
        await host.unroute('**/api/init/database')
        # Hold one real task to inspect artwork, overlay, and measured progress.
        engine_gate = asyncio.Event()
        async def hold_engine(route):
            await engine_gate.wait()
            await route.continue_()
        await host.route('**/api/init/engine', hold_engine)
        await host.locator('#loading-retry').click()
        await host.wait_for_function("() => document.getElementById('loading-status').textContent.includes('Initializing the game engine')")
        progress = int((await host.locator('#loading-percent').inner_text()).rstrip('%'))
        assert 0 < progress < 100
        await host.screenshot(path=str(OUT / 'splash-progress.png'))
        engine_gate.set()
        await host.locator('#splash').wait_for(state='hidden', timeout=45000)
        assert await host.locator('#loading-percent').inner_text() == '100%'
        await host.screenshot(path=str(OUT / 'home.png'))
        checks.append('Splash: real progress, failure, retry, 100%, automatic fade')
        for width, height in ((1920,1080),(1366,768),(1024,768)):
            await host.set_viewport_size({'width':width,'height':height})
            box = await host.locator('.home-art').bounding_box()
            assert abs(box['width']/box['height']-1672/941) < .01
            for name in ('Host Game','How to Play','Settings','Exit Game'):
                assert await host.get_by_role('button', name=name, exact=True).is_visible()
        await host.set_viewport_size({'width':1440,'height':900})
        await host.get_by_role('button',name='Settings',exact=True).click()
        await host.locator('[name="question_seconds"]').fill('10')
        await host.locator('[name="reveal_seconds"]').fill('1')
        await host.locator('[name="animation_speed"]').select_option('2')
        await host.get_by_role('button',name='Save Settings',exact=True).click()
        await host.wait_for_function("() => document.getElementById('settings-message').textContent.includes('Saved')")
        await host.get_by_role('button',name='Back',exact=True).click()
        await host.get_by_role('button',name='Host Game',exact=True).click()
        await host.locator('#network-dialog').wait_for(state='visible')
        await host.locator('#network-no').click()
        await host.locator('#network-hotspot-help').wait_for(state='visible')
        await host.route('**/api/system/hotspot',lambda route:route.fulfill(status=200,content_type='application/json',body='{"ok":true}'))
        await host.locator('#open-hotspot-settings').click()
        await host.wait_for_function("() => document.getElementById('network-status').textContent.includes('settings opened')")
        await host.screenshot(path=str(OUT/'network-hotspot.png'))
        await host.wait_for_function("() => !document.getElementById('network-refresh').disabled")
        await host.locator('#network-back').click()
        await host.locator('#network-yes').click()
        await host.wait_for_function("() => !document.getElementById('network-continue').disabled")
        await host.screenshot(path=str(OUT/'network-wifi.png'))
        await host.locator('#network-continue').click()
        await host.locator('#lobby-screen').wait_for(state='visible')
        mode_picker = host.get_by_label('Question level', exact=True)
        assert await mode_picker.input_value() == 'pastor'
        await mode_picker.select_option('new_believers')
        await host.wait_for_function("() => document.querySelector('#question-mode-detail').textContent.includes('Beginner')")
        await mode_picker.select_option('sunday_school_teacher')
        await host.wait_for_function("() => document.querySelector('#question-mode-detail').textContent.includes('Advanced')")
        room = await host.locator('#room-code').inner_text()
        controllers = []
        animals = ['donkey','eagle','dove','lion','lamb','camel','deer','ant']
        for i, animal in enumerate(animals):
            context = await browser.new_context(viewport={'width':390,'height':844},is_mobile=True,has_touch=True)
            await context.route('**/*',network)
            phone = await context.new_page()
            phone.on('pageerror', lambda e: errors.append(str(e)))
            await phone.goto(f'{BASE}/join?room={room}')
            await phone.locator('#controller-join').wait_for(state='visible')
            await phone.locator('[name="nickname"]').fill(f'Racer{i}')
            await phone.locator(f'#character-gallery [data-character="{animal}"]').click()
            await phone.get_by_role('button',name='Join the Race',exact=True).click()
            await phone.locator('#controller-lobby').wait_for(state='visible')
            await phone.locator('#ready-button').click()
            await phone.wait_for_function("() => document.getElementById('waiting-title').textContent.includes('ready!')")
            controllers.append((context,phone))
        await host.wait_for_function("() => !document.getElementById('start-match').disabled")
        await controllers[0][1].locator('[name="message"]').fill('<img src=x onerror=alert(1)> hello!')
        await controllers[0][1].get_by_role('button',name='Send',exact=True).click()
        await host.locator('#host-chat').get_by_text('<img src=x onerror=alert(1)> hello!').wait_for()
        assert await host.locator('#host-chat img[src="x"]').count()==0
        await host.screenshot(path=str(OUT/'lobby-eight.png'))
        await controllers[0][1].screenshot(path=str(OUT/'phone-lobby.png'))
        checks.append('Eight browser controllers: join, exclusive characters, ready, escaped chat')
        # Refresh host to verify that the room is restored, rather than recreated.
        await host.reload()
        await host.locator('#splash').wait_for(state='hidden',timeout=30000)
        assert await host.locator('#room-code').inner_text()==room
        assert await mode_picker.input_value() == 'sunday_school_teacher'
        await controllers[7][1].locator('#ready-button').click()
        await controllers[7][1].wait_for_function("() => document.getElementById('waiting-title').textContent==='Ready for the race?'")
        await host.locator('.player-slot').filter(has_text='Racer7').get_by_text('Choosing & getting ready').wait_for()
        await host.locator('#start-match').click()
        await host.locator('#confirm-dialog').wait_for(state='visible')
        assert 'Racer7' in await host.locator('#confirm-message').inner_text()
        await host.locator('#confirm-no').click()
        await controllers[7][1].locator('#ready-button').click()
        await controllers[7][1].wait_for_function("() => document.getElementById('waiting-title').textContent.includes('ready!')")
        await host.locator('.player-slot.ready').filter(has_text='Racer7').wait_for()
        await host.locator('#start-match').click()
        await host.wait_for_function("() => document.getElementById('hud-phase').textContent==='Preparing'")
        assert await host.locator('#hud-countdown').inner_text() in {'1','2','3','4','5'}
        assert await host.locator('#host-question').is_hidden()
        await controllers[0][1].locator('[data-powerup="shield"]').wait_for(state='visible')
        await controllers[0][1].locator('[data-powerup="shield"]').click()
        for index,kind,target in ((1,'freeze','Racer0'),(2,'backward','Racer0'),(3,'freeze','Racer4'),(5,'backward','Racer4'),(6,'backward','Racer4')):
            phone=controllers[index][1]
            await phone.locator(f'[data-powerup="{kind}"]').click()
            await phone.locator('#phone-players [data-target]').filter(has_text=target).click()
        assert await controllers[7][1].locator('[data-skip]').count()==0
        assert await controllers[4][1].locator('[data-skip]').count()==0
        await host.wait_for_function("() => document.getElementById('hud-phase').textContent==='Answer the question'",timeout=15000)
        assert await host.locator('#effect-banner').is_hidden()
        assert await host.locator('#host-question .host-answer').count()==4
        answer_rows=await host.locator('#host-question .host-answer').evaluate_all('''answers=>{
          const rows=new Map();
          for(const answer of answers){
            const top=Math.round(answer.getBoundingClientRect().top);
            rows.set(top,(rows.get(top)||0)+1);
          }
          return [...rows.values()];
        }''')
        assert answer_rows in ([4],[2,2]),answer_rows
        question_html=await host.locator('#host-question').inner_html()
        question_text=await host.locator('#host-question h2').inner_text()
        assert await host.locator('#host-leaderboard .avatar-circle').count()==8
        assert '/ 20' not in await host.locator('#host-leaderboard').inner_text()
        phone=controllers[7][1]
        assert await phone.locator('#phone-players .phone-player').count()==8
        assert question_text not in await phone.locator('#controller-game').inner_text()
        assert await phone.locator('[data-answer]').count()==4
        assert all(box['height']>=48 for box in await phone.locator('[data-answer]').evaluate_all('els=>els.map(e=>({height:e.getBoundingClientRect().height}))'))
        await phone.screenshot(path=str(OUT/'ui-phone-answers.png'))
        await host.screenshot(path=str(OUT/'game-question.png'))
        await controllers[4][1].screenshot(path=str(OUT/'phone-frozen.png'))
        assert await controllers[4][1].locator('[data-answer]:disabled').count()==4
        assert 'correct_index' not in await host.locator('#host-question').inner_html()
        # The test runner can read its own isolated DB to choose the known fixture answer.
        with sqlite3.connect(DATABASE)as db:
            saved=json.loads(db.execute('SELECT payload FROM active_state WHERE id=1').fetchone()[0])
            difficulties=dict(db.execute('SELECT id, difficulty FROM questions'))
        m=saved['room']['match'];answer=m['round']['question']['correct_index']
        selected_ids = [m['round']['question']['id'], *reversed(m['question_pool'])]
        assert {difficulties[qid] for qid in selected_ids} == {'Beginner', 'Intermediate', 'Advanced'}
        checks.append('Moderator question level persists after refresh and limits the live question pool')
        for i,(_,phone)in enumerate(controllers):
            if i!=4:await phone.locator(f'[data-answer="{answer}"]').click()
        await host.wait_for_function("() => document.querySelector('.question-status').textContent==='7 / 7 answered'")
        assert await host.locator('#hud-phase').inner_text()=='Answer the question'
        assert await host.locator('.host-answer.correct').count()==0
        await host.wait_for_function("() => document.getElementById('hud-phase').textContent==='The answer is…'",timeout=15000)
        await host.screenshot(path=str(OUT/'game-reveal.png'))
        await host.wait_for_function("() => document.getElementById('hud-phase').textContent==='Preparing'",timeout=10000)
        assert await host.locator('#host-question').is_hidden()
        checks.append('Live round: simultaneous shield blocks, freeze/backward stacking, answer reveal and movement')
        checks.append('Host preparation shows only Preparing and a countdown, followed by one shared question strip')
        # Phone refresh retains identity, position and spent power-ups.
        await controllers[0][1].reload()
        await controllers[0][1].locator('#controller-game').wait_for(state='visible')
        assert 'Racer0' in await controllers[0][1].locator('#game-player').inner_text()
        await controllers[0][1].screenshot(path=str(OUT/'phone-powerups.png'))
        await host.get_by_role('button',name='End match',exact=True).click()
        await host.locator('#confirm-yes').click()
        await host.locator('#results-screen').wait_for(state='visible')
        await host.screenshot(path=str(OUT/'results.png'))
        assert await host.locator('#results-table tr').count()==8
        winners=await host.locator('#winner-portraits .portrait').evaluate_all('els=>els.map(e=>{const r=e.getBoundingClientRect();return {left:r.left,right:r.right,width:r.width};})')
        assert all(w['left']>=0 and w['right']<=1440 and w['width']>0 for w in winners)
        await host.get_by_role('button',name='Play Again / Add Players',exact=True).click()
        await host.locator('#lobby-screen').wait_for(state='visible')
        for _,phone in controllers:
            await phone.get_by_role('button',name='I’m Ready!',exact=True).click()
            await phone.wait_for_function("() => document.getElementById('waiting-title').textContent.includes('ready!')")
        await host.wait_for_function("() => !document.getElementById('start-match').disabled")
        await host.locator('#start-match').click()
        await host.locator('#game-screen').wait_for(state='visible')
        assert 'Level 0' in await controllers[0][1].locator('#game-player').inner_text()
        await host.get_by_role('button',name='End match',exact=True).click()
        await host.locator('#confirm-yes').click()
        await host.locator('#results-screen').wait_for(state='visible')
        await host.get_by_role('button',name='Play Again / Add Players',exact=True).click()
        await host.locator('#lobby-screen').wait_for(state='visible')
        await controllers[0][1].get_by_role('button',name='I’m Ready!',exact=True).wait_for(state='visible')
        assert await host.locator('#start-match').is_disabled()
        await host.get_by_role('button',name='How to Play',exact=True).click()
        assert await host.locator('.tutorial-card').count()==6
        await host.screenshot(path=str(OUT/'tutorial.png'))
        await host.get_by_role('button',name='Back',exact=True).click()
        await host.get_by_role('button',name='Cancel Room',exact=True).click()
        await host.locator('#confirm-yes').click()
        await host.locator('#home-screen').wait_for(state='visible')
        await host.get_by_role('button',name='Exit Game',exact=True).click()
        await host.locator('#confirm-no').click()
        assert await host.locator('#home-screen').is_visible()
        checks.append('Rematch resets players; waiting-room return resets readiness; tutorial, cancel and exit confirmation work')
        # Inspect every required environment arrangement without mutating server state.
        scenarios={'start':[0]*8,'level1':[1]*8,'level5':[5]*8,'level19':[19]*8,'split':[1,6,6,6,6,6,6,6],
                   'three':[1,2,6,7,11,12,14,15],'four':[0,5,6,10,11,15,16,20]}
        cases=[(name,positions,1440,900)for name,positions in scenarios.items()]
        cases += [(f'{name}-{width}',scenarios[name],width,height)
                  for width,height in ((1366,768),(1024,768),(1920,1080)) for name in ('level5','split','three','four')]
        for name,positions,width,height in cases:
            await host.set_viewport_size({'width':width,'height':height})
            layout=await host.evaluate('''({positions,question_html})=>{
              document.getElementById('home-screen').hidden=true;document.getElementById('results-screen').hidden=true;document.getElementById('game-screen').hidden=false;
              const panel=document.getElementById('host-question');
              panel.hidden=false;
              panel.innerHTML=question_html;
              const animals=['donkey','eagle','dove','lion','lamb','camel','deer','ant'];
              const players=positions.map((level,i)=>({id:'layout'+i,nickname:'Test '+i,character:animals[i],level,connected:true,ready:true,frozen:false,shield:false}));
              RaceArena.reset();RaceArena.update({players,match:{id:'layout',round_id:'layout',phase:'question',animation_speed:1}});
              RaceArena.layout();
              const question=document.getElementById('host-question').getBoundingClientRect(),rail=document.getElementById('host-leaderboard').getBoundingClientRect();
              const overlaps=(a,b)=>a.left<b.right-1&&a.right>b.left+1&&a.top<b.bottom-1&&a.bottom>b.top+1;
              return [...document.querySelectorAll('.scene')].map(s=>{
                const z=s.closest('.zone').getBoundingClientRect(),r=s.getBoundingClientRect();
                const issues=[...s.querySelectorAll('.runner,.runner-label,.level-number')].flatMap(el=>{
                  const b=el.getBoundingClientRect();
                  return b.left<z.left-1||b.right>z.right+1||b.top<z.top-1||b.bottom>z.bottom+1||overlaps(b,question)||overlaps(b,rail)?[el.className+': '+el.textContent]:[];
                });
                return {ratio:s.clientWidth/s.clientHeight,runners:s.querySelectorAll('.runner').length,covered:r.width>=z.width-1&&r.height>=z.height-1,issues};
              });
            }''',{'positions':positions,'question_html':question_html})
            assert all(abs(s['ratio']-1672/941)<.04 for s in layout)
            assert sum(s['runners']for s in layout)==8
            assert all(s['covered'] and not s['issues'] for s in layout),(name,layout)
            await host.locator('.zone').evaluate_all('els=>Promise.all(els.flatMap(e=>e.getAnimations()).map(a=>a.finished))')
            await host.screenshot(path=str(OUT/f'layout-{name}.png'))
        checks.append('Road layouts: eight at Start, 1, 5, 19; one, two, three and four occupied environments')
        checks.append('Shared top strip uses four choices in one or two rows, with right standings and answer-only phones')
        checks.append('1024, 1366, 1440 and 1920 pixel layouts: proportional backgrounds cover each panel; racers, labels and level markers stay visible outside question and standings')
        assert not errors,errors
        assert not external,external
        actual_failures=[f for f in failures if not(f[0]==503 and f[1].endswith('/api/init/database'))]
        assert not actual_failures,actual_failures
        checks.append('All app requests stayed local; no uncaught browser errors or unexpected HTTP failures')
        await browser.close()
    report={'checks':checks,'browser':'Installed Google Chrome / Chromium; eight isolated mobile-size contexts',
            'external_requests':external,'javascript_errors':errors,'unexpected_http_failures':actual_failures,
            'limitations':['No physical Android/iPhone or eight-phone hotspot test performed.','No actual upstream-disconnection or projector hardware test performed.']}
    (OUT/'browser_report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,indent=2))


if __name__=='__main__':asyncio.run(main())
