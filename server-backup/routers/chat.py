"""
Chat endpoint — Bella's brain wired to real memories, conversation history,
and now email/calendar/note intent routing.
"""

from fastapi import APIRouter
import json
from datetime import datetime
from database import get_db, log_event
from bella_brain import BellaBrain
from pydantic import BaseModel
from typing import Optional

router = APIRouter(prefix="/chat", tags=["chat"])

_brain = BellaBrain()


class ChatMessage(BaseModel):
    message: str
    device_id: Optional[str] = "unknown"
    force_search: Optional[bool] = False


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
            return f"[System: Emails fetched. {thapar_count} unread on Thapar (work), {personal_count} urgent on personal. {needs} total need replies:\n{email_summary}\nPrioritize Thapar emails. Only mention personal ones if they exist. Summarize naturally for Arush, mention which account each is from.]"

        elif intent_type == "email_send":
            to = intent.get("to", "unknown")
            about = intent.get("about", "")
            return f"[System: Arush wants to send an email to '{to}' about '{about}'. Email sending is not wired yet — tell him you can draft it but sending will be available soon. Ask him what he wants to say.]"

        elif intent_type == "calendar_read":
            from routers.gcalendar import today_events, upcoming_events
            today = today_events(account="personal")
            upcoming = upcoming_events(account="personal", days=7)

            today_events_list = today.get("events", [])
            upcoming_events_list = upcoming.get("events", [])

            if not today_events_list and not upcoming_events_list:
                return "[System: Checked Google Calendar. Nothing scheduled today and nothing in the next 7 days.]"

            lines = []
            if today_events_list:
                lines.append("TODAY:")
                for e in today_events_list:
                    lines.append(f"- {e['start']}: {e['summary']}")
            if upcoming_events_list:
                lines.append("NEXT 7 DAYS:")
                for e in upcoming_events_list:
                    if e not in today_events_list:
                        lines.append(f"- {e['start']}: {e['summary']}")
            cal_summary = "\n".join(lines)
            return f"[System: Here's Arush's calendar:\n{cal_summary}\nTell him about it naturally — today first, then upcoming.]"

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

            result = create_event(EventCreate(
                summary=summary,
                start_time=start_time,
                end_time=end_time,
                account="personal"
            ))

            if "error" in result and result.get("error"):
                return f"[System: Failed to create calendar event: {result['error']}. Tell Arush it didn't work.]"

            conflict_msg = ""
            if result.get("has_conflicts"):
                conflicts = [c["summary"] for c in result.get("conflicts", [])]
                conflict_msg = f" Note: there are conflicts with: {', '.join(conflicts)}. Mention this to Arush."

            return f"[System: Successfully created calendar event '{summary}' on {date} at {time_str} for {duration} hour(s).{conflict_msg} Confirm this to Arush naturally.]"

        elif intent_type == "note_create":
            from routers.notes import create_note, NoteCreate
            title = intent.get("title", "Quick Note")
            body = intent.get("body", "")
            summary = ""
            try:
                sum_result = _brain.ask(f"Summarize this in 1-2 sentences, no markdown: {original_text}", include_history=False, skip_search=True)
                if not sum_result["error"]:
                    summary = sum_result["response"]
            except Exception:
                pass
            result = create_note(NoteCreate(title=title, body=body, transcript=original_text, summary=summary, device_id=device_id))
            note_id = result.get("id", "?")
            note_id = result.get("id", "?")
            return f"[System: Created note #{note_id} titled '{title}'. Confirm this to Arush briefly.]"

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
            return f"[System: Here's Arush's calendar plus his recent notes:\n{combined}\nPick out anything from the notes that sounds like an actual task or to-do (ignore notes that are clearly not tasks) and combine it with the calendar events into ONE natural, spoken-style summary of what he needs to do today. Don't just list everything — synthesize it. If there's genuinely nothing, tell him he's free.]"

        elif intent_type == "alarm_set":
            hour = intent.get("hour", 7)
            minute = intent.get("minute", 0)
            label = intent.get("label", "Alarm")
            time_str = f"{hour:02d}:{minute:02d}"
            return f"[System: Arush wants an alarm set for {time_str} labeled '{label}'. This will be created and scheduled on his phone automatically. Confirm it naturally, and you can mention he'll need to solve some math to turn it off.]"

    except Exception as e:
        log_event("error", "chat_intent", f"Intent handling failed for {intent_type}: {e}")
        return f"[System: Tried to handle {intent_type} but got an error: {e}. Tell Arush something went wrong.]"

    return None


