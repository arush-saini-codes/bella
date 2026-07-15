# Bella Phase 2 — Agent Architecture
### *From App Opener to Autonomous AI Agent*

**Hardware:** i7 14th Gen HX | RTX 4060 | Windows 11 (Dev Laptop) + i5 10th Gen U | 20GB RAM | Ubuntu (Server)  
**Version:** 2.0 — Agent Mode  
**Depends on:** Phase 1 complete (voice, brain, skill router, WhatsApp, Gmail, Spotify, File Explorer all stable)

---

## 1. What changes from Phase 1

Phase 1 Bella opens apps, types text, clicks buttons, and navigates websites. She executes single-step or short-chain tasks — open YouTube, send a WhatsApp message, search the web.

Phase 2 Bella uses AI platforms as tools. She sends prompts to Claude Code, ChatGPT, Gemini, and Claude Desktop, captures their full responses, acts on the output, tests generated code, rotates accounts when rate limits hit, and delivers results back to the user via WhatsApp. She becomes an autonomous agent that chains AI tools together.

The fundamental shift: Phase 1 is "do what I say". Phase 2 is "get this done" — where Bella decides which AI to use, handles failures, retries, and delivers results without supervision.

---

## 2. New capabilities overview

| Capability | Input | Output | AI platform used |
|------------|-------|--------|-----------------|
| Generate code from voice description | Voice command describing what to build | Working code, tested, bugs fixed | Claude Code CLI |
| Generate architecture/documents | Voice command describing requirements | .md or .docx file sent via WhatsApp | Claude Code CLI or Claude Desktop |
| Research and summarize | Voice command with a topic | Summary written to Notepad or sent via WhatsApp | Gemini (browser) or ChatGPT (desktop) |
| Auto-test generated code | Triggered after code generation | Test report with pass/fail and fixes applied | Claude Code CLI |
| Account rotation on rate limit | Automatic when limit is detected | Seamless switch to next account, task continues | All platforms |
| Long autonomous tasks | Voice command from handheld/phone | Result delivered via WhatsApp when done | Any platform, chained |

---

## 3. Platform interaction architecture

### 3.1 The three interaction modes

Each AI platform requires a different interaction method. The choice is not arbitrary — it follows the reliability hierarchy: CLI > desktop app > browser.

**Mode A — CLI (Claude Code)**

Claude Code runs as a terminal command. No UI, no clicking, no screenshots. This is the most reliable mode and the default for all coding and file generation tasks.

```
bella.py receives command
    → brain identifies it as a generation/coding task
    → skill_router sends to skills/claude_code.py
    → subprocess.run(["claude", prompt], capture_output=True)
    → stdout contains the complete response
    → Bella parses output, saves files, runs tests
```

Interaction method: `subprocess.run()` with `capture_output=True`. The process blocks until Claude Code finishes. stdout is the response. stderr contains errors. Exit code 0 means success. No polling, no waiting, no detection needed.

**Mode B — Desktop app (ChatGPT, Claude Desktop)**

ChatGPT and Claude are installed as native Windows desktop applications. The input is always a text box at the bottom. The output streams above it.

```
bella.py receives command
    → brain identifies platform (ChatGPT or Claude)
    → skill_router sends to skills/chatgpt.py or skills/claude_desktop.py
    → open_app("chatgpt") or open_app("claude")
    → wait for app window to be active
    → paste prompt into input box (Ctrl+V)
    → press Enter to send
    → clipboard polling loop to detect completion
    → extract response from clipboard
    → act on response (save file, forward, etc.)
```

Interaction method: pyautogui keyboard shortcuts + pyperclip clipboard. No mouse coordinates, no screenshots for the happy path.

**Mode C — Browser (Gemini)**

Gemini runs in Brave browser. The interaction is identical to Mode B in principle — paste prompt, send, poll clipboard — but the window management is different because it shares the browser with other tabs.

```
bella.py receives command
    → brain identifies it as a Gemini task
    → skill_router sends to skills/gemini.py
    → open Brave → navigate to gemini.google.com
    → paste prompt into input box
    → press Enter
    → clipboard polling loop
    → extract response
```

---

