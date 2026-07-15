# Bella Smart Alarm — Architecture Document

## Overview
A smart alarm system inside the Bella phone app that forces you awake by requiring easy math problems before the alarm stops. The alarm is loud, persistent, and cannot be dismissed by simply tapping a button.

**Core principle:** The alarm screen takes over the entire display. There is NO dismiss button, NO snooze button. The ONLY way to stop the alarm is to correctly solve the required number of math problems.

---

## Phone App Changes (Flutter)

### 1. New Packages — add to `pubspec.yaml`

```yaml
alarm: ^4.1.0
wakelock_plus: ^1.2.8
volume_controller: ^2.0.7
```

The `alarm` package handles:
- Scheduling alarms that fire even when the app is killed
- Playing alarm sound at full volume
- Looping the alarm sound until stopped
- Works on Android with background execution

No other packages needed — math generation is custom code, and the full-screen UI is a standard Flutter screen.

### 2. Alarm Model — `lib/models/alarm_model.dart`

```dart
class BellaAlarm {
  final int id;               // Unique ID (use DateTime.millisecondsSinceEpoch)
  final int hour;              // 0-23
  final int minute;            // 0-59
  final String label;          // e.g. "Wake up", "Gym time"
  final bool isEnabled;        // Toggle on/off
  final List<int> repeatDays;  // 0=Mon, 1=Tue, ... 6=Sun. Empty = one-time alarm
  final int mathProblems;      // Number of math problems to solve (1, 2, or 3)

  // JSON serialization for SharedPreferences storage
  Map<String, dynamic> toJson();
  factory BellaAlarm.fromJson(Map<String, dynamic> json);
}
```

### 3. Alarm Storage — `lib/services/alarm_storage.dart`

Store alarms locally using `shared_preferences` (already in the project from other features — check pubspec.yaml, if not present add it).

```
Key: "bella_alarms"
Value: JSON-encoded List<BellaAlarm>
```

Functions:
- `Future<List<BellaAlarm>> loadAlarms()`
- `Future<void> saveAlarms(List<BellaAlarm> alarms)`
- `Future<void> addAlarm(BellaAlarm alarm)`
- `Future<void> updateAlarm(BellaAlarm alarm)`
- `Future<void> deleteAlarm(int id)`
- `Future<void> toggleAlarm(int id, bool enabled)`

### 4. Alarm Scheduling — `lib/services/alarm_scheduler.dart`

Uses the `alarm` package to schedule/cancel system alarms.

```dart
import 'package:alarm/alarm.dart';

class AlarmScheduler {
  /// Schedule an alarm using the alarm package
  static Future<void> scheduleAlarm(BellaAlarm bellaAlarm) async {
    final now = DateTime.now();
    var alarmTime = DateTime(
      now.year, now.month, now.day,
      bellaAlarm.hour, bellaAlarm.minute,
    );
    
    // If time already passed today, schedule for tomorrow
    if (alarmTime.isBefore(now)) {
      alarmTime = alarmTime.add(const Duration(days: 1));
    }
    
    // For repeating alarms, find the next matching day
    if (bellaAlarm.repeatDays.isNotEmpty) {
      alarmTime = _findNextRepeatDay(alarmTime, bellaAlarm.repeatDays);
    }
    
    final alarmSettings = AlarmSettings(
      id: bellaAlarm.id % 100000,  // alarm package needs smaller IDs
      dateTime: alarmTime,
      assetAudioPath: 'assets/alarm_sound.mp3',  // See section 9
      loopAudio: true,
      vibrate: true,
      warningNotificationOnKill: PlatformNotification(
        title: 'Bella Alarm Active',
        body: 'Alarm is set for ${bellaAlarm.hour.toString().padLeft(2, '0')}:${bellaAlarm.minute.toString().padLeft(2, '0')}',
      ),
      volume: 1.0,  // Max volume
      volumeEnforced: true,
      fadeDuration: 0,  // No fade — instant full volume
    );
    
    await Alarm.set(alarmSettings: alarmSettings);
  }

  static Future<void> cancelAlarm(int id) async {
    await Alarm.stop(id % 100000);
  }

  /// After dismissing a repeating alarm, schedule the next occurrence
  static Future<void> rescheduleIfRepeating(BellaAlarm bellaAlarm) async {
    if (bellaAlarm.repeatDays.isNotEmpty) {
      await scheduleAlarm(bellaAlarm);
    }
  }
}
```

