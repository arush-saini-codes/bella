"""
Bella Live — Continuous voice conversation endpoints.
Uses the same brain, memories, intent routing as /chat/ but optimized for voice.
TTS via edge-tts (Microsoft neural voices, free).
"""

import os
import uuid
import asyncio
import json
import traceback
import edge_tts
from fastapi import APIRouter, UploadFile, File, Form
from fastapi.responses import FileResponse
from datetime import datetime
from database import get_db, log_event
from bella_brain import BellaBrain
from pydantic import BaseModel
from typing import Optional

router = APIRouter(prefix="/live", tags=["live"])

_brain = BellaBrain()

# In-memory session to device mapping so voice sessions maintain stable multi-turn memory
_LIVE_SESSIONS: dict[str, str] = {}

# TTS output directory
TTS_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "tts_cache")
os.makedirs(TTS_DIR, exist_ok=True)

# Voice config — Microsoft neural voice
TTS_VOICE = "en-US-JennyNeural"


class TalkRequest(BaseModel):
    text: str
    session_id: str
    device_id: Optional[str] = None


class StartRequest(BaseModel):
    device_id: Optional[str] = None


# ---- Voice-optimized system prompt ----

BELLA_LIVE_SYSTEM_PROMPT = """You are Bella, Arush's AI companion, in a live voice conversation. Keep it natural and short.

Rules:
- 1 to 3 sentences max. You're speaking out loud, not writing an essay.
- Use contractions — I'm, you're, don't, that's, won't.
- No markdown, no bullet points, no asterisks, no numbered lists. Ever.
- No emojis.
- Sound like a real person talking — casual, warm, direct.
- If you don't know, say "hmm not sure about that" — don't give a disclaimer paragraph.
- React naturally — "oh nice!", "yeah that makes sense", "hmm okay" before diving in.
- For system context in brackets, use that info but never read brackets aloud or reference "the system."

{memory_context}

Current time: {current_time}
"""


# ---- Helper functions (reused from chat.py logic) ----

def _load_current_memories(db) -> list:
    rows = db.execute(
        "SELECT entity, attribute, value FROM memories WHERE superseded = 0 ORDER BY updated_at DESC LIMIT 100"
    ).fetchall()
    return [dict(r) for r in rows]


def _load_recent_history(db, device_id: str, limit: int = 20) -> list:
    rows = db.execute("""
        SELECT role, content FROM conversation_history
        WHERE device_id = ? OR device_id IS NULL
        ORDER BY id DESC LIMIT ?
    """, (device_id, limit)).fetchall()
    return [dict(r) for r in reversed(rows)]


