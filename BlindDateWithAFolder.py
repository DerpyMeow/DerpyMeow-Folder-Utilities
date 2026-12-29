"""
A Blind Date With a Folder
Tinder-style CLI triage for every file and folder inside a chosen directory (Windows).

Controls:
  Up Arrow    -> Open file/folder in default Windows app / Explorer
  Left Arrow  -> Send to Recycle Bin (never permanent delete)
  Right Arrow -> Keep in folder
  Down Arrow  -> Open Windows Explorer "Move items" dialog for that item
  U           -> Undo last action (restores from Recycle Bin / moves back if possible)
  Q / Esc     -> Quit early
"""

from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from ctypes import wintypes
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import filedialog


# ---------------------------------------------------------------------------
# Windows ANSI color support
# ---------------------------------------------------------------------------
def enable_ansi_colors() -> None:
    if os.name != "nt":
        return
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
    mode = wintypes.DWORD()
    if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
        ENABLE_VIRTUAL_TERMINAL_PROCESSING = 0x0004
        kernel32.SetConsoleMode(handle, mode.value | ENABLE_VIRTUAL_TERMINAL_PROCESSING)


RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"
PINK = "\033[38;5;205m"
HOT_PINK = "\033[38;5;198m"
GREEN = "\033[38;5;46m"
RED = "\033[38;5;196m"
AMBER = "\033[38;5;214m"
CYAN = "\033[38;5;51m"
WHITE = "\033[97m"
GRAY = "\033[90m"


# ---------------------------------------------------------------------------
# Windows Shell API: Open, Recycle Bin (IFileOperation / SHFileOperationW), Move
# ---------------------------------------------------------------------------
FO_DELETE = 0x0003
FOF_ALLOWUNDO = 0x0040
FOF_NOCONFIRMATION = 0x0010
FOF_NOERRORUI = 0x0400
FOF_SILENT = 0x0004


class SHFILEOPSTRUCTW(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("wFunc", wintypes.UINT),
        ("pFrom", wintypes.LPCWSTR),
        ("pTo", wintypes.LPCWSTR),
        ("fFlags", wintypes.UINT),
        ("fAnyOperationsAborted", wintypes.BOOL),
        ("hNameMappings", ctypes.c_void_p),
        ("lpszProgressTitle", wintypes.LPCWSTR),
    ]


@dataclass
class UndoRecord:
    action: str          # "kept" | "recycled" | "moved"
    index: int           # 0-based index into `entries`
    original_path: Path
    current_path: Path | None = None


def open_item_windows(path: Path) -> tuple[bool, str]:
    """Open a file or folder with Windows' default handler without advancing the deck."""
    try:
        os.startfile(str(path.resolve()))  # type: ignore[attr-defined]
        return True, "Opened in default app"
    except OSError as exc:
        return False, str(exc)


def send_to_recycle_bin(path: Path) -> tuple[bool, str]:
    """
    Send a file or folder to the Windows Recycle Bin (never permanent delete).
    Uses FOF_NO_UI / minimal flags so Shell doesn't stall indexing progress dialogs.
    """
    resolved = path.resolve()
    src = str(resolved) + "\0\0"
    op = SHFILEOPSTRUCTW(
        hwnd=None,
        wFunc=FO_DELETE,
        pFrom=src,
        pTo=None,
        fFlags=FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_NOERRORUI | FOF_SILENT,
        fAnyOperationsAborted=False,
        hNameMappings=None,
        lpszProgressTitle=None,
    )
    res = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    if res != 0:
        return False, f"Shell error code {res}"
    if op.fAnyOperationsAborted:
        return False, "Operation aborted"
    return True, "Sent to Recycle Bin"


