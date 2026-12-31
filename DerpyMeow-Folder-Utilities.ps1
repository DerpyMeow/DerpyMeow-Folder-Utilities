#Requires -Version 5.1
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$ProgressPreference    = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

$minVersion    = [version]'3.10.11'
$InstallRoot   = 'C:\Program Files\DerpyMeow\DerpyMeow-Folder-Utilities'
$VarsDir       = Join-Path $InstallRoot 'Variables'
$LocalVerFile  = Join-Path $VarsDir 'AppVersion'
$IsSetupFile   = Join-Path $VarsDir 'IsSetup'
$RemoteVerUrl  = 'https://raw.githubusercontent.com/DerpyMeow/DerpyMeow-Folder-Utilities/refs/heads/main/Variables/AppVersion'
$ReleaseApiUrl = 'https://api.github.com/repos/DerpyMeow/DerpyMeow-Folder-Utilities/releases/latest'
$LogFile       = Join-Path $env:TEMP 'DerpyMeow-Folder-Utilities.log'
$ZipPath       = Join-Path $env:TEMP 'DerpyMeow-release.zip'
$ExtractDir    = Join-Path $env:TEMP 'DerpyMeow-release-extract'

function Write-Log {
    param([string]$Message)
    $line = "[{0}] {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $Message
    Add-Content -LiteralPath $LogFile -Value $line -ErrorAction SilentlyContinue
}

