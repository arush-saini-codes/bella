"""
core/vision.py — Bella Screen Vision via UI-TARS (Ollama)

Screenshot → Ollama (UI-TARS 7B) → coordinate output → executor.

This module:
  1. Takes a full-screen screenshot with mss.
  2. Encodes the image as base64.
  3. Sends (screenshot + current action step) to Ollama's /api/chat endpoint.
  4. Parses the returned response to extract {x, y, action, text}.
  5. Calls core/executor.py to perform the physical action.
  6. Repeats until all steps are completed or an error occurs.
"""

import base64
import io
import json
import logging
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import mss
import requests
from PIL import Image

from core import executor
from core import skill_router

logger = logging.getLogger(__name__)

# ── Ollama API config ──────────────────────────────────────────────────────────
OLLAMA_BASE_URL    = "http://localhost:11434"
OLLAMA_CHAT_URL    = f"{OLLAMA_BASE_URL}/api/chat"
# Run scripts/setup_uitars.ps1 once to create this optimized Q4_K_M model.
# Fallback: hf.co/bartowski/UI-TARS-7B-DPO-GGUF:Q4_K_M (no GPU param tuning)
OLLAMA_MODEL       = "bella-vision"
VISION_TIMEOUT     = 120   # seconds
MAX_VISION_RETRIES = 2     # fail fast — 2 attempts max
MAX_STEPS          = 15    # maximum number of steps before aborting
STEP_DELAY         = 0.5   # seconds between action steps

# Screenshot settings — smaller image = fewer vision tokens = much faster inference
SCREENSHOT_QUALITY  = 65   # JPEG quality
SCREENSHOT_MAX_W    = 960  # resize width cap
SCREENSHOT_MAX_H    = 540  # resize height cap


# ── Result model ──────────────────────────────────────────────────────────────

@dataclass
class StepResult:
    """Result of executing one action step through vision."""
    step_index:  int
    action:      str
    target:      str
    success:     bool
    coords:      tuple[int, int] | None = None
    error:       str | None = None


@dataclass
class TaskResult:
    """Aggregate result of running a full task through vision."""
    steps_total:     int
    steps_succeeded: int
    steps_failed:    int
    step_results:    list[StepResult] = field(default_factory=list)
    summary:         str = ""

    @property
    def success(self) -> bool:
        return self.steps_failed == 0


# ── Main entry point ───────────────────────────────────────────────────────────

