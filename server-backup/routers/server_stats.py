"""
Server stats and health monitoring.
"""

from fastapi import APIRouter
from datetime import datetime
from database import get_db, DB_PATH
import os
import platform
import psutil

router = APIRouter(prefix="/server", tags=["server"])

# Track server start time
SERVER_START_TIME = datetime.now()

@router.get("/stats")
def get_server_stats():
    """Server health and statistics."""
    now = datetime.now()
    uptime_seconds = (now - SERVER_START_TIME).total_seconds()

    with get_db() as db:
        device_count = db.execute("SELECT COUNT(*) as c FROM devices").fetchone()["c"]
        total_heartbeats = db.execute("SELECT COUNT(*) as c FROM heartbeat_log").fetchone()["c"]
        total_notes = db.execute("SELECT COUNT(*) as c FROM notes WHERE deleted = 0").fetchone()["c"]
        pending_tasks = db.execute("SELECT COUNT(*) as c FROM task_queue WHERE status = 'pending'").fetchone()["c"]
        log_count = db.execute("SELECT COUNT(*) as c FROM server_log").fetchone()["c"]

    # Database file size
    db_size = os.path.getsize(DB_PATH) if os.path.exists(DB_PATH) else 0

    # System info
    try:
        memory = psutil.virtual_memory()
        disk = psutil.disk_usage("/")
        cpu_pct = psutil.cpu_percent(interval=0.5)
        sys_info = {
            "cpu_percent": cpu_pct,
            "ram_total_gb": round(memory.total / (1024**3), 1),
            "ram_used_pct": memory.percent,
            "disk_total_gb": round(disk.total / (1024**3), 1),
            "disk_used_pct": round(disk.percent, 1)
        }
    except:
        sys_info = {"note": "psutil not available — install with: pip install psutil"}

    return {
        "server_name": "Bella Server",
        "version": "1.1.0",
        "started_at": SERVER_START_TIME.isoformat(),
        "uptime_seconds": int(uptime_seconds),
        "uptime_human": format_uptime(uptime_seconds),
        "registered_devices": device_count,
        "total_heartbeats_logged": total_heartbeats,
        "total_notes": total_notes,
        "pending_tasks": pending_tasks,
        "log_entries": log_count,
        "database_size_kb": round(db_size / 1024, 1),
        "system": sys_info,
        "python_version": platform.python_version(),
        "hostname": platform.node()
    }


@router.get("/logs")
def get_server_logs(limit: int = 50, level: str = None):
    """View recent server event logs."""
    with get_db() as db:
        if level:
            rows = db.execute(
                "SELECT * FROM server_log WHERE level = ? ORDER BY id DESC LIMIT ?",
                (level, limit)
            ).fetchall()
        else:
            rows = db.execute(
                "SELECT * FROM server_log ORDER BY id DESC LIMIT ?",
                (limit,)
            ).fetchall()

        return {"logs": [dict(r) for r in rows], "count": len(rows)}


def format_uptime(seconds):
    """Convert seconds to human-readable uptime."""
    days = int(seconds // 86400)
    hours = int((seconds % 86400) // 3600)
    mins = int((seconds % 3600) // 60)
    if days > 0:
        return f"{days}d {hours}h {mins}m"
    elif hours > 0:
        return f"{hours}h {mins}m"
    else:
        return f"{mins}m"
