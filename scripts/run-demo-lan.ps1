<#
.SYNOPSIS
    Starts the demo server so a phone on the same Wi-Fi can open it.

.DESCRIPTION
    Uses the demo database (.local/demo.sqlite3), finds this computer's private Wi-Fi/Ethernet
    address, allows only that address in addition to localhost, and prints the URL to open on
    the phone. Windows may ask once whether Python may accept connections: allow it for
    PRIVATE networks only. Stop the server with Ctrl+C. Anyone on the same Wi-Fi can reach the login page while it runs, so use it
    only on your home network and only with demo data.

.EXAMPLE
    powershell -NoProfile -ExecutionPolicy Bypass -File C:\Bolditarhaza\Python\Coaching\scripts\run-demo-lan.ps1
#>
param([int]$Port = 8765)

$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

$address = Get-NetIPAddress -AddressFamily IPv4 -PrefixOrigin Dhcp, Manual -ErrorAction SilentlyContinue |
    Where-Object { $_.IPAddress -match '^(10\.|192\.168\.|172\.(1[6-9]|2[0-9]|3[01])\.)' -and $_.InterfaceAlias -notmatch 'vEthernet|VirtualBox|VMware|WSL' } |
    Select-Object -First 1 -ExpandProperty IPAddress
if (-not $address) {
    # Campus or office networks (e.g. eduroam) often give public addresses; serving there would expose the dev server.
    throw ("No private network address found (expected 192.168.x.x, 10.x.x.x or 172.16-31.x.x). " +
        "On a school/office Wi-Fi with public addresses this is refused on purpose. " +
        "Use your home Wi-Fi, or connect the computer to your phone's hotspot and run this again.")
}

$env:COACHING_DB_PATH = ".local/demo.sqlite3"
$env:COACHING_LAN_HOSTS = $address
Write-Host ""
Write-Host "Open on the phone (same Wi-Fi):  http://${address}:$Port" -ForegroundColor Green
Write-Host "Login: demo-coach, password in .local\demo-credentials.txt. Stop with Ctrl+C."
Write-Host ""
# Bind to the Wi-Fi address only (not 0.0.0.0), so no other network interface is exposed.
uv run python manage.py runserver "${address}:$Port"
