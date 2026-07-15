"""
Memories API — Bella's knowledge about the user.
Facts are extracted from conversations and stored as entity-attribute-value triples.

Examples:
  entity="arush", attribute="exam_date_ds", value="July 5, 2026"
  entity="arush", attribute="college", value="XYZ University"
  entity="arush", attribute="mess_card_number", value="1234"
  entity="room_sensor", attribute="last_temp", value="28.5C"

Phase 8 LLM will populate these automatically from conversations.
For now, they can be added manually or via 'remember' tasks.
"""

from fastapi import APIRouter, Query
from datetime import datetime
from database import get_db, log_event
from typing import Optional
from pydantic import BaseModel

router = APIRouter(prefix="/memories", tags=["memories"])


class MemoryCreate(BaseModel):
    entity: str
    attribute: str
    value: str
    confidence: Optional[float] = 1.0
    source: Optional[str] = "manual"


class MemoryQuery(BaseModel):
    query: str


@router.post("/")
def add_memory(mem: MemoryCreate):
    """
    Store a fact. If the same entity+attribute exists, the old one gets
    marked superseded and the new one becomes current. This is how
    Bella handles updates — "I moved to hostel B" supersedes "I live in hostel A".
    """
    now = datetime.now().isoformat()
    with get_db() as db:
        # Supersede existing facts with same entity+attribute
        db.execute("""
            UPDATE memories SET superseded = 1, updated_at = ?
            WHERE entity = ? AND attribute = ? AND superseded = 0
        """, (now, mem.entity.lower(), mem.attribute.lower()))

        # Insert new fact
        cursor = db.execute("""
            INSERT INTO memories (entity, attribute, value, confidence, source, created_at, updated_at, superseded)
            VALUES (?, ?, ?, ?, ?, ?, ?, 0)
        """, (mem.entity.lower(), mem.attribute.lower(), mem.value, mem.confidence, mem.source, now, now))
        db.commit()
        mem_id = cursor.lastrowid

    log_event("info", "memories", f"Stored: {mem.entity}.{mem.attribute} = {mem.value}")
    return {"id": mem_id, "entity": mem.entity, "attribute": mem.attribute, "value": mem.value}


@router.get("/")
def list_memories(
    entity: Optional[str] = None,
    include_superseded: bool = False,
    limit: int = Query(default=100, le=1000)
):
    """List all current memories, optionally filtered by entity."""
    with get_db() as db:
        if entity and include_superseded:
            rows = db.execute(
                "SELECT * FROM memories WHERE entity = ? ORDER BY updated_at DESC LIMIT ?",
                (entity.lower(), limit)
            ).fetchall()
        elif entity:
            rows = db.execute(
                "SELECT * FROM memories WHERE entity = ? AND superseded = 0 ORDER BY updated_at DESC LIMIT ?",
                (entity.lower(), limit)
            ).fetchall()
        elif include_superseded:
            rows = db.execute(
                "SELECT * FROM memories ORDER BY updated_at DESC LIMIT ?", (limit,)
            ).fetchall()
        else:
            rows = db.execute(
                "SELECT * FROM memories WHERE superseded = 0 ORDER BY updated_at DESC LIMIT ?", (limit,)
            ).fetchall()

        return {"memories": [dict(r) for r in rows], "count": len(rows)}


@router.get("/about/{entity}")
def get_entity_facts(entity: str):
    """Get all current facts about a specific entity (e.g., 'arush', 'bella')."""
    with get_db() as db:
        rows = db.execute(
            "SELECT attribute, value, confidence, source, updated_at FROM memories WHERE entity = ? AND superseded = 0 ORDER BY attribute",
            (entity.lower(),)
        ).fetchall()

        facts = {row["attribute"]: {"value": row["value"], "confidence": row["confidence"], "source": row["source"], "updated_at": row["updated_at"]} for row in rows}
        return {"entity": entity, "facts": facts, "count": len(facts)}


@router.get("/search")
def search_memories(q: str, limit: int = Query(default=20, le=100)):
    """
    Simple text search across memories.
    Phase 8 will add semantic/embedding search.
    """
    with get_db() as db:
        rows = db.execute("""
            SELECT * FROM memories 
            WHERE superseded = 0 
            AND (entity LIKE ? OR attribute LIKE ? OR value LIKE ?)
            ORDER BY updated_at DESC LIMIT ?
        """, (f"%{q}%", f"%{q}%", f"%{q}%", limit)).fetchall()

        return {"query": q, "results": [dict(r) for r in rows], "count": len(rows)}


@router.delete("/{memory_id}")
def delete_memory(memory_id: int):
    """Permanently delete a memory by id."""
    with get_db() as db:
        existing = db.execute("SELECT id FROM memories WHERE id = ?", (memory_id,)).fetchone()
        if not existing:
            return {"error": "Memory not found"}

        db.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
        db.commit()

    log_event("info", "memories", f"Deleted memory #{memory_id}")
    return {"id": memory_id, "deleted": True}
