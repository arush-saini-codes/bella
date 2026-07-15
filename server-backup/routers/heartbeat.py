"""
Heartbeat endpoints — device registration and status tracking.
Backward-compatible: ESP32 firmware doesn't need any changes.
"""

from fastapi import APIRouter, Request, Query
from datetime import datetime
from database import get_db, log_event
from typing import Optional

router = APIRouter()

@router.post("/heartbeat")
def post_heartbeat(
    request: Request,
    device_id: str,
    status: str = "online",
    rssi: Optional[int] = None,
    ssid: Optional[str] = None,
    firmware: Optional[str] = None
):
    """
    Devices call this every 30s to register themselves as alive.
    
    Required: device_id, status (query params — same as Phase 1)
    Optional new params: rssi, ssid, firmware (ESP32 can add these later)
    """
    now = datetime.now().isoformat()
    client_ip = request.client.host if request.client else "unknown"

    with get_db() as db:
        # Upsert device
        existing = db.execute(
            "SELECT device_id FROM devices WHERE device_id = ?",
            (device_id,)
        ).fetchone()

        if existing:
            db.execute("""
                UPDATE devices 
                SET status = ?, last_seen = ?, total_heartbeats = total_heartbeats + 1,
                    last_ip = ?, last_rssi = ?, last_ssid = ?, firmware_version = COALESCE(?, firmware_version)
                WHERE device_id = ?
            """, (status, now, client_ip, rssi, ssid, firmware, device_id))
        else:
            db.execute("""
                INSERT INTO devices (device_id, status, first_seen, last_seen, total_heartbeats, last_ip, last_rssi, last_ssid, firmware_version)
                VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?)
            """, (device_id, status, now, now, client_ip, rssi, ssid, firmware))

        # Log this heartbeat
        db.execute("""
            INSERT INTO heartbeat_log (device_id, timestamp, status, ip_address, rssi, ssid, endpoint_used)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (device_id, now, status, client_ip, rssi, ssid, "funnel" if "tailcec" in (request.url.hostname or "") else "local"))

        db.commit()

    return {"received": True, "device_id": device_id}


@router.get("/heartbeat")
def get_heartbeat():
    """Returns the status of all known devices (backward-compatible)."""
    with get_db() as db:
        devices = db.execute("SELECT * FROM devices ORDER BY last_seen DESC").fetchall()
        return {row["device_id"]: dict(row) for row in devices}
