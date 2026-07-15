# BELLA
### *Personal AI Assistant*
#### Phase 1 — Architecture & Implementation Document

---

**Hardware:** i7 14th Gen HX | RTX 4060 | Windows 11 Home  
**Stack:** Whisper | Ollama | UI-TARS | SearXNG | Piper TTS | pyautogui  
**Version:** 1.0 — Project Start: 2026

---

## 1. Project Overview

Bella is a fully local, voice-controlled personal AI assistant that operates your computer the way a human would — by seeing the screen, deciding what to click or type, and executing multi-step tasks through natural spoken commands. She requires no API keys for operation, no cloud subscriptions, and no internet for the core brain. All processing happens on your machine.

### Core Philosophy

> - Everything runs locally. No data leaves your machine.
> - No API keys required for day-to-day usage.
> - Speak naturally — Bella understands goals, not commands.
> - Browser automation replaces API costs (ChatGPT, Gemini, Claude used as humans would).
> - Passwords and credentials encrypted in `.env` — decrypted only at moment of use.

---

## 2. Hardware & Operating Environment

| Specification | Value |
|---------------|-------|
| **CPU** | Intel Core i7 — 14th Generation HX |
| **GPU** | NVIDIA RTX 4060 (8GB VRAM) |
| **RAM** | 16+ GB (check exact amount) |
| **Storage** | 512GB+ SSD |
| **OS** | Windows 11 Home |
| **Network** | Always-on WiFi / LAN |
| **Primary Input** | Push-to-talk via keyboard shortcut |

### Why This Hardware Is Well-Suited

> - **RTX 4060** — runs Whisper (speech-to-text) at near real-time speed using CUDA.
> - **RTX 4060** — runs UI-TARS 7B vision model locally with acceptable inference speed.
> - **i7 14th Gen HX** — handles Ollama (Mistral 7B) on CPU if GPU is busy with UI-TARS.
> - **Always-on network** — SearXNG can search the web whenever Bella needs current info.

---

## 3. System Architecture

### 3.1 High-Level Pipeline

Every interaction with Bella follows this pipeline from voice input to physical action on screen:

| # | Step | Tool | Description |
|---|------|------|-------------|
| 1 | **Voice Capture** | `sounddevice / pyaudio` | Microphone is activated while push-to-talk key (F9) is held. Raw audio captured at 16kHz mono. |
| 2 | **Speech → Text** | `OpenAI Whisper (local)` | Audio passed to Whisper small/medium model running on RTX 4060 via CUDA. Converts spoken command to text string in ~0.5–1.5 seconds. |
| 3 | **Intent & Planning** | `Ollama + Mistral 7B` | Text command sent to Ollama. Mistral breaks it into a structured action plan (e.g., open browser → go to URL → search → click). If web search is needed, Mistral calls SearXNG tool. |
| 4 | **Web Search (if needed)** | `SearXNG (self-hosted)` | Ollama requests a web search. SearXNG queries DuckDuckGo/Google privately and returns results. If result is a URL it is passed to UI-TARS. If result is information, Bella writes it to Notepad. |
| 5 | **Screen Vision** | `UI-TARS 7B (local)` | UI-TARS receives the current action step + a screenshot. It outputs the exact screen coordinates to click or text to type. Runs on RTX 4060 VRAM. |
| 6 | **Physical Execution** | `pyautogui` | pyautogui moves the mouse to given coordinates, performs clicks, types text, scrolls, drags. This is how Bella physically interacts with any app. |
| 7 | **Feedback Loop** | `screenshot → UI-TARS` | After each action, a new screenshot is taken and passed back to UI-TARS. Loop continues until goal is complete or Bella asks for clarification. |
| 8 | **Voice Response** | `Piper TTS` | Bella confirms task completion (or asks a clarifying question) in a female voice using Piper TTS, a fast offline text-to-speech engine. |

---

### 3.2 Architecture Data Flow

