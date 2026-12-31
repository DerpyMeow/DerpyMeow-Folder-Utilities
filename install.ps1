# DerpyMeow's Folder Utilities - Installer Script (install.ps1)
# Checks for Python 3.10.11+, installs/updates if needed, then downloads, unblocks, and launches the latest .ps1 release.

$ErrorActionPreference = 'Stop'
$ProgressPreference    = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

$minVersion  = [version]'3.10.11'
$installRoot = 'C:\Program Files\DerpyMeow\DerpyMeow-Folder-Utilities'
$repoApi     = 'https://api.github.com/repos/DerpyMeow/DerpyMeow-Folder-Utilities/releases/latest'
$headers     = @{ 'User-Agent' = 'DerpyMeow-Folder-Utilities' }
$assetName   = 'DerpyMeow-Folder-Utilities.ps1'

function Find-Python {
    # No double quotes inside the Python code: Windows PowerShell 5.1 strips them from native arguments
    $versionCode = "import sys; print('.'.join(map(str, sys.version_info[:3])))"

    $candidates = @()

    foreach ($cmd in @('py', 'python', 'python3')) {
        $exe = Get-Command $cmd -ErrorAction SilentlyContinue
        if ($exe -and $exe.Source -and ($exe.Source -notlike '*\Microsoft\WindowsApps\*')) {
            $candidates += @{ Cmd = $cmd; Exe = $exe.Source; IsLauncher = ($cmd -eq 'py') }
        }
    }

    $launcher = Join-Path $env:SystemRoot 'py.exe'
    if (Test-Path -LiteralPath $launcher) {
        $candidates += @{ Cmd = 'py'; Exe = $launcher; IsLauncher = $true }
    }

    $searchRoots = @(
        (Join-Path $env:ProgramFiles 'Python*'),
        "${env:ProgramFiles(x86)}\Python*",
        (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python*')
    ) | Where-Object { $_ }

    foreach ($pattern in $searchRoots) {
        foreach ($dir in (Get-ChildItem -Path $pattern -Directory -ErrorAction SilentlyContinue | Sort-Object Name -Descending)) {
            $pyExe = Join-Path $dir.FullName 'python.exe'
            if (Test-Path -LiteralPath $pyExe) {
                $candidates += @{ Cmd = 'python'; Exe = $pyExe; IsLauncher = $false }
            }
        }
    }

    foreach ($cand in $candidates) {
        try {
            if ($cand.IsLauncher) {
                $verRaw = & $cand.Exe -3 -c $versionCode 2>$null
                if ($verRaw -and ([version]$verRaw.Trim() -ge $minVersion)) {
                    return @{ Cmd = $cand.Cmd; Exe = $cand.Exe; PrefixArgs = @('-3'); Version = $verRaw.Trim() }
                }
            } else {
                $verRaw = & $cand.Exe -c $versionCode 2>$null
                if ($verRaw -and ([version]$verRaw.Trim() -ge $minVersion)) {
                    return @{ Cmd = $cand.Cmd; Exe = $cand.Exe; PrefixArgs = @(); Version = $verRaw.Trim() }
                }
            }
        } catch {
            # Ignore invalid stubs or broken installs
        }
    }

    return $null
}

# 1. Check Python 3.10.11+
$py = Find-Python

# 2. Install or update Python if missing or older than 3.10.11
if (-not $py) {
    Write-Host "Python $minVersion or higher not found. Installing/updating Python 3.12..." -ForegroundColor Yellow

    if (Get-Command winget -ErrorAction SilentlyContinue) {
        winget install -e --id Python.Python.3.12 --silent --accept-package-agreements --accept-source-agreements
    } else {
        $installerPath = Join-Path $env:TEMP 'python-3.12.8-amd64.exe'
        $pythonUrl = 'https://www.python.org/ftp/python/3.12.8/python-3.12.8-amd64.exe'
        Write-Host "Downloading Python installer from python.org..."
        Invoke-WebRequest -Uri $pythonUrl -OutFile $installerPath -UseBasicParsing
        Start-Process -FilePath $installerPath -ArgumentList '/passive', 'InstallAllUsers=1', 'PrependPath=1', 'Include_test=0' -Wait
        Remove-Item $installerPath -Force -ErrorAction SilentlyContinue
    }

    # Refresh PATH in the current session so the newly installed Python is visible
    $machinePath = [Environment]::GetEnvironmentVariable('Path', 'Machine')
    $userPath    = [Environment]::GetEnvironmentVariable('Path', 'User')
    $env:Path = "$machinePath;$userPath"
    $py = Find-Python
    if ($py) {
        Write-Host "Python $($py.Version) ready via '$($py.Cmd)'." -ForegroundColor Green
    } else {
        Write-Host "Python installed; open a new terminal if it isn't picked up yet." -ForegroundColor Yellow
    }
} else {
    Write-Host "Found Python $($py.Version) via '$($py.Cmd)'." -ForegroundColor Green
}

# 3. Download DerpyMeow-Folder-Utilities.ps1 from the latest GitHub release
Write-Host "Fetching latest release info from GitHub..."
$release = Invoke-RestMethod -Uri $repoApi -Headers $headers
$asset = $release.assets | Where-Object { $_.name -eq $assetName } | Select-Object -First 1

if (-not $asset) {
    throw "Could not find release asset '$assetName' on the latest GitHub release."
}

$downloadsDir = Join-Path ([Environment]::GetFolderPath('UserProfile')) 'Downloads'
if (-not (Test-Path -LiteralPath $downloadsDir)) { $downloadsDir = $env:TEMP }
$outFile = Join-Path $downloadsDir $assetName

Write-Host "Downloading $assetName to $outFile..."
Invoke-WebRequest -Uri $asset.browser_download_url -OutFile $outFile -Headers $headers -UseBasicParsing
Unblock-File -Path $outFile -ErrorAction SilentlyContinue

# Mirror into the install folder if it already exists (or when elevated)
try {
    New-Item -ItemType Directory -Path $installRoot -Force | Out-Null
    Copy-Item -LiteralPath $outFile -Destination (Join-Path $installRoot $assetName) -Force
    Unblock-File -Path (Join-Path $installRoot $assetName) -ErrorAction SilentlyContinue
} catch {
    # Non-fatal if Program Files isn't writable yet; the elevated launcher will copy/update it
}

# 4. Launch the downloaded .ps1 file
Write-Host "Launching $assetName..." -ForegroundColor Cyan
Start-Process -FilePath 'powershell.exe' -ArgumentList @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$outFile`"") -WorkingDirectory $downloadsDir