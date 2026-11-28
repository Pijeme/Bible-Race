"""Inventory Mixcraft sounds and run a private, resumable local listening room.

Usage: python tools/audio_review.py scan
       python tools/audio_review.py serve --port 8873

FFmpeg analysis uses the optional imageio-ffmpeg package. All generated files
and listening decisions live in the project's ignored data/audio_review folder.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import hashlib
import json
import math
from pathlib import Path
import re
import secrets
import subprocess
import threading
import time

from flask import Flask, abort, jsonify, render_template, request, send_file

ROOT = Path(__file__).resolve().parents[1]
REVIEW = ROOT / 'data/audio_review'
LIBRARY = Path(r'C:\ProgramData\Acoustica\Mixcraft\loops')
MUSIC = ROOT / 'Bible_Race_Sound_Effects'
LICENSE_URL = 'https://acoustica.kayako.com/article/119-if-i-create-a-song-using-mixcraft-s-loops-can-i-sell-it-or-distribute-it-without-having-to-pay-acoustica'
SUFFIXES = {'.ogg', '.mp3', '.wav', '.flac', '.m4a'}

# Preferred filenames are followed by useful metadata search terms. A match
# proposes a listening candidate, never an assertion about its audible quality.
GROUPS = {
    'Menu': [
        ('splash_intro', 4, 'Music FX Orchestra 1|Music FX Ambient', 'orchestra sparkle'),
        ('loading_complete', 2, 'Music FX Piano 1|Music FX Synth 2', 'positive chimes'),
        ('button_hover', .35, 'Clicks and Pops|Glass Clink 1', 'click bubble'),
        ('button_click', .5, 'Clicks and Pops|Boing', 'pop click'),
        ('menu_open', 1, 'Sci-Fi Whoosh 1|Music FX Simple 1', 'whoosh'),
        ('menu_close', 1, 'Sci-Fi Whoosh 2|Music FX Simple 2', 'whoosh'),
        ('screen_transition', .8, 'Sci-Fi Whoosh 3|Arrow Fly By', 'whoosh swish'),
    ],
    'Waiting room': [
        ('player_joined', 1.5, 'Music FX Piano 1|Music FX Synth 2', 'positive'),
        ('player_left', 1, 'Music FX Simple 3', 'negative'),
        ('character_selected', 1, 'Music FX Piano 2|Glass Clink 2', 'sparkle chime'),
        ('player_ready', 1, 'Music FX Synth 2|Music FX Piano 1', 'positive'),
        ('all_players_ready', 4, 'Music FX Brass Ensemble|Music FX Orchestra 1', 'brass orchestra'),
        ('chat_message', .5, 'Clicks and Pops|Glass Clink 1', 'pop bubble'),
        ('game_start', 5, 'Music FX Orchestra 1|Music FX Brass Ensemble', 'orchestra fanfare'),
        ('start_countdown', 3, 'Clock Tick 1|Clock Tick 2', 'clock tick'),
        ('race_go', 1, 'Referee Whistle Short|Referee Whistle 1', 'whistle'),
    ],
    'Questions': [
        ('question_appear', 1, 'Music FX Piano 1|Music FX Simple 1', 'page turn'),
        ('answer_selected', .5, 'Music FX Simple 2|Clicks and Pops', 'positive click'),
        ('correct_answer', 2, 'Music FX Orchestra 2|Music FX Piano 2', 'positive'),
        ('wrong_answer', 1.5, 'Music FX Simple 3|Boing', 'negative cartoon'),
        ('answer_reveal', 2, 'Music FX Brass Ensemble|Music FX Orchestra 1', 'orchestra'),
        ('timer_tick', .35, 'Clock Tick 1|Clock Tick 2|Clock Ticking', 'clock tick'),
        ('timer_urgent', 3, 'Heartbeat Speeding Up|Clock Ticking', 'heartbeat clock'),
        ('time_up', 1, 'Referee Whistle Short|Music FX Simple 3', 'alarm'),
    ],
    'Movement': [
        ('character_turn', .6, 'Arrow Fly By|Sci-Fi Whoosh 1', 'swish'),
        ('move_forward', 2.5, 'Horse Galloping By|Horse Passing By', 'footsteps running'),
        ('move_backward', 2, 'Car Skid|Boing', 'skid slide'),
        ('character_land', .5, 'Splat|Boing', 'cartoon'),
        ('celebration_jump', .8, 'Boing|Cartoon Sounds', 'spring bounce'),
        ('character_sad', 1, 'Aww Group 1|Cartoon Voice Ahh', 'sad'),
        ('character_surprised', .8, 'Cartoon Voice Ahh|Female Ahh', 'gasp'),
    ],
    'Freeze': [
        ('freeze_launch', 1, 'Noise FX 4|Sci-Fi Whoosh 1', 'wind whoosh'),
        ('freeze_impact', 1, 'Glass Clink 2|Small Glass Breaks', 'glass ice'),
        ('freeze_forming', 2, 'Ice Shaker Slow then Fast|Ice Stir', 'ice glass'),
        ('frozen_shivering', 2, '', 'chattering shivering'),
        ('freeze_release', 1.5, 'Small Glass Breaks|Ice Maker', 'glass crack'),
    ],
    'Backward': [
        ('backward_launch', 1, 'Sci-Fi Whoosh 2|Music FX Synth 1', 'whoosh'),
        ('backward_impact', .6, 'Cartoon Punch|Splat', 'cartoon impact'),
        ('backward_slide', 2, 'Car Skid|Boing', 'skid slide'),
    ],
    'Shield': [
        ('shield_activate', 1.5, 'Music FX Ambient|Music FX Synth 2', 'energy sparkle'),
        ('shield_block', .7, 'Metal Ping|Glass Clink 1', 'metal ricochet'),
        ('shield_expire', 1, 'Music FX Simple 2|Sci-Fi Whoosh 3', 'energy'),
    ],
    'Power-up controls': [
        ('powerup_window_open', 1, 'Music FX Piano 1|Music FX Synth 2', 'positive'),
        ('powerup_selected', .7, 'Music FX Synth 2|Music FX Simple 1', 'positive'),
        ('powerup_countdown', 5, 'Clock Tick 2|Clock Ticking', 'clock tick'),
        ('powerup_window_closed', .6, 'Metal Ping|Clicks and Pops', 'lock click'),
    ],
    'Environments': [
        ('enter_pastures', 4, 'Birds Chirping|Stream With Birds', 'birds nature'),
        ('enter_wilderness', 4, '', 'desert wind'),
        ('enter_mountains', 4, 'Music FX Orchestra 2|Music FX Brass Ensemble', 'orchestra'),
        ('enter_destination', 5, 'Church Bells Joyous Fast|Music FX Brass Ensemble', 'bells joyous'),
        ('zone_open', 1, 'Music FX Ambient|Sci-Fi Whoosh 1', 'whoosh'),
        ('zone_close', 1, 'Sci-Fi Whoosh 3|Music FX Simple 2', 'whoosh'),
    ],
    'Comic panels': [
        ('comic_panel_appear', .5, 'Boing|Clicks and Pops', 'cartoon pop'),
        ('correct_celebration', 3, 'Music FX Brass Ensemble|Music FX Orchestra 1', 'positive orchestra'),
        ('wrong_celebration', 1.5, 'Aww Group 1|Music FX Simple 3', 'negative'),
        ('comic_answer_reveal', 2, 'Music FX Orchestra 2|Music FX Piano 2', 'positive'),
        ('comic_panel_transition', .8, 'Arrow Fly By|Sci-Fi Whoosh 3', 'page whoosh'),
    ],
    'Victory': [
        ('final_level', 3, 'Music FX Orchestra 1|Music FX Brass Ensemble', 'orchestra'),
        ('finish_line', 2, 'Music FX Brass Ensemble|Music FX Orchestra 2', 'positive'),
        ('victory', 7, 'Music FX Brass Ensemble|Music FX Orchestra 1', 'orchestra'),
        ('defeat', 3, 'Music FX Simple 3|Aww Group 2', 'negative'),
        ('crowd_cheering', 5, 'Crowd Cheering|Large Crowd Applause 1', 'cheering applause'),
        ('confetti', 1, 'Ballon Pop|Clicks and Pops', 'pop sparkle'),
        ('ranking_reveal', 3, 'Music FX Piano 2|Music FX Orchestra 2', 'positive'),
        ('trophy_appear', 2, 'Music FX Piano 1|Glass Clink 2', 'positive chime'),
    ],
}
ANIMALS = {
    'donkey': ('donkey bray', ''), 'eagle': ('eagle bird call', 'Mockingbird Call'),
    'dove': ('dove pigeon coo', ''), 'lion': ('lion growl', 'Lion Growl'),
    'lamb': ('sheep lamb bleat', ''), 'camel': ('camel grunt', ''),
    'deer': ('deer fawn', ''), 'ant': ('cartoon squeak', 'Kid Vocal Squeak'),
}
for animal, (terms, preferred) in ANIMALS.items():
    GROUPS['Characters / ' + animal] = [
        (animal + '_' + reaction, 1.5, preferred, terms)
        for reaction in ('greeting', 'happy', 'sad')
    ]


def read_json(path, default):
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else default


def write_json(path, value):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    temporary.replace(path)


def sound_id(path):
    return hashlib.sha256(str(path).casefold().encode()).hexdigest()[:16]


def catalog(library):
    files = [p for p in library.rglob('*') if p.is_file() and p.suffix.lower() in SUFFIXES]
    by_name = {}
    for path in files:
        by_name.setdefault(path.stem.casefold(), []).append(path)
    sounds = {}
    records = 0
    effect_records = 0
    for database in sorted(library.glob('*.mldb9')):
        with database.open(encoding='utf-8-sig', errors='replace', newline='') as source:
            for row in csv.DictReader(source):
                records += 1
                if database.name == 'Sound Effects.mldb9':
                    effect_records += 1
                name = row.get('Final Loop File Name', '').strip()
                if not name:
                    continue
                category = row.get('Style', '')
                expected = library / category / (name + '.ogg')
                matches = by_name.get(name.casefold(), [])
                path = next((p for p in matches if p.parent.name == category), expected)
                sounds[sound_id(path)] = {
                    'id': sound_id(path), 'name': name, 'path': str(path),
                    'category': category, 'keywords': row.get('Keywords', ''),
                    'provider': row.get('Artist', ''), 'source_library': database.name,
                    'available': path.is_file() and path.stat().st_size > 0,
                    'license_status': 'Public redistribution needs permission review',
                    'license_url': LICENSE_URL,
                }
    for path in MUSIC.rglob('*'):
        if path.is_file() and path.suffix.lower() in SUFFIXES:
            sounds[sound_id(path)] = {
                'id': sound_id(path), 'name': path.stem, 'path': str(path),
                'category': 'Your background music', 'keywords': '', 'provider': 'User supplied',
                'source_library': 'Bible Race music', 'available': True,
                'license_status': 'Supplied by user for this project', 'license_url': '',
            }
    return sounds, {'catalogue_records': records, 'sound_effect_records': effect_records,
        'unique_sound_effect_files': sum(s['source_library'] == 'Sound Effects.mldb9' for s in sounds.values()),
        'downloaded_library_audio': len(files), 'available_sound_effects': sum(
        s['source_library'] == 'Sound Effects.mldb9' and s['available'] for s in sounds.values())}


def ffmpeg():
    try:
        import imageio_ffmpeg
    except ImportError as exc:
        raise RuntimeError('Audio analysis requires imageio-ffmpeg in the project Python environment.') from exc
    return imageio_ffmpeg.get_ffmpeg_exe()


def analyze(sound, executable):
    path = Path(sound['path'])
    try:
        before = path.stat()
        result = subprocess.run(
            [executable, '-hide_banner', '-nostdin', '-nostats', '-i', str(path),
             '-af', 'silencedetect=noise=-48dB:d=0.08,volumedetect', '-f', 'null', '-'],
            capture_output=True, text=True, errors='replace', timeout=45,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        after = path.stat()
    except (OSError, subprocess.TimeoutExpired):
        return {'error': 'The source could not be measured. Rescan when its download finishes.'}
    log = result.stderr
    if result.returncode or after.st_size != before.st_size or after.st_mtime_ns != before.st_mtime_ns:
        return {'error': 'Could not decode a stable complete file. Rescan when downloading finishes.'}
    duration = re.search(r'Duration: (\d+):(\d+):(\d+\.\d+)', log)
    mean = re.search(r'mean_volume: (-?[\d.]+) dB', log)
    peak = re.search(r'max_volume: (-?[\d.]+) dB', log)
    rate = re.search(r'(\d+) Hz', log)
    silence = re.search(r'silence_start: ([\d.]+).*?silence_end: ([\d.]+)', log, re.S)
    return {
        'duration': sum(float(n) * unit for n, unit in zip(duration.groups(), (3600, 60, 1))) if duration else None,
        'mean_db': float(mean[1]) if mean else None, 'peak_db': float(peak[1]) if peak else None,
        'sample_rate': int(rate[1]) if rate else None,
        'leading_silence': float(silence[2]) if silence and float(silence[1]) <= .001 else 0,
        'analysis_version': 2,
        'file_size': before.st_size, 'mtime_ns': before.st_mtime_ns,
    }


def rank(sound, preferences, terms):
    names = preferences.split('|') if preferences else []
    if sound['name'] in names:
        return 100 - names.index(sound['name']) * 5
    text = sound['name'].casefold() + ' ' + sound['keywords'].casefold()
    return sum(4 for term in terms.split() if re.search(r'\b' + re.escape(term) + r'\b', text))


def scan(library=LIBRARY):
    REVIEW.mkdir(parents=True, exist_ok=True)
    previous = read_json(REVIEW / 'sound_manifest.json', {'events': []})
    decisions = read_json(REVIEW / 'decisions.json', {})
    # A saved decision wins over a newly ranked candidate after later downloads.
    decisions = {**{e['event']: e for e in previous['events'] if e['status'] in ('approved', 'rejected')}, **decisions}
    sounds, summary = catalog(library)
    effects = [s for s in sounds.values() if s['source_library'] == 'Sound Effects.mldb9']
    events = []
    for category, specs in GROUPS.items():
        for event, seconds, preferences, terms in specs:
            scored = [(rank(s, preferences, terms), s) for s in effects]
            scored = sorted((pair for pair in scored if pair[0] > 0),
                            key=lambda pair: (-pair[1]['available'], -pair[0], pair[1]['name']))
            candidates = [s['id'] for _, s in scored[:4]]
            saved = decisions.get(event, {})
            selected = saved.get('selected') or next((sid for sid in candidates if sounds[sid]['available']), None)
            events.append({
                'event': event, 'category': category, 'destination': event + '.mp3',
                'intended_sound': preferences.replace('|', ' or ') or terms,
                'preview_seconds': seconds, 'selected': selected, 'candidates': candidates,
                'status': saved.get('status', 'candidate' if selected else 'missing'),
                'volume': saved.get('volume', .55),
                'evaluation': 'Filename, provider metadata and decoded measurements; listening review required',
                'processing': 'Local preview only: trim, fades, loudness balance, 44.1 kHz MP3 at 160 kbps',
                'note': 'Cartoon or other-bird alternative; check species and character fit' if category.startswith('Characters') and event.split('_')[0] not in ('lion', 'ant') else '',
            })
    focus = [s['id'] for s in sounds.values() if s['name'].startswith('Music FX ')]
    music = sorted([s['id'] for s in sounds.values() if s['source_library'] == 'Bible Race music'],
                   key=lambda sid: sounds[sid]['name'])
    to_measure = {sid for e in events for sid in [e['selected'], *e['candidates']]
                  if sid and sounds[sid]['available']} | set(focus) | set(music)
    cache = read_json(REVIEW / 'measurements.json', {})
    executable = ffmpeg()
    pending = []
    for sid in to_measure:
        stat = Path(sounds[sid]['path']).stat()
        old = cache.get(sid, {})
        if old.get('analysis_version') != 2 or old.get('file_size') != stat.st_size or old.get('mtime_ns') != stat.st_mtime_ns:
            pending.append(sid)
    with ThreadPoolExecutor(max_workers=4) as workers:
        results = list(workers.map(lambda sid: (sid, analyze(sounds[sid], executable)), pending))
    cache.update(results)
    for sid, sound in sounds.items():
        sound['analysis'] = cache.get(sid, {})
    write_json(REVIEW / 'measurements.json', cache)
    summary.update({
        'scanned_at': time.strftime('%Y-%m-%d %H:%M:%S'), 'planned_effects': len(events),
        'events_with_downloaded_candidate': sum(
            bool(e['selected']) and sounds[e['selected']]['available'] for e in events),
        'auditory_evaluation': 'Human listening review pending',
        'license_note': 'Mixcraft permits original works but prohibits redistribution of individual library loops. These are local review candidates.',
        'license_source': LICENSE_URL,
    })
    manifest = {'summary': summary, 'sounds': sounds, 'events': events, 'focus': focus, 'music': music}
    write_json(REVIEW / 'sound_manifest.json', manifest)
    write_csv(manifest)
    return manifest


def write_csv(manifest):
    path = REVIEW / 'sound_selection_report.csv'
    temporary = path.with_suffix('.tmp')
    fields = ['event', 'category', 'destination', 'source_filename', 'source_path', 'provider',
              'duration', 'mean_db', 'peak_db', 'processing', 'alternatives', 'approval_status',
              'licensing_status', 'evaluation']
    with temporary.open('w', newline='', encoding='utf-8-sig') as target:
        writer = csv.DictWriter(target, fieldnames=fields)
        writer.writeheader()
        for event in manifest['events']:
            source = manifest['sounds'].get(event['selected'], {})
            metrics = source.get('analysis', {})
            writer.writerow({
                'event': event['event'], 'category': event['category'], 'destination': event['destination'],
                'source_filename': source.get('name', ''), 'source_path': source.get('path', ''),
                'provider': source.get('provider', ''), 'duration': metrics.get('duration'),
                'mean_db': metrics.get('mean_db'), 'peak_db': metrics.get('peak_db'),
                'processing': event['processing'], 'approval_status': event['status'],
                'licensing_status': source.get('license_status', ''), 'evaluation': event['evaluation'],
                'alternatives': ' | '.join(manifest['sounds'][sid]['name'] for sid in event['candidates']),
            })
    temporary.replace(path)


def processed(sound, seconds):
    if sound['source_library'] == 'Bible Race music':
        return Path(sound['path'])
    path = Path(sound['path'])
    stat = path.stat()
    key = hashlib.sha256(f'{sound["id"]}:{stat.st_mtime_ns}:{stat.st_size}:{seconds}:v2'.encode()).hexdigest()[:24]
    directory = REVIEW / 'previews'
    directory.mkdir(exist_ok=True)
    destination = directory / (key + '.mp3')
    if destination.exists():
        return destination
    analysis = sound.get('analysis', {})
    start = min(analysis.get('leading_silence', 0), 2)
    duration = min(seconds, (analysis.get('duration') or seconds) - start)
    if not math.isfinite(duration) or duration <= .03:
        raise ValueError('The source is silent or incomplete.')
    filters = f'loudnorm=I=-20:LRA=7:TP=-2,afade=t=in:d=0.008,afade=t=out:st={max(0, duration-.045)}:d=0.045'
    temporary = destination.with_suffix('.tmp.mp3')
    result = subprocess.run(
        [ffmpeg(), '-hide_banner', '-nostdin', '-y', '-ss', str(start), '-i', str(path),
         '-t', str(duration), '-af', filters, '-ar', '44100', '-c:a', 'libmp3lame',
         '-b:a', '160k', str(temporary)],
        capture_output=True, timeout=45, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if result.returncode:
        temporary.unlink(missing_ok=True)
        raise ValueError('The source could not be processed. Its download may still be incomplete.')
    temporary.replace(destination)
    return destination


def create_preview_app(library=LIBRARY):
    app = Flask(__name__, template_folder=str(ROOT / 'templates'), static_folder=str(ROOT / 'static'))
    app.config['MAX_CONTENT_LENGTH'] = 16384
    lock = threading.RLock()
    token = secrets.token_urlsafe(24)

    @app.before_request
    def private_review():
        if request.remote_addr not in ('127.0.0.1', '::1'):
            abort(403)
        if request.method == 'POST' and not secrets.compare_digest(request.headers.get('X-Review-Token', ''), token):
            abort(403)

    @app.after_request
    def headers(response):
        response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        return response

    @app.get('/')
    def home():
        return render_template('audio_review.html', token=token)

    @app.get('/api/manifest')
    def manifest():
        with lock:
            return jsonify(read_json(REVIEW / 'sound_manifest.json', {}))

    @app.post('/api/scan')
    def rescan():
        with lock:
            return jsonify(scan(library))

    @app.post('/api/selection')
    def select():
        values = request.get_json()
        if not isinstance(values, dict):
            abort(400)
        with lock:
            path = REVIEW / 'sound_manifest.json'
            current = read_json(path, {})
            event = next((e for e in current['events'] if e['event'] == values.get('event')), None)
            selected = values.get('selected')
            sound = current['sounds'].get(selected) if isinstance(selected, str) else None
            if not event or not sound or not sound['available'] or values.get('status') not in ('candidate', 'approved', 'rejected'):
                abort(400)
            volume = values.get('volume', .55)
            if isinstance(volume, bool) or not isinstance(volume, (int, float)) or not math.isfinite(volume) or not 0 <= volume <= 1:
                abort(400)
            if not sound.get('analysis') or sound['analysis'].get('error'):
                sound['analysis'] = analyze(sound, ffmpeg())
                measurements = read_json(REVIEW / 'measurements.json', {})
                measurements[sound['id']] = sound['analysis']
                write_json(REVIEW / 'measurements.json', measurements)
            event.update(selected=sound['id'], status=values['status'], volume=volume)
            decisions = read_json(REVIEW / 'decisions.json', {})
            decisions[event['event']] = {key: event[key] for key in ('selected', 'status', 'volume')}
            write_json(REVIEW / 'decisions.json', decisions)
            write_json(path, current)
            write_csv(current)
        return jsonify(ok=True, sound=sound)

    @app.get('/audio/<sid>')
    def audio(sid):
        with lock:
            current = read_json(REVIEW / 'sound_manifest.json', {})
            sound = current.get('sounds', {}).get(sid)
            if not sound or not sound['available']:
                abort(404)
            source = Path(sound['path']).resolve()
            if not (source.is_relative_to(library.resolve()) or source.is_relative_to(MUSIC.resolve())):
                abort(403)
            if not source.is_file():
                abort(404)
            try:
                if request.args.get('preview') == '1':
                    event = next((e for e in current['events'] if e['event'] == request.args.get('event')), None)
                    source = processed(sound, event['preview_seconds'] if event else 4)
                return send_file(source, conditional=True)
            except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
                return jsonify(error=str(exc)), 400
    return app


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('scan', 'serve'))
    parser.add_argument('--library', type=Path, default=LIBRARY)
    parser.add_argument('--port', type=int, default=8873)
    args = parser.parse_args()
    if args.command == 'scan':
        print(json.dumps(scan(args.library)['summary'], indent=2))
    else:
        if not (REVIEW / 'sound_manifest.json').exists():
            scan(args.library)
        create_preview_app(args.library).run(host='127.0.0.1', port=args.port, debug=False)
