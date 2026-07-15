# Bella Desktop App — Architecture Document

## Overview

Bella Desktop is a Windows desktop application that serves as the laptop interface for the Bella AI companion ecosystem. It connects to the Bella server (FastAPI on Ubuntu, reachable via local IP or Tailscale Funnel) and provides a clean chat interface with voice input, memory viewing, and notes management.

**This is a client only — all intelligence lives on the server.** The app sends messages/audio to the server and displays responses. No LLM calls, no Whisper, no SQLite on the client side.

---

## Tech Stack

- **Language:** Python 3.12+
- **UI Framework:** CustomTkinter (modern-looking Tkinter wrapper)
- **HTTP Client:** requests
- **Audio Recording:** sounddevice + scipy (for mic capture → WAV)
- **Packaging:** PyInstaller (to build bella.exe)
- **Config:** JSON file for server URL, device ID, preferences

## Install Dependencies

```
pip install customtkinter requests sounddevice scipy pillow
```

---

## Server Endpoints Used

All endpoints are on the Bella server. Base URL is either:
- Local: `http://192.168.1.48:8000`
- Funnel: `https://arush-saini-vivobook-asuslaptop-x515ja-x515ja.tailcec657.ts.net`

The app tries local first, falls back to Funnel automatically.

| Endpoint | Method | Purpose |
|----------|--------|---------|
| `/` | GET | Health check / connection test |
| `/chat/` | POST | Send text message, get brain response |
| `/chat/history` | GET | Load conversation history |
| `/chat/history` | DELETE | Clear conversation history |
| `/audio/` | POST | Send voice recording, get transcript + brain response |
| `/memories/` | GET | List all current memories |
| `/memories/about/{entity}` | GET | Facts about a specific person |
| `/memories/search` | GET | Search memories |
| `/notes/` | GET | List all notes |
| `/notes/` | POST | Create a note |
| `/notes/{id}` | PUT | Edit a note |
| `/notes/{id}` | DELETE | Soft-delete a note |
| `/server/stats` | GET | Server health info |

### Chat Request Format
```json
POST /chat/
{
    "message": "Hey Bella, what do you know about me?",
    "device_id": "laptop-app",
    "force_search": false
}
```

### Chat Response Format
```json
{
    "response": "Bella's reply text",
    "provider": "Groq",
    "searched": false,
    "search_results": [],
    "persisted": "Remembered: arush.phone_number=7976026932" or null,
    "error": null
}
```

### Audio Request Format
```
POST /audio/
Content-Type: multipart/form-data
- file: audio.wav (WAV file from mic recording)
- device_id: "laptop-app"
- chat_response: true
```

### Audio Response Format
```json
{
    "transcript": "What the user said",
    "whisper": {
        "language": "en",
        "language_probability": 0.98,
        "audio_duration": 3.2,
        "processing_time": 1.5
    },
    "bella_response": "Bella's reply",
    "persisted": null,
    "error": null
}
```

---

## Application Structure

```
D:\Bella\bella-desktop\
├── main.py                 # Entry point — launches the app
├── config.py               # Server URLs, device ID, preferences
├── api_client.py           # All HTTP calls to the server
├── audio_recorder.py       # Mic recording → WAV file
├── ui/
│   ├── app.py              # Main application window
│   ├── chat_panel.py       # Chat message display + input
│   ├── voice_button.py     # Hold-to-record voice button
│   ├── sidebar.py          # Navigation sidebar
│   ├── memory_panel.py     # View/search Bella's memories
│   ├── notes_panel.py      # View/create/edit notes
│   ├── settings_panel.py   # Server URL, preferences
│   └── styles.py           # Colors, fonts, theme constants
├── assets/
│   ├── bella_icon.ico      # App icon
│   └── mic_icon.png        # Microphone button icon
├── bella_config.json       # Auto-generated user config (server URL, etc.)
└── build.bat               # PyInstaller build script
```

---

## Module Responsibilities

### config.py
- Loads/saves `bella_config.json`
- Holds server URLs (local + funnel), device_id = "laptop-app"
- Auto-detect server: try local first, fall back to funnel

### api_client.py
- `BellaAPI` class wrapping all server calls
- `connect()` — tests local then funnel, returns base URL
- `chat(message, force_search=False)` → POST /chat/
- `send_audio(wav_path)` → POST /audio/
- `get_memories(entity=None)` → GET /memories/
- `search_memories(query)` → GET /memories/search
- `get_notes()` → GET /notes/
- `create_note(title, body)` → POST /notes/
- `get_history(limit=50)` → GET /chat/history
- `clear_history()` → DELETE /chat/history
- `get_server_stats()` → GET /server/stats
- All methods return parsed JSON, handle timeouts/errors gracefully

