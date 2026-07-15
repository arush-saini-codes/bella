"""
bella.py — Bella's Main Entry Point

Phase 1 main loop:
  1. Bella speaks a ready greeting.
  2. Waits for user to hold F9 and speak a command.
  3. Transcribes with Whisper.
  4. Plans the task with Ollama/Mistral.
  5. Executes the plan via UI-TARS + pyautogui.
  6. Speaks the result back.
  7. Loops forever until Ctrl+C.

Prerequisites (must all be running before starting Bella):
  - Ollama with Mistral:  ollama serve  (background service)
  - SearXNG:              docker start searxng
  - UI-TARS Desktop:      open UI-TARS-desktop.exe (select local 7B model)
  - Piper TTS:            D:\\Bella\\piper\\piper.exe  (called as subprocess)
"""

import logging
import sys
import time
from pathlib import Path

# ── Logging setup — write to file + console ────────────────────────────────────
PROJECT_ROOT = Path(__file__).resolve().parent
LOG_FILE = PROJECT_ROOT / "bella.log"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
    handlers=[
        logging.FileHandler(LOG_FILE, encoding="utf-8"),
        logging.StreamHandler(sys.stdout),
    ],
)
logger = logging.getLogger("bella")

# ── Core imports ───────────────────────────────────────────────────────────────
from core.voice      import listen_for_command, preload_model
from core.brain      import plan_task, ollama_available
from core.vision     import execute_with_vision, uitars_available
from core.tts        import speak, piper_available
from core.search     import search_available
from core.normalizer import normalize


# ── Startup health checks ──────────────────────────────────────────────────────

def run_startup_checks() -> None:
    """
    Check that all required services are reachable before starting the main loop.
    Warns but does not abort — Bella will still run with reduced functionality.
    """
    print("\n" + "=" * 55)
    print("  BELLA — Personal AI Assistant  |  Phase 1")
    print("=" * 55)

    checks = [
        ("Piper TTS",      piper_available,   "Install Piper exe and voice model to D:\\Bella\\piper\\"),
        ("Ollama/Mistral", ollama_available,  "Run: ollama serve  and  ollama pull mistral"),
        ("Web Search",     search_available,  "Run: pip install ddgs"),
        ("UI-TARS",        uitars_available,  "Launch UI-TARS Desktop and load the 7B model"),
    ]

    all_ok = True
    for name, check_fn, fix_hint in checks:
        try:
            ok = check_fn()
        except Exception:
            ok = False
        status = "✓ OK" if ok else "✗ NOT FOUND"
        print(f"  {name:<18} {status}")
        if not ok:
            print(f"             Fix: {fix_hint}")
            all_ok = False

    print("=" * 55)

    if not all_ok:
        print("\n  [!] Some services are missing. Bella will run with limited capability.")
        print("      Start missing services and restart Bella for full functionality.\n")
    else:
        print("\n  All systems ready.\n")


# ── Command handler ────────────────────────────────────────────────────────────

def handle_command(command: str) -> str:
    """
    Process one spoken command through the full pipeline.

    Args:
        command: Transcribed text from Whisper.

    Returns:
        Summary string for Bella to speak back.
    """
    # Acknowledge immediately so user knows Bella heard them
    short = command[:40] + ("..." if len(command) > 40 else "")
    speak(f"Got it. Working on: {short}", blocking=False)

    command = normalize(command)
    logger.info(f"Command received: '{command}'")

    from core.skill_router import pre_route_command
    pre_result = pre_route_command(command)
    if pre_result:
        return pre_result

    # ── Plan ──────────────────────────────────────────────────────────────────
    steps = plan_task(command)
    logger.info(f"Plan: {len(steps)} steps")

    if not steps:
        return "I couldn't create a plan for that. Could you rephrase?"

    # ── Handle ask_user as first/only step ────────────────────────────────────
    if steps[0]["action"] == "ask_user":
        question = steps[0]["target"]
        logger.info(f"Bella asks: {question}")
        return question

    # ── Execute ───────────────────────────────────────────────────────────────
    result = execute_with_vision(steps)
    logger.info(f"Task result: {result.steps_succeeded}/{result.steps_total} steps succeeded")

    return result.summary


# ── Main loop ──────────────────────────────────────────────────────────────────

def main() -> None:
    """Bella's main event loop."""

    # Startup checks
    run_startup_checks()

    # Eagerly load Whisper model so first command isn't slow
    print("[bella] Loading Whisper model on CPU (GPU reserved for UI-TARS)...")
    preload_model()

    # Ready greeting
    speak("Bella is ready. Hold F9 and speak your command.")
    print("\n[bella] Ready. Hold F9 to speak.\n")

    while True:
        try:
            # ── Listen ────────────────────────────────────────────────────────
            command = listen_for_command(hotkey="f9")

            if not command or not command.strip():
                logger.debug("Empty command — skipping.")
                continue

            # ── Process ───────────────────────────────────────────────────────
            try:
                summary = handle_command(command)
            except Exception as cmd_err:
                logger.error(f"Command execution failed: {cmd_err}", exc_info=True)
                summary = "Something went wrong with that command. I'm ready for your next command."

            # ── Respond ───────────────────────────────────────────────────────
            try:
                speak(summary)
            except Exception as tts_err:
                logger.error(f"TTS failed to speak summary: {tts_err}", exc_info=True)
                print(f"[Bella] {summary}")
                try:
                    speak("I'm still listening.")
                except Exception:
                    pass  # If even TTS recovery fails, don't crash the loop
            print(f"\n[bella] {summary}\n")

            # STATE RESET (always runs)
            import pyautogui
            try:
                pyautogui.press('escape')
                time.sleep(0.3)
                pyautogui.press('escape')
                time.sleep(0.3)
                pyautogui.hotkey('win', 'd')
                time.sleep(0.5)
                pyautogui.hotkey('win', 'd')
                time.sleep(0.3)
            except:
                pass

            print("[bella] Ready. Hold F9 to speak.\n")

        except KeyboardInterrupt:
            print("\n\n[bella] Shutting down. Goodbye!")
            speak("Goodbye!", blocking=True)
            sys.exit(0)

        except Exception as e:
            logger.error(f"Unhandled error in main loop: {e}", exc_info=True)
            error_msg = "Something went wrong. Please check the log file."
            speak(error_msg)
            print(f"[bella] ERROR: {e}")
            time.sleep(1)   # brief pause before resuming loop


# ── Entry point ────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    main()
