# Bella Phase 2.1 — AI Platform Control (ChatGPT Desktop First)
### *Teaching Bella to use AI tools autonomously*

**Hardware:** i7 14th Gen HX | RTX 4060 | Windows 11 (Dev Laptop)  
**Version:** 2.1 — First AI Platform Integration  
**Depends on:** Phase 1 stable (voice, brain, skill router, WhatsApp, Gmail, Spotify, File Explorer all working)  
**Development tool:** Antigravity IDE (Google coding agent, uses Claude models, separate token pool from Claude subscription)

---

## 1. Scope of Phase 2.1

Phase 2.1 is NOT the full Phase 2. It is the smallest working vertical slice: Bella can send a prompt to ChatGPT desktop app, capture the response, and do something useful with it.

Once this works end-to-end, we extend to Claude browser, Gemini, account rotation, and the full autonomous agent loop. But none of that matters until the foundation works.

**What Phase 2.1 delivers:**
- Bella can open ChatGPT desktop and send any prompt
- Bella knows when ChatGPT is done responding (clipboard polling)
- Bella can extract only the new response (not the full conversation history)
- Bella can speak the response, save it to a file, or send it via WhatsApp
- The brain knows when to route tasks to ChatGPT vs existing Phase 1 skills

**What Phase 2.1 does NOT include:**
- Claude browser integration (Phase 2.2)
- Account rotation (Phase 2.3)
- Auto-test loop for generated code (Phase 2.4)
- Gemini browser integration (Phase 2.5)
- Multi-platform cascade / fallback (Phase 2.6)

---

## 2. Current codebase state

### Files that exist and work (Phase 1):
```
d:\Bella\
├── bella.py                    # Main loop — listen → plan → execute → speak
├── core/
│   ├── brain.py                # Qwen 2.5:7b via Ollama, JSON action planner
│   ├── skill_router.py         # 3-layer routing: hardcoded → LLM shortcut → UI-TARS
│   ├── executor.py             # open_app, open_folder, navigate, type, hotkey, press_key
│   ├── vision.py               # UI-TARS integration for screen reading
│   ├── tts.py                  # Piper TTS (local, no cloud)
│   ├── voice.py                # Whisper STT, F9 push-to-talk
│   ├── normalizer.py           # Text cleanup
│   ├── search.py               # DuckDuckGo web search
│   ├── security.py             # Fernet encryption for credentials
│   ├── db.py                   # SQLite connection (bella.db)
│   ├── knowledge.py            # File knowledge storage/retrieval
│   ├── prompts.py              # Agent prompts for file sorting/summarization
│   └── file_watcher.py         # File monitoring (Antigravity addition)
├── skills/
│   ├── whatsapp.py             # WhatsApp Desktop automation
│   ├── gmail.py                # Gmail compose via browser
│   ├── youtube.py              # YouTube search and play
│   ├── spotify.py              # Spotify playback control
│   ├── browser.py              # General browser shortcuts
│   ├── files.py                # Fuzzy file search
│   └── notepad.py              # Notepad output channel
├── agents/
│   ├── document_summarizer.py  # Summarize docs via Ollama
│   └── file_sorter.py          # Auto-categorize files
└── config/
    └── .env                    # Encrypted credentials
```

### Brain's current action types (SYSTEM_PROMPT):
```
open_app, navigate, open_folder, click, type, scroll, hotkey,
search, write_notepad, wait, ask_user, whatsapp_send, send_email,
youtube_search_and_play, find_file, query_knowledge
```

### What Phase 2.1 adds:
```
NEW FILES:
├── core/
│   └── clipboard_poller.py     # Shared clipboard polling + response extraction
├── skills/
│   └── chatgpt.py              # ChatGPT desktop app interaction skill

MODIFIED FILES:
├── core/
│   ├── brain.py                # New action types: ai_ask, ai_generate
│   └── skill_router.py         # New dispatch for ai_ask, ai_generate
```

---

## 3. ChatGPT desktop interaction flow

### 3.1 The happy path

