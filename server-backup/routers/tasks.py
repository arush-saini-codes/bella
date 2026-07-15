"""
Task Queue API — submit, process, check results, sync.
Tasks are processed by the real LLM brain instead of placeholders.
"""

from fastapi import APIRouter, Query, UploadFile, File, Form
from datetime import datetime
from database import get_db, log_event
from bella_brain import BellaBrain
from typing import Optional
from pydantic import BaseModel
import json
import re

router = APIRouter(prefix="/tasks", tags=["tasks"])
_brain = BellaBrain()


@router.post("/from-audio")
async def create_tasks_from_audio(
    file: UploadFile = File(...),
    device_id: Optional[str] = Form("bella-phone"),
):
    import os
    from routers.audio import transcribe_file
    from bella_brain import extract_tasks_from_text

    UPLOAD_DIR = os.path.join(os.path.dirname(__file__), "..", "uploads")
    os.makedirs(UPLOAD_DIR, exist_ok=True)

    import uuid
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_filename = f"task_audio_{device_id}_{timestamp}_{uuid.uuid4().hex[:8]}_{file.filename}"
    save_path = os.path.join(UPLOAD_DIR, safe_filename)

    # Save the file
    content = await file.read()
    with open(save_path, "wb") as f:
        f.write(content)

    log_event("info", "tasks", f"Received task voice input {safe_filename} ({len(content)} bytes)")

    # Transcribe
    try:
        whisper_result = transcribe_file(save_path)
        transcript = whisper_result["text"]
    except Exception as e:
        log_event("error", "tasks", f"Task transcription failed: {e}")
        return {"tasks": [], "error": f"Transcription failed: {e}"}

    if not transcript or transcript.strip() == "":
        return {"tasks": [], "message": "No speech detected in that recording"}

    # Extract tasks
    try:
        extracted = extract_tasks_from_text(transcript, _brain)
    except Exception as e:
        log_event("error", "tasks", f"Task extraction failed: {e}")
        return {"tasks": [], "error": f"Task extraction failed: {e}"}

    if not extracted:
        return {"tasks": [], "message": "No tasks detected in that recording"}

    created_tasks = []
    now = datetime.now().isoformat()
    with get_db() as db:
        for t in extracted:
            cursor = db.execute(
                "INSERT INTO tasks (title, due_info, source, completed, created_at, updated_at, deleted) VALUES (?, ?, 'voice', 0, ?, ?, 0)",
                (t["title"], t["due_info"], now, now),
            )
            task_id = cursor.lastrowid
            created_tasks.append({
                "id": task_id,
                "title": t["title"],
                "due_info": t["due_info"]
            })
        db.commit()

    from bella_brain import sync_task_to_calendar
    for t_data in created_tasks:
        sync_task_to_calendar(t_data["id"], t_data["title"], t_data["due_info"], _brain)

    log_event("info", "tasks", f"Created {len(created_tasks)} tasks from voice input")
    return {"tasks": created_tasks}


class UserTaskCreate(BaseModel):
    title: str
    due_info: Optional[str] = None


class UserTaskUpdate(BaseModel):
    title: Optional[str] = None
    due_info: Optional[str] = None
    completed: Optional[bool] = None


@router.post("/")
def create_user_task(task: UserTaskCreate):
    now = datetime.now().isoformat()
    with get_db() as db:
        cursor = db.execute(
            "INSERT INTO tasks (title, due_info, source, completed, created_at, updated_at, deleted) VALUES (?, ?, 'manual', 0, ?, ?, 0)",
            (task.title, task.due_info, now, now),
        )
        db.commit()
        task_id = cursor.lastrowid

    from bella_brain import sync_task_to_calendar
    sync_task_to_calendar(task_id, task.title, task.due_info, _brain)

    log_event("info", "tasks", f"Created task #{task_id}: {task.title}")
    return {"id": task_id, "title": task.title, "due_info": task.due_info, "source": "manual", "completed": False, "created_at": now, "updated_at": now, "deleted": False}


@router.get("/")
def list_user_tasks(completed: Optional[bool] = None, limit: int = Query(default=100, le=1000)):
    with get_db() as db:
        if completed is not None:
            comp_val = 1 if completed else 0
            rows = db.execute("SELECT * FROM tasks WHERE deleted = 0 AND completed = ? ORDER BY updated_at DESC LIMIT ?", (comp_val, limit)).fetchall()
        else:
            rows = db.execute("SELECT * FROM tasks WHERE deleted = 0 ORDER BY updated_at DESC LIMIT ?", (limit,)).fetchall()
        return {"tasks": [dict(r) for r in rows], "count": len(rows)}


