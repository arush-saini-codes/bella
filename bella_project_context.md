# Bella — Personal AI Assistant
## Project Context & Onboarding Documentation

This document captures the comprehensive project context of Bella, a fully local, voice-controlled personal AI assistant. It serves as a self-contained guide for any AI assistant or developer to pick up, understand, and continue working on the codebase mid-way.

---

## 1. Project Overview

### What is Bella?
Bella is a fully local, voice-controlled personal AI assistant that operates a Windows computer exactly like a human would. She takes screenshots of the screen, reasons about what to click or type next, and performs actions using mouse and keyboard automation.

### Problem It Solves
Existing AI assistants require cloud APIs, subscription fees, internet-based vision services, or app-specific API keys. This raises privacy concerns (sending desktop data to external servers) and incurs recurring API costs.
Bella solves this by:
1. **Running 100% Locally:** Speech-to-text, reasoning, vision-to-coordinate mapping, and text-to-speech all execute on the user's local hardware. No data leaves the machine.
2. **Zero API Cost:** Web automation acts as the human interface. Instead of paying for search engine or ChatGPT APIs, Bella navigates the browser to perform searches and fetch info.
3. **App-Agnostic Interface:** By using computer vision (UI-TARS) to see the screen and pyautogui to interact, Bella can operate any application (browser, WhatsApp, Spotify, File Explorer, VS Code) without requiring specialized app-level APIs.

### End Goal
The final objective is a highly responsive, private companion that manages day-to-day computer tasks (playing music, checking emails, sending WhatsApp messages, researching facts, managing files) via natural voice commands, activated by a physical push-to-talk key.

---

## 2. Tech Stack

| Layer | Component / Library | Deployment / Config |
| :--- | :--- | :--- |
| **Core Runtime** | Python 3.11.x | Local virtual environment (`bella_env`) |
| **Audio Capture** | `sounddevice` + `pyaudio` | Captures 16kHz mono audio on hotkey hold |
| **Speech-to-Text** | `openai-whisper` (small model) | Configured in CPU mode to preserve GPU memory for vision |
| **AI Brain / Reasoning**| `Ollama` / `qwen2.5:7b` | Runs locally via Ollama service (`localhost:11434`) |
| **GUI Vision Model** | `Ollama` / `UI-TARS 7B` | Local model name: `hf.co/bartowski/UI-TARS-7B-DPO-GGUF` |
| **Screen Capture** | `mss` + `Pillow` | Takes primary monitor screenshots, scales, and encodes to base64 |
| **OS Automation** | `pyautogui` + `pyperclip` | Mouse clicking, dragging, typing (via clipboard copy/paste), and scrolling |
| **Hotkey Listener** | `keyboard` | Global F9 push-to-talk key listener |
| **Web Search** | `duckduckgo-search` (`ddgs`) | Scrapes query results locally (implemented as direct python library) |
| **Text-to-Speech** | `Piper TTS` (Windows binary) | Female voice model: `en_US-amy-medium.onnx` played via winsound/sounddevice |
| **OCR Utility** | `pytesseract` | OCR engine to verify Compose coordinates in Gmail (`Tesseract-OCR`) |
| **Security** | `cryptography` (Fernet) | AES-128-CBC + HMAC-SHA256 symmetric encryption for `.env` secrets |
| **OS Window Control** | `pywin32` + `psutil` | Handles window focusing, checking if apps are alive, and notepad piping |

---

## 3. System Architecture

Bella's pipeline runs in a loop triggered by voice input. The interaction begins when the user holds F9, speaks, and releases the key.

### Data Flow Diagram

