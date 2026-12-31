"""
A Blind Date With a Folder
Tinder-style CLI triage for every file and folder inside a chosen directory (Windows).

Controls:
  Up Arrow    -> Open file/folder in default Windows app / Explorer
  Left Arrow  -> Send to Recycle Bin (Windows asks first if an item can't be recycled)
  Right Arrow -> Keep in folder
  Down Arrow  -> Pick a folder and move that item into it
  U           -> Undo last action (restores from Recycle Bin / moves back if possible)
  Q / Esc     -> Quit early
"""

from __future__ import annotations

import ctypes
import os
import shutil
import struct
import sys
from contextlib import contextmanager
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
# Open, Recycle Bin (SHFileOperationW), Restore, Move
# ---------------------------------------------------------------------------
FO_DELETE = 0x0003
FOF_ALLOWUNDO = 0x0040
FOF_NOCONFIRMATION = 0x0010
FOF_NOERRORUI = 0x0400
FOF_SILENT = 0x0004
FOF_WANTNUKEWARNING = 0x4000  # Ask before permanently deleting what can't be recycled

NOT_IN_BIN = "Item not found in Recycle Bin"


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


@contextmanager
def topmost_window():
    """Hidden topmost window that keeps dialogs in front of the console."""
    root = tk.Tk()
    try:
        root.withdraw()
        root.attributes("-topmost", True)
        root.update_idletasks()
        yield root
    finally:
        root.destroy()


def open_item_windows(path: Path) -> tuple[bool, str]:
    """Open a file or folder with Windows' default handler without advancing the deck."""
    try:
        os.startfile(str(path.resolve()))  # type: ignore[attr-defined]
        return True, "Opened in default app"
    except OSError as exc:
        return False, str(exc)


def send_to_recycle_bin(path: Path) -> tuple[bool, str]:
    """
    Send a file or folder to the Windows Recycle Bin.
    If Windows can't recycle it (too big, network drive...), Windows asks before
    deleting it permanently.
    """
    # absolute(), not resolve(): resolve() would recycle a link's target instead of the link
    src = str(path.absolute()) + "\0\0"
    with topmost_window() as root:
        op = SHFILEOPSTRUCTW(
            hwnd=int(root.wm_frame(), 16),
            wFunc=FO_DELETE,
            pFrom=src,
            pTo=None,
            fFlags=FOF_ALLOWUNDO
            | FOF_NOCONFIRMATION
            | FOF_NOERRORUI
            | FOF_SILENT
            | FOF_WANTNUKEWARNING,
            fAnyOperationsAborted=False,
            hNameMappings=None,
            lpszProgressTitle=None,
        )
        res = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    if op.fAnyOperationsAborted:
        return False, "Cancelled"
    if res != 0:
        return False, f"Shell error code {res}"
    if os.path.lexists(path):
        return False, "Item is still there"
    return True, "Sent to Recycle Bin"


def read_recycle_info(info_file: Path) -> tuple[int, str] | None:
    """Return (deletion time, original path) from a Recycle Bin $I file."""
    try:
        data = info_file.read_bytes()
        version, _size, deleted = struct.unpack_from("<qqq", data)
        # Version 2 (Windows 10+) stores the path length first; version 1 doesn't
        raw = data[28:] if version == 2 else data[24:]
        return deleted, raw.decode("utf-16-le").split("\0", 1)[0]
    except (OSError, struct.error, UnicodeDecodeError):
        return None


def restore_from_recycle_bin(original_path: Path) -> tuple[bool, str]:
    """
    Restore the most recently recycled item that came from `original_path`.
    Reads the Recycle Bin's own records, so it doesn't depend on the Windows
    language or on whether Explorer hides file extensions.
    """
    original = original_path.absolute()
    if os.path.lexists(original):
        return False, "Something else now has that name"

    volume = original.parent
    while not os.path.ismount(volume) and volume != volume.parent:
        volume = volume.parent

    wanted = os.path.normcase(str(original))
    newest: tuple[int, Path, Path] | None = None
    try:
        user_bins = list((volume / "$Recycle.Bin").iterdir())
    except OSError:
        user_bins = []
    for user_bin in user_bins:
        try:
            info_files = list(user_bin.glob("$I*"))
        except OSError:
            continue  # Another user's Recycle Bin
        for info_file in info_files:
            info = read_recycle_info(info_file)
            if info is None or os.path.normcase(info[1]) != wanted:
                continue
            content = info_file.with_name("$R" + info_file.name[2:])
            if os.path.lexists(content) and (newest is None or info[0] > newest[0]):
                newest = (info[0], content, info_file)

    if newest is None:
        return False, NOT_IN_BIN
    try:
        os.rename(newest[1], original)
    except OSError as exc:
        return False, str(exc)
    try:
        newest[2].unlink()
    except OSError:
        pass  # Item is back; a leftover record is harmless
    return True, "Restored from Recycle Bin"


def move_item(path: Path, dest_dir: Path) -> tuple[bool, Path | None, str]:
    """Move `path` into `dest_dir` without ever overwriting or merging."""
    source = path.absolute()
    target = dest_dir.absolute() / path.name
    if dest_dir.resolve() == source.parent.resolve():
        return False, None, "Already in that folder"
    if os.path.lexists(target):
        return False, None, f"'{path.name}' already exists in that folder"
    try:
        shutil.move(str(source), str(target))
    except (OSError, shutil.Error) as exc:
        return False, None, f"Move failed ({exc})"
    return True, target, f"Moved to {dest_dir}"


def pick_folder_and_move(path: Path) -> tuple[bool, Path | None, str]:
    """
    Ask for a destination folder and move `path` into it.
    Returns (ok, new_path, message).
    """
    with topmost_window() as root:
        selected = filedialog.askdirectory(
            parent=root, title=f"Move '{path.name}' to...", mustexist=True
        )
    if not selected:
        return False, None, "Move cancelled"
    return move_item(path, Path(selected))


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
    with topmost_window():
        selected = filedialog.askdirectory(title="A Blind Date With a Folder — Pick a folder")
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

        if not os.path.lexists(entry):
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
                    if msg != NOT_IN_BIN:  # Can't ever work, so don't block older undos
                        history.append(last)
                    banner = f"{RED}Undo failed ({msg}):{RESET} {last.original_path.name}"
            elif last.action == "moved":
                src = last.current_path
                if src is None or not os.path.lexists(src):
                    banner = f"{AMBER}Can't undo move — '{last.original_path.name}' isn't where it was moved.{RESET}"
                else:
                    ok, _, msg = move_item(src, last.original_path.parent)
                    if ok:
                        stats["moved"] = max(0, stats["moved"] - 1)
                        stats["undone"] += 1
                        idx = last.index
                        banner = f"{WHITE}↶ Moved back:{RESET} {last.original_path.name}"
                    else:
                        history.append(last)
                        banner = f"{RED}Undo failed — {msg}{RESET}"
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
            ok, new_path, msg = pick_folder_and_move(entry)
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