@router.patch("/{task_id}")
def update_user_task(task_id: int, update: UserTaskUpdate):
    now = datetime.now().isoformat()
    with get_db() as db:
        existing = db.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if not existing:
            return {"error": "Task not found"}
        
        new_title = update.title if update.title is not None else existing["title"]
        new_due_info = update.due_info if update.due_info is not None else existing["due_info"]
        if update.completed is not None:
            new_completed = 1 if update.completed else 0
        else:
            new_completed = existing["completed"]

        db.execute(
            "UPDATE tasks SET title = ?, due_info = ?, completed = ?, updated_at = ? WHERE id = ?",
            (new_title, new_due_info, new_completed, now, task_id),
        )
        db.commit()

        # Calendar completion sync
        calendar_event_id = dict(existing).get("calendar_event_id")
        
        from database import log_event
        log_event("info", "tasks", f"update_user_task #{task_id}: calendar_event_id='{calendar_event_id}', completed changed from {existing['completed']} to {new_completed}")
        
        if calendar_event_id and update.completed is not None and new_completed != existing["completed"]:
            try:
                from routers.gcalendar import update_event
                if new_completed == 1:
                    new_summary = f"✅ {new_title}"
                else:
                    new_summary = new_title
                
                result = update_event(calendar_event_id, account="personal", summary=new_summary)
                if result and "error" in result:
                    log_event("error", "calendar_sync", f"Failed to sync completion for task #{task_id}: {result['error']}")
                else:
                    log_event("info", "calendar_sync", f"Successfully synced completion for task #{task_id} to calendar")
            except Exception as e:
                log_event("error", "calendar_sync", f"Exception syncing completion for task #{task_id}: {e}")
    log_event("info", "tasks", f"Updated task #{task_id}")
    return {"id": task_id, "title": new_title, "due_info": new_due_info, "completed": bool(new_completed), "updated_at": now}


@router.delete("/{task_id}")
def delete_user_task(task_id: int):
    with get_db() as db:
        # Check if task exists and get calendar_event_id
        existing = db.execute("SELECT * FROM tasks WHERE id = ? AND deleted = 0", (task_id,)).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Task not found")
            
        calendar_event_id = dict(existing).get("calendar_event_id")
        
        now = datetime.now().isoformat()
        db.execute(
            "UPDATE tasks SET deleted = 1, updated_at = ? WHERE id = ?",
            (now, task_id),
        )
        db.commit()

        if calendar_event_id:
            try:
                from routers.gcalendar import delete_event
                delete_event(calendar_event_id, account="personal")
            except Exception as e:
                from database import log_event
                log_event("error", "calendar_sync", f"Failed to delete calendar event for task #{task_id}: {e}")

    log_event("info", "tasks", f"Soft-deleted task #{task_id}")
    return {"deleted": True, "id": task_id}


class TaskCreate(BaseModel):
    command: str
    device_id: Optional[str] = None
    task_type: Optional[str] = "general"
    priority: Optional[int] = 0


@router.post("/queue")
def create_task(task: TaskCreate):
    now = datetime.now().isoformat()
    detected_type = detect_task_type(task.command) if task.task_type == "general" else task.task_type

    with get_db() as db:
        cursor = db.execute("""
            INSERT INTO task_queue (device_id, command, task_type, priority, status, created_at, synced)
            VALUES (?, ?, ?, ?, 'pending', ?, 0)
        """, (task.device_id, task.command, detected_type, task.priority, now))
        db.commit()
        task_id = cursor.lastrowid

    log_event("info", "tasks", f"Queued task #{task_id} [{detected_type}]: {task.command[:80]}")
    return {"id": task_id, "command": task.command, "task_type": detected_type, "status": "pending", "created_at": now}