```
                               +----------------------------------+
                               |     USER VOICE INPUT (PTT F9)    |
                               +----------------------------------+
                                                 |
                                                 v
                               +----------------------------------+
                               |    core/voice.py (Whisper CPU)   |
                               +----------------------------------+
                                                 | (Text command)
                                                 v
                               +----------------------------------+
                               |     core/brain.py (qwen2.5:7b)   | <---+ (Shortcut queries)
                               |  - Generates step-by-step plan   |     |
                               +----------------------------------+     |
                                        |                   |           |
                              (Search query)                |           |
                                        v                   |           |
                        +----------------------------+      |           |
                        | core/search.py (DDG/ddgs)  |      |           |
                        | - Fetches web results      |      |           |
                        | - Summarizes via Ollama    |      |           |
                        +----------------------------+      |           |
                                        |                   |           |
                             (Search result text/URL)       |           |
                                        +----> (Plan Steps) +           |
                                                    |                   |
                                                    v                   |
                               +----------------------------------+     |
                               |    core/vision.py Execution Loop |     |
                               +----------------------------------+     |
                                        |                   |           |
                                        |           (Checks shortcuts)  |
                                        |                   v           |
                                        |      +------------------------+
                                        |      |  core/skill_router.py  |
                                        |      |  Layer 1: Hardcoded    |
                                        |      |  Layer 2: AI brain ----+
                                        |      +------------------------+
                                        |                   |
                                        | (Vision Fallback) | (Shortcut found)
                                        v                   v
                        +--------------------------+  +-----------------+
                        |  Ollama (UI-TARS 7B GPU) |  |   pyautogui/    |
                        |  - Screenshot Analysis   |  |   pyperclip     |
                        |  - Scale Coordinates     |  |   Direct Keys   |
                        +--------------------------+  +-----------------+
                                        |                      |
                                        +---------->+<---------+
                                                    |
                                                    v
                                      +--------------------------+
                                      |     core/executor.py     |
                                      | - Mouse/Keyboard actions |
                                      +--------------------------+
                                                    |
                                                    v
                                      +--------------------------+
                                      |      Physical Screen     |
                                      +--------------------------+
                                                    | (TTS confirmation)
                                                    v
                                      +--------------------------+
                                      |    core/tts.py (Piper)   |
                                      +--------------------------+
```

### Module Breakdown

1. **`bella.py` (Main Entry Point):** Checks service availability on startup (Ollama, Piper, Search). Eagerly loads Whisper, runs the main infinite loop, captures the F9 keyboard shortcut, routes the resulting text, and handles speech output response.
2. **`core/voice.py` (Push-To-Talk & Whisper):** Employs the `keyboard` library to block until F9 is held down. Records audio in raw format, and transcribes the speech to text using local Whisper.
3. **`core/brain.py` (Brain/Reasoning Planner):** Prompted with a detailed context system prompt. Given a user command, it returns a JSON-formatted list of steps. Contains a dedicated parser for emails and handles search step resolutions.
4. **`core/vision.py` (Screenshot & UI-TARS Vision):** Captures screenshots as base64 JPEG data. Sends screenshot + instruction to the local UI-TARS model to get coordinates. It scales 0–1000 normalized coordinates output by UI-TARS to match the user's actual screen resolution.
5. **`core/executor.py` (pyautogui Executor):** Moves mouse, performs left/right/double clicks, types Unicode strings cleanly via clipboard copying to prevent keyboard layout bugs, presses keyboard shortcuts, and opens browser URLs and applications. Tracks the current URL and application in memory (`LAST_URL` / `LAST_APP`).
6. **`core/skill_router.py` (Skill Router):** Checks targets against application-specific hotkey shortcuts (YouTube, Spotify, browser navigation, WhatsApp, Gmail). This bypasses the slow UI-TARS vision call. If no hotkey matches, it calls the LLM brain to suggest a shortcut (Layer 2), falling back to UI-TARS vision (Layer 3) only if all shortcuts fail.
7. **`core/search.py` (Web Search Client):** Queries DuckDuckGo and formats the results. If the user wants facts/answers, it asks Qwen 2.5 to summarize and outputs to Notepad. If the query implies navigation (e.g. "go to YouTube"), it returns a URL step.
8. **`core/security.py` (Secrets Decryptor):** Implements symmetric Fernet encryption. Reads key from `bella.key` and decrypts environmental variables at execution time, deleting credentials from memory immediately after.
9. **`core/tts.py` (Piper TTS Voice):** Outputs speech by calling the local `piper.exe` binary in a subprocess, generating a temporary `.wav` file, and playing it back using Windows' native `winsound` player (or falling back to `sounddevice`).

