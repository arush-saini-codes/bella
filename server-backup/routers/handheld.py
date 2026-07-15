"""
Handheld Router — WiFi credentials, custom 320x240 wallpaper, and offline private files for ESP32 handheld.
"""

import os
import io
import uuid
import mimetypes
from datetime import datetime
from typing import Optional
from fastapi import APIRouter, HTTPException, UploadFile, File, Form
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from database import get_db, log_event

router = APIRouter(prefix="/handheld", tags=["handheld"])

HANDHELD_DIR = os.path.join(os.path.dirname(__file__), "..", "data", "handheld")
HANDHELD_FILES_DIR = os.path.join(HANDHELD_DIR, "files")
HANDHELD_THUMB_DIR = os.path.join(HANDHELD_FILES_DIR, ".thumbnails")
WALLPAPER_PATH = os.path.join(HANDHELD_DIR, "wallpaper.jpg")

os.makedirs(HANDHELD_DIR, exist_ok=True)
os.makedirs(HANDHELD_FILES_DIR, exist_ok=True)
os.makedirs(HANDHELD_THUMB_DIR, exist_ok=True)


# --- Models ---
class WifiCreate(BaseModel):
    ssid: str
    password: str
    priority: int = 0


class WifiUpdate(BaseModel):
    ssid: Optional[str] = None
    password: Optional[str] = None
    priority: Optional[int] = None


# --- 2a. WiFi Credentials Endpoints ---

@router.post("/wifi")
def add_wifi(wifi: WifiCreate):
    """Add a WiFi network or update existing (if not deleted)."""
    now = datetime.now().isoformat()
    with get_db() as db:
        row = db.execute("SELECT id FROM wifi_credentials WHERE ssid = ? AND deleted = 0", (wifi.ssid,)).fetchone()
        if row:
            wifi_id = row["id"]
            db.execute("UPDATE wifi_credentials SET password = ?, priority = ? WHERE id = ?", (wifi.password, wifi.priority, wifi_id))
            db.commit()
            log_event("info", "handheld", f"Updated WiFi #{wifi_id} ({wifi.ssid})")
        else:
            cursor = db.execute("""
                INSERT INTO wifi_credentials (ssid, password, priority, added_by, created_at, deleted)
                VALUES (?, ?, ?, 'bella-phone', ?, 0)
            """, (wifi.ssid, wifi.password, wifi.priority, now))
            db.commit()
            wifi_id = cursor.lastrowid
            log_event("info", "handheld", f"Added WiFi #{wifi_id} ({wifi.ssid})")

    return {
        "id": wifi_id,
        "status": "added",
        "ssid": wifi.ssid
    }


@router.get("/wifi")
def list_wifi():
    """List all WiFi networks ordered by priority DESC (excluding deleted)."""
    with get_db() as db:
        rows = db.execute("SELECT id, ssid, password, priority FROM wifi_credentials WHERE deleted = 0 ORDER BY priority DESC").fetchall()

    networks = [
        {
            "id": r["id"],
            "ssid": r["ssid"],
            "password": r["password"],
            "priority": r["priority"]
        }
        for r in rows
    ]
    return {"networks": networks}


