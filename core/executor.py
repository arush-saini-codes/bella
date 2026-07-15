"""
core/executor.py — Bella Physical Action Executor

pyautogui wrapper for mouse and keyboard control.
Called by core/vision.py after UI-TARS returns coordinates.
All actions include safety pauses to allow the OS to respond.
"""

import logging
import time
from typing import Literal

import pyautogui
import pyperclip

logger = logging.getLogger(__name__)

# ── pyautogui global config ────────────────────────────────────────────────────
pyautogui.FAILSAFE   = True    # move mouse to top-left corner to abort
pyautogui.PAUSE      = 0.05   # 50ms pause between every pyautogui call

# Pause (seconds) after each action to let the UI respond
POST_ACTION_PAUSE = 0.4
POST_TYPE_PAUSE   = 0.2
POST_HOTKEY_PAUSE = 0.3


# ── Click actions ──────────────────────────────────────────────────────────────

def click(x: int, y: int, button: Literal["left", "right", "middle"] = "left") -> None:
    """Single click at (x, y)."""
    logger.debug(f"click({x}, {y}, button={button})")
    pyautogui.moveTo(x, y, duration=0.15)
    pyautogui.click(x, y, button=button)
    time.sleep(POST_ACTION_PAUSE)


def double_click(x: int, y: int) -> None:
    """Double click at (x, y)."""
    logger.debug(f"double_click({x}, {y})")
    pyautogui.moveTo(x, y, duration=0.15)
    pyautogui.doubleClick(x, y)
    time.sleep(POST_ACTION_PAUSE)


def right_click(x: int, y: int) -> None:
    """Right click at (x, y)."""
    click(x, y, button="right")


# ── Drag ───────────────────────────────────────────────────────────────────────

def drag(x1: int, y1: int, x2: int, y2: int, duration: float = 0.5) -> None:
    """
    Click and drag from (x1, y1) to (x2, y2).

    Args:
        duration: Time in seconds for the drag motion.
    """
    logger.debug(f"drag({x1},{y1}) -> ({x2},{y2})")
    pyautogui.moveTo(x1, y1, duration=0.15)
    pyautogui.dragTo(x2, y2, duration=duration, button="left")
    time.sleep(POST_ACTION_PAUSE)


# ── Scroll ─────────────────────────────────────────────────────────────────────

def scroll(direction: Literal["up", "down"], clicks: int = 3, x: int | None = None, y: int | None = None) -> None:
    """
    Scroll the mouse wheel.

    Args:
        direction: "up" or "down".
        clicks:    Number of scroll wheel clicks.
        x, y:      Optional position to scroll at (defaults to current position).
    """
    logger.debug(f"scroll({direction}, clicks={clicks})")
    amount = clicks if direction == "up" else -clicks
    if x is not None and y is not None:
        pyautogui.scroll(amount, x=x, y=y)
    else:
        pyautogui.scroll(amount)
    time.sleep(POST_ACTION_PAUSE)


# ── Keyboard ───────────────────────────────────────────────────────────────────

def type_text(text: str, interval: float = 0.03) -> None:
    """
    Type a string of text using clipboard paste (faster and more reliable
    than pyautogui.typewrite for non-ASCII or long strings).

    Args:
        text:     The text to type.
        interval: Unused (kept for API compatibility).
    """
    logger.debug(f"type_text('{text[:60]}{'...' if len(text)>60 else ''}')")
    # Use clipboard for speed and Unicode support
    try:
        original = pyperclip.paste()
    except Exception:
        original = ""

    pyperclip.copy(text)
    pyautogui.hotkey("ctrl", "v")
    time.sleep(POST_TYPE_PAUSE)

    # Restore clipboard
    try:
        pyperclip.copy(original)
    except Exception:
        pass


def hotkey(*keys: str) -> None:
    """
    Press a keyboard shortcut.

    Examples:
        hotkey("ctrl", "c")
        hotkey("enter")
        hotkey("ctrl", "shift", "t")
    """
    logger.debug(f"hotkey({'+'.join(keys)})")
    pyautogui.hotkey(*keys)
    time.sleep(POST_HOTKEY_PAUSE)


