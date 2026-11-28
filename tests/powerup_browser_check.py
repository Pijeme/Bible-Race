"""Real Socket.IO/controller QA with an isolated database and controlled clock.

No test hooks or fixture endpoints are added to the production application.
Run with the optional development dependencies and installed Google Chrome.
"""
import asyncio
import json
import logging
import sys
import threading
import time
from pathlib import Path

from playwright.async_api import async_playwright, expect

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from app import create_app

OUT=ROOT/'test-results'
BASE='http://127.0.0.1:8879'


class Clock:
    value=time.time()
    def __call__(self):return self.value


async def main():
    OUT.mkdir(exist_ok=True)
    clock=Clock()
    database=OUT/f'powerup-{time.time_ns()}.db'
    app,io=create_app(database,testing=True,clock=clock)
    app.config['RUNNING_PORT']=8879
    logging.getLogger('werkzeug').setLevel(logging.ERROR)
    threading.Thread(target=lambda:io.run(app,host='0.0.0.0',port=8879,
                     allow_unsafe_werkzeug=True,use_reloader=False,log_output=False),daemon=True).start()
    runtime=app.extensions['race']

    def broadcast():
        with runtime.lock:
            for sid,client in list(runtime.clients.items()):
                io.emit('state_snapshot',runtime.engine.snapshot(client.get('pid'),client['operator']),to=sid)

    def advance():
        with runtime.lock:
            clock.value=runtime.engine.match['phase_deadline']
            assert runtime.engine.tick()
            broadcast()

    errors=[];seen=[];difficulties=[]
    async with async_playwright()as p:
        browser=await p.chromium.launch(executable_path=r'C:\Program Files\Google\Chrome\Application\chrome.exe',headless=True)
        host=await browser.new_page(viewport={'width':1440,'height':900})
        host.on('pageerror',lambda e:errors.append(str(e)))
        key=(ROOT/'data/.operator-key').read_text(encoding='ascii').strip()
        await host.goto(f'{BASE}/operator?key={key}')
        await host.locator('#splash').wait_for(state='hidden',timeout=45000)
        await host.get_by_role('button',name='Host Game',exact=True).click()
        await host.locator('#network-yes').click()
        await host.locator('#confirm-yes').click()
        await host.wait_for_function("() => !document.getElementById('network-continue').disabled")
        await host.locator('#network-test summary').click()
        await host.wait_for_function("() => document.getElementById('network-test-status').textContent.includes('game is listening')",timeout=15000)
        await host.wait_for_function("() => document.getElementById('network-test-qr').complete && document.getElementById('network-test-qr').naturalWidth > 0")
        # Exercise UI feedback without requesting real Windows elevation in QA.
        await host.route('**/api/system/firewall',lambda route:route.fulfill(status=400,content_type='application/json',body=json.dumps({'ok':False,'error':'Windows administrator approval was cancelled.'})))
        await host.locator('#repair-network').click()
        await host.wait_for_function("() => document.getElementById('network-repair-status').textContent.includes('cancelled')")
        assert await host.locator('#repair-network').is_enabled()
        await host.unroute('**/api/system/firewall')
        await host.route('**/api/system/firewall',lambda route:route.fulfill(status=200,content_type='application/json',body=json.dumps({'ok':True,'port':8879,'scope':'LocalSubnet'})))
        await host.locator('#repair-network').click()
        await host.wait_for_function("() => document.getElementById('network-repair-status').textContent.includes('allowed on game port 8879')")
        await host.screenshot(path=str(OUT/'wifi-connection-test.png'))
        await host.locator('#network-continue').click()
        await host.locator('#lobby-screen').wait_for(state='visible')
        code=await host.locator('#room-code').inner_text()
        controllers=[]
        for name,animal in(('Donkey','donkey'),('Ant','ant'),('Lion','lion')):
            ctx=await browser.new_context(viewport={'width':390,'height':844},is_mobile=True,has_touch=True)
            phone=await ctx.new_page();phone.on('pageerror',lambda e:errors.append(str(e)))
            await phone.add_init_script("window.pulses=[];navigator.vibrate=pattern=>{window.pulses.push(pattern);return true;}")
            await phone.goto(f'{BASE}/join'if not controllers else f'{BASE}/join?room={code}')
            await phone.locator('#controller-join').wait_for(state='visible')
            assert await phone.locator('[name="room_code"]').input_value()==code
            await phone.locator('[name="nickname"]').fill(name)
            await phone.locator(f'#character-gallery [data-character="{animal}"]').click()
            await phone.get_by_role('button',name='Join the Race',exact=True).click()
            await phone.locator('#controller-lobby').wait_for(state='visible')
            await phone.locator('#ready-button').click()
            controllers.append(phone)
        await host.wait_for_function("() => !document.getElementById('start-match').disabled")
        await host.locator('#start-match').click()
        await host.locator('#game-screen').wait_for(state='visible')
        assert await host.locator('#hud-phase').inner_text()=='Preparing'
        assert await host.locator('#hud-countdown').inner_text()=='5'
        assert await host.locator('#host-question').is_hidden()
        engine=runtime.engine
        # A real boundary crossing plus a correct answer ends at the same level:
        # the renderer must still visibly visit the intermediate environment.
        with runtime.lock:
            engine._transaction('qa_positions',lambda:[player.update(level=6)for player in engine.room['players']])
            broadcast()
        ids=[p['id']for p in engine.room['players']]

        async def power(index,kind,target=None):
            phone=controllers[index]
            await phone.locator(f'[data-powerup="{kind}"]').click()
            if target is not None:
                await expect(phone.locator('#phone-players [data-target]')).to_have_count(len(controllers)-1)
                await phone.locator('#phone-players [data-target]').filter(has_text=target).click()
                await expect(phone.locator('[data-outcome="Targeted"]')).to_contain_text(target)
            await phone.wait_for_function("() => document.getElementById('phone-status').textContent.includes('Choice locked')")

        async def leave_unselected(index):
            assert await controllers[index].locator('[data-skip]').count()==0
            assert ids[index]not in engine.match['round']['choices']

        async def wait_for_powerup_window():
            await controllers[0].wait_for_function("() => document.getElementById('phone-status').textContent==='Choose a power-up or wait'")

        async def assert_player_effects(index, *effects):
            pid=ids[index]
            for selector in (f'.runner[data-id="{pid}"]', f'.standing[data-player-id="{pid}"]'):
                player=host.locator(selector)
                await expect(player).to_be_visible()
                await expect(player.locator('.effect-icon')).to_have_count(len(effects))
                for effect in effects:
                    icon=player.locator(f'img.effect-icon[data-effect="{effect}"]')
                    await expect(icon).to_be_visible()
                    await expect(icon).to_have_attribute('src',f'/static/assets/powerups/icons/{effect}_icon.webp')

        async def select_answer(index, choice):
            phone=controllers[index]
            await phone.locator(f'[data-answer="{choice}"]').click()
            await phone.locator(f'[data-answer="{choice}"].selected').wait_for(state='visible')
            assert await phone.locator('[data-answer].selected').count()==1

        async def answer_round(frozen=(), check_change=False):
            q=engine.match['round']['question'];seen.append(q['id']);difficulties.append(q['difficulty'])
            correct=q['correct_index']
            other=(correct+1)%4
            for index in range(len(controllers)):
                if index not in frozen:
                    await select_answer(index, other if check_change and index==0 else correct)
            answered=len(controllers)-len(frozen)
            await host.wait_for_function("label=>document.querySelector('.question-status').textContent===label", arg=f'{answered} / {answered} answered')
            assert engine.match['phase']=='question'
            assert await host.locator('.host-answer.correct').count()==0

            if check_change:
                phone=controllers[0]
                await phone.get_by_text('Answer saved. You can change it until time runs out.',exact=True).wait_for(state='visible')
                assert await phone.locator(f'[data-answer="{correct}"]').is_enabled()
                await select_answer(0,correct)
                assert engine.match['round']['answers'][ids[0]]['choice']==correct
                assert len(engine.match['round']['answers'])==answered

                # Hold the phase update to exercise the phone's timer at the deadline.
                with runtime.lock:
                    clock.value=engine.match['phase_deadline']
                    broadcast()
                await phone.wait_for_function("() => document.getElementById('phone-timer').textContent==='0' && document.querySelectorAll('[data-answer]:disabled').length===4")
                assert engine.match['phase']=='question'

                # Send one late change through a second controller connection.
                # The server must reject it even if a phone still sends a request.
                packet={'match_id':engine.match['id'],'round_id':engine.match['round']['id'],'choice':other}
                result=await phone.evaluate('''packet=>new Promise((resolve,reject)=>{
                  const socket=io({forceNew:true,auth:{token:localStorage.getItem('bible-race-token')},timeout:3000});
                  socket.once('connect_error',error=>{socket.disconnect();reject(error);});
                  socket.once('connect',()=>socket.timeout(3000).emit('submit_answer',packet,(error,result)=>{
                    socket.disconnect();
                    if(error)reject(error);else resolve(result);
                  }));
                })''',packet)
                assert result['ok'] is False,result
                assert engine.match['round']['answers'][ids[0]]['choice']==correct
            else:
                advance()
            await host.wait_for_function("() => document.getElementById('hud-phase').textContent==='The answer is…'")

        await power(1,'backward','Donkey');await leave_unselected(0);await leave_unselected(2)
        assert await controllers[0].locator('#phone-attack-warning').is_hidden()
        await expect(host.locator('#game-screen .effect-icon')).to_have_count(0)
        advance()
        await controllers[0].locator('#phone-attack-warning').wait_for(state='visible')
        assert 'Ant'in await controllers[0].locator('#phone-attack-warning').inner_text()
        await expect(controllers[1].locator('[data-outcome="Hit"]')).to_contain_text('Donkey')
        await expect(controllers[0].locator('.phone-player').first).to_contain_text('Donkey')
        await expect(controllers[0].locator('.phone-player').nth(1)).to_contain_text('Level 6')
        assert await controllers[0].locator('body.under-backward').count()==1
        assert await controllers[0].evaluate('window.pulses')==[150]
        assert engine.match['phase']=='effects' and engine.player(ids[0])['level']==5
        assert await host.locator('#hud-phase').inner_text()=='Preparing'
        assert await host.locator('#host-question').is_hidden()
        assert await host.locator('#effect-banner').is_hidden()
        await assert_player_effects(0,'backward')
        await assert_player_effects(1)
        runner=host.locator(f'.runner[data-id="{ids[0]}"]')
        await host.wait_for_function("() => JSON.parse(document.querySelector('.runner[data-id=\""+ids[0]+"\"]').dataset.movementPath||'{}').stage==='attack'")
        assert json.loads(await runner.get_attribute('data-movement-path'))=={'stage':'attack','from':6,'to':5}
        assert await runner.evaluate("el => el.parentElement.id==='arena-motion' && !el.closest('.scene')")
        await runner.evaluate('el=>el.getAnimations().forEach(a=>{a.pause();a.currentTime=1300;})')
        await host.screenshot(path=str(OUT/'backward-activation-movement.png'))
        advance()
        await controllers[0].locator('[data-answer="0"]').wait_for(state='visible')
        assert 'Backward'in await controllers[0].locator('#phone-attack-warning').inner_text()
        await assert_player_effects(0,'backward')
        await controllers[0].screenshot(path=str(OUT/'backward-warning.png'))
        await answer_round(check_change=True)
        assert 'Level 6 → 5'in await controllers[0].locator('#phone-attack-warning').inner_text()
        advance() # reveal -> movement
        runner=host.locator(f'.runner[data-id="{ids[0]}"]')
        await host.wait_for_function("() => JSON.parse(document.querySelector('.runner[data-id=\""+ids[0]+"\"]').dataset.movementPath||'{}').stage==='answer'")
        path=json.loads(await runner.get_attribute('data-movement-path'))
        assert path=={'stage':'answer','from':5,'to':6}
        frames=await runner.evaluate('el=>el.getAnimations().flatMap(a=>a.effect.getKeyframes())')
        assert not any(abs(frame.get('offset',0)-.38)<.001 for frame in frames)
        assert await runner.evaluate("el => el.parentElement.id==='arena-motion' && !el.closest('.scene')")
        assert await host.locator('.zone[data-zone="0"]').count()==1
        assert await host.locator('.zone[data-zone="1"]').count()==1
        await runner.evaluate('el=>el.getAnimations().forEach(a=>{a.pause();a.currentTime=1100;})')
        await host.screenshot(path=str(OUT/'backward-answer-movement.png'))
        assert engine.player(ids[0])['level']==6
        advance() # movement -> next power-up window
        await wait_for_powerup_window()
        assert await controllers[0].locator('#phone-attack-warning').is_hidden()
        await expect(host.locator('#game-screen .effect-icon')).to_have_count(0)

        await power(0,'shield');await power(2,'backward','Donkey');await leave_unselected(1)
        advance();advance()
        await controllers[0].locator('[data-answer="0"]').wait_for(state='visible')
        assert 'No backward penalty'in await controllers[0].locator('#phone-attack-warning').inner_text()
        assert 'protected'in await controllers[0].locator('#phone-attack-warning').get_attribute('class')
        await expect(controllers[2].locator('[data-outcome="Blocked"]')).to_contain_text('Donkey')
        assert await controllers[0].evaluate('window.pulses')==[150]
        await assert_player_effects(0,'shield')
        await assert_player_effects(2)
        await answer_round();advance();advance()
        await wait_for_powerup_window()

        await power(0,'backward','Lion');await power(1,'freeze','Lion');await leave_unselected(2)
        lion=controllers[2]
        frozen_notice=lion.locator('#phone-attack-warning.freeze-notice')
        advance() # power-up activation
        await expect(frozen_notice.get_by_text('You’ve been frozen!',exact=True)).to_be_visible()
        await expect(frozen_notice).to_contain_text('Backward')
        await expect(lion.locator('body.under-freeze .phone-freeze-badge img')).to_have_attribute('src', '/static/assets/characters/lion/lion_frozen.webp')
        assert await lion.evaluate('window.pulses')==[[80,50,80]]
        await assert_player_effects(2,'freeze','backward')
        await assert_player_effects(0)
        await assert_player_effects(1)
        advance() # question
        await expect(lion.locator('[data-answer]:disabled')).to_have_count(4)
        await expect(frozen_notice.get_by_text('You’ve been frozen!',exact=True)).to_be_visible()
        await lion.screenshot(path=str(OUT/'backward-and-freeze-warning.png'))
        await host.screenshot(path=str(OUT/'freeze-effects-host.png'))
        await answer_round(frozen=(2,))
        await expect(lion.locator('#phone-status')).to_have_text('Answer reveal')
        await expect(lion.locator('.phone-freeze-badge')).to_be_visible()
        await assert_player_effects(2,'freeze','backward')
        advance() # movement
        await expect(lion.locator('#phone-status')).to_have_text('Your racer is on the move')
        await expect(lion.locator('.phone-freeze-badge')).to_be_visible()
        await assert_player_effects(2,'freeze','backward')
        advance() # next round
        await expect(frozen_notice).to_be_hidden()
        await expect(host.locator('#game-screen .effect-icon')).to_have_count(0)
        assert engine.player(ids[2])['unanswered']==0
        await expect(lion.locator('[data-powerup="shield"]')).to_be_enabled()
        await power(2,'shield')

        for round_number in (4,5):
            await wait_for_powerup_window()
            for i in (0,1):await leave_unselected(i)
            if round_number==5:await leave_unselected(2)
            advance();advance()
            await controllers[0].locator('[data-answer="0"]').wait_for(state='visible')
            await answer_round()
            refreshed=controllers[0].locator('#powerup-inventory .refreshed')
            await expect(refreshed).to_have_count(int(round_number==5))
            if round_number==5:
                await expect(refreshed).to_contain_text('Refreshed!')
                await expect(refreshed).to_be_disabled()
                assert await refreshed.locator('img').evaluate("icon=>getComputedStyle(icon).animationName")=='powerup-shine'
                await controllers[0].screenshot(path=str(OUT/'powerup-refreshed.png'))
            advance();advance()
        await expect(refreshed).to_be_enabled()
        assert len(seen)==len(set(seen))==5
        assert set(difficulties)=={'Beginner','Intermediate','Advanced','Expert','Master'}
        # The track must stay steady while the question appears and the answer
        # is revealed. A wrong answer still needs a visible step down the road.
        await wait_for_powerup_window()
        with runtime.lock:
            engine._transaction('qa_wrong_answer',lambda:[player.update(level=5) for player in engine.room['players']])
            engine.match['round']['question']=dict(engine.question_catalog['QB-SHOUP-1275'])
            engine.match['round']['question']['explanation']='Paul says that eloquent speech without love amounts to noise. ' + 'Movement regression fixture. ' * 80
            broadcast()
        level_marker=host.locator('.zone[data-zone="0"] .level-number[data-level="5"]')
        await level_marker.wait_for(state='visible')
        preparing_position=await level_marker.bounding_box()
        await host.screenshot(path=str(OUT/'game-preparing.png'))
        advance();advance()
        await controllers[0].locator('[data-answer="0"]').wait_for(state='visible')
        panel=host.locator('#host-question')
        await panel.wait_for(state='visible')
        question_position=await level_marker.bounding_box()
        assert all(abs(question_position[key]-preparing_position[key])<1 for key in ('x','y'))
        assert await panel.locator('.host-answers').evaluate("el=>getComputedStyle(el).gridTemplateColumns.split(' ').length")==4
        await host.screenshot(path=str(OUT/'game-question-compact.png'))
        assert '1 Corinthians 13:1 (NIV)' in await panel.locator('h2').inner_text()
        assert 'charity' not in await panel.locator('.host-answers').inner_text()
        correct=engine.match['round']['question']['correct_index']
        for i in (0,1):
            await select_answer(i,(correct+1)%4 if i==0 else correct)
        advance()
        reveal=host.locator('#round-reveal')
        await expect(reveal).to_be_visible()
        await expect(panel).to_be_hidden()
        await expect(reveal.locator('.round-reference')).to_have_text(engine.match['round']['question']['reference'])
        reveal_position=await level_marker.bounding_box()
        assert all(abs(reveal_position[key]-question_position[key])<1 for key in ('x','y'))
        await expect(reveal.locator('h2')).to_have_text(f"{'ABCD'[correct]}. Love")
        await expect(reveal.get_by_role('img',name='Victory trophy')).to_be_visible()
        await expect(reveal.locator('.round-answer-panel p')).to_have_text('Paul says that eloquent speech without love amounts to noise.')
        await expect(reveal.locator('.round-winners img')).to_have_attribute('src','/static/assets/characters/ant/ant_happy.webp')
        await expect(reveal.locator('.round-misses img[src$="_sad.webp"]')).to_have_count(2)
        await expect(reveal.locator('.round-misses')).to_contain_text('No answer')
        await expect(lion.locator('#game-player')).to_contain_text('1/3')
        await host.screenshot(path=str(OUT/'round-answer-reveal.png'))
        assert 'Back one level' in await controllers[0].locator('#phone-content').inner_text()
        advance()
        runner=host.locator(f'.runner[data-id="{ids[0]}"]')
        await host.wait_for_function("() => JSON.parse(document.querySelector('.runner[data-id=\""+ids[0]+"\"]').dataset.movementPath||'{}').stage==='answer'")
        assert engine.player(ids[0])['level']==4
        displacement=await runner.evaluate('''el=>{
          const animation=el.getAnimations()[0];animation.pause();animation.currentTime=0;
          const start=el.getBoundingClientRect().top;animation.currentTime=animation.effect.getTiming().duration;
          return el.getBoundingClientRect().top-start;
        }''')
        assert displacement>1, f'Wrong answer should move down the road, actual displacement: {displacement}'
        await expect(panel).to_be_hidden()
        await expect(reveal).to_be_hidden()
        await host.screenshot(path=str(OUT/'wrong-answer-step.png'))
        await controllers[0].screenshot(path=str(OUT/'wrong-answer-phone.png'))
        await host.set_viewport_size({'width':1024,'height':768})
        advance()
        await wait_for_powerup_window()
        with runtime.lock:
            engine._transaction('qa_finish',lambda:engine.player(ids[0]).update(level=19))
            engine.match['round']['question']=dict(engine.question_catalog['QB-BELL-GENESIS-0002'])
            broadcast()
        advance();advance()
        await panel.wait_for(state='visible')
        answers=panel.locator('.host-answers')
        assert await answers.evaluate("el=>getComputedStyle(el).gridTemplateColumns.split(' ').length")==2
        await host.screenshot(path=str(OUT/'game-question-long-choices.png'))
        dimensions=await panel.evaluate('''el=>({height:el.clientHeight, content:el.scrollHeight,
            options:[...el.querySelectorAll('.host-answer-text')].map(node=>({height:node.offsetHeight,width:node.offsetWidth}))})''')
        assert dimensions['content']<=dimensions['height']+1,dimensions
        correct=engine.match['round']['question']['correct_index']
        for i in (0,1):
            await select_answer(i,correct)
        advance()
        cards=reveal.locator('.round-winners .round-racer')
        await expect(cards).to_have_count(2)
        boxes=[await card.bounding_box() for card in await cards.all()]
        assert boxes[0]['y']==boxes[1]['y'] and boxes[0]['width']==boxes[1]['width']
        assert boxes[0]['x']+boxes[0]['width']<boxes[1]['x']
        assert await cards.locator('.winner-portrait').evaluate_all(
            "portraits => portraits.every(p => p.offsetHeight < p.querySelector('img').offsetHeight * .68)")
        await host.screenshot(path=str(OUT/'round-reveal-two-correct.png'))
        advance() # final answer movement reaches Level 20
        assert engine.player(ids[0])['level']==20
        assert await host.locator('#finish-gate').is_hidden()
        advance() # gate walk starts after the final move
        gate=host.locator('#finish-gate')
        await expect(gate).to_be_visible()
        await expect(gate.locator('.gate-walker img')).to_have_count(1)
        await expect(gate.locator('.gate-walker img')).to_have_attribute('alt','Donkey')
        await expect(host.locator('.game-hud')).to_be_hidden()
        await expect(host.locator('#host-leaderboard')).to_be_hidden()
        await expect(host.locator('#host-question')).to_be_hidden()
        walk=await gate.locator('.gate-walker').evaluate('''el=>{
          const animation=el.getAnimations().find(a=>a.animationName==='walk-to-gate');
          animation.pause();animation.currentTime=0;
          const start=el.getBoundingClientRect();
          animation.currentTime=animation.effect.getTiming().duration;
          const end=el.getBoundingClientRect();
          animation.currentTime=animation.effect.getTiming().duration*.5;
          return {distance:start.bottom-end.bottom,scale:end.width/start.width};
        }''')
        assert walk['distance']>200 and .4<walk['scale']<.5,walk
        await host.screenshot(path=str(OUT/'level-20-gate-walk.png'))
        advance()
        await expect(host.locator('#results-screen')).to_be_visible()
        assert engine.match['reason']=='finish_line'
        assert engine.match['winners']==[ids[0]]
        await host.reload()
        await host.locator('#splash').wait_for(state='hidden',timeout=45000)
        await expect(host.locator('#home-screen')).to_be_visible()
        broadcast()
        await expect(host.locator('#results-screen')).to_be_hidden()
        assert not errors,errors
        await browser.close()
    report={'checks':['Backward warning stays visible during effects, question, reveal and movement',
                      'Backward moves Level 6 -> 5 at activation before the question; the answer phase only moves 5 -> 6',
                      'No Skip button: leaving power-ups unselected preserves inventory',
                      'The question stays open after everyone answers, the phone highlights a changed choice, and a late change is rejected',
                      'Game listens on the selected Wi-Fi LAN address and exposes an independent phone connection test',
                      'Warning clears in the next power-up window',
                      'The fifth correct answer makes one spent power-up shine and re-enables it in the next selection window',
                      'Shield shows a blocked warning with no backward penalty',
                      'Frozen phone warning stays visible from activation through movement and disables answers',
                      'The host shows the correct power-up icons on the racer and in standings, including stacked effects and Shield blocks',
                      'Host shows Preparing for power-up selection and effects, with no banners',
                      'Round reveal hides the question and shows the letter, answer, and explanation with separate cropped portraits for correct racers',
                      'Two correct racers get equal side-by-side celebration cards',
                      'Phone attack themes show the frozen character or a compact Backward warning; applied attacks request vibration',
                      'Reopening a completed match lands on the main menu',
                      'Short choices fit one row, and long choices fit two at 1024x768 without scrolling',
                      'Wrong-answer animation moves down from Level 5 to 4, with explicit phone feedback',
                      'Level 20 opens a gate scene with only the winning avatar approaching the gate, followed by results',
                      'A real game round loads the updated NIV 1 Corinthians 13:1 question with Love instead of Charity',
                      'Firewall repair UI handles Windows cancellation and completion (mocked; no elevation during browser QA)',
                      'First five rounds include all five difficulties without repeated IDs'],
            'javascript_errors':errors,'difficulty_order':difficulties,
            'database':database.name,'physical_phones_tested':False}
    (OUT/'powerup_report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,indent=2))


if __name__=='__main__':asyncio.run(main())