### 3.2 Clipboard polling — how Bella knows the AI finished responding

This is the core mechanism that makes Mode B and Mode C work. It is 100% deterministic — no screenshots, no pixel detection, no brightness thresholds.

**The algorithm:**

```python
def wait_for_response_complete(timeout_seconds=120, stable_interval=5):
    """
    Poll the clipboard to detect when an AI platform has finished generating.
    
    Logic:
    1. After sending a prompt, start polling every 3 seconds
    2. Each poll: Ctrl+A (select all conversation) → Ctrl+C (copy)
    3. Compare current clipboard to previous clipboard
    4. If content is identical across two consecutive polls (stable for 6 seconds),
       generation is complete
    5. The final clipboard content is the full conversation (including the response)
    
    Why this works:
    - While the AI is streaming, Ctrl+A captures progressively more text
    - When streaming stops, two consecutive captures are identical
    - This works on ANY AI platform — ChatGPT, Claude, Gemini — because
      Ctrl+A/Ctrl+C is universal
    - No visual detection, no pixel checks, works in dark mode, any resolution,
      any DPI, and on a server with no monitor
    """
    import time
    import pyautogui
    import pyperclip
    
    previous_content = ""
    stable_count = 0
    elapsed = 0
    
    while elapsed < timeout_seconds:
        time.sleep(3)  # Poll interval
        elapsed += 3
        
        # Select all and copy
        pyautogui.hotkey('ctrl', 'a')
        time.sleep(0.3)
        pyautogui.hotkey('ctrl', 'c')
        time.sleep(0.3)
        pyautogui.press('end')  # Deselect
        
        current_content = pyperclip.paste()
        
        if current_content == previous_content and len(current_content) > 0:
            stable_count += 1
            if stable_count >= 2:  # Stable for 2 consecutive polls = done
                return current_content
        else:
            stable_count = 0
        
        previous_content = current_content
    
    # Timeout — return whatever we have
    return previous_content
```

**Extracting just the response (not the whole conversation):**

The clipboard contains the entire conversation. To extract only the latest response, Bella takes a "before snapshot" of the clipboard content right before sending the prompt. After completion, the new content is everything after the before snapshot. Simple string subtraction:

```python
# Before sending prompt
before = clipboard_select_all()

# Send prompt...
# Wait for completion...

after = wait_for_response_complete()

# The response is everything new
response = after[len(before):].strip()
```

---

### 3.3 Rate limit detection and account rotation

**Detection — when does Bella know a limit was hit?**

After every response capture, scan the last 300 characters for rate limit indicators:

```python
RATE_LIMIT_PHRASES = [
    "usage limit",
    "you've reached",
    "rate limit",
    "try again later",
    "upgrade your plan",
    "too many requests",
    "limit exceeded",
    "temporarily unavailable",
    "come back in",
    "capacity",
    "message limit",
    "you've hit",
]

def is_rate_limited(response_text: str) -> bool:
    tail = response_text[-300:].lower()
    return any(phrase in tail for phrase in RATE_LIMIT_PHRASES)
```

**Rotation — the account and platform cascade**

The .env file holds credentials for multiple accounts across platforms, Fernet-encrypted:

```
# .env structure for account rotation
CLAUDE_ACCOUNTS=3
CLAUDE_ACC1_EMAIL=<encrypted>
CLAUDE_ACC1_PASSWORD=<encrypted>
CLAUDE_ACC2_EMAIL=<encrypted>
CLAUDE_ACC2_PASSWORD=<encrypted>
CLAUDE_ACC3_EMAIL=<encrypted>
CLAUDE_ACC3_PASSWORD=<encrypted>

CHATGPT_ACCOUNTS=2
CHATGPT_ACC1_EMAIL=<encrypted>
CHATGPT_ACC1_PASSWORD=<encrypted>
CHATGPT_ACC2_EMAIL=<encrypted>
CHATGPT_ACC2_PASSWORD=<encrypted>

GEMINI_ACCOUNTS=2
GEMINI_ACC1_EMAIL=<encrypted>
GEMINI_ACC1_PASSWORD=<encrypted>
GEMINI_ACC2_EMAIL=<encrypted>
GEMINI_ACC2_PASSWORD=<encrypted>
```

