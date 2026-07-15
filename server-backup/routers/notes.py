"""
Notes API — create, read, list, sync, soft-delete, voice-to-notes.
"""
from fastapi import APIRouter, Query, UploadFile, File, Form, BackgroundTasks
from datetime import datetime
from database import get_db, log_event
from typing import Optional
from pydantic import BaseModel
import json
import re
import httpx

router = APIRouter(prefix="/notes", tags=["notes"])


class NoteCreate(BaseModel):
    title: str
    body: str = ""
    transcript: str = ""
    summary: str = ""
    device_id: Optional[str] = None


class NoteUpdate(BaseModel):
    title: Optional[str] = None
    body: Optional[str] = None


@router.post("/")
def create_note(note: NoteCreate):
    now = datetime.now().isoformat()
    with get_db() as db:
        cursor = db.execute(
            "INSERT INTO notes (device_id, title, body, transcript, summary, created_at, updated_at, synced, deleted) VALUES (?, ?, ?, ?, ?, ?, ?, 0, 0)",
            (note.device_id, note.title, note.body, note.transcript, note.summary, now, now),
        )
        db.commit()
        note_id = cursor.lastrowid
    log_event("info", "notes", "Created note #%d: %s" % (note_id, note.title))
    return {"id": note_id, "title": note.title, "body": note.body, "transcript": note.transcript, "summary": note.summary, "created_at": now, "synced": False}


@router.get("/")
def list_notes(include_deleted: bool = False, limit: int = Query(default=100, le=1000)):
    with get_db() as db:
        if include_deleted:
            rows = db.execute("SELECT * FROM notes ORDER BY updated_at DESC LIMIT ?", (limit,)).fetchall()
        else:
            rows = db.execute("SELECT * FROM notes WHERE deleted = 0 ORDER BY updated_at DESC LIMIT ?", (limit,)).fetchall()
        return {"notes": [dict(r) for r in rows], "count": len(rows)}


@router.get("/pending")
def get_pending_notes(device_id: Optional[str] = None):
    with get_db() as db:
        rows = db.execute("SELECT * FROM notes WHERE synced = 0 AND deleted = 0 ORDER BY updated_at ASC").fetchall()
        return {"pending_notes": [dict(r) for r in rows], "count": len(rows)}


@router.get("/{note_id}")
def get_note(note_id: int):
    with get_db() as db:
        row = db.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
        if not row:
            return {"error": "Note not found"}
        return dict(row)


@router.put("/{note_id}")
def update_note(note_id: int, update: NoteUpdate):
    now = datetime.now().isoformat()
    with get_db() as db:
        existing = db.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
        if not existing:
            return {"error": "Note not found"}
        new_title = update.title if update.title is not None else existing["title"]
        new_body = update.body if update.body is not None else existing["body"]
        db.execute(
            "UPDATE notes SET title = ?, body = ?, updated_at = ?, synced = 0 WHERE id = ?",
            (new_title, new_body, now, note_id),
        )
        db.commit()
    log_event("info", "notes", "Updated note #%d" % note_id)
    return {"id": note_id, "title": new_title, "body": new_body, "updated_at": now, "synced": False}


@router.post("/{note_id}/ack")
def acknowledge_sync(note_id: int):
    with get_db() as db:
        existing = db.execute("SELECT id FROM notes WHERE id = ?", (note_id,)).fetchone()
        if not existing:
            return {"error": "Note not found"}
        db.execute("UPDATE notes SET synced = 1 WHERE id = ?", (note_id,))
        db.commit()
    return {"id": note_id, "synced": True}


@router.delete("/{note_id}")
def delete_note(note_id: int):
    now = datetime.now().isoformat()
    with get_db() as db:
        existing = db.execute("SELECT id FROM notes WHERE id = ?", (note_id,)).fetchone()
        if not existing:
            return {"error": "Note not found"}
        db.execute(
            "UPDATE notes SET deleted = 1, updated_at = ?, synced = 0 WHERE id = ?",
            (now, note_id),
        )
        db.commit()
    log_event("info", "notes", "Soft-deleted note #%d" % note_id)
    return {"id": note_id, "deleted": True}


@router.post("/{note_id}/restore")
def restore_note(note_id: int):
    now = datetime.now().isoformat()
    with get_db() as db:
        existing = db.execute("SELECT id FROM notes WHERE id = ?", (note_id,)).fetchone()
        if not existing:
            return {"error": "Note not found"}
        db.execute(
            "UPDATE notes SET deleted = 0, updated_at = ?, synced = 0 WHERE id = ?",
            (now, note_id),
        )
        db.commit()
    return {"id": note_id, "restored": True}


