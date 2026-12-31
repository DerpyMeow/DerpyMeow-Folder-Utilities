@echo off
setlocal EnableExtensions

:: Require Administrator privileges (required to delete under C:\Program Files)
net session >nul 2>&1
if %errorlevel% neq 0 (
    echo Requesting Administrator privileges...
    powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)

set "BRAND_ROOT=C:\Program Files\DerpyMeow"
set "TARGET_DIR=%BRAND_ROOT%\DerpyMeow-Folder-Utilities"
set "SHORTCUT_NAME=DerpyMeow's Folder Utilities.lnk"

echo Uninstalling DerpyMeow Folder Utilities...

:: Remove the Desktop shortcut created by Setup.py (the Desktop may be redirected to OneDrive).
:: Done first, because this file may delete itself along with "%TARGET_DIR%".
set "DESKTOP_DIR=%USERPROFILE%\Desktop"
for /f "usebackq delims=" %%D in (`powershell -NoProfile -Command "[Environment]::GetFolderPath('Desktop')"`) do set "DESKTOP_DIR=%%D"
if exist "%DESKTOP_DIR%\%SHORTCUT_NAME%" (
    del /f /q "%DESKTOP_DIR%\%SHORTCUT_NAME%" >nul 2>&1
    echo Removed Desktop shortcut.
)

if exist "%TARGET_DIR%" (
    rmdir /s /q "%TARGET_DIR%"
    if exist "%TARGET_DIR%" (
        echo ERROR: Could not remove "%TARGET_DIR%". Close any open terminals or files inside it and retry.
        pause
        exit /b 1
    )
    echo Removed "%TARGET_DIR%".
) else (
    echo "%TARGET_DIR%" was already absent.
)

:: Remove C:\Program Files\DerpyMeow only if no files or subfolders remain
if exist "%BRAND_ROOT%" (
    dir /b /a "%BRAND_ROOT%" 2>nul | findstr . >nul
    if errorlevel 1 (
        rmdir "%BRAND_ROOT%" 2>nul
        if not exist "%BRAND_ROOT%" (
            echo Removed empty "%BRAND_ROOT%".
        )
    ) else (
        echo Kept "%BRAND_ROOT%" because other items are still present.
    )
)

echo Uninstall complete.
pause
exit /b 0