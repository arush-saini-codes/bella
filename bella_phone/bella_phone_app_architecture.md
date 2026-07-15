# Bella Phone App — Flutter Build Document
## Complete Context for Coding Agent (Claude Code)

---

## PROJECT OVERVIEW

Bella is a personal AI companion ecosystem built by a university student. It consists of:

1. **Server** — FastAPI + SQLite on an always-on Ubuntu laptop, reachable via Tailscale Funnel
2. **Handheld device** — ESP32-S3 with a 320x240 TFT touchscreen (a pocket terminal)
3. **Desktop app** — pywebview (Python + HTML/CSS/JS) with Chat, Memories, Notes, Files, Settings tabs
4. **Phone app** — **THIS IS WHAT YOU ARE BUILDING** — Flutter app for Samsung S23

The phone app connects to the same server as everything else. All endpoints already exist and are tested.

---

## PROJECT SETUP

Create a new Flutter project at `D:\Bella\bella-phone\`:

```bash
cd D:\Bella
flutter create bella_phone --org com.bella
```

Then rename/move to `D:\Bella\bella-phone` if needed. The app targets **Android only** (Samsung Galaxy S23, Android 13+). No iOS needed.

Minimum SDK: Android API 26 (Android 8.0)

---

## SERVER CONNECTION

**Base URL:** `https://arush-saini-vivobook-asuslaptop-x515ja-x515ja.tailcec657.ts.net`

This is a Tailscale Funnel HTTPS URL — accessible from anywhere with internet. No VPN or special auth needed. All endpoints return JSON.

The app should have this URL configurable (stored in shared preferences) so it can be changed later, but default to the above.

---

## APP STRUCTURE — 5 TABS

Bottom navigation bar with 5 tabs:

### Tab 1: Chat
Talk to Bella AI. Full conversation interface with message bubbles, text input, send button.

**Endpoints:**

`POST /chat/`
```json
// Request body:
{
  "message": "hello bella",
  "device_id": "bella-phone"
}

// Response:
{
  "response": "Hey Arush! How can I help you?",
  "intent": "conversation",
  "memory_stored": false
}
```

`GET /chat/history?device_id=bella-phone&limit=50`
```json
// Response:
{
  "history": [
    {
      "id": 1,
      "device_id": "bella-phone",
      "user_message": "hello",
      "assistant_response": "Hey!",
      "intent": "conversation",
      "timestamp": "2026-06-29T12:00:00"
    }
  ]
}
```