@router.get("/queue")
def list_tasks(status: Optional[str] = None, limit: int = Query(default=50, le=500)):
    with get_db() as db:
        if status:
            rows = db.execute("SELECT * FROM task_queue WHERE status = ? ORDER BY created_at DESC LIMIT ?", (status, limit)).fetchall()
        else:
            rows = db.execute("SELECT * FROM task_queue ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        return {"tasks": [dict(r) for r in rows], "count": len(rows)}


@router.get("/pending")
def get_pending_tasks():
    with get_db() as db:
        rows = db.execute("SELECT * FROM task_queue WHERE status = 'pending' ORDER BY priority DESC, created_at ASC").fetchall()
        return {"pending_tasks": [dict(r) for r in rows], "count": len(rows)}


@router.post("/process")
def process_next_task():
    with get_db() as db:
        task = db.execute("SELECT * FROM task_queue WHERE status = 'pending' ORDER BY priority DESC, created_at ASC LIMIT 1").fetchone()
        if not task:
            return {"message": "No pending tasks"}
        task = dict(task)
        result_text = run_task_through_brain(db, task)
        now = datetime.now().isoformat()
        db.execute("UPDATE task_queue SET status = 'done', processed_at = ?, result = ?, synced = 0 WHERE id = ?", (now, result_text, task["id"]))
        db.commit()
    log_event("info", "tasks", f"Processed task #{task['id']} [{task['task_type']}] -> done")
    return {"id": task["id"], "command": task["command"], "task_type": task["task_type"], "status": "done", "result": result_text, "processed_at": now}


@router.post("/process-all")
def process_all_tasks():
    results = []
    while True:
        with get_db() as db:
            task = db.execute("SELECT * FROM task_queue WHERE status = 'pending' ORDER BY priority DESC, created_at ASC LIMIT 1").fetchone()
            if not task:
                break
            task = dict(task)
            result_text = run_task_through_brain(db, task)
            now = datetime.now().isoformat()
            db.execute("UPDATE task_queue SET status = 'done', processed_at = ?, result = ?, synced = 0 WHERE id = ?", (now, result_text, task["id"]))
            db.commit()
        results.append({"id": task["id"], "task_type": task["task_type"], "result": result_text})
    return {"processed": results, "count": len(results)}


@router.get("/results")
def get_results():
    with get_db() as db:
        rows = db.execute("SELECT * FROM task_queue WHERE status = 'done' AND synced = 0 ORDER BY processed_at ASC").fetchall()
        return {"results": [dict(r) for r in rows], "count": len(rows)}


@router.post("/{task_id}/ack")
def acknowledge_task(task_id: int):
    with get_db() as db:
        existing = db.execute("SELECT id FROM task_queue WHERE id = ?", (task_id,)).fetchone()
        if not existing:
            return {"error": "Task not found"}
        db.execute("UPDATE task_queue SET synced = 1 WHERE id = ?", (task_id,))
        db.commit()
    return {"id": task_id, "synced": True}


@router.get("/queue/{task_id}")
def get_task(task_id: int):
    with get_db() as db:
        row = db.execute("SELECT * FROM task_queue WHERE id = ?", (task_id,)).fetchone()
        if not row:
            return {"error": "Task not found"}
        return dict(row)


def detect_task_type(command: str) -> str:
    cmd = command.lower()
    # NOTE: "forget" is checked BEFORE "remember" because phrases like
    # "forget everything about my exam" should never fall into the
    # remember/correction path — forgetting is a distinct, deliberate
    # erase action, not an update to a new value.
    if any(w in cmd for w in [
        "forget about", "forget everything", "forget my", "forget that",
        "delete my", "remove my", "erase my", "clear my memory of",
        "you can forget", "stop remembering"
    ]):
        return "forget"
    elif any(w in cmd for w in ["schedule", "calendar", "meeting", "appointment", "remind me at", "set alarm"]):
        return "schedule"
    elif any(w in cmd for w in [
        "remember", "don't forget", "update my", "update it",
        "actually my", "actually it's", "correct my", "correct it",
        "my exam", "my birthday", "i live", "i study", "i am"
    ]):
        return "remember"
    elif any(w in cmd for w in ["search", "look up", "find", "what is", "who is", "google"]):
        return "search"
    elif any(w in cmd for w in ["send message", "whatsapp", "text", "tell him", "tell her", "reply"]):
        return "message"
    elif any(w in cmd for w in ["take a note", "note down", "write down", "save this"]):
        return "note"
    return "general"


def run_task_through_brain(db, task: dict) -> str:
    t = task["task_type"]
    if t == "remember":
        return handle_remember(db, task)
    elif t == "forget":
        return handle_forget(db, task)
    elif t == "schedule":
        return handle_schedule(task)
    elif t == "search":
        return handle_search(task)
    elif t == "note":
        return handle_note(db, task)
    elif t == "message":
        return handle_message(task)
    else:
        return handle_general(db, task)


def _extract_json(text: str) -> Optional[dict]:
    text = text.strip()
    text = re.sub(r"^```json\s*", "", text)
    text = re.sub(r"^```\s*", "", text)
    text = re.sub(r"```\s*$", "", text)
    try:
        return json.loads(text)
    except (json.JSONDecodeError, ValueError):
        pass
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group(0))
        except (json.JSONDecodeError, ValueError):
            return None
    return None