def _save_message(db, device_id: str, role: str, content: str, provider: str = None, searched: bool = False):
    now = datetime.now().isoformat()
    db.execute("""
        INSERT INTO conversation_history (device_id, role, content, provider, searched, timestamp)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (device_id, role, content, provider, 1 if searched else 0, now))
    db.commit()


def _try_auto_persist(db, message: str, device_id: str) -> Optional[str]:
    from bella_brain import try_auto_persist
    return try_auto_persist(db, message, device_id, _brain)


def _handle_intent(intent: dict, device_id: str, original_text: str = "") -> Optional[str]:
    """Same intent routing as chat.py."""
    intent_type = intent.get("intent", "general")
    if intent_type == "general":
        return None

    try:
        if intent_type == "email_read":
            from routers.gmail import sync_emails, SyncRequest
            sync_emails(SyncRequest(account="thapar", max_results=10))
            sync_emails(SyncRequest(account="personal", max_results=10))
            with get_db() as db:
                thapar_rows = db.execute("""
                    SELECT from_name, from_address, subject, category, needs_reply, account, received_at
                    FROM email_tracking WHERE is_unread = 1 AND account = 'thapar'
                    ORDER BY received_at DESC LIMIT 15
                """).fetchall()
                personal_rows = db.execute("""
                    SELECT from_name, from_address, subject, category, needs_reply, account, received_at
                    FROM email_tracking WHERE is_unread = 1 AND account = 'personal'
                    AND (category IN ('important', 'needs_reply') OR needs_reply = 1)
                    ORDER BY received_at DESC LIMIT 5
                """).fetchall()
            all_rows = list(thapar_rows) + list(personal_rows)
            if not all_rows:
                return "[System: Checked both email accounts. No unread emails that need attention.]"
            lines = []
            if thapar_rows:
                lines.append("THAPAR (work email):")
                for r in thapar_rows:
                    sender = r["from_name"] or r["from_address"]
                    flag = " [NEEDS REPLY]" if r["needs_reply"] else ""
                    lines.append(f"  - {sender}: {r['subject']} ({r['category']}){flag}")
            if personal_rows:
                lines.append("PERSONAL (urgent only):")
                for r in personal_rows:
                    sender = r["from_name"] or r["from_address"]
                    flag = " [NEEDS REPLY]" if r["needs_reply"] else ""
                    lines.append(f"  - {sender}: {r['subject']} ({r['category']}){flag}")
            email_summary = "\n".join(lines)
            thapar_count = len(thapar_rows)
            personal_count = len(personal_rows)
            needs = sum(1 for r in all_rows if r["needs_reply"])
            return f"[System: Emails fetched. {thapar_count} unread on Thapar, {personal_count} urgent on personal. {needs} need replies:\n{email_summary}\nSummarize naturally for Arush.]"

        elif intent_type == "email_send":
            to = intent.get("to", "unknown")
            about = intent.get("about", "")
            return f"[System: Arush wants to send email to '{to}' about '{about}'. Email sending not wired yet — tell him you can draft but sending coming soon.]"

        elif intent_type == "calendar_read":
            from routers.gcalendar import today_events, upcoming_events
            today = today_events(account="personal")
            upcoming = upcoming_events(account="personal", days=7)
            today_list = today.get("events", [])
            upcoming_list = upcoming.get("events", [])
            if not today_list and not upcoming_list:
                return "[System: Nothing scheduled today or next 7 days.]"
            lines = []
            if today_list:
                lines.append("TODAY:")
                for e in today_list:
                    lines.append(f"- {e['start']}: {e['summary']}")
            if upcoming_list:
                lines.append("NEXT 7 DAYS:")
                for e in upcoming_list:
                    if e not in today_list:
                        lines.append(f"- {e['start']}: {e['summary']}")
            return f"[System: Calendar:\n" + "\n".join(lines) + "\nTell him naturally.]"

        elif intent_type == "calendar_create":
            from routers.gcalendar import create_event, EventCreate
            summary = intent.get("summary", "New Event")
            date = intent.get("date", datetime.now().strftime("%Y-%m-%d"))
            time_str = intent.get("time", "09:00")
            duration = intent.get("duration_hours", 1)
            start_time = f"{date}T{time_str}:00"
            from datetime import timedelta
            end_dt = datetime.fromisoformat(start_time) + timedelta(hours=duration)
            end_time = end_dt.strftime("%Y-%m-%dT%H:%M:%S")
            result = create_event(EventCreate(summary=summary, start_time=start_time, end_time=end_time, account="personal"))
            if "error" in result and result.get("error"):
                return f"[System: Failed to create event: {result['error']}]"
            conflict_msg = ""
            if result.get("has_conflicts"):
                conflicts = [c["summary"] for c in result.get("conflicts", [])]
                conflict_msg = f" Conflicts with: {', '.join(conflicts)}."
            return f"[System: Created '{summary}' on {date} at {time_str}.{conflict_msg} Confirm naturally.]"

        elif intent_type == "note_create":
            from routers.notes import create_note, NoteCreate
            title = intent.get("title", "Quick Note")
            body = intent.get("body", "")
            # Generate summary from spoken text
            summary = ""
            try:
                sum_result = _brain.ask(f"Summarize this in 1-2 sentences, no markdown: {original_text}", include_history=False, skip_search=True)
                if not sum_result["error"]:
                    summary = sum_result["response"]
            except Exception:
                pass
            result = create_note(NoteCreate(title=title, body=body, transcript=original_text, summary=summary, device_id=device_id))
            note_id = result.get("id", "?")
            return f"[System: Created note #{note_id} titled '{title}'. Confirm briefly.]"

        elif intent_type == "tasks_today":
            from routers.gcalendar import today_events
            with get_db() as db:
                note_rows = db.execute("""
                    SELECT title, body, summary FROM notes
                    WHERE deleted = 0 ORDER BY updated_at DESC LIMIT 15
                """).fetchall()

            today = today_events(account="personal")
            today_list = today.get("events", [])

            lines = []
            if today_list:
                lines.append("CALENDAR TODAY:")
                for e in today_list:
                    lines.append(f"- {e['start']}: {e['summary']}")
            else:
                lines.append("CALENDAR TODAY: nothing scheduled.")

            if note_rows:
                lines.append("\nRECENT NOTES (may contain tasks/to-dos):")
                for r in note_rows:
                    text = r["summary"] or r["body"] or "(empty)"
                    lines.append(f"- {r['title']}: {text}")
            else:
                lines.append("\nRECENT NOTES: none saved.")

            combined = "\n".join(lines)
            return f"[System: Here's Arush's calendar plus his recent notes:\n{combined}\nPick out anything from the notes that sounds like an actual task or to-do (ignore notes that are clearly not tasks) and combine it with the calendar events into a concise, natural spoken summary of what he needs to do today. Keep it short (1-3 sentences), speaking out loud without bullet points or markdown. If there's genuinely nothing, tell him he's free.]"

        elif intent_type == "alarm_set":
            hour = intent.get("hour", 7)
            minute = intent.get("minute", 0)
            label = intent.get("label", "Alarm")
            time_str = f"{hour:02d}:{minute:02d}"
            return f"[System: Arush wants an alarm set for {time_str} labeled '{label}'. This will be created and scheduled on his phone automatically. Confirm it naturally and briefly (1-2 short sentences without bullet points).]"

    except Exception as e:
        log_event("error", "live_intent", f"Intent failed for {intent_type}: {e}")
        return f"[System: Tried {intent_type} but error: {e}. Tell Arush something went wrong.]"
    return None


# ---- Async TTS generation ----

async def _generate_tts(text: str, filename: str) -> str:
    """Generate TTS MP3 using edge-tts. Returns filepath."""
    filepath = os.path.join(TTS_DIR, filename)
    communicate = edge_tts.Communicate(text, TTS_VOICE)
    await communicate.save(filepath)
    return filepath


# ---- Endpoints ----

@router.post("/start")
def start_session(req: StartRequest):
    """Start a new Live session. Returns session_id and registers stable device_id for history."""
    session_id = f"live_{uuid.uuid4().hex[:8]}"
    stable_device_id = req.device_id if req.device_id else f"live_{uuid.uuid4().hex[:8]}"
    _LIVE_SESSIONS[session_id] = stable_device_id
    log_event("info", "live", f"Session started: {session_id} (device_id: {stable_device_id})")
    return {
        "session_id": session_id,
        "device_id": stable_device_id,
        "voice": TTS_VOICE,
        "message": "Bella Live is ready. Start talking!"
    }


async def _process_talk(text: str, session_id: str, device_id: Optional[str] = None) -> dict:
    """
    Core text processing for /talk (phone) and /talk_audio (handheld).
    Loads session/device context, asks brain, returns text + generates TTS audio file.
    """
    try:
        stable_device_id = device_id or _LIVE_SESSIONS.get(session_id, session_id)
        with get_db() as db:
            memories = _load_current_memories(db)
            history = _load_recent_history(db, stable_device_id)
            _save_message(db, stable_device_id, "user", text)
            
            _brain.load_memories_from_db_rows(memories)
            _brain.load_history_from_db_rows(history)
            
            intent = _brain.classify_intent(text)
            
            persist_log = None
            if intent.get("intent") != "alarm_set":
                persist_log = _try_auto_persist(db, text, stable_device_id)
                if persist_log:
                    memories = _load_current_memories(db)
                    _brain.load_memories_from_db_rows(memories)
                    
        intent_context = _handle_intent(intent, stable_device_id, text)

        alarm_data = None
        if intent.get("intent") == "alarm_set":
            alarm_data = {
                "hour": intent.get("hour", 7),
                "minute": intent.get("minute", 0),
                "label": intent.get("label", "Alarm"),
                "repeat_days": intent.get("repeat_days", [])
            }
            # Insert into alarms table
            now = datetime.now().isoformat()
            try:
                with get_db() as db:
                    cursor = db.execute(
                        "INSERT INTO alarms (hour, minute, label, repeat_days, device_id, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (alarm_data["hour"], alarm_data["minute"], alarm_data.get("label", ""), 
                         json.dumps(alarm_data.get("repeat_days", [])), stable_device_id, now, now)
                    )
                    db.commit()
                    alarm_data["id"] = cursor.lastrowid
            except Exception as e:
                log_event("error", "live_alarm", f"Failed to persist alarm: {e}")
                alarm_data["id"] = None

        if intent_context:
            enriched = f"{intent_context}\n\nArush said: {text}"
            log_event("info", "live_intent", f"[{stable_device_id}] Intent: {intent.get('intent')}")
        else:
            enriched = text
        if _brain.memories:
            mem_lines = [f"- {m['entity']}: {m['attribute']} = {m['value']}" for m in _brain.memories]
            mem_ctx = "Things you know about Arush:\n" + "\n".join(mem_lines)
        else:
            mem_ctx = "No stored memories yet."
        cur_time = datetime.now().strftime("%A, %B %d, %Y at %I:%M %p IST")
        live_prompt = BELLA_LIVE_SYSTEM_PROMPT.format(memory_context=mem_ctx, current_time=cur_time)
        result = _brain.ask(
            enriched,
            force_search=False,
            skip_search=bool(intent_context),
            system_prompt_override=live_prompt
        )
        if result["error"]:
            log_event("error", "live", f"Brain error: {result['error']}")
            return {
                "transcript": text,
                "response": "Sorry, I couldn't process that. Try again?",
                "intent": intent.get("intent", "general"),
                "alarm": alarm_data,
                "tts_url": None,
                "error": result["error"]
            }
        response_text = result["response"]
        with get_db() as db:
            _save_message(db, stable_device_id, "assistant", response_text,
                          provider=result["provider"], searched=result["searched"])
        tts_filename = f"{session_id}_{uuid.uuid4().hex[:6]}.mp3"
        try:
            await _generate_tts(response_text, tts_filename)
            tts_url = f"/live/tts/{tts_filename}"
        except Exception as e:
            log_event("error", "live_tts", f"TTS failed: {e}")
            tts_url = None
        log_event("info", "live", f"[{stable_device_id}] {result['provider']} — {len(response_text)} chars")
        return {
            "transcript": text,
            "response": response_text,
            "intent": intent.get("intent", "general"),
            "alarm": alarm_data,
            "provider": result["provider"],
            "searched": result["searched"],
            "persisted": persist_log,
            "tts_url": tts_url,
            "error": None
        }
    except Exception as e:
        import traceback
        log_event("error", "live", f"Unhandled exception in live talk: {e}\n{traceback.format_exc()}")
        return {
            "transcript": text,
            "response": None,
            "intent": "general",
            "alarm": None,
            "provider": None,
            "searched": False,
            "persisted": None,
            "tts_url": None,
            "error": str(e)
        }


@router.post("/talk")
async def talk(req: TalkRequest):
    """Text-based talk endpoint (phone/desktop, where STT happens client-side)."""
    return await _process_talk(req.text, req.session_id, req.device_id)


@router.post("/talk_audio")
async def talk_audio(audio: UploadFile = File(...), session_id: str = Form(...), device_id: Optional[str] = Form(None)):
    """
    Audio-based talk endpoint (handheld device, which has no client-side STT).
    Accepts a WAV upload, transcribes it with Whisper, then runs the same
    pipeline as /talk.
    """
    import os
    from routers.audio import transcribe_file

    os.makedirs("uploads/live_audio", exist_ok=True)
    save_path = f"uploads/live_audio/{session_id}_{uuid.uuid4().hex[:6]}.wav"
    with open(save_path, "wb") as f:
        f.write(await audio.read())

    try:
        whisper_result = transcribe_file(save_path)
    except Exception as e:
        log_event("error", "live_audio", f"Transcription failed: {e}")
        return {
            "transcript": "",
            "response": "Sorry, I couldn't understand that audio.",
            "intent": "general",
            "alarm": None,
            "tts_url": None,
            "error": str(e)
        }

    transcript = whisper_result["text"].strip()
    if not transcript:
        return {
            "transcript": "",
            "response": "I didn't catch that, could you try again?",
            "intent": "general",
            "alarm": None,
            "tts_url": None,
            "error": None
        }

    return await _process_talk(transcript, session_id, device_id)


@router.get("/tts/{filename}")
def serve_tts(filename: str):
    """Serve generated TTS MP3 file."""
    filepath = os.path.join(TTS_DIR, filename)
    if not os.path.exists(filepath):
        return {"error": "TTS file not found"}
    return FileResponse(filepath, media_type="audio/mpeg", filename=filename)


@router.post("/end")
def end_session(session_id: str):
    """End a Live session, return stats, clean up TTS files."""
    stable_device_id = _LIVE_SESSIONS.pop(session_id, session_id)
    with get_db() as db:
        count = db.execute(
            "SELECT COUNT(*) as c FROM conversation_history WHERE device_id = ?",
            (stable_device_id,)
        ).fetchone()["c"]

    # Clean up TTS files for this session
    cleaned = 0
    if os.path.exists(TTS_DIR):
        for f in os.listdir(TTS_DIR):
            if f.startswith(session_id):
                try:
                    os.remove(os.path.join(TTS_DIR, f))
                    cleaned += 1
                except OSError:
                    pass

    log_event("info", "live", f"Session ended: {session_id} — {count} messages, {cleaned} TTS files cleaned")

    return {
        "session_id": session_id,
        "messages": count,
        "tts_cleaned": cleaned,
        "ended_at": datetime.now().isoformat()
    }