**The rotation cascade:**

```
Rate limit detected on current account
    → try next account on SAME platform
        → logout current account
        → login with next account credentials from .env
        → retry the original prompt
    → if ALL accounts on this platform exhausted
        → switch to next platform entirely
        → platform priority: Claude Code → Claude Desktop → ChatGPT → Gemini
        → re-send the original prompt on the new platform
    → if ALL platforms exhausted
        → speak "All AI accounts have hit their limits. Try again in about an hour."
        → save the pending task to a queue file for later retry
```

**Logout/login flow:**

For desktop apps (Claude, ChatGPT): the logout path is consistent — Settings/Profile menu → Sign Out → Login screen → enter credentials from .env → press Enter. This is hardcodeable because settings menus rarely change layout. But UI-TARS is the fallback if a button moves.

For browser (Gemini): navigate to accounts.google.com → switch account → select the next account (already logged in) or login with credentials. Google's account switcher UI is extremely stable.

**Account state tracking:**

```python
# core/account_manager.py

class AccountManager:
    def __init__(self):
        self.accounts = load_from_env()  # Decrypted on init
        self.current_index = {
            "claude_code": 0,
            "claude_desktop": 0,
            "chatgpt": 0,
            "gemini": 0,
        }
        self.exhausted = {
            "claude_code": set(),
            "claude_desktop": set(),
            "chatgpt": set(),
            "gemini": set(),
        }
        self.platform_priority = [
            "claude_code",
            "claude_desktop",
            "chatgpt",
            "gemini",
        ]
    
    def get_current(self, platform: str) -> dict:
        """Get current active account for a platform."""
        idx = self.current_index[platform]
        return self.accounts[platform][idx]
    
    def rotate(self, platform: str) -> bool:
        """Move to next account. Returns False if all exhausted."""
        self.exhausted[platform].add(self.current_index[platform])
        
        for i in range(len(self.accounts[platform])):
            if i not in self.exhausted[platform]:
                self.current_index[platform] = i
                return True
        
        return False  # All accounts on this platform exhausted
    
    def next_platform(self, current_platform: str) -> str | None:
        """Get next available platform in priority order."""
        current_idx = self.platform_priority.index(current_platform)
        
        for platform in self.platform_priority[current_idx + 1:]:
            if len(self.exhausted[platform]) < len(self.accounts[platform]):
                return platform
        
        return None  # Everything exhausted
    
    def reset_all(self):
        """Called hourly or on new session — clear exhaustion state."""
        for platform in self.exhausted:
            self.exhausted[platform].clear()
```

---

## 4. Claude Code CLI integration — the coding agent

This is the highest-value, most reliable capability because it requires zero UI interaction.

### 4.1 Basic code generation

```python
# skills/claude_code.py

import subprocess
import logging
import os
from core.tts import speak

CLAUDE_CODE_TIMEOUT = 300  # 5 minutes max for generation

def run_claude_code(prompt: str, working_dir: str = None) -> dict:
    """
    Run Claude Code CLI with a prompt and capture the output.
    Returns: {"success": bool, "output": str, "error": str}
    """
    if working_dir is None:
        working_dir = os.path.expanduser("~")
    
    try:
        speak("Working on it. This might take a minute.")
        
        result = subprocess.run(
            ["claude", "-p", prompt],
            capture_output=True,
            text=True,
            timeout=CLAUDE_CODE_TIMEOUT,
            cwd=working_dir,
        )
        
        return {
            "success": result.returncode == 0,
            "output": result.stdout,
            "error": result.stderr,
        }
        
    except subprocess.TimeoutExpired:
        logging.error("Claude Code timed out")
        speak("The task is taking too long. I'll try a shorter approach.")
        return {"success": False, "output": "", "error": "timeout"}
    except FileNotFoundError:
        logging.error("Claude Code CLI not found")
        speak("Claude Code is not installed. Please install it first.")
        return {"success": False, "output": "", "error": "not_installed"}
```

### 4.2 The auto-test loop

This is the loop that generates code, runs it, catches errors, and sends fixes back to Claude Code until the code works.

