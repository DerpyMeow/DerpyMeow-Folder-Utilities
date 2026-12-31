# DerpyMeow Folder Utilities - Setup Script
# ----
# import
import ctypes
import os
import subprocess
import sys
from pathlib import Path
import tkinter as tk
from tkinter import filedialog

# ----
# Code Body
VARIABLES_DIR_NAME = "Variables"
LAUNCHER_NAME = "DerpyMeow-Folder-Utilities.ps1"
SHORTCUT_NAME = "DerpyMeow's Folder Utilities.lnk"
ICON_NAME = "icon.ico"


def get_script_dir() -> Path:
    """Return the folder containing this script (or PyInstaller .exe)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def pick_folder(title: str) -> str:
    """Open a topmost Windows folder chooser dialog and return the selected path."""
    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    selected = filedialog.askdirectory(title=title)
    root.destroy()
    return selected


def get_current_user_downloads() -> Path | None:
    """Locate the current user's Downloads folder on Windows."""
    userprofile = os.environ.get("USERPROFILE")
    candidates = []
    if userprofile:
        candidates.append(Path(userprofile) / "Downloads")
    candidates.append(Path.home() / "Downloads")

    for candidate in candidates:
        if candidate.is_dir():
            return candidate.resolve()
    return None


def get_desktop_dir() -> Path:
    """Locate the user's Desktop folder, including one redirected to OneDrive."""
    buffer = ctypes.create_unicode_buffer(260)
    # 0x10 = CSIDL_DESKTOPDIRECTORY
    if ctypes.windll.shell32.SHGetFolderPathW(None, 0x10, None, 0, buffer) == 0:
        return Path(buffer.value)

    userprofile = os.environ.get("USERPROFILE")
    if userprofile:
        candidate = Path(userprofile) / "Desktop"
        if candidate.is_dir():
            return candidate.resolve()
    return (Path.home() / "Desktop").resolve()


def create_shortcut(
    shortcut_path: Path,
    target_path: Path,
    arguments: str,
    working_dir: Path,
    icon_path: Path | None = None,
) -> bool:
    """Create a Windows .lnk shortcut to target_path with arguments and an optional .ico."""
    shortcut_path.parent.mkdir(parents=True, exist_ok=True)
    escaped_lnk = str(shortcut_path).replace("'", "''")
    escaped_target = str(target_path).replace("'", "''")
    escaped_args = arguments.replace("'", "''")
    escaped_work = str(working_dir).replace("'", "''")

    icon_line = ""
    if icon_path is not None and icon_path.is_file():
        escaped_icon = str(icon_path).replace("'", "''")
        icon_line = f"$sc.IconLocation = '{escaped_icon},0'; "

    ps_cmd = (
        f"$ws = New-Object -ComObject WScript.Shell; "
        f"$sc = $ws.CreateShortcut('{escaped_lnk}'); "
        f"$sc.TargetPath = '{escaped_target}'; "
        f"$sc.Arguments = '{escaped_args}'; "
        f"$sc.WorkingDirectory = '{escaped_work}'; "
        f"{icon_line}"
        f"$sc.Save()"
    )
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_cmd],
            capture_output=True,
            text=True,
            timeout=15,
        )
        return proc.returncode == 0 and shortcut_path.is_file()
    except (OSError, subprocess.TimeoutExpired):
        return False


def write_variable(variables_dir: Path, name: str, value: str) -> Path:
    """Write a plain-text variable file with no extension inside \\Variables."""
    variables_dir.mkdir(parents=True, exist_ok=True)
    target = variables_dir / name
    target.write_text(value.strip(), encoding="utf-8")
    return target


