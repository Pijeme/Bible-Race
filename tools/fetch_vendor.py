"""First-time setup only. Runtime never fetches this dependency."""
from pathlib import Path
from urllib.request import urlopen

root = Path(__file__).resolve().parents[1]
dest = root / 'static/vendor/socket.io.min.js'
dest.parent.mkdir(parents=True, exist_ok=True)
if not dest.exists():
    url = 'https://cdn.socket.io/4.8.1/socket.io.min.js'
    with urlopen(url, timeout=45) as response:
        body = response.read()
    if b'Socket.IO' not in body[:1000] or len(body) < 10000:
        raise SystemExit('Invalid Socket.IO distribution')
    dest.write_bytes(body)
print('Local Socket.IO client: ' + str(dest))
