# Bella Desktop — Full UI Rebuild + Bug Fixes

## Overview

The current CustomTkinter UI looks dated and can't achieve modern design quality. We're rebuilding the frontend using **pywebview** — a Python library that opens a native desktop window rendering HTML/CSS/JS inside it. This gives us full web-level design control (like Gemini's clean, spacious UI) while still being a desktop app with mic access and no browser tab.

The Python backend layer (api_client.py, audio_recorder.py, config.py) stays mostly the same — only bug fixes. The entire `ui/` folder gets replaced with a single HTML/CSS/JS frontend that communicates with Python through pywebview's JS↔Python bridge.

Install pywebview first:
```
pip install pywebview
```

---

## PROJECT STRUCTURE (after rebuild)

```
D:\Bella\bella-desktop\
├── main.py                  # Entry point — launches pywebview window
├── config.py                # Server URLs, device ID (keep existing, fix bugs)
├── api_client.py            # BellaAPI class (keep existing, fix bugs)
├── audio_recorder.py        # Mic capture (keep existing)
├── bridge.py                # NEW — pywebview JS↔Python bridge (exposes API to frontend)
├── frontend/
│   ├── index.html           # Single-page app — all panels in one file
│   ├── styles.css           # Gemini-inspired dark theme
│   └── app.js               # Frontend logic — API calls via pywebview bridge, UI updates
├── bella_config.json        # Auto-generated config
└── assets/                  # Icons (optional)
```

The old `ui/` folder with all the CustomTkinter files is no longer used. Delete or ignore it.

---

## BUG FIXES IN EXISTING PYTHON FILES

### api_client.py fixes:
1. **Increase chat timeout to 45 seconds** — forget/remember commands trigger LLM extraction on the server which can take 20+ seconds. Also increase audio timeout to 60 seconds.
2. **All methods must return consistent error format** — on exception, return `{"error": str(e)}` instead of crashing. Every method wraps its logic in try/except.
3. **Add a `get_all_memories()` method** that calls `GET /memories/?include_superseded=false` and returns the response.
4. **Add a `get_memories_about(entity)` method** that calls `GET /memories/about/{entity}`.

### config.py fixes:
1. Make sure `load_config()` returns defaults if `bella_config.json` doesn't exist yet (no crash on first run).

### audio_recorder.py:
1. No changes needed, but verify it saves 16kHz mono int16 WAV files correctly.

---

## NEW FILE: bridge.py

This is the pywebview JS↔Python bridge. It exposes Python methods that JavaScript can call.

```python
import webview
import json
import threading
import time
import os
import tempfile
from api_client import BellaAPI
from audio_recorder import AudioRecorder
from config import load_config, save_config

class BellaBridge:
    """
    Exposed to JavaScript via pywebview. JS calls these methods like:
    window.pywebview.api.send_message("hello")
    """
    def __init__(self):
        self.api = BellaAPI()
        self.recorder = AudioRecorder()
        self.config = load_config()
        self._connected = False
    
    def connect(self) -> str:
        """Connect to server. Returns JSON string with connection status."""
        result = self.api.connect()
        self._connected = result
        return json.dumps({
            "connected": result,
            "url": self.api.base_url or "none",
            "mode": "local" if self.api.base_url and "192.168" in self.api.base_url else "funnel"
        })
    
    def send_message(self, message: str, force_search: bool = False) -> str:
        """Send a chat message. Returns JSON string with response."""
        result = self.api.chat(message, force_search=force_search)
        return json.dumps(result)
    
    def get_history(self, limit: int = 50) -> str:
        """Get chat history. Returns JSON string."""
        result = self.api.get_history(limit=limit)
        return json.dumps(result)
    
    def clear_history(self) -> str:
        """Clear chat history."""
        result = self.api.clear_history()
        return json.dumps(result)
    
    def get_memories(self) -> str:
        """Get all current memories."""
        result = self.api.get_all_memories()
        return json.dumps(result)
    
    def search_memories(self, query: str) -> str:
        """Search memories."""
        result = self.api.search_memories(query)
        return json.dumps(result)
    
    def get_notes(self) -> str:
        """Get all notes."""
        result = self.api.get_notes()
        return json.dumps(result)
    
    def create_note(self, title: str, body: str) -> str:
        """Create a new note."""
        result = self.api.create_note(title, body)
        return json.dumps(result)
    
    def update_note(self, note_id: int, title: str, body: str) -> str:
        """Update an existing note."""
        result = self.api.update_note(note_id, title, body)
        return json.dumps(result)
    
    def delete_note(self, note_id: int) -> str:
        """Delete a note."""
        result = self.api.delete_note(note_id)
        return json.dumps(result)
    
    def get_server_stats(self) -> str:
        """Get server health stats."""
        result = self.api.get_server_stats()
        return json.dumps(result)
    
    def start_recording(self) -> str:
        """Start mic recording."""
        try:
            self.recorder.start()
            return json.dumps({"status": "recording"})
        except Exception as e:
            return json.dumps({"error": str(e)})
    
    def stop_and_send_recording(self) -> str:
        """Stop recording and send to server for transcription + brain response."""
        try:
            wav_path = self.recorder.stop()
            file_size = os.path.getsize(wav_path)
            if file_size < 1000:
                return json.dumps({"error": "Recording too short"})
            result = self.api.send_audio(wav_path)
            # Cleanup temp file
            try:
                os.remove(wav_path)
            except:
                pass
            return json.dumps(result)
        except Exception as e:
            return json.dumps({"error": str(e)})
    
    def is_connected(self) -> str:
        """Check if we're connected to the server."""
        return json.dumps({"connected": self._connected, "url": self.api.base_url})
    
    def get_config(self) -> str:
        """Get current config."""
        return json.dumps(self.config)
```

---

## NEW FILE: main.py (replace existing)

```python
import webview
import os
import sys
from bridge import BellaBridge

def main():
    bridge = BellaBridge()
    
    # Connect to server on startup
    bridge.connect()
    
    frontend_dir = os.path.join(os.path.dirname(__file__), "frontend")
    index_path = os.path.join(frontend_dir, "index.html")
    
    window = webview.create_window(
        "Bella — AI Companion",
        url=index_path,
        js_api=bridge,
        width=1100,
        height=750,
        min_size=(800, 600),
        background_color="#1a1a2e",
    )
    
    webview.start(debug=False)

if __name__ == "__main__":
    main()
```

---

## FRONTEND DESIGN REQUIREMENTS

The frontend is a single-page app (index.html + styles.css + app.js). It should look clean, modern, and spacious — inspired by Google Gemini's chat interface.

### Design Language (Gemini-inspired):
- **Spacious:** Generous padding and margins everywhere. Nothing cramped.
- **Clean typography:** System font stack (`-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif`), large readable sizes (15-16px body).
- **Subtle depth:** Very subtle shadows and borders, not harsh boxes.
- **Smooth transitions:** CSS transitions on hover/focus/panel switch (200ms ease).
- **Minimal decoration:** No heavy borders, no bright outlines. Use spacing and subtle background changes to separate content.

### Color Palette (Dark Theme):
```css
:root {
    --bg-primary: #0f0f1a;          /* deepest background */
    --bg-secondary: #1a1a2e;        /* panels, cards */
    --bg-tertiary: #252540;         /* input fields, hover states */
    --bg-hover: #2a2a4a;            /* hover on interactive elements */
    --accent: #0f9fff;              /* Bella blue — buttons, links, active states */
    --accent-soft: #0f9fff22;       /* very subtle accent tint for backgrounds */
    --accent-hover: #3db8ff;        /* lighter accent for hover */
    --text-primary: #e8e8f0;        /* main text */
    --text-secondary: #8888a0;      /* secondary/meta text */
    --text-dim: #555570;            /* very dim text, timestamps */
    --user-bubble: #0f9fff;         /* user message background */
    --user-bubble-text: #ffffff;    /* user message text */
    --bella-bubble: #1e1e38;        /* Bella message background */
    --bella-bubble-text: #e0e0f0;   /* Bella message text */
    --border: #2a2a40;              /* subtle borders */
    --error: #ff5555;
    --success: #55cc55;
    --shadow: 0 2px 12px rgba(0, 0, 0, 0.3);
}
```

### Layout:
```
┌─────────────────────────────────────────────────┐
│  Sidebar (220px)  │  Main Content Area          │
│                   │                             │
│  ✦ Bella          │  (Chat / Memories / Notes   │
│                   │   / Settings — one visible  │
│  ○ Chat           │   at a time)                │
│  ○ Memories       │                             │
│  ○ Notes          │                             │
│  ○ Settings       │                             │
│                   │                             │
│  ● Connected      │                             │
│  Local · v1.3.0   │                             │
└─────────────────────────────────────────────────┘
```

### Sidebar:
- Fixed 220px width, full height
- Background: var(--bg-secondary)
- "✦ Bella" branding at top with accent color, 24px font, 32px top padding
- Nav items: icon + label, 48px height, 16px left padding
- Active item: accent-colored left border (3px), subtle accent background tint
- Hover: bg changes to var(--bg-hover) with smooth transition
- Bottom section: connection status dot (green/red, 8px circle) + "Local · v1.3.0" text in dim color
- Icons: use simple emoji or Unicode symbols: 💬 Chat, 🧠 Memories, 📝 Notes, ⚙️ Settings

### Chat Panel:
- Takes full height of content area
- Messages area: scrollable, flex column, messages aligned to bottom (like Gemini — newest at bottom, scrolls up for history)
- **User messages:** right-aligned, max-width 65%, rounded corners (18px), accent background, white text, 14px padding inside, small timestamp below in dim text
- **Bella messages:** left-aligned, max-width 75%, rounded corners (18px), dark bg, light text. Show provider name in tiny dim text below. If `persisted` not null, show tiny "💾" next to timestamp. If `searched` is true, show "🔍". If message came from voice, show "🎤" on the user bubble.
- **Input area:** fixed at bottom, background var(--bg-secondary), 60px height, with:
  - Text input: rounded (24px radius), dark background (--bg-tertiary), light text, placeholder "Message Bella...", auto-grows up to 3 lines
  - Send button: accent circle (40px), white arrow icon or "→", only visible when input has text
  - Mic button: circle (40px), subtle bg, mic emoji "🎤", turns red with pulse animation while recording
- **Loading state:** when waiting for response, show 3 animated dots below the last user message
- **On first load:** call `window.pywebview.api.get_history(50)` and populate existing messages
- **Enter sends, Shift+Enter for newline**
- **Auto-scroll to bottom on new message**

### Memory Panel:
- Clean, spacious layout
- Search bar at top: rounded input field with search icon, full width minus padding
- Refresh button: subtle icon button top-right
- Content: grouped by entity
  - Entity header: capitalized name (e.g., "ARUSH"), accent color, 18px font, with a thin horizontal divider below
  - Facts listed as rows: attribute in dim text (left), value in bright text (right), like a key-value table
  - Subtle card background per entity group (--bg-tertiary) with rounded corners and padding
  - Small "Updated: Jun 24" timestamp in very dim text per fact
- If no memories, show centered empty state: "No memories yet. Chat with Bella to build her knowledge."

### Notes Panel:
- Split view: note list (280px left panel) + editor (right)
- Note list:
  - Each note: title (bold) + date below (dim), 60px height, hover highlight
  - Selected note: accent left border + subtle bg tint
  - "+ New" button at top of list, accent color
- Editor:
  - Title field: large font (20px), no border, just a clean text field
  - Body: textarea, full remaining height, clean monospace-ish font, subtle border on focus only
  - "Save" button: accent, top-right
  - "Delete" button: red/subtle, next to save
  - Delete shows a confirmation modal (not a tkinter dialog — a proper HTML modal overlay)
- If no note selected, show centered: "Select a note or create a new one"

### Settings Panel:
- Clean form layout with generous spacing
- **Server Connection section:**
  - Local URL field (editable, rounded input)
  - Funnel URL field (editable, rounded input)
  - Device ID field
  - "Test Connection" button — on click, shows ✅ or ❌ result with animation
  - "Save Settings" button
- **Server Stats section:** card-style container
  - Grid layout: Version, Uptime, CPU, RAM, Disk, Devices — each in its own small stat card
  - Stat cards: label on top (dim, small), value below (bright, larger)
  - "Refresh" button
- **Danger Zone section:** (at bottom, subtle red border)
  - "Clear Chat History" button — opens confirmation modal

---

## app.js — Key Patterns

### Calling Python from JS:
```javascript
// pywebview exposes the bridge as window.pywebview.api
async function sendMessage(text) {
    const resultJson = await window.pywebview.api.send_message(text);
    const result = JSON.parse(resultJson);
    if (result.error) {
        showError(result.error);
    } else {
        addBellaMessage(result.response, result.provider, result.searched, result.persisted);
    }
}
```

### Wait for pywebview to be ready:
```javascript
window.addEventListener('pywebviewready', function() {
    // Now safe to call window.pywebview.api.*
    initApp();
});
```

### Panel switching:
```javascript
function showPanel(name) {
    document.querySelectorAll('.panel').forEach(p => p.classList.remove('active'));
    document.getElementById(`panel-${name}`).classList.add('active');
    
    document.querySelectorAll('.nav-item').forEach(n => n.classList.remove('active'));
    document.querySelector(`[data-panel="${name}"]`).classList.add('active');
    
    // Load data when panel becomes visible
    if (name === 'memories') loadMemories();
    if (name === 'notes') loadNotes();
    if (name === 'settings') loadServerStats();
}
```

### Voice recording:
```javascript
let isRecording = false;

async function toggleRecording() {
    if (!isRecording) {
        const result = JSON.parse(await window.pywebview.api.start_recording());
        if (!result.error) {
            isRecording = true;
            updateMicButton(true); // red, pulsing
        }
    } else {
        updateMicButton(false); // back to normal
        showTypingIndicator("Transcribing...");
        const result = JSON.parse(await window.pywebview.api.stop_and_send_recording());
        hideTypingIndicator();
        isRecording = false;
        
        if (result.error) {
            showError(result.error);
        } else {
            addUserMessage(result.transcript, { voice: true });
            addBellaMessage(result.bella_response, null, false, result.persisted);
        }
    }
}
```

---

## IMPORTANT NOTES:
1. All pywebview API calls are **async** — they return Promises in JS. Always use `await` or `.then()`.
2. The Python bridge methods return **JSON strings**, not objects. Always `JSON.parse()` the result in JS.
3. pywebview runs the HTML from a local file, not a server. Use relative paths for CSS/JS.
4. For the loading dots animation, use pure CSS `@keyframes`.
5. The mic button pulse animation should be CSS: `@keyframes pulse { 0% { box-shadow: 0 0 0 0 rgba(255,0,0,0.4); } 100% { box-shadow: 0 0 0 15px rgba(255,0,0,0); } }`
6. Make the HTML semantic and accessible — use proper headings, labels, buttons.
7. All panels exist in the DOM at once, visibility toggled via CSS class `.active` with `display: none / flex`.
8. Scrollable areas: use `overflow-y: auto` with custom scrollbar styling (thin, dark, accent thumb).
