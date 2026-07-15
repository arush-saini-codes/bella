import os
import time
import uuid
import hashlib
import shutil
import subprocess
import json
import re
import asyncio
from functools import partial
from datetime import datetime
from io import BytesIO
from typing import List

from fastapi import APIRouter, UploadFile, File, Form, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel
from starlette.requests import Request

from database import get_db, log_event

router = APIRouter(prefix="/drive", tags=["drive"])

DRIVE_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "drive")
THUMB_DIR = os.path.join(DRIVE_DIR, ".thumbnails")
CHUNKS_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "chunks")

VALID_ALBUMS = ["Camera", "Screenshots", "Videos", "WhatsApp", "Downloads", "Other"]

def ensure_album_dirs(album: str):
    if album not in VALID_ALBUMS:
        raise HTTPException(status_code=400, detail=f"Invalid album. Must be one of {VALID_ALBUMS}")
    os.makedirs(os.path.join(DRIVE_DIR, album), exist_ok=True)
    os.makedirs(os.path.join(THUMB_DIR, album), exist_ok=True)
    os.makedirs(CHUNKS_DIR, exist_ok=True)

# Initialize standard directories immediately
for a in VALID_ALBUMS:
    ensure_album_dirs(a)

def compute_sha256(file_bytes: bytes) -> str:
    return hashlib.sha256(file_bytes).hexdigest()

def recategorize_album(filename: str, current_album: str) -> str:
    """Determine correct album based on filename patterns, ignoring current value."""
    lower = filename.lower()
    if '-wa' in lower or 'whatsapp' in lower:
        return 'WhatsApp'
    elif 'screenshot' in lower:
        return 'Screenshots'
    elif re.match(r"^\d{8}_\d{6}\.(jpg|jpeg|png|mp4)$", lower):
        return 'Camera'
    else:
        return current_album

