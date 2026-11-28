from concurrent.futures import ThreadPoolExecutor
import json

import pytest

from config import MATCH_SECONDS
from database import Store
from game_engine import GameEngine, GameError
from conftest import running, room, payload, question, finish_round


def test_restart_preserves_players_and_resets_race_atomically(engine, clock):
    players = running(engine)
    old_match = engine.match['id']
    engine.player(players[0])['level'] = 4
    engine.connection(players[1], False)
    with pytest.raises(GameError, match='reconnect'):
        engine.act('restart_match')
    assert engine.match['id'] == old_match and engine.player(players[0])['level'] == 4
    engine.connection(players[1], True)
    engine.act('restart_match')
    assert engine.match['id'] != old_match and engine.match['round_number'] == 1
    assert [p['id'] for p in engine.room['players']] == players
    assert all(p['level'] == 0 and all(p['inventory'].values()) for p in engine.room['players'])


@pytest.mark.parametrize('count', [2, 8])
def test_complete_match_to_level_twenty(engine, clock, count):
    players = running(engine, count)
    questions = set()
    for _ in range(20):
        question(engine, clock)
        r = engine.match['round']
        assert r['question']['id'] not in questions
        questions.add(r['question']['id'])
        answer = r['question']['correct_index']
        for pid in players:
            engine.act('submit_answer', payload(engine, choice=answer), pid)
        assert engine.match['phase'] == 'question'
        finish_round(engine, clock)
    assert engine.room['status'] == 'finished'
    assert engine.match['winners'] == players
    assert all(p['level'] == 20 and p['correct'] == 20 for p in engine.room['players'])
    assert engine.match['reason'] == 'finish_line'


def test_correct_wrong_and_minimum(engine, clock):
    players = running(engine)
    question(engine, clock)
    correct = engine.match['round']['question']['correct_index']
    engine.act('submit_answer', payload(engine, choice=correct), players[0])
    engine.act('submit_answer', payload(engine, choice=(correct+1)%4), players[1])
    finish_round(engine, clock)
    assert [p['level'] for p in engine.room['players']] == [1, 0]


@pytest.mark.parametrize('level', [0,1,5,6,10,11,15,16,19])
def test_wrong_answer_moves_back_one_level_once(engine,clock,level):
    a,b=running(engine)
    engine.player(a)['level']=engine.player(b)['level']=level
    question(engine,clock)
    correct=engine.match['round']['question']['correct_index']
    engine.act('submit_answer',payload(engine,choice=(correct+1)%4),a)
    engine.act('submit_answer',payload(engine,choice=correct),b)
    clock.value = engine.match['phase_deadline']
    assert engine.tick()
    result=next(r for r in engine.match['round']['results'] if r['player_id']==a)
    assert result['status']=='wrong' and result['after_attack']==level and result['to']==max(0,level-1)
    finish_round(engine,clock)
    assert engine.player(a)['level']==max(0,level-1)
    assert engine.player(a)['wrong']==1


def test_invalid_stale_and_late_answers_rejected(engine, clock):
    a, b = running(engine)
    question(engine, clock)
    packet = payload(engine, choice=0)
    engine.act('submit_answer', packet, a)
    with pytest.raises(GameError, match='Choose A, B, C or D'):
        engine.act('submit_answer', dict(packet, choice=4), a)
    assert engine.snapshot(a)['me']['answer']['choice'] == 0
    with pytest.raises(GameError):
        engine.act('submit_answer', dict(packet, round_id='old'), b)
    clock.value = engine.match['phase_deadline']
    with pytest.raises(GameError):
        engine.act('submit_answer', packet, b)
    engine.tick()
    assert len(engine.match['round']['answers']) == 1


