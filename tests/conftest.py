import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from database import Store
from game_engine import GameEngine
from services.questions import import_bank
import json


@pytest.fixture
def clock():
    class Clock:
        value = 1000.0
        def __call__(self):
            return self.value
        def add(self, seconds):
            self.value += seconds
    return Clock()


@pytest.fixture
def store(tmp_path):
    database = Store(tmp_path / 'test.db')
    fixture = tmp_path / 'fixtures.json'
    fixture.write_text(json.dumps([{
        'id': f'fixture-{i}', 'question': f'Isolated engine test question {i}',
        'options': ['Correct fixture answer', 'Wrong fixture answer 1', 'Wrong fixture answer 2', 'Wrong fixture answer 3'],
        'correct_index': 0, 'category': 'Test fixtures', 'difficulty': 'Test',
        'reference': 'Isolated fixture, not a Bible question', 'explanation': 'Test fixture explanation',
    } for i in range(150)]), encoding='utf-8')
    import_bank(database, fixture)
    return database


@pytest.fixture
def engine(store, clock):
    return GameEngine(store, clock)


def room(engine, count=2):
    from config import ANIMALS
    engine.act('create_room')
    players = []
    for i in range(count):
        result = engine.act('join_room', {'nickname': f'Player {i}', 'character': ANIMALS[i],
                                        'room_code': engine.room['code']})
        pid = result['player_id']
        players.append(pid)
        engine.act('player_ready', {'ready': True}, pid)
    return players


def running(engine, count=2):
    players = room(engine, count)
    engine.act('start_match')
    return players


def payload(engine, **values):
    return dict(match_id=engine.match['id'], round_id=engine.match['round']['id'], **values)


def question(engine, clock):
    clock.value = engine.match['phase_deadline']
    engine.tick()
    clock.value = engine.match['phase_deadline']
    engine.tick()


def finish_round(engine, clock):
    while engine.match['phase'] not in ('powerups', 'finished'):
        clock.value = engine.match['phase_deadline']
        engine.tick()