def execute_with_vision(steps: list[dict[str, Any]]) -> TaskResult:
    """
    Execute a list of action steps using UI-TARS via Ollama for coordinate resolution.

    For each step:
      - If vision is needed (click/etc.), take screenshot and query Ollama.
      - For type/hotkey/scroll/wait steps, call executor directly.
      - For write_notepad steps, delegate to skills/notepad.py.
      - For ask_user steps, surface the question and stop.
    """
    results: list[StepResult] = []
    succeeded = 0
    failed    = 0

    for i, step in enumerate(steps):
        if i >= MAX_STEPS:
            logger.warning(f"Max steps ({MAX_STEPS}) reached. Aborting task.")
            break

        action = step.get("action", "").lower()
        target = step.get("target", "")
        value  = step.get("value",  "")

        logger.info(f"Step {i+1}/{len(steps)}: {action} — '{target[:60]}'")

        # ── Steps that don't need vision ──────────────────────────────────────

        if action == "ask_user":
            sr = StepResult(i, action, target, success=True)
            results.append(sr)
            logger.info(f"Asking user: {target}")
            break

        if action in ("type", "hotkey", "scroll", "wait"):
            try:
                if action == "hotkey":
                    target = skill_router.fix_hotkey(target)
                executor.execute_action(action, target, value)
                results.append(StepResult(i, action, target, success=True))
                succeeded += 1
                
                # Check if we just pressed enter after typing (e.g. submitting a search)
                if action == "hotkey" and "enter" in target.lower():
                    if i > 0 and steps[i-1].get("action", "").lower() == "type":
                        logger.info("Enter pressed after type action. Waiting 2 seconds for search results to load...")
                        time.sleep(2)
            except Exception as e:
                logger.error(f"Step {i+1} executor error: {e}")
                results.append(StepResult(i, action, target, success=False, error=str(e)))
                failed += 1
            continue

        # ── Skill router intercept for custom actions ─────────────────────────
        if action in ("send_email", "open_folder", "youtube_search_and_play", "find_file"):
            try:
                handled = skill_router.route_action_step(step)
                if handled:
                    results.append(StepResult(i, action, target, success=True))
                    succeeded += 1
                else:
                    results.append(StepResult(i, action, target, success=False, error="Skill router could not handle action"))
                    failed += 1
            except Exception as e:
                logger.error(f"Step {i+1} skill router error: {e}", exc_info=True)
                results.append(StepResult(i, action, target, success=False, error=str(e)))
                failed += 1
            continue

        if action in ("navigate", "open_app"):
            try:
                executor.execute_action(action, target, value)
                results.append(StepResult(i, action, target, success=True))
                succeeded += 1
                if action == "navigate":
                    logger.info("Waiting 5 seconds for page to load after navigation...")
                    time.sleep(5)
                elif action == "open_app" and "spotify" in target.lower():
                    logger.info("Waiting 3 seconds for Spotify to fully load...")
                    time.sleep(3)
            except Exception as e:
                logger.error(f"Step {i+1} executor error: {e}")
                results.append(StepResult(i, action, target, success=False, error=str(e)))
                failed += 1
            continue

        if action == "write_notepad":
            try:
                from skills.notepad import write_to_notepad
                label = value if value else "INFO"
                write_to_notepad(target, label=label)
                results.append(StepResult(i, action, target, success=True))
                succeeded += 1
            except Exception as e:
                logger.error(f"Notepad write error: {e}")
                results.append(StepResult(i, action, target, success=False, error=str(e)))
                failed += 1
            continue

        if action == "whatsapp_send":
            try:
                from skills.whatsapp import send_whatsapp_message
                parts = target.split("|")
                contact = parts[0].replace("contact=", "").strip()
                message = parts[1].replace("message=", "").strip() if len(parts) > 1 else ""
                send_whatsapp_message(contact, message)
                results.append(StepResult(i, action, target, success=True))
                succeeded += 1
            except Exception as e:
                logger.error(f"WhatsApp send error: {e}")
                results.append(StepResult(i, action, target, success=False, error=str(e)))
                failed += 1
            continue

        if action == "gmail_send":
            try:
                from skills.gmail import send_gmail
                parts = target.split("|")
                to_addr = parts[0].replace("to=", "").strip() if len(parts) > 0 else ""
                subject = parts[1].replace("subject=", "").strip() if len(parts) > 1 else ""
                body = parts[2].replace("body=", "").strip() if len(parts) > 2 else ""
                send_gmail(to_addr, subject, body)
                results.append(StepResult(i, action, target, success=True))
                succeeded += 1
            except Exception as e:
                logger.error(f"Gmail send error: {e}")
                results.append(StepResult(i, action, target, success=False, error=str(e)))
                failed += 1
            continue

        # ── Steps requiring vision (click, double_click, right_click) ─────────

        if "click" in action:
            if skill_router.try_skill_shortcut(target):
                results.append(StepResult(i, action, target, success=True))
                succeeded += 1
                time.sleep(STEP_DELAY)
                continue

        sr = _execute_vision_step(i, action, target, value)
        if sr is None:
            failed += 1
            logger.error(f"Step {i+1} failed after 3 attempts — skipping step.")
            continue
            
        results.append(sr)
        if sr.success:
            succeeded += 1
        else:
            failed += 1
            logger.warning(f"Step {i+1} failed — continuing with next step.")

        time.sleep(STEP_DELAY)

    total   = succeeded + failed
    summary = _build_summary(results, succeeded, failed)
    logger.info(f"Task complete: {succeeded}/{total} steps succeeded.")

    return TaskResult(
        steps_total=total,
        steps_succeeded=succeeded,
        steps_failed=failed,
        step_results=results,
        summary=summary,
    )