```
User: "Create a Python script that scrapes headlines from HackerNews"
    → Claude Code generates the script
    → Bella runs the script with subprocess
    → If error in stderr:
        → Bella constructs fix prompt: "Code: [code]. Error: [error]. Fix it."
        → Sends fix prompt to Claude Code
        → Gets fixed code
        → Runs again
        → Repeat until success or max 3 retries
    → If success:
        → Bella speaks "Done. The script works. It found 30 headlines."
        → Optionally sends the output via WhatsApp
```

```python
# skills/claude_code.py (continued)

MAX_FIX_RETRIES = 3

def generate_and_test(task_description: str, project_dir: str) -> bool:
    """
    Generate code, test it, auto-fix errors. Full autonomous loop.
    """
    # Step 1: Generate
    result = run_claude_code(task_description, working_dir=project_dir)
    
    if not result["success"]:
        speak("Code generation failed. Let me try again.")
        # Retry once with a clearer prompt
        result = run_claude_code(
            f"Please try again. {task_description}. Keep it simple.",
            working_dir=project_dir,
        )
    
    if not result["success"]:
        speak("I couldn't generate the code. Please try rephrasing the task.")
        return False
    
    # Step 2: Find the generated file(s)
    generated_files = find_new_files(project_dir)
    
    if not generated_files:
        speak("Code was generated but I couldn't find the output files.")
        return False
    
    # Step 3: Test loop
    for attempt in range(MAX_FIX_RETRIES):
        for file_path in generated_files:
            if file_path.endswith(".py"):
                test_result = run_python_file(file_path)
                
                if test_result["success"]:
                    speak(f"Code works. {file_path} ran successfully.")
                    return True
                else:
                    error = test_result["error"]
                    logging.info(f"Test attempt {attempt + 1} failed: {error[:200]}")
                    
                    if attempt < MAX_FIX_RETRIES - 1:
                        speak(f"Found an error. Fixing it, attempt {attempt + 2}.")
                        fix_prompt = (
                            f"The file {file_path} has this error when run:\n"
                            f"{error}\n\n"
                            f"Fix the error. Do not rewrite the entire file, "
                            f"just fix the specific bug."
                        )
                        fix_result = run_claude_code(fix_prompt, working_dir=project_dir)
                        
                        if not fix_result["success"]:
                            speak("Fix attempt failed.")
                            continue
    
    speak("I tried fixing the code three times but it still has errors. You may need to check it manually.")
    return False


def run_python_file(file_path: str) -> dict:
    """Run a Python file and capture output/errors."""
    try:
        result = subprocess.run(
            ["python", file_path],
            capture_output=True,
            text=True,
            timeout=60,
            cwd=os.path.dirname(file_path),
        )
        return {
            "success": result.returncode == 0,
            "output": result.stdout,
            "error": result.stderr,
        }
    except subprocess.TimeoutExpired:
        return {"success": False, "output": "", "error": "Script timed out (60s)"}
```

### 4.3 Architecture/document generation and WhatsApp delivery

The full pipeline for the handheld device use case: speak requirements → generate document → download → send via WhatsApp.

```
Handheld device → phone relay → Bella server
    → brain detects "generate architecture" task
    → Claude Code generates .md file
    → Bella converts to readable format if needed
    → Bella opens WhatsApp Desktop
    → Uses attachment flow to send the file
    → User receives the document on their phone
```

**WhatsApp file sending (new skill):**