async def process_uploaded_file(file_path: str, filename: str, mime_type: str, album: str, device_id: str, original_path: str, original_hash: str, original_created_at_client: str, file_size: int, file_hash: str):
    with get_db() as db:
        # Deduplication check
        existing = db.execute(
            "SELECT * FROM drive_files WHERE file_hash = ? AND deleted = 0", 
            (file_hash,)
        ).fetchone()
        
        if existing:
            if os.path.exists(file_path):
                os.remove(file_path)
            return dict(existing)
            
        ext = os.path.splitext(filename)[1]
        unique_name = f"{int(time.time())}_{uuid.uuid4().hex[:8]}{ext}"
        
        album = recategorize_album(filename, album)
        ensure_album_dirs(album)
        
        rel_path = os.path.join(album, unique_name)
        abs_path = os.path.join(DRIVE_DIR, rel_path)
        
        shutil.move(file_path, abs_path)

        if mime_type.startswith("video/"):
            temp_output = abs_path + ".faststart.mp4"
            try:
                loop = asyncio.get_event_loop()
                await loop.run_in_executor(
                    None,
                    partial(
                        subprocess.run,
                        ["ffmpeg", "-y", "-i", abs_path, "-movflags", "+faststart", "-c", "copy", "-v", "quiet", temp_output],
                        check=True
                    )
                )
                os.replace(temp_output, abs_path)
                file_size = os.path.getsize(abs_path)
            except Exception as e:
                log_event("error", "drive", f"Faststart processing failed for {unique_name}: {e}")
                if os.path.exists(temp_output):
                    try:
                        os.remove(temp_output)
                    except Exception:
                        pass

        thumb_rel_path = None
        original_created_at = None
        duration_seconds = None

        if mime_type.startswith("image/"):
            try:
                from PIL import Image, ImageOps
                from PIL.ExifTags import TAGS
                img = Image.open(abs_path)
            except Exception as e:
                log_event("error", "drive", f"Failed to open image {unique_name}: {e}")
                img = None
                
            if img:
                try:
                    exif_data = img._getexif()
                    if exif_data:
                        for tag_id, value in exif_data.items():
                            tag_name = TAGS.get(tag_id, tag_id)
                            if tag_name == 'DateTimeOriginal':
                                try:
                                    original_created_at = datetime.strptime(str(value), "%Y:%m:%d %H:%M:%S").isoformat()
                                except ValueError:
                                    pass
                except Exception as e:
                    log_event("error", "drive", f"EXIF extraction failed for {unique_name}: {e}")
                    
                try:
                    img = ImageOps.exif_transpose(img)
                    img.thumbnail((300, 300))
                    if img.mode != "RGB":
                        img = img.convert("RGB")
                    
                    thumb_rel_path_value = os.path.join(album, f"thumb_{unique_name}.jpg")
                    thumb_abs_path = os.path.join(THUMB_DIR, thumb_rel_path_value)
                    
                    img.save(thumb_abs_path, format="JPEG", quality=80, progressive=False)
                    thumb_rel_path = thumb_rel_path_value
                except Exception as e:
                    log_event("error", "drive", f"Thumbnail generation failed for {unique_name}: {e}")
                    thumb_rel_path = None
                
        elif mime_type.startswith("video/"):
            try:
                result = subprocess.run(
                    ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", abs_path],
                    capture_output=True, text=True, timeout=10
                )
                if result.returncode == 0:
                    probe = json.loads(result.stdout)
                    fmt = probe.get("format", {})
                    tags = fmt.get("tags", {})
                    if "creation_time" in tags:
                        original_created_at = tags["creation_time"]
                    if "duration" in fmt:
                        duration_seconds = float(fmt["duration"])
            except Exception as e:
                log_event("error", "drive", f"ffprobe failed for {unique_name}: {e}")

            thumb_rel_path_vid = os.path.join(album, f"thumb_{unique_name}.jpg")
            thumb_abs_path_vid = os.path.join(THUMB_DIR, thumb_rel_path_vid)
            try:
                subprocess.run(
                    ["ffmpeg", "-i", abs_path, "-ss", "00:00:01", "-vframes", "1", "-vf", "scale=300:-1", thumb_abs_path_vid],
                    capture_output=True, timeout=10, check=True
                )
                thumb_rel_path = thumb_rel_path_vid
            except Exception as e:
                log_event("error", "drive", f"ffmpeg thumbnail failed for {unique_name}: {e}")
                thumb_rel_path = None
                
        now = datetime.now().isoformat()
        
        if original_created_at_client:
            original_created_at = original_created_at_client
        
        if not original_created_at:
            if original_path and os.path.exists(original_path):
                try:
                    mtime = os.path.getmtime(original_path)
                    original_created_at = datetime.fromtimestamp(mtime).isoformat()
                except Exception:
                    original_created_at = now
            else:
                original_created_at = now

        new_album = recategorize_album(filename, album)
        if new_album != album:
            ensure_album_dirs(new_album)
            new_rel_path = os.path.join(new_album, os.path.basename(rel_path))
            new_abs_path = os.path.join(DRIVE_DIR, new_rel_path)
            if os.path.exists(abs_path):
                shutil.move(abs_path, new_abs_path)
            rel_path = new_rel_path
            abs_path = new_abs_path
            
            if thumb_rel_path:
                new_thumb_rel_path = os.path.join(new_album, os.path.basename(thumb_rel_path))
                new_thumb_abs_path = os.path.join(THUMB_DIR, new_thumb_rel_path)
                old_thumb_abs_path = os.path.join(THUMB_DIR, thumb_rel_path)
                if os.path.exists(old_thumb_abs_path):
                    shutil.move(old_thumb_abs_path, new_thumb_abs_path)
                thumb_rel_path = new_thumb_rel_path
            album = new_album
        else:
            album = new_album

        cursor = db.execute(
            """INSERT INTO drive_files 
               (original_filename, stored_path, album, file_size, mime_type, file_hash, thumbnail_path, uploaded_at, deleted, original_created_at, device_id, original_path, duration_seconds) 
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?)""",
            (filename, rel_path, album, file_size, mime_type, file_hash, thumb_rel_path, now, original_created_at, device_id, original_path, duration_seconds)
        )
        db.commit()
        
        new_row = db.execute("SELECT * FROM drive_files WHERE id = ?", (cursor.lastrowid,)).fetchone()
        
        log_event("info", "drive", f"Uploaded {filename} to {album} ({file_size} bytes)")
        return dict(new_row)

