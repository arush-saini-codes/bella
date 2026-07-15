"""
Command endpoint — placeholder for the skill router (Phase 8).
"""

from fastapi import APIRouter
from datetime import datetime
from database import log_event

router = APIRouter()

@router.post("/command")
def post_command(text: str):
    """Echoes back whatever command text is sent. Placeholder for skill router."""
    log_event("info", "command", f"Received: {text}")
    return {"you_said": text, "response": f"Echo: {text}"}
