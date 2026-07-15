"""
core/skill_router.py — Bella Skill Router

Routes brain action steps to the appropriate skill module before falling
back to UI-TARS vision.  This keeps 90%+ of actions instant (keyboard
shortcuts / direct automation) and only invokes the heavy vision model
when no skill covers the situation.

Routing order:
  1. Direct executor actions (type, hotkey, scroll, wait, navigate, open_app)
  2. Skill modules (youtube, browser, spotify) — keyboard shortcuts for known targets
  3. AI Brain shortcut query — ask LLM for a shortcut
  4. UI-TARS vision — screenshot + coordinate resolution (last resort)
"""

import logging
import time
from typing import Any

from core import executor

logger = logging.getLogger(__name__)


def pre_route_command(command: str) -> str | None:
    """Layer 1 catch before sending to brain."""
    command_lower = command.lower()
    
    if "spotify" in command_lower:
        if any(word in command_lower for word in ["play", "pause", "next", "skip", "previous", "resume", "stop"]):
            from skills.spotify import play_pause, next_track, previous_track
            if "next" in command_lower or "skip" in command_lower:
                next_track()
                return "Skipped to next track on Spotify."
            elif "previous" in command_lower:
                previous_track()
                return "Playing previous track on Spotify."
            else:
                play_pause()
                return "Toggled playback on Spotify."
        else:
            from core.executor import open_application
            open_application("spotify")
            return "Opened Spotify."
    
    return None

# ── Skill shortcut tables ─────────────────────────────────────────────────────
# Each table maps target keywords → (method, args) where method is a callable.
# Checked in order; first match wins.

def _youtube_shortcuts(target_lower: str) -> bool:
    """Handle YouTube-specific keyboard shortcuts. Returns True if handled."""
    if "search bar" in target_lower:
        logger.info("Skill[YouTube]: Pressing '/' for search bar.")
        executor.press_key("/")
        return True
    if "play button" in target_lower or "pause" in target_lower:
        logger.info("Skill[YouTube]: Pressing 'k' for play/pause.")
        executor.press_key("k")
        return True
    if "full screen" in target_lower:
        logger.info("Skill[YouTube]: Pressing 'f' for full screen.")
        executor.press_key("f")
        return True
    if "mute" in target_lower:
        logger.info("Skill[YouTube]: Pressing 'm' for mute.")
        executor.press_key("m")
        return True
    if "next" in target_lower:
        logger.info("Skill[YouTube]: Pressing 'shift+n' for next video.")
        executor.hotkey("shift", "n")
        return True
    if "search result" in target_lower or "first result" in target_lower:
        logger.info("Skill[YouTube]: Tab x3 -> Enter for first search result.")
        time.sleep(2.0)
        for _ in range(3):
            executor.press_key("tab")
            time.sleep(0.2)
        executor.press_key("enter")
        return True
    return False


def _spotify_shortcuts(target_lower: str) -> bool:
    """Handle Spotify-specific keyboard shortcuts. Returns True if handled."""
    if "play button" in target_lower or "pause" in target_lower:
        logger.info("Skill[Spotify]: Pressing 'space' for play/pause.")
        executor.press_key("space")
        return True
    if "next" in target_lower:
        logger.info("Skill[Spotify]: Pressing Ctrl+Right for next track.")
        executor.hotkey("ctrl", "right")
        return True
    if "previous" in target_lower:
        logger.info("Skill[Spotify]: Pressing Ctrl+Left for previous track.")
        executor.hotkey("ctrl", "left")
        return True
    if "mute" in target_lower:
        logger.info("Skill[Spotify]: Pressing Ctrl+Shift+Down for mute.")
        executor.hotkey("ctrl", "shift", "down")
        return True
    if "search bar" in target_lower:
        logger.info("Skill[Spotify]: Pressing Ctrl+K for search.")
        executor.hotkey("ctrl", "k")
        return True
    if "volume up" in target_lower:
        logger.info("Skill[Spotify]: Pressing Ctrl+Up for volume up.")
        executor.hotkey("ctrl", "up")
        return True
    if "volume down" in target_lower:
        logger.info("Skill[Spotify]: Pressing Ctrl+Down for volume down.")
        executor.hotkey("ctrl", "down")
        return True
    return False