---

## 4. Current State (Progress Report)

### Completed and Working Features
* **PtT Microphone (F9):** Blocks, records only when F9 is pressed, and releases recording correctly.
* **Local Speech-to-Text:** Whisper is running fast on CPU.
* **Brain Task Planner:** Ollama generates structured JSON step plans deterministically (using temperature=0.1).
* **Fernet Encryption:** Credential encryption setup script and dynamic environmental variable decryption.
* **Notepad Logging Channel:** Opens a single `Bella Notes` Notepad session and appends search summaries, fact listings, or duplicate file match options.
* **Skill Shortcuts (Skill Router):** Key combinations (such as `space` for Spotify play/pause, `k` for YouTube play, and `ctrl+l` for address bar) work flawlessly and instantly bypass vision analysis.
* **Application Routing:** Opens applications using Windows Start menu search (Win key + type app name + Enter) and opens URLs in the default browser.
* **Fuzzy File Search:** Recursively scans Downloads, Documents, Desktop, and the personal Bella directory. Lists duplicates in Notepad and opens a single file match using Windows association (`os.startfile`).
* **WhatsApp Desktop Automation:** Successfully automates sending text messages directly using keyboard control.
* **Gmail Automation:** Composes and sends mail using Tesseract OCR to locate the "Compose" button, using Tab navigation to fill inputs.

### Partially Working
* **Ollama UI-TARS Screen Vision:** Although fully integrated, coordinate prediction is slow. It takes ~30 to 90 seconds to run inference on the RTX 4060.
* **Ollama Vision Timeouts:** Due to slow local inference, vision calls occasionally crash or time out.

---

## 5. What's Remaining

### Phase 1 Remaining Tasks
* **UI-TARS Performance Tuning:** Optimize vision inference speed (quantization adjustments or GPU-specific context optimizations).
* **Error Recovery:** Make the vision loop more robust when UI-TARS fails to find coordinates (e.g., trying alternative scroll offsets or asking the user).

### Future Roadmap
* **Phase 2:**
  * Build a custom HTML/JS/CSS GUI to replace the basic Notepad interface.
  * Enable full WhatsApp message reading and summarizing.
  * Establish multi-device status checks (online heartbeat between laptops).
* **Phase 3:**
  * Build custom physical hardware (WiFi + Bluetooth handheld control pad with physical buttons).
  * Establish coding assistant extensions and local GitHub push tools.
* **Phase 4:**
  * Contextual memory persistence across different assistant sessions.

---

## 6. Key Decisions & Rationale

* **Decision: Qwen 2.5 7B instead of Mistral**
  * *Rationale:* The brain model was updated to `qwen2.5:7b` because it performs significantly better at generating structured JSON arrays and following syntax boundaries than Mistral 7B.
* **Decision: Running Whisper on CPU**
  * *Rationale:* Whisper small is loaded on CPU (`device="cpu"`) to save VRAM on the 8GB RTX 4060, leaving the GPU resources fully dedicated to the UI-TARS vision model.
* **Decision: Pre-Vision Shortcut routing (Skill Router)**
  * *Rationale:* Vision-language-action models are slow. By mapping common targets (like address bars or player controls) to keyboard shortcuts via `skill_router.py`, the system responds instantly in 90% of cases, reserving UI-TARS as a last-resort fallback.
* **Decision: Clipboard for typing (`pyperclip` + Ctrl+V)**
  * *Rationale:* Standard keyboard typing libraries (like `pyautogui.write()`) trigger incorrect keyboard layout mappings on certain Windows configurations and are slow. Pasting text through the system clipboard is faster and handles Unicode symbols reliably.
* **Decision: duckduckgo-search instead of SearXNG**
  * *Rationale:* The codebase was simplified by querying DuckDuckGo directly using the python `duckduckgo-search` library, eliminating the need to set up Docker for SearXNG in the initial setup phase.

---

## 7. Known Issues / Blockers