```
User says: "Ask ChatGPT to explain how transformers work"

1. Whisper transcribes → normalizer cleans
2. Brain classifies → {"action": "ai_ask", "target": "chatgpt", "value": "explain how transformers work"}
3. skill_router sees "ai_ask" → dispatches to skills/chatgpt.py
4. chatgpt.py:
   a. Opens ChatGPT desktop app (executor.open_application("chatgpt"))
   b. Waits 3 seconds for app to load
   c. Takes "before snapshot" of conversation (Ctrl+A → Ctrl+C → store clipboard)
   d. Clicks into input field (it auto-focuses, but click to be safe)
   e. Pastes the prompt (pyperclip.copy(prompt) → Ctrl+V)
   f. Presses Enter to send
   g. Waits 2 seconds for streaming to start
   h. Starts clipboard polling loop
   i. When stable → captures "after snapshot"
   j. Extracts response via string subtraction: after[len(before):]
   k. Returns the extracted response text
5. skill_router receives response → decides what to do with it:
   - If original command was just "ask ChatGPT X" → speak the response via TTS
   - If command was "ask ChatGPT X and save it" → save to file + speak confirmation
   - If command was "ask ChatGPT X and send to WhatsApp" → send via WhatsApp + speak confirmation
```

### 3.2 Response extraction — two methods

**Method A — String subtraction (primary, always works):**

```python
# Before sending prompt
pyautogui.hotkey('ctrl', 'a')
time.sleep(0.3)
pyautogui.hotkey('ctrl', 'c')
time.sleep(0.3)
pyautogui.press('escape')  # Deselect
before_snapshot = pyperclip.paste()

# ... send prompt, wait for completion via polling ...

# After completion
pyautogui.hotkey('ctrl', 'a')
time.sleep(0.3)
pyautogui.hotkey('ctrl', 'c')
time.sleep(0.3)
after_snapshot = pyperclip.paste()

# Extract only the new response
response = after_snapshot[len(before_snapshot):].strip()
```

Why this works: before sending, the clipboard holds the full conversation up to that point. After the response completes, it holds the conversation + the new prompt + the new response. The difference is the new content.

**Method B — Ctrl+Shift+; shortcut (faster if it works):**

ChatGPT desktop may have a `Ctrl+Shift+;` shortcut that copies only the last response directly. This needs manual verification on the dev laptop.

```python
# After completion detected
pyautogui.hotkey('ctrl', 'shift', ';')
time.sleep(0.5)
response = pyperclip.paste()
```

**Implementation strategy:** Try Method B first. If clipboard content looks valid (non-empty, different from before), use it. If not, fall back to Method A.

---

## 4. Clipboard polling — the completion detector

This is the shared utility that tells Bella when ANY AI platform has finished generating a response. It lives in `core/clipboard_poller.py` and is used by every AI skill.

### 4.1 The algorithm

