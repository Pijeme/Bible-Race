import json
from pathlib import Path

import pytest

from app import create_app


@pytest.fixture
def server(store,clock,monkeypatch):
    monkeypatch.setattr('app.network_profiles',lambda:[])
    app,io=create_app(store.path,testing=True,clock=clock)
    app.extensions['race'].initialize('database')
    app.extensions['race'].initialize('questions')
    app.extensions['race'].initialize('engine')
    app.extensions['race'].initialize('multiplayer')
    return app,io


def operator_client(app):
    client=app.test_client()
    with client.session_transaction()as s:s.update(operator=True,csrf='test-csrf')
    return client


def test_hotspot_count_requires_host_and_refreshes_after_cache(server,monkeypatch):
    app,_=server
    calls=[]
    def status():
        calls.append(True)
        return {'available':True,'enabled':True,'connected':len(calls),'capacity':8}
    monkeypatch.setattr('app.hotspot_status',status)
    assert app.test_client().get('/api/network/hotspot').status_code==403
    host=operator_client(app)
    result=host.get('/api/network/hotspot')
    assert result.json['connected']==1 and result.headers['Cache-Control']=='no-store'
    assert host.get('/api/network/hotspot').json['connected']==1
    assert len(calls)==1
    app.extensions['race'].hotspot_cache=(0,result.json)
    assert host.get('/api/network/hotspot').json['connected']==2


def test_host_controls_require_operator_session(server):
    app,io=server
    public=app.test_client()
    assert public.get('/api/config').status_code==403
    assert public.post('/api/settings',json={}).status_code==403
    phone=io.test_client(app)
    assert not phone.emit('create_room',{},callback=True)['ok']
    host=io.test_client(app,flask_test_client=operator_client(app))
    assert host.emit('create_room',{},callback=True)['ok']
    assert not phone.emit('start_match',{},callback=True)['ok']
    assert not phone.emit('restart_match',{},callback=True)['ok']
    phone.disconnect();host.disconnect()


def test_display_controls_require_local_operator_and_csrf(server, monkeypatch):
    app, io = server
    calls = []
    app.extensions['race'].desktop_window = object()
    monkeypatch.setattr('services.desktop.secondary_screens', lambda window=None: [object()])
    monkeypatch.setattr('services.desktop.move_to_secondary', lambda window: calls.append(window))
    phone = app.test_client()
    host = operator_client(app)
    assert phone.get('/api/desktop/displays').status_code == 403
    assert phone.post('/api/desktop/display', json={}).status_code == 403
    assert host.post('/api/desktop/display', json={}).status_code == 403
    assert host.get('/api/desktop/displays').json['secondary']
    assert host.post('/api/desktop/display', json={}, headers={'X-CSRF-Token': 'test-csrf'}).json['ok']
    assert calls == [app.extensions['race'].desktop_window]


def test_second_display_moves_and_fills_window(monkeypatch):
    from types import SimpleNamespace
    from services.desktop import move_to_secondary
    screen = SimpleNamespace(x=-1920, y=0, width=1920, height=1080)
    monkeypatch.setattr('services.desktop.secondary_screens', lambda window=None: [screen])
    class Window:
        native = SimpleNamespace(is_fullscreen=True)
        calls = []
        def toggle_fullscreen(self): self.calls.append('fullscreen')
        def restore(self): self.calls.append('restore')
        def move(self,x,y): self.calls.append(('move',x,y))
    window = Window()
    move_to_secondary(window)
    assert window.calls == ['fullscreen', 'restore', ('move', -1900, 20), 'fullscreen']


def test_desktop_autoplay_preserves_other_webview_options(monkeypatch):
    import os
    from services.desktop import configure_audio_autoplay
    key = 'WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS'
    monkeypatch.setenv(key, '--example="one  two" --autoplay-policy=document-user-activation-required --remote-debugging-port=9229')
    configure_audio_autoplay()
    configure_audio_autoplay()
    assert os.environ[key].count('--autoplay-policy=') == 1
    assert '--autoplay-policy=no-user-gesture-required' in os.environ[key]
    assert '--remote-debugging-port=9229' in os.environ[key]
    assert '--example="one  two"' in os.environ[key]


def test_firewall_repair_requires_local_operator_csrf_and_uses_running_port(server,monkeypatch):
    app,io=server
    calls=[]
    monkeypatch.setattr('app.repair_firewall',lambda port:calls.append(port)or{'port':port,'scope':'LocalSubnet','rule':f'BibleRace-LAN-TCP-{port}'})
    public=app.test_client();host=operator_client(app)
    assert public.post('/api/system/firewall',json={}).status_code==403
    assert host.post('/api/system/firewall',json={}).status_code==403
    assert host.post('/api/system/firewall',json={},headers={'X-CSRF-Token':'test-csrf'},environ_base={'REMOTE_ADDR':'192.168.1.88'}).status_code==403
    assert not calls
    app.config['RUNNING_PORT']=8891
    response=host.post('/api/system/firewall',json={'port':22,'command':'ignored'},headers={'X-CSRF-Token':'test-csrf'})
    assert response.json['ok'] and response.json['port']==8891 and calls==[8891]


