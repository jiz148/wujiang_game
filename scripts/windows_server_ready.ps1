param(
    [string]$LocalUrl,
    [string]$ShareUrl,
    [bool]$QuickTunnel,
    [bool]$OpenBrowser,
    [int]$PublicTimeoutSeconds = 60
)

# Runs alongside the foreground server. Write directly to the launcher's console.
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

function Wait-Wujiang([string]$BaseUrl, [int]$Seconds) {
    $deadline = [DateTime]::UtcNow.AddSeconds($Seconds)
    do {
        try {
            $health = Invoke-RestMethod -UseBasicParsing -Uri "${BaseUrl}api/health/live" -TimeoutSec 4 -MaximumRedirection 0
            if ($health.service -eq "wujiang" -and $health.status -eq "ok") {
                return $true
            }
            $reason = "Unexpected response from the health endpoint."
        } catch {
            $reason = $_.Exception.Message
            if ($_.Exception.Response.StatusCode -eq 426) {
                $reason = "HTTPS is required by the server configuration."
                break
            }
        }
        Start-Sleep -Seconds 1
    } while ([DateTime]::UtcNow -lt $deadline)
    [Console]::WriteLine("Could not verify $BaseUrl $reason")
    return $false
}

if (-not (Wait-Wujiang $LocalUrl 300)) {
    [Console]::WriteLine("Check the server output above. No link was copied.")
    return
}

$playUrl = if ($QuickTunnel) { $LocalUrl } else { $ShareUrl }
if ($OpenBrowser) {
    try {
        Start-Process -FilePath $playUrl | Out-Null
    } catch {
        [Console]::WriteLine("Could not open a browser. Open $playUrl manually.")
    }
}

if ($QuickTunnel) {
    [Console]::WriteLine("Local game ready at $LocalUrl Checking the public link...")
    if (-not (Wait-Wujiang $ShareUrl $PublicTimeoutSeconds)) {
        [Console]::WriteLine("Public link not verified. Nothing copied. You can keep playing at $LocalUrl")
        return
    }
    [Console]::WriteLine("Public link verified. Share this link with friends: $ShareUrl")
}

try {
    Set-Clipboard -Value $ShareUrl
    [Console]::WriteLine("Share homepage URL copied to clipboard.")
} catch {
    [Console]::WriteLine("Could not access the clipboard. Copy this link manually: $ShareUrl")
}