def press_key(key: str) -> None:
    """Press and release a single key (e.g. 'enter', 'tab', 'escape')."""
    logger.debug(f"press_key({key})")
    pyautogui.press(key)
    time.sleep(POST_HOTKEY_PAUSE)


# ── High-level composite actions ───────────────────────────────────────────────

def click_and_type(x: int, y: int, text: str) -> None:
    """Click at (x, y) then type text — common for filling form fields."""
    click(x, y)
    time.sleep(0.1)
    hotkey("ctrl", "a")     # select all existing text in the field
    type_text(text)


LAST_URL = ""
LAST_APP = ""

def open_url_in_browser(url: str) -> None:
    """
    Open a URL. If the target is just a browser name (like brave.com),
    launch the browser application directly using subprocess.
    Otherwise, open the URL using webbrowser.open().
    """
    global LAST_URL
    global LAST_APP
    import subprocess
    import webbrowser
    import os

    url_lower = url.lower()
    LAST_URL = url_lower
    LAST_APP = ""
    
    # Launch Brave directly if target is just the browser
    if url_lower in ("brave", "brave.com", "http://brave.com", "https://brave.com"):
        logger.info("Target is Brave browser. Launching application directly.")
        brave_paths = [
            r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
            r"C:\Program Files (x86)\BraveSoftware\Brave-Browser\Application\brave.exe",
            os.path.expandvars(r"%LOCALAPPDATA%\BraveSoftware\Brave-Browser\Application\brave.exe")
        ]
        
        for path in brave_paths:
            if os.path.exists(path):
                subprocess.Popen([path])
                time.sleep(2.0)
                return
                
        # Fallback if executable not found
        logger.warning("Brave executable not found at standard paths. Falling back to Windows search.")
        open_application("Brave")
        return

    # For actual website URLs, use webbrowser
    logger.info(f"Opening URL: {url}")
    if not url_lower.startswith(("http://", "https://")):
        url = "https://" + url
        
    webbrowser.open(url)
    time.sleep(2.0)


def try_smart_click(target: str) -> bool:
    """
    Attempt a pre-vision smart click using a 2-layer approach:
    Layer 1: Hardcoded lookup table for zero-latency execution.
    Layer 2: AI Brain query for unknown targets.
    """
    target_lower = target.lower()
    url_lower = LAST_URL.lower()
    app_lower = LAST_APP.lower()
    
    # Layer 1: Instant lookup table
    if "address bar" in target_lower or "url bar" in target_lower:
        logger.info("Layer 1 Smart click: Using Ctrl+L for address bar.")
        hotkey("ctrl", "l")
        return True
    if "new tab" in target_lower:
        logger.info("Layer 1 Smart click: Using Ctrl+T for new tab.")
        hotkey("ctrl", "t")
        return True
    if "refresh" in target_lower:
        logger.info("Layer 1 Smart click: Using F5 for refresh.")
        press_key("f5")
        return True
        
    if "youtube.com" in url_lower:
        if "search bar" in target_lower:
            logger.info("Layer 1 Smart click: Using '/' for YouTube search bar.")
            press_key("/")
            return True
        if "play button" in target_lower or "pause" in target_lower:
            logger.info("Layer 1 Smart click: Using 'k' for YouTube play/pause.")
            press_key("k")
            return True
        if "full screen" in target_lower:
            logger.info("Layer 1 Smart click: Using 'f' for YouTube full screen.")
            press_key("f")
            return True
        if "mute" in target_lower:
            logger.info("Layer 1 Smart click: Using 'm' for YouTube mute.")
            press_key("m")
            return True
        if "next" in target_lower:
            logger.info("Layer 1 Smart click: Using 'shift+n' for YouTube next.")
            hotkey("shift", "n")
            return True
        if "search result" in target_lower:
            logger.info("Layer 1 Smart click: Using Tab x3 -> Enter for YouTube search result.")
            time.sleep(2.0)  # Wait for results to load
            for _ in range(3):
                press_key("tab")
                time.sleep(0.2)
            press_key("enter")
            return True

    if "spotify" in app_lower:
        if "play button" in target_lower or "pause" in target_lower:
            logger.info("Layer 1 Smart click: Using 'space' for Spotify play/pause.")
            press_key("space")
            return True
        if "next" in target_lower:
            logger.info("Layer 1 Smart click: Using Ctrl+Right for Spotify next.")
            hotkey("ctrl", "right")
            return True
        if "previous" in target_lower:
            logger.info("Layer 1 Smart click: Using Ctrl+Left for Spotify previous.")
            hotkey("ctrl", "left")
            return True
        if "mute" in target_lower:
            logger.info("Layer 1 Smart click: Using Ctrl+Shift+Down for Spotify mute.")
            hotkey("ctrl", "shift", "down")
            return True
        if "search bar" in target_lower:
            logger.info("Layer 1 Smart click: Using Ctrl+K for Spotify search.")
            hotkey("ctrl", "k")
            return True
        if "volume up" in target_lower:
            logger.info("Layer 1 Smart click: Using Ctrl+Up for Spotify volume up.")
            hotkey("ctrl", "up")
            return True
        if "volume down" in target_lower:
            logger.info("Layer 1 Smart click: Using Ctrl+Down for Spotify volume down.")
            hotkey("ctrl", "down")
            return True

    # Layer 2: Brain shortcut query
    from core.brain import get_smart_shortcut
    
    logger.info(f"Layer 2 Smart click: Asking Brain for shortcut for '{target}' on {LAST_URL}")
    response = get_smart_shortcut(LAST_URL, target)
    
    method = response.get("method", "vision").lower()
    if method == "vision":
        return False
        
    keys = response.get("keys", [])
    reason = response.get("reason", "")
    
    logger.info(f"Brain suggested {method} with keys {keys}. Reason: {reason}")
    
    if method == "hotkey":
        if isinstance(keys, list):
            hotkey(*keys)
        else:
            hotkey(keys)
        return True
        
    elif method == "press":
        if isinstance(keys, list) and len(keys) > 0:
            press_key(keys[0])
        elif isinstance(keys, str):
            press_key(keys)
        return True
        
    return False


