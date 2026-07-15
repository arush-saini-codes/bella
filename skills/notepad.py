"""
skills/notepad.py — Bella Notepad Output Channel

Phase 1 output channel for search results, AI responses, and file listings.
Maintains a single Notepad window per session.
Results are appended with timestamps via Windows clipboard + pyautogui.
"""

import logging
import time
import subprocess
import threading
from datetime import datetime
from pathlib import Path

import pyautogui
import pyperclip
import psutil
import win32gui
import win32con
import win32process

logger = logging.getLogger(__name__)

# ── State ──────────────────────────────────────────────────────────────────────
_notepad_hwnd: int | None = None   # Window handle for the current session's Notepad
_notepad_pid:  int | None = None   # Process ID
_write_lock = threading.Lock()     # Prevent race conditions on concurrent writes

NOTEPAD_TITLE_PREFIX = "Bella Notes"


def write_to_notepad(text: str, label: str = "INFO") -> None:
    """
    Append a timestamped message to the Bella Notepad window.
    Opens a new Notepad window if none exists for this session.

    Args:
        text:  The text content to write.
        label: Category label shown before the entry (e.g. "SEARCH", "INFO").
    """
    with _write_lock:
        _ensure_notepad_open()
        entry = _format_entry(text, label)
        _append_text(entry)
        logger.info(f"Written to Notepad ({label}): {text[:80]}...")


def _format_entry(text: str, label: str) -> str:
    """Format a timestamped entry for Notepad."""
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    separator = "-" * 60
    return f"\n{separator}\n[{ts}] [{label}]\n{separator}\n{text}\n"


def _ensure_notepad_open() -> None:
    """Open Notepad if not already open; bring existing window to front."""
    global _notepad_hwnd, _notepad_pid

    # Check if our tracked window is still alive
    if _notepad_hwnd and _is_window_alive(_notepad_hwnd):
        _bring_to_front(_notepad_hwnd)
        return

    # Open a fresh Notepad
    logger.info("Opening new Notepad window for Bella session.")
    proc = subprocess.Popen(["notepad.exe"])
    _notepad_pid = proc.pid
    time.sleep(1.0)   # give Notepad time to open

    # Find the window handle by process ID
    _notepad_hwnd = _find_notepad_hwnd(_notepad_pid)
    if not _notepad_hwnd:
        # Fallback: find any recently opened Notepad
        _notepad_hwnd = _find_any_notepad_hwnd()

    if _notepad_hwnd:
        _bring_to_front(_notepad_hwnd)
        # Write a session header
        header = (
            f"{'=' * 60}\n"
            f"  BELLA SESSION — {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
            f"{'=' * 60}\n"
        )
        _append_text(header)
    else:
        logger.warning("Could not find Notepad window handle — text append may fail.")


def _append_text(text: str) -> None:
    """
    Append text to the open Notepad window.
    Strategy: focus Notepad → Ctrl+End (go to end) → paste via clipboard.
    """
    if _notepad_hwnd:
        _bring_to_front(_notepad_hwnd)
    time.sleep(0.2)

    # Save current clipboard content
    try:
        original_clipboard = pyperclip.paste()
    except Exception:
        original_clipboard = ""

    try:
        pyperclip.copy(text)
        pyautogui.hotkey("ctrl", "End")          # move cursor to end of document
        time.sleep(0.1)
        pyautogui.hotkey("ctrl", "v")            # paste
        time.sleep(0.2)
    except Exception as e:
        logger.error(f"Failed to write to Notepad: {e}")
    finally:
        # Restore clipboard
        try:
            pyperclip.copy(original_clipboard)
        except Exception:
            pass


def _is_window_alive(hwnd: int) -> bool:
    """Return True if the window handle still refers to a valid window."""
    try:
        return win32gui.IsWindow(hwnd) and win32gui.IsWindowVisible(hwnd)
    except Exception:
        return False


def _bring_to_front(hwnd: int) -> None:
    """Restore and focus a window by handle."""
    try:
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        win32gui.SetForegroundWindow(hwnd)
    except Exception as e:
        logger.debug(f"Could not bring window to front: {e}")


def _find_notepad_hwnd(pid: int) -> int | None:
    """Find a Notepad window by process ID."""
    result = [None]

    def callback(hwnd, _):
        try:
            _, found_pid = win32process.GetWindowThreadProcessId(hwnd)
            if found_pid == pid and win32gui.IsWindowVisible(hwnd):
                title = win32gui.GetWindowText(hwnd)
                if "Notepad" in title or "notepad" in title.lower():
                    result[0] = hwnd
        except Exception:
            pass

    win32gui.EnumWindows(callback, None)
    return result[0]


def _find_any_notepad_hwnd() -> int | None:
    """Fallback: find any visible Notepad window."""
    result = [None]

    def callback(hwnd, _):
        if win32gui.IsWindowVisible(hwnd):
            title = win32gui.GetWindowText(hwnd)
            if "Notepad" in title:
                result[0] = hwnd

    win32gui.EnumWindows(callback, None)
    return result[0]


def close_notepad() -> None:
    """Close the session Notepad window (does not save)."""
    global _notepad_hwnd, _notepad_pid
    if _notepad_hwnd and _is_window_alive(_notepad_hwnd):
        try:
            win32gui.PostMessage(_notepad_hwnd, win32con.WM_CLOSE, 0, 0)
        except Exception as e:
            logger.error(f"Failed to close Notepad: {e}")
    _notepad_hwnd = None
    _notepad_pid  = None


def notepad_is_open() -> bool:
    """Return True if a Notepad session is currently active."""
    return _notepad_hwnd is not None and _is_window_alive(_notepad_hwnd)


# ── Module self-test ───────────────────────────────────────────────────────────

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    write_to_notepad("SearXNG Search Result:\nGold price today: ₹73,450 per 10g (MCX)", label="SEARCH")
    time.sleep(1)
    write_to_notepad("Task completed: Opened Downloads folder and located resume_2025.pdf", label="TASK")
