"""Isolated hidden WebView2 check using the currently connected monitors."""
from pathlib import Path
import sys
import webview

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from services.desktop import secondary_screens, move_to_secondary

profile = ROOT/'test-results/display-check-profile'
profile.mkdir(parents=True, exist_ok=True)
window = webview.create_window('Bible Race Display Check',
    html='<html><body>Display check</body></html>', hidden=True, width=1000, height=680)
errors = []


def check():
    try:
        assert window.events.loaded.wait(20), 'Test WebView did not load'
        displays = secondary_screens(window)
        print('Available targets:', [(s.name, s.x, s.y, s.width, s.height) for s in displays], flush=True)
        assert displays, 'No second monitor available'
        target = displays[0]
        move_to_secondary(window)
        from System.Windows.Forms import Screen
        actual = Screen.FromControl(window.native)
        assert actual.DeviceName == target.name, (actual.DeviceName, target.name)
        assert window.native.is_fullscreen
        print('PASS: fullscreen on selected monitor', actual.DeviceName,
              'bounds', str(window.native.Bounds), flush=True)
        move_to_secondary(window)
        assert Screen.FromControl(window.native).DeviceName == target.name
        print('PASS: repeated selection stays on that display.', flush=True)
    except Exception as exc:
        errors.append(exc)
        print('FAIL:', repr(exc), flush=True)
    finally:
        window.destroy()


webview.start(check, gui='edgechromium', private_mode=False, storage_path=str(profile))
if errors:
    raise errors[0]
