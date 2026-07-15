"""
skills/spotify.py — Bella Spotify Control Skill

Keyboard-driven Spotify automation using native shortcuts.
No UI-TARS vision needed — all actions use pyautogui directly.

Spotify Desktop keyboard shortcuts reference:
  Space        — Play/Pause
  Ctrl+Right   — Next track
  Ctrl+Left    — Previous track
  Ctrl+Up      — Volume up
  Ctrl+Down    — Volume down
  Ctrl+Shift+Down — Mute
  Ctrl+K       — Search
  Ctrl+L       — Liked Songs
"""

import logging
import time

from core import executor

logger = logging.getLogger(__name__)


def play_pause() -> None:
    """Toggle play/pause."""
    logger.info("Spotify: play/pause")
    executor.press_key("space")


def next_track() -> None:
    """Skip to next track."""
    logger.info("Spotify: next track")
    executor.hotkey("ctrl", "right")


def previous_track() -> None:
    """Go to previous track."""
    logger.info("Spotify: previous track")
    executor.hotkey("ctrl", "left")


def volume_up() -> None:
    """Increase volume."""
    logger.info("Spotify: volume up")
    executor.hotkey("ctrl", "up")


def volume_down() -> None:
    """Decrease volume."""
    logger.info("Spotify: volume down")
    executor.hotkey("ctrl", "down")


def mute() -> None:
    """Mute/unmute."""
    logger.info("Spotify: mute toggle")
    executor.hotkey("ctrl", "shift", "down")


def open_search() -> None:
    """Focus the search bar."""
    logger.info("Spotify: open search")
    executor.hotkey("ctrl", "k")


def liked_songs() -> None:
    """Navigate to Liked Songs."""
    logger.info("Spotify: liked songs")
    executor.hotkey("ctrl", "l")


def open_spotify() -> None:
    """Launch Spotify via Windows search."""
    logger.info("Opening Spotify application.")
    executor.open_application("Spotify")


def search_and_play(query: str) -> list[dict]:
    """
    Return a structured action plan for searching and playing something on Spotify.

    Args:
        query: Search term (e.g. "Cradle Song Brahms")

    Returns:
        List of action step dicts compatible with brain.py output format.
    """
    return [
        {"action": "open_app",  "target": "Spotify",           "value": ""},
        {"action": "wait",      "target": "2",                  "value": ""},
        {"action": "click",     "target": "search bar",         "value": ""},
        {"action": "type",      "target": "search bar",         "value": query},
        {"action": "hotkey",    "target": "enter",              "value": ""},
        {"action": "wait",      "target": "2",                  "value": ""},
        {"action": "click",     "target": "first search result","value": ""},
    ]


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    print("Spotify skill test — toggling play/pause in 2 seconds...")
    time.sleep(2)
    play_pause()