```python
"""
core/clipboard_poller.py — Clipboard-based AI response completion detector

How it works:
1. After sending a prompt to any AI platform, start polling every 3 seconds
2. Each poll: Ctrl+A (select all) → Ctrl+C (copy to clipboard)
3. Compare current clipboard text to previous poll
4. If identical across 2 consecutive polls (stable for 6+ seconds) → generation is done
5. Return the final clipboard content

Why clipboard and not screenshots:
- Works on ANY app (ChatGPT, Claude, Gemini, Notepad, anything with text)
- Zero dependency on screen layout, resolution, DPI, dark mode, themes
- Works headlessly if remote desktop is connected
- Deterministic — no ML inference, no pixel matching
"""

import time
import pyautogui
import pyperclip
import logging

logger = logging.getLogger(__name__)


def take_snapshot() -> str:
    """Select all text in the active window and copy to clipboard. Returns clipboard content."""
    pyautogui.hotkey('ctrl', 'a')
    time.sleep(0.3)
    pyautogui.hotkey('ctrl', 'c')
    time.sleep(0.3)
    pyautogui.press('escape')  # Deselect to avoid accidentally overwriting
    time.sleep(0.2)
    return pyperclip.paste()


def wait_for_stable_response(
    timeout_seconds: int = 120,
    poll_interval: float = 3.0,
    stable_count_required: int = 2,
    min_response_length: int = 10,
) -> str:
    """
    Poll clipboard until content stabilizes (AI finished generating).

    Args:
        timeout_seconds: Max time to wait before giving up.
        poll_interval: Seconds between each poll.
        stable_count_required: How many consecutive identical polls = "done".
        min_response_length: Minimum clipboard length to consider valid.

    Returns:
        The stable clipboard content (full conversation text).
    """
    previous_content = ""
    stable_count = 0
    elapsed = 0.0

    logger.info(f"Clipboard polling started (timeout={timeout_seconds}s, interval={poll_interval}s)")

    while elapsed < timeout_seconds:
        time.sleep(poll_interval)
        elapsed += poll_interval

        current_content = take_snapshot()

        if (
            current_content == previous_content
            and len(current_content) >= min_response_length
        ):
            stable_count += 1
            logger.debug(f"Stable poll #{stable_count} at {elapsed:.0f}s ({len(current_content)} chars)")

            if stable_count >= stable_count_required:
                logger.info(f"Response stabilized after {elapsed:.0f}s ({len(current_content)} chars)")
                return current_content
        else:
            stable_count = 0

        previous_content = current_content

    logger.warning(f"Polling timed out after {timeout_seconds}s. Returning last captured content.")
    return previous_content


def extract_new_response(before_snapshot: str, after_snapshot: str) -> str:
    """
    Extract only the new AI response by subtracting the before-snapshot from the after-snapshot.

    Args:
        before_snapshot: Clipboard content captured BEFORE sending the prompt.
        after_snapshot: Clipboard content captured AFTER response completed.

    Returns:
        The new response text only.
    """
    if after_snapshot.startswith(before_snapshot):
        return after_snapshot[len(before_snapshot):].strip()

    # If exact prefix match fails (formatting shifts, whitespace differences),
    # try to find the divergence point
    min_len = min(len(before_snapshot), len(after_snapshot))
    diverge_at = 0
    for i in range(min_len):
        if before_snapshot[i] != after_snapshot[i]:
            diverge_at = i
            break
    else:
        diverge_at = min_len

    # Take everything from divergence point onward
    response = after_snapshot[diverge_at:].strip()

    if not response:
        logger.warning("Could not extract response via subtraction. Returning full after-snapshot.")
        return after_snapshot.strip()

    return response
```

### 4.2 Edge cases and mitigations

| Edge case | Problem | Fix |
|-----------|---------|-----|
| ChatGPT pauses mid-generation (thinking) | Polling sees stable text, triggers early | Set `stable_count_required=2` (6 seconds of stability). Increase to 3 if false positives occur |
| Very short response ("Yes.") | Below `min_response_length`, never triggers stable | Set `min_response_length=10` as default but allow callers to set lower |
| App not focused when Ctrl+A fires | Clipboard captures wrong window content | Always bring ChatGPT to foreground with `pyautogui.hotkey('alt', 'tab')` or window focus before polling |
| User interacts with computer during polling | Clipboard corrupted by user's own copy operations | This is a known limitation. Bella should warn "I'm working on something, please don't use the keyboard" via TTS before starting |
| Before and after snapshots don't align perfectly | Extra whitespace, timestamps, UI elements in text | The `extract_new_response` function handles divergence with a character-by-character scan fallback |

---

## 5. The ChatGPT skill module

