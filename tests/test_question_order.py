import random

import pytest

from services.question_order import balanced_question_order, load_repeat_keys, wording_key
from game_engine import GameEngine, GameError
from conftest import running, room, question, finish_round, payload

LEVELS=('Beginner','Intermediate','Advanced','Expert','Master')


def questions(per_level=15):
    return [{'id':f'{level}-{i}','difficulty':level,'question':f'Isolated ordering fixture {level} {i}'}
            for level in LEVELS for i in range(per_level)]


@pytest.mark.parametrize('seed',range(10))
def test_each_block_contains_all_difficulties_without_repeating_ids(seed):
    bank=questions()
    order=balanced_question_order(bank,rng=random.Random(seed))
    by_id={q['id']:q for q in bank}
    assert len(order)==len(bank)==len(set(order))
    for start in range(0,len(order),5):
        assert {by_id[qid]['difficulty']for qid in order[start:start+5]}==set(LEVELS)


def test_orders_vary_between_matches():
    bank=questions()
    assert balanced_question_order(bank,rng=random.Random(1))!=balanced_question_order(bank,rng=random.Random(2))


def test_unseen_questions_are_used_before_recent_questions_in_each_difficulty():
    bank=questions(3)
    history={f'{level}-0':1 for level in LEVELS}
    order=balanced_question_order(bank,history,rng=random.Random(3))
    assert all(qid not in history for qid in order[:10])
    assert set(order[10:])==set(history)


def test_exhausted_difficulty_uses_its_least_recent_question_in_next_match():
    bank=questions(2)
    history={f'{level}-0':10 for level in LEVELS}|{f'{level}-1':20 for level in LEVELS}
    order=balanced_question_order(bank,history,rng=random.Random(4))
    assert set(order[:5])=={f'{level}-0'for level in LEVELS}
    assert len(order)==len(set(order))


def test_unseen_question_takes_priority_even_if_its_fact_was_used_in_another_game():
    bank=[{'id':'old','difficulty':'Test','question':'Previously played wording'},
          {'id':'new','difficulty':'Test','question':'New wording about a familiar fact'}]
    keys={'old':{wording_key(bank[0]['question'])},
          'new':{wording_key(bank[1]['question']),'fact:familiar'},
          'other-category':{'fact:familiar'}}
    order=balanced_question_order(bank,{'old':1,'other-category':100},keys,random.Random(9))
    assert order==['new','old']


def test_same_wording_and_exported_fact_variants_are_not_repeated():
    bank=questions(2)
    bank[1]['question']=bank[0]['question']
    keys={q['id']:{wording_key(q['question'])}for q in bank}
    keys[bank[2]['id']].add('fact:shared-fixture')
    keys[bank[3]['id']].add('fact:shared-fixture')
    order=balanced_question_order(bank,repeat_keys=keys,rng=random.Random(5))
    assert len({bank[0]['id'],bank[1]['id']}&set(order))==1
    assert len({bank[2]['id'],bank[3]['id']}&set(order))==1


def test_export_repeat_keys_only_apply_to_matching_ids_and_wording(tmp_path):
    import json
    bank=questions(1)
    source=tmp_path/'export.json'
    source.write_text(json.dumps({'questions':[bank[0],dict(bank[1],question='Different wording')],
      'repeat_keys_by_id':{bank[0]['id']:['fact:valid'],bank[1]['id']:['fact:wrong']}}),encoding='utf-8')
    keys=load_repeat_keys(bank,source)
    assert 'fact:valid'in keys[bank[0]['id']]
    assert 'fact:wrong'not in keys[bank[1]['id']]


def set_difficulties(store):
    with store.connect()as db:
        db.executemany('UPDATE questions SET difficulty=? WHERE id=?',
                       [(LEVELS[i%5],q['id'])for i,q in enumerate(store.questions())])