```python
# skills/whatsapp.py (new function)

def send_whatsapp_file(contact_name: str, file_path: str) -> bool:
    """
    Send a file to a WhatsApp contact.
    
    Flow:
    1. Open WhatsApp, search for contact, open chat
    2. Click the attachment button (paperclip icon) — or use Ctrl shortcut
    3. Click "Document" option
    4. In the Windows file dialog, paste the full file path in the address bar
    5. Press Enter to select the file
    6. Press Enter again to send
    """
    import time
    import pyautogui
    import pyperclip
    
    # First, open the chat (reuse existing contact search logic)
    if not open_contact_chat(contact_name):
        return False
    
    time.sleep(1)
    
    # WhatsApp Desktop attachment shortcut: click the + or paperclip icon
    # Position: bottom-left of the chat area, near the message input
    # More reliable: use the keyboard shortcut if available,
    # otherwise click at the known position
    
    # The attachment icon is at approximately 28% width, 92% height
    screen_w, screen_h = pyautogui.size()
    attach_x = int(screen_w * 0.28)
    attach_y = int(screen_h * 0.92)
    pyautogui.click(attach_x, attach_y)
    time.sleep(1)
    
    # The attachment menu pops up — "Document" is one of the options
    # It appears above the attachment button
    # "Document" option is roughly at 28% width, 78% height
    doc_x = int(screen_w * 0.28)
    doc_y = int(screen_h * 0.78)
    pyautogui.click(doc_x, doc_y)
    time.sleep(2)
    
    # Windows file dialog opens
    # Paste the full file path in the file name field
    # The file name field is already focused in the dialog
    pyperclip.copy(file_path)
    pyautogui.hotkey('ctrl', 'v')
    time.sleep(0.5)
    pyautogui.press('enter')
    time.sleep(2)
    
    # File is now attached, preview shown
    # Press Enter or click Send to send it
    pyautogui.press('enter')
    time.sleep(2)
    
    speak(f"File sent to {contact_name}.")
    return True
```

Note: the attachment button coordinates above are approximate starting points. These will need calibration during testing and may need UI-TARS fallback for different WhatsApp versions. This is an acceptable use of UI-TARS because it only fires when the hardcoded path fails.

---

## 5. Desktop app interaction — ChatGPT and Claude Desktop

### 5.1 Shared interaction pattern

Both ChatGPT and Claude Desktop follow the same UX pattern: text input at the bottom, conversation scrolling above. The skill module for each is nearly identical.

```python
# skills/ai_platform.py — shared base for all desktop AI platforms

import time
import pyautogui
import pyperclip
import logging
from core.tts import speak

class AIPlatformSkill:
    """
    Base class for interacting with AI desktop apps.
    Subclasses override app_name, open_method, and any platform-specific quirks.
    """
    
    def __init__(self, app_name: str):
        self.app_name = app_name
    
    def send_prompt_and_get_response(self, prompt: str, timeout=120) -> str:
        """
        Complete flow: open app → send prompt → wait for response → return response text.
        """
        # Step 1: Focus the app
        from core.executor import open_app
        open_app(self.app_name)
        time.sleep(3)
        
        # Step 2: Snapshot current conversation (for later subtraction)
        before = self._select_all_and_copy()
        
        # Step 3: Click the input area (bottom-center of screen)
        screen_w, screen_h = pyautogui.size()
        pyautogui.click(int(screen_w * 0.5), int(screen_h * 0.92))
        time.sleep(0.5)
        
        # Step 4: Paste and send the prompt
        pyperclip.copy(prompt)
        pyautogui.hotkey('ctrl', 'v')
        time.sleep(0.5)
        pyautogui.press('enter')
        
        # Step 5: Wait for response to complete (clipboard polling)
        time.sleep(5)  # Initial wait — let streaming start
        full_conversation = self._poll_until_stable(timeout)
        
        # Step 6: Extract just the new response
        if before and full_conversation.startswith(before):
            response = full_conversation[len(before):].strip()
        else:
            response = full_conversation  # Fallback: return everything
        
        return response
    
    def _select_all_and_copy(self) -> str:
        """Ctrl+A → Ctrl+C → return clipboard content."""
        pyautogui.hotkey('ctrl', 'a')
        time.sleep(0.3)
        pyautogui.hotkey('ctrl', 'c')
        time.sleep(0.3)
        pyautogui.press('end')  # Deselect
        return pyperclip.paste()
    
    def _poll_until_stable(self, timeout: int) -> str:
        """Poll clipboard until content stops changing = generation complete."""
        previous = ""
        stable_count = 0
        elapsed = 0
        poll_interval = 3
        
        while elapsed < timeout:
            time.sleep(poll_interval)
            elapsed += poll_interval
            
            current = self._select_all_and_copy()
            
            if current == previous and len(current) > 0:
                stable_count += 1
                if stable_count >= 2:
                    logging.info(f"{self.app_name}: response stable after {elapsed}s")
                    return current
            else:
                stable_count = 0
            
            previous = current
        
        logging.warning(f"{self.app_name}: timed out after {timeout}s")
        return previous
```