```python
"""
skills/chatgpt.py — ChatGPT Desktop App interaction skill

Sends prompts to ChatGPT desktop app and captures responses
using clipboard polling.
"""

import time
import logging
import pyautogui
import pyperclip

from core.clipboard_poller import take_snapshot, wait_for_stable_response, extract_new_response
from core.tts import speak

logger = logging.getLogger(__name__)

# ChatGPT desktop app name as it appears in Windows Start Menu
CHATGPT_APP_NAME = "chatgpt"

# Timing constants (seconds)
APP_LOAD_WAIT = 3.0          # Wait for app to fully load after opening
PRE_SEND_WAIT = 0.5          # Wait after pasting before pressing Enter
STREAM_START_WAIT = 2.0      # Wait for streaming to begin before polling
POLLING_TIMEOUT = 120         # Max seconds to wait for response
POLLING_INTERVAL = 3.0        # Seconds between polls
STABLE_POLLS_REQUIRED = 2     # Consecutive identical polls to confirm completion


def open_chatgpt() -> bool:
    """Open ChatGPT desktop app and wait for it to load."""
    from core.executor import open_application
    try:
        open_application(CHATGPT_APP_NAME)
        time.sleep(APP_LOAD_WAIT)
        logger.info("ChatGPT desktop app opened.")
        return True
    except Exception as e:
        logger.error(f"Failed to open ChatGPT: {e}")
        return False


def send_prompt(prompt: str) -> str | None:
    """
    Send a prompt to ChatGPT desktop and capture the response.

    Full flow:
    1. Open ChatGPT (if not already open)
    2. Take before-snapshot of conversation
    3. Paste prompt and send
    4. Poll clipboard until response stabilizes
    5. Extract only the new response via string subtraction

    Args:
        prompt: The text prompt to send to ChatGPT.

    Returns:
        The extracted response text, or None if failed.
    """
    logger.info(f"ChatGPT skill: sending prompt ({len(prompt)} chars)")

    # Step 1 — Open ChatGPT
    if not open_chatgpt():
        speak("I couldn't open ChatGPT.")
        return None

    # Step 2 — Before snapshot (capture existing conversation state)
    before = take_snapshot()
    logger.debug(f"Before snapshot: {len(before)} chars")

    # Step 3 — Paste prompt and send
    pyperclip.copy(prompt)
    time.sleep(0.3)

    # Click input area to ensure focus (auto-focuses, but safety click)
    # ChatGPT input is at the bottom of the window
    pyautogui.hotkey('ctrl', 'v')
    time.sleep(PRE_SEND_WAIT)
    pyautogui.press('enter')
    logger.info("Prompt sent to ChatGPT.")

    # Step 4 — Wait for streaming to start, then poll for completion
    time.sleep(STREAM_START_WAIT)

    after = wait_for_stable_response(
        timeout_seconds=POLLING_TIMEOUT,
        poll_interval=POLLING_INTERVAL,
        stable_count_required=STABLE_POLLS_REQUIRED,
    )

    # Step 5 — Extract only the new response
    response = extract_new_response(before, after)

    if not response:
        logger.warning("ChatGPT skill: empty response extracted.")
        speak("ChatGPT responded but I couldn't read the response.")
        return None

    logger.info(f"ChatGPT response captured: {len(response)} chars")
    return response


def ask_chatgpt(prompt: str, output_mode: str = "speak") -> str | None:
    """
    High-level function: ask ChatGPT a question and handle the response.

    Args:
        prompt: The question/prompt to send.
        output_mode: What to do with the response.
            - "speak": Read it aloud via TTS
            - "notepad": Write to Notepad
            - "file": Save to a .md file in bella_outputs/
            - "return": Just return the text (caller handles it)

    Returns:
        The response text.
    """
    speak("Sending your prompt to ChatGPT. Please don't use the keyboard for a moment.")

    response = send_prompt(prompt)

    if not response:
        return None

    if output_mode == "speak":
        # For long responses, truncate for TTS but still return full text
        if len(response) > 500:
            speak(f"ChatGPT responded with a detailed answer. Here's the summary: {response[:400]}")
        else:
            speak(f"ChatGPT says: {response}")

    elif output_mode == "notepad":
        from skills.notepad import write_to_notepad
        write_to_notepad(response)
        speak("ChatGPT's response is written to Notepad.")

    elif output_mode == "file":
        import os
        output_dir = os.path.join(os.path.expanduser("~"), "bella_outputs")
        os.makedirs(output_dir, exist_ok=True)
        timestamp = time.strftime("%Y%m%d_%H%M%S")
        filepath = os.path.join(output_dir, f"chatgpt_response_{timestamp}.md")
        with open(filepath, 'w', encoding='utf-8') as f:
            f.write(f"# ChatGPT Response\n\n{response}")
        speak(f"ChatGPT's response saved to {filepath}")
        return response  # Caller may want the path too

    elif output_mode == "return":
        pass  # Caller handles it

    return response
```

---

## 6. Brain updates — new action types

### 6.1 New actions to add to SYSTEM_PROMPT

Add these to the existing action list in `core/brain.py` SYSTEM_PROMPT:

