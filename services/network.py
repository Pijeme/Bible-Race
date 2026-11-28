import ipaddress
import os
import socket
import json
import subprocess
from urllib.request import ProxyHandler, build_opener

import psutil


def addresses():
    result = []
    stats = psutil.net_if_stats()
    for adapter, entries in psutil.net_if_addrs().items():
        if adapter in stats and not stats[adapter].isup:
            continue
        for entry in entries:
            if entry.family != socket.AF_INET:
                continue
            ip = ipaddress.ip_address(entry.address)
            if ip.is_loopback or ip.is_link_local or ip.is_unspecified:
                continue
            hotspot = entry.address.startswith('192.168.137.') or 'local area connection*' in adapter.lower()
            lower = adapter.lower()
            kind = 'hotspot' if hotspot else 'wifi' if any(n in lower for n in ('wi-fi', 'wifi', 'wireless', 'wlan')) else 'ethernet' if 'ethernet' in lower and 'virtual' not in lower and not lower.startswith('v') else 'other'
            result.append({'address': entry.address, 'adapter': adapter, 'hotspot': hotspot, 'kind': kind,
                           'netmask': entry.netmask if hasattr(entry, 'netmask') else None})
    return sorted(result, key=lambda a: (not a['hotspot'], a['address']))


def advertised(settings):
    candidates = addresses()
    chosen = preferred_address(candidates, settings.get('network_mode', 'auto'))
    saved = settings.get('advertised_ip')
    current = next((a for a in candidates if a['address'] == saved), None)
    mode = settings.get('network_mode', 'auto')
    if current and (mode != 'wifi' or not current['hotspot']) and (mode != 'hotspot' or current['hotspot']):
        return saved
    return chosen['address'] if chosen else (saved if mode == 'auto' and saved else '127.0.0.1')


def network_profiles():
    """Read the Windows network name/profile without changing network settings."""
    if os.name != 'nt':
        return []
    script = ("[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new(); "
              "Get-NetConnectionProfile | Select-Object Name,InterfaceAlias,"
              "@{Name='Category';Expression={$_.NetworkCategory.ToString()}} | ConvertTo-Json -Compress")
    try:
        result = subprocess.run(['powershell.exe', '-NoLogo', '-NoProfile', '-NonInteractive', '-Command', script],
                                capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=5,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        data = json.loads(result.stdout) if result.returncode == 0 and result.stdout.strip() else []
        return data if isinstance(data, list) else [data] if isinstance(data, dict) else []
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return []


def hotspot_status():
    """Read Windows' hotspot client count, including devices not yet in a room.

    Never starts/stops tethering or reports cached ARP entries as live devices.
    ClientCount: https://learn.microsoft.com/en-us/uwp/api/windows.networking.networkoperators.networkoperatortetheringmanager.clientcount
    """
    unknown = {'available': False, 'enabled': None, 'connected': None, 'capacity': None}
    if os.name != 'nt':
        return unknown
    script = r'''
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new()
try {
  $connectivity = [Windows.Networking.Connectivity.NetworkInformation,Windows.Networking.Connectivity,ContentType=WindowsRuntime]
  $tethering = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager,Windows.Networking.NetworkOperators,ContentType=WindowsRuntime]
  $primary = $connectivity::GetInternetConnectionProfile()
  $profiles = @($primary) + @($connectivity::GetConnectionProfiles())
  $off = $null
  foreach ($profile in $profiles) {
    if ($null -eq $profile) { continue }
    try {
      $manager = $tethering::CreateFromConnectionProfile($profile)
      $state = $manager.TetheringOperationalState.ToString()
      if ($state -eq 'On') {
        @{available=$true; enabled=$true; connected=[int]$manager.ClientCount; capacity=[int]$manager.MaxClientCount} | ConvertTo-Json -Compress
        exit 0
      }
      if ($state -eq 'Off') { $off = $manager }
    } catch { }
  }
  if ($null -ne $off) {
    @{available=$true; enabled=$false; connected=0; capacity=[int]$off.MaxClientCount} | ConvertTo-Json -Compress
    exit 0
  }
} catch { }
@{available=$false; enabled=$null; connected=$null; capacity=$null} | ConvertTo-Json -Compress
'''
    try:
        result = subprocess.run(['powershell.exe', '-NoLogo', '-NoProfile', '-NonInteractive', '-Command', script],
                                capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=5,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        data = json.loads(result.stdout) if result.returncode == 0 else None
        if not isinstance(data, dict) or data.get('available') is not True:
            return unknown
        count, capacity = data.get('connected'), data.get('capacity')
        if type(count) is not int or count < 0 or type(capacity) is not int or capacity < 1 or count > capacity or type(data.get('enabled')) is not bool:
            return unknown
        return {'available': True, 'enabled': data['enabled'], 'connected': count, 'capacity': capacity}
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return unknown


def check_local_server(address, port, instance):
    """Confirm this instance listens on its selected LAN address, bypassing proxies.

    This verifies laptop-side binding only. A phone probe is needed to verify
    that the Wi-Fi router actually permits the phone-to-laptop connection.
    """
    try:
        with build_opener(ProxyHandler({})).open(f'http://{address}:{int(port)}/api/health', timeout=1.5) as response:
            return json.load(response).get('instance') == instance
    except (OSError, ValueError):
        return False


def preferred_address(candidates, mode='auto'):
    if mode == 'hotspot':
        return next((a for a in candidates if a['hotspot']), None)
    if mode == 'wifi':
        available = [a for a in candidates if not a['hotspot']]
        priority = {'wifi': 0, 'ethernet': 1, 'other': 2}
        return min(available, key=lambda a: priority.get(a.get('kind', 'other'), 2), default=None)
    return next(iter(candidates), None)


def open_hotspot_settings():
    """Open the fixed Windows settings page; never execute client-provided commands."""
    if os.name != 'nt':
        raise ValueError('Open your system Wi-Fi/hotspot settings manually on this computer.')
    os.startfile('ms-settings:network-mobilehotspot')


def validate_settings(values, current):
    updated = dict(current)
    updated.pop('unanswered_movement', None)
    numeric = {'question_seconds': (5, 120), 'reveal_seconds': (1, 15),
               'animation_speed': (.5, 2), 'display_scale': (.75, 1.4), 'port': (1024, 65535)}
    for key, value in values.items():
        if key not in updated:
            raise ValueError('Unknown setting: ' + key)
        if key in numeric:
            number = float(value)
            low, high = numeric[key]
            if not low <= number <= high:
                raise ValueError(f'{key} must be between {low} and {high}')
            updated[key] = int(number) if key in ('question_seconds', 'port') else number
        elif key in ('categories', 'difficulties'):
            if not isinstance(value, list) or any(not isinstance(v, str) for v in value):
                raise ValueError('Filters must be lists of names')
            if key == 'difficulties' and value:
                raise ValueError('Choose the question level in the waiting room.')
            updated[key] = value
        elif key == 'fullscreen':
            if not isinstance(value, bool):
                raise ValueError('Fullscreen must be true or false')
            updated[key] = value
        elif key == 'network_mode':
            if value not in ('auto', 'wifi', 'hotspot'):
                raise ValueError('Choose automatic, existing Wi-Fi or laptop hotspot')
            updated[key] = value
        elif key == 'advertised_ip':
            value = str(value).strip()
            if value and (ipaddress.ip_address(value).version != 4 or ipaddress.ip_address(value).is_unspecified):
                raise ValueError('Enter a usable IPv4 address')
            updated[key] = value
    return updated