**Platform-specific subclasses:**

```python
# skills/chatgpt.py
class ChatGPTSkill(AIPlatformSkill):
    def __init__(self):
        super().__init__("chatgpt")

# skills/claude_desktop.py
class ClaudeDesktopSkill(AIPlatformSkill):
    def __init__(self):
        super().__init__("claude")
```

### 5.2 Gemini — browser-based variant

```python
# skills/gemini.py
class GeminiSkill(AIPlatformSkill):
    def __init__(self):
        super().__init__("gemini")
    
    def send_prompt_and_get_response(self, prompt: str, timeout=120) -> str:
        # Override: open in browser instead of native app
        import webbrowser
        webbrowser.open("https://gemini.google.com/app")
        time.sleep(5)  # Browser + Gemini load time
        
        # Rest is identical to base class
        before = self._select_all_and_copy()
        
        screen_w, screen_h = pyautogui.size()
        pyautogui.click(int(screen_w * 0.5), int(screen_h * 0.85))
        time.sleep(0.5)
        
        pyperclip.copy(prompt)
        pyautogui.hotkey('ctrl', 'v')
        time.sleep(0.5)
        pyautogui.press('enter')
        
        time.sleep(5)
        full = self._poll_until_stable(timeout)
        
        if before and full.startswith(before):
            return full[len(before):].strip()
        return full
```

---

## 6. Task orchestration — the brain's expanded role

The brain (Qwen 2.5) must now classify tasks into categories that determine which skill handles them.

### 6.1 Task classification

```
User command
    → brain classifies into one of:
    
    "code_generate"     → Claude Code CLI (generate + test + fix loop)
    "code_fix"          → Claude Code CLI (fix existing code)
    "document_generate" → Claude Code CLI (generate .md/.docx)
    "research"          → Gemini browser or ChatGPT desktop
    "brainstorm"        → ChatGPT desktop or Claude Desktop
    "explain"           → Any available platform
    "deliver_file"      → WhatsApp file send
    "local_action"      → Existing Phase 1 skills (open app, navigate, etc.)
```

### 6.2 Brain system prompt addition

```
NEW TASK TYPES (in addition to existing actions):

- "ai_generate": Use Claude Code to generate code or documents.
  target = "code" or "document"
  value = the full task description to send to Claude Code
  
- "ai_ask": Send a question to an AI platform (ChatGPT, Claude, Gemini).
  target = "chatgpt" or "claude" or "gemini" or "auto" (let Bella pick)
  value = the prompt to send
  
- "ai_generate_and_send": Generate something with AI and send the result via WhatsApp.
  target = WhatsApp contact name
  value = the task description

RULES:
- For coding tasks, ALWAYS use "ai_generate" with target "code".
  Bella will handle testing and fixing automatically.
- For "write me an architecture", "draft a plan", "create a document",
  use "ai_generate" with target "document".
- If the user says "ask ChatGPT" or "ask Gemini" specifically, use "ai_ask"
  with the named platform as target.
- If the user doesn't specify a platform, use target "auto" and Bella
  will pick the best available one.
```

---

## 7. Account rotation — detailed flow

### 7.1 Desktop app logout/login

**Claude Desktop logout:**
```
Settings icon (gear, top-right) → click
    → "Sign Out" option → click
    → Login screen appears
    → Email field → paste from .env
    → Password field → paste from .env
    → "Sign In" button → click or Enter
    → Wait for app to load (5 seconds)
```

**ChatGPT Desktop logout:**
```
Profile icon (bottom-left) → click
    → "Log out" option → click
    → Login screen appears
    → "Continue with email" → click
    → Email field → paste from .env
    → Password field → paste from .env
    → "Continue" → click or Enter
    → Wait for app to load (5 seconds)
```

### 7.2 Browser account switch (Gemini/Google)