def test_only_latest_answer_is_scored_at_deadline(engine, clock, store):
    a, b = running(engine)
    question(engine, clock)
    match = engine.match
    round_id = match['round']['id']
    deadline = match['phase_deadline']
    correct = match['round']['question']['correct_index']
    wrong = (correct + 1) % 4
    engine.act('submit_answer', payload(engine, choice=wrong), a)
    engine.act('submit_answer', payload(engine, choice=correct), b)

    clock.value = deadline - 0.5
    assert not engine.tick()
    assert match['phase'] == 'question'
    assert 'correct_index' not in engine.snapshot(a)['room']['match']['question']
    engine.act('submit_answer', payload(engine, choice=correct), a)
    engine.act('submit_answer', payload(engine, choice=wrong), b)
    assert match['phase_deadline'] == deadline
    assert engine.snapshot(a)['me']['answer']['choice'] == correct
    assert engine.snapshot(b)['me']['answer']['choice'] == wrong
    assert engine.snapshot(a)['room']['match']['answered_count'] == 2
    assert store.load()['room']['match']['round']['answers'][a]['choice'] == correct

    clock.value = deadline
    with pytest.raises(GameError, match='submission window has closed'):
        engine.act('submit_answer', payload(engine, choice=wrong), a)
    assert engine.tick()
    assert engine.match['phase'] == 'reveal'
    assert not engine.tick()
    assert (engine.player(a)['correct'], engine.player(a)['wrong']) == (1, 0)
    assert (engine.player(b)['correct'], engine.player(b)['wrong']) == (0, 1)
    with store.connect() as db:
        rows = db.execute('SELECT player_id, choice, submitted_at, correct FROM answers WHERE round_id=?', (round_id,))
        assert {row['player_id']: (row['choice'], row['submitted_at'], row['correct']) for row in rows} == {
            a: (correct, deadline - 0.5, 1),
            b: (wrong, deadline - 0.5, 0),
        }


def test_private_correct_answer_and_powerup_selections(engine, clock):
    a, b = running(engine)
    engine.act('powerup_selected', payload(engine, type='shield'), a)
    for pid in (None, b):
        snapshot = json.dumps(engine.snapshot(pid))
        assert 'correct_index' not in snapshot
        assert 'explanation' not in snapshot
        assert 'token_hash' not in snapshot
        assert 'question_pool' not in snapshot
        assert 'choices' not in snapshot
    assert engine.snapshot(a)['me']['choice']['type'] == 'shield'
    assert engine.snapshot(b)['room']['players'][0]['shield'] is False
    question(engine, clock)
    assert 'correct_index' not in json.dumps(engine.snapshot(a))
    clock.value = engine.match['phase_deadline']
    engine.tick()
    assert 'correct_index' in json.dumps(engine.snapshot(a))


def test_shield_blocks_multiple_freeze_and_backward_attacks(engine, clock):
    a, b, c, d = running(engine, 4)
    engine.player(a)['level'] = 5
    for pid, power, target in ((b,'freeze',a),(c,'backward',a),(d,'backward',a),(a,'shield',a)):
        engine.act('powerup_selected', payload(engine, type=power, target=target), pid)
    question(engine, clock)
    assert engine.player(a)['shield']
    assert not engine.player(a)['frozen']
    assert engine.player(a)['backward'] == 0
    assert sum(e['blocked'] for e in engine.match['round']['effects']) == 3
    correct = engine.match['round']['question']['correct_index']
    for pid in (a,b,c,d):
        engine.act('submit_answer', payload(engine, choice=correct), pid)
    finish_round(engine, clock)
    assert engine.player(a)['level'] == 6
    assert not engine.player(a)['shield']
    assert not engine.player(a)['inventory']['shield']
    assert not engine.player(b)['inventory']['freeze']
    with pytest.raises(GameError):
        engine.act('powerup_selected', payload(engine, type='shield'), a)


def test_freeze_stacks_with_backward_and_does_not_count_unanswered(engine, clock):
    a,b,c,d = running(engine, 4)
    engine.player(a)['level'] = 5
    for pid,power in ((b,'freeze'),(c,'backward'),(d,'backward')):
        engine.act('powerup_selected', payload(engine,type=power,target=a),pid)
    question(engine, clock)
    with pytest.raises(GameError):
        engine.act('submit_answer',payload(engine,choice=0),a)
    for pid in (b,c,d):
        engine.act('submit_answer',payload(engine,choice=0),pid)
    assert engine.match['phase']=='question'
    finish_round(engine,clock)
    assert engine.player(a)['level']==3
    assert engine.player(a)['unanswered']==0
    assert not engine.player(a)['frozen']
    engine.act('powerup_selected',payload(engine,type='shield'),a)
    assert engine.snapshot(a)['me']['choice']['type']=='shield'