def _call_llm_for_json(prompt_text):
    """Call LLM directly without Bella personality. Returns raw text or None."""
    from bella_brain import BellaBrain

    brain = BellaBrain()
    providers = brain._get_available_providers()

    for provider in providers:
        try:
            key_map = {
                "GROQ_API_KEY": "groq",
                "CEREBRAS_API_KEY": "cerebras",
                "SAMBANOVA_API_KEY": "sambanova",
            }
            api_key = brain.api_keys.get(key_map[provider["env_key"]], "")
            headers = {
                "Authorization": "Bearer " + api_key,
                "Content-Type": "application/json",
            }
            payload = {
                "model": provider["model"],
                "messages": [
                    {
                        "role": "system",
                        "content": "You are a JSON formatting assistant. Output ONLY valid JSON. No markdown backticks. No explanation. No conversation. Just the JSON object.",
                    },
                    {"role": "user", "content": prompt_text},
                ],
                "max_tokens": 1024,
                "temperature": 0.3,
            }
            with httpx.Client(timeout=30) as client:
                resp = client.post(provider["base_url"], headers=headers, json=payload)
                if resp.status_code == 200:
                    data = resp.json()
                    text = data["choices"][0]["message"]["content"]
                    print("[NoteStructure] %s returned: %s" % (provider["name"], text[:300]))
                    return text
                else:
                    print("[NoteStructure] %s HTTP %d" % (provider["name"], resp.status_code))
        except Exception as e:
            print("[NoteStructure] %s error: %s" % (provider["name"], str(e)))
            continue
    return None


def _call_llm_plain(prompt_text):
    """Call LLM for plain text response (summaries). Returns text or None."""
    from bella_brain import BellaBrain

    brain = BellaBrain()
    providers = brain._get_available_providers()

    for provider in providers:
        try:
            key_map = {
                "GROQ_API_KEY": "groq",
                "CEREBRAS_API_KEY": "cerebras",
                "SAMBANOVA_API_KEY": "sambanova",
            }
            api_key = brain.api_keys.get(key_map[provider["env_key"]], "")
            headers = {
                "Authorization": "Bearer " + api_key,
                "Content-Type": "application/json",
            }
            payload = {
                "model": provider["model"],
                "messages": [
                    {
                        "role": "system",
                        "content": "You are a concise summarizer. Write short, clear summaries in plain text. No JSON, no markdown, no bullet points unless asked. Just natural prose.",
                    },
                    {"role": "user", "content": prompt_text},
                ],
                "max_tokens": 512,
                "temperature": 0.3,
            }
            with httpx.Client(timeout=30) as client:
                resp = client.post(provider["base_url"], headers=headers, json=payload)
                if resp.status_code == 200:
                    data = resp.json()
                    text = data["choices"][0]["message"]["content"]
                    print("[NoteSummary] %s returned: %s" % (provider["name"], text[:200]))
                    return text
                else:
                    print("[NoteSummary] %s HTTP %d" % (provider["name"], resp.status_code))
        except Exception as e:
            print("[NoteSummary] %s error: %s" % (provider["name"], str(e)))
            continue
    return None


def _extract_title_body(raw_text, fallback_title, fallback_body):
    """Extract title and body from LLM response using regex."""
    title = fallback_title
    body = fallback_body

    if not raw_text:
        return title, body

    title_match = re.search(r'"title"\s*:\s*"([^"]+)"', raw_text)
    if title_match:
        title = title_match.group(1)

    body_match = re.search(r'"body"\s*:\s*"([\s\S]+)', raw_text)
    if body_match:
        raw_body = body_match.group(1)
        raw_body = re.sub(r'"\s*\}?\s*$', '', raw_body)
        raw_body = raw_body.replace('\\n', '\n')
        raw_body = raw_body.replace('\\"', '"')
        raw_body = raw_body.strip()
        if raw_body:
            body = raw_body

    return title, body