def restore_from_recycle_bin(original_path: Path) -> tuple[bool, str]:
    """
    Find the most recently recycled item matching `original_path` via Shell COM
    Recycle Bin namespace and invoke its 'Restore' verb.
    """
    target = str(original_path.resolve())
    escaped = target.replace("'", "''")
    ps_script = (
        f"$orig = '{escaped}'; "
        "$shell = New-Object -ComObject Shell.Application; "
        "$bin = $shell.NameSpace(10); "  # ssfBITBUCKET = 10
        "if ($null -eq $bin) { exit 2 }; "
        "$matches = @(); "
        "foreach ($item in $bin.Items()) { "
        "  $origPath = $bin.GetDetailsOf($item, 1); "  # Original Location
        "  $name = $item.Name; "
        "  $full = Join-Path $origPath $name; "
        "  if ($full -ieq $orig) { $matches += $item } "
        "}; "
        "if ($matches.Count -eq 0) { exit 3 }; "
        "$targetItem = $matches[$matches.Count - 1]; "
        "$restoreVerb = $targetItem.Verbs() | Where-Object { $_.Name -replace '&','' -match 'Restore' } | Select-Object -First 1; "
        "if ($null -eq $restoreVerb) { exit 4 }; "
        "$restoreVerb.DoIt(); "
        "Start-Sleep -Milliseconds 250; "
        "if (Test-Path -LiteralPath $orig) { exit 0 } else { exit 5 }"
    )
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-STA", "-Command", ps_script],
            capture_output=True,
            text=True,
            timeout=20,
        )
        if proc.returncode == 0:
            return True, "Restored from Recycle Bin"
        if proc.returncode == 3:
            return False, "Item not found in Recycle Bin"
        if proc.returncode == 4:
            return False, "Restore verb unavailable"
        return False, proc.stderr.strip() or f"Restore exited with {proc.returncode}"
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, str(exc)


def open_explorer_move_dialog(path: Path) -> tuple[bool, Path | None, str]:
    """
    Open Windows Explorer's folder picker for `path` and move it via Shell COM.
    Returns (ok, new_path_if_known, message).
    """
    target = str(path.resolve())
    escaped = target.replace("'", "''")
    ps_script = (
        f"$p = '{escaped}'; "
        "$parent = Split-Path -Parent $p; "
        "$name = Split-Path -Leaf $p; "
        "$shell = New-Object -ComObject Shell.Application; "
        "$folder = $shell.NameSpace($parent); "
        "$item = $folder.ParseName($name); "
        "if ($null -eq $item) { exit 2 }; "
        "$dest = $shell.BrowseForFolder(0, 'Move item to...', 0); "
        "if ($null -eq $dest) { exit 3 }; "
        "$destPath = $dest.Self.Path; "
        "$folder.MoveHere($item); "
        "Write-Output $destPath"
    )
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-STA", "-Command", ps_script],
            capture_output=True,
            text=True,
        )
        if proc.returncode == 0:
            dest_dir = proc.stdout.strip().splitlines()[-1] if proc.stdout.strip() else ""
            new_path = Path(dest_dir) / path.name if dest_dir else None
            return True, new_path, "Moved via Explorer"
        if proc.returncode == 3:
            return False, None, "Move cancelled"
        return False, None, proc.stderr.strip() or f"Move exited with {proc.returncode}"
    except OSError as exc:
        return False, None, str(exc)


# ---------------------------------------------------------------------------
# Windows console key reader (Arrow keys + U via msvcrt)
# ---------------------------------------------------------------------------
def read_swipe_key() -> str:
    """
    Block until the user presses Up, Left, Right, Down, U, Q, or Esc.
    Returns: 'up', 'left', 'right', 'down', 'undo', or 'quit'
    """
    import msvcrt

    while True:
        ch = msvcrt.getwch()
        if ch in ("\x00", "\xe0"):  # Extended / arrow key prefix
            code = msvcrt.getwch()
            if code == "H":  # Up arrow
                return "up"
            if code == "K":  # Left arrow
                return "left"
            if code == "M":  # Right arrow
                return "right"
            if code == "P":  # Down arrow
                return "down"
        elif ch in ("u", "U"):
            return "undo"
        elif ch in ("q", "Q", "\x1b"):
            return "quit"


# ---------------------------------------------------------------------------
# Folder picker & formatting helpers
# ---------------------------------------------------------------------------
def pick_folder_windows() -> Path | None:
    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    selected = filedialog.askdirectory(title="A Blind Date With a Folder — Pick a folder")
    root.destroy()
    return Path(selected) if selected else None


