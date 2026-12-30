@echo off
setlocal EnableExtensions

:: Require Administrator privileges (required to write under C:\Program Files)
net session >nul 2>&1
if %errorlevel% neq 0 (
    echo Requesting Administrator privileges...
    powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)

set "USERNAME_SAFE=%USERNAME%"
set "INSTALL_ROOT=C:\Program Files\%USERNAME_SAFE%\DerpyMeow-Folder-Utilities"
set "VARS_DIR=%INSTALL_ROOT%\Variables"
set "LOCAL_VER_FILE=%VARS_DIR%\AppVersion"
set "REMOTE_VER_URL=https://raw.githubusercontent.com/DerpyMeow/DerpyMeow-Folder-Utilities/refs/heads/main/Variables/AppVersion"
set "ZIP_PATH=%TEMP%\DerpyMeow-release.zip"
set "EXTRACT_DIR=%TEMP%\DerpyMeow-release-extract"
set "IS_SETUP_FILE=%VARS_DIR%\IsSetup"

if not exist "%INSTALL_ROOT%" mkdir "%INSTALL_ROOT%"
if not exist "%VARS_DIR%" mkdir "%VARS_DIR%"
cd /d "%INSTALL_ROOT%"

set "NEED_UPDATE=0"
if not exist "%LOCAL_VER_FILE%" (
    set "NEED_UPDATE=1"
) else (
    set "LOCAL_VER="
    set "REMOTE_VER="
    set /p LOCAL_VER=<"%LOCAL_VER_FILE%"
    for /f "usebackq delims=" %%v in (`powershell -NoProfile -Command "try { (Invoke-RestMethod -Uri '%REMOTE_VER_URL%' -TimeoutSec 10).ToString().Trim() } catch { '' }"`) do set "REMOTE_VER=%%v"

    if defined REMOTE_VER (
        powershell -NoProfile -Command "$a='%LOCAL_VER%'.Trim(); $b='%REMOTE_VER%'.Trim(); try { if ([version]$a -lt [version]$b) { exit 0 } else { exit 1 } } catch { if ($a -ne $b) { exit 0 } else { exit 1 } }"
        if !errorlevel! equ 0 set "NEED_UPDATE=1"
    )
)

if "%NEED_UPDATE%"=="1" (
    echo Downloading latest release.zip from GitHub...
    if exist "%ZIP_PATH%" del /f /q "%ZIP_PATH%"
    if exist "%EXTRACT_DIR%" rmdir /s /q "%EXTRACT_DIR%"

    powershell -NoProfile -ExecutionPolicy Bypass -Command ^
        "$ProgressPreference = 'SilentlyContinue'; " ^
        "$rel = Invoke-RestMethod -Uri 'https://api.github.com/repos/DerpyMeow/DerpyMeow-Folder-Utilities/releases/latest' -Headers @{ 'User-Agent' = 'DerpyMeow-Folder-Utilities' }; " ^
        "$asset = $rel.assets | Where-Object { $_.name -eq 'release.zip' } | Select-Object -First 1; " ^
        "if ($null -eq $asset) { throw 'release.zip asset not found on latest release.' }; " ^
        "Invoke-WebRequest -Uri $asset.browser_download_url -OutFile '%ZIP_PATH%' -Headers @{ 'User-Agent' = 'DerpyMeow-Folder-Utilities' }"

    if errorlevel 1 (
        echo ERROR: Failed to download release.zip.
        pause
        exit /b 1
    )

    mkdir "%EXTRACT_DIR%"
    powershell -NoProfile -ExecutionPolicy Bypass -Command "Expand-Archive -LiteralPath '%ZIP_PATH%' -DestinationPath '%EXTRACT_DIR%' -Force"

    :: Handle either flat zip contents or a single top-level folder inside release.zip
    set "SRC_DIR=%EXTRACT_DIR%"
    for /f "delims=" %%d in ('dir /b /ad "%EXTRACT_DIR%" 2^>nul') do (
        set "SUB_COUNT=0"
        for %%f in ("%EXTRACT_DIR%\*") do set "SUB_COUNT=1"
        if "!SUB_COUNT!"=="0" set "SRC_DIR=%EXTRACT_DIR%\%%d"
    )

    robocopy "%SRC_DIR%" "%INSTALL_ROOT%" /E /XO /R:2 /W:1 >nul
    if exist "%ZIP_PATH%" del /f /q "%ZIP_PATH%"
    if exist "%EXTRACT_DIR%" rmdir /s /q "%EXTRACT_DIR%"
)

:: Check IsSetup boolean file
set "IS_SETUP_VAL="
if exist "%IS_SETUP_FILE%" set /p IS_SETUP_VAL=<"%IS_SETUP_FILE%"
for /f "tokens=* delims= " %%a in ("%IS_SETUP_VAL%") do set "IS_SETUP_VAL=%%a"

if /i not "%IS_SETUP_VAL%"=="true" (
    echo Setup required. Launching Setup.py...
    if exist "%INSTALL_ROOT%\Setup.py" (
        python "%INSTALL_ROOT%\Setup.py"
    ) else (
        echo ERROR: Setup.py not found in %INSTALL_ROOT%
        pause
    )
    exit /b
)

:MENU
cls
echo ========================================================
echo    DerpyMeow's Folder Utilities   (v%LOCAL_VER%)
echo ========================================================
echo.
echo   [1] Move Old Downloads
echo   [2] Blind Date With A Folder (Folder Organizer)
echo   [R] Re-run Setup
echo   [Q] Quit
echo.
set /p CHOICE="Pick an option: "

if "%CHOICE%"=="1" (
    python "%INSTALL_ROOT%\MoveDownloads.py"
    goto MENU
)
if "%CHOICE%"=="2" (
    python "%INSTALL_ROOT%\BlindDateWithAFolder.py"
    goto MENU
)
if /i "%CHOICE%"=="R" (
    echo false>"%IS_SETUP_FILE%"
    python "%INSTALL_ROOT%\Setup.py"
    exit /b
)
if /i "%CHOICE%"=="Q" exit /b 0
goto MENU