def _browser_shortcuts(target_lower: str) -> bool:
    """Handle general browser keyboard shortcuts. Returns True if handled."""
    if "address bar" in target_lower or "url bar" in target_lower:
        logger.info("Skill[Browser]: Pressing Ctrl+L for address bar.")
        executor.hotkey("ctrl", "l")
        return True
    if "new tab" in target_lower:
        logger.info("Skill[Browser]: Pressing Ctrl+T for new tab.")
        executor.hotkey("ctrl", "t")
        return True
    if "close tab" in target_lower:
        logger.info("Skill[Browser]: Pressing Ctrl+W to close tab.")
        executor.hotkey("ctrl", "w")
        return True
    if "refresh" in target_lower or "reload" in target_lower:
        logger.info("Skill[Browser]: Pressing F5 for refresh.")
        executor.press_key("f5")
        return True
    if "back" in target_lower and "go" in target_lower:
        logger.info("Skill[Browser]: Pressing Alt+Left to go back.")
        executor.hotkey("alt", "left")
        return True
    if "forward" in target_lower and "go" in target_lower:
        logger.info("Skill[Browser]: Pressing Alt+Right to go forward.")
        executor.hotkey("alt", "right")
        return True
    return False


def _whatsapp_shortcuts(target_lower: str) -> bool:
    """Handle WhatsApp Desktop keyboard shortcuts. Returns True if handled."""
    if "search" in target_lower and ("bar" in target_lower or "icon" in target_lower):
        logger.info("Skill[WhatsApp]: Pressing Ctrl+F for search.")
        executor.hotkey("ctrl", "f")
        return True
    if "contact" in target_lower or "chat" in target_lower or "result" in target_lower:
        logger.info("Skill[WhatsApp]: Pressing Enter to select top contact/chat.")
        executor.press_key("enter")
        time.sleep(1.0)
        return True
    if "message" in target_lower and ("input" in target_lower or "field" in target_lower or "box" in target_lower):
        # Message field is auto-focused after opening a chat — no click needed
        logger.info("Skill[WhatsApp]: Message field auto-focused, no click needed.")
        return True
    if "new chat" in target_lower:
        logger.info("Skill[WhatsApp]: Pressing Ctrl+N for new chat.")
        executor.hotkey("ctrl", "n")
        return True
    return False


def _gmail_shortcuts(target_lower: str) -> bool:
    """Handle Gmail keyboard shortcuts. Returns True if handled."""
    if "search" in target_lower and "mail" in target_lower:
        logger.info("Skill[Gmail]: Pressing '/' for search.")
        executor.press_key("/")
        return True
    if "inbox" in target_lower:
        logger.info("Skill[Gmail]: Pressing 'g' then 'i' for inbox.")
        executor.press_key("g")
        time.sleep(0.2)
        executor.press_key("i")
        return True
    if "reply" in target_lower:
        logger.info("Skill[Gmail]: Pressing 'r' for reply.")
        executor.press_key("r")
        time.sleep(1.0)
        return True
    return False


def _chatgpt_shortcuts(target_lower: str) -> bool:
    """Handle ChatGPT keyboard shortcuts. Returns True if handled."""
    if "prompt" in target_lower or "input" in target_lower or "message" in target_lower:
        # ChatGPT auto-focuses the prompt field — no click needed
        logger.info("Skill[ChatGPT]: Prompt field auto-focused, no click needed.")
        return True
    if "copy" in target_lower and ("response" in target_lower or "answer" in target_lower):
        # Use Ctrl+Shift+; to copy last response (ChatGPT shortcut)
        logger.info("Skill[ChatGPT]: Using Ctrl+Shift+; to copy last response.")
        executor.hotkey("ctrl", "shift", ";")
        return True
    if "new chat" in target_lower:
        logger.info("Skill[ChatGPT]: Using Ctrl+Shift+O for new chat.")
        executor.hotkey("ctrl", "shift", "o")
        return True
    return False


# ── Main routing function ──────────────────────────────────────────────────────

def fix_hotkey(target: str) -> str:
    """Fix hallucinated hotkeys from the brain for specific apps."""
    target_lower = target.lower()
    app_lower = executor.LAST_APP.lower()
    
    if "spotify" in app_lower:
        if "ctrl+d" in target_lower or "next" in target_lower:
            logger.info(f"Skill Router: intercepting Spotify hotkey '{target}', converting to 'ctrl+right'")
            return "ctrl+right"
        if "ctrl+a" in target_lower or "prev" in target_lower:
            logger.info(f"Skill Router: intercepting Spotify hotkey '{target}', converting to 'ctrl+left'")
            return "ctrl+left"
    return target


