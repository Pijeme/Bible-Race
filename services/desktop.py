"""Native Windows host window using the installed Edge WebView2 runtime.

No general-purpose JavaScript/Python bridge is exposed. Desktop actions use
the same local operator session and CSRF checks as the rest of the host app.
"""
import ctypes
import json
import os
import re
import threading
import time
from types import SimpleNamespace
from urllib.request import urlopen

from config import DATA


def configure_audio_autoplay():
    """Enable immediate audio in this app's WebView2 process only."""
    key = 'WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS'
    arguments = os.environ.get(key, '')
    # Preserve unrelated embedding options, replacing an older autoplay policy.
    remaining = re.sub(r'(?<!\S)--autoplay-policy=\S+\s*', '', arguments).strip()
    os.environ[key] = (remaining + ' --autoplay-policy=no-user-gesture-required').strip()


def secondary_screens(window=None):
    # pywebview's move API scales coordinates by the *current* screen DPI.
    # Use WinForms monitor rectangles consistently for Windows placement.
    try:
        from System.Windows.Forms import Screen
        monitors = list(Screen.AllScreens)
        if len(monitors) < 2:
            return []
        current = Screen.FromControl(window.native).DeviceName if window is not None and window.native else None
        selected = getattr(window, '_race_display_name', None)
        candidates = [s for s in monitors if s.DeviceName == selected] if selected else []
        if not candidates:
            candidates = [s for s in monitors if s.DeviceName != current] if current else [s for s in monitors if not s.Primary]
        return [SimpleNamespace(x=s.Bounds.X, y=s.Bounds.Y, width=s.Bounds.Width,
                height=s.Bounds.Height, name=s.DeviceName, native_screen=s) for s in candidates]
    except ImportError:
        pass
    import webview
    screens = webview.screens
    primary = next((s for s in screens if s.x <= 0 < s.x + s.width and s.y <= 0 < s.y + s.height), None)
    return [s for s in screens if s is not primary] if primary else screens[1:]


def move_to_secondary(window):
    screens = secondary_screens(window)
    if not screens:
        raise ValueError('The second screen is no longer connected.')
    screen = screens[0]
    if getattr(screen, 'native_screen', None) is not None:
        _place_windows_display(window, screen)
        window._race_display_name = screen.name
        return
    if window.native and window.native.is_fullscreen:
        window.toggle_fullscreen()
    window.restore()
    window.move(screen.x + 20, screen.y + 20)
    window.toggle_fullscreen()


def _place_windows_display(window, screen):
    """Restore, fit, move and enter fullscreen atomically on the GUI thread."""
    from System import Action
    from System.Drawing import Rectangle
    from System.Windows.Forms import Screen, FormWindowState
    native = window.native
    errors = []

    def place():
        try:
            target = next((s for s in Screen.AllScreens if s.DeviceName == screen.name), None)
            if target is None:
                raise ValueError('The second screen is no longer connected.')
            bounds = target.Bounds
            if native.is_fullscreen:
                native.toggle_fullscreen()
            native.WindowState = FormWindowState.Normal
            # First fit entirely on the target so fullscreen cannot choose the
            # laptop because most of the restored window overlaps its screen.
            native.Bounds = Rectangle(bounds.X + 10, bounds.Y + 10,
                                      min(960, bounds.Width - 20), min(640, bounds.Height - 20))
            native.toggle_fullscreen()
            if Screen.FromControl(native).DeviceName != target.DeviceName:
                raise RuntimeError('The game did not move to the selected display. Set Windows projection to Extend, then try again.')
        except Exception as exc:
            errors.append(exc)

    if native.InvokeRequired:
        native.Invoke(Action(place))
    else:
        place()
    if errors:
        raise errors[0]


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
    configure_audio_autoplay()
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