1. **Ollama UI-TARS Timeout Blocker:** Local vision model calls can take over 90 seconds, causing `requests.exceptions.Timeout` in `core/vision.py`.
2. **Gmail Tesseract OCR Dependency:** `skills/gmail.py` has a hardcoded path to Tesseract: `C:\Program Files\Tesseract-OCR\tesseract.exe`. If the user does not have this binary installed, OCR fails and falls back to shortcuts.
3. **PortAudio Mapping Issues:** Audio recording crashes if default inputs are unconfigured on Windows.

---

## 8. Folder & File Structure

```
d:\Bella\
├── bella.py                  # Main entry point (startup verification + PtT loop)
├── requirements.txt          # Python packages list
├── .env                      # AES-encrypted passwords & credentials (git-ignored)
├── bella.key                 # Fernet symmetric master key (git-ignored)
├── .gitignore                # Prevents credentials leak
├── bella.log                 # Runtime log file
│
├── core/                     # System modules
│   ├── __init__.py           
│   ├── brain.py              # Task planner (prompts qwen2.5:7b for JSON plans)
│   ├── executor.py           # Pyautogui actions (mouse, clipboard, URL launches)
│   ├── search.py             # DuckDuckGo search and LLM summarizer
│   ├── security.py           # Secret credential decryption wrapper (Fernet)
│   ├── skill_router.py       # Key mapping shortcuts to bypass UI-TARS
│   ├── tts.py                # Piper TTS wrapper (winsound WAV player)
│   ├── vision.py             # Screen capture base64 screenshot and UI-TARS query loop
│   └── voice.py              # Hotkey listener and Whisper CPU transcriber
│
├── skills/                   # Domain-specific automation skills
│   ├── __init__.py
│   ├── browser.py            # Tab control, zoom, and history management
│   ├── files.py              # fuzzy search, file opening, notepad output list
│   ├── gmail.py              # Pytesseract OCR compose + Tab mail compose
│   ├── notepad.py            # Windows notepad session writing integration
│   ├── spotify.py            # Spotify keyboard shortcut triggers
│   ├── whatsapp.py           # WhatsApp Desktop contact search & message send
│   └── youtube.py            # Playlist scroller, video play, speed control
│
├── scripts/                  # Utility scripts
│   ├── __init__.py
│   └── encrypt_credentials.py # CLI script to generate master key and encrypt secrets
│
├── piper/                    # Offline Text-To-Speech binary assets
│   ├── piper.exe             # Compiled C++ binary
│   └── voices/               # Amy voice package
│       ├── en_US-amy-medium.onnx
│       └── en_US-amy-medium.onnx.json
│
└── documents/                # User document directories accessed by files.py
    └── certificates/
```

---

## 9. Environment & Config

### Encryption Keys & Files
* **`bella.key`:** A 32-byte url-safe base64 key generated by `Fernet.generate_key()`. Placed in the project root. Without this, no credentials in `.env` can be read.
* **`.env`:** Stores the encrypted strings. Placed in the project root.

### Expected Env Variable Keys
* `GOOGLE_ACC1_EMAIL` (Encrypted value)
* `GOOGLE_ACC1_PASSWORD` (Encrypted value)
* `GOOGLE_ACC2_EMAIL` (Encrypted value)
* `GOOGLE_ACC2_PASSWORD` (Encrypted value)

*Any custom variable entered in `encrypt_credentials.py` will also be encrypted and appended here.*

---

## 10. Glossary & Domain Terms

* **UI-TARS:** An open-source Vision-Language-Action (VLA) model designed to analyze screenshots and output screen-pixel actions. Coordinates are output on a 0–1000 scale.
* **Ollama:** A lightweight service for executing large language models locally.
* **Piper TTS:** A fast, local neural text-to-speech engine running as a C++ binary.
* **PTT (Push-To-Talk):** Activating recording only while holding a specific physical key (F9), preventing always-on background mic eavesdropping.
* **Skill Router:** Interceptor logic that handles click targets with keyboard shortcuts instead of passing them to vision, reducing execution latency.
* **Winsound:** Windows-native wave file playing API.