@router.post("/upload")
async def upload_file(
    file: UploadFile = File(...),
    album: str = Form(...),
    device_id: str = Form(None),
    original_path: str = Form(None),
    original_hash: str = Form(None),
    original_created_at_client: str = Form(None)
):
    ensure_album_dirs(album)
    
    if not file.filename:
        raise HTTPException(status_code=400, detail="No filename provided")

    temp_path = os.path.join(CHUNKS_DIR, f"temp_{uuid.uuid4().hex}.tmp")
    hasher = hashlib.sha256()
    file_size = 0
    
    try:
        with open(temp_path, "wb") as out_file:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                out_file.write(chunk)
                hasher.update(chunk)
                file_size += len(chunk)
    except Exception as e:
        if os.path.exists(temp_path):
            os.remove(temp_path)
        raise e

    file_hash = original_hash if original_hash else hasher.hexdigest()
    mime_type = file.content_type or "application/octet-stream"
    
    return await process_uploaded_file(temp_path, file.filename, mime_type, album, device_id, original_path, original_hash, original_created_at_client, file_size, file_hash)

@router.post("/upload-chunk")
async def upload_chunk(
    file: UploadFile = File(...),
    upload_id: str = Form(...),
    chunk_index: int = Form(...),
    total_chunks: int = Form(...),
    original_filename: str = Form(...),
    album: str = Form(...),
    device_id: str = Form(None),
    original_path: str = Form(None),
    original_created_at_client: str = Form(None),
    original_hash: str = Form(None)
):
    ensure_album_dirs(album)
    
    # Cleanup old chunks
    now = time.time()
    for d in os.listdir(CHUNKS_DIR):
        dir_path = os.path.join(CHUNKS_DIR, d)
        if os.path.isdir(dir_path) and not d.startswith("temp_"):
            if now - os.path.getmtime(dir_path) > 3600:
                shutil.rmtree(dir_path, ignore_errors=True)
                
    upload_dir = os.path.join(CHUNKS_DIR, upload_id)
    os.makedirs(upload_dir, exist_ok=True)
    
    chunk_path = os.path.join(upload_dir, f"chunk_{chunk_index}")
    
    if os.path.exists(chunk_path) and os.path.getsize(chunk_path) > 0:
        return {"status": "chunk_already_present", "chunk_index": chunk_index}

    with open(chunk_path, "wb") as f:
        while True:
            data = await file.read(1024 * 1024)
            if not data:
                break
            f.write(data)
            
    os.utime(upload_dir, None)
        
    all_present = True
    for i in range(total_chunks):
        cp = os.path.join(upload_dir, f"chunk_{i}")
        if not os.path.exists(cp) or os.path.getsize(cp) == 0:
            all_present = False
            break

    if all_present:
        assembled_path = os.path.join(upload_dir, "assembled.tmp")
        hasher = hashlib.sha256()
        file_size = 0
        
        with open(assembled_path, "wb") as out_file:
            for i in range(total_chunks):
                cp = os.path.join(upload_dir, f"chunk_{i}")
                with open(cp, "rb") as in_file:
                    while True:
                        block = in_file.read(1024 * 1024)
                        if not block:
                            break
                        out_file.write(block)
                        hasher.update(block)
                        file_size += len(block)
                        
        file_hash = original_hash if original_hash else hasher.hexdigest()
        
        import mimetypes
        mime_type, _ = mimetypes.guess_type(original_filename)
        mime_type = mime_type or "application/octet-stream"
        
        result = await process_uploaded_file(
            assembled_path, 
            original_filename, 
            mime_type, 
            album, 
            device_id, 
            original_path, 
            original_hash, 
            original_created_at_client,
            file_size,
            file_hash
        )
        shutil.rmtree(upload_dir, ignore_errors=True)
        return result
        
    return {"status": "chunk_received", "chunk_index": chunk_index}