```
- "ai_ask"       : Send a question to an AI platform and get a response.
                    target = "chatgpt" (for now, more platforms later)
                    value = the prompt/question to send
- "ai_generate"  : Use an AI platform to generate content (code, documents, etc.)
                    target = "chatgpt" (for now)
                    value = full description of what to generate
```

### 6.2 New rules to add to SYSTEM_PROMPT

```
20. When the user says "ask ChatGPT", "send to ChatGPT", "use ChatGPT to", or mentions ChatGPT in any way, use:
    {"action": "ai_ask", "target": "chatgpt", "value": "the full prompt to send"}
    Do NOT plan open_app + type + click steps manually. The ai_ask skill handles everything.

21. When the user asks to generate code, write a document, create content, or any task that requires AI generation, use:
    {"action": "ai_generate", "target": "chatgpt", "value": "full description of what to generate"}
    The AI platform will handle generation, and Bella will save the output automatically.

22. If the user says "ask ChatGPT X and send it to WhatsApp" or similar, plan TWO steps:
    [
      {"action": "ai_ask", "target": "chatgpt", "value": "the prompt"},
      {"action": "whatsapp_send", "target": "contact=<name>|message=<AI_RESPONSE>"}
    ]
    The skill router will chain these — the WhatsApp step receives the AI response automatically.
```

### 6.3 New examples to add to SYSTEM_PROMPT

```
EXAMPLE OUTPUT (ask ChatGPT a question):
[
  {"action": "ai_ask", "target": "chatgpt", "value": "explain how neural networks learn in simple terms"}
]

EXAMPLE OUTPUT (generate code with ChatGPT):
[
  {"action": "ai_generate", "target": "chatgpt", "value": "write a Python script that scrapes top 10 headlines from Hacker News"}
]

EXAMPLE OUTPUT (ask ChatGPT and send result to WhatsApp):
[
  {"action": "ai_ask", "target": "chatgpt", "value": "give me 5 project ideas for a machine learning portfolio"},
  {"action": "whatsapp_send", "target": "contact=Arush|message=Here are the project ideas from ChatGPT"}
]
```

---

## 7. Skill router updates

### 7.1 New dispatch in route_action_step()

Add to the `route_action_step()` function in `core/skill_router.py`:

```python
if action == "ai_ask":
    return _handle_ai_ask(target, value)

if action == "ai_generate":
    return _handle_ai_generate(target, value)
```

### 7.2 Handler functions

```python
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
```

---

## 8. Build order — Phase 2.1

Each step is independently testable. Do not move to the next until the current one passes.

| Order | What to build | How to test | Pass criteria |
|-------|--------------|-------------|---------------|
| 1 | `core/clipboard_poller.py` | Open Notepad, type text slowly by hand, run `take_snapshot()` — verify it captures text. Then type more text slowly and run `wait_for_stable_response()` — verify it detects when you stop typing | `take_snapshot()` returns Notepad text. `wait_for_stable_response()` returns stable content after you stop typing |
| 2 | `skills/chatgpt.py` (basic send_prompt) | Run `send_prompt("What is 2+2?")` manually from Python shell | ChatGPT opens, prompt is sent, response is captured and returned as a string |
| 3 | `skills/chatgpt.py` (ask_chatgpt with speak) | Run `ask_chatgpt("What is the capital of France?", output_mode="speak")` | Bella speaks ChatGPT's response aloud |
| 4 | Brain SYSTEM_PROMPT update | Run `plan_task("ask ChatGPT to explain recursion")` | Returns `[{"action": "ai_ask", "target": "chatgpt", "value": "explain recursion"}]` |
| 5 | Skill router dispatch | Run full pipeline: say "Ask ChatGPT what is machine learning" via F9 | Voice → brain → router → chatgpt.py → response spoken. Full end-to-end |
| 6 | File output mode | Say "Use ChatGPT to write me a Python hello world script" | Response saved to `~/bella_outputs/chatgpt_response_TIMESTAMP.md` |

---

## 9. Important implementation notes for Antigravity

### 9.1 Do NOT break existing Phase 1

