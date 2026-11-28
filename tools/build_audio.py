r"""Export approved local review selections for offline game playback.

Run: .venv\Scripts\python.exe tools/build_audio.py
FFmpeg is only required when building assets, never when running the game.
"""
import hashlib
import json
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import audio_review as review

TARGET = ROOT / 'static/assets/audio'
MOBILE = {'character_selected', 'player_ready', 'answer_selected', 'powerup_selected',
          'correct_answer', 'wrong_answer', 'defeat'}
BOTH = {'button_hover', 'button_click', 'menu_open', 'menu_close', 'screen_transition',
        'chat_message', 'race_go', 'freeze_launch', 'freeze_impact', 'freeze_forming',
        'freeze_release', 'backward_launch', 'backward_impact', 'backward_slide',
        'shield_activate', 'shield_block', 'shield_expire', 'start_countdown',
        'powerup_countdown', 'timer_tick', 'timer_urgent', 'time_up'}
EXCLUDED = {'character_sad', 'character_surprised'}
CATEGORIES = {'Menu': 'menu', 'Waiting room': 'lobby', 'Questions': 'questions',
              'Movement': 'movement', 'Freeze': 'powerups/freeze',
              'Backward': 'powerups/backward', 'Shield': 'powerups/shield',
              'Power-up controls': 'powerups', 'Environments': 'environments',
              'Comic panels': 'comic', 'Victory': 'victory'}


def url(path):
    digest = hashlib.sha256(path.read_bytes()).hexdigest()[:12]
    return '/' + path.relative_to(ROOT).as_posix() + '?v=' + digest


def build():
    source = review.read_json(review.REVIEW / 'sound_manifest.json', {})
    decisions = review.read_json(review.REVIEW / 'decisions.json', {})
    manifest = {'version': 1, 'music_volume': .25, 'effects': {}, 'music': {},
                'excluded': 'Animal reactions and character sad/surprised sounds',
                'distribution': 'Rights handled by project owner, per instruction'}
    report = []
    for entry in source['events']:
        event = {**entry, **decisions.get(entry['event'], {})}
        name = event['event']
        if name in EXCLUDED or event['category'].startswith('Characters /'):
            continue
        if event['status'] != 'approved':
            continue
        sound = source['sounds'][event['selected']]
        if not Path(sound['path']).is_file():
            raise ValueError('Approved source is missing: ' + sound['name'])
        category = CATEGORIES[event['category']]
        destination = TARGET / 'sfx' / category / (name + '.mp3')
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(review.processed(sound, event['preview_seconds']), destination)
        audience = 'mobile' if name in MOBILE else 'both' if name in BOTH else 'host'
        priority = 3 if category.startswith('powerups/') or category in ('comic', 'victory') else 2
        if name in ('button_hover', 'timer_tick', 'timer_urgent'):
            priority = 1
        manifest['effects'][name] = {'url': url(destination), 'audience': audience,
            'volume': event['volume'], 'priority': priority,
            'source': sound['name'], 'provider': sound['provider']}
        report.append({'event': name, 'audience': audience, 'source': sound['name'],
                       'destination': str(destination.relative_to(ROOT)), 'volume': event['volume']})
    for name, filename in [('menu', 'Menu Music.mp3'), ('race_1', 'BG Music 1.mp3'),
                           ('race_2', 'BG Music 2.mp3'), ('race_3', 'BG Music 3.mp3')]:
        source_music = review.MUSIC / filename
        if not source_music.is_file():
            raise ValueError('Supplied music is missing: ' + filename)
        destination = TARGET / 'music' / (name + '.mp3')
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source_music, destination)
        manifest['music'][name] = {'url': url(destination), 'source': filename}
    review.write_json(TARGET / 'manifest.json', manifest)
    review.write_json(review.REVIEW / 'game_audio_export.json', report)
    print(json.dumps({'approved_effects_exported': len(report), 'music_tracks': 4,
                      'audiences': {role: sum(e['audience'] == role for e in report)
                                    for role in ('host', 'mobile', 'both')}}))
    return manifest


if __name__ == '__main__':
    build()