def test_firewall_repair_is_not_available_during_match(server,monkeypatch):
    from conftest import running
    app,io=server;running(app.extensions['race'].engine)
    monkeypatch.setattr('app.repair_firewall',lambda _:pytest.fail('Repair must not launch during play'))
    response=operator_client(app).post('/api/system/firewall',json={},headers={'X-CSRF-Token':'test-csrf'})
    assert response.status_code==400 and 'between matches' in response.json['error']


def test_csrf_and_network_host_protection(server):
    app,io=server;client=operator_client(app)
    assert client.post('/api/settings',json={}).status_code==403
    assert client.post('/api/settings',json={'question_seconds':30},headers={'X-CSRF-Token':'test-csrf'}).status_code==200
    assert client.get('/api/config',environ_base={'REMOTE_ADDR':'192.168.137.9'}).status_code==403
    assert client.get('/operator?key=wrong').status_code==403


def test_socket_reconnection_uses_token_and_refresh_retains_game(server):
    app,io=server;host=io.test_client(app,flask_test_client=operator_client(app))
    host.emit('create_room',{},callback=True)
    runtime=app.extensions['race'];code=runtime.engine.room['code']
    phone=io.test_client(app)
    result=phone.emit('join_room',{'room_code':code,'nickname':'Phone','character':'ant'},callback=True)
    assert result['ok'];pid=result['player_id']
    phone.emit('player_ready',{'ready':True},callback=True)
    phone.disconnect();assert not runtime.engine.player(pid)['connected']
    replacement=io.test_client(app,auth={'token':result['token']})
    assert runtime.engine.player(pid)['connected']
    snapshots=[m['args'][0]for m in replacement.get_received()if m['name']=='state_snapshot']
    assert snapshots[-1]['me']['character']=='ant'
    host.disconnect()
    host=io.test_client(app,flask_test_client=operator_client(app))
    assert runtime.engine.room['code']==code
    replacement.disconnect();host.disconnect()


def test_chat_rate_limit_and_html_payload_stays_data(server):
    app,io=server;host=io.test_client(app,flask_test_client=operator_client(app))
    host.emit('create_room',{},callback=True)
    phone=io.test_client(app);code=app.extensions['race'].engine.room['code']
    phone.emit('join_room',{'room_code':code,'nickname':'<b>Name</b>','character':'ant'},callback=True)
    results=[phone.emit('lobby_message',{'message':'<script>fixture</script>'},callback=True)for _ in range(5)]
    assert sum(r['ok']for r in results)==4
    assert 'wait' in results[-1]['error'].lower()
    phone.disconnect();host.disconnect()


def test_init_errors_are_retryable_and_settings_validate(server):
    app,io=server;client=operator_client(app);headers={'X-CSRF-Token':'test-csrf'}
    assert client.post('/api/init/unknown',json={},headers=headers).status_code==400
    assert client.post('/api/init/ready',json={},headers=headers).json['ok']
    for settings in ({'question_seconds':0},{'advertised_ip':'not-ip'},{'port':80},{'difficulties':'Test'}):
        assert client.post('/api/settings',json=settings,headers=headers).status_code==400


def test_network_setup_selects_actual_wifi_or_hotspot_and_persists(server,monkeypatch):
    app,io=server
    adapters=[{'address':'192.168.137.1','adapter':'Local Area Connection* 2','hotspot':True,'kind':'hotspot'},
              {'address':'192.168.1.12','adapter':'Wi-Fi','hotspot':False,'kind':'wifi'}]
    monkeypatch.setattr('app.addresses',lambda:adapters)
    monkeypatch.setattr('services.network.addresses',lambda:adapters)
    client=operator_client(app);headers={'X-CSRF-Token':'test-csrf'}
    assert client.get('/api/network?mode=wifi').json['selected']['address']=='192.168.1.12'
    assert client.get('/api/network?mode=hotspot').json['selected']['address']=='192.168.137.1'
    for mode,address in(('wifi','192.168.1.12'),('hotspot','192.168.137.1')):
        response=client.post('/api/network',json={'mode':mode,'address':address},headers=headers)
        assert response.status_code==200
        assert app.extensions['race'].store.settings()['advertised_ip']==address
        config=client.get('/api/config').json
        assert config['advertised_ip']==address and config['settings']['network_mode']==mode
        assert config['min_players']==2 and config['max_players']==8
        assert client.get('/api/qr').mimetype=='image/png'
    assert client.post('/api/network',json={'mode':'wifi','address':'192.168.137.1'},headers=headers).status_code==400
    assert client.post('/api/network',json={'mode':'wifi','address':'203.0.113.4'},headers=headers).status_code==400