def handle_remember(db, task: dict) -> str:
    """
    Extract a structured fact (entity, attribute, value) from natural language
    using the brain, then store it with auto-supersede so corrections/updates
    overwrite the old value instead of creating a duplicate under a new key.
    """
    cmd = task["command"]
    existing = db.execute(
        "SELECT entity, attribute, value FROM memories WHERE superseded = 0 AND entity = 'arush'"
    ).fetchall()
    existing_list = "\n".join([f"- {r['attribute']} = {r['value']}" for r in existing]) or "(none yet)"

    extraction_prompt = f"""Extract a single fact from this statement as JSON only, no other text.

Statement: "{cmd}"

Existing facts already stored about arush:
{existing_list}

Respond with ONLY a JSON object in this exact format:
{{"entity": "arush", "attribute": "short_snake_case_name", "value": "the actual value"}}

Rules:
- If this statement updates/corrects an existing attribute (e.g. "actually my X is Y" or "update my X to Y" or "X is not A, it's B"), reuse the EXACT same attribute name from the existing facts list above.
- attribute should be a short snake_case key like "mess_card_number", "exam_date_ds", "hostel_room"
- entity is almost always "arush" unless the statement is clearly about someone/something else
- value should be just the fact's NEW/CORRECT value, no extra words
"""

    result = _brain.ask(extraction_prompt, include_history=False)
    if result["error"] or not result["response"]:
        return f"[ERROR] Could not extract fact: {result.get('error', 'unknown error')}"

    parsed = _extract_json(result["response"])
    if not parsed or "entity" not in parsed or "attribute" not in parsed or "value" not in parsed:
        now = datetime.now().isoformat()
        db.execute("""
            INSERT INTO memories (entity, attribute, value, confidence, source, source_task_id, created_at, updated_at)
            VALUES ('arush', 'unparsed_fact', ?, 0.3, 'task_brain_fallback', ?, ?, ?)
        """, (cmd, task["id"], now, now))
        db.commit()
        return f"[PARTIAL] Couldn't structure this cleanly, stored raw: '{cmd}'"

    entity = parsed["entity"].lower().strip()
    attribute = parsed["attribute"].lower().strip().replace(" ", "_")
    value = str(parsed["value"]).strip()
    now = datetime.now().isoformat()

    db.execute(
        "UPDATE memories SET superseded = 1, updated_at = ? WHERE entity = ? AND attribute = ? AND superseded = 0",
        (now, entity, attribute)
    )
    db.execute("""
        INSERT INTO memories (entity, attribute, value, confidence, source, source_task_id, created_at, updated_at)
        VALUES (?, ?, ?, 0.9, 'task_brain', ?, ?, ?)
    """, (entity, attribute, value, task["id"], now, now))
    db.commit()

    return f"Remembered: {entity}.{attribute} = {value}"