@router.get("/upload-status/{upload_id}")
def upload_status(upload_id: str):
    upload_dir = os.path.join(CHUNKS_DIR, upload_id)
    if not os.path.exists(upload_dir) or not os.path.isdir(upload_dir):
        return {"upload_id": upload_id, "received_chunks": [], "exists": False}
        
    received_chunks = []
    for fname in os.listdir(upload_dir):
        if fname.startswith("chunk_"):
            try:
                idx = int(fname.split("_")[1])
                chunk_path = os.path.join(upload_dir, fname)
                if os.path.getsize(chunk_path) > 0:
                    received_chunks.append(idx)
            except ValueError:
                pass
                
    received_chunks.sort()
    return {"upload_id": upload_id, "received_chunks": received_chunks, "exists": True}

class HashCheckRequest(BaseModel):
    hashes: List[str]

@router.post("/check-hashes")
def check_hashes(request: HashCheckRequest):
    if len(request.hashes) > 500:
        raise HTTPException(status_code=400, detail="Max 500 hashes allowed per request")
        
    with get_db() as db:
        if not request.hashes:
            return {"existing": [], "new": []}
            
        placeholders = ",".join(["?"] * len(request.hashes))
        query = f"SELECT file_hash FROM drive_files WHERE deleted = 0 AND file_hash IN ({placeholders})"
        rows = db.execute(query, request.hashes).fetchall()
        
        existing = [row["file_hash"] for row in rows]
        new = [h for h in request.hashes if h not in existing]
        
        return {"existing": existing, "new": new}

@router.post("/recategorize-all")
def recategorize_all():
    with get_db() as db:
        rows = db.execute("SELECT id, original_filename, album, stored_path, thumbnail_path FROM drive_files WHERE deleted = 0").fetchall()
        
        recategorized = 0
        unchanged = 0
        by_album = {a: 0 for a in VALID_ALBUMS}
        
        for row in rows:
            old_album = row["album"]
            filename = row["original_filename"]
            new_album = recategorize_album(filename, old_album)
            
            if new_album != old_album:
                ensure_album_dirs(new_album)
                
                unique_name = os.path.basename(row["stored_path"])
                new_rel_path = os.path.join(new_album, unique_name)
                
                old_abs_path = os.path.join(DRIVE_DIR, row["stored_path"])
                new_abs_path = os.path.join(DRIVE_DIR, new_rel_path)
                
                if os.path.exists(old_abs_path):
                    shutil.move(old_abs_path, new_abs_path)
                
                new_thumb_rel_path = None
                if row["thumbnail_path"]:
                    thumb_unique_name = os.path.basename(row["thumbnail_path"])
                    new_thumb_rel_path = os.path.join(new_album, thumb_unique_name)
                    
                    old_thumb_abs_path = os.path.join(THUMB_DIR, row["thumbnail_path"])
                    new_thumb_abs_path = os.path.join(THUMB_DIR, new_thumb_rel_path)
                    
                    if os.path.exists(old_thumb_abs_path):
                        shutil.move(old_thumb_abs_path, new_thumb_abs_path)
                
                db.execute(
                    "UPDATE drive_files SET album = ?, stored_path = ?, thumbnail_path = ? WHERE id = ?",
                    (new_album, new_rel_path, new_thumb_rel_path, row["id"])
                )
                
                recategorized += 1
                by_album[new_album] = by_album.get(new_album, 0) + 1
            else:
                unchanged += 1
                by_album[old_album] = by_album.get(old_album, 0) + 1
        
        db.commit()
        log_event("info", "drive", f"Bulk recategorized {recategorized} files ({unchanged} unchanged)")
        
        return {
            "recategorized": recategorized,
            "unchanged": unchanged,
            "by_album": by_album
        }