def test_start_requires_confirmation_of_exact_unready_players(engine,clock):
    players = room(engine, 3)
    engine.act('player_ready', {'ready': False}, players[2])
    with pytest.raises(GameError, match='Confirm'):
        engine.act('start_match')
    with pytest.raises(GameError, match='Confirm'):
        engine.act('start_match', {'exclude_players': [players[0]]})
    engine.act('start_match', {'exclude_players': [players[2]]})
    assert [p['id'] for p in engine.room['players']] == players[:2]
    assert engine.authenticate('invalid') is None
    engine.end_match()
    engine.act('return_lobby')
    assert len(engine.room['players']) == 2
    joined = engine.act('join_room', {'room_code':engine.room['code'], 'nickname':'New',
                                      'character':'dove'})
    assert joined['player_id'] not in players


def test_attack_clamps_before_correct_answer_movement(engine, clock):
    a,b = running(engine)
    engine.act('powerup_selected',payload(engine,type='backward',target=a),b)
    question(engine,clock)
    correct=engine.match['round']['question']['correct_index']
    for pid in (a,b):
        engine.act('submit_answer',payload(engine,choice=correct),pid)
    finish_round(engine,clock)
    assert engine.player(a)['level']==1


def test_all_players_frozen_does_not_stall(engine, clock):
    a,b=running(engine)
    for pid,target in ((a,b),(b,a)):
        engine.act('powerup_selected',payload(engine,type='freeze',target=target),pid)
    question(engine,clock)
    assert engine.match['phase']=='reveal'
    assert all(p['unanswered']==0 for p in engine.room['players'])
    finish_round(engine,clock)
    assert engine.match['phase']=='powerups'


def test_invalid_and_repeated_powerup_choices(engine, clock):
    a,b=running(engine)
    for target in (a,'unknown'):
        with pytest.raises(GameError):
            engine.act('powerup_selected',payload(engine,type='freeze',target=target),a)
    engine.act('powerup_selected',payload(engine,type='freeze',target=b),a)
    with pytest.raises(GameError):
        engine.act('powerup_selected',payload(engine,type='shield'),a)
    clock.add(5)
    with pytest.raises(GameError):
        engine.act('powerup_selected',payload(engine,type='shield'),b)


def test_timeout_resolves_submitted_answers_and_tiebreaks(engine, clock):
    a,b=running(engine)
    engine.player(a)['level']=engine.player(b)['level']=7
    question(engine,clock)
    correct=engine.match['round']['question']['correct_index']
    engine.act('submit_answer',payload(engine,choice=correct),a)
    clock.value=engine.match['deadline']
    with pytest.raises(GameError):
        engine.act('submit_answer',payload(engine,choice=correct),b)
    engine.tick()
    finish_round(engine,clock)
    assert engine.room['status']=='finished'
    assert engine.match['winners']==[a]
    assert engine.player(a)['level']==8
    assert engine.player(b)['unanswered']==1
    assert engine.match['reason']=='time_limit'


@pytest.mark.parametrize('stats,expected', [
    ([(10,2,0),(10,1,0)],[0]),
    ([(10,2,1),(10,2,0)],[1]),
    ([(10,2,0),(10,2,0)],[0,1]),
    ([(9,20,0),(10,0,9)],[1]),
])
def test_tie_breakers(engine,clock,stats,expected):
    ids=running(engine)
    for pid,(level,correct,unanswered)in zip(ids,stats):
        engine.player(pid).update(level=level,correct=correct,unanswered=unanswered)
    clock.value=engine.match['deadline'];engine.tick()
    assert engine.match['winners']==[ids[i]for i in expected]


def test_reconnect_and_process_restore_preserve_state(engine,store,clock):
    a,b=running(engine)
    engine.act('powerup_selected',payload(engine,type='shield'),a)
    question(engine,clock)
    engine.act('submit_answer',payload(engine,choice=0),a)
    engine.act('submit_answer',payload(engine,choice=1),a)
    engine.connection(a,False)
    restored=GameEngine(store,clock)
    assert not restored.player(a)['connected']
    assert restored.player(a)['inventory']['shield'] is False
    assert restored.match['round']['answers'][a]['choice']==1
    assert restored.match['round']['id']==engine.match['round']['id']
    restored.connection(a,True)
    assert restored.snapshot(a)['me']['answer']['choice']==1
    restored.act('submit_answer',payload(restored,choice=2),a)
    assert restored.snapshot(a)['me']['answer']['choice']==2


