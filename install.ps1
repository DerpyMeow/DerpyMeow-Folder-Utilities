# DerpyMeow's Folder Utilities - Installer Script (install.ps1)
# Checks for Python 3.10.11+, installs/updates if needed, then downloads and launches the latest .bat release.

$ErrorActionPreference = 'Stop'

# 1. Check if Python 3.10.11 or higher is installed
$minVersion = [version]'3.10.11'
$pyOk = $false

foreach ($cmd in @('py', 'python', 'python3')) {
    $exe = Get-Command $cmd -ErrorAction SilentlyContinue
    if ($exe) {
        try {
            $verRaw = & $exe.Source -c 'import sys; print(".".join(map(str, sys.version_info[:3])))' 2>$null
            if ($verRaw -and ([version]$verRaw.Trim() -ge $minVersion)) {
                Write-Host "Found Python $($verRaw.Trim()) via '$cmd'." -ForegroundColor Green
                $pyOk = $true
                break
            }
        } catch {
            # Ignore invalid stubs (like the Microsoft Store redirect) and keep checking
        }
    }
}

# 2. Install or update Python if missing or older than 3.10.11
if (-not $pyOk) {
    Write-Host "Python $minVersion or higher not found. Installing/updating Python 3.12..." -ForegroundColor Yellow

    if (Get-Command winget -ErrorAction SilentlyContinue) {
        winget install -e --id Python.Python.3.12 --silent --accept-package-agreements --accept-source-agreements
    } else {
        $installerPath = Join-Path $env:TEMP 'python-3.12.8-amd64.exe'
        $pythonUrl = 'https://www.python.org/ftp/python/3.12.8/python-3.12.8-amd64.exe'
        Write-Host "Downloading Python installer from python.org..."
        Invoke-WebRequest -Uri $pythonUrl -OutFile $installerPath
        Start-Process -FilePath $installerPath -ArgumentList '/passive', 'InstallAllUsers=1', 'PrependPath=1', 'Include_test=0' -Wait
        Remove-Item $installerPath -Force -ErrorAction SilentlyContinue
    }
    Write-Host "Python installation finished." -ForegroundColor Green
}

# 3. Download DerpyMeow.s.Folder.Utilities.bat from the latest GitHub release
$repoApi = 'https://api.github.com/repos/DerpyMeow/DerpyMeow-Folder-Utilities/releases/latest'
$headers = @{ 'User-Agent' = 'DerpyMeow-Folder-Utilities' }
$assetName = 'DerpyMeow.s.Folder.Utilities.bat'

Write-Host "Fetching latest release info from GitHub..."
$release = Invoke-RestMethod -Uri $repoApi -Headers $headers
$asset = $release.assets | Where-Object { $_.name -eq $assetName } | Select-Object -First 1

if (-not $asset) {
    throw "Could not find release asset '$assetName' on the latest GitHub release."
}

$downloadsDir = Join-Path ([Environment]::GetFolderPath('UserProfile')) 'Downloads'
$outFile = Join-Path $downloadsDir $assetName

Write-Host "Downloading $assetName to $outFile..."
Invoke-WebRequest -Uri $asset.browser_download_url -OutFile $outFile -Headers $headers

# 4. Launch the downloaded .bat file
Write-Host "Launching $assetName..." -ForegroundColor Cyan
Start-Process -FilePath $outFile