```
Navigate to accounts.google.com
    → Click profile picture (top-right)
    → Click "Add another account" or select existing
    → If new: enter email → enter password → complete login
    → If existing: click the account → done
    → Navigate back to gemini.google.com
```

### 7.3 Where UI-TARS is required

The hardcoded paths above will work for the standard login flow. But there are scenarios where UI-TARS must step in:

| Scenario | Why hardcoding fails | UI-TARS approach |
|----------|---------------------|------------------|
| CAPTCHA on login | Random, position varies | Screenshot → identify CAPTCHA type → speak "I need you to solve a CAPTCHA" |
| Two-factor auth prompt | Position varies, may be SMS or app | Screenshot → identify 2FA type → speak "Please approve the login on your phone" |
| "New feature" tour overlay | Random, blocking | Screenshot → find "Skip" or "X" button → click it |
| "Cookie consent" banner | Position varies | Screenshot → find "Reject all" or "Accept" → click |
| App update required dialog | Blocking modal | Screenshot → find "Update later" or "Dismiss" → click |
| Login form layout changed | Buttons moved | Screenshot → find email field, password field, submit button |

The pattern: try hardcoded first → if something unexpected blocks progress (no expected element found, wrong screen detected) → take screenshot → send to UI-TARS → get coordinates → click → continue.

---

## 8. End-to-end task flow examples

### 8.1 "Generate architecture for my project and send it to me on WhatsApp"

```
1. Whisper captures: "generate architecture for an e-commerce app with
   user auth, product catalog, cart, and payments, send it to me on WhatsApp"
2. Normalizer cleans text
3. Brain classifies: "ai_generate_and_send"
   → target = "Arush" (default WhatsApp contact from config)
   → value = "Generate a detailed architecture document for an e-commerce 
              application with user authentication, product catalog, 
              shopping cart, and payment processing."
4. skill_router dispatches to skills/claude_code.py
5. Claude Code CLI runs with the prompt
6. Output saved to ~/bella_outputs/architecture_ecommerce.md
7. skill_router dispatches to skills/whatsapp.py send_whatsapp_file()
8. WhatsApp opens → contact found → attachment → Document → file selected → sent
9. TTS: "Architecture document sent to your WhatsApp."
```

### 8.2 "Create a web scraper, make sure it works"

```
1. Brain classifies: "ai_generate" with target "code"
2. Claude Code generates scraper.py
3. Auto-test loop:
   - Run 1: ImportError — missing 'requests' library
   - Fix prompt sent to Claude Code: "Add 'import subprocess; subprocess.run([pip, install, requests])' 
     at the top, or use urllib instead"
   - Run 2: Works, prints 30 headlines
4. TTS: "Done. The scraper works. It found 30 headlines."
```

### 8.3 "Ask ChatGPT to give me 10 project ideas for my portfolio"

```
1. Brain classifies: "ai_ask" with target "chatgpt"
2. Bella opens ChatGPT desktop app
3. Pastes prompt, presses Enter
4. Clipboard polling detects completion after 25 seconds
5. Response extracted
6. Response written to Notepad (Phase 1 output channel)
7. TTS: "ChatGPT gave me 10 project ideas. I've written them in Notepad."
```

### 8.4 Rate limit hit mid-task

```
1. User asks Claude Desktop to explain transformer architecture
2. Bella sends prompt, polls clipboard
3. Response captured: "...you've reached your message limit. Please try again in 3 hours."
4. is_rate_limited() returns True
5. AccountManager.rotate("claude_desktop") → switches to account 2
6. Bella performs logout/login with account 2 credentials
7. Re-sends the original prompt
8. Full response received this time
9. User never knew there was a limit hit
```

---

## 9. File structure — new modules

