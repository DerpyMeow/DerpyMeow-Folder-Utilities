# Download Mover Program - DerpyMeow
# ----
# Include Packages Below
import os
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path

# ----
# Path Variables (Strings)
ShortcutName = "Old-Downloads.lnk"
VARIABLES_DIR_NAME = "Variables"
# ----
# Main Code

FILE_ATTRIBUTE_HIDDEN = getattr(stat, "FILE_ATTRIBUTE_HIDDEN", 0x02)


def get_script_dir() -> Path:
    """Return the folder containing the script (or PyInstaller .exe)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def read_variable_file(variables_dir: Path, name: str) -> str:
    """
    Read a plain-text variable file with no extension first, falling back to
    `<name>.txt` if needed.
    """
    candidates = [variables_dir / name, variables_dir / f"{name}.txt"]
    for candidate in candidates:
        if candidate.is_file():
            return candidate.read_text(encoding="utf-8").strip()
    raise FileNotFoundError(
        f"Missing variable file '{name}' (or '{name}.txt') in '{variables_dir}'."
    )


def load_variables(variables_dir: Path) -> tuple[str, str, int]:
    current_dir = read_variable_file(variables_dir, "CurrentDownloadFolderPath")
    old_dir = read_variable_file(variables_dir, "OldDownloadFolderPath")
    min_days_raw = read_variable_file(variables_dir, "MinimumDays")

    try:
        min_days = int(min_days_raw)
    except ValueError as exc:
        raise ValueError(
            f"MinimumDays must be a whole number, got '{min_days_raw}'."
        ) from exc

    if min_days < 0:
        raise ValueError(f"MinimumDays cannot be negative, got {min_days}.")

    return current_dir, old_dir, min_days


def is_windows_hidden(path: Path) -> bool:
    """Return True if the file or folder has the Windows hidden attribute."""
    try:
        attrs = os.stat(path).st_file_attributes
        return bool(attrs & FILE_ATTRIBUTE_HIDDEN)
    except (OSError, AttributeError):
        return False


def get_lnk_target(lnk_path: Path) -> Path | None:
    """Resolve a Windows .lnk shortcut target via PowerShell WScript.Shell."""
    escaped = str(lnk_path).replace("'", "''")
    ps_cmd = (
        f"$ws = New-Object -ComObject WScript.Shell; "
        f"$sc = $ws.CreateShortcut('{escaped}'); "
        f"Write-Output $sc.TargetPath"
    )
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_cmd],
            capture_output=True,
            text=True,
            timeout=10,
        )
        target = proc.stdout.strip()
        return Path(target).resolve() if target else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def create_lnk_shortcut(lnk_path: Path, target_dir: Path) -> bool:
    """Create a .lnk shortcut pointing to target_dir."""
    escaped_lnk = str(lnk_path).replace("'", "''")
    escaped_target = str(target_dir).replace("'", "''")
    ps_cmd = (
        f"$ws = New-Object -ComObject WScript.Shell; "
        f"$sc = $ws.CreateShortcut('{escaped_lnk}'); "
        f"$sc.TargetPath = '{escaped_target}'; "
        f"$sc.WorkingDirectory = '{escaped_target}'; "
        f"$sc.Save()"
    )
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_cmd],
            capture_output=True,
            text=True,
            timeout=10,
        )
        return proc.returncode == 0 and lnk_path.exists()
    except (OSError, subprocess.TimeoutExpired):
        return False


def ensure_old_downloads_shortcut(current_dir: Path, old_dir: Path) -> Path:
    """
    Ensure a .lnk in current_dir points to old_dir.
    Checks any existing .lnk first; recreates/repairs ShortcutName if missing or stale.
    """
    expected_lnk = current_dir / ShortcutName

    for candidate in current_dir.glob("*.lnk"):
        target = get_lnk_target(candidate)
        if target is not None and target == old_dir:
            return candidate

    if create_lnk_shortcut(expected_lnk, old_dir):
        print(f"Created shortcut: {expected_lnk} -> {old_dir}")
    else:
        print(f"Warning: could not create shortcut {expected_lnk}")

    return expected_lnk


def get_unique_destination(dest_dir: Path, name: str) -> Path:
    """Avoid collisions if an item with the same name already exists in the destination."""
    candidate = dest_dir / name
    if not candidate.exists():
        return candidate

    source_path = Path(name)
    stem = source_path.stem
    suffix = source_path.suffix
    counter = 1

    while True:
        candidate = dest_dir / f"{stem} ({counter}){suffix}"
        if not candidate.exists():
            return candidate
        counter += 1


def move_old_downloads(
    current_dir_str: str, old_dir_str: str, max_age_days: int
) -> int:
    if not current_dir_str or not old_dir_str:
        raise ValueError(
            "Both CurrentDownloadFolderPath and OldDownloadFolderPath must be set."
        )

    current_dir = Path(current_dir_str).resolve()
    old_dir = Path(old_dir_str).resolve()

    if not current_dir.is_dir():
        raise FileNotFoundError(
            f"Current downloads folder does not exist: {current_dir}"
        )

    old_dir.mkdir(parents=True, exist_ok=True)
    shortcut_path = ensure_old_downloads_shortcut(current_dir, old_dir).resolve()

    max_age_seconds = max_age_days * 24 * 60 * 60
    cutoff_time = time.time() - max_age_seconds
    moved_count = 0

    for entry in current_dir.iterdir():
        # Skip the destination folder itself if it lives inside Downloads
        if entry.resolve() == old_dir:
            continue

        # Skip .lnk shortcut files (including our Old-Downloads shortcut)
        if entry.suffix.lower() == ".lnk" or entry.resolve() == shortcut_path:
            continue

        # Skip Windows hidden files/folders (like desktop.ini or Thumbs.db)
        if is_windows_hidden(entry):
            continue

        try:
            entry_stat = entry.lstat()
        except OSError as exc:
            print(f"Skipping '{entry}': could not read metadata ({exc})")
            continue

        if entry_stat.st_mtime < cutoff_time:
            destination = get_unique_destination(old_dir, entry.name)
            try:
                shutil.move(str(entry), str(destination))
                print(f"Moved: {entry.name} -> {destination}")
                moved_count += 1
            except (OSError, shutil.Error) as exc:
                print(f"Failed to move '{entry.name}': {exc}")

    return moved_count


if __name__ == "__main__":
    exit_code = 0
    try:
        variables_dir = get_script_dir() / VARIABLES_DIR_NAME
        current_path, old_path, min_days = load_variables(variables_dir)
        moved = move_old_downloads(current_path, old_path, min_days)
        if moved == 0:
            print("None Found")
        else:
            print(f"Done ({moved} moved)")
    except Exception as exc:
        exit_code = 1
        print(f"\nERROR: {type(exc).__name__}: {exc}")

    try:
        input("Press Enter To Exit...")
    except EOFError:
        pass
    sys.exit(exit_code)