@router.get("/files")
def list_files(album: str = None, page: int = 1, per_page: int = 50, group_by_date: bool = False):
    offset = (page - 1) * per_page
    with get_db() as db:
        # Count total matching files
        count_query = "SELECT COUNT(*) as total FROM drive_files WHERE deleted = 0"
        count_params = []
        if album:
            count_query += " AND album = ?"
            count_params.append(album)
        total_count = db.execute(count_query, count_params).fetchone()["total"]

        query = "SELECT id, original_filename, album, file_size, mime_type, file_hash, thumbnail_path, uploaded_at, original_created_at, device_id, original_path, duration_seconds FROM drive_files WHERE deleted = 0"
        params = []
        if album:
            query += " AND album = ?"
            params.append(album)
            
        if group_by_date:
            query += " ORDER BY IFNULL(original_created_at, uploaded_at) DESC LIMIT ? OFFSET ?"
        else:
            query += " ORDER BY uploaded_at DESC LIMIT ? OFFSET ?"
            
        params.extend([per_page, offset])
        
        rows = db.execute(query, params).fetchall()
        
        results = []
        for r in rows:
            d = dict(r)
            d["has_thumbnail"] = bool(d.pop("thumbnail_path"))
            results.append(d)
            
        if not group_by_date:
            return {"files": results, "page": page, "per_page": per_page, "count": len(results), "total_count": total_count}
            
        from collections import OrderedDict
        groups_dict = OrderedDict()
        for d in results:
            dt_str = d.get("original_created_at") or d.get("uploaded_at")
            if dt_str:
                date_part = dt_str.split("T")[0]
                try:
                    dt_obj = datetime.strptime(date_part, "%Y-%m-%d")
                    label = dt_obj.strftime("%B %d, %Y").replace(" 0", " ")
                except ValueError:
                    label = date_part
            else:
                date_part = "Unknown"
                label = "Unknown Date"
                
            if date_part not in groups_dict:
                groups_dict[date_part] = {"date": date_part, "label": label, "files": []}
            groups_dict[date_part]["files"].append(d)
            
        return {
            "groups": list(groups_dict.values()),
            "page": page,
            "per_page": per_page,
            "count": len(results),
            "total_count": total_count
        }

@router.get("/albums")
def list_albums():
    with get_db() as db:
        rows = db.execute("""
            SELECT album, COUNT(id) as file_count, SUM(file_size) as total_size 
            FROM drive_files 
            WHERE deleted = 0 
            GROUP BY album
        """).fetchall()
        return {"albums": [dict(r) for r in rows]}

@router.get("/thumbnail/{file_id}")
def get_thumbnail(file_id: int):
    with get_db() as db:
        row = db.execute("SELECT thumbnail_path FROM drive_files WHERE id = ? AND deleted = 0", (file_id,)).fetchone()
        if not row or not row["thumbnail_path"]:
            raise HTTPException(status_code=404, detail="Thumbnail not found")
            
        thumb_abs_path = os.path.join(THUMB_DIR, row["thumbnail_path"])
        if not os.path.exists(thumb_abs_path):
            raise HTTPException(status_code=404, detail="Thumbnail missing on disk")
            
        with open(thumb_abs_path, "rb") as f:
            content = f.read()
        return Response(content=content, media_type="image/jpeg")

def iter_file_range(path: str, start: int, length: int):
    with open(path, "rb") as f:
        f.seek(start)
        remaining = length
        while remaining > 0:
            chunk_size = min(1024 * 1024, remaining)
            data = f.read(chunk_size)
            if not data:
                break
            remaining -= len(data)
            yield data