def format_size(num_bytes: int) -> str:
    units = ["B", "KB", "MB", "GB", "TB"]
    size = float(num_bytes)
    for unit in units:
        if size < 1024 or unit == units[-1]:
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024.0
    return f"{num_bytes} B"


def folder_stats(folder: Path, max_depth: int = 2) -> tuple[int, int, bool]:
    """
    Fast bounded folder scan so large folders don't freeze the TUI on recycle/render.
    Returns (item_count, total_bytes, is_truncated).
    """
    total = 0
    items = 0
    truncated = False
    base_parts = len(folder.parts)

    for root, dirs, files in os.walk(folder, topdown=True):
        depth = len(Path(root).parts) - base_parts
        if depth >= max_depth:
            dirs[:] = []
            truncated = True
        for name in files:
            try:
                total += (Path(root) / name).stat().st_size
            except OSError:
                pass
        items += len(dirs) + len(files)
        if items >= 2000:
            truncated = True
            break
    return items, total, truncated


def render_card(
    item: Path,
    index: int,
    total: int,
    stats: dict[str, int],
    can_undo: bool,
    status_banner: str = "",
) -> None:
    os.system("cls")
    is_dir = item.is_dir()
    kind_badge = f"{AMBER}[FOLDER]{RESET}" if is_dir else f"{CYAN}[FILE]{RESET}"

    try:
        st = item.lstat()
        mtime = datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M")
        if is_dir:
            sub_count, size_bytes, truncated = folder_stats(item)
            suffix = "+" if truncated else ""
            size_str = f"{format_size(size_bytes)}{suffix} ({sub_count}{suffix} items)"
        else:
            size_str = format_size(st.st_size)
    except OSError:
        mtime = "unknown"
        size_str = "unknown"

    ext = "(folder)" if is_dir else (item.suffix.lower() or "(no ext)")
    undo_label = f"{WHITE}U Undo{RESET}" if can_undo else f"{DIM}U Undo{RESET}"

    print(f"{HOT_PINK}{BOLD}  ♥ A BLIND DATE WITH A FOLDER ♥{RESET}  {DIM}{index}/{total}{RESET}")
    print(f"{GRAY}  {'─' * 74}{RESET}")
    print(
        f"  {GREEN}Kept: {stats['kept']}{RESET}   "
        f"{RED}Recycled: {stats['recycled']}{RESET}   "
        f"{AMBER}Moved: {stats['moved']}{RESET}   "
        f"{CYAN}Opened: {stats['opened']}{RESET}   "
        f"{GRAY}Undone: {stats['undone']}{RESET}"
    )
    print()
    print(f"  {PINK}╭{'─' * 70}╮{RESET}")
    print(f"  {PINK}│{RESET}  {kind_badge}  {WHITE}{BOLD}{item.name[:56]}{RESET}")
    print(f"  {PINK}│{RESET}  {DIM}Type:{RESET}     {ext}")
    print(f"  {PINK}│{RESET}  {DIM}Size:{RESET}     {size_str}")
    print(f"  {PINK}│{RESET}  {DIM}Modified:{RESET} {mtime}")
    print(f"  {PINK}╰{'─' * 70}╯{RESET}")
    print()
    print(
        f"  {CYAN}▲ UP{RESET} Open   "
        f"{RED}◀ LEFT{RESET} Recycle   "
        f"{GREEN}▶ RIGHT{RESET} Keep   "
        f"{AMBER}▼ DOWN{RESET} Move   "
        f"{undo_label}   "
        f"{GRAY}Q Quit{RESET}"
    )

    if status_banner:
        print(f"\n  {status_banner}")