### 5. Alarm Initialization — changes to `lib/main.dart`

In the `main()` function, add alarm initialization:

```dart
import 'package:alarm/alarm.dart';

void main() async {
  WidgetsFlutterBinding.ensureInitialized();
  await Alarm.init();  // Add this line
  // ... rest of existing init code
  runApp(const BellaApp());
}
```

Also, set up the alarm ring listener in `_BellaAppState.initState()`:

```dart
@override
void initState() {
  super.initState();
  // Listen for alarm rings
  Alarm.ringStream.stream.listen((alarmSettings) {
    // Navigate to the alarm dismiss screen
    Navigator.of(navigatorKey.currentContext!).push(
      MaterialPageRoute(
        builder: (_) => AlarmDismissScreen(alarmId: alarmSettings.id),
        fullscreenDialog: true,
      ),
    );
  });
}
```

You'll need a `GlobalKey<NavigatorState>` for navigation from the listener. Add `final navigatorKey = GlobalKey<NavigatorState>();` and use it in `MaterialApp(navigatorKey: navigatorKey, ...)`.

### 6. Alarm List Screen — `lib/screens/alarm_screen.dart`

Accessed from the left hamburger drawer (add a new entry below Hardware).

**Drawer entry to add:**
```
| Alarms | Icons.alarm_rounded | Navigate to Alarm screen |
```

Add it in `main.dart`'s drawer widget list, right after the Hardware item.

**Screen layout:**

- **AppBar:** "Alarms" title with back button (same pattern as Memories, Files, Hardware drawer screens)
- **Body:** List of alarm cards, each showing:
  - Time in large text (e.g. "06:30 AM")
  - Label below the time in smaller text
  - Repeat days as small chips (M T W T F S S) — filled for active days, outlined for inactive
  - Math problems count shown as small text: "1 problem" / "2 problems" / "3 problems"
  - Toggle switch on the right to enable/disable
  - Swipe to delete (same pattern used in Notes)
  - Tap to edit
- **FAB (Floating Action Button):** "+" icon to create new alarm
- **Empty state:** "No alarms set" with a subtle alarm icon

**Color scheme:** Match the existing app's dark theme. Use the accent color for enabled alarm times, dimmed for disabled.

### 7. Add/Edit Alarm Dialog — `lib/screens/alarm_edit_screen.dart`

Opens as a full screen route (not a dialog — more room for controls).

**Fields:**
- **Time picker:** Use `showTimePicker()` with the app's dark theme. Show the selected time prominently at the top.
- **Label:** Text field, optional. Default: "Alarm"
- **Repeat days:** Row of 7 circular toggles (M T W T F S S). None selected = one-time alarm.
- **Math problems:** Row of 3 selectable chips — "1", "2", "3". Default: 1.
- **Save button** at the bottom

When saved:
1. Create/update `BellaAlarm` object
2. Save to storage via `alarm_storage.dart`
3. Schedule via `alarm_scheduler.dart`
4. Pop back to alarm list

### 8. Alarm Dismiss Screen — `lib/screens/alarm_dismiss_screen.dart`

**This is the critical screen.** It shows when an alarm fires and CANNOT be exited without solving math.

**Behavior:**
- Full screen, no AppBar, no back button
- `WillPopScope` (or `PopScope` on newer Flutter) returns `false` to block the Android back button
- Screen wake + keep screen on: use `wakelock_plus` package (add to pubspec.yaml: `wakelock_plus: ^1.2.8`)
- Background: dark with a subtle pulsing animation (pulsing stops when muted)

**Layout:**

Top-left corner — **Hold-to-Mute button** (see below), positioned absolutely using `Stack` + `Positioned`.