def process_note_audio_job(job_id: int, save_path: str, device_id: str, hint: Optional[str], model_name: str = "small"):
    """Background task to run transcription, LLM processing, and note saving in a worker thread."""
    import os
    from routers.audio import transcribe_file

    now = datetime.now().isoformat()
    # 1. Update status to 'processing'
    with get_db() as db:
        db.execute(
            "UPDATE note_jobs SET status = 'processing', updated_at = ? WHERE id = ?",
            (now, job_id)
        )
        db.commit()

    try:
        # 2. Transcribe
        whisper_result = transcribe_file(save_path, model_name=model_name)
        transcript = whisper_result["text"]

        if not transcript or transcript.strip() == "":
            raise ValueError("No speech detected in audio")

        # 3. LLM structuring
        hint_text = ""
        if hint:
            hint_text = " The user asked for: %s." % hint

        prompt = (
            "Turn this spoken transcript into a clean structured note.%s\n\n"
            "Transcript:\n\"%s\"\n\n"
            "Return a JSON object with two keys: title and body.\n"
            "Example: {\"title\": \"Meeting Notes\", \"body\": \"- item one\\n- item two\"}\n\n"
            "Rules:\n"
            "- Title: 3-6 descriptive words\n"
            "- Body structure:\n"
            "  * Use markdown-style headers/subsections (## or **bold**) to break up distinct topics/sections within the content if it warrants it, rather than just a flat bullet list.\n"
            "  * Use nested bullet points where there is a clear hierarchy (main point -> sub-points).\n"
            "  * If the content is naturally a single short thought (not lecture-style), keep it simple — do not force unnecessary structure onto a one-sentence note.\n"
            "- Remove filler words (um, uh, like, okay so)\n"
            "- Preserve important specifics: names, dates, times, numbers, technical terms, formulas — do not paraphrase these away\n"
            "- Use \\n for newlines in body\n"
            "- Output ONLY the JSON"
        ) % (hint_text, transcript)

        raw_llm = _call_llm_for_json(prompt)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        fallback_title = "Voice Note %s" % timestamp
        title, body = _extract_title_body(raw_llm, fallback_title, transcript)

        # 4. Generate summary
        summary_prompt = (
            "Summarize this in 2-3 sentences. Be concise and capture the key points:\n\n"
            "\"%s\""
        ) % transcript
        summary = _call_llm_plain(summary_prompt)
        if not summary:
            summary = ""

        # 5. Save the note with transcript and summary
        note_now = datetime.now().isoformat()
        with get_db() as db:
            cursor = db.execute(
                "INSERT INTO notes (device_id, title, body, transcript, summary, created_at, updated_at, synced, deleted) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, 0, 0)",
                (device_id, title, body, transcript, summary, note_now, note_now),
            )
            note_id = cursor.lastrowid

            # Update job status to 'done'
            db.execute(
                "UPDATE note_jobs SET status = 'done', note_id = ?, updated_at = ? WHERE id = ?",
                (note_id, note_now, job_id)
            )
            db.commit()

        log_event("info", "notes", "Created note #%d from background job #%d: %s" % (note_id, job_id, title))

    except Exception as e:
        error_msg = str(e)
        log_event("error", "notes", "Background audio job #%d failed: %s" % (job_id, error_msg))
        err_now = datetime.now().isoformat()
        with get_db() as db:
            db.execute(
                "UPDATE note_jobs SET status = 'failed', error = ?, updated_at = ? WHERE id = ?",
                (error_msg, err_now, job_id)
            )
            db.commit()


@router.post("/from-audio")
async def create_note_from_audio(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    device_id: Optional[str] = Form("bella-phone"),
    hint: Optional[str] = Form(None),
    accuracy: Optional[str] = Form("basic"),
):
    """Voice-to-notes (async): Saves file, spawns background transcription, returns job details."""
    import os

    if accuracy == "basic" or not accuracy:
        model_name = "small"
    elif accuracy == "extreme":
        model_name = "medium"
    elif accuracy in ("small", "medium"):
        model_name = accuracy
    else:
        raise HTTPException(status_code=400, detail="Invalid accuracy level. Must be 'basic' or 'extreme'")

    UPLOAD_DIR = os.path.join(os.path.dirname(__file__), "..", "uploads")
    os.makedirs(UPLOAD_DIR, exist_ok=True)

    import uuid
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_filename = "note_audio_%s_%s_%s_%s" % (device_id, timestamp, uuid.uuid4().hex[:8], file.filename)
    save_path = os.path.join(UPLOAD_DIR, safe_filename)

    file_content = await file.read()
    with open(save_path, "wb") as f:
        f.write(file_content)

    now = datetime.now().isoformat()
    with get_db() as db:
        cursor = db.execute(
            "INSERT INTO note_jobs (device_id, status, file_path, hint, created_at, updated_at) "
            "VALUES (?, 'pending', ?, ?, ?, ?)",
            (device_id, save_path, hint, now, now)
        )
        db.commit()
        job_id = cursor.lastrowid

    log_event("info", "notes", "Queued audio note job #%d: %s (model: %s)" % (job_id, safe_filename, model_name))

    # Spawn background task in Starlette threadpool
    background_tasks.add_task(process_note_audio_job, job_id, save_path, device_id, hint, model_name)

    return {"job_id": job_id, "status": "pending"}


@router.get("/jobs/{job_id}")
def get_note_job(job_id: int):
    """Get status of a note generation background job."""
    with get_db() as db:
        row = db.execute("SELECT * FROM note_jobs WHERE id = ?", (job_id,)).fetchone()
        if not row:
            return {"error": "Job not found"}
        return dict(row)