def test_engine_mixes_all_levels_and_next_match_avoids_played_questions(engine,store,clock):
    set_difficulties(store)
    engine.settings['difficulties']=['Beginner'] # Old settings cannot restrict the new all-level rule.
    a,b=running(engine)
    seen=[];difficulties=[]
    for _ in range(10):
        q=engine.match['round']['question'];seen.append(q['id']);difficulties.append(q['difficulty'])
        question(engine,clock)
        for pid in(a,b):engine.act('submit_answer',payload(engine,choice=q['correct_index']),pid)
        finish_round(engine,clock)
    for start in(0,5):assert set(difficulties[start:start+5])==set(LEVELS)
    engine.end_match()
    restored=GameEngine(store,clock)
    for pid in(a,b):restored.connection(pid,True)
    restored.act('play_again')
    upcoming=[restored.match['round']['question']['id']]+list(reversed(restored.match['question_pool']))[:9]
    assert not set(seen)&set(upcoming)


def test_category_filter_must_allow_all_levels(engine,store):
    set_difficulties(store)
    with store.connect()as db:
        db.execute("UPDATE questions SET category='Only beginner' WHERE difficulty='Beginner'")
    engine.settings['categories']=['Only beginner']
    room(engine)
    with pytest.raises(GameError,match='Include more categories'):
        engine.act('start_match')


@pytest.mark.parametrize('mode,levels', [
    ('new_believers', LEVELS[:1]),
    ('sunday_school_teacher', LEVELS[:3]),
    ('pastor', LEVELS),
])
def test_waiting_room_mode_filters_and_balances_match_pool(engine, store, clock, mode, levels):
    set_difficulties(store)
    players = room(engine)
    engine.act('set_question_mode', {'question_mode': mode})

    restored = GameEngine(store, clock)
    assert restored.snapshot()['room']['question_mode'] == mode
    for pid in players:
        restored.connection(pid, True)
    restored.act('start_match')
    upcoming = [restored.match['round']['question']['id']] + list(reversed(restored.match['question_pool']))
    difficulties = [restored.question_catalog[qid]['difficulty'] for qid in upcoming]
    assert set(difficulties) == set(levels)
    assert len(upcoming) == len(set(upcoming))
    for start in range(0, 3 * len(levels), len(levels)):
        assert set(difficulties[start:start + len(levels)]) == set(levels)

    restored.end_match()
    restored.act('play_again')
    assert restored.match['round']['question']['difficulty'] in levels


def test_category_filter_only_needs_difficulties_in_selected_mode(engine, store):
    set_difficulties(store)
    with store.connect() as db:
        db.execute("UPDATE questions SET category='Only beginner' WHERE difficulty='Beginner'")
    engine.settings['categories'] = ['Only beginner']
    room(engine)
    engine.act('set_question_mode', {'question_mode': 'new_believers'})
    engine.act('start_match')
    assert engine.match['round']['question']['difficulty'] == 'Beginner'


def test_daniel_lions_den_variants_share_a_fact_key():
    import json
    from config import ROOT
    content = json.loads((ROOT/'question bank.json').read_text(encoding='utf-8'))
    ids = {'QB-BELL-DANIEL-0005', 'B-326', 'B-336'}
    bank = [q for q in content['questions'] if q['id'] in ids]
    keys = load_repeat_keys(bank)
    shared = set.intersection(*(keys[qid] for qid in ids))
    assert any(key.startswith('fact:') for key in shared)
    for seed in range(10):
        order = balanced_question_order([dict(q, difficulty=q['stage']) for q in bank],
                                        repeat_keys=keys, rng=random.Random(seed))
        assert len(order) == 1


def test_restored_queue_skips_used_ids_and_newly_linked_fact_variants(engine, store, clock):
    running(engine)
    used = engine.match['round']['question']['id']
    other, fresh = [qid for qid in engine.question_catalog if qid != used][:2]
    engine.match['question_pool'] = [fresh, other, used]
    engine._commit('test_stale_queue')
    restored = GameEngine(store, clock)
    restored.repeat_keys[used].add('fact:now-linked')
    restored.repeat_keys[other].add('fact:now-linked')
    restored._next_round(clock())
    assert restored.match['round']['question']['id'] == fresh
    assert restored.match['used_questions'] == [used, fresh]


def test_stale_queue_finishes_when_only_duplicate_facts_remain(engine, clock):
    running(engine)
    used = engine.match['round']['question']['id']
    engine.match['question_pool'] = [used, used]
    engine._next_round(clock())
    assert engine.match['reason'] == 'question_bank_exhausted'
