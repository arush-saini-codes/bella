# Bella Phone App — UI Restructure + Email Tab + Notifications

**For:** Claude Code implementation  
**Project path:** `D:\Bella\bella_phone\`  
**Date:** June 30, 2026  

---

## Overview

Restructure the bottom navigation bar: keep only the frequently-used tabs at the bottom, move rarely-used screens to a left hamburger drawer. Add a new Email tab and notification support. Leave 1 placeholder slot for future features.

---

## Current State (What Exists Now)

**Bottom navigation (5 tabs):**
1. Chat — fully built, voice mic, auto-scroll
2. Memories — grouped by entity, expandable cards, search
3. Notes — full CRUD, voice-to-notes, 3 sections (note/summary/transcript)
4. Files — grid view, thumbnails, full-screen viewer, upload
5. Hardware — server stats, device cards, online/offline status

**Server base URL:** `https://arush-saini-vivobook-asuslaptop-x515ja-x515ja.tailcec657.ts.net`

**Architecture:** Each tab is a separate widget file in `lib/screens/`. Main uses `IndexedStack` + `AutomaticKeepAliveClientMixin` to preserve tab state. Bottom nav uses `BottomNavigationBar`.

---

## New Layout

### Bottom Navigation Bar (4 items, bigger icons/text)

| Position | Tab | Icon | Status |
|----------|-----|------|--------|
| 1 | Chat | `Icons.chat_bubble_rounded` | Existing — no changes |
| 2 | Notes | `Icons.note_alt_rounded` | Existing — no changes |
| 3 | Email | `Icons.email_rounded` | **NEW — build this** |
| 4 | Bella Live | `Icons.mic_rounded` | **PLACEHOLDER — just show a centered text "Coming Soon" with the mic icon** |

**Styling:** Increase the bottom bar height slightly. Use `selectedFontSize: 14`, `unselectedFontSize: 12`, `iconSize: 28`. Keep the existing dark theme/colors.

### Left Drawer (hamburger menu)

Accessed via a hamburger icon (☰) in the top-left of the AppBar. Contains:

| Item | Icon | Action |
|------|------|--------|
| Memories | `Icons.psychology_rounded` | Navigate to Memories screen |
| Files | `Icons.folder_rounded` | Navigate to Files screen |
| Hardware | `Icons.developer_board_rounded` | Navigate to Hardware screen |
| Settings | `Icons.settings_rounded` | **PLACEHOLDER — just show "Coming Soon"** |

Each drawer item navigates using `Navigator.push()` (not tab switching). The Memories, Files, and Hardware screens already exist — just move them out of the tab system and into standalone screens accessible from the drawer. They should have their own AppBar with a back button.

### Implementation Notes

- Change `IndexedStack` to only contain 4 children (Chat, Notes, Email, Placeholder)
- The 3 drawer screens (Memories, Files, Hardware) become push-navigated routes, not indexed tabs
- Keep `AutomaticKeepAliveClientMixin` on Chat and Notes tabs
- The drawer should show "Bella" as the header with a small subtitle "Your AI Companion" and the version number

---

## Email Tab — Full Spec

### File: `lib/screens/email_screen.dart`

### Data Source

**Sync endpoint:** `POST /email/sync`
```json
Request: {"account": "thapar", "max_results": 15}
Response: {"synced": 3, "new_emails": [...], "account": "thapar"}
```

**List endpoint:** `GET /email/list?limit=50`
```json
Response: {
  "emails": [
    {
      "id": 1,
      "account": "thapar",
      "gmail_id": "...",
      "from_name": "LITERARY TIET SOCIETY",
      "from_address": "litsoc@thapar.edu",
      "subject": "Litsoc is recruiting second years!",
      "snippet": "We are excited...",
      "category": "important",
      "is_unread": 1,
      "needs_reply": 0,
      "received_at": "2026-06-30T09:50:00",
      "purpose": "Club recruitment announcement",
      "follow_up": "Consider applying if interested"
    }
  ],
  "count": 15
}
```

**Single email:** `GET /email/{id}`
```json
Response: { ...all fields above + "body": "full email text..." }
```

### UI Layout

**Top section:** Two filter chips — "All" and "Needs Reply". Tapping "Needs Reply" filters to only show emails where `needs_reply == 1`.

**Email list:** Each email is a card with:

```
┌──────────────────────────────────────────┐
│  ● Thapar                    2h ago      │  ← account badge (teal for thapar, blue for personal) + relative time
│                                          │
│  LITERARY TIET SOCIETY                   │  ← from_name, bold
│  Litsoc is recruiting second years!      │  ← subject, semibold
│                                          │
│  Club recruitment announcement           │  ← purpose (gray, italic)
│                                          │
│  ┌────────────────────────────────────┐  │
│  │ 💡 Consider applying if interested │  │  ← follow_up in a subtle box
│  └────────────────────────────────────┘  │
│                                          │
│  important                               │  ← category chip (color-coded)
└──────────────────────────────────────────┘
```

