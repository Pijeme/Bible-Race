"""Install one local-subnet game-port rule after Windows administrator approval."""
import os
from pathlib import Path
import subprocess

from config import ROOT


def repair_firewall(port):
    if os.name != 'nt':
        raise ValueError('Allow the game TCP port in this computer\'s firewall manually.')
    if isinstance(port, bool) or not isinstance(port, int) or not 1024 <= port <= 65535:
        raise ValueError('The game port must be between 1024 and 65535.')
    script = ROOT / 'tools' / 'repair_network.ps1'
    powershell = Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    # Quote PowerShell literals; no request-supplied commands or paths are used.
    literal = lambda value: "'" + str(value).replace("'", "''") + "'"
    arguments = "@('-NoLogo','-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File'," + literal('"' + str(script) + '"') + ",'-Port'," + literal(port) + ")"
    command = ("$ErrorActionPreference='Stop'; try { $raceRepair=Start-Process -FilePath " + literal(powershell) +
               " -ArgumentList " + arguments + " -Verb RunAs -WindowStyle Hidden -Wait -PassThru; "
               "exit $raceRepair.ExitCode } catch { if ($_.Exception.NativeErrorCode -eq 1223) { exit 1223 }; exit 1 }")
    try:
        result = subprocess.run([str(powershell), '-NoLogo', '-NoProfile', '-NonInteractive', '-Command', command],
                                capture_output=True, timeout=180,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except subprocess.TimeoutExpired as exc:
        raise ValueError('Windows has not finished the repair. Complete the administrator prompt, then test the phone connection again.') from exc
    if result.returncode == 1223:
        raise ValueError('Windows administrator approval was cancelled. Network access was not repaired.')
    if result.returncode:
        raise ValueError('Windows could not install the game firewall rule. Try again with administrator approval, or ask the laptop administrator to allow the game TCP port for local devices.')
    return {'port': port, 'scope': 'LocalSubnet', 'rule': f'BibleRace-LAN-TCP-{port}'}