```
USER VOICE INPUT (F9 held)
        |
        v
[WHISPER] ---- audio (16kHz) ----> text string
        |
        v
[OLLAMA / MISTRAL] ---- understands goal, creates step-by-step plan
        |                |
        |         [needs web info?]
        |                |
        |         [SEARXNG] --- searches privately --- returns URL or text
        |                |
        |         [URL?] --> pass to UI-TARS    [TEXT?] --> open Notepad + write
        |
        v
=== ACTION LOOP (repeats until task complete) ===
        |
  [SCREENSHOT] ---- current screen image
        |
  [UI-TARS 7B] ---- sees screenshot + current step --> outputs {x, y, action, text}
        |
  [PYAUTOGUI] ---- moves mouse, clicks, types, scrolls
        |
  [SCREENSHOT again] ---- did it work? --> back to UI-TARS
        |
        v
[PIPER TTS] ---- "Done! Opened Harish Garg, playing video 89." (female voice)
```

---

## 4. Phase 1 Feature Specifications

### 4.1 Voice Control

Bella listens only when you want her to — there is no always-on microphone or wake word in Phase 1.

| Feature | Detail |
|---------|--------|
| **Trigger** | Hold F9 key to activate microphone. Release to send command. |
| **Input** | Natural language — speak as you would to a human assistant. |
| **Engine** | OpenAI Whisper (small or medium model) running locally on RTX 4060. |
| **Language** | English (primary). Hindi support possible with Whisper large model later. |
| **Response** | Bella speaks back in a female voice (Piper TTS) to confirm or ask clarification. |
| **Noise handling** | Whisper is robust to background noise. No special mic required. |

#### Example Commands Bella Understands

> - "Open Harish Garg's YouTube channel and go to Mathematics 2 playlist, start video 89"
> - "Open WhatsApp and send a message to Mummy that I will be home by 8"
> - "Ask ChatGPT to write a Python function that sorts a list by second element"
> - "Search for the current gold price and tell me"
> - "Open my Downloads folder and find the file with resume in the name"

---

### 4.2 Computer Vision & Screen Control

UI-TARS is Bella's eyes. It sees your screen and decides where to click — without needing any special integration with apps, no APIs, no browser extensions.

- Takes a screenshot of your full screen at each step of a task.
- UI-TARS 7B model (running locally on RTX 4060) analyses the screenshot.
- Outputs exact pixel coordinates for mouse actions and text for keyboard input.
- Handles any application — browser, desktop app, file explorer, IDE, WhatsApp — anything visible on screen.
- Manages unexpected situations: loading screens, pop-ups, error dialogs, login prompts.
- Fuzzy app/file matching — if you say "open the resume file", Bella finds close matches and asks you to confirm if there are multiple.
- Action types supported: left click, right click, double click, drag, scroll, keyboard shortcut, type text.

---

### 4.3 Browser Automation

Bella can navigate any website as a human would — through the browser UI, not through APIs. This is how she uses ChatGPT, Gemini, YouTube, and any other website without paying for API access.

| Capability | How It Works |
|------------|--------------|
| **Open any website** | Bella opens your default browser, clicks address bar, types URL or site name. |
| **YouTube navigation** | Searches channel, opens it, finds playlist, scrolls to specific video number, plays it. |
| **Use ChatGPT** | Opens chat.openai.com, types your prompt, waits for response, copies/reads output. |
| **Use Gemini** | Opens gemini.google.com, types prompt, reads response — same principle. |
| **Use Claude** | Opens claude.ai, submits prompt, reads output back to you or acts on it. |
| **File downloads** | Clicks download buttons, monitors download completion, locates file. |
| **Multi-tab control** | Opens new tabs, switches between windows, closes tabs as needed. |

#### Google Account Management

Bella can switch between your Google accounts when needed. Credentials are handled as follows:

- Passwords stored in an encrypted `.env` file on your local machine.
- Decrypted only at the exact moment of use — never stored in plain text in memory longer than needed.
- If the password for an account is already saved in your browser, Bella will use the saved password directly — no `.env` access needed.
- Bella navigates to the Google account switcher, selects the target account, and proceeds.

---

### 4.4 Web Search (SearXNG — Fully Local)

Ollama (Bella's brain) can search the internet when it needs current or specific information before taking action. This search is handled by SearXNG — a self-hosted, private search engine running on your own machine.

| Aspect | Detail |
|--------|--------|
| **Engine** | SearXNG — self-hosted via Docker on `localhost:8888` |
| **Sources** | Queries DuckDuckGo, Google, Bing simultaneously — aggregated results. |
| **Privacy** | No search data sent to external services. All queries proxied through your local instance. |
| **URL result** | If search returns a URL, it is passed directly to UI-TARS to navigate. |
| **Info result** | If result is text information (prices, news, facts), Bella opens Notepad and writes it there for you to read. |
| **Trigger** | Ollama calls SearXNG automatically when it determines it needs current information. |

> **Output Channel — Notepad**  
> When Bella has information to show you (web search results, summaries, AI responses), she opens Windows Notepad and types the information there. A single Notepad window is maintained per session — results are appended with timestamps. This is the Phase 1 output channel. A proper Bella UI will replace this in Phase 2.

---

### 4.5 File & Document Management

Bella can locate, open, and work with files on your machine using natural language descriptions — you do not need to know the exact file name or path.

- Fuzzy file search — say "open my resume" and Bella searches for files matching that description.
- If multiple matches found — Bella lists them in Notepad and asks which one you mean.
- Bella can look inside folders to help identify the right file by content or name similarity.
- Commonly accessed folders: Downloads, Documents, Desktop, custom paths you define.
- Personal document store — you can save important files (Aadhaar, signature, certificates) in a designated Bella folder for fast retrieval.
- Bella can open files in the right application — PDFs in browser, images in viewer, code in VS Code.

---

### 4.6 Smart Brain — Ollama

Ollama is the reasoning engine that turns your spoken words into a structured plan. It runs entirely on your machine — no internet connection needed for the brain itself.

| Aspect | Detail |
|--------|--------|
| **Model** | Mistral 7B (recommended for balance of speed and intelligence on your hardware) |
| **Runs on** | CPU (i7 14th Gen) — leaves GPU free for UI-TARS and Whisper |
| **Role** | Understands your goal, breaks it into steps, decides when to search, when to ask |
| **Tool use** | Calls SearXNG when web info is needed. Can call other tools we add later. |
| **Clarification** | Asks you one focused question if the command is ambiguous — never guesses blindly. |
| **Cost** | Zero. Completely free. No API calls. No tokens billed. |

---

### 4.7 Privacy & Security

> **Security Model**
> - **LOCAL ONLY:** All AI models run on your hardware. No data sent to cloud.
> - **ENCRYPTED CREDENTIALS:** Google passwords stored in `.env` using Fernet symmetric encryption.
> - **DECRYPT-ON-USE:** Credentials decrypted only at the moment of login, cleared immediately after.
> - **NO LOGGING:** Bella does not log your commands, screen contents, or file names by default.
> - **OPEN SOURCE STACK:** Every component is open source and auditable.

#### Credential Storage — `.env` Structure

```bash
# .env file — all values AES/Fernet encrypted
GOOGLE_ACC1_EMAIL=<encrypted>
GOOGLE_ACC1_PASSWORD=<encrypted>
GOOGLE_ACC2_EMAIL=<encrypted>
GOOGLE_ACC2_PASSWORD=<encrypted>
BELLA_ENCRYPTION_KEY=<your_master_key>   # stored separately, never in .env
```

---

## 5. Complete Technology Stack

| Component | Tool / Library | Status | Notes |
|-----------|---------------|--------|-------|
| Voice Input | `sounddevice + pyaudio` | Phase 1 | Captures mic audio on F9 keypress |
| Speech-to-Text | `openai-whisper (local)` | Phase 1 | GPU accelerated via CUDA on RTX 4060 |
| AI Brain | `Ollama + Mistral 7B` | Phase 1 | Runs on CPU, free, fully local |
| Web Search | `SearXNG (Docker)` | Phase 1 | Self-hosted at localhost:8888 |
| Screen Vision | `UI-TARS 7B` | Phase 1 | Runs on RTX 4060, sees & clicks screen |
| Mouse/Keyboard | `pyautogui` | Phase 1 | Executes physical mouse and keyboard actions |
| Hotkey Listener | `keyboard (Python lib)` | Phase 1 | Detects F9 push-to-talk keypress |
| TTS Voice | `Piper TTS` | Phase 1 | Offline female voice, fast on CPU |
| Credential Encrypt | `cryptography (Fernet)` | Phase 1 | Encrypts `.env` credentials |
| Screenshot | `Pillow / mss` | Phase 1 | Fast screen capture between action steps |
| Bella UI | Custom interface | Phase 2 | Replaces Notepad as output channel |
| WhatsApp Control | `WhatsApp Desktop + UI-TARS` | Phase 2 | Full message management |
| Device Awareness | Custom heartbeat server | Phase 2 | Multi-device online status |
| Phone Access | Custom handheld device | Phase 3 | WiFi/Bluetooth custom hardware |

---

## 6. Setup & Installation Guide

Follow these steps in order. Each step must be completed before the next. All commands are for Windows 11 PowerShell (run as Administrator where noted).

---

### Step 1 — Install Python 3.11

Python 3.11 is required. Do not use 3.12+ as some ML libraries have compatibility issues.

1. Go to: https://www.python.org/downloads/release/python-3119/
2. Download "Windows installer (64-bit)"
3. During install: **CHECK "Add Python to PATH"**
4. Verify in PowerShell:

```powershell
python --version   # should show Python 3.11.x
```

---

### Step 2 — Install CUDA Toolkit (for GPU acceleration)

This enables Whisper and UI-TARS to use your RTX 4060 GPU.

1. Go to: https://developer.nvidia.com/cuda-downloads
2. Select: Windows > x86_64 > 11 > exe (local)
3. Download and install (large file, ~3GB)
4. Restart your computer after installation
5. Verify:

```powershell
nvidia-smi   # should show your RTX 4060 and CUDA version
```

---

### Step 3 — Install Ollama

1. Go to: https://ollama.com/download
2. Download and run the Windows installer
3. After install, open PowerShell and pull Mistral:

```powershell
ollama pull mistral
```

4. Test Ollama is working:

```powershell
ollama run mistral "Say hello in one sentence"
```

5. Ollama runs as a background service at `http://localhost:11434`

---

### Step 4 — Install Docker Desktop (for SearXNG)

1. Go to: https://www.docker.com/products/docker-desktop/
2. Download and install Docker Desktop for Windows
3. Enable WSL2 backend when prompted
4. Restart computer
5. Verify:

```powershell
docker --version
```

---

### Step 5 — Run SearXNG

This sets up your private local search engine.

1. Open PowerShell and run:

```powershell
docker pull searxng/searxng
docker run -d -p 8888:8080 --name searxng searxng/searxng
```

2. Open browser and go to: `http://localhost:8888`
3. You should see the SearXNG search interface — it is working.
4. To start SearXNG after reboots:

```powershell
docker start searxng
```

---

### Step 6 — Create Python Virtual Environment

1. Open PowerShell in your project folder:

```powershell
mkdir C:\Bella
cd C:\Bella
python -m venv bella_env
bella_env\Scripts\activate
```

You should see `(bella_env)` in your prompt. Always activate this before running Bella.

---

### Step 7 — Install Python Dependencies

Create a file called `requirements.txt` in `C:\Bella` with this content:

```text
# ── AUDIO & SPEECH ──────────────────────
openai-whisper
sounddevice
pyaudio
numpy

# ── KEYBOARD & MOUSE CONTROL ────────────
pyautogui
keyboard
Pillow
mss

# ── AI BRAIN (Ollama client) ─────────────
ollama
requests

# ── SECURITY & ENV ──────────────────────
cryptography
python-dotenv

# ── TEXT TO SPEECH ──────────────────────
# Piper TTS installed separately (see Step 8)

# ── UTILITIES ───────────────────────────
pywin32
psutil
```

Then install:

```powershell
pip install -r requirements.txt
```

For Whisper with GPU support:

```powershell
pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu121
pip install openai-whisper
```

---

### Step 8 — Install Piper TTS (Female Voice)

1. Go to: https://github.com/rhasspy/piper/releases
2. Download: `piper_windows_amd64.zip`
3. Extract to: `C:\Bella\piper\`
4. Download a voice model — recommended female English voice:

```bash
# Download from: https://huggingface.co/rhasspy/piper-voices
# Recommended: en_US-amy-medium.onnx + en_US-amy-medium.onnx.json
# Place both files in: C:\Bella\piper\voices\
```

5. Test Piper:

```powershell
echo "Hello, I am Bella." | C:\Bella\piper\piper.exe --model C:\Bella\piper\voices\en_US-amy-medium.onnx --output_file test.wav
# Play test.wav to hear the voice
```

---

### Step 9 — Install UI-TARS Desktop

1. Go to: https://github.com/bytedance/UI-TARS-desktop/releases
2. Download the latest Windows release (`.exe` installer)
3. Install and launch UI-TARS Desktop
4. In UI-TARS settings, select "Local Model" and choose the 7B model
5. Download the UI-TARS 7B model when prompted (approximately 4–5GB)
6. Verify it can see your screen by running a test task

---

### Step 10 — Setup `.env` File

1. Create `C:\Bella\.env` with your credentials:

```bash
# Run this Python script once to encrypt your passwords:
# python C:\Bella\scripts\encrypt_credentials.py
```

The `encrypt_credentials.py` script (provided in Bella codebase) will:

- Generate a master encryption key
- Ask you to enter each Google account email and password
- Encrypt them with Fernet symmetric encryption
- Write encrypted values to `.env`
- Save the master key to a separate file: `C:\Bella\bella.key`

> ⚠️ **Important Security Note**  
> Never commit `.env` or `bella.key` to Git.  
> Add both to your `.gitignore` immediately.  
> Keep `bella.key` backed up somewhere safe — without it, credentials cannot be decrypted.

---

## 7. Project File Structure

```
C:\Bella\
├── bella.py                  # Main entry point — starts Bella
├── requirements.txt          # Python dependencies
├── .env                      # Encrypted credentials (never commit)
├── bella.key                 # Master encryption key (never commit)
├── .gitignore
│
├── core\
│   ├── voice.py              # Push-to-talk + Whisper STT
│   ├── brain.py              # Ollama interface + task planning
│   ├── vision.py             # UI-TARS interface + screenshot loop
│   ├── executor.py           # pyautogui actions (click, type, scroll)
│   ├── search.py             # SearXNG web search tool
│   ├── tts.py                # Piper TTS voice output
│   └── security.py           # .env encryption/decryption
│
├── skills\
│   ├── youtube.py            # YouTube-specific navigation helpers
│   ├── browser.py            # General browser control
│   ├── files.py              # File search and management
│   ├── whatsapp.py           # WhatsApp Desktop control
│   └── notepad.py            # Notepad output channel
│
├── scripts\
│   └── encrypt_credentials.py  # One-time credential setup
│
├── piper\
│   ├── piper.exe
│   └── voices\
│       ├── en_US-amy-medium.onnx
│       └── en_US-amy-medium.onnx.json
│
└── documents\               # Personal files Bella can access
    ├── aadhaar.pdf
    ├── signature.png
    └── certificates\
```

---

## 8. Core Module Code Skeletons

*These are structural templates showing how each module is wired together. Full implementation follows in subsequent sessions.*

---

### 8.1 `bella.py` — Main Entry Point

```python
# bella.py — Bella's main loop
from core.voice import listen_for_command
from core.brain import plan_task
from core.vision import execute_with_vision
from core.tts import speak

def main():
    speak("Bella is ready. Hold F9 and speak your command.")
    while True:
        command = listen_for_command(hotkey="f9")
        if not command:
            continue
        speak(f"Got it. Working on: {command[:40]}")
        steps = plan_task(command)
        result = execute_with_vision(steps)
        speak(result.summary)

if __name__ == "__main__":
    main()
```

---

### 8.2 `core/voice.py` — Speech to Text

```python
# core/voice.py
import whisper, sounddevice, numpy as np, keyboard

model = whisper.load_model("small", device="cuda")  # GPU accelerated

def listen_for_command(hotkey="f9") -> str:
    """Hold hotkey to record. Release to transcribe."""
    audio_chunks = []
    print("Waiting for F9...")
    keyboard.wait(hotkey, suppress=True)  # wait for press
    print("Recording...")
    # Record while key is held
    with sounddevice.InputStream(samplerate=16000, channels=1) as stream:
        while keyboard.is_pressed(hotkey):
            chunk, _ = stream.read(1024)
            audio_chunks.append(chunk)
    audio = np.concatenate(audio_chunks).flatten()
    result = model.transcribe(audio, language="en")
    return result["text"].strip()
```

---

### 8.3 `core/brain.py` — Ollama Task Planner

```python
# core/brain.py
import ollama
from core.search import web_search

SYSTEM_PROMPT = """
You are Bella, a personal AI assistant that controls a Windows computer.
When given a task, output a JSON list of steps.
Each step: {"action": "click|type|navigate|search|open_app|write_notepad",
             "target": "description or URL or text",
             "value": "text to type if action is type"}
If you need current information, use action: "search".
"""

def plan_task(command: str) -> list:
    response = ollama.chat(
        model="mistral",
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": command}
        ]
    )
    steps = parse_steps(response["message"]["content"])
    # If any step is a search, execute it and insert result
    return resolve_search_steps(steps)