@router.delete("/wifi/{wifi_id}")
def delete_wifi(wifi_id: int):
    """Soft delete a WiFi credential."""
    with get_db() as db:
        row = db.execute("SELECT id FROM wifi_credentials WHERE id = ? AND deleted = 0", (wifi_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="WiFi network not found")

        db.execute("UPDATE wifi_credentials SET deleted = 1 WHERE id = ?", (wifi_id,))
        db.commit()

    log_event("info", "handheld", f"Deleted WiFi #{wifi_id}")
    return {"id": wifi_id, "deleted": True}


@router.put("/wifi/{wifi_id}")
def update_wifi(wifi_id: int, wifi: WifiUpdate):
    """Update fields on a WiFi credential."""
    with get_db() as db:
        row = db.execute("SELECT id FROM wifi_credentials WHERE id = ? AND deleted = 0", (wifi_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="WiFi network not found")

        updates = []
        params = []
        if wifi.ssid is not None:
            updates.append("ssid = ?")
            params.append(wifi.ssid)
        if wifi.password is not None:
            updates.append("password = ?")
            params.append(wifi.password)
        if wifi.priority is not None:
            updates.append("priority = ?")
            params.append(wifi.priority)

        if updates:
            params.append(wifi_id)
            db.execute(f"UPDATE wifi_credentials SET {', '.join(updates)} WHERE id = ?", params)
            db.commit()

    log_event("info", "handheld", f"Updated WiFi #{wifi_id}")
    return {"id": wifi_id, "status": "updated"}


# --- 2b. Wallpaper Endpoints ---

@router.post("/wallpaper")
async def upload_wallpaper(file: UploadFile = File(...)):
    """Upload and resize wallpaper to exactly 320x240 JPEG quality 85."""
    try:
        from PIL import Image, ImageOps
    except ImportError:
        raise HTTPException(status_code=500, detail="Pillow (PIL) not installed")

    content = await file.read()
    try:
        img = Image.open(io.BytesIO(content))
        img = ImageOps.exif_transpose(img)
        if img.mode != "RGB":
            img = img.convert("RGB")
        resized = img.resize((320, 240), Image.Resampling.LANCZOS)
        resized.save(WALLPAPER_PATH, format="JPEG", quality=85)
    except Exception as e:
        log_event("error", "handheld", f"Wallpaper processing failed: {e}")
        raise HTTPException(status_code=400, detail=f"Invalid image format: {e}")

    size = os.path.getsize(WALLPAPER_PATH)
    log_event("info", "handheld", f"Uploaded new wallpaper ({size} bytes)")
    return {"status": "uploaded", "size": size}


@router.get("/wallpaper")
def get_wallpaper():
    """Serve the 320x240 wallpaper JPEG."""
    if not os.path.exists(WALLPAPER_PATH):
        raise HTTPException(status_code=404, detail="No wallpaper set")
    return FileResponse(WALLPAPER_PATH, media_type="image/jpeg", filename="wallpaper.jpg")


@router.delete("/wallpaper")
def delete_wallpaper():
    """Delete the custom wallpaper."""
    if os.path.exists(WALLPAPER_PATH):
        try:
            os.remove(WALLPAPER_PATH)
        except Exception as e:
            log_event("error", "handheld", f"Failed to delete wallpaper: {e}")
            raise HTTPException(status_code=500, detail="Could not delete wallpaper file")
    log_event("info", "handheld", "Deleted wallpaper")
    return {"status": "deleted"}


# --- 2c. Private Handheld Images / Files Endpoints ---

@router.post("/files/upload")
async def upload_handheld_file(
    file: UploadFile = File(...),
    label: Optional[str] = Form("")
):
    """Upload a file for handheld offline access and generate 320x240 thumbnail if image."""
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    unique_id = uuid.uuid4().hex[:8]
    safe_name = f"{timestamp}_{unique_id}_{file.filename}"
    abs_path = os.path.join(HANDHELD_FILES_DIR, safe_name)

    content = await file.read()
    with open(abs_path, "wb") as f:
        f.write(content)

    file_size = len(content)
    mime_type = file.content_type or mimetypes.guess_type(file.filename)[0] or "application/octet-stream"

    # Generate thumbnail
    if mime_type.startswith("image/"):
        try:
            from PIL import Image, ImageOps
            img = Image.open(abs_path)
            img = ImageOps.exif_transpose(img)
            if img.mode != "RGB":
                img = img.convert("RGB")
            img.thumbnail((320, 240))
            thumb_name = f"thumb_{safe_name}.jpg"
            thumb_path = os.path.join(HANDHELD_THUMB_DIR, thumb_name)
            img.save(thumb_path, format="JPEG", quality=80)
        except Exception as e:
            log_event("error", "handheld", f"Thumbnail generation failed for {safe_name}: {e}")

    now = datetime.now().isoformat()
    with get_db() as db:
        cursor = db.execute("""
            INSERT INTO handheld_files (original_filename, stored_path, file_size, mime_type, label, created_at, deleted)
            VALUES (?, ?, ?, ?, ?, ?, 0)
        """, (file.filename, safe_name, file_size, mime_type, label or "", now))
        db.commit()
        file_id = cursor.lastrowid

    log_event("info", "handheld", f"Uploaded handheld file #{file_id}: {file.filename} ({label})")
    return {
        "id": file_id,
        "status": "uploaded",
        "filename": file.filename,
        "label": label or ""
    }


@router.get("/files")
def list_handheld_files():
    """List all handheld files (excluding deleted)."""
    with get_db() as db:
        rows = db.execute("SELECT id, original_filename, stored_path, file_size, mime_type, label, created_at FROM handheld_files WHERE deleted = 0 ORDER BY created_at DESC").fetchall()

    files = [dict(r) for r in rows]
    return {"files": files}


@router.get("/files/{file_id}")
def get_handheld_file(file_id: int):
    """Download full handheld file by ID."""
    with get_db() as db:
        row = db.execute("SELECT stored_path, original_filename, mime_type FROM handheld_files WHERE id = ? AND deleted = 0", (file_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="File not found")

    abs_path = os.path.join(HANDHELD_FILES_DIR, row["stored_path"])
    if not os.path.exists(abs_path):
        raise HTTPException(status_code=404, detail="Physical file missing on disk")

    return FileResponse(abs_path, media_type=row["mime_type"], filename=row["original_filename"])


@router.get("/files/{file_id}/thumbnail")
def get_handheld_file_thumbnail(file_id: int):
    """Serve 320x240 thumbnail for handheld file."""
    with get_db() as db:
        row = db.execute("SELECT stored_path, mime_type FROM handheld_files WHERE id = ? AND deleted = 0", (file_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="File not found")

    stored_path = row["stored_path"]
    thumb_path = os.path.join(HANDHELD_THUMB_DIR, f"thumb_{stored_path}.jpg")
    if os.path.exists(thumb_path):
        return FileResponse(thumb_path, media_type="image/jpeg", filename=f"thumb_{stored_path}.jpg")

    abs_path = os.path.join(HANDHELD_FILES_DIR, stored_path)
    if os.path.exists(abs_path) and (row["mime_type"] or "").startswith("image/"):
        return FileResponse(abs_path, media_type=row["mime_type"] or "image/jpeg")

    raise HTTPException(status_code=404, detail="Thumbnail not available")


@router.delete("/files/{file_id}")
def delete_handheld_file(file_id: int):
    """Soft delete handheld file and remove physical files from disk."""
    with get_db() as db:
        row = db.execute("SELECT stored_path FROM handheld_files WHERE id = ? AND deleted = 0", (file_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="File not found")

        stored_path = row["stored_path"]
        db.execute("UPDATE handheld_files SET deleted = 1 WHERE id = ?", (file_id,))
        db.commit()

    abs_path = os.path.join(HANDHELD_FILES_DIR, stored_path)
    thumb_path = os.path.join(HANDHELD_THUMB_DIR, f"thumb_{stored_path}.jpg")

    if os.path.exists(abs_path):
        try:
            os.remove(abs_path)
        except Exception as e:
            log_event("warning", "handheld", f"Could not delete file {abs_path}: {e}")

    if os.path.exists(thumb_path):
        try:
            os.remove(thumb_path)
        except Exception:
            pass

    log_event("info", "handheld", f"Deleted handheld file #{file_id}")
    return {"id": file_id, "deleted": True}