```
d:\Bella\
├── bella.py                    # Main loop (unchanged, new actions dispatched via skill_router)
├── core/
│   ├── brain.py                # Updated SYSTEM_PROMPT with new task types
│   ├── skill_router.py         # New dispatch for ai_generate, ai_ask, ai_generate_and_send
│   ├── executor.py             # Unchanged
│   ├── account_manager.py      # NEW — account rotation + platform cascade
│   ├── clipboard_poller.py     # NEW — shared clipboard polling utility
│   ├── vision.py               # Unchanged (UI-TARS fallback for login edge cases)
│   ├── tts.py                  # Unchanged
│   ├── normalizer.py           # Unchanged
│   └── security.py             # Updated — new .env entries for multi-account
├── skills/
│   ├── claude_code.py          # NEW — CLI integration + auto-test loop
│   ├── ai_platform.py          # NEW — base class for desktop AI interaction
│   ├── chatgpt.py              # NEW — ChatGPT desktop skill (extends ai_platform)
│   ├── claude_desktop.py       # NEW — Claude desktop skill (extends ai_platform)
│   ├── gemini.py               # NEW — Gemini browser skill (extends ai_platform)
│   ├── whatsapp.py             # Updated — new send_whatsapp_file() function
│   ├── gmail.py                # Unchanged
│   ├── youtube.py              # Unchanged
│   ├── spotify.py              # Unchanged
│   ├── browser.py              # Unchanged
│   ├── files.py                # Unchanged
│   └── notepad.py              # Unchanged
└── config/
    ├── .env                    # Updated — multi-account credentials
    └── platforms.json          # NEW — platform priority, timeouts, retry counts
```

---

## 10. Build order

Each step is independently testable. Do not proceed to the next until the current one works.

| Order | Module | Test |
|-------|--------|------|
| 1 | `core/clipboard_poller.py` | Open Notepad, type text slowly, verify polling detects "stable" correctly |
| 2 | `skills/claude_code.py` (basic) | Say "generate hello world in Python" → verify file is created and runs |
| 3 | `skills/claude_code.py` (auto-test) | Say "generate a script with a deliberate bug" → verify it detects error and fixes |
| 4 | `skills/ai_platform.py` + `skills/chatgpt.py` | Say "ask ChatGPT what is 2+2" → verify response captured and spoken |
| 5 | `skills/claude_desktop.py` | Same test with Claude Desktop |
| 6 | `skills/gemini.py` | Same test with Gemini in browser |
| 7 | `core/account_manager.py` | Manually trigger rate limit detection → verify account switch happens |
| 8 | `skills/whatsapp.py` file send | Say "send this file to [contact]" → verify file delivered |
| 9 | Full pipeline | Say "generate architecture for X and send to WhatsApp" → verify end-to-end |
| 10 | Account rotation integration | Exhaust one account intentionally → verify cascade to next |

---

## 11. Risks and mitigations

| Risk | Impact | Mitigation |
|------|--------|------------|
| Claude Code CLI not installed | Code generation fails entirely | Detect on startup, speak install instructions, fall back to Claude Desktop |
| AI app updates change login UI | Account rotation breaks | UI-TARS fallback for login flows; hardcoded paths updated monthly |
| Clipboard polling false positive (content happens to be stable during a long pause) | Response captured too early (incomplete) | Increase stable threshold from 2 to 3 polls; minimum response length check |
| WhatsApp file dialog changes layout | File send fails | UI-TARS fallback for file dialog navigation |
| Rate limit phrases change | Detection misses a limit | Keep RATE_LIMIT_PHRASES list updated; also check for unusually short responses (under 50 chars when expecting long output) |
| Multiple Bella instances fight over clipboard | Clipboard reads corrupted | Only one Bella instance uses desktop app mode at a time; server mode uses CLI only |

---

## 12. What this enables

When Phase 2 is complete, a user with the handheld device can:

1. Press a button and say "Build me a portfolio website with a dark theme and project gallery"
2. Bella on the laptop receives the command, sends it to Claude Code
3. Claude Code generates the HTML/CSS/JS
4. Bella runs it in a local server, tests it loads correctly
5. Bella zips the project and sends it to the user's WhatsApp
6. Total time: 3-5 minutes, zero manual intervention

Or:

1. "Research the latest papers on vision transformers and summarize the top 5"
2. Bella opens Gemini, sends the research prompt
3. If Gemini hits a limit, switches to ChatGPT automatically
4. Summary is captured, written to a .md file, sent via WhatsApp
5. User reads it on their phone while walking

This is the transition from "voice-controlled app launcher" to "autonomous AI agent with tool use."