def test_simultaneous_character_claims_only_one_succeeds(engine):
    engine.act('create_room')
    def join(i):
        try:
            engine.act('join_room',{'room_code':engine.room['code'],'character':'ant','nickname':f'P{i}'})
            return True
        except GameError:
            return False
    with ThreadPoolExecutor(max_workers=8) as pool:
        outcomes=list(pool.map(join,range(8)))
    assert sum(outcomes)==1
    assert len(engine.room['players'])==1


def test_round_resolved_once_under_concurrent_ticks(engine,clock):
    running(engine)
    question(engine,clock)
    clock.value=engine.match['phase_deadline']
    with ThreadPoolExecutor(max_workers=8)as pool:
        list(pool.map(lambda _:engine.tick(),range(8)))
    assert engine.match['phase']=='reveal'
    assert all(p['unanswered']==1 for p in engine.room['players'])


def test_no_repeat_and_bank_exhaustion_finishes(engine,clock):
    running(engine)
    engine.match['question_pool']=[]
    question(engine,clock)
    clock.value=engine.match['phase_deadline'];engine.tick();finish_round(engine,clock)
    assert engine.match['reason']=='question_bank_exhausted'


def test_replay_resets_match_and_inventory(engine,clock):
    a,b=running(engine)
    old=engine.match['id']
    engine.act('powerup_selected',payload(engine,type='shield'),a)
    engine.end_match()
    engine.act('play_again')
    assert engine.match['id']!=old
    assert all(p['level']==0 and all(p['inventory'].values())for p in engine.room['players'])


def test_chat_only_in_lobby(engine):
    a,b=room(engine)
    text='<script>alert("x")</script>'
    engine.act('lobby_message',{'message':text},a)
    assert engine.snapshot(a)['room']['chat'][0]['message']==text
    engine.act('start_match')
    with pytest.raises(GameError):engine.act('lobby_message',{'message':'answer'},a)
    assert engine.snapshot(a)['room']['chat']==[]


def test_failed_persistence_rolls_back_memory(engine,monkeypatch):
    engine.act('create_room')
    version=engine.state['version']
    def fail(*args):raise OSError('disk full')
    monkeypatch.setattr(engine.store,'save',fail)
    with pytest.raises(OSError):
        engine.act('join_room',{'nickname':'Test','character':'ant','room_code':engine.room['code']})
    assert engine.room['players']==[]
    assert engine.state['version']==version


def test_wrong_moves_back_one_and_unanswered_policy(engine,clock):
    a,b=running(engine)
    engine.player(a)['level']=5
    question(engine,clock)
    correct=engine.match['round']['question']['correct_index']
    engine.act('submit_answer',payload(engine,choice=(correct+1)%4),a)
    clock.value=engine.match['phase_deadline'];engine.tick();finish_round(engine,clock)
    assert engine.player(a)['level']==4
    assert engine.player(b)['level']==0
    assert engine.player(b)['unanswered']==1


def test_every_third_eligible_miss_moves_back_and_restarts_count(engine, clock):
    engine.settings['unanswered_movement'] = -1  # Older saved setting.
    a, b = running(engine)
    engine.player(a)['level'] = 3
    for misses in range(1, 7):
        question(engine, clock)
        engine.act('submit_answer', payload(engine, choice=engine.match['round']['question']['correct_index']), b)
        clock.value = engine.match['phase_deadline']
        engine.tick()
        result = next(r for r in engine.match['round']['results'] if r['player_id'] == a)
        assert result['miss_penalty'] == (misses % 3 == 0)
        finish_round(engine, clock)
        assert engine.player(a)['unanswered'] == misses
        assert engine.player(a)['level'] == 3 - misses // 3


def test_first_finisher_wins_after_full_round(engine,clock):
    a,b=running(engine)
    engine.player(a)['level']=19
    engine.player(b)['level']=18
    question(engine,clock)
    correct=engine.match['round']['question']['correct_index']
    engine.act('submit_answer',payload(engine,choice=correct),a)
    assert engine.room['status']=='playing'
    engine.act('submit_answer',payload(engine,choice=correct),b)
    for phase in ('reveal','movement','gate_walk'):
        clock.value=engine.match['phase_deadline']
        assert engine.tick()
        assert engine.match['phase']==phase
    gate=engine.snapshot()['room']['match']
    assert gate['gate_walk_started_at']==clock.value<gate['phase_deadline']
    clock.value=gate['phase_deadline']-.001
    assert not engine.tick()
    finish_round(engine,clock)
    assert engine.match['winners']==[a]
    assert engine.player(a)['level']==20
    assert engine.player(b)['level']==19