def try_skill_shortcut(target: str) -> bool:
    """
    Attempt to handle a click target using skill-based keyboard shortcuts.

    Routing priority:
      1. General browser shortcuts (work on any URL)
      2. Site-specific shortcuts (YouTube, Gmail, ChatGPT)
      3. App-specific shortcuts (Spotify, WhatsApp)
      4. AI Brain shortcut query (asks LLM for unknown targets)

    Returns True if a shortcut was executed, False if vision fallback is needed.
    """
    target_lower = target.lower()
    url_lower = executor.LAST_URL.lower()
    app_lower = executor.LAST_APP.lower()

    # ── Layer 1: Instant skill lookup (zero latency) ──────────────────────────

    # General browser shortcuts (always checked first)
    if _browser_shortcuts(target_lower):
        return True

    # YouTube skill
    if "youtube.com" in url_lower:
        if _youtube_shortcuts(target_lower):
            return True

    # Gmail skill
    if "mail.google" in url_lower or "gmail" in url_lower:
        if _gmail_shortcuts(target_lower):
            return True

    # ChatGPT skill
    if "chat.openai" in url_lower or "chatgpt" in url_lower:
        if _chatgpt_shortcuts(target_lower):
            return True

    # Spotify skill
    if "spotify" in app_lower:
        if _spotify_shortcuts(target_lower):
            return True

    # WhatsApp skill
    if "whatsapp" in app_lower:
        if _whatsapp_shortcuts(target_lower):
            return True

    # ── Layer 2: Brain shortcut query (LLM call, ~2-5s) ──────────────────────
    try:
        from core.brain import get_smart_shortcut

        context = url_lower or app_lower or "desktop"
        logger.info(f"Skill router Layer 2: Asking Brain for shortcut for '{target}' on {context}")
        response = get_smart_shortcut(context, target)

        method = response.get("method", "vision").lower()
        if method == "vision":
            return False

        keys = response.get("keys", [])
        reason = response.get("reason", "")
        logger.info(f"Brain suggested {method} with keys {keys}. Reason: {reason}")

        if method == "hotkey":
            if isinstance(keys, list):
                executor.hotkey(*keys)
            else:
                executor.hotkey(keys)
            return True

        elif method == "press":
            if isinstance(keys, list) and len(keys) > 0:
                executor.press_key(keys[0])
            elif isinstance(keys, str):
                executor.press_key(keys)
            return True

    except Exception as e:
        logger.error(f"Skill router Layer 2 error: {e}")

    # ── Layer 3: Fall through to UI-TARS vision (handled by caller) ───────────
    return False


# ── Action-level routing (send_email, open_folder, youtube_search_and_play, find_file) ──

def route_action_step(step: dict) -> bool:
    """
    Route a full action step to the appropriate skill module.
    Called from vision.py's execute_with_vision before vision fallback.

    Returns True if the step was handled, False if it should continue
    to the default execution path.
    """
    action = step.get("action", "").lower()
    target = step.get("target", "")
    value  = step.get("value", "")

    if action == "send_email":
        return _handle_send_email(target, value)

    if action == "open_folder":
        return _handle_open_folder(target)

    if action == "youtube_search_and_play":
        return _handle_youtube_search_and_play(target)

    if action == "find_file":
        return _handle_find_file(target, value)

    if action == "query_knowledge":
        return _handle_query_knowledge(target)

    if action == "ai_ask":
        return _handle_ai_ask(target, value)

    if action == "ai_generate":
        return _handle_ai_generate(target, value)

    return False


def _handle_send_email(target: str, value: str) -> bool:
    """Parse send_email step and delegate to gmail skill."""
    from core.tts import speak
    import re

    try:
        # Parse subject and body from value (format: "subject|||body")
        if "|||" in value:
            parts = value.split("|||", 1)
            subject = parts[0].strip()
            body = parts[1].strip()
        else:
            subject = "No Subject"
            body = value.strip()

        recipient = target.strip()

        # Fallback for extracting email address if target is not a clean email
        if "@" in recipient and " " in recipient:
            match = re.search(r'[\w\.-]+@[\w\.-]+\.\w+', recipient)
            if match:
                recipient = match.group(0)
                logger.info(f"Skill router: extracted email address '{recipient}' from target")

        if not recipient or not body:
            speak("I need an email address and a message to send an email.")
            return True

        logger.info(f"Skill router: routing send_email to gmail skill — to={recipient}")

        # Delegate to gmail skill (which uses compose URL — no separate navigation needed)
        from skills.gmail import send_gmail
        send_gmail(recipient, subject, body)
        return True

    except Exception as e:
        logger.error(f"Skill router: send_email failed: {e}", exc_info=True)
        try:
            speak("I had trouble sending the email. Please check if Gmail is open and try again.")
        except Exception:
            pass
        return True  # Still return True — we handled it, just with an error


def _handle_open_folder(target: str) -> bool:
    """Parse open_folder step and delegate to executor."""
    logger.info(f"Skill router: routing open_folder — target={target}")
    try:
        executor.open_folder(target)
        return True
    except Exception as e:
        logger.error(f"Skill router: open_folder failed: {e}", exc_info=True)
        return True


