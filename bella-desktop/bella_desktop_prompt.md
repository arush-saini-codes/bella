# Bella Desktop App — AI Agent Prompt

Use this as the system/context prompt in Antigravity IDE when building the Bella desktop application.

---

## PROMPT

You are helping build "Bella Desktop" — a Windows desktop application for the Bella AI companion ecosystem. Bella is a personal AI assistant built by Arush. The intelligence (LLM brain, memory, Whisper transcription) all lives on a remote server. This desktop app is purely a client — it sends messages and audio to the server and displays responses.

### Project Location
`D:\Bella\bella-desktop\`

### Tech Stack
- Python 3.12+
- CustomTkinter for UI (modern dark theme)
- requests for HTTP calls to the server
- sounddevice + scipy for microphone recording
- PIL/Pillow for any image handling

### Dependencies (already installed or install with):
```
pip install customtkinter requests sounddevice scipy pillow
```

### Server Connection
The Bella server is a FastAPI app running on an Ubuntu laptop. Two URLs:
- Local (same WiFi): `http://192.168.1.48:8000`
- Funnel (anywhere): `https://arush-saini-vivobook-asuslaptop-x515ja-x515ja.tailcec657.ts.net`

The app should try local first (3s timeout), fall back to Funnel. Auto-reconnect every 30s if disconnected.

### Server API Endpoints

**Chat (main conversation):**
```
POST /chat/
Body: {"message": "text", "device_id": "laptop-app", "force_search": false}
Response: {"response": "Bella's reply", "provider": "Groq", "searched": false, "search_results": [], "persisted": "Remembered: arush.name=arush" or null, "error": null}
```

**Voice (audio → transcript → brain → reply, single call):**
```
POST /audio/
Multipart form: file=audio.wav, device_id="laptop-app", chat_response=true
Response: {"transcript": "what user said", "whisper": {"language": "en", "audio_duration": 3.2, "processing_time": 1.5}, "bella_response": "Bella's reply", "persisted": null, "error": null}
```

**Chat History:**
```
GET /chat/history?device_id=laptop-app&limit=50
Response: {"history": [{"role": "user"/"assistant", "content": "...", "timestamp": "...", "provider": "Groq"}], "count": N}

DELETE /chat/history?device_id=laptop-app
```

**Memories:**
```
GET /memories/                          → all current facts
GET /memories/about/{entity}            → facts about one person (e.g., "arush", "indu")
GET /memories/search?q=exam             → search across facts
```

**Notes:**
```
GET /notes/                             → list all notes
POST /notes/  body: {"title": "...", "body": "..."}  → create note
PUT /notes/{id}  body: {"title": "...", "body": "..."} → edit
DELETE /notes/{id}                      → soft-delete
```

**Server Health:**
```
GET /                                   → {"status": "Bella server is running", "version": "1.3.0"}
GET /server/stats                       → CPU, RAM, uptime, device count, etc.
```

### App Architecture

```
D:\Bella\bella-desktop\
├── main.py                 # Entry point
├── config.py               # Server URLs, device_id, load/save bella_config.json
├── api_client.py           # BellaAPI class — all HTTP calls
├── audio_recorder.py       # AudioRecorder class — mic capture → WAV
├── ui/
│   ├── app.py              # Main CTk window, sidebar + content area
│   ├── chat_panel.py       # Chat bubbles, text input, send button
│   ├── voice_button.py     # Click-to-record mic button
│   ├── sidebar.py          # Navigation: Chat, Memories, Notes, Settings
│   ├── memory_panel.py     # View/search memories by entity
│   ├── notes_panel.py      # List + view/edit/create notes
│   ├── settings_panel.py   # Server config, stats, clear history
│   └── styles.py           # Dark theme colors, fonts
├── assets/                 # Icons (optional)
└── bella_config.json       # Auto-generated config
```

### UI Requirements

1. **Window:** 1000x700, resizable, title "Bella — AI Companion"
2. **Theme:** Dark mode always. Colors:
   - Background: #1a1a2e
   - Surface: #16213e  
   - Accent/Bella cyan: #0f9fff
   - Text: #e0e0e0
   - Text dim: #7a7a8a
   - User message bubble: #0f9fff (with white text)
   - Bella message bubble: #2a2a4a (with light text)
3. **Layout:** Left sidebar (200px) + main content area
4. **Sidebar buttons:** Chat (default), Memories, Notes, Settings
5. **Status bar** at bottom: connection status dot (green/red), server name, last response time

### Chat Panel (Most Important)
- Scrollable message area with chat bubbles
- User messages right-aligned (accent color bg), Bella messages left-aligned (dark bg)
- Each message shows small timestamp below it
- Bella messages show provider name (Groq/Cerebras/SambaNova) in small text
- If response has `persisted` not null, show small "💾" indicator on that message
- If response has `searched` true, show small "🔍" indicator
- Text input at bottom: text field + Send button + Mic button
- Enter sends, Shift+Enter for newline
- Auto-scroll to bottom on new message
- Show typing indicator / loading spinner while waiting for server
- On first load, fetch GET /chat/history and populate existing messages

