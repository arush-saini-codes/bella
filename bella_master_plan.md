# BELLA — Master Plan & Project Bible
### *Complete Vision, Architecture, Bug Backlog & Execution Roadmap*
**Last Updated:** Debugging Phase 1 — Mid-Build  
**Hardware:** i7 14th Gen HX | RTX 4060 | Windows 11 (Dev Laptop) + i5 10th Gen U | 20GB RAM | Ubuntu (Server)

---

## TABLE OF CONTENTS

1. [Project Vision & Philosophy](#1-project-vision--philosophy)
2. [Device Ecosystem](#2-device-ecosystem)
3. [Current State of the Codebase](#3-current-state-of-the-codebase)
4. [Phase 1 Bug Backlog — Debugging Queue](#4-phase-1-bug-backlog--debugging-queue)
5. [Execution Protocol — How We Work](#5-execution-protocol--how-we-work)
6. [Evolved Architecture](#6-evolved-architecture)
7. [Phase 2 — GUI + Server Mode + WhatsApp Full Control](#7-phase-2--gui--server-mode--whatsapp-full-control)
8. [Phase 3 — Handheld Device](#8-phase-3--handheld-device)
9. [Phase 4 — Memory, Multi-Account, Full Ecosystem](#9-phase-4--memory-multi-account--full-ecosystem)
10. [Tech Stack (Full, Evolved)](#10-tech-stack-full-evolved)
11. [File Structure (Current)](#11-file-structure-current)
12. [Key Decisions Log](#12-key-decisions-log)
13. [Glossary](#13-glossary)

---

## 1. Project Vision & Philosophy

### What Bella Is
Bella is a **fully local, voice-controlled AI agent** that operates computers and devices exactly the way a human would — by seeing the screen, planning actions, and executing them through mouse, keyboard, and browser automation. She requires no cloud subscriptions, no API keys for day-to-day operation, and sends **zero data outside the machine**.

### The Bigger Picture
Bella is not just a voice assistant that opens apps. She is an **autonomous agent ecosystem** designed to:

- Work across **multiple devices** (Dev Laptop, Ubuntu Server, Handheld Device) and know which device to use for which task
- Operate **headlessly on a server** (Ubuntu, no GPU) using hardcoded browser automation when UI-TARS is not available
- Run **long autonomous tasks** (30–50 minutes) while the user is away, and report results back over WhatsApp
- Be controlled from a **custom physical handheld device** with buttons and a small screen via Bluetooth + WiFi
- Have **conversation-like interaction** (ChatGPT-live style) when on the main laptop with GPU
- Do everything **as a human would** — log into websites, click buttons, navigate UIs — rather than calling APIs. This eliminates API costs and makes Bella compatible with any service that has a web interface

### Core Philosophy
> - **Everything runs locally.** No data leaves the machine unless the task requires it (e.g., sending a WhatsApp message).  
> - **No API keys for day-to-day use.** Browser automation replaces API costs everywhere possible.  
> - **Hardcoded paths are good.** Fast, reliable, zero-latency. UI-TARS is the fallback, not the default.  
> - **Error-free is the goal.** Every failure must have a graceful fallback or a clear user notification.  
> - **Device-aware execution.** Bella knows what hardware she is running on and adapts her strategy accordingly.  
> - **The user should never feel abandoned.** If something fails, Bella says so. She does not silently hang.

---

## 2. Device Ecosystem

This is the **full picture** of every device that Bella will eventually be aware of and able to coordinate across.

### 2.1 Dev Laptop (Primary — Windows 11)
| Spec | Value |
|------|-------|
| CPU | Intel Core i7 14th Gen HX |
| GPU | NVIDIA RTX 4060 (8GB VRAM) |
| OS | Windows 11 Home |
| Role | Primary development + runtime machine |
| Bella Mode | **Full Mode** — UI-TARS + Whisper GPU + Conversation Mode |
| UI-TARS | ✅ Yes |
| Conversation Mode | ✅ Yes (ChatGPT-live style on GPU) |

**Capabilities on this device:**
- Full UI-TARS vision execution
- Whisper running fast (GPU/CPU)
- Qwen 2.5 7B brain planning
- All hardcoded skills (WhatsApp, Gmail, YouTube, Spotify, Browser, Files)
- ChatGPT-live continuous conversation mode
- Long autonomous task execution with GPU

---

### 2.2 Server (Ubuntu — Old Laptop, No GPU)
| Spec | Value |
|------|-------|
| CPU | Intel Core i5 10th Gen U |
| RAM | 20 GB |
| OS | Ubuntu (Linux) |
| Storage | SSD |
| Network | Wired LAN (always-on) |
| Role | Headless always-on server |
| Bella Mode | **Server Mode** — No UI-TARS, hardcoded-only automation |
| UI-TARS | ❌ No (no GPU) |
| Conversation Mode | ⚠️ Limited (CPU-only LLM, slower) |

**Capabilities on this device (all hardcoded, no vision):**
- Browse the internet (Firefox/Chromium headless or full, hardcoded automation)
- Send WhatsApp messages (WhatsApp Web, hardcoded)
- Compose and send emails (Gmail Web, hardcoded)
- Find and send links to user over WhatsApp
- Access and share Google Drive files (logged-in Drive in browser)
- Run long autonomous background tasks (30–50 min jobs)
- Report task results back to user via WhatsApp message
- Multi-account switching (rotate Google/ChatGPT accounts when limit hit)

> **Note:** On the server, since there is no GPU and UI-TARS cannot run, **every feature must be hardcoded.** The skill_router.py philosophy is even more critical here. Every automation path on the server must be a deterministic, hardcoded function.

---

### 2.3 Handheld Device (Phase 3 — Custom Hardware)
| Spec | Value |
|------|-------|
| Connectivity | WiFi + Bluetooth |
| Input | 15 physical buttons (joystick-style: up/down/left/right/OK + action buttons) |
| Output | Small OLED/LCD screen |
| Role | Physical remote controller for Bella across devices |
| Phone Bridge | Bluetooth to phone → phone relays commands to server/laptop over WiFi |

**What the handheld device can do:**
- Show a list of **which devices are currently online** (phone, Dev Laptop, Server)
- Based on which device is active, send commands to the right one
- Send WhatsApp messages by composing on the handheld
- Compose and send emails
- Browse for links and have them sent to user's WhatsApp
- Trigger autonomous long-running tasks on the server
- See status/progress updates on the small screen

---

### 2.4 Phone (Bridge Device)
- Acts as the **relay/bridge** between the handheld device and the server/laptop
- Receives Bluetooth signals from the handheld
- Forwards them over WiFi to whichever Bella instance is active
- Receives Bella's responses and shows them on the handheld screen or sends them as WhatsApp

---

### 2.5 Device Heartbeat System
Every active Bella device will ping a central registry (hosted on the server) every 30 seconds.

```
Heartbeat Registry (on server):
{
  "devices": {
    "dev_laptop": { "alive": true, "last_seen": "2026-05-29T10:32:00", "mode": "full" },
    "server": { "alive": true, "last_seen": "2026-05-29T10:32:00", "mode": "server" },
    "phone": { "alive": false, "last_seen": "2026-05-29T09:10:00", "mode": "bridge" }
  }
}
```

The handheld screen reads this registry and shows the user which devices are alive in real time.

---

## 3. Current State of the Codebase

### ✅ Working and Stable
| Feature | Module | Notes |
|---------|--------|-------|
| F9 Push-to-Talk | `core/voice.py` | Records while held, releases correctly |
| Whisper STT | `core/voice.py` | Running on CPU, fast for `small` model |
| Qwen 2.5 Brain | `core/brain.py` | JSON step plans at temperature=0.1 |
| Fernet Encryption | `core/security.py` | Credentials encrypted, decrypted on use |
| Skill Router | `core/skill_router.py` | 3-layer: hardcoded → LLM shortcut → UI-TARS |
| App Launch | `core/executor.py` | Win key + type + Enter |
| URL Launch | `core/executor.py` | Opens in default browser |
| Notepad Output | `skills/notepad.py` | Single session, appended with timestamps |
| Fuzzy File Search | `skills/files.py` | Scans Downloads, Documents, Desktop |
| WhatsApp (happy path) | `skills/whatsapp.py` | Contact found → chat opened → message sent |
| Gmail Compose | `skills/gmail.py` | Tesseract OCR for Compose button + Tab nav |
| YouTube Shortcuts | `skills/youtube.py` | Play, pause, speed, playlist scroll |
| Spotify Shortcuts | `skills/spotify.py` | Play/pause, next, prev |
| Browser Shortcuts | `skills/browser.py` | Tab control, address bar, history |

### ⚠️ Partially Working
| Feature | Problem |
|---------|---------|
| UI-TARS Vision | Works but 30–90s per inference. Occasional timeout crashes |
| WhatsApp Error Path | Contact not found → silent hang, no user feedback |
| Conversation Mode | Not yet built. Currently PTT is one-shot, not continuous |

### ❌ Not Yet Built
- Server Mode (Ubuntu headless)
- Conversation Mode (ChatGPT-live style)
- Device Heartbeat System
- Handheld Device
- Autonomous long-running task queue
- Multi-account rotation
- Bella GUI (Phase 2, replaces Notepad)
- WhatsApp message reading and summarizing

---

## 4. Phase 1 Bug Backlog — Debugging Queue

These are ordered by priority. We solve them **one by one**. For each, we generate an Antigravity prompt, execute it, test it, and move to the next.

---

### BUG-01 — WhatsApp: Contact Not Found → Silent Failure
**Priority:** 🔴 Critical  
**File:** `skills/whatsapp.py`

**Description:**  
When the user says a contact name and WhatsApp's search does not find an exact match, the skill silently fails. The chat is never opened. The message is never sent. Bella does not inform the user. The speech recognition may also produce a run-together name like `"JatinBahia"` instead of `"Jatin Bhai"` which makes the search fail even if the contact exists.

**Root Causes:**
1. No post-search verification that a contact was actually found and opened
2. No fuzzy matching on the contact name before passing it to WhatsApp search
3. No feedback to the user when the contact is not found
4. STT produces run-together names (no space between words in contact name)

**Solution Design:**
1. After typing the contact name in WhatsApp search, take a screenshot and check if any result appeared (via UI-TARS or a simple screen check)
2. Pre-process the contact name from STT: split camelCase/run-together words using a simple heuristic or by passing it through the brain for normalization
3. If no contact found after search: speak `"I couldn't find [name] in WhatsApp. Should I try a different spelling?"` and exit gracefully
4. Optionally: list the top 2–3 visible contact results in Notepad and ask user to confirm

**Antigravity Prompt Template:**
```
Fix the WhatsApp skill in skills/whatsapp.py for the Bella AI assistant project.

CURRENT PROBLEM:
When a contact is not found in WhatsApp Desktop's search, the script silently fails — 
no message is sent, no error is raised, and the user gets no feedback.

Additionally, speech-to-text sometimes produces run-together contact names 
(e.g. "JatinBahia" instead of "Jatin Bhai") which causes the search to fail even 
when the contact exists.

REQUIRED FIXES:
1. Add a contact name pre-processor that:
   - Splits camelCase/run-together words using regex
   - Strips common STT artifacts (extra spaces, repeated chars)
   - Returns the cleaned name before passing to WhatsApp search

2. After typing the contact name and waiting for results, verify that the search 
   returned at least one result by checking the WhatsApp window state.
   Use a small time.sleep + pyautogui/screenshot check or a simple pixel/color 
   check to determine if the results list is populated.

3. If no contact is found:
   - Do NOT proceed with the message send flow
   - Call tts.speak() with: "I couldn't find [name] in WhatsApp. 
     Please check the contact name and try again."
   - Log the failure to bella.log
   - Return False from the send_whatsapp_message() function

4. Keep the existing happy path working — if the contact IS found, 
   the current flow (click first result, type message, send) must continue unchanged.

CONSTRAINTS:
- No external APIs
- Uses pyautogui for all automation
- WhatsApp Desktop (Windows app), not WhatsApp Web
- Python 3.11
- Do not change the function signature of send_whatsapp_message()
```

---

### BUG-02 — UI-TARS Vision Timeout Crashes
**Priority:** 🔴 Critical  
**File:** `core/vision.py`

**Description:**  
UI-TARS inference takes 30–90 seconds on the RTX 4060. When it exceeds the timeout, `requests.exceptions.Timeout` is raised and the entire execution loop crashes. The user has no idea what happened.

**Solution Design:**
1. Wrap every UI-TARS call in a try/except for `Timeout` and `ConnectionError`
2. On timeout: log it, speak `"Vision is taking too long. Trying an alternative approach."`, then attempt the skill_router Layer 2 (LLM shortcut) as fallback
3. Increase the timeout value to 120s with a configurable constant at the top of `vision.py`
4. Add a visual "thinking" indicator in the terminal (spinner or elapsed time print)
5. Add a max-retry of 2 with increasing timeout before giving up

---

### BUG-03 — Gmail: Hardcoded Tesseract Path
**Priority:** 🟡 Medium  
**File:** `skills/gmail.py`

**Description:**  
Tesseract path is hardcoded as `C:\Program Files\Tesseract-OCR\tesseract.exe`. If not installed, OCR fails silently.

**Solution Design:**
1. Move Tesseract path to a config constant at the top of `gmail.py` or into a `config.py`
2. On startup, check if the path exists with `os.path.isfile()`
3. If not found, log a warning and fall back to Tab-only navigation for Gmail (which already partially works)
4. Print a friendly setup instruction in the terminal if Tesseract is missing

---

### BUG-04 — PortAudio Crash on Unconfigured Audio Input
**Priority:** 🟡 Medium  
**File:** `core/voice.py`

**Description:**  
On systems where the default Windows audio input is not configured, `sounddevice` crashes on start.

**Solution Design:**
1. On startup in `bella.py`, enumerate available audio input devices with `sounddevice.query_devices()`
2. If no input device found, speak a warning (via TTS) and print setup instructions
3. Allow the user to specify a device index in a `config.py` file
4. Wrap the audio stream open in try/except and give a clear error message

---

### BUG-05 — Brain JSON Parse Failures
**Priority:** 🟡 Medium  
**File:** `core/brain.py`

**Description:**  
Occasionally Qwen 2.5 returns malformed JSON or adds extra text outside the JSON block. The parser crashes.

**Solution Design:**
1. Use regex to extract the first valid JSON array from the response string regardless of surrounding text
2. Wrap parse in try/except and retry the Ollama call once if parse fails
3. If second attempt also fails, speak `"I had trouble understanding how to do that. Could you rephrase?"` and return empty steps

---

### BUG-06 — WhatsApp: No Space in Speech → Contact Name Run-Together
**Priority:** 🟠 High (Related to BUG-01 but separate fix)  
**File:** `core/brain.py` or a new `core/normalizer.py`

**Description:**  
Whisper sometimes produces `"JatinBahia"` or `"sendmessagetomummy"` — run-together words with no spaces. This breaks contact lookup and command parsing.

**Solution Design:**
1. Create `core/normalizer.py` — a post-Whisper text cleaner
2. Use a simple wordninja or basic regex approach to split run-together words
3. Pass every Whisper output through normalizer before sending to brain
4. Also apply to contact names specifically before WhatsApp search

---

### BUG-07 — No Graceful Bella Startup Failure
**Priority:** 🟢 Low  
**File:** `bella.py`

**Description:**  
If Ollama is not running or Piper binary is missing, Bella crashes with a traceback. Not user-friendly.

**Solution Design:**
1. On startup, check all services: Ollama at `localhost:11434`, Piper binary exists, audio input available
2. For each failed check, print a clear ❌ message with fix instructions
3. Only start the main loop if all critical services are available
4. Non-critical services (Tesseract, UI-TARS) show a ⚠️ warning but do not block startup

---

## 5. Execution Protocol — How We Work

This is the working process for fixing bugs and adding features going forward.

```
FOR EACH BUG or FEATURE:
  1. Pick the next item from the backlog (above)
  2. Claude generates a precise Antigravity prompt
  3. User pastes prompt into Antigravity
  4. Antigravity generates the code/fix
  5. User tests it on the actual machine
  6. If working → mark done, move to next
  7. If not working → user reports the error, Claude refines the prompt
  8. Repeat
```

**Rules:**
- Never work on more than one bug at a time
- Always test before moving forward
- Always keep the context document (this file) updated after each fix
- Any new decision made during fixing goes into Section 12 (Key Decisions Log)

---

## 6. Evolved Architecture

### 6.1 Full System Data Flow (Updated)

```
                        ┌─────────────────────────────────┐
                        │     USER INPUT (Multiple Sources) │
                        │  F9 PTT | Handheld Device | Phone │
                        └────────────────┬────────────────┘
                                         │
                    ┌────────────────────▼──────────────────────┐
                    │            core/normalizer.py              │
                    │  - Fixes STT run-together words            │
                    │  - Cleans punctuation artifacts            │
                    └────────────────────┬──────────────────────┘
                                         │ (Clean text command)
                    ┌────────────────────▼──────────────────────┐
                    │         core/brain.py (Qwen 2.5 7B)        │
                    │  - Generates JSON step plan                │
                    │  - Decides: search needed? which skill?    │
                    └──────────┬──────────────────┬─────────────┘
                               │                  │
              (Search needed)  │                  │  (Action plan)
                    ┌──────────▼────────┐         │
                    │  core/search.py   │         │
                    │  DuckDuckGo ddgs  │         │
                    │  Summarize/URL    │         │
                    └──────────┬────────┘         │
                               │                  │
                    (Result)   │                  │
                               └──────────────────▼
                                        ┌──────────────────┐
                                        │ core/skill_router │
                                        │  Layer 1: Hardcoded shortcuts │
                                        │  Layer 2: LLM shortcut suggest│
                                        │  Layer 3: UI-TARS vision      │
                                        └────────┬─────────┘
                                                 │
                   ┌─────────────────────────────┴───────────────────────┐
                   │                                                       │
        ┌──────────▼──────────┐                              ┌────────────▼──────────┐
        │  Hardcoded Skill     │                              │  core/vision.py        │
        │  whatsapp.py         │                              │  UI-TARS 7B (GPU)      │
        │  gmail.py            │                              │  Screenshot + Coords   │
        │  youtube.py          │                              │  (with timeout safety) │
        │  spotify.py          │                              └────────────┬──────────┘
        │  browser.py          │                                           │
        │  files.py            │                              ┌────────────▼──────────┐
        └──────────┬──────────┘                              │  core/executor.py      │
                   │                                          │  pyautogui actions     │
                   └──────────────────┬───────────────────────┘
                                      │
                        ┌─────────────▼────────────┐
                        │     Physical Screen        │
                        │  (Action Executed)         │
                        └─────────────┬────────────┘
                                      │
                        ┌─────────────▼────────────┐
                        │   core/tts.py (Piper)     │
                        │   Bella speaks result      │
                        └──────────────────────────┘
```

---

### 6.2 Device-Aware Execution (New — Not Yet Built)

When Bella starts, she checks which mode she is in:

```python
# core/device_context.py (TO BUILD)

def detect_mode() -> str:
    """
    Detects which Bella mode to run based on hardware.
    Returns: "full" | "server" | "limited"
    """
    import platform
    import subprocess
    
    # Check if GPU is available
    try:
        result = subprocess.run(["nvidia-smi"], capture_output=True)
        has_gpu = result.returncode == 0
    except FileNotFoundError:
        has_gpu = False
    
    # Check OS
    is_windows = platform.system() == "Windows"
    is_linux = platform.system() == "Linux"
    
    if has_gpu and is_windows:
        return "full"        # Dev laptop — all features
    elif is_linux and not has_gpu:
        return "server"      # Ubuntu server — hardcoded only
    else:
        return "limited"     # Unknown — safe fallback
```

**Mode Behavior:**
| Mode | UI-TARS | Whisper | Conversation | Skills |
|------|---------|---------|--------------|--------|
| `full` | ✅ GPU | ✅ CPU | ✅ Yes | All |
| `server` | ❌ No | ✅ CPU | ⚠️ Limited | Hardcoded only |
| `limited` | ❌ No | ✅ CPU | ❌ No | Hardcoded only |

---

### 6.3 Conversation Mode (New — Not Yet Built)

**Goal:** Instead of PTT one-shot commands, Bella stays in an active conversation loop — like ChatGPT live — where the user can talk back and forth naturally. Pressing PTT again interrupts or responds.

**Design:**
```
┌────────────────────────────────────────────────────────┐
│                  CONVERSATION LOOP                      │
│                                                        │
│  User holds F9 → speaks → releases                     │
│       ↓                                                │
│  Bella processes (STT → Brain → Action/Response)       │
│       ↓                                                │
│  Bella speaks response (TTS)                           │
│       ↓                                                │
│  [Bella is now LISTENING for follow-up]                │
│  User can:                                             │
│    - Hold F9 again → give next command (interrupts TTS)│
│    - Say nothing → Bella waits 10s then goes idle      │
│    - Press ESC → Bella stops and goes back to idle     │
│                                                        │
└────────────────────────────────────────────────────────┘
```

**Conversation History:**  
Within one conversation session, Bella keeps a short-term memory of the last 5 exchanges. This allows context like: *"What was that YouTube link you found?" → "The one from 2 minutes ago, here it is."*

---

### 6.4 Autonomous Long-Running Task Queue (New — Not Yet Built)

**Goal:** User says *"Open ChatGPT, ask it about [topic], get a feature list, then make an architecture document, WhatsApp me when done."* Bella runs this as a background job for 30–50 minutes.

**Design:**
```python
# core/task_queue.py (TO BUILD)

class TaskQueue:
    def __init__(self):
        self.queue = []
        self.current_task = None
        self.is_running = False
    
    def enqueue(self, task: dict):
        """Add a long-running task to the queue"""
        self.queue.append(task)
    
    def run_next(self):
        """Execute the next task in background thread"""
        # Runs in a daemon thread
        # Updates status to heartbeat registry
        # Sends WhatsApp notification on completion
        pass
    
    def report_to_user(self, result: str, via: str = "whatsapp"):
        """Send result back to user via their preferred channel"""
        if via == "whatsapp":
            from skills.whatsapp import send_whatsapp_message
            send_whatsapp_message("Me", result)  # Sends to self
```

---

### 6.5 Server Mode — Headless Ubuntu Automation (New — Not Yet Built)

On the Ubuntu server, all browser automation must be done **headlessly** using Selenium + ChromeDriver or Playwright (no UI-TARS, no screen required).

**Key capabilities to implement on server:**
- `server/browser.py` — Headless Chromium + Playwright or Selenium
- `server/whatsapp_web.py` — WhatsApp Web automation (not WhatsApp Desktop)
- `server/gmail_web.py` — Gmail Web compose + send
- `server/search.py` — DuckDuckGo search, return top links
- `server/drive.py` — Google Drive file access and link sharing
- `server/multi_account.py` — Account switching when limit hit

**Ubuntu-Specific Tech:**
```
Playwright (Python) → Headless Chromium → WhatsApp Web / Gmail / Drive / ChatGPT
No display needed. All automation through DOM selectors + JavaScript.
```

---

### 6.6 Multi-Account Rotation (New — Not Yet Built)

**Problem:** ChatGPT, Claude, Gemini have free tier limits. When one account hits its limit, Bella should switch to the next account.

**Design:**
```python
# core/account_manager.py (TO BUILD)

ACCOUNTS = {
    "chatgpt": [
        {"email": "GOOGLE_ACC1_EMAIL", "password": "GOOGLE_ACC1_PASSWORD"},
        {"email": "GOOGLE_ACC2_EMAIL", "password": "GOOGLE_ACC2_PASSWORD"},
    ]
}

class AccountManager:
    def __init__(self):
        self.current_index = {"chatgpt": 0}
    
    def get_current(self, service: str) -> dict:
        return ACCOUNTS[service][self.current_index[service]]
    
    def rotate(self, service: str):
        """Switch to next account for this service"""
        accounts = ACCOUNTS[service]
        self.current_index[service] = (self.current_index[service] + 1) % len(accounts)
        # Log the rotation
        # Perform browser logout → login with new account
```

**Trigger for rotation:**
- Detect "You've reached your limit" text on screen (via screenshot OCR or hardcoded selector)
- Automatically call `account_manager.rotate("chatgpt")` and re-login

---

## 7. Phase 2 — GUI + Server Mode + WhatsApp Full Control

**Goal:** Replace Notepad with a proper Bella GUI, deploy server mode on Ubuntu, and complete WhatsApp automation.

### Feature List:
1. **Bella GUI** — HTML/JS/CSS floating panel on desktop showing:
   - What Bella heard (transcription)
   - What she is doing (current step)
   - Output/results (replaces Notepad)
   - Which mode she is in (full/server/limited)
   - Which devices are alive (heartbeat status)

2. **WhatsApp Full Control:**
   - Read last N messages from a chat
   - Summarize a conversation
   - Reply to incoming messages
   - Search message history

3. **Ubuntu Server Deployment:**
   - Install Bella in server mode on Ubuntu
   - Headless browser automation via Playwright
   - WhatsApp Web (not Desktop) automation
   - Background task queue running 24/7

4. **Device Heartbeat:**
   - Each device pings `http://server-ip:8765/heartbeat` every 30s
   - Server keeps a registry JSON
   - REST endpoint for handheld to query

5. **Email Improvements:**
   - Remove Tesseract dependency (use keyboard shortcuts only)
   - Support reading inbox (last 10 emails, summarize)
   - Smart reply composition (pass context to brain, draft reply)

---

## 8. Phase 3 — Handheld Device

**Goal:** A custom-built physical controller with buttons and a small screen that controls Bella remotely.

### Hardware Spec (Planned):
```
Microcontroller: ESP32 (WiFi + Bluetooth built-in)
Screen: Small OLED (128x64 or 128x128)
Buttons: 15 physical tactile buttons
  - D-pad: Up / Down / Left / Right
  - Center: OK / Select
  - Action buttons: A, B, X, Y (4)
  - Function: Menu, Back, Home (3)
  - Custom: Bella (dedicated Bella call button) (1)
  - Power: On/Off toggle (1)
Connectivity: 
  - Bluetooth Low Energy (BLE) → Phone
  - WiFi direct (when phone not needed)
Battery: LiPo 1000mAh (rechargeable via USB-C)
Case: 3D printed (designed later)
```

### Communication Flow:
```
Handheld (ESP32)
    │ BLE
    ▼
Phone (Android — custom app or Tasker automation)
    │ WiFi / Mobile Data
    ▼
Bella Server (Ubuntu) or Bella Laptop (Windows)
    │
    ▼
Execute task → send result back → display on handheld screen
```

### Handheld Screen Views:
1. **Device Status View** — which Bella instances are online
2. **Command View** — type or scroll to compose a command
3. **Response View** — Bella's text response on screen
4. **Quick Actions View** — pre-set buttons for common commands (WhatsApp, Gmail, Search)

---

## 9. Phase 4 — Memory, Multi-Account, Full Ecosystem

**Goal:** Bella remembers past sessions, learns user preferences, manages full account ecosystem.

### Features:
1. **Session Memory** — Bella remembers the last 10 sessions. *"Last time you asked me to play Harish Garg Maths. Want to continue where you left off?"*
2. **User Preferences** — learns which apps you use, what times you're active, your contact shortcuts
3. **Full Multi-Account** — ChatGPT, Claude, Gemini, Google all rotate automatically
4. **Calendar Awareness** — checks your calendar before suggesting tasks
5. **Proactive Suggestions** — *"You have a meeting in 30 minutes. Should I prepare a summary of the last email thread?"*
6. **Cross-Device Task Handoff** — start a task on handheld, continue on laptop

---

## 10. Tech Stack (Full, Evolved)

### Windows Dev Laptop (Current)
| Layer | Tool | Status |
|-------|------|--------|
| Voice Input | sounddevice + pyaudio | ✅ Working |
| STT | openai-whisper (small, CPU) | ✅ Working |
| Text Normalizer | core/normalizer.py | ❌ To Build |
| AI Brain | Ollama + Qwen 2.5 7B | ✅ Working |
| Web Search | duckduckgo-search (ddgs) | ✅ Working |
| Vision | UI-TARS 7B via Ollama | ⚠️ Slow/Timeout issues |
| Skill Router | core/skill_router.py | ✅ Working |
| Executor | pyautogui + pyperclip | ✅ Working |
| TTS | Piper TTS (en_US-amy) | ✅ Working |
| Security | cryptography (Fernet) | ✅ Working |
| OCR | pytesseract | ⚠️ Hardcoded path issue |
| Window Mgmt | pywin32 + psutil | ✅ Working |
| Hotkey | keyboard (Python) | ✅ Working |
| Screenshot | mss + Pillow | ✅ Working |
| Conversation Mode | — | ❌ To Build |
| Task Queue | — | ❌ To Build |
| Device Context | core/device_context.py | ❌ To Build |

### Ubuntu Server (Planned)
| Layer | Tool | Status |
|-------|------|--------|
| Browser Automation | Playwright (Python) + Chromium | ❌ To Build |
| WhatsApp Web | Playwright automation | ❌ To Build |
| Gmail Web | Playwright automation | ❌ To Build |
| Drive Access | Playwright automation | ❌ To Build |
| AI Brain | Ollama + Qwen 2.5 (CPU) | ❌ To Install |
| Task Queue | server/task_queue.py | ❌ To Build |
| Heartbeat Server | FastAPI (lightweight) | ❌ To Build |
| Account Manager | server/account_manager.py | ❌ To Build |

---

## 11. File Structure (Current)

```
d:\Bella\
├── bella.py                    # Main entry point
├── requirements.txt
├── .env                        # Encrypted credentials (git-ignored)
├── bella.key                   # Fernet key (git-ignored)
├── .gitignore
├── bella.log
│
├── core/
│   ├── __init__.py
│   ├── brain.py                # Qwen 2.5 7B planner
│   ├── executor.py             # pyautogui actions
│   ├── search.py               # DuckDuckGo search
│   ├── security.py             # Fernet encrypt/decrypt
│   ├── skill_router.py         # 3-layer shortcut system
│   ├── tts.py                  # Piper TTS
│   ├── vision.py               # UI-TARS screenshot + coords
│   ├── voice.py                # PTT + Whisper
│   ├── normalizer.py           # ❌ TO BUILD — STT text cleaner
│   └── device_context.py       # ❌ TO BUILD — mode detection
│
├── skills/
│   ├── __init__.py
│   ├── browser.py
│   ├── files.py
│   ├── gmail.py                # ⚠️ Tesseract path hardcoded
│   ├── notepad.py
│   ├── spotify.py
│   ├── whatsapp.py             # ⚠️ Contact-not-found bug
│   └── youtube.py
│
├── server/                     # ❌ TO BUILD — Ubuntu server mode
│   ├── __init__.py
│   ├── browser.py              # Playwright headless
│   ├── whatsapp_web.py
│   ├── gmail_web.py
│   ├── drive.py
│   ├── task_queue.py
│   ├── account_manager.py
│   └── heartbeat.py            # FastAPI heartbeat server
│
├── scripts/
│   ├── __init__.py
│   └── encrypt_credentials.py
│
├── piper/
│   ├── piper.exe
│   └── voices/
│       ├── en_US-amy-medium.onnx
│       └── en_US-amy-medium.onnx.json
│
└── documents/
    └── certificates/
```

---

## 12. Key Decisions Log

| Decision | Rationale | Date |
|----------|-----------|------|
| Qwen 2.5 7B over Mistral | Better JSON output, more deterministic at temp=0.1 | Phase 1 |
| Whisper on CPU (not GPU) | Saves all 8GB VRAM for UI-TARS | Phase 1 |
| duckduckgo-search over SearXNG | Eliminates Docker dependency, simpler setup | Phase 1 |
| Clipboard paste over pyautogui.write | Handles Unicode, avoids keyboard layout bugs | Phase 1 |
| Skill Router before UI-TARS | UI-TARS is 30–90s; shortcuts are instant. Keeps 90% of interactions fast | Phase 1 |
| Hardcoded skills are the priority | On server (no GPU), hardcoded is the only option. Invest in hardcoded first | Debugging Phase |
| Playwright for server mode | Headless Chromium + DOM selectors is more stable than pixel-based automation on Ubuntu | Planning |
| FastAPI for heartbeat server | Lightweight, fast, easy to query from handheld device | Planning |
| Phone as Bluetooth bridge | ESP32 alone may not have strong enough WiFi range indoors; phone relay is more reliable | Planning |

---

## 13. Glossary

| Term | Meaning |
|------|---------|
| **UI-TARS** | Vision-Language-Action model. Sees screenshots, outputs pixel coordinates for actions. Runs locally on GPU. |
| **Ollama** | Local LLM runtime. Hosts Qwen 2.5 and UI-TARS models at `localhost:11434`. |
| **Skill Router** | 3-layer system: tries hardcoded shortcut → LLM shortcut → UI-TARS vision. Avoids slow vision calls. |
| **PTT** | Push-To-Talk. F9 is held to record voice, released to transcribe. |
| **Piper TTS** | Local offline text-to-speech engine. Runs as a C++ binary. Female voice (Amy). |
| **Fernet** | Symmetric encryption (AES-128-CBC + HMAC-SHA256). Used for `.env` credentials. |
| **Full Mode** | Bella running on Dev Laptop (GPU available, all features enabled). |
| **Server Mode** | Bella running on Ubuntu server (no GPU, hardcoded-only automation via Playwright). |
| **Heartbeat** | Periodic ping each device sends to the server to indicate it is alive. |
| **Normalizer** | Post-STT text cleaner that fixes run-together words, punctuation artifacts from Whisper. |
| **Task Queue** | Async queue for long-running autonomous tasks. Runs in background, reports via WhatsApp. |
| **Account Rotation** | Automatically switching between Google/ChatGPT accounts when one hits its usage limit. |
| **Playwright** | Browser automation library for Python. Used in server mode for headless Chromium control. |
| **ESP32** | Microcontroller with built-in WiFi + Bluetooth. Powers the handheld device. |
| **Conversation Mode** | ChatGPT-live style interaction where Bella listens after responding, maintaining context across turns. |

---

*BELLA — Built for you. Runs for you. Stays with you.*  
*This document is the single source of truth. Update it after every bug fix, every decision, every new phase.*