def test_no_hotspot_yet_is_reported_without_assuming_it_is_on(server,monkeypatch):
    app,io=server;client=operator_client(app)
    monkeypatch.setattr('app.addresses',lambda:[])
    result=client.get('/api/network?mode=hotspot').json
    assert result['selected']is None and not result['hotspot_available']
    assert client.post('/api/network',json={'mode':'hotspot'},headers={'X-CSRF-Token':'test-csrf'}).status_code==400


def test_native_and_hotspot_actions_require_local_operator_and_csrf(server,monkeypatch):
    app,io=server;opened=[]
    monkeypatch.setattr('app.open_hotspot_settings',lambda:opened.append(True))
    client=operator_client(app);public=app.test_client()
    for path in('/api/network','/api/system/hotspot','/api/desktop/fullscreen'):
        assert public.post(path,json={}).status_code==403
        assert client.post(path,json={}).status_code==403
    assert public.get('/api/network').status_code==403
    assert client.post('/api/system/hotspot',json={},headers={'X-CSRF-Token':'test-csrf'}).json['ok']
    assert opened==[True]
    assert client.post('/api/system/hotspot',json={},headers={'X-CSRF-Token':'test-csrf'},environ_base={'REMOTE_ADDR':'192.168.137.8'}).status_code==403


def test_two_ready_players_can_start_without_filling_eight_slots(server):
    app,io=server;host=io.test_client(app,flask_test_client=operator_client(app))
    host.emit('create_room',{},callback=True)
    phones=[];code=app.extensions['race'].engine.room['code']
    for i,character in enumerate(('donkey','ant')):
        phone=io.test_client(app);phones.append(phone)
        assert phone.emit('join_room',{'room_code':code,'nickname':f'Racer{i}','character':character},callback=True)['ok']
        if i==0:assert not host.emit('start_match',{},callback=True)['ok']
        phone.emit('player_ready',{'ready':True},callback=True)
    assert host.emit('start_match',{},callback=True)['ok']
    assert not host.emit('set_question_mode',{'question_mode':'new_believers'},callback=True)['ok']
    assert len(app.extensions['race'].engine.room['players'])==2
    for phone in phones:phone.disconnect()
    host.disconnect()


def test_only_moderator_can_change_question_mode_in_waiting_room(server):
    app, io = server
    host = io.test_client(app, flask_test_client=operator_client(app))
    host.emit('create_room', {}, callback=True)
    engine = app.extensions['race'].engine
    assert engine.snapshot()['room']['question_mode'] == 'pastor'
    phone = io.test_client(app)
    assert phone.emit('join_room', {'room_code': engine.room['code'], 'nickname': 'Racer',
                                   'character': 'ant'}, callback=True)['ok']
    choice = {'question_mode': 'sunday_school_teacher'}
    assert not phone.emit('set_question_mode', choice, callback=True)['ok']
    assert not host.emit('set_question_mode', {'question_mode': 'unknown'}, callback=True)['ok']
    assert host.emit('set_question_mode', choice, callback=True)['ok']
    assert engine.snapshot()['room']['question_mode'] == choice['question_mode']
    phone.disconnect()
    host.disconnect()


def test_phone_connection_probe_confirms_remote_phone_only_and_is_per_adapter(server,monkeypatch):
    from urllib.parse import urlsplit
    app,io=server;client=operator_client(app);phone=app.test_client()
    adapters=[{'address':'192.168.1.12','adapter':'Wi-Fi','kind':'wifi','hotspot':False},
              {'address':'192.168.137.1','adapter':'Hotspot','kind':'hotspot','hotspot':True}]
    monkeypatch.setattr('app.addresses',lambda:adapters)
    monkeypatch.setattr('app.network_profiles',lambda:[{'Name':'Test WiFi','InterfaceAlias':'Wi-Fi'}])
    calls=[]
    monkeypatch.setattr('app.check_local_server',lambda address,port,instance:calls.append((address,port))or True)
    assert phone.get('/api/network/check?address=192.168.1.12').status_code==403
    assert client.get('/api/network/check?address=203.0.113.1').status_code==400
    assert not calls
    result=client.get('/api/network/check?address=192.168.1.12').json
    assert result['listening'] and not result['phone_reached'] and result['network_name']=='Test WiFi'
    url=urlsplit(result['test_url']);path=url.path+'?'+url.query
    assert client.get(path).status_code==200 # Opening locally does not prove phone access.
    assert not client.get('/api/network/check?address=192.168.1.12').json['phone_reached']
    response=phone.get(path,environ_base={'REMOTE_ADDR':'192.168.1.88'})
    assert response.status_code==200 and b'Connection successful'in response.data
    result=client.get('/api/network/check?address=192.168.1.12').json
    assert result['phone_reached'] and result['phone_visits'][-1]['address']=='192.168.1.88'
    assert not client.get('/api/network/check?address=192.168.137.1').json['phone_reached']
    assert client.get(result['test_qr']).mimetype=='image/png'
    assert phone.get('/connection-test?token=wrong').status_code==404