Center column (top to bottom):
1. **Current time** — large, centered (updates every second via Timer)
2. **Alarm label** — e.g. "Wake up"
3. **Progress indicator** — "Problem 1 of 3" (shows which problem they're on)
4. **Math problem** — large text, e.g. "12 + 7 = ?"
5. **Answer display** — shows digits as user taps the keypad
6. **Custom number keypad** — right-hand friendly layout (see below)

---

**Hold-to-Mute Button:**

Positioned in the top-left corner using `Stack` + `Positioned(top: 40, left: 20)`.

```dart
GestureDetector(
  onLongPressStart: (_) => _muteSoundTemporarily(),
  onLongPressEnd: (_) => _resumeSound(),
  child: Container(
    padding: EdgeInsets.all(12),
    decoration: BoxDecoration(
      color: isMuted ? Colors.orange.withOpacity(0.3) : Colors.white.withOpacity(0.1),
      borderRadius: BorderRadius.circular(12),
      border: Border.all(
        color: isMuted ? Colors.orange : Colors.white30,
        width: 1.5,
      ),
    ),
    child: Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        Icon(
          isMuted ? Icons.volume_off_rounded : Icons.volume_up_rounded,
          color: isMuted ? Colors.orange : Colors.white70,
          size: 28,
        ),
        SizedBox(height: 4),
        Text(
          isMuted ? 'MUTED' : 'HOLD',
          style: TextStyle(
            color: isMuted ? Colors.orange : Colors.white38,
            fontSize: 10,
            letterSpacing: 1.2,
          ),
        ),
      ],
    ),
  ),
)
```

**Mute logic:**
```dart
bool isMuted = false;

void _muteSoundTemporarily() {
  setState(() => isMuted = true);
  // Pause the alarm audio using the alarm package's volume or a separate audio player
  // Option: use alarm package's setVolume if available, or use just_audio to pause the looping audio
  // The alarm package plays sound via a native service — to mute it temporarily,
  // call Alarm.setVolume(0) if supported, OR use system volume APIs via platform channel
  // Simplest approach: use the `volume_controller` package to temporarily set system volume to 0
  _volumeController.setVolume(0);
}

void _resumeSound() {
  setState(() => isMuted = false);
  _volumeController.setVolume(1.0);  // Restore full volume
}
```

Add `volume_controller: ^2.0.7` to pubspec.yaml for the volume control.

**User experience:**
- Press and hold the button → sound goes silent, icon turns to 🔇, button glows orange, pulsing background animation stops
- Release → sound comes back immediately at full volume
- The math problem is still on screen the whole time — no way out, just quiet while you solve it
- This is intentional: you can silence it in class/meeting, but you MUST solve the math

---

**Math problem generation:**
- Easy difficulty: two numbers, addition or subtraction only
- First number: random 10-50
- Second number: random 5-30
- For subtraction: ensure result is positive (first > second)
- Display: "34 + 17 = ?" or "42 - 13 = ?"

**Flow:**
1. Show problem 1
2. User enters answer and taps Submit (✓ on keypad)
3. If correct: show brief green flash "Correct!", then:
   - If more problems remain: show next problem
   - If all problems solved: stop the alarm, restore volume to full, navigate back, reschedule if repeating
4. If wrong: show red flash "Try again!", clear the input, same problem stays

**Custom number keypad — right-hand friendly layout:**

The keypad is placed in the lower-right portion of the screen (not centered) so it's easy to reach with the right thumb while holding the phone in the left hand or holding the mute button with the left thumb.

Use `Align(alignment: Alignment.bottomRight)` with some padding, or shift the entire keypad column slightly right using `Padding(padding: EdgeInsets.only(left: 60))`.

Build as a 4x3 grid:
```
[ 1 ] [ 2 ] [ 3 ]
[ 4 ] [ 5 ] [ 6 ]
[ 7 ] [ 8 ] [ 9 ]
[ ⌫ ] [ 0 ] [ ✓ ]
```
- ⌫ = backspace (delete last digit)
- ✓ = submit answer (same as checking the answer)
- Button size: `height: 70, width: 90` — large enough to tap when groggy
- Rounded corners, subtle border, consistent with the dark theme

**Stopping the alarm:**
When all math problems solved:
```dart
await Alarm.stop(alarmId);
Wakelock.disable();
// If repeating, reschedule for next occurrence
final alarm = await AlarmStorage.getAlarmById(alarmId);
if (alarm != null) {
  await AlarmScheduler.rescheduleIfRepeating(alarm);
}
Navigator.of(context).pop();
```

### 9. Alarm Sound — `assets/alarm_sound.mp3`

Download a loud, annoying alarm sound MP3 file. Place it at `assets/alarm_sound.mp3`.

**Register in pubspec.yaml:**
```yaml
flutter:
  assets:
    - assets/alarm_sound.mp3
```

For now, you can use any loud alarm tone. A good option: search for "loud alarm sound effect mp3" and download one that's about 5-10 seconds long (it will loop). Or generate a simple one.

**If you can't find one easily:** Create a placeholder and we'll add a real sound file manually. Just make sure the asset path is registered.

### 10. Android Configuration

**`android/app/src/main/AndroidManifest.xml`** — add these permissions (some may already exist):

```xml
<!-- Alarm permissions -->
<uses-permission android:name="android.permission.SCHEDULE_EXACT_ALARM" />
<uses-permission android:name="android.permission.USE_EXACT_ALARM" />
<uses-permission android:name="android.permission.RECEIVE_BOOT_COMPLETED" />
<uses-permission android:name="android.permission.WAKE_LOCK" />
<uses-permission android:name="android.permission.VIBRATE" />
<uses-permission android:name="android.permission.USE_FULL_SCREEN_INTENT" />

<!-- For alarm to work when app is killed -->
<uses-permission android:name="android.permission.FOREGROUND_SERVICE" />
<uses-permission android:name="android.permission.FOREGROUND_SERVICE_MEDIA_PLAYBACK" />
```

The `alarm` package may handle some of these automatically — check its docs. But ensure `SCHEDULE_EXACT_ALARM`, `USE_FULL_SCREEN_INTENT`, and `FOREGROUND_SERVICE` are present.

Also ensure the `alarm` package's required service and receiver entries are in the manifest (the package README will specify these — follow its Android setup guide exactly).

### 11. Drawer Update — `lib/main.dart`

Add the Alarms entry to the existing hamburger drawer. Current drawer items:
- Memories
- Files  
- Hardware
- Settings (placeholder)

**New order:**
- Alarms ← **NEW, add at the TOP of the drawer list (most used)**
- Memories
- Files
- Hardware
- Settings (placeholder)

```dart
ListTile(
  leading: Icon(Icons.alarm_rounded),
  title: Text('Alarms'),
  onTap: () {
    Navigator.pop(context); // close drawer
    Navigator.push(context, MaterialPageRoute(
      builder: (_) => const AlarmScreen(),
    ));
  },
),
```

---

## Server Changes (for voice/chat alarm creation)

### 12. New Intent: `alarm_set`

**File:** `~/servers/bella-server/routers/chat.py`

Add `"alarm_set"` to the list of intents in `classify_intent()`. The LLM intent classifier prompt should include:

```
- alarm_set: user wants to set an alarm, wake-up timer, or reminder to wake up. Examples: "set an alarm for 6:30 AM", "wake me up at 7", "alarm for tomorrow 5:45 AM", "set a morning alarm"
```

**Handler in chat.py:**

When intent is `alarm_set`, use the brain to extract alarm details from the user's message:

```python
async def _handle_alarm_set(user_message: str, brain) -> dict:
    extraction_prompt = """Extract alarm details from this message. Respond ONLY with JSON:
{
  "hour": <0-23>,
  "minute": <0-59>,
  "label": "<short label or 'Alarm'>",
  "repeat_days": [<0=Mon, 1=Tue, ... 6=Sun>]  // empty array for one-time
}

Message: "{message}"
Current time context: {current_time}
Rules:
- "tomorrow morning 6:30" → hour=6, minute=30, repeat_days=[]
- "every weekday at 7" → hour=7, minute=0, repeat_days=[0,1,2,3,4]
- "6 AM" → hour=6, minute=0
- If no AM/PM specified, assume AM for times 1-11, PM for 12
- If they say "in 2 hours", calculate from current time
"""
    # Use _call_llm_for_json or similar existing helper
    result = extract_json(brain.ask(extraction_prompt.format(
        message=user_message, 
        current_time=datetime.now().strftime("%A, %B %d, %Y at %I:%M %p")
    ), skip_search=True))
    
    return {
        "action": "alarm_set",
        "alarm": result,
        "response": f"Alarm set for {result['hour']:02d}:{result['minute']:02d}. I'll make sure you solve some math before you can turn it off 😤"
    }
```

**Response format** returned to the client:
```json
{
  "response": "Alarm set for 06:30. I'll make sure you solve some math before you can turn it off.",
  "intent": "alarm_set",
  "alarm": {
    "hour": 6,
    "minute": 30,
    "label": "Wake up",
    "repeat_days": []
  }
}
```

### 13. Phone App Chat Handler

In the phone app's chat screen and Bella Live screen, when the response contains `"intent": "alarm_set"` and an `"alarm"` object:

1. Parse the alarm details from the response
2. Create a `BellaAlarm` with default `mathProblems: 2`
3. Save and schedule it locally
4. Show a confirmation snackbar: "Alarm set for 06:30 AM"

This way, saying "Hey Bella, wake me up at 6:30" in chat or Bella Live automatically creates and schedules the alarm.

```dart
// In chat response handler or live response handler:
if (responseData['intent'] == 'alarm_set' && responseData['alarm'] != null) {
  final alarmData = responseData['alarm'];
  final newAlarm = BellaAlarm(
    id: DateTime.now().millisecondsSinceEpoch,
    hour: alarmData['hour'],
    minute: alarmData['minute'],
    label: alarmData['label'] ?? 'Alarm',
    isEnabled: true,
    repeatDays: List<int>.from(alarmData['repeat_days'] ?? []),
    mathProblems: 2,  // default for voice-created alarms
  );
  await AlarmStorage.addAlarm(newAlarm);
  await AlarmScheduler.scheduleAlarm(newAlarm);
  // Show snackbar confirmation
}
```

---

## File Summary

### New files to create:
1. `lib/models/alarm_model.dart` — BellaAlarm data class
2. `lib/services/alarm_storage.dart` — SharedPreferences CRUD
3. `lib/services/alarm_scheduler.dart` — alarm package wrapper
4. `lib/screens/alarm_screen.dart` — alarm list (drawer screen)
5. `lib/screens/alarm_edit_screen.dart` — add/edit alarm
6. `lib/screens/alarm_dismiss_screen.dart` — full-screen math challenge
7. `assets/alarm_sound.mp3` — alarm tone (download or placeholder)

### Files to modify:
1. `pubspec.yaml` — add `alarm`, `wakelock_plus`, `volume_controller`, assets
2. `lib/main.dart` — Alarm.init(), ring listener, drawer entry, navigator key
3. `android/app/src/main/AndroidManifest.xml` — permissions

### Server file to modify:
1. `~/servers/bella-server/routers/chat.py` — add alarm_set intent + handler

---

## Important Notes

- **Alarms are stored and scheduled LOCALLY on the phone.** The server only helps parse voice commands into structured alarm data. If the server is unreachable at alarm time, the alarm still fires.
- **The `alarm` package handles background execution.** Even if the app is killed, the alarm will fire (it uses Android's AlarmManager under the hood).
- **No snooze.** This is intentional. The goal is to force you awake.
- **Math problems are easy** (addition/subtraction with numbers 10-50) — hard enough that you must actually think, easy enough that you can do it while groggy.
- **The custom number keypad is critical.** If you use a TextField with the system keyboard, the user can dismiss the keyboard and stall. The custom keypad is always visible and cannot be hidden.
- **Volume enforcement:** The `alarm` package's `volumeEnforced: true` + `volume: 1.0` should override silent/vibrate mode and play at maximum volume. Test this!
- **Screen wake:** `wakelock_plus` ensures the screen turns on when the alarm fires, even if the phone is locked.
