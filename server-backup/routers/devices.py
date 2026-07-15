"""
Device dashboard — detailed device info, heartbeat history, server stats.
"""

from fastapi import APIRouter, Query
from datetime import datetime, timedelta
from database import get_db, DB_PATH
from typing import Optional
import os

router = APIRouter(prefix="/devices", tags=["devices"])

@router.get("/")
def list_devices():
    """List all registered devices with their current status."""
    with get_db() as db:
        devices = db.execute("""
            SELECT device_id, status, first_seen, last_seen, total_heartbeats,
                   last_ip, last_rssi, last_ssid, firmware_version
            FROM devices ORDER BY last_seen DESC
        """).fetchall()

        result = []
        for d in devices:
            d = dict(d)
            # Calculate if device is actually online (seen in last 90s)
            try:
                last = datetime.fromisoformat(d["last_seen"])
                d["is_online"] = (datetime.now() - last).total_seconds() < 90
            except:
                d["is_online"] = False
            result.append(d)

        return {"devices": result, "count": len(result)}


@router.get("/{device_id}")
def get_device(device_id: str):
    """Get detailed info for a specific device."""
    with get_db() as db:
        device = db.execute(
            "SELECT * FROM devices WHERE device_id = ?", (device_id,)
        ).fetchone()

        if not device:
            return {"error": "Device not found"}

        device = dict(device)

        # Online check
        try:
            last = datetime.fromisoformat(device["last_seen"])
            device["is_online"] = (datetime.now() - last).total_seconds() < 90
            device["seconds_since_last_seen"] = int((datetime.now() - last).total_seconds())
        except:
            device["is_online"] = False

        return device


@router.get("/{device_id}/heartbeats")
def get_heartbeat_history(
    device_id: str,
    limit: int = Query(default=50, le=500),
    hours: Optional[int] = Query(default=None, description="Filter to last N hours")
):
    """Get heartbeat history for a device."""
    with get_db() as db:
        if hours:
            cutoff = (datetime.now() - timedelta(hours=hours)).isoformat()
            rows = db.execute("""
                SELECT * FROM heartbeat_log 
                WHERE device_id = ? AND timestamp > ?
                ORDER BY timestamp DESC LIMIT ?
            """, (device_id, cutoff, limit)).fetchall()
        else:
            rows = db.execute("""
                SELECT * FROM heartbeat_log 
                WHERE device_id = ? ORDER BY timestamp DESC LIMIT ?
            """, (device_id, limit)).fetchall()

        return {
            "device_id": device_id,
            "heartbeats": [dict(r) for r in rows],
            "count": len(rows)
        }


@router.get("/{device_id}/stats")
def get_device_stats(device_id: str):
    """Get stats summary for a device."""
    with get_db() as db:
        device = db.execute(
            "SELECT * FROM devices WHERE device_id = ?", (device_id,)
        ).fetchone()

        if not device:
            return {"error": "Device not found"}

        # Heartbeats in last hour
        one_hour_ago = (datetime.now() - timedelta(hours=1)).isoformat()
        last_hour = db.execute("""
            SELECT COUNT(*) as count FROM heartbeat_log
            WHERE device_id = ? AND timestamp > ?
        """, (device_id, one_hour_ago)).fetchone()["count"]

        # Heartbeats in last 24 hours
        one_day_ago = (datetime.now() - timedelta(hours=24)).isoformat()
        last_day = db.execute("""
            SELECT COUNT(*) as count FROM heartbeat_log
            WHERE device_id = ? AND timestamp > ?
        """, (device_id, one_day_ago)).fetchone()["count"]

        # Uptime estimate (% of expected heartbeats received in last hour)
        # Expected: 1 every 30s = 120 per hour
        uptime_pct = round(min(last_hour / 120 * 100, 100), 1)

        return {
            "device_id": device_id,
            "total_heartbeats": device["total_heartbeats"],
            "heartbeats_last_hour": last_hour,
            "heartbeats_last_24h": last_day,
            "uptime_last_hour_pct": uptime_pct,
            "first_seen": device["first_seen"],
            "last_seen": device["last_seen"],
            "firmware_version": device["firmware_version"]
        }
