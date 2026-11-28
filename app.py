"""Bible Race LAN server. Run start_game.bat for the private operator interface."""
import argparse
import io
import json
import logging
import os
import secrets
import sys
import threading
import time
from collections import defaultdict, deque
from pathlib import Path

import qrcode
from flask import Flask, abort, jsonify, redirect, render_template, request, send_file, session
from flask_socketio import SocketIO

from config import ANIMALS, DATA, DATABASE, DEFAULTS, ROOT, MIN_PLAYERS, MAX_PLAYERS
from database import Store
from game_engine import GameEngine, GameError
from services.assets import validate_assets
from services.network import (addresses, advertised, validate_settings, preferred_address,
                              open_hotspot_settings, network_profiles, check_local_server, hotspot_status)
from services.questions import refresh_registered_bank
from services.firewall import repair_firewall


def local_request():
    return request.remote_addr in ('127.0.0.1', '::1')


class Runtime:
    def __init__(self, database_path, clock=time.time):
        self.database_path = database_path
        self.clock = clock
        self.store = None
        self.engine = None
        self.ready = False
        self.desktop_window = None
        self.settings = dict(DEFAULTS)
        self.lock = threading.RLock()
        self.clients = {}
        self.limits = defaultdict(deque)
        self.connection_tests = {}
        self.profile_cache = (0, [])
        self.hotspot_cache = (0, None)
        self.hotspot_lock = threading.Lock()

    def profiles(self):
        checked, profiles = self.profile_cache
        if time.monotonic() - checked > 15:
            profiles = network_profiles()
            self.profile_cache = (time.monotonic(), profiles)
        return profiles

    def limited(self, key, maximum=30, seconds=10):
        now = time.monotonic()
        queue = self.limits[key]
        while queue and queue[0] <= now - seconds:
            queue.popleft()
        if len(queue) >= maximum:
            return True
        queue.append(now)
        return False

    def initialize(self, step):
        with self.lock:
            if step == 'database':
                if self.store is None:
                    self.store = Store(self.database_path)
                    self.settings = dict(DEFAULTS, **self.store.settings())
                with self.store.connect() as db:
                    db.execute('SELECT 1').fetchone()
            elif step == 'questions':
                if self.store is None:
                    raise GameError('Initialize the local database first')
                bank = ROOT / 'question bank.json'
                report = refresh_registered_bank(self.store, bank)
                if report:
                    (Path(self.database_path).parent / 'question_import_report.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
                if not self.store.questions():
                    raise GameError('No valid enabled questions are available')
            elif step == 'engine':
                if self.store is None:
                    raise GameError('Initialize the database and questions first')
                if self.engine is None:
                    self.engine = GameEngine(self.store, clock=self.clock)
            elif step == 'multiplayer':
                if self.engine is None:
                    raise GameError('Initialize the game engine first')
                addresses()  # Exercise adapter discovery before declaring readiness.
                self.ready = True
            elif step == 'ready':
                if not self.ready:
                    raise GameError('Local multiplayer is not ready')
            else:
                raise GameError('Unknown initialization task')


def create_app(database_path=DATABASE, testing=False, clock=time.time):
    DATA.mkdir(exist_ok=True)
    secret_path, operator_path = DATA / '.secret-key', DATA / '.operator-key'
    for path in (secret_path, operator_path):
        if not path.exists():
            path.write_text(secrets.token_urlsafe(48), encoding='ascii')
    app = Flask(__name__)
    app.config.update(SECRET_KEY=secret_path.read_text(encoding='ascii'), TESTING=testing,
                      SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Strict',
                      MAX_CONTENT_LENGTH=16384, ALLOW_SHUTDOWN=False, DESKTOP_MODE=False,
                      RUN_INSTANCE=secrets.token_hex(12))
    socketio = SocketIO(app, async_mode='threading', max_http_buffer_size=16384,
                        ping_interval=10, ping_timeout=20, logger=False, engineio_logger=False)
    runtime = Runtime(database_path, clock)
    app.extensions['race'] = runtime
    app.extensions['race_socketio'] = socketio
    operator_key = operator_path.read_text(encoding='ascii').strip()

    @app.context_processor
    def asset_revision():
        paths = [*(ROOT / 'static/css').glob('*.css'), *(ROOT / 'static/js').glob('*.js')]
        return {'asset_version': str(max(path.stat().st_mtime_ns for path in paths))}

    def operator():
        return local_request() and session.get('operator') is True

    def require_operator(csrf=False):
        if not operator():
            abort(403)
        if csrf and not secrets.compare_digest(request.headers.get('X-CSRF-Token', ''), session.get('csrf', '-')):
            abort(403)

    @app.after_request
    def headers(response):
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'no-referrer'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['Content-Security-Policy'] = ("default-src 'self'; img-src 'self' data:; "
            "script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self' ws: wss:; "
            "object-src 'none'; base-uri 'self'; frame-ancestors 'none'")
        if request.path.startswith('/api/') or request.path == '/operator' or response.mimetype == 'text/html':
            response.headers['Cache-Control'] = 'no-store'
        elif request.path.endswith(('.js', '.css')):
            response.headers['Cache-Control'] = 'no-cache'
        return response

    @app.get('/operator')
    def unlock():
        if not local_request() or not secrets.compare_digest(request.args.get('key', ''), operator_key):
            abort(403)
        session.clear()
        session.update(operator=True, csrf=secrets.token_urlsafe(32))
        return redirect('/')

    @app.get('/')
    def home():
        if not operator():
            return redirect('/join')
        session.setdefault('csrf', secrets.token_urlsafe(32))
        return render_template('host.html', csrf=session['csrf'], desktop=app.config['DESKTOP_MODE'])

    @app.get('/join')
    def join():
        return render_template('controller.html')

    @app.get('/api/health')
    def health():
        return jsonify(ok=True, ready=runtime.ready, instance=app.config['RUN_INSTANCE'],
                       desktop=app.config['DESKTOP_MODE'], port=app.config.get('RUNNING_PORT', DEFAULTS['port']))

    @app.post('/api/init/<step>')
    def initialize(step):
        require_operator(csrf=True)
        try:
            runtime.initialize(step)
            return jsonify(ok=True)
        except Exception as exc:
            app.logger.exception('Initialization failed: %s', step)
            return jsonify(ok=False, error=str(exc)), 400

    @app.get('/api/config')
    def configuration():
        require_operator()
        settings = runtime.settings
        questions = runtime.store.questions() if runtime.store else []
        return jsonify(settings=settings, addresses=addresses(), advertised_ip=advertised(settings),
                       min_players=MIN_PLAYERS, max_players=MAX_PLAYERS,
                       running_port=app.config.get('RUNNING_PORT', settings['port']),
                       question_count=len(questions), categories=sorted({q['category'] for q in questions}),
                       difficulties=sorted({q['difficulty'] for q in questions}))

    @app.route('/api/network', methods=['GET', 'POST'])
    def network_setup():
        require_operator(csrf=request.method == 'POST')
        try:
            if request.method == 'POST':
                if runtime.store is None:
                    raise GameError('Wait for game initialization to complete')
                if runtime.engine and runtime.engine.room and runtime.engine.room['status'] == 'playing':
                    raise GameError('Network setup can be changed between matches')
                values = request.get_json()
                if not isinstance(values, dict):
                    raise GameError('Choose a network connection')
                mode = values.get('mode')
            else:
                mode = request.args.get('mode', runtime.settings.get('network_mode', 'auto'))
            if mode not in ('auto', 'wifi', 'hotspot'):
                raise GameError('Choose an existing Wi-Fi network or your laptop hotspot')
            candidates = addresses()
            preferred = preferred_address(candidates, mode)
            if request.method == 'POST':
                selected = values.get('address') or (preferred['address'] if preferred else '')
                entry = next((a for a in candidates if a['address'] == selected), None)
                if not entry or (mode == 'hotspot' and not entry['hotspot']) or (mode == 'wifi' and entry['hotspot']):
                    raise GameError('That network is not available. Connect it and press Refresh connections.')
                updated = validate_settings({'network_mode': mode, 'advertised_ip': selected}, runtime.settings)
                with runtime.lock:
                    runtime.store.save_settings(updated)
                    runtime.settings = updated
                    if runtime.engine:
                        with runtime.engine.lock:
                            runtime.engine.settings = updated
                preferred = entry
            if request.method == 'GET':
                runtime.profile_cache = (0, []) # A manual refresh must reflect a changed Wi-Fi name.
            return jsonify(ok=True, mode=mode, addresses=candidates, selected=preferred,
                           profiles=runtime.profiles(),
                           hotspot_available=any(a['hotspot'] for a in candidates))
        except (GameError, ValueError, TypeError) as exc:
            return jsonify(ok=False, error=str(exc)), 400

    @app.get('/api/network/hotspot')
    def hotspot_devices():
        require_operator()
        with runtime.hotspot_lock:
            checked, status = runtime.hotspot_cache
            if status is None or time.monotonic() - checked >= 3:
                status = hotspot_status()
                runtime.hotspot_cache = (time.monotonic(), status)
        response = jsonify(ok=True, **status)
        response.headers['Cache-Control'] = 'no-store'
        return response

    def connection_test(address):
        if not any(a['address'] == address for a in addresses()):
            raise GameError('This laptop no longer has that address. Refresh connections and choose the current Wi-Fi address.')
        with runtime.lock:
            return runtime.connection_tests.setdefault(address, {'token': secrets.token_urlsafe(24), 'visits': []})

    @app.get('/api/network/check')
    def network_check():
        require_operator()
        address = request.args.get('address', '')
        try:
            probe = connection_test(address)
        except GameError as exc:
            return jsonify(ok=False, error=str(exc)), 400
        port = app.config.get('RUNNING_PORT', runtime.settings['port'])
        adapter = next(a for a in addresses() if a['address'] == address)
        profile = next((p for p in runtime.profiles() if p.get('InterfaceAlias') == adapter['adapter']), {})
        url = f'http://{address}:{port}/connection-test?token={probe["token"]}'
        with runtime.lock:
            visits = list(probe['visits'])
        return jsonify(ok=True, address=address, network_name=profile.get('Name', ''),
                       listening=check_local_server(address, port, app.config['RUN_INSTANCE']),
                       test_url=url, test_qr=f'/api/qr?purpose=connection-test&address={address}',
                       phone_reached=bool(visits), phone_visits=visits)

    @app.get('/connection-test')
    def phone_connection_test():
        token = request.args.get('token', '')
        if not token.isascii() or len(token) > 128:
            abort(404)
        with runtime.lock:
            probe = next((p for p in runtime.connection_tests.values()
                          if secrets.compare_digest(p['token'], token)), None)
            if probe is None:
                abort(404)
            local_addresses = {'127.0.0.1', '::1'} | {a['address'] for a in addresses()}
            if request.remote_addr not in local_addresses:
                probe['visits'].append({'address': request.remote_addr, 'at': time.time()})
                probe['visits'] = probe['visits'][-10:]
            code = runtime.engine.room['code'] if runtime.engine and runtime.engine.room else ''
        return render_template('connection_test.html', room_code=code)

    @app.post('/api/system/hotspot')
    def hotspot_settings():
        require_operator(csrf=True)
        try:
            open_hotspot_settings()
            return jsonify(ok=True)
        except (OSError, ValueError) as exc:
            return jsonify(ok=False, error=f'Could not open Mobile Hotspot settings. Open Windows Settings > Network & internet > Mobile hotspot. {exc}'), 400

    @app.post('/api/system/firewall')
    def repair_game_network():
        require_operator(csrf=True)
        if runtime.engine and runtime.engine.room and runtime.engine.room['status'] == 'playing':
            return jsonify(ok=False, error='Repair the connection between matches.'), 400
        if runtime.limited('firewall-repair', maximum=2, seconds=60):
            return jsonify(ok=False, error='A repair was requested recently. Finish the Windows prompt and test the phone connection before trying again.'), 429
        try:
            result = repair_firewall(app.config.get('RUNNING_PORT', runtime.settings['port']))
            return jsonify(ok=True, **result)
        except (OSError, ValueError) as exc:
            return jsonify(ok=False, error=str(exc)), 400

    @app.post('/api/desktop/fullscreen')
    def desktop_fullscreen():
        require_operator(csrf=True)
        if runtime.desktop_window is None:
            return jsonify(ok=False, error='The desktop window is not available'), 400
        runtime.desktop_window.toggle_fullscreen()
        return jsonify(ok=True)

    @app.get('/api/desktop/displays')
    def desktop_displays():
        require_operator()
        if runtime.desktop_window is None:
            return jsonify(ok=False, error='The desktop window is not available'), 400
        from services.desktop import secondary_screens
        try:
            native = getattr(runtime.desktop_window, 'native', None)
            return jsonify(ok=True, secondary=bool(secondary_screens(runtime.desktop_window)),
                           fullscreen=bool(getattr(native, 'is_fullscreen', False)))
        except Exception:
            app.logger.exception('Could not detect displays')
            return jsonify(ok=False, error='Could not detect connected displays.'), 500

    @app.post('/api/desktop/display')
    def desktop_display():
        require_operator(csrf=True)
        if runtime.desktop_window is None:
            return jsonify(ok=False, error='The desktop window is not available'), 400
        from services.desktop import move_to_secondary
        try:
            move_to_secondary(runtime.desktop_window)
            return jsonify(ok=True)
        except (ValueError, RuntimeError) as exc:
            return jsonify(ok=False, error=str(exc)), 400
        except Exception:
            app.logger.exception('Could not move game window to second display')
            return jsonify(ok=False, error='Could not move the game to the second screen.'), 500

    @app.post('/api/settings')
    def settings():
        require_operator(csrf=True)
        try:
            if runtime.engine and runtime.engine.room and runtime.engine.room['status'] == 'playing':
                raise GameError('Settings can be changed between matches')
            values = request.get_json()
            if not isinstance(values, dict):
                raise GameError('Expected settings as an object')
            updated = validate_settings(values, runtime.settings)
            runtime.store.save_settings(updated)
            runtime.settings = updated
            if runtime.engine:
                with runtime.engine.lock:
                    runtime.engine.settings = updated
            return jsonify(ok=True, settings=updated)
        except (ValueError, TypeError) as exc:
            return jsonify(ok=False, error=str(exc)), 400

    @app.get('/api/qr')
    def qr():
        require_operator()
        engine = runtime.engine
        code = engine.room['code'] if engine and engine.room else ''
        port = app.config.get('RUNNING_PORT', runtime.settings['port'])
        if request.args.get('purpose') == 'connection-test':
            address = request.args.get('address', '')
            try:
                probe = connection_test(address)
            except GameError:
                abort(400)
            url = f'http://{address}:{port}/connection-test?token={probe["token"]}'
        else:
            url = f'http://{advertised(runtime.settings)}:{port}/join?room={code}'
        out = io.BytesIO()
        qrcode.make(url).save(out, format='PNG')
        out.seek(0)
        return send_file(out, mimetype='image/png', max_age=0)

    @app.post('/api/shutdown')
    def shutdown():
        require_operator(csrf=True)
        if not app.config['ALLOW_SHUTDOWN']:
            return jsonify(ok=False, error='Shutdown is disabled for this server session'), 400
        if runtime.engine:
            with runtime.engine.lock:
                runtime.engine._commit('server_shutdown')
        def stop():
            if runtime.desktop_window is not None:
                runtime.desktop_window.confirm_close = False
                runtime.desktop_window.destroy()
                return
            (DATA / '.server.pid').unlink(missing_ok=True)
            os._exit(0)
        threading.Timer(.8, stop).start()
        return jsonify(ok=True)

    def snapshot_for(client):
        if not runtime.ready:
            return {'version': 0, 'server_time': clock(), 'room': None, 'initializing': True}
        engine = runtime.engine
        pid = client.get('pid')
        if pid and not any(p['id'] == pid for p in (engine.room or {}).get('players', [])):
            client['pid'] = pid = None
        snap = engine.snapshot(pid, client.get('operator', False))
        # Unjoined controllers can see selections, but never active quiz content.
        if not client.get('operator') and not pid and snap['room']:
            snap['room']['match'] = None
        return snap

    def broadcast():
        for sid, client in list(runtime.clients.items()):
            socketio.emit('state_snapshot', snapshot_for(client), to=sid)

    @socketio.on('connect')
    def connect(auth=None):
        if runtime.limited(('connect', request.remote_addr), 60, 60):
            return False
        with runtime.lock:
            is_operator = operator()
            pid = runtime.engine.authenticate((auth or {}).get('token', '')) if runtime.ready and isinstance(auth, dict) else None
            runtime.clients[request.sid] = {'operator': is_operator, 'pid': pid}
            if pid:
                runtime.engine.connection(pid, True)
            broadcast()

    @socketio.on('disconnect')
    def disconnect(reason=None):
        with runtime.lock:
            client = runtime.clients.pop(request.sid, {})
            runtime.limits.pop(('action', request.sid), None)
            runtime.limits.pop(('chat', request.sid), None)
            pid = client.get('pid')
            if pid and runtime.engine and not any(c.get('pid') == pid for c in runtime.clients.values()):
                try:
                    runtime.engine.connection(pid, False)
                except GameError:
                    pass
            broadcast()

    @socketio.on('sync_time')
    def sync_time(data=None):
        return {'server_time': clock()}

    @socketio.on('request_snapshot')
    def request_snapshot(data=None):
        with runtime.lock:
            client = runtime.clients.get(request.sid)
            if client:
                socketio.emit('state_snapshot', snapshot_for(client), to=request.sid)
        return {'ok': True}

    host_actions = {'create_room', 'cancel_room', 'set_question_mode', 'start_match', 'play_again',
                    'return_lobby', 'end_match', 'restart_match'}

    def handle(name, data):
        with runtime.lock:
            try:
                client = runtime.clients.get(request.sid)
                if not client or not runtime.ready:
                    raise GameError('The host is still preparing the game')
                if runtime.limited(('action', request.sid), 40, 10):
                    raise GameError('Too many requests. Please wait a moment.')
                if name in host_actions and not client['operator']:
                    raise GameError('Only the laptop operator can do that')
                if name not in host_actions and name != 'join_room' and not client.get('pid'):
                    raise GameError('Join the room first')
                if name == 'join_room' and client.get('pid'):
                    raise GameError('You have already joined this room')
                if name == 'lobby_message' and runtime.limited(('chat', request.sid), 4, 5):
                    raise GameError('Please wait before sending another message')
                engine = runtime.engine
                with engine.lock:
                    if engine.tick():
                        broadcast()
                    result = engine.end_match() if name == 'end_match' else engine.act(name, data, client.get('pid'))
                    if name == 'join_room':
                        client['pid'] = result['player_id']
                    broadcast()
                return dict(ok=True, **(result or {}))
            except (GameError, ValueError, TypeError) as exc:
                return {'ok': False, 'error': str(exc)}
            except Exception:
                app.logger.exception('Failed action: %s', name)
                return {'ok': False, 'error': 'Could not save this action. Try again or check data/server.log on the laptop.'}

    for event in host_actions | {'join_room', 'select_character', 'player_ready', 'powerup_selected', 'submit_answer', 'lobby_message'}:
        socketio.on_event(event, lambda data=None, name=event: handle(name, data))

    def timer_loop():
        while True:
            try:
                with runtime.lock:
                    if runtime.ready and runtime.engine.tick():
                        broadcast()
            except Exception:
                app.logger.exception('Game timer error')
            socketio.sleep(.1)

    if not testing:
        socketio.start_background_task(timer_loop)
    return app, socketio


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int)
    parser.add_argument('--no-browser', action='store_true')
    parser.add_argument('--database', type=Path, default=DATABASE)
    args = parser.parse_args()
    errors = validate_assets()
    if errors:
        print('Startup asset validation failed:\n' + '\n'.join(errors))
        raise SystemExit('Run setup.bat to prepare missing local assets.')
    app, socketio = create_app(args.database)
    # Reading stored port does not initialize game state; the splash owns that work.
    settings = dict(DEFAULTS)
    if args.database.exists():
        settings.update(Store(args.database).settings())
    port = args.port or settings['port']
    app.config.update(RUNNING_PORT=port, ALLOW_SHUTDOWN=True)
    (DATA / '.server.pid').write_text(str(os.getpid()), encoding='ascii')
    print(f'BIBLE RACE | Local host: http://127.0.0.1:{port}')
    for entry in addresses():
        print(f"Controller: http://{entry['address']}:{port}/join ({entry['adapter']})")
    print('Use Host Game to choose shared Wi-Fi or laptop hotspot. Exit Game stops the server.')
    logging.getLogger('werkzeug').setLevel(logging.ERROR)
    try:
        if args.no_browser:
            socketio.run(app, host='0.0.0.0', port=port, allow_unsafe_werkzeug=True, use_reloader=False, log_output=False)
        else:
            from services.desktop import run_desktop
            run_desktop(app, socketio, port)
    finally:
        (DATA / '.server.pid').unlink(missing_ok=True)


if __name__ == '__main__':
    if sys.stdout is None or sys.stderr is None:
        DATA.mkdir(exist_ok=True)
        log = (DATA / 'server.log').open('a', encoding='utf-8', buffering=1)
        sys.stdout = sys.stderr = log
    main()