- Do NOT modify `bella.py` main loop
- Do NOT change existing action types in brain.py — only ADD new ones
- Do NOT remove any existing skill router handlers — only ADD new ones
- Do NOT change the existing `_chatgpt_shortcuts()` function in skill_router — it handles keyboard shortcuts for when ChatGPT is already open. The new `chatgpt.py` skill handles the full open → prompt → capture flow

### 9.2 File locations

- New file: `d:\Bella\core\clipboard_poller.py`
- New file: `d:\Bella\skills\chatgpt.py`
- Modified file: `d:\Bella\core\brain.py` (add to SYSTEM_PROMPT only)
- Modified file: `d:\Bella\core\skill_router.py` (add new handlers only)

### 9.3 Dependencies

No new pip packages. Everything uses existing dependencies:
- `pyautogui` (already installed — keyboard/mouse control)
- `pyperclip` (already installed — clipboard access)
- `time`, `logging`, `os` (stdlib)

### 9.4 The clipboard pollution problem

When Bella copies the prompt to clipboard (pyperclip.copy(prompt)) and then immediately does Ctrl+A → Ctrl+C for the before-snapshot, she'll overwrite her own prompt in the clipboard. The order must be:

```
1. Take before-snapshot FIRST (Ctrl+A → Ctrl+C → store in variable)
2. THEN copy prompt to clipboard (pyperclip.copy(prompt))
3. THEN paste into ChatGPT (Ctrl+V)
4. THEN press Enter
5. THEN start polling
```

This ordering is CRITICAL. Get it wrong and the before-snapshot contains the prompt text instead of the conversation.

### 9.5 Window focus

Before any clipboard polling, ensure ChatGPT is the focused window. Use:
```python
import subprocess
# Bring ChatGPT window to front
subprocess.run(['powershell', '-Command',
    '(Get-Process ChatGPT -ErrorAction SilentlyContinue | Select-Object -First 1).MainWindowHandle | '
    'ForEach-Object { [void][System.Runtime.Interopservices.Marshal]::SetForegroundWindow($_) }'],
    capture_output=True)
```
Or simpler: use `pyautogui.hotkey('alt', 'tab')` if ChatGPT was the last opened app.

The `open_application()` call from executor.py should handle this for the initial open. But if ChatGPT was already open in the background, it needs to be brought forward.

---

## 10. What comes next (Phase 2.2+)

After Phase 2.1 passes all tests:

| Phase | What | Depends on |
|-------|------|------------|
| 2.2 | Claude browser skill (Brave → claude.ai → same clipboard flow) | 2.1 working |
| 2.3 | Account rotation for Claude browser (detect rate limit → switch account) | 2.2 working |
| 2.4 | Auto-test loop (generate code → run → capture errors → send fix prompt → repeat) | 2.1 or 2.2 working |
| 2.5 | Gemini browser skill | 2.1 working |
| 2.6 | Platform cascade (try Claude → rate limited → fall to ChatGPT → fall to Gemini) | 2.2 + 2.3 + 2.5 working |
| 2.7 | WhatsApp file send (deliver generated files to phone) | 2.1 working |

Each phase gets its own architecture doc when we reach it.

---

## 11. Risks specific to Phase 2.1

| Risk | Impact | Mitigation |
|------|--------|------------|
| ChatGPT desktop app updates change text selection behavior | Ctrl+A no longer selects conversation text | Test after every ChatGPT update. Fallback: use Ctrl+Shift+; copy shortcut |
| Clipboard polling false positive during ChatGPT "thinking" pause | Response captured incomplete | Increase stable_count_required to 3. Add minimum wait time before first poll |
| User uses keyboard during polling | Clipboard gets corrupted with user's data | TTS warning before starting: "Please don't use the keyboard for a moment" |
| ChatGPT shows modal/popup/update dialog on open | Prompt never reaches input field | Add a 1-second Escape press after opening before doing anything. UI-TARS fallback for unexpected modals |
| Very long response (5000+ chars) takes too long | Timeout before completion | Increase POLLING_TIMEOUT for ai_generate tasks. Default 120s for ai_ask, 300s for ai_generate |
| ChatGPT not installed | Skill fails immediately | Check on startup if chatgpt.exe exists. Warn user if missing |

---

*Phase 2.1 — One platform, one flow, working end-to-end. Everything else builds on this.*