def main() -> None:
    base_dir = get_script_dir()
    variables_dir = base_dir / VARIABLES_DIR_NAME
    variables_dir.mkdir(parents=True, exist_ok=True)

    print("=== DerpyMeow Folder Utilities - Setup ===\n")

    current_downloads = get_current_user_downloads()
    if current_downloads is not None:
        current_path = str(current_downloads)
        print(f"Found current user's Downloads folder:\n  {current_path}")
    else:
        print(
            "Could not automatically find your Downloads folder.\n"
            "Please select your CURRENT Downloads folder in the popup window."
        )
        input("Press Enter to open the folder chooser...")
        selected = pick_folder("Select your CURRENT Downloads folder")
        while not selected:
            print("No folder was selected.")
            retry = input("Press Enter to try again (or type Q to quit): ").strip()
            if retry.lower() == "q":
                print("Setup cancelled.")
                return
            selected = pick_folder("Select your CURRENT Downloads folder")
        current_path = str(Path(selected).resolve())

    write_variable(variables_dir, "CurrentDownloadFolderPath", current_path)
    print(f"Saved CurrentDownloadFolderPath -> {current_path}\n")

    print(
        "Next, choose the OLD Downloads folder where aged files and folders "
        "should be moved."
    )
    input("Press Enter to open the folder chooser...")
    old_selected = pick_folder("Select your OLD Downloads folder")
    while not old_selected:
        print("No folder was selected.")
        retry = input("Press Enter to try again (or type Q to quit): ").strip()
        if retry.lower() == "q":
            print("Setup cancelled.")
            return
        old_selected = pick_folder("Select your OLD Downloads folder")

    old_path = str(Path(old_selected).resolve())
    write_variable(variables_dir, "OldDownloadFolderPath", old_path)
    print(f"Saved OldDownloadFolderPath -> {old_path}\n")

    while True:
        raw_days = input(
            "Enter the minimum number of days old a file must be before moving: "
        ).strip()
        try:
            min_days = int(raw_days)
            if min_days < 0:
                print("Please enter a whole number that is 0 or greater.")
                continue
            break
        except ValueError:
            print("Invalid input. Please enter a whole number (for example, 15 or 31).")

    write_variable(variables_dir, "MinimumDays", str(min_days))
    print(f"Saved MinimumDays -> {min_days}\n")

    write_variable(variables_dir, "IsSetup", "true")
    print("Saved IsSetup -> true\n")

    launcher_path = base_dir / LAUNCHER_NAME
    fallback_ps1 = Path.home() / "Downloads" / LAUNCHER_NAME
    target_ps1 = launcher_path if launcher_path.is_file() else fallback_ps1

    icon_path = base_dir / ICON_NAME
    if not icon_path.is_file():
        icon_path = base_dir.parent / ICON_NAME

    ps_exe = (
        Path(os.environ.get("SystemRoot", r"C:\Windows"))
        / "System32"
        / "WindowsPowerShell"
        / "v1.0"
        / "powershell.exe"
    )
    ps_args = f'-NoProfile -ExecutionPolicy Bypass -File "{target_ps1}"'

    shortcut_targets = [
        ("Desktop", get_desktop_dir() / SHORTCUT_NAME),
        ("Local folder", base_dir / SHORTCUT_NAME),
    ]

    if target_ps1.is_file():
        if not icon_path.is_file():
            print(f"Warning: {icon_path} not found, using default icon.\n")

        for label, shortcut_path in shortcut_targets:
            if create_shortcut(
                shortcut_path=shortcut_path,
                target_path=ps_exe,
                arguments=ps_args,
                working_dir=target_ps1.parent,
                icon_path=icon_path,
            ):
                print(f"Created {label} shortcut: {shortcut_path}\n")
            else:
                print(f"Warning: could not create {label} shortcut at {shortcut_path}\n")
    else:
        print(f"Warning: '{launcher_path}' not found; skipped shortcuts.\n")

    print(f"Setup complete! Variables saved in:\n  {variables_dir}")

    if target_ps1.is_file():
        print(f"Relaunching '{target_ps1.name}'...")
        subprocess.Popen(
            [
                str(ps_exe),
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(target_ps1),
            ],
            cwd=str(target_ps1.parent),
            # Own window, so the menu and this script don't compete for key presses
            creationflags=subprocess.CREATE_NEW_CONSOLE,
        )


if __name__ == "__main__":
    exit_code = 0
    try:
        main()
    except Exception as exc:
        exit_code = 1
        print(f"\nERROR: {type(exc).__name__}: {exc}")

    try:
        input("\nPress Enter to exit...")
    except EOFError:
        pass
    sys.exit(exit_code)