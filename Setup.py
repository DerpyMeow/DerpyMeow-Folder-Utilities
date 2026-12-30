# DerpyMeow Folder Utilities - Setup Script
# ----
# import
import os
import subprocess
import sys
from pathlib import Path
import tkinter as tk
from tkinter import filedialog

# ----
# Code Body
VARIABLES_DIR_NAME = "Variables"
BAT_NAME = "DerpyMeow's Folder Utilities.bat"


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

    # Write To \Variables\CurrentDownloadFolderPath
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

    # Write To \Variables\OldDownloadFolderPath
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

    # Write To \Variables\MinimumDays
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

    # Mark setup complete
    write_variable(variables_dir, "IsSetup", "true")
    print(f"Saved IsSetup -> true\n")

    print(f"Setup complete! Variables saved in:\n  {variables_dir}")

    bat_path = base_dir / BAT_NAME
    if bat_path.is_file():
        print(f"Relaunching '{BAT_NAME}'...")
        subprocess.Popen(
            ["cmd.exe", "/c", "start", "", str(bat_path)],
            cwd=str(base_dir),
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