### audio_recorder.py
- `AudioRecorder` class
- `start_recording()` — begins capturing from default mic (16kHz, mono)
- `stop_recording()` → returns path to saved WAV file in temp directory
- Uses sounddevice for capture, scipy.io.wavfile for writing
- Records into a buffer, writes to WAV on stop

### ui/app.py — Main Window
- 1000x700 window, resizable
- Left sidebar (200px) with navigation buttons: Chat, Memories, Notes, Settings
- Main content area switches between panels based on sidebar selection
- Status bar at bottom showing: connection status, server latency, last provider used
- Title bar shows "Bella — AI Companion"

### ui/chat_panel.py — Chat Interface
- Scrollable message area showing conversation bubbles
  - User messages: right-aligned, accent color background
  - Bella messages: left-aligned, dark background
  - Each message shows timestamp, and for Bella messages, the provider name
  - If `persisted` is not null, show a small "💾 saved" indicator
  - If `searched` is true, show a small "🔍 web" indicator
- Text input bar at bottom with Send button
- Voice button (mic icon) next to Send — click to start recording, click again to stop and send
- Enter key sends message, Shift+Enter for newline
- Auto-scroll to newest message
- Loading indicator while waiting for server response
- On panel load, fetch /chat/history and display existing messages

### ui/voice_button.py — Voice Recording Button
- Mic icon button
- First click: starts recording, button turns red, shows "Recording..."
- Second click: stops recording, sends WAV to /audio/, shows "Transcribing..."
- Displays transcript in chat as user message, then Bella's reply
- Error handling: if recording fails, show error toast

### ui/memory_panel.py — Memory Viewer
- Top: search bar for filtering memories
- Entity tabs or sections: one section per entity (arush, indu, darsh, etc.)
- Each fact displayed as: attribute → value (with last updated timestamp)
- Refresh button to reload from server
- Read-only view (editing memories is done through conversation)

### ui/notes_panel.py — Notes Manager
- List of notes on the left (title + created date)
- Note content viewer/editor on the right
- "New Note" button — opens editor with title + body fields
- "Delete" button — soft-deletes (calls DELETE /notes/{id})
- "Refresh" button to reload from server
- Sync status indicator (synced/pending) per note

### ui/settings_panel.py — Settings
- Server URL (editable, with "Test Connection" button)
- Device ID (editable, defaults to "laptop-app")
- Server stats display (uptime, CPU, RAM, device count)
- "Clear Chat History" button with confirmation dialog

### ui/styles.py — Theme
- Dark theme by default (matches Bella's handheld aesthetic)
- Color constants:
  - Background: #1a1a2e
  - Surface: #16213e
  - Accent: #0f9fff (Bella cyan)
  - Text: #e0e0e0
  - Text dim: #7a7a8a
  - User message bg: #0f9fff
  - Bella message bg: #2a2a4a
  - Error: #ff4444
  - Success: #44ff44
- Font: Segoe UI on Windows, 13px body, 11px secondary

---

## Voice Recording Flow (Detailed)

1. User clicks mic button
2. `audio_recorder.start_recording()` begins capturing from default mic
3. Button UI changes to red "Recording..." state
4. User clicks again (or presses Escape to cancel)
5. `audio_recorder.stop_recording()` saves buffer to `%TEMP%/bella_voice_{timestamp}.wav`
6. WAV file sent via `api_client.send_audio(wav_path)`
7. Server transcribes with Whisper, sends through brain
8. Response displayed: transcript as user message bubble, Bella's reply as her bubble
9. Temp WAV file deleted

---

## Connection Handling

- On startup: try local IP → if fails, try Funnel URL → if both fail, show "Server offline" in status bar
- Reconnect check every 30 seconds in background thread
- All API calls have 15s timeout (30s for audio since Whisper takes time)
- On connection failure mid-use: show error toast, queue message for retry

---

## Building bella.exe

```bat
pip install pyinstaller
pyinstaller --onefile --windowed --icon=assets/bella_icon.ico --name=Bella main.py
```

Output: `dist/Bella.exe` — single file, double-click to launch.

---

## Future Additions (Not in V1)

- System tray icon with quick-chat popup
- Global hotkey (e.g., Win+B) to activate Bella from anywhere
- Drag-and-drop files for analysis
- Notification popups when server pushes alerts (Phase 12)
- Screenshot capture + send to Bella for visual analysis
