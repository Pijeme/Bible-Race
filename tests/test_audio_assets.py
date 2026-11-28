import json
from urllib.parse import urlsplit

from config import ROOT
from app import create_app


def test_packaged_audio_is_offline_and_removed_reactions_are_absent():
    manifest = json.loads((ROOT/'static/assets/audio/manifest.json').read_text(encoding='utf-8'))
    assert manifest['music_volume'] == .25
    assert set(manifest['music']) == {'menu', 'race_1', 'race_2', 'race_3'}
    effects = manifest['effects']
    assert {'host', 'mobile', 'both'} == {effect['audience'] for effect in effects.values()}
    assert effects['powerup_selected']['audience'] == 'mobile'
    assert effects['answer_selected']['audience'] == 'mobile'
    for name in ('button_click', 'start_countdown', 'powerup_countdown', 'timer_tick', 'timer_urgent', 'time_up'):
        assert effects[name]['audience'] == 'both'
    for name, effect in effects.items():
        assert not any(part in name for part in ('_happy', '_sad', '_surprised', '_greeting'))
        assert 0 <= effect['volume'] <= 1
    for audio in [*effects.values(), *manifest['music'].values()]:
        url = urlsplit(audio['url'])
        assert not url.scheme and not url.netloc
        assert url.path.startswith('/static/assets/audio/')
        assert (ROOT/url.path.lstrip('/')).stat().st_size > 1000


def test_audio_is_served_to_controllers_with_range_support(tmp_path):
    app, _ = create_app(tmp_path/'audio.db', testing=True)
    client = app.test_client()
    manifest = client.get('/static/assets/audio/manifest.json').json
    with client.get(manifest['music']['race_1']['url'], headers={'Range': 'bytes=0-127'}) as response:
        assert response.status_code == 206
        assert len(response.data) == 128
        assert response.mimetype == 'audio/mpeg'
    page = client.get('/join')
    assert b'/static/js/audio.js' in page.data
    assert b'/static/css/audio.css' in page.data