# ── Common folder paths ────────────────────────────────────────────────────────
import subprocess
import os as _os

COMMON_FOLDERS = {
    "downloads": _os.path.join(_os.path.expanduser("~"), "Downloads"),
    "download": _os.path.join(_os.path.expanduser("~"), "Downloads"),
    "documents": _os.path.join(_os.path.expanduser("~"), "Documents"),
    "document": _os.path.join(_os.path.expanduser("~"), "Documents"),
    "docs": _os.path.join(_os.path.expanduser("~"), "Documents"),
    "desktop": _os.path.join(_os.path.expanduser("~"), "Desktop"),
    "pictures": _os.path.join(_os.path.expanduser("~"), "Pictures"),
    "picture": _os.path.join(_os.path.expanduser("~"), "Pictures"),
    "photos": _os.path.join(_os.path.expanduser("~"), "Pictures"),
    "images": _os.path.join(_os.path.expanduser("~"), "Pictures"),
    "videos": _os.path.join(_os.path.expanduser("~"), "Videos"),
    "video": _os.path.join(_os.path.expanduser("~"), "Videos"),
    "music": _os.path.join(_os.path.expanduser("~"), "Music"),
}


def open_folder(folder_name: str) -> bool:
    import subprocess, os, logging
    from core.tts import speak
    
    folder_key = folder_name.lower().strip()
    
    for prefix in ["my ", "the ", "open ", "go to ", "folder "]:
        if folder_key.startswith(prefix):
            folder_key = folder_key[len(prefix):]
    
    # EXACT lookup only — no loops, no partial matching
    if folder_key in COMMON_FOLDERS:
        path = COMMON_FOLDERS[folder_key]
        subprocess.Popen(['explorer', path])
        speak(f"Opening {folder_name} folder.")
        logging.info(f"open_folder: '{folder_name}' → '{path}'")
        return True
    
    if os.path.isdir(folder_name):
        subprocess.Popen(['explorer', folder_name])
        return True
    
    speak(f"I couldn't find a folder called {folder_name}.")
    return False