def _handle_youtube_search_and_play(target: str) -> bool:
    """Search YouTube for query and play the first result."""
    from core.tts import speak

    query = target.strip()
    if not query:
        speak("What should I search for on YouTube?")
        return True

    try:
        logger.info(f"Skill router: routing youtube_search_and_play — query='{query}'")
        from skills.youtube import search_and_play_first
        search_and_play_first(query)
        speak(f"Playing {query} on YouTube.")
        return True
    except Exception as e:
        logger.error(f"Skill router: youtube_search_and_play failed: {e}", exc_info=True)
        try:
            speak("I had trouble playing the video on YouTube.")
        except Exception:
            pass
        return True


def _handle_find_file(target: str, value: str) -> bool:
    """Find files matching a search term in a given folder."""
    from core.tts import speak
    import os
    from pathlib import Path

    folder_name = target.strip().lower() if target.strip() else "downloads"
    query = value.strip()

    if not query:
        speak("What file should I search for?")
        return True

    try:
        logger.info(f"Skill router: routing find_file — folder='{folder_name}', query='{query}'")

        # Resolve folder to path using executor's COMMON_FOLDERS
        folder_path = executor.COMMON_FOLDERS.get(folder_name)
        if not folder_path:
            # Try stripping prefixes
            for prefix in ["my ", "the "]:
                if folder_name.startswith(prefix):
                    folder_path = executor.COMMON_FOLDERS.get(folder_name[len(prefix):])
                    if folder_path:
                        break

        if not folder_path:
            folder_path = os.path.join(os.path.expanduser("~"), "Downloads")  # default

        # Use the existing fuzzy search from skills/files.py
        from skills.files import find_files

        search_path = Path(folder_path)
        results = find_files(query, search_dirs=[search_path])

        if results:
            if len(results) == 1:
                os.startfile(str(results[0]))
                speak(f"Found and opened {results[0].name}")
            else:
                file_names = [f.name for f in results[:5]]
                speak(f"Found {len(results)} files matching {query}: {', '.join(file_names)}")
                # Open the folder with the first result selected
                import subprocess
                subprocess.Popen(f'explorer /select,"{results[0]}"')
        else:
            speak(f"I couldn't find any file matching {query} in {folder_name}.")

        return True

    except Exception as e:
        logger.error(f"Skill router: find_file failed: {e}", exc_info=True)
        try:
            speak(f"I had trouble searching for {query}.")
        except Exception:
            pass
        return True

def _handle_query_knowledge(target: str) -> bool:
    """Search the local database for file knowledge and summarize."""
    from core.tts import speak
    from core.knowledge import search_knowledge
    
    query = target.strip()
    if not query:
        speak("What file information should I search for?")
        return True
        
    try:
        logger.info(f"Skill router: routing query_knowledge — query='{query}'")
        results = search_knowledge(query)
        
        if not results:
            speak(f"I couldn't find any documents matching {query} in my knowledge base.")
            return True
            
        # If found, format the response
        if len(results) == 1:
            res = results[0]
            speak(f"I found one matching file named {res['filename']}. Here is the summary: {res['summary']}")
        else:
            file_names = [r['filename'] for r in results]
            names_str = ", ".join(file_names)
            speak(f"I found {len(results)} matching files: {names_str}. The most recent is {file_names[0]} with summary: {results[0]['summary']}")
            
        return True
        
    except Exception as e:
        logger.error(f"Skill router: query_knowledge failed: {e}", exc_info=True)
        speak("I had trouble searching the knowledge base.")
        return True


def _handle_ai_ask(target: str, value: str) -> bool:
    """Route ai_ask to the appropriate AI platform skill."""
    from core.tts import speak

    platform = target.strip().lower()
    prompt = value.strip()

    if not prompt:
        speak("What should I ask?")
        return True

    if platform == "chatgpt":
        from skills.chatgpt import ask_chatgpt
        ask_chatgpt(prompt, output_mode="speak")
        return True

    # Future: elif platform == "claude": ...
    # Future: elif platform == "gemini": ...

    # Default to ChatGPT for now
    logger.info(f"ai_ask: unknown platform '{platform}', defaulting to ChatGPT")
    from skills.chatgpt import ask_chatgpt
    ask_chatgpt(prompt, output_mode="speak")
    return True


def _handle_ai_generate(target: str, value: str) -> bool:
    """Route ai_generate to the appropriate AI platform for content generation."""
    from core.tts import speak

    platform = target.strip().lower()
    prompt = value.strip()

    if not prompt:
        speak("What should I generate?")
        return True

    if platform == "chatgpt":
        from skills.chatgpt import ask_chatgpt
        response = ask_chatgpt(prompt, output_mode="file")
        if response:
            speak("Content generated and saved.")
        return True

    # Default to ChatGPT
    from skills.chatgpt import ask_chatgpt
    ask_chatgpt(prompt, output_mode="file")
    return True