**Category chip colors:**
- `important` → orange
- `needs_reply` → red
- `informational` → blue
- `promotional` → gray
- `spam` → dark gray

**Tapping a card:** Opens a detail view showing the full email body (fetched from `GET /email/{id}`). Simple scrollable text view with the sender, subject, date at the top, and the full body below.

**Pull-to-refresh:** On pull down, call `POST /email/sync` for both accounts (thapar first, then personal), then re-fetch the list.

**On first load:** Auto-sync both accounts, then show the list.

### Key implementation details

- Use `http` package for API calls (already in the project)
- Relative time formatting: "2h ago", "yesterday", "3 days ago" — calculate from `received_at`
- Old emails with `purpose: null` or `purpose: ""` — just skip the purpose line, don't show empty space
- Same for `follow_up` — if null/empty, skip the follow_up box
- Sort by `received_at` descending (newest first) — the API already returns this order

---

## Notifications Setup

### Package: `flutter_local_notifications`

Add to `pubspec.yaml`:
```yaml
dependencies:
  flutter_local_notifications: ^19.0.0
```

### Android Setup

In `android/app/src/main/AndroidManifest.xml`, add these permissions:
```xml
<uses-permission android:name="android.permission.POST_NOTIFICATIONS"/>
<uses-permission android:name="android.permission.RECEIVE_BOOT_COMPLETED"/>
```

### Notification Service File: `lib/services/notification_service.dart`

A singleton service that:
1. Initializes `flutter_local_notifications` on app start
2. Requests notification permission on Android 13+
3. Provides methods to show notifications:
   - `showEmailNotification(String sender, String subject, String purpose)`
   - `showCalendarNotification(String eventName, String timeUntil)`
   - `showBriefingNotification(String summary)`

### Background Polling: `lib/services/background_poller.dart`

A simple `Timer.periodic` that runs while the app is open:
- Every 5 minutes: call `POST /email/sync` for both accounts
- If `synced > 0`: for each new email where `category == "important"` or `needs_reply == 1`, fire a notification
- Every 15 minutes: call `GET /calendar/today` and check if any event is within 30 minutes — if so, fire a reminder notification

Start the poller in `main.dart` after app initialization. Stop it on dispose.

**Note:** This only works while the app is in the foreground or recent background. True background execution on Android requires `workmanager` or a foreground service — that's a later enhancement. For now, polling while the app is open is the MVP.

### Notification Channel

Use channel ID `bella_notifications` with channel name "Bella Alerts". High importance for email/calendar notifications.

---

## Files to Create

| File | Purpose |
|------|---------|
| `lib/screens/email_screen.dart` | Email tab UI |
| `lib/screens/email_detail_screen.dart` | Full email view when tapping a card |
| `lib/screens/placeholder_screen.dart` | "Coming Soon" placeholder for Bella Live tab |
| `lib/services/notification_service.dart` | Local notification setup + show methods |
| `lib/services/background_poller.dart` | Timer-based sync + notification triggers |

## Files to Modify

| File | Changes |
|------|---------|
| `lib/main.dart` | Restructure bottom nav (4 tabs), add drawer, remove Memories/Files/Hardware from tabs, init notifications, start poller |
| `lib/screens/memories_screen.dart` | Add AppBar with back button (was tab, now standalone) |
| `lib/screens/files_screen.dart` | Add AppBar with back button |
| `lib/screens/hardware_screen.dart` | Add AppBar with back button |
| `pubspec.yaml` | Add `flutter_local_notifications` dependency |
| `android/app/src/main/AndroidManifest.xml` | Add notification permissions |

---

## What NOT to Change

- Chat tab — leave exactly as is
- Notes tab — leave exactly as is
- Server code — all endpoints are already built and working
- Voice recording — leave existing `audio_waveforms` integration untouched
- Theme/colors — keep the existing dark theme

---

## Server Endpoints Reference (all working, no changes needed)

```
POST /email/sync         — {"account": "thapar", "max_results": 15}
GET  /email/list         — ?account=thapar&category=important&needs_reply=true&limit=50
GET  /email/{id}         — full email with body
GET  /email/digest       — LLM summary of unread emails
GET  /email/accounts     — auth status

GET  /calendar/today     — today's events
GET  /calendar/upcoming  — ?days=7
POST /calendar/create    — {"summary": "...", "start_time": "...", ...}
GET  /calendar/briefing  — LLM summary of today's schedule
```