def _execute_vision_step(
    idx: int, action: str, target: str, value: str
) -> StepResult:
    """Take a screenshot, ask Ollama UI-TARS for coordinates, execute the action."""

    if "click" in action:
        logger.info("Waiting 3 seconds for page rendering before vision capture...")
        time.sleep(3)

    for attempt in range(1, MAX_VISION_RETRIES + 1):
        logger.debug(f"Vision step attempt {attempt}/{MAX_VISION_RETRIES}")

        # 1. Screenshot
        screenshot_b64 = _take_screenshot_b64()

        # 2. Ask Ollama
        coords, uitars_action, text_to_type = _query_ollama_uitars(screenshot_b64, action, target)

        if coords is None:
            if attempt < MAX_VISION_RETRIES:
                logger.warning(f"Ollama UI-TARS returned no coords — retry {attempt}")
                time.sleep(1.0)
                continue
            else:
                logger.error("UI-TARS failed to return coordinates after 3 retries. Skipping step.")
                return None

        # 3. Execute
        try:
            resolved_action = uitars_action or action
            val = text_to_type if text_to_type else value
            executor.execute_action(resolved_action, target, val, coords=coords)
            return StepResult(idx, action, target, success=True, coords=coords)
        except Exception as e:
            logger.error(f"Executor error on step {idx}: {e}")
            return StepResult(idx, action, target, success=False, error=str(e))

    logger.error("Max retries exceeded for vision step. Skipping step.")
    return None


# ── Screenshot ─────────────────────────────────────────────────────────────────

def _take_screenshot_b64() -> str:
    """
    Capture the primary monitor screenshot, downscale it, and return as base64 JPEG.
    Smaller image = fewer vision tokens = significantly faster UI-TARS inference.
    """
    with mss.mss() as sct:
        monitor = sct.monitors[1]
        raw = sct.grab(monitor)

    img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")

    # Downscale to cap — preserves aspect ratio
    img.thumbnail((SCREENSHOT_MAX_W, SCREENSHOT_MAX_H), Image.LANCZOS)

    buffer = io.BytesIO()
    img.save(buffer, format="JPEG", quality=SCREENSHOT_QUALITY)
    buffer.seek(0)
    return base64.b64encode(buffer.read()).decode("utf-8")


# ── Ollama UI-TARS API ─────────────────────────────────────────────────────────

def _query_ollama_uitars(
    screenshot_b64: str,
    action: str,
    target: str,
) -> tuple[tuple[int, int] | None, str | None, str | None]:
    """
    Send a screenshot + instruction to Ollama UI-TARS and parse the response.

    Returns:
        (coords, action_type, text_to_type) where coords is (x, y) or None.
    """
    instruction = (
        f"Instruction: {action} {target}\n"
        f"Please output a JSON object containing the keys: 'x', 'y', 'action', and 'text'. "
        f"For example: {{\"x\": 100, \"y\": 200, \"action\": \"{action}\", \"text\": \"\"}}"
    )

    payload = {
        "model": OLLAMA_MODEL,
        "messages": [
            {
                "role": "user",
                "content": instruction,
                "images": [screenshot_b64]
            }
        ],
        "stream": False,
        "options": {
            "temperature": 0.1
        }
    }

    try:
        resp = requests.post(
            OLLAMA_CHAT_URL,
            json=payload,
            timeout=VISION_TIMEOUT,
        )
        resp.raise_for_status()
        data = resp.json()
        
        reply_content = data.get("message", {}).get("content", "")
        logger.debug(f"UI-TARS raw response: {reply_content}")

        return _parse_uitars_response(reply_content, default_action=action)

    except requests.exceptions.ConnectionError:
        logger.error(f"Cannot connect to Ollama at {OLLAMA_BASE_URL}. Is Ollama running?")
        return None, None, None
    except requests.exceptions.Timeout:
        logger.error("Ollama vision request timed out.")
        try:
            from core.tts import speak
            speak("Vision is taking too long. Trying an alternative approach.")
        except Exception:
            pass
        return None, None, None
    except requests.HTTPError as e:
        logger.error(f"Ollama API HTTP error: {e}")
        return None, None, None
    except Exception as e:
        logger.error(f"Ollama API error: {e}")
        return None, None, None


