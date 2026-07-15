"""
Alarms Router — CRUD + toggle endpoints for Bella server-side alarm storage.
"""

import json
from datetime import datetime
from typing import Optional, List
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field
from database import get_db, log_event

router = APIRouter(prefix="/alarms", tags=["alarms"])


class AlarmCreate(BaseModel):
    hour: int = Field(..., ge=0, le=23)
    minute: int = Field(..., ge=0, le=59)
    label: Optional[str] = ""
    enabled: Optional[bool] = True
    repeat_days: Optional[List[int]] = Field(default_factory=list)
    sound: Optional[str] = "default"
    device_id: Optional[str] = "bella-phone"


class AlarmUpdate(BaseModel):
    hour: Optional[int] = Field(None, ge=0, le=23)
    minute: Optional[int] = Field(None, ge=0, le=59)
    label: Optional[str] = None
    enabled: Optional[bool] = None
    repeat_days: Optional[List[int]] = None
    sound: Optional[str] = None


def _format_alarm_row(row) -> dict:
    d = dict(row)
    if "repeat_days" in d and isinstance(d["repeat_days"], str):
        try:
            d["repeat_days"] = json.loads(d["repeat_days"])
        except Exception:
            d["repeat_days"] = []
    d["enabled"] = bool(d.get("enabled", 1))
    d["deleted"] = bool(d.get("deleted", 0))
    return d


@router.post("/")
def create_alarm(alarm: AlarmCreate):
    """Create a new alarm."""
    now = datetime.now().isoformat()
    enabled_int = 1 if alarm.enabled else 0
    repeat_days_str = json.dumps(alarm.repeat_days or [])

    with get_db() as db:
        cursor = db.execute("""
            INSERT INTO alarms (hour, minute, label, enabled, repeat_days, sound, device_id, created_at, updated_at, deleted)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
        """, (alarm.hour, alarm.minute, alarm.label or "", enabled_int, repeat_days_str, alarm.sound or "default", alarm.device_id or "bella-phone", now, now))
        db.commit()
        alarm_id = cursor.lastrowid

        row = db.execute("SELECT * FROM alarms WHERE id = ?", (alarm_id,)).fetchone()

    log_event("info", "alarms", f"Created alarm #{alarm_id}: {alarm.hour:02d}:{alarm.minute:02d} ({alarm.label})")
    formatted = _format_alarm_row(row)
    return {
        "id": alarm_id,
        "status": "created",
        **formatted
    }


@router.get("/")
def list_alarms(
    device_id: Optional[str] = None,
    enabled_only: bool = False
):
    """List all active alarms (excluding deleted=1). Optionally filter by device_id or enabled=1."""
    query = "SELECT * FROM alarms WHERE deleted = 0"
    params = []

    if device_id:
        query += " AND device_id = ?"
        params.append(device_id)

    if enabled_only:
        query += " AND enabled = 1"

    query += " ORDER BY hour ASC, minute ASC"

    with get_db() as db:
        rows = db.execute(query, params).fetchall()

    return {"alarms": [_format_alarm_row(r) for r in rows]}


@router.get("/{alarm_id}")
def get_alarm(alarm_id: int):
    """Get a single alarm by ID. 404 if missing or deleted."""
    with get_db() as db:
        row = db.execute("SELECT * FROM alarms WHERE id = ? AND deleted = 0", (alarm_id,)).fetchone()

    if not row:
        raise HTTPException(status_code=404, detail="Alarm not found")

    return {"alarm": _format_alarm_row(row)}


@router.put("/{alarm_id}")
def update_alarm(alarm_id: int, update_data: AlarmUpdate):
    """Update fields on an existing alarm."""
    with get_db() as db:
        row = db.execute("SELECT * FROM alarms WHERE id = ? AND deleted = 0", (alarm_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Alarm not found")

        current = dict(row)
        updates = []
        params = []

        if update_data.hour is not None:
            updates.append("hour = ?")
            params.append(update_data.hour)
        if update_data.minute is not None:
            updates.append("minute = ?")
            params.append(update_data.minute)
        if update_data.label is not None:
            updates.append("label = ?")
            params.append(update_data.label)
        if update_data.enabled is not None:
            updates.append("enabled = ?")
            params.append(1 if update_data.enabled else 0)
        if update_data.repeat_days is not None:
            updates.append("repeat_days = ?")
            params.append(json.dumps(update_data.repeat_days))
        if update_data.sound is not None:
            updates.append("sound = ?")
            params.append(update_data.sound)

        if updates:
            now = datetime.now().isoformat()
            updates.append("updated_at = ?")
            params.append(now)
            params.append(alarm_id)

            db.execute(f"UPDATE alarms SET {', '.join(updates)} WHERE id = ?", params)
            db.commit()

        updated_row = db.execute("SELECT * FROM alarms WHERE id = ?", (alarm_id,)).fetchone()

    formatted = _format_alarm_row(updated_row)
    log_event("info", "alarms", f"Updated alarm #{alarm_id}")
    return {
        "id": alarm_id,
        "status": "updated",
        **formatted
    }


@router.delete("/{alarm_id}")
def delete_alarm(alarm_id: int):
    """Soft delete an alarm (deleted=1)."""
    now = datetime.now().isoformat()
    with get_db() as db:
        row = db.execute("SELECT id FROM alarms WHERE id = ? AND deleted = 0", (alarm_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Alarm not found")

        db.execute("UPDATE alarms SET deleted = 1, updated_at = ? WHERE id = ?", (now, alarm_id))
        db.commit()

    log_event("info", "alarms", f"Deleted alarm #{alarm_id}")
    return {"id": alarm_id, "deleted": True}


@router.post("/{alarm_id}/toggle")
def toggle_alarm(alarm_id: int):
    """Toggle enabled status of an alarm between 0 and 1."""
    now = datetime.now().isoformat()
    with get_db() as db:
        row = db.execute("SELECT id, enabled FROM alarms WHERE id = ? AND deleted = 0", (alarm_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Alarm not found")

        new_enabled = 0 if row["enabled"] else 1
        db.execute("UPDATE alarms SET enabled = ?, updated_at = ? WHERE id = ?", (new_enabled, now, alarm_id))
        db.commit()

    log_event("info", "alarms", f"Toggled alarm #{alarm_id} -> enabled={bool(new_enabled)}")
    return {"id": alarm_id, "enabled": bool(new_enabled)}