def main() -> None:
    enable_ansi_colors()

    folder = pick_folder_windows()
    if folder is None or not folder.is_dir():
        print(f"{AMBER}No folder selected. Exiting.{RESET}")
        return

    entries = sorted(folder.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
    total = len(entries)

    if total == 0:
        print(f"{DIM}Folder is empty: {folder}{RESET}")
        input("Press Enter to exit...")
        return

    stats = {"kept": 0, "recycled": 0, "moved": 0, "opened": 0, "undone": 0}
    history: list[UndoRecord] = []
    banner = ""

    idx = 0
    while idx < total:
        entry = entries[idx]

        if not entry.exists():
            banner = f"{DIM}Skipped '{entry.name}' (no longer at original path).{RESET}"
            idx += 1
            continue

        render_card(entry, idx + 1, total, stats, bool(history), banner)
        action = read_swipe_key()

        if action == "quit":
            print(f"\n{DIM}Ended early at {idx}/{total}.{RESET}")
            return

        if action == "undo":
            if not history:
                banner = f"{DIM}Nothing to undo.{RESET}"
                continue

            last = history.pop()
            if last.action == "kept":
                stats["kept"] = max(0, stats["kept"] - 1)
                stats["undone"] += 1
                idx = last.index
                banner = f"{WHITE}↶ Undid Keep:{RESET} {last.original_path.name}"
            elif last.action == "recycled":
                ok, msg = restore_from_recycle_bin(last.original_path)
                if ok:
                    stats["recycled"] = max(0, stats["recycled"] - 1)
                    stats["undone"] += 1
                    idx = last.index
                    banner = f"{WHITE}↶ {msg}:{RESET} {last.original_path.name}"
                else:
                    history.append(last)
                    banner = f"{RED}Undo failed ({msg}):{RESET} {last.original_path.name}"
            elif last.action == "moved":
                src = last.current_path
                if src and src.exists():
                    try:
                        shutil.move(str(src), str(last.original_path))
                        stats["moved"] = max(0, stats["moved"] - 1)
                        stats["undone"] += 1
                        idx = last.index
                        banner = f"{WHITE}↶ Moved back:{RESET} {last.original_path.name}"
                    except (OSError, shutil.Error) as exc:
                        history.append(last)
                        banner = f"{RED}Undo move failed ({exc}){RESET}"
                else:
                    history.append(last)
                    banner = f"{AMBER}Can't undo move — destination path wasn't tracked/found.{RESET}"
            continue

        if action == "up":
            ok, msg = open_item_windows(entry)
            if ok:
                stats["opened"] += 1
                banner = f"{CYAN}▲ {msg}:{RESET} {entry.name} (still in deck)"
            else:
                banner = f"{RED}Open failed ({msg}):{RESET} {entry.name}"
            continue

        if action == "right":
            stats["kept"] += 1
            history.append(UndoRecord("kept", idx, entry))
            banner = f"{GREEN}♥ Matched / Kept:{RESET} {entry.name}"
            idx += 1
            continue

        if action == "left":
            ok, msg = send_to_recycle_bin(entry)
            if ok:
                stats["recycled"] += 1
                history.append(UndoRecord("recycled", idx, entry))
                banner = f"{RED}✖ Swiped Left → {msg}:{RESET} {entry.name}"
                idx += 1
            else:
                banner = f"{RED}Recycle failed ({msg}) — try again or press Q.{RESET}"
            continue

        if action == "down":
            ok, new_path, msg = open_explorer_move_dialog(entry)
            if ok:
                stats["moved"] += 1
                history.append(UndoRecord("moved", idx, entry, current_path=new_path))
                banner = f"{AMBER}▼ {msg}:{RESET} {entry.name}"
                idx += 1
            else:
                banner = f"{AMBER}{msg} — item stayed in card deck.{RESET}"

    os.system("cls")
    print(f"{HOT_PINK}{BOLD}  ♥ BLIND DATE COMPLETE ♥{RESET}")
    print(f"  Folder:   {folder}")
    print(f"  Total:    {total}")
    print(f"  Kept:     {GREEN}{stats['kept']}{RESET}")
    print(f"  Recycled: {RED}{stats['recycled']}{RESET}")
    print(f"  Moved:    {AMBER}{stats['moved']}{RESET}")
    print(f"  Opened:   {CYAN}{stats['opened']}{RESET}")
    print(f"  Undone:   {WHITE}{stats['undone']}{RESET}")
    input("\nPress Enter to exit...")


if __name__ == "__main__":
    if os.name != "nt":
        print("This script uses Windows Recycle Bin and Explorer APIs.")
        sys.exit(1)
    main()