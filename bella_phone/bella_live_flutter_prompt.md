# Bella Live — Flutter Phone App Implementation

## Context
Bella Live is a continuous voice conversation mode. The server side is already built and tested. You need to build the Flutter client.

**Server base URL:** `https://arush-saini-vivobook-asuslaptop-x515ja-x515ja.tailcec657.ts.net`

**Server endpoints (all working and tested):**
- `POST /live/start` — body: `{"device_id": "phone_live"}` → returns `{"session_id": "live_xxxx", "voice": "...", "message": "..."}`
- `POST /live/talk` — body: `{"text": "user message", "session_id": "live_xxxx"}` → returns `{"transcript": "...", "response": "...", "intent": "...", "provider": "...", "tts_url": "/live/tts/filename.mp3", "error": null}`
- `GET /live/tts/{filename}` — returns MP3 audio file
- `POST /live/end?session_id=live_xxxx` — returns session stats, cleans up TTS files

## What to build

### 1. Add packages to `pubspec.yaml`
```yaml
speech_to_text: ^7.0.0
just_audio: ^0.9.42
```
Run `flutter pub get` after.

### 2. Add RECORD_AUDIO permission
The `RECORD_AUDIO` permission is already in `android/app/src/main/AndroidManifest.xml` (added for audio_waveforms). Verify it exists:
```xml
<uses-permission android:name="android.permission.RECORD_AUDIO"/>
```

### 3. Create `lib/screens/live_screen.dart`

**Full-screen dark UI for voice conversation:**

- **Top bar:** Back arrow (←) on the left, "Bella Live" title in center, "■ End" button on the right (red, ends session)
- **Conversation area:** Scrollable list of messages
  - User messages: right-aligned, dark gray bubbles (#2A2A2A), white text
  - Bella responses: left-aligned, slightly lighter bubbles (#1E1E1E), white text
  - Auto-scroll to bottom on new messages
- **Bottom area:** Status indicator + animated mic visualization
  - Shows current state text: "Listening...", "Thinking...", "Speaking..."
  - Pulsing circle animation when listening (expand/contract)
  - Static circle when thinking or speaking
  - Tap the circle area to manually restart listening if it stops

**State machine:**
```
IDLE → (user opens screen) → START_SESSION → LISTENING → SENDING → SPEAKING → LISTENING (loop)
                                                                                    ↓
                                                                              (user taps End)
                                                                                    ↓
                                                                                END_SESSION
```

**Flow logic:**
1. On screen open: call `POST /live/start` to get session_id
2. Initialize `speech_to_text`, start listening
3. Show real-time partial transcript at bottom while user speaks (gray italic text below the mic indicator)
4. When `speech_to_text` detects speech end (onResult with finalResult=true): 
   - Add user message to conversation list
   - Switch state to SENDING ("Thinking...")
   - POST the recognized text to `/live/talk`
5. When response arrives:
   - Add Bella's response to conversation list
   - Switch state to SPEAKING ("Speaking...")
   - Play the TTS audio from `{baseUrl}{tts_url}` using `just_audio`
6. When audio finishes playing:
   - Switch state back to LISTENING
   - Start listening again automatically
7. **Barge-in:** If `speech_to_text` detects speech while audio is playing:
   - Stop audio playback immediately
   - Switch to LISTENING state
   - Process the new speech normally

**Error handling:**
- If `/live/talk` fails: show "Couldn't reach Bella" as a system message in the conversation, wait 2 seconds, resume listening
- If TTS fails to play: still resume listening (just skip the audio)
- If `speech_to_text` fails to initialize: show error message with retry button

### 4. Wire the Bella Live tab

The current bottom nav has 4 tabs: Chat (index 0), Notes (index 1), Email (index 2), Bella Live (index 3).

**The Bella Live tab currently shows a placeholder.** Replace it so that when the user taps the Bella Live tab:
- Instead of showing a tab content, it navigates to `LiveScreen` as a full-screen pushed route (Navigator.push)
- When LiveScreen is popped (back button or End), user returns to the previous tab
- The bottom nav selected index should NOT stay on Bella Live — revert to the previously selected tab when returning

Find the main screen file (likely `lib/main.dart` or `lib/screens/home_screen.dart`) that has the bottom navigation bar and the IndexedStack/tab switching logic. The Bella Live tab's onTap should trigger navigation instead of switching tab content.

### 5. Server URL configuration

The app already has the server base URL configured somewhere (used by Chat, Notes, Email tabs). Reuse the same base URL constant — don't hardcode a new one. Search for the existing base URL pattern (likely in a constants file, api service, or at the top of screen files).

## Important notes
- The app uses `audio_waveforms` package for voice recording in Chat and Notes tabs — don't touch that, it's separate
- Don't modify any existing screens (chat, notes, email, memories, files, hardware)
- The app targets Android (Samsung S23, API 36), compileSdk 35, AGP 8.5.0, Gradle 8.9
- Test with `flutter run` — device ID is RZCX92JQ3CE
- Background color should be very dark (#121212 or similar) to match a "live conversation" feel
- Text should be white/light gray for readability
