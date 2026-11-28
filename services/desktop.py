"""Native Windows host window using the installed Edge WebView2 runtime.

No general-purpose JavaScript/Python bridge is exposed. Desktop actions use
the same local operator session and CSRF checks as the rest of the host app.
"""
import ctypes
import json
import threading
import time
from urllib.request import urlopen

from config import DATA


def secondary_screens():
    import webview
    screens = webview.screens
    primary = next((s for s in screens if s.x <= 0 < s.x + s.width and s.y <= 0 < s.y + s.height), None)
    return [s for s in screens if s is not primary] if primary else screens[1:]


def move_to_secondary(window):
    screens = secondary_screens()
    if not screens:
        raise ValueError('The second screen is no longer connected.')
    screen = screens[0]
    if window.native and window.native.is_fullscreen:
        window.toggle_fullscreen()
    window.restore()
    window.move(screen.x + 20, screen.y + 20)
    window.toggle_fullscreen()


def focus_existing_window(pid):
    found = []
    callback_type = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def visit(handle, _):
        owner = ctypes.c_ulong()
        ctypes.windll.user32.GetWindowThreadProcessId(handle, ctypes.byref(owner))
        title = ctypes.create_unicode_buffer(256)
        ctypes.windll.user32.GetWindowTextW(handle, title, len(title))
        if owner.value == pid and title.value == 'BIBLE RACE':
            found.append(handle)
        return True
    ctypes.windll.user32.EnumWindows(callback_type(visit), 0)
    if not found:
        return False
    handle = found[0]
    if ctypes.windll.user32.IsIconic(handle):
        ctypes.windll.user32.ShowWindow(handle, 9)
    ctypes.windll.user32.SetForegroundWindow(handle)
    return True


def run_desktop(app, socketio, port, *, hidden=False, debug_port=None, profile_path=None):
    import webview

    app.config['DESKTOP_MODE'] = True
    if debug_port is not None:
        webview.settings['REMOTE_DEBUGGING_PORT'] = debug_port
    errors = []

    def serve():
        try:
            socketio.run(app, host='0.0.0.0', port=port, allow_unsafe_werkzeug=True,
                         use_reloader=False, log_output=False)
        except BaseException as exc:
            errors.append(exc)

    threading.Thread(target=serve, daemon=True, name='bible-race-server').start()
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if errors:
            raise RuntimeError(f'Could not start the local game server: {errors[0]}')
        try:
            with urlopen(f'http://127.0.0.1:{port}/api/health', timeout=.5) as response:
                if json.load(response).get('instance') == app.config['RUN_INSTANCE']:
                    break
        except (OSError, ValueError):
            pass
        time.sleep(.1)
    else:
        raise RuntimeError(f'The local game server did not start on port {port}. Check data/server.log.')

    key = (DATA / '.operator-key').read_text(encoding='ascii').strip()
    window = webview.create_window('BIBLE RACE', f'http://127.0.0.1:{port}/operator?key={key}',
                                   width=1366, height=820, min_size=(960, 640),
                                   maximized=not hidden, hidden=hidden, background_color='#071325', confirm_close=True,
                                   localization={'global.quitConfirmation':
                                       'Close Bible Race and stop the local game server? Match progress is saved.'})
    app.extensions['race'].desktop_window = window
    profile = profile_path or DATA / 'desktop-profile'
    profile.mkdir(exist_ok=True)
    try:
        webview.start(gui='edgechromium', private_mode=False, storage_path=str(profile))
    finally:
        runtime = app.extensions['race']
        with runtime.lock:
            if runtime.engine:
                with runtime.engine.lock:
                    runtime.engine._commit('desktop_closed')
        runtime.desktop_window = None
