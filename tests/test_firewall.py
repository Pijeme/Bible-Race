from types import SimpleNamespace

import pytest

from services import firewall


def test_repair_elevates_only_fixed_script_and_validated_port(monkeypatch):
    calls=[]
    monkeypatch.setattr(firewall.os, 'name', 'nt')
    monkeypatch.setattr(firewall.subprocess, 'run', lambda args, **kwargs: calls.append((args, kwargs)) or SimpleNamespace(returncode=0))
    result=firewall.repair_firewall(8765)
    assert result=={'port':8765,'scope':'LocalSubnet','rule':'BibleRace-LAN-TCP-8765'}
    args, options=calls[0]
    assert args[-2]=='-Command'
    assert 'repair_network.ps1' in args[-1] and "'8765'" in args[-1]
    assert '-Verb RunAs -WindowStyle Hidden -Wait -PassThru' in args[-1]
    for invalid in ('8765; shutdown', True, 80, 65536, 8765.0):
        with pytest.raises(ValueError):
            firewall.repair_firewall(invalid)
    assert len(calls)==1


@pytest.mark.parametrize('code,message', [(1223,'cancelled'),(1,'could not install')])
def test_windows_repair_failure_does_not_report_success(monkeypatch,code,message):
    monkeypatch.setattr(firewall.os,'name','nt')
    monkeypatch.setattr(firewall.subprocess,'run',lambda *a,**k:SimpleNamespace(returncode=code))
    with pytest.raises(ValueError,match=message):
        firewall.repair_firewall(8765)