# Map brain-generated app names to actual Windows Start Menu search names
APP_NAME_CORRECTIONS = {
    "brave browser": "brave",
    "brave web browser": "brave",
    "google chrome": "chrome",
    "chrome browser": "chrome",
    "firefox browser": "firefox",
    "mozilla firefox": "firefox",
    "microsoft edge": "msedge",
    "edge browser": "msedge",
    "visual studio code": "code",
    "vs code": "code",
    "vscode": "code",
    "file explorer": "file explorer",
    "file manager": "file explorer",
    "windows explorer": "file explorer",
    "command prompt": "cmd",
    "terminal": "terminal",
    "windows terminal": "terminal",
    "task manager": "task manager",
    "control panel": "control panel",
    "system settings": "settings",
    "whatsapp desktop": "whatsapp",
    "whatsapp app": "whatsapp",
    "spotify music": "spotify",
    "spotify app": "spotify",
    "notepad app": "notepad",
    "calculator app": "calculator",
    "notepad++": "notepad++",
}

def open_application(app_name: str) -> None:
    """
    Open an application by name using Windows search (Win key).

    Args:
        app_name: Name of the application (e.g. "Notepad", "Chrome", "WhatsApp").
    """
    global LAST_APP
    global LAST_URL
    
    app_key = app_name.lower().strip()
    LAST_APP = app_key
    LAST_URL = ""
    
    corrected_name = APP_NAME_CORRECTIONS.get(app_key, app_key)
    
    # Also try without common suffixes if not in the dict
    if corrected_name == app_key:  # wasn't found in corrections
        for suffix in [" browser", " app", " desktop", " application", " music"]:
            if app_key.endswith(suffix):
                corrected_name = app_key[:-len(suffix)].strip()
                break

    logger.info(f"Opening application: '{app_name}' → corrected to '{corrected_name}'")
    
    press_key("win")
    time.sleep(0.6)
    if corrected_name.isascii():
        type_text(corrected_name)
    else:
        try:
            original = pyperclip.paste()
        except Exception:
            original = ""
        pyperclip.copy(corrected_name)
        pyautogui.hotkey("ctrl", "v")
        try:
            pyperclip.copy(original)
        except Exception:
            pass
    time.sleep(0.8)
    press_key("enter")
    time.sleep(2.0)


def screenshot_region(x: int, y: int, width: int, height: int):
    """
    Take a screenshot of a specific region.

    Returns:
        PIL Image object of the region.
    """
    import mss
    import mss.tools
    from PIL import Image

    with mss.mss() as sct:
        monitor = {"top": y, "left": x, "width": width, "height": height}
        raw = sct.grab(monitor)
        return Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")


# ── Execution from step dict ───────────────────────────────────────────────────

def execute_action(action: str, target: str, value: str = "",
                   coords: tuple[int, int] | None = None) -> None:
    """
    Execute a single action step (used by vision.py after coordinate resolution).

    Args:
        action:  Action type string (matches brain.py actions).
        target:  Target description, URL, or key combo.
        value:   Optional extra value (text to type, scroll amount, etc.).
        coords:  (x, y) pixel coordinates from UI-TARS (for click actions).
    """
    logger.info(f"Executing: action={action} target='{target[:60]}' coords={coords}")

    if action == "click" and coords:
        click(coords[0], coords[1])

    elif action == "double_click" and coords:
        double_click(coords[0], coords[1])

    elif action == "right_click" and coords:
        right_click(coords[0], coords[1])

    elif action == "type":
        type_text(value or target)

    elif action == "hotkey":
        keys = [k.strip() for k in target.replace("+", " ").split()]
        hotkey(*keys)

    elif action == "scroll":
        direction = target.lower() if target.lower() in ("up", "down") else "down"
        try:
            clicks = int(value) if value else 3
        except ValueError:
            clicks = 3
        scroll(direction, clicks)

    elif action == "open_folder":
        open_folder(target)

    elif action == "navigate":
        open_url_in_browser(target)

    elif action == "open_app":
        open_application(target)

    elif action == "wait":
        try:
            secs = float(target)
        except ValueError:
            secs = 1.0
        logger.debug(f"Waiting {secs}s...")
        time.sleep(secs)

    else:
        logger.warning(f"Unknown action '{action}' — skipping.")


# ── Module self-test ───────────────────────────────────────────────────────────

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    print("Executor self-test: moving mouse to centre of screen in 2 seconds...")
    time.sleep(2)
    import pyautogui as pag
    w, h = pag.size()
    click(w // 2, h // 2)
    print("Done.")
