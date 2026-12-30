# DerpyMeow-Folder-Utilities
---
A Collection Of Various Utilities For Cleaning Up Your Windows PC.

## Current Tools:
- Downloads Mover
  - A one-click program that takes any files in Downloads older than a set date and moves them to a set old-downloads folder
- Blind Date With A Folder
  -  A one-click decorated program that opens a Tinder-style menu in the command line that allows you to quickly recycle, move, keep, and open files, with an undo button.
- - -
Built For Windows 10/11.

Python 3.10.11 Or Higher Needed 

## Quick Install
---

Windows PowerShell:
- Press The Windows Key, Type "PowerShell", And Press "Run As Administrator".
- This also checks if Python is installed and up to date
`powershell -NoProfile -Command "$pyOk = $false; foreach ($cmd in @('py', 'python', 'python3')) { $exe = Get-Command $cmd -ErrorAction SilentlyContinue; if ($exe) { $verRaw = (& $exe.Source -c 'import sys; print(f\"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}\")' 2>$null); try { if ([version]$verRaw -ge [version]'3.10.11') { $pyOk = $true; break } } catch {} } }; if (-not $pyOk) { Write-Host 'Installing/updating Python 3.10.11+...'; if (Get-Command winget -ErrorAction SilentlyContinue) { winget install --id Python.Python.3.12 -e --silent --accept-package-agreements --accept-source-agreements } else { $inst = Join-Path $env:TEMP 'python-installer.exe'; Invoke-WebRequest -Uri 'https://www.python.org/ftp/python/3.12.8/python-3.12.8-amd64.exe' -OutFile $inst; Start-Process -FilePath $inst -ArgumentList '/passive','InstallAllUsers=1','PrependPath=1','Include_test=0' -Wait; Remove-Item $inst -Force -ErrorAction SilentlyContinue } }; irm https://api.github.com/repos/DerpyMeow/DerpyMeow-Folder-Utilities/releases/latest -Headers @{'User-Agent'='DerpyMeow-Folder-Utilities'} | % { $a = $_.assets | ? { $_.name -eq 'DerpyMeow.s.Folder.Utilities.bat' } | select -First 1; if (-not $a) { throw 'Asset not found.' }; $out = Join-Path ([Environment]::GetFolderPath('UserProfile')) 'Downloads\DerpyMeow.s.Folder.Utilities.bat'; Invoke-WebRequest -Uri $a.browser_download_url -OutFile $out -Headers @{'User-Agent'='DerpyMeow-Folder-Utilities'}; Start-Process $out }"`

# Self Install
---
- Go to https://github.com/DerpyMeow/DerpyMeow-Folder-Utilities/releases/latest (or click latest release on the left)
- Download And Run `DerpyMeow.s.Folder.Utilities.bat`