function Test-IsAdmin {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    $p  = New-Object Security.Principal.WindowsPrincipal($id)
    return $p.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Get-PythonCommand {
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

function Invoke-PythonScript {
    param(
        [hashtable]$PythonInfo,
        [string]$ScriptPath
    )
    $argsList = @()
    $argsList += $PythonInfo.PrefixArgs
    $argsList += $ScriptPath
    & $PythonInfo.Exe @argsList
}

# 1. Self-elevate if needed (safe with apostrophes/spaces via -LiteralPath)
if (-not (Test-IsAdmin)) {
    Write-Host 'Requesting Administrator privileges...' -ForegroundColor Yellow
    $scriptPath = $PSCommandPath
    if (-not $scriptPath) {
        $scriptPath = Join-Path ([Environment]::GetFolderPath('UserProfile')) 'Downloads\DerpyMeow-Folder-Utilities.ps1'
    }
    Write-Log "Elevating: $scriptPath"
    try {
        $psArgs = @(
            '-NoProfile',
            '-ExecutionPolicy', 'Bypass',
            '-File', "`"$scriptPath`""
        )
        Start-Process -FilePath 'powershell.exe' -ArgumentList $psArgs -Verb RunAs -ErrorAction Stop | Out-Null
    } catch {
        Write-Host "UAC elevation failed or was cancelled: $($_.Exception.Message)" -ForegroundColor Red
        Write-Log "Elevation error: $($_.Exception.Message)"
        Read-Host 'Press Enter to exit'
    }
    exit 0
}

try {
    Write-Log "Elevated OK. InstallRoot=$InstallRoot"
    New-Item -ItemType Directory -Path $InstallRoot, $VarsDir -Force | Out-Null
    Set-Location -LiteralPath $InstallRoot

    $py = Get-PythonCommand
    if (-not $py) {
        throw 'Python 3.10.11+ was not found. Re-run install.ps1 first.'
    }

    # 2. Check version & download release.zip if needed
    $needUpdate = $false
    $localVer = ''

    if (-not (Test-Path -LiteralPath $LocalVerFile)) {
        $needUpdate = $true
    } else {
        $localVer = (Get-Content -LiteralPath $LocalVerFile -Raw -ErrorAction SilentlyContinue).Trim()
        $remoteVer = ''
        try {
            $remoteVer = (Invoke-RestMethod -Uri $RemoteVerUrl -TimeoutSec 10).ToString().Trim()
        } catch {
            Write-Log "Version check skipped (offline/error): $($_.Exception.Message)"
        }

        if ($remoteVer) {
            try {
                # ".0" lets plain numbers such as "5" parse as versions
                if ([version]"$localVer.0" -lt [version]"$remoteVer.0") { $needUpdate = $true }
            } catch {
                if ($localVer -ne $remoteVer) { $needUpdate = $true }
            }
        }
    }

    if ($needUpdate) {
        Write-Host 'Downloading latest release.zip from GitHub...' -ForegroundColor Cyan
        if (Test-Path -LiteralPath $ZipPath) { Remove-Item -LiteralPath $ZipPath -Force }
        if (Test-Path -LiteralPath $ExtractDir) { Remove-Item -LiteralPath $ExtractDir -Recurse -Force }

        $headers = @{ 'User-Agent' = 'DerpyMeow-Folder-Utilities' }
        $rel = Invoke-RestMethod -Uri $ReleaseApiUrl -Headers $headers
        $asset = $rel.assets | Where-Object { $_.name -eq 'release.zip' } | Select-Object -First 1
        if (-not $asset) {
            throw 'release.zip asset not found on latest GitHub release.'
        }

        Invoke-WebRequest -Uri $asset.browser_download_url -OutFile $ZipPath -Headers $headers -UseBasicParsing
        New-Item -ItemType Directory -Path $ExtractDir -Force | Out-Null
        Expand-Archive -LiteralPath $ZipPath -DestinationPath $ExtractDir -Force

        $topDirs  = @(Get-ChildItem -LiteralPath $ExtractDir -Directory)
        $topFiles = @(Get-ChildItem -LiteralPath $ExtractDir -File)
        $srcDir = if ($topDirs.Count -eq 1 -and $topFiles.Count -eq 0) { $topDirs[0].FullName } else { $ExtractDir }

        # /XF keeps the user's saved settings when updating
        $robocopyArgs = @($srcDir, $InstallRoot, '/E', '/R:2', '/W:1', '/NFL', '/NDL', '/NJH', '/NJS',
            '/XF', 'CurrentDownloadFolderPath', 'OldDownloadFolderPath', 'MinimumDays', 'IsSetup')
        & robocopy.exe @robocopyArgs | Out-Null
        $rc = $LASTEXITCODE
        if ($rc -ge 8) {
            throw "robocopy failed with exit code $rc."
        }

        Remove-Item -LiteralPath $ZipPath -Force -ErrorAction SilentlyContinue
        Remove-Item -LiteralPath $ExtractDir -Recurse -Force -ErrorAction SilentlyContinue

        if (Test-Path -LiteralPath $LocalVerFile) {
            $localVer = (Get-Content -LiteralPath $LocalVerFile -Raw).Trim()
        }

        if (-not (Test-Path -LiteralPath (Join-Path $InstallRoot 'Setup.py'))) {
            throw "release.zip extracted, but Setup.py was not found in $InstallRoot."
        }
    }

    # 3. Run Setup.py if not marked true
    $isSetup = ''
    if (Test-Path -LiteralPath $IsSetupFile) {
        $isSetup = (Get-Content -LiteralPath $IsSetupFile -Raw -ErrorAction SilentlyContinue).Trim()
    }

    if ($isSetup -ine 'true') {
        Write-Host 'Setup required. Launching Setup.py...' -ForegroundColor Yellow
        Invoke-PythonScript -PythonInfo $py -ScriptPath (Join-Path $InstallRoot 'Setup.py')
        exit 0
    }

    # 4. Main menu loop
    while ($true) {
        Clear-Host
        Write-Host '========================================================' -ForegroundColor Cyan
        Write-Host "   DerpyMeow's Folder Utilities   (v$localVer)" -ForegroundColor White
        Write-Host '========================================================' -ForegroundColor Cyan
        Write-Host ''
        Write-Host '  [1] Move Old Downloads'
        Write-Host '  [2] Blind Date With A Folder (Folder Organizer)'
        Write-Host '  [R] Re-run Setup'
        Write-Host '  [Q] Quit'
        Write-Host ''
        $choice = (Read-Host 'Pick an option').Trim()

        switch ($choice.ToUpperInvariant()) {
            '1' { Invoke-PythonScript -PythonInfo $py -ScriptPath (Join-Path $InstallRoot 'MoveDownloads.py') }
            '2' { Invoke-PythonScript -PythonInfo $py -ScriptPath (Join-Path $InstallRoot 'BlindDateWithAFolder.py') }
            'R' {
                Set-Content -LiteralPath $IsSetupFile -Value 'false' -NoNewline -Encoding UTF8
                Invoke-PythonScript -PythonInfo $py -ScriptPath (Join-Path $InstallRoot 'Setup.py')
                exit 0
            }
            'Q' { exit 0 }
        }
    }
} catch {
    Write-Host "`nERROR: $($_.Exception.Message)" -ForegroundColor Red
    Write-Log "Fatal: $($_ | Out-String)"
    Write-Host "Log saved to: $LogFile" -ForegroundColor DarkGray
    Read-Host 'Press Enter to exit'
    exit 1
}