```

---

### 8.4 `core/security.py` — Credential Encryption

```python
# core/security.py
from cryptography.fernet import Fernet
from dotenv import load_dotenv
import os

def load_key() -> Fernet:
    with open("bella.key", "rb") as f:
        return Fernet(f.read())

def get_credential(env_key: str) -> str:
    """Decrypt a single credential on demand. Clears from memory after return."""
    load_dotenv()
    f = load_key()
    encrypted = os.getenv(env_key).encode()
    decrypted = f.decrypt(encrypted).decode()
    return decrypted  # caller must del this variable after use

def generate_key():
    """Run once to create bella.key"""
    key = Fernet.generate_key()
    with open("bella.key", "wb") as f:
        f.write(key)
```

---

## 9. Phase Roadmap

| Phase | Scope |
|-------|-------|
| **Phase 1 (NOW)** | Voice control, screen vision, browser automation, web search, file management, notepad output, security — on THIS laptop. |
| **Phase 2** | Bella UI (replaces notepad), WhatsApp full control (read/send/summarise), email automation, old laptop setup, multi-device awareness. |
| **Phase 3** | Custom handheld device (WiFi + Bluetooth + 4 buttons + screen), WhatsApp webhook interface, coding assistant, GitHub push automation. |
| **Phase 4** | Memory and context across sessions, multi-account juggling, full device ecosystem, Bella learns your preferences over time. |

---

*BELLA — Built for you. Runs for you. Stays with you.*