@router.post("/")
def chat(msg: ChatMessage):
    try:
        with get_db() as db:
            memories = _load_current_memories(db)
            history = _load_recent_history(db, msg.device_id)
            _save_message(db, msg.device_id, "user", msg.message)

            _brain.load_memories_from_db_rows(memories)
            _brain.load_history_from_db_rows(history)
            
            intent = _brain.classify_intent(msg.message)
            
            persist_log = None
            if intent.get("intent") != "alarm_set":
                persist_log = _try_auto_persist(db, msg.message, msg.device_id)
                if persist_log:
                    memories = _load_current_memories(db)
                    _brain.load_memories_from_db_rows(memories)
                    
        intent_context = _handle_intent(intent, msg.device_id, msg.message)

        alarm_data = None
        if intent.get("intent") == "alarm_set":
            alarm_data = {
                "hour": intent.get("hour", 7),
                "minute": intent.get("minute", 0),
                "label": intent.get("label", "Alarm"),
                "repeat_days": intent.get("repeat_days", [])
            }
            # Insert into alarms table (fresh db handle — previous one closed above)
            now = datetime.now().isoformat()
            try:
                with get_db() as db:
                    cursor = db.execute(
                        "INSERT INTO alarms (hour, minute, label, repeat_days, device_id, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (alarm_data["hour"], alarm_data["minute"], alarm_data.get("label", ""), 
                         json.dumps(alarm_data.get("repeat_days", [])), msg.device_id, now, now)
                    )
                    db.commit()
                    alarm_data["id"] = cursor.lastrowid
            except Exception as e:
                log_event("error", "chat_alarm", f"Failed to persist alarm: {e}")
                alarm_data["id"] = None

        # Build the message for brain.ask()
        if intent_context:
            enriched_message = f"{intent_context}\n\nArush's message: {msg.message}"
            log_event("info", "chat_intent", f"[{msg.device_id}] Intent: {intent.get('intent')} — action taken")
        else:
            enriched_message = msg.message

        # Skip web search when intent already provided context — data is already fetched
        result = _brain.ask(
            enriched_message,
            force_search=msg.force_search if not intent_context else False,
            skip_search=bool(intent_context)
        )

        if result["error"]:
            log_event("error", "chat", f"Brain error: {result['error']}")
            return {
                "response": None,
                "provider": None,
                "searched": False,
                "persisted": persist_log,
                "intent": intent.get("intent", "general"),
                "alarm": alarm_data,
                "error": result["error"]
            }

        with get_db() as db:
            _save_message(
                db, msg.device_id, "assistant", result["response"],
                provider=result["provider"], searched=result["searched"]
            )

        log_event("info", "chat", f"[{msg.device_id}] {result['provider']} answered ({len(result['response'])} chars)")

        return {
            "response": result["response"],
            "provider": result["provider"],
            "searched": result["searched"],
            "search_results": result["search_results"] if result["searched"] else [],
            "persisted": persist_log,
            "intent": intent.get("intent", "general"),
            "alarm": alarm_data,
            "error": None
        }
    except Exception as e:
        log_event("error", "chat", f"Unhandled exception in chat: {e}\n{traceback.format_exc()}")
        return {
            "response": None,
            "provider": None,
            "searched": False,
            "persisted": None,
            "intent": "general",
            "alarm": None,
            "error": str(e)
        }


@router.get("/history")
def get_history(device_id: Optional[str] = None, limit: int = 50):
    with get_db() as db:
        if device_id:
            rows = db.execute("""
                SELECT * FROM conversation_history WHERE device_id = ?
                ORDER BY id DESC LIMIT ?
            """, (device_id, limit)).fetchall()
        else:
            rows = db.execute(
                "SELECT * FROM conversation_history ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()

        return {"history": [dict(r) for r in reversed(rows)], "count": len(rows)}


@router.delete("/history")
def clear_history(device_id: Optional[str] = None):
    with get_db() as db:
        if device_id:
            db.execute("DELETE FROM conversation_history WHERE device_id = ?", (device_id,))
        else:
            db.execute("DELETE FROM conversation_history")
        db.commit()

    return {"cleared": True, "device_id": device_id or "all"}