def _parse_uitars_response(text: str, default_action: str) -> tuple[tuple[int, int] | None, str | None, str | None]:
    """
    Extract {x, y, action, text} from the model's text response.
    Supports JSON blocks and fallback regex parsing.
    Coordinates returned by UI-TARS are on a 0–1000 scale and are converted
    to actual screen pixels using pyautogui.size().
    """
    import pyautogui
    screen_width, screen_height = pyautogui.size()

    # 1. Try JSON parsing
    try:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1:
            json_str = text[start:end+1]
            data = json.loads(json_str)
            if "x" in data and "y" in data:
                x_uitars = float(data["x"])
                y_uitars = float(data["y"])
                
                # Scale from 0-1000 to screen size
                x_scaled = int((x_uitars / 1000.0) * screen_width)
                y_scaled = int((y_uitars / 1000.0) * screen_height)
                
                logger.info(f"Scaled coordinates from UI-TARS JSON: ({x_uitars}, {y_uitars}) -> ({x_scaled}, {y_scaled}) based on screen size {screen_width}x{screen_height}")
                return (x_scaled, y_scaled), data.get("action", default_action), data.get("text", "")
    except (json.JSONDecodeError, ValueError, TypeError) as e:
        logger.debug(f"JSON parsing/scaling failed in _parse_uitars_response: {e}")

    # 2. Fallback: look for coordinates in text like (123, 456) or [123, 456]
    match = re.search(r'[\(\[]\s*(\d+)\s*,\s*(\d+)\s*[\)\]]', text)
    if match:
        try:
            x_uitars = float(match.group(1))
            y_uitars = float(match.group(2))
            
            # Scale from 0-1000 to screen size
            x_scaled = int((x_uitars / 1000.0) * screen_width)
            y_scaled = int((y_uitars / 1000.0) * screen_height)
            
            # Try to guess action from text
            action = default_action
            text_lower = text.lower()
            if "double" in text_lower and "click" in text_lower:
                action = "double_click"
            elif "right" in text_lower and "click" in text_lower:
                action = "right_click"
            elif "click" in text_lower:
                action = "click"
                
            logger.info(f"Scaled coordinates from UI-TARS fallback: ({x_uitars}, {y_uitars}) -> ({x_scaled}, {y_scaled}) based on screen size {screen_width}x{screen_height}")
            return (x_scaled, y_scaled), action, ""
        except (ValueError, TypeError) as e:
            logger.debug(f"Fallback scaling failed in _parse_uitars_response: {e}")

    return None, None, None


# ── Health check ──────────────────────────────────────────────────────────────

def uitars_available() -> bool:
    """Return True if the UI-TARS vision model is present in Ollama."""
    global OLLAMA_MODEL
    try:
        resp = requests.get(f"{OLLAMA_BASE_URL}/api/tags", timeout=3)
        if resp.status_code == 200:
            models = resp.json().get("models", [])
            names = [m.get("name", m.get("model", "")) for m in models]
            # Prefer the optimized bella-vision model
            if any("bella-vision" in n for n in names):
                OLLAMA_MODEL = "bella-vision"
                return True
            # Fall back to any UI-TARS variant
            uitars_names = [n for n in names if "ui-tars" in n.lower() or "UI-TARS" in n]
            if uitars_names:
                OLLAMA_MODEL = uitars_names[0]
                logger.warning(
                    f"'bella-vision' not found. Using '{OLLAMA_MODEL}'. "
                    "Run scripts/setup_uitars.ps1 for better performance."
                )
                return True
        return False
    except Exception:
        return False


# ── Summary builder ────────────────────────────────────────────────────────────

def _build_summary(results: list[StepResult], succeeded: int, failed: int) -> str:
    """Generate a human-readable summary for TTS."""
    total = succeeded + failed
    if failed == 0:
        return f"Done! Completed all {total} steps successfully."
    elif succeeded == 0:
        return "Sorry, I was unable to complete any steps. Please check the logs."
    else:
        return (
            f"Completed {succeeded} out of {total} steps. "
            f"{failed} step{'s' if failed > 1 else ''} failed — check Notepad for details."
        )


# ── Module self-test ───────────────────────────────────────────────────────────

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    print(f"UI-TARS model available in Ollama: {uitars_available()}")
    if uitars_available():
        b64 = _take_screenshot_b64()
        print(f"Screenshot captured: {len(b64)} base64 chars")
        print("Testing Ollama API call with dummy action...")
        coords, act, txt = _query_ollama_uitars(b64, "click", "the start button")
        print(f"Response: coords={coords}, action={act}, text={txt}")
    else:
        print(f"Model {OLLAMA_MODEL} not found. Run: ollama pull {OLLAMA_MODEL}")