def handle_forget(db, task: dict) -> str:
    """
    Find memories matching the topic the user wants forgotten and mark them
    superseded (soft-delete — recoverable in DB, but hidden from current facts
    and excluded from the brain's context going forward). Never hard-deletes,
    same principle as notes: nothing is truly destroyed, just retired.
    """
    cmd = task["command"]

    existing = db.execute(
        "SELECT id, entity, attribute, value FROM memories WHERE superseded = 0"
    ).fetchall()

    if not existing:
        return "There's nothing currently stored to forget."

    existing_list = "\n".join([f"- id={r['id']}: {r['entity']}.{r['attribute']} = {r['value']}" for r in existing])

    match_prompt = f"""Arush wants to forget something. Identify which stored facts match what he wants forgotten.

Request: "{cmd}"

Currently stored facts:
{existing_list}

Respond with ONLY a JSON object in this exact format:
{{"matching_ids": [list of integer ids that should be forgotten]}}

Rules:
- Only include ids that clearly relate to what Arush asked to forget.
- If nothing matches, return {{"matching_ids": []}}.
- Be conservative — don't forget unrelated facts.
"""

    result = _brain.ask(match_prompt, include_history=False)
    if result["error"] or not result["response"]:
        return f"[ERROR] Could not process forget request: {result.get('error', 'unknown error')}"

    parsed = _extract_json(result["response"])
    if not parsed or "matching_ids" not in parsed or not isinstance(parsed["matching_ids"], list):
        return f"[ERROR] Couldn't determine what to forget from: '{cmd}'"

    matching_ids = [int(i) for i in parsed["matching_ids"] if isinstance(i, (int, str)) and str(i).isdigit()]

    if not matching_ids:
        return f"I couldn't find anything matching '{cmd}' in what I currently know — nothing was forgotten."

    now = datetime.now().isoformat()
    forgotten = []
    for mem_id in matching_ids:
        row = db.execute("SELECT entity, attribute, value FROM memories WHERE id = ? AND superseded = 0", (mem_id,)).fetchone()
        if row:
            db.execute("UPDATE memories SET superseded = 1, updated_at = ? WHERE id = ?", (now, mem_id))
            forgotten.append(f"{row['entity']}.{row['attribute']} = {row['value']}")
    db.commit()

    if not forgotten:
        return f"I couldn't find anything matching '{cmd}' in what I currently know — nothing was forgotten."

    forgotten_list = "; ".join(forgotten)
    return f"Forgotten: {forgotten_list}"


def handle_schedule(task: dict) -> str:
    cmd = task["command"]
    prompt = f"""Parse this scheduling request and respond with a short, clear confirmation sentence
(not JSON, just natural language) describing what would be scheduled, including date/time if mentioned.

Request: "{cmd}"

Note: Calendar integration is not live yet (Phase 9), so just describe what WOULD be scheduled.
"""
    result = _brain.ask(prompt, include_history=False)
    if result["error"]:
        return f"[ERROR] {result['error']}"
    return f"[Calendar integration pending Phase 9] {result['response']}"


def handle_search(task: dict) -> str:
    cmd = task["command"]
    result = _brain.ask(cmd, include_history=False, force_search=True)
    if result["error"]:
        return f"[ERROR] {result['error']}"
    return result["response"]


def handle_note(db, task: dict) -> str:
    cmd = task["command"]
    now = datetime.now().isoformat()
    title = cmd
    for prefix in ["take a note:", "take a note", "note down:", "note down", "write down:", "write down", "save this:", "save this"]:
        if cmd.lower().startswith(prefix):
            title = cmd[len(prefix):].strip(": ").strip()
            break
    db.execute("""
        INSERT INTO notes (device_id, title, body, created_at, updated_at, synced, deleted)
        VALUES (?, ?, ?, ?, ?, 0, 0)
    """, (task.get("device_id"), title[:100], cmd, now, now))
    db.commit()
    return f"Note saved: '{title[:100]}'"


def handle_message(task: dict) -> str:
    cmd = task["command"]
    prompt = f"""Parse this message-sending request and respond with a short, clear summary
of who the message is for and what it says. Just natural language, not JSON.

Request: "{cmd}"
"""
    result = _brain.ask(prompt, include_history=False)
    if result["error"]:
        return f"[ERROR] {result['error']}"
    return f"[Messaging integration pending Phase 9] {result['response']}"


def handle_general(db, task: dict) -> str:
    """
    Direct conversational response. IMPORTANT: this path never writes to
    memories/notes/tasks — so the brain must never claim it stored, updated,
    or saved anything here. If the message sounds like a correction the
    user should be told to phrase it as 'remember...' / 'update my...' so
    it actually gets routed to handle_remember and persisted for real.
    """
    memories_rows = db.execute(
        "SELECT entity, attribute, value FROM memories WHERE superseded = 0 LIMIT 100"
    ).fetchall()
    _brain.load_memories_from_db_rows([dict(r) for r in memories_rows])

    guarded_message = (
        task["command"] +
        "\n\n(System note, not from Arush: this message was routed as a general "
        "conversational task. Nothing has actually been stored or updated in memory "
        "as a result of this message. If it sounds like Arush wanted to save or correct "
        "a fact, tell him to phrase it starting with 'remember...' or 'update my...' so it "
        "gets properly saved — do NOT say you've stored, saved, updated, or remembered "
        "anything, because you haven't.)"
    )

    result = _brain.ask(guarded_message, include_history=False)
    if result["error"]:
        return f"[ERROR] {result['error']}"
    return result["response"]
