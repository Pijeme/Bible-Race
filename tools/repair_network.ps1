param(
    [Parameter(Mandatory = $true)]
    [ValidateRange(1024, 65535)]
    [int]$Port
)

$ErrorActionPreference = 'Stop'
try {
    $raceIdentity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $racePrincipal = [Security.Principal.WindowsPrincipal]::new($raceIdentity)
    if (-not $racePrincipal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw 'Administrator approval is required to repair game network access.'
    }

    # This rule belongs to Bible Race. Do not change other rules or profiles.
    # HTTP and Socket.IO both use TCP. Remote internet addresses are excluded.
    $raceRuleName = "BibleRace-LAN-TCP-$Port"
    $raceRuleOptions = @{
        Direction = 'Inbound'
        Action = 'Allow'
        Enabled = 'True'
        Profile = @('Private', 'Public')
        Protocol = 'TCP'
        LocalPort = $Port
        RemoteAddress = 'LocalSubnet'
        EdgeTraversalPolicy = 'Block'
        Program = 'Any'
    }
    $raceRule = Get-NetFirewallRule -PolicyStore PersistentStore -Name $raceRuleName -ErrorAction SilentlyContinue
    if ($raceRule) {
        Set-NetFirewallRule -PolicyStore PersistentStore -Name $raceRuleName @raceRuleOptions | Out-Null
    } else {
        New-NetFirewallRule -PolicyStore PersistentStore -Name $raceRuleName -DisplayName "Bible Race - local players (TCP $Port)" -Description 'Allow Bible Race controllers on the local network only.' @raceRuleOptions | Out-Null
    }

    $raceInstalled = Get-NetFirewallRule -PolicyStore ActiveStore -Name $raceRuleName
    $racePortFilter = Get-NetFirewallPortFilter -AssociatedNetFirewallRule $raceInstalled
    $raceScopeFilter = Get-NetFirewallAddressFilter -AssociatedNetFirewallRule $raceInstalled
    if ($raceInstalled.Action -ne 'Allow' -or $raceInstalled.Enabled -ne 'True' -or
        $racePortFilter.Protocol -ne 'TCP' -or [string]$racePortFilter.LocalPort -ne [string]$Port -or
        'LocalSubnet' -notin $raceScopeFilter.RemoteAddress) {
        throw 'Windows did not activate the requested local-network rule.'
    }
    exit 0
} catch {
    Write-Error -Message $_.Exception.Message -ErrorAction Continue
    exit 1
}