def test_end_during_effects_applies_attacks_without_unanswered_penalty(engine,clock):
    a,b=running(engine)
    engine.player(a)['level']=5
    engine.act('powerup_selected',payload(engine,type='backward',target=a),b)
    clock.add(5);engine.tick()
    assert engine.match['phase']=='effects'
    engine.end_match()
    assert engine.player(a)['level']==4
    assert engine.player(a)['unanswered']==0


def test_relational_history_records_final_answers_and_consumed_powerups(engine,clock,store):
    a,b=running(engine)
    engine.act('powerup_selected',payload(engine,type='shield'),a)
    question(engine,clock)
    correct=engine.match['round']['question']['correct_index']
    for pid in(a,b):engine.act('submit_answer',payload(engine,choice=correct),pid)
    round_id=engine.match['round']['id'];finish_round(engine,clock)
    with store.connect()as db:
        answers=db.execute('SELECT correct FROM answers WHERE round_id=?',(round_id,)).fetchall()
        usage=db.execute('SELECT * FROM powerup_usage').fetchall()
        events=db.execute('SELECT count(*) FROM match_events').fetchone()[0]
        assert [r['correct']for r in answers]==[1,1]
        assert len(usage)==1 and usage[0]['powerup']=='shield'
        assert events>0


def test_powerup_refresh_restores_only_one_spent_type_and_records_reuse(engine, clock, store, monkeypatch):
    first, second = running(engine)
    selections = []

    def choose_spent(spent):
        selections.append(set(spent))
        return 'shield'

    monkeypatch.setattr('game_engine.engine.random.choice', choose_spent)
    for number, kind in enumerate(('shield', 'backward', None, None, None, 'shield', None, None, None, None), 1):
        if kind:
            engine.act('powerup_selected', payload(engine, type=kind, target=second), first)
        question(engine, clock)
        correct = engine.match['round']['question']['correct_index']
        for pid in (first, second):
            engine.act('submit_answer', payload(engine, choice=correct), pid)
        clock.value = engine.match['phase_deadline']
        assert engine.tick()
        me = engine.snapshot(first)['me']
        assert me['refreshed_powerup'] == ('shield' if number in (5, 10) else None)
        assert engine.snapshot(second)['me']['refreshed_powerup'] is None
        if number in (5, 10):
            assert me['inventory'] == {'freeze': True, 'backward': False, 'shield': True}
        finish_round(engine, clock)

    assert selections == [{'shield', 'backward'}, {'shield', 'backward'}]
    with store.connect() as db:
        assert db.execute("SELECT count(*) FROM powerup_usage WHERE powerup='shield'").fetchone()[0] == 2
    restored = GameEngine(Store(store.path), clock)
    assert restored.snapshot(first)['me']['powerups_used'] == 3
    assert restored.snapshot(first)['me']['refreshed_powerup'] == 'shield'


def test_legacy_powerup_history_is_preserved_by_round_key_migration(engine, clock, store):
    first, _ = running(engine)
    engine.act('powerup_selected', payload(engine, type='shield'), first)
    question(engine, clock)
    with store.connect() as db:
        sql = db.execute("SELECT sql FROM sqlite_master WHERE name='powerup_usage'").fetchone()[0]
        db.execute('ALTER TABLE powerup_usage RENAME TO powerup_usage_new')
        db.execute(sql.replace('PRIMARY KEY(match_id,round_id,player_id)',
                               'PRIMARY KEY(match_id,player_id,powerup)'))
        db.execute('INSERT INTO powerup_usage SELECT * FROM powerup_usage_new')
        db.execute('DROP TABLE powerup_usage_new')
        db.execute('DELETE FROM schema_version WHERE version=2')
        state = json.loads(db.execute('SELECT payload FROM active_state').fetchone()[0])
        for player in state['room']['players']:
            player.pop('powerups_used')
        db.execute('UPDATE active_state SET payload=?', (json.dumps(state),))

    migrated_store = Store(store.path)
    with migrated_store.connect() as db:
        assert [tuple(row) for row in db.execute('SELECT player_id, powerup FROM powerup_usage')] == [(first, 'shield')]
        assert {row['name'] for row in db.execute('PRAGMA table_info(powerup_usage)') if row['pk']} == {
            'match_id', 'round_id', 'player_id'
        }
    assert GameEngine(migrated_store, clock).snapshot(first)['me']['powerups_used'] == 1


