"""Reopen our existing server or launch it. Stop only a verified owned process."""
import argparse
import json
import subprocess
import sys
import traceback
from pathlib import Path
from urllib.request import urlopen

import psutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from config import DATA, DATABASE, DEFAULTS
from database import Store
from services.desktop import focus_existing_window


def owned_process():
    try:
        pid = int((DATA / '.server.pid').read_text(encoding='ascii'))
        process = psutil.Process(pid)
        command = process.cmdline()
        if not any(Path(a).resolve() == ROOT / 'app.py' for a in command[1:] if not a.startswith('-')):
            return None
        if Path(process.cwd()).resolve() != ROOT:
            return None
        return process
    except (OSError, ValueError, psutil.Error):
        return None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--stop', action='store_true')
    args = parser.parse_args()
    process = owned_process()
    if args.stop:
        if process:
            process.terminate()
            print('Bible Race server stopped. Progress remains in the local database.')
            (DATA / '.server.pid').unlink(missing_ok=True)
        else:
            print('No running Bible Race server was found.')
        return 0
    settings = dict(DEFAULTS)
    if DATABASE.exists():
        settings.update(Store(DATABASE).settings())
    port = settings['port']
    if process:
        try:
            with urlopen(f'http://127.0.0.1:{port}/api/health', timeout=3) as response:
                health = json.load(response)
                if not health.get('ok'):
                    raise ValueError('Unexpected response')
            if not health.get('desktop'):
                raise RuntimeError('A server-only session is running. Stop it with shutdown_game.bat, then launch Bible Race again.')
            if not focus_existing_window(process.pid):
                raise RuntimeError('Bible Race is still opening. Give the desktop window a moment to appear.')
            print('Focused the running Bible Race desktop window.')
            return 0
        except Exception as exc:
            raise RuntimeError(str(exc) or 'A Bible Race process is already running. Stop it before restarting.') from exc
    process = subprocess.Popen([sys.executable, str(ROOT / 'app.py')], cwd=ROOT,
                               stdout=sys.stdout, stderr=sys.stderr,
                               creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    result = process.wait()
    if result:
        raise RuntimeError('Bible Race could not open. Check data/server.log. Run setup.bat for missing Python dependencies; see README.md for Microsoft Edge WebView2 Runtime setup.')
    return 0


if __name__ == '__main__':
    if sys.stdout is None or sys.stderr is None:
        DATA.mkdir(exist_ok=True)
        log = (DATA / 'server.log').open('a', encoding='utf-8', buffering=1)
        sys.stdout = sys.stderr = log
    try:
        raise SystemExit(main())
    except Exception as exc:
        traceback.print_exc()
        if sys.platform == 'win32':
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, str(exc), 'BIBLE RACE', 0x10)
        raise SystemExit(1)