@router.get("/file/{file_id}")
def get_file(file_id: int, request: Request):
    with get_db() as db:
        row = db.execute("SELECT stored_path, mime_type FROM drive_files WHERE id = ? AND deleted = 0", (file_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="File not found")
            
        abs_path = os.path.join(DRIVE_DIR, row["stored_path"])
        if not os.path.exists(abs_path):
            raise HTTPException(status_code=404, detail="File missing on disk")
            
        from fastapi.responses import FileResponse, StreamingResponse
        
        range_header = request.headers.get("Range")
        if range_header:
            file_size = os.path.getsize(abs_path)
            try:
                range_str = range_header.replace("bytes=", "").strip()
                parts = range_str.split("-")
                start_str = parts[0].strip()
                end_str = parts[1].strip() if len(parts) > 1 else ""
                
                if start_str == "" and end_str != "":
                    length = int(end_str)
                    start = max(0, file_size - length)
                    end = file_size - 1
                else:
                    start = int(start_str) if start_str else 0
                    end = int(end_str) if end_str else file_size - 1
                    
                if start >= file_size or end >= file_size or start > end:
                    raise HTTPException(status_code=416, detail="Range Not Satisfiable")
            except HTTPException:
                raise
            except Exception:
                start = 0
                end = file_size - 1
                
            content_length = end - start + 1
            headers = {
                "Content-Range": f"bytes {start}-{end}/{file_size}",
                "Accept-Ranges": "bytes",
                "Content-Length": str(content_length),
            }
            return StreamingResponse(
                iter_file_range(abs_path, start, content_length),
                status_code=206,
                media_type=row["mime_type"],
                headers=headers
            )
            
        return FileResponse(abs_path, media_type=row["mime_type"], headers={"Accept-Ranges": "bytes"})

@router.delete("/file/{file_id}")
def delete_file(file_id: int):
    with get_db() as db:
        row = db.execute("SELECT id FROM drive_files WHERE id = ? AND deleted = 0", (file_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="File not found")
            
        db.execute("UPDATE drive_files SET deleted = 1 WHERE id = ?", (file_id,))
        db.commit()
        
        log_event("info", "drive", f"Soft-deleted file_id {file_id}")
        return {"status": "deleted", "id": file_id}

@router.get("/storage-stats")
def storage_stats():
    with get_db() as db:
        stats = db.execute("SELECT COUNT(id) as total_files, SUM(file_size) as total_size FROM drive_files WHERE deleted = 0").fetchone()
        album_rows = db.execute("SELECT album, COUNT(id) as count, SUM(file_size) as size FROM drive_files WHERE deleted = 0 GROUP BY album").fetchall()
        
        img_count = db.execute("SELECT COUNT(id) as c FROM drive_files WHERE deleted = 0 AND mime_type LIKE 'image/%'").fetchone()["c"]
        vid_count = db.execute("SELECT COUNT(id) as c FROM drive_files WHERE deleted = 0 AND mime_type LIKE 'video/%'").fetchone()["c"]
        date_range = db.execute("SELECT MIN(IFNULL(original_created_at, uploaded_at)) as oldest, MAX(IFNULL(original_created_at, uploaded_at)) as newest FROM drive_files WHERE deleted = 0").fetchone()
        
    total_files = stats["total_files"] or 0
    total_size = stats["total_size"] or 0
    
    albums = {r["album"]: {"count": r["count"], "size": r["size"] or 0} for r in album_rows}
    
    drive_path = os.path.abspath(DRIVE_DIR)
    os.makedirs(drive_path, exist_ok=True)
    usage = shutil.disk_usage(drive_path)
    
    oldest = date_range["oldest"].split("T")[0] if date_range["oldest"] else None
    newest = date_range["newest"].split("T")[0] if date_range["newest"] else None
    
    return {
        "total_files": total_files,
        "total_size_bytes": total_size,
        "total_images": img_count,
        "total_videos": vid_count,
        "date_range": {"oldest": oldest, "newest": newest},
        "albums": albums,
        "disk_space": {
            "total": usage.total,
            "used": usage.used,
            "free": usage.free
        }
    }