### Voice Button
- Mic icon button next to the text input
- Click once → starts recording (button turns red, shows "Recording...")
- Click again → stops recording, sends to server, shows "Transcribing..."
- Audio format: WAV, 16kHz, mono (16-bit PCM)
- On response: show transcript as user bubble, Bella's reply as her bubble
- The transcript bubble should have a small "🎤" indicator to show it came from voice

### Memory Panel
- Search bar at top
- Grouped by entity (arush, indu, darsh, etc.) in expandable sections
- Each fact: attribute name → value, with small "updated" timestamp
- Refresh button in top-right corner
- Read-only (memories are edited through conversation)

### Notes Panel
- Left column: list of note titles with dates
- Right column: selected note's content (title + body, editable)
- "New Note" button creates a blank note
- "Save" button calls PUT /notes/{id}
- "Delete" button calls DELETE /notes/{id} with confirmation
- Sync status shown per note

### Settings Panel
- Server URL fields (local + funnel) — editable, with "Test Connection" button
- Device ID field (defaults to "laptop-app")
- Server stats section showing: uptime, CPU%, RAM%, disk%, version
- "Clear Chat History" button with confirmation dialog
- "Refresh Stats" button

### Audio Recording Implementation
```python
import sounddevice as sd
import scipy.io.wavfile as wav
import numpy as np
import tempfile, os

class AudioRecorder:
    def __init__(self, sample_rate=16000):
        self.sample_rate = sample_rate
        self.recording = False
        self.frames = []
    
    def start(self):
        self.frames = []
        self.recording = True
        self.stream = sd.InputStream(
            samplerate=self.sample_rate,
            channels=1,
            dtype='int16',
            callback=self._callback
        )
        self.stream.start()
    
    def _callback(self, indata, frame_count, time_info, status):
        if self.recording:
            self.frames.append(indata.copy())
    
    def stop(self) -> str:
        self.recording = False
        self.stream.stop()
        self.stream.close()
        audio = np.concatenate(self.frames, axis=0)
        path = os.path.join(tempfile.gettempdir(), f"bella_voice_{int(time.time())}.wav")
        wav.write(path, self.sample_rate, audio)
        return path
```

### API Client Pattern
```python
import requests

class BellaAPI:
    def __init__(self):
        self.base_url = None
        self.device_id = "laptop-app"
        self.timeout = 15
        self.audio_timeout = 30
    
    def connect(self) -> bool:
        for url in [LOCAL_URL, FUNNEL_URL]:
            try:
                r = requests.get(f"{url}/", timeout=3)
                if r.status_code == 200:
                    self.base_url = url
                    return True
            except: pass
        return False
    
    def chat(self, message: str, force_search=False) -> dict:
        r = requests.post(f"{self.base_url}/chat/", json={
            "message": message,
            "device_id": self.device_id,
            "force_search": force_search
        }, timeout=self.timeout)
        return r.json()
    
    def send_audio(self, wav_path: str) -> dict:
        with open(wav_path, 'rb') as f:
            r = requests.post(f"{self.base_url}/audio/", files={
                "file": ("voice.wav", f, "audio/wav")
            }, data={
                "device_id": self.device_id,
                "chat_response": "true"
            }, timeout=self.audio_timeout)
        return r.json()
```

### Critical Rules
1. **All intelligence is on the server.** The app never calls LLM APIs directly.
2. **All API calls run in background threads** — never block the UI thread. Use threading.Thread for HTTP calls and use `root.after(0, callback)` to update UI from the main thread.
3. **Dark theme only.** Use CustomTkinter's dark mode: `customtkinter.set_appearance_mode("dark")`
4. **Handle disconnections gracefully.** Show status, retry, never crash.
5. **device_id is always "laptop-app"** so the server tracks this device's conversation history separately.
6. **WAV format for audio:** 16kHz, mono, 16-bit PCM. The server's Whisper accepts this natively.
7. **No browser dependencies.** This is a standalone desktop app, not Electron.

### Build Order (implement in this sequence)
1. `config.py` + `api_client.py` — get server connection working
2. `ui/styles.py` + `ui/app.py` + `ui/sidebar.py` — basic window with navigation
3. `ui/chat_panel.py` — text chat working end-to-end
4. `audio_recorder.py` + `ui/voice_button.py` — voice input working
5. `ui/memory_panel.py` — memory viewer
6. `ui/notes_panel.py` — notes manager
7. `ui/settings_panel.py` — settings and server stats
8. Test everything, polish, build .exe with PyInstaller
