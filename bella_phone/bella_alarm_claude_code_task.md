# Task: Build Bella Smart Alarm (Phone App)

## Status
- **Server-side: DONE.** `chat.py` already has the `alarm_set` intent live and returns
  exactly the contract below. Nothing needed there.
- **Phone app: TODO.** This is your task — build it per the full spec in
  `bella_alarm_architecture.md` (attached alongside this file — follow it exactly,
  it has full code samples for every file).

## Server contract (already live, don't touch)

POST `/chat/` — when the user says something like "wake me up at 6:30", the response
includes:

```json
{
  "response": "Alarm set for 06:30. I'll make sure you solve some math before you can turn it off.",
  "intent": "alarm_set",
  "alarm": {
    "hour": 6,
    "minute": 30,
    "label": "Alarm",
    "repeat_days": []
  },
  "error": null
}
```

Handle this in both the Chat screen response handler AND the Bella Live response
handler — when `intent == "alarm_set"` and `alarm != null`, auto-create + schedule
the alarm locally (see section 13 of the architecture doc for the exact Dart snippet).

## Build order (follow `bella_alarm_architecture.md` sections in this order)

1. **Packages** — add `alarm: ^4.1.0`, `wakelock_plus: ^1.2.8`, `volume_controller: ^2.0.7`
   to `pubspec.yaml` (section 1)
2. **Model** — `lib/models/alarm_model.dart` (section 2)
3. **Storage** — `lib/services/alarm_storage.dart` using `shared_preferences` (section 3)
4. **Scheduler** — `lib/services/alarm_scheduler.dart` wrapping the `alarm` package (section 4)
5. **main.dart changes** — `Alarm.init()`, ring listener, navigator key (section 5)
6. **Alarm List Screen** — `lib/screens/alarm_screen.dart` (section 6)
7. **Add/Edit Screen** — `lib/screens/alarm_edit_screen.dart` (section 7)
8. **Dismiss Screen** — `lib/screens/alarm_dismiss_screen.dart` — THE critical screen,
   full math-challenge gate, no dismiss/snooze (section 8, plus truncated section
   ~220-312 in the doc covers exact math problem generation + hold-to-mute button —
   re-read that section carefully before building, it wasn't fully shown in this handoff)
9. **Alarm sound asset** — `assets/alarm_sound.mp3` (section 9)
10. **Android permissions** — `AndroidManifest.xml` (section 10)
11. **Drawer entry** — add "Alarms" at the TOP of the drawer, above Memories (section 11)
12. **Wire up chat/live response handler** — auto-create alarm from `alarm_set` intent (section 13)

## Key non-negotiables (from the architecture doc)
- **No dismiss button, no snooze.** Only way to stop the alarm is solving the math.
- **Custom number keypad only** — never a system keyboard (can be dismissed/stalled).
- **Hold-to-mute button, top-left, orange glow feedback** — mutes sound temporarily,
  does NOT stop the alarm.
- **Right-hand-friendly keypad** — shifted right, large tap targets (70x90).
- **PopScope/WillPopScope blocks Android back button** on the dismiss screen.
- **Alarms are stored + scheduled 100% locally on the phone** via the `alarm` package
  (Android AlarmManager under the hood) — works even if server/app is killed.

## Deploy
Once built: `deploy.bat` → flutter build apk → SCP to server → download URL
(same pipeline as the rest of the phone app).