**UI requirements:**
- Dark theme (deep navy/black background, cyan/teal accent — hex #00BCD4 or similar)
- Message bubbles: user on right (accent color), Bella on left (dark gray)
- Text input bar at bottom with send button
- Auto-scroll to latest message
- Load history on tab open (most recent 50 messages)
- Show loading indicator while waiting for response
- Messages should persist visually even when switching tabs

---

### Tab 2: Memories
View Bella's memory system (entity-attribute-value triples). Read-only display — memories are created automatically during chat when the user shares facts.

**Endpoints:**

`GET /memories/?include_superseded=false`
```json
// Response:
{
  "memories": [
    {
      "id": 1,
      "entity": "arush",
      "attribute": "name",
      "value": "Arush Saini",
      "confidence": 0.95,
      "source_message": "my name is Arush Saini",
      "created_at": "2026-06-20T10:00:00",
      "superseded": false
    }
  ]
}
```

`GET /memories/about/{entity}`
```json
// Response — same format, filtered to one entity
```

**UI requirements:**
- Group memories by entity (e.g., "arush", "indu")
- Each entity is a card/section showing its attributes
- Each memory shows: attribute → value, with small text for confidence and timestamp
- Pull-to-refresh to reload
- Search/filter bar at top (filter by entity name)

---

### Tab 3: Notes
Create, view, and manage notes. Full CRUD.

**Endpoints:**

`GET /notes/?include_deleted=false`
```json
// Response:
{
  "notes": [
    {
      "id": 1,
      "title": "Meeting notes",
      "content": "Discussed project timeline...",
      "created_at": "2026-06-28T14:00:00",
      "updated_at": "2026-06-28T14:30:00",
      "deleted": false,
      "synced": true
    }
  ]
}
```

`POST /notes/`
```json
// Request:
{
  "title": "New note",
  "content": "Note content here"
}

// Response:
{
  "id": 2,
  "title": "New note",
  "content": "Note content here",
  "created_at": "2026-06-29T12:00:00",
  "updated_at": "2026-06-29T12:00:00",
  "deleted": false,
  "synced": true
}
```

`PUT /notes/{id}`
```json
// Request:
{
  "title": "Updated title",
  "content": "Updated content"
}
```

`DELETE /notes/{id}`
```json
// Response:
{"status": "deleted", "id": 1}
```

**UI requirements:**
- List view showing all notes (title + first line of content + date)
- Floating action button (+) to create new note
- Tap a note to open full view/edit screen
- Swipe to delete (with confirmation)
- Pull-to-refresh

---

### Tab 4: Files
Upload, browse, download, and delete files on the server. View images inline.

**Endpoints:**

`GET /files/`
```json
// Response:
{
  "files": [
    {"filename": "photo.jpg", "size": 170570, "modified": 1782716080.17}
  ],
  "count": 1
}
```

`POST /files/upload`
- Multipart form data with field `file`
- Response: `{"status": "uploaded", "filename": "photo.jpg", "size": 170570, "path": "..."}`

`GET /files/download/{filename}`
- Returns raw file bytes

`GET /files/thumbnail/{filename}?width=320&height=240`
- Returns a resized baseline JPEG thumbnail (small, fast to load)
- Use this for image previews in the list and for viewing images

`DELETE /files/{filename}`
- Response: `{"status": "deleted", "filename": "photo.jpg"}`

**UI requirements:**
- Grid or list view of files
- Image files show thumbnail preview (use `/files/thumbnail/{filename}?width=200&height=200` for list thumbnails)
- Tap an image to view it full-screen (use `/files/thumbnail/{filename}?width=1080&height=1920` for full view)
- Upload button — opens native file picker (camera, gallery, or file manager)
- Delete with confirmation dialog
- Show file size formatted (KB, MB)
- Non-image files show icon + filename + size

---

### Tab 5: Hardware
Minimal placeholder showing handheld device status. This will be expanded in future phases.

**Endpoints:**

`GET /devices/`
```json
// Response:
{
  "devices": [
    {
      "device_id": "bella-handheld",
      "last_seen": "2026-06-29T12:30:00",
      "status": "online",
      "ip_address": "192.168.1.33"
    }
  ]
}
```

`GET /devices/bella-handheld/stats`
```json
// Response:
{
  "device_id": "bella-handheld",
  "total_heartbeats": 1547,
  "first_seen": "2026-06-25T10:00:00",
  "last_seen": "2026-06-29T12:30:00",
  "uptime_hours": 98.5
}
```

**UI requirements:**
- Show device card for "Bella Handheld V2"
- Green/red indicator for online/offline (online = last_seen within 60 seconds)
- Show last seen time, total heartbeats, uptime
- "Coming in Phase 9+" subtitle text at bottom
- If no devices found, show "No devices connected" placeholder

---

## DESIGN LANGUAGE

The app should match the existing Bella ecosystem aesthetic:

- **Theme:** Dark mode only (no light mode toggle needed)
- **Background:** Deep navy/charcoal (#0D1117 or #1A1A2E)
- **Surface/Cards:** Slightly lighter (#161B22 or #1E2A3A)
- **Accent color:** Cyan/Teal (#00BCD4 or #03DAC6)
- **Text primary:** White (#FFFFFF)
- **Text secondary:** Gray (#8B949E)
- **Error/Delete:** Red (#F85149)
- **Success:** Green (#3FB950)
- **Font:** System default (Roboto on Android)
- **Border radius:** 12px for cards, 20px for message bubbles
- **Bottom nav bar:** Dark background with accent color for selected tab icon

The app should feel clean, spacious, and modern — similar to Gemini or ChatGPT's mobile interface but with the dark navy Bella branding.

---

## DEPENDENCIES (pubspec.yaml)

```yaml
dependencies:
  flutter:
    sdk: flutter
  http: ^1.2.0           # HTTP requests to server
  shared_preferences: ^2.2.0  # Store server URL, settings
  image_picker: ^1.0.0   # File upload from camera/gallery
  file_picker: ^6.0.0    # General file upload
  path_provider: ^2.1.0  # Local file paths
  intl: ^0.19.0          # Date formatting
  url_launcher: ^6.2.0   # Open files externally if needed
  cached_network_image: ^3.3.0  # Image caching for thumbnails
```

---

## FOLDER STRUCTURE

```
D:\Bella\bella-phone\lib\
├── main.dart                    # App entry, theme, bottom nav
├── config.dart                  # Server URL, constants
├── services/
│   ├── api_service.dart         # All HTTP calls to server
│   └── storage_service.dart     # Shared preferences wrapper
├── models/
│   ├── chat_message.dart        # Chat message model
│   ├── memory.dart              # Memory model
│   ├── note.dart                # Note model
│   ├── server_file.dart         # File model
│   └── device.dart              # Device model
├── screens/
│   ├── chat_screen.dart         # Chat tab
│   ├── memories_screen.dart     # Memories tab
│   ├── notes_screen.dart        # Notes list
│   ├── note_edit_screen.dart    # Note create/edit
│   ├── files_screen.dart        # Files tab
│   ├── file_viewer_screen.dart  # Full-screen image viewer
│   └── hardware_screen.dart     # Hardware placeholder tab
└── widgets/
    ├── chat_bubble.dart         # Message bubble widget
    ├── memory_card.dart         # Memory entity card
    ├── note_tile.dart           # Note list item
    ├── file_tile.dart           # File list item
    └── loading_indicator.dart   # Reusable loading spinner
```

---

## KEY IMPLEMENTATION NOTES

1. **API Service** should be a singleton with the base URL configurable. Every HTTP call wraps in try/catch and returns either parsed data or an error string. Use timeouts of 15 seconds for chat (LLM can be slow), 10 seconds for everything else, 30 seconds for file upload.

2. **Chat screen** should store messages locally in a list and append new ones. Don't re-fetch full history on every send — just append the user message and bot response. Fetch full history only on first load.

3. **Files screen** — for image files, show thumbnails using `cached_network_image` pointing at `/files/thumbnail/{filename}?width=200&height=200`. For full-screen view, use a larger thumbnail: `?width=1080&height=1920`.

4. **Error handling** — if the server is unreachable, show a snackbar "Cannot reach Bella server" with a retry button. Don't crash or show blank screens.

5. **Pull-to-refresh** on all list screens (Chat, Memories, Notes, Files).

6. **No authentication** — the server has no auth layer currently. This will be added in a future phase.

7. **Device ID** — use `"bella-phone"` as the device_id for all requests that need one.

8. **The server uses Tailscale Funnel (HTTPS)** — all requests must use HTTPS. No special certificate handling needed.

---

## TESTING

After building:
1. Connect Samsung S23 via USB with USB debugging enabled
2. Run `flutter devices` to confirm phone is detected
3. Run `flutter run` to install and launch on phone
4. Test each tab:
   - Chat: send a message, verify response appears
   - Memories: verify memories load and group by entity
   - Notes: create a note, edit it, delete it
   - Files: upload a photo from gallery, verify it appears in list with thumbnail, view full-screen, delete
   - Hardware: verify device status shows (handheld should show as online if powered on)

---

## WHAT NOT TO BUILD (out of scope for now)

- Push notifications / reminders (Phase 2 of phone app)
- BLE bridge to handheld (Phase 13)
- Audio recording / voice input (future)
- Settings screen (use hardcoded server URL for now, or a simple text field in an app drawer)
- Light mode theme
- iOS support
