from types import SimpleNamespace
import json
import socket

import pytest

from services import network


def test_adapter_detection_ignores_down_and_loopback_and_identifies_hotspot(monkeypatch):
    entry=lambda ip:SimpleNamespace(family=socket.AF_INET,address=ip)
    monkeypatch.setattr(network.psutil,'net_if_addrs',lambda:{
        'Wi-Fi':[entry('192.168.1.12')],
        'Local Area Connection* 2':[entry('192.168.137.1')],
        'Disconnected':[entry('10.10.1.2')],
        'Loopback':[entry('127.0.0.1')],
    })
    monkeypatch.setattr(network.psutil,'net_if_stats',lambda:{'Disconnected':SimpleNamespace(isup=False)})
    found=network.addresses()
    assert len(found)==2
    assert found[0]['hotspot']
    assert found[1]['kind']=='wifi'
    assert network.preferred_address(found,'wifi')['address']=='192.168.1.12'
    assert network.preferred_address(found,'hotspot')['address']=='192.168.137.1'


def test_wifi_selection_does_not_use_hotspot_or_virtual_adapter_when_wifi_available():
    candidates=[{'address':'192.168.137.1','hotspot':True,'kind':'hotspot'},
                {'address':'172.16.1.1','hotspot':False,'kind':'other'},
                {'address':'192.168.1.12','hotspot':False,'kind':'wifi'}]
    assert network.preferred_address(candidates,'wifi')['address']=='192.168.1.12'
    assert network.preferred_address(candidates[1:],'hotspot')is None
    assert network.preferred_address([],'wifi')is None


def test_hotspot_button_opens_only_fixed_windows_settings_uri(monkeypatch):
    opened=[]
    monkeypatch.setattr(network.os,'startfile',opened.append,raising=False)
    monkeypatch.setattr(network.os,'name','nt')
    network.open_hotspot_settings()
    assert opened==['ms-settings:network-mobilehotspot']


def test_stale_hotspot_address_is_not_advertised_for_wifi(monkeypatch):
    adapters=[{'address':'192.168.137.1','hotspot':True,'kind':'hotspot'},
              {'address':'192.168.1.12','hotspot':False,'kind':'wifi'}]
    monkeypatch.setattr(network,'addresses',lambda:adapters)
    assert network.advertised({'network_mode':'wifi','advertised_ip':'192.168.137.1'})=='192.168.1.12'
    assert network.advertised({'network_mode':'wifi','advertised_ip':'192.168.1.99'})=='192.168.1.12'
    assert network.advertised({'network_mode':'hotspot','advertised_ip':'192.168.1.12'})=='192.168.137.1'


def test_windows_network_name_is_read_without_changing_settings(monkeypatch):
    monkeypatch.setattr(network.os,'name','nt')
    calls=[]
    def run(args,**kwargs):
        calls.append(args)
        return SimpleNamespace(returncode=0,stdout='{"Name":"Test WiFi","InterfaceAlias":"Wi-Fi","Category":"Public"}')
    monkeypatch.setattr(network.subprocess,'run',run)
    assert network.network_profiles()[0]['Name']=='Test WiFi'
    assert 'Get-NetConnectionProfile'in calls[0][-1]
    assert 'Set-Net'not in calls[0][-1]


@pytest.mark.parametrize('enabled,count', [(True,3),(True,0),(False,0)])
def test_hotspot_count_reads_windows_without_changing_hotspot(monkeypatch, enabled, count):
    monkeypatch.setattr(network.os,'name','nt')
    calls=[]
    def run(args,**kwargs):
        calls.append(args[-1])
        return SimpleNamespace(returncode=0,stdout=json.dumps({'available':True,'enabled':enabled,'connected':count,'capacity':8}))
    monkeypatch.setattr(network.subprocess,'run',run)
    assert network.hotspot_status()=={'available':True,'enabled':enabled,'connected':count,'capacity':8}
    assert 'ClientCount' in calls[0]
    assert 'GetConnectionProfiles' in calls[0]  # Works without an internet profile.
    assert 'StartTethering' not in calls[0] and 'StopTethering' not in calls[0]


@pytest.mark.parametrize('value', ['', '{bad', '{"available":false}', '{"available":true,"enabled":true,"connected":-1,"capacity":8}', '{"available":true,"enabled":true,"connected":99,"capacity":8}'])
def test_unknown_hotspot_count_is_not_reported_as_zero(monkeypatch, value):
    monkeypatch.setattr(network.os,'name','nt')
    monkeypatch.setattr(network.subprocess,'run',lambda *a,**kw:SimpleNamespace(returncode=0,stdout=value))
    status=network.hotspot_status()
    assert status['available'] is False and status['connected'] is None


def test_hotspot_count_timeout_is_nonfatal(monkeypatch):
    monkeypatch.setattr(network.os,'name','nt')
    def timeout(*a,**kw):
        raise network.subprocess.TimeoutExpired('powershell.exe',5)
    monkeypatch.setattr(network.subprocess,'run',timeout)
    assert network.hotspot_status()['connected'] is None