@pytest.mark.parametrize('starting,answer_kind,expected_after,expected_final',[
    (5,'correct',4,5),(5,'wrong',4,3),(5,'unanswered',4,4),(0,'correct',0,1),
])
def test_backward_resolves_before_each_kind_of_answer(engine,clock,starting,answer_kind,expected_after,expected_final):
    target,attacker=running(engine)
    engine.player(target)['level']=starting
    engine.act('powerup_selected',payload(engine,type='backward',target=target),attacker)
    # Incoming attacks remain secret until all selections lock.
    assert not engine.snapshot(target)['room']['match']['effects']
    question(engine,clock)
    snapshot=engine.snapshot(target)
    assert snapshot['me']['backward']==1
    assert snapshot['room']['match']['effects'][0]['type']=='backward'
    correct=engine.match['round']['question']['correct_index']
    if answer_kind!='unanswered':
        engine.act('submit_answer',payload(engine,choice=correct if answer_kind=='correct'else(correct+1)%4),target)
    engine.act('submit_answer',payload(engine,choice=correct),attacker)
    clock.value = engine.match['phase_deadline']
    assert engine.tick()
    result=next(r for r in engine.match['round']['results']if r['player_id']==target)
    assert result['after_attack']==expected_after and result['to']==expected_final
    finish_round(engine,clock)
    assert engine.player(target)['level']==expected_final


def test_backward_moves_at_activation_before_the_question_and_only_once(engine,clock):
    target,attacker=running(engine)
    engine.player(target)['level']=6
    engine.act('powerup_selected',payload(engine,type='backward',target=target),attacker)
    clock.value=engine.match['phase_deadline']-.001
    assert not engine.tick() and engine.player(target)['level']==6
    clock.value=engine.match['phase_deadline'];assert engine.tick()
    assert engine.match['phase']=='effects' and engine.player(target)['level']==5
    snapshot=engine.snapshot(target)
    assert snapshot['room']['match']['question']is None
    move=next(m for m in snapshot['room']['match']['attack_movements']if m['player_id']==target)
    assert move=={'player_id':target,'from':6,'to':5,'backward':1}
    assert not engine.tick() and engine.player(target)['level']==5
    clock.value=engine.match['phase_deadline'];engine.tick()
    assert engine.match['phase']=='question' and engine.player(target)['level']==5
    correct=engine.match['round']['question']['correct_index']
    for pid in(target,attacker):engine.act('submit_answer',payload(engine,choice=correct),pid)
    clock.value = engine.match['phase_deadline']
    assert engine.tick()
    result=next(r for r in engine.match['round']['results']if r['player_id']==target)
    assert (result['from'],result['after_attack'],result['to'])==(6,5,6)
    finish_round(engine,clock)
    assert engine.player(target)['level']==6


def test_restore_after_activation_does_not_apply_backward_twice(engine,clock,store):
    target,attacker=running(engine)
    engine.player(target)['level']=6
    engine.act('powerup_selected',payload(engine,type='backward',target=target),attacker)
    clock.value=engine.match['phase_deadline'];engine.tick()
    restored=GameEngine(store,clock)
    assert restored.player(target)['level']==5
    restored.end_match()
    assert restored.player(target)['level']==5


def test_old_active_question_is_upgraded_to_immediate_attack_once(engine,clock,store):
    target,attacker=running(engine)
    engine.player(target)['level']=6
    engine.act('powerup_selected',payload(engine,type='backward',target=target),attacker)
    question(engine,clock)
    # Simulate the previous release's persisted, deferred penalty.
    engine.player(target)['level']=6
    engine.match['round'].pop('attacks_applied')
    engine.match['round'].pop('attack_movements')
    engine._commit('legacy_fixture')
    restored=GameEngine(store,clock)
    assert restored.player(target)['level']==5
    again=GameEngine(store,clock)
    assert again.player(target)['level']==5


def test_waiting_out_powerup_window_does_not_consume_inventory(engine,clock):
    running(engine)
    assert not engine.match['round']['choices']
    clock.value=engine.match['phase_deadline'];engine.tick()
    assert all(all(p['inventory'].values())for p in engine.room['players'])
    assert not engine.match['round']['effects']
