"""
Bella Server — Files Router
============================
Upload, list, download, and delete files.
Storage: ~/servers/bella-server/file_storage/
"""
from io import BytesIO
from fastapi.responses import StreamingResponse
from fastapi import APIRouter, UploadFile, File, HTTPException
from fastapi.responses import FileResponse, Response
import os
import time

router = APIRouter(prefix="/files", tags=["files"])

STORAGE_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "file_storage")

# Ensure storage dir exists
os.makedirs(STORAGE_DIR, exist_ok=True)


@router.post("/upload")
async def upload_file(file: UploadFile = File(...)):
    """Upload a file to Bella server storage."""
    if not file.filename:
        raise HTTPException(status_code=400, detail="No filename provided")

    # Sanitize filename — keep it simple
    safe_name = file.filename.replace("/", "_").replace("\\", "_")
    filepath = os.path.join(STORAGE_DIR, safe_name)

    # If file exists, add timestamp to avoid overwrite
    if os.path.exists(filepath):
        name, ext = os.path.splitext(safe_name)
        safe_name = f"{name}_{int(time.time())}{ext}"
        filepath = os.path.join(STORAGE_DIR, safe_name)

    content = await file.read()
    with open(filepath, "wb") as f:
        f.write(content)

    size = os.path.getsize(filepath)

    return {
        "status": "uploaded",
        "filename": safe_name,
        "size": size,
        "path": filepath
    }


@router.get("/")
def list_files():
    """List all files in storage."""
    files = []
    for name in sorted(os.listdir(STORAGE_DIR)):
        filepath = os.path.join(STORAGE_DIR, name)
        if os.path.isfile(filepath):
            stat = os.stat(filepath)
            files.append({
                "filename": name,
                "size": stat.st_size,
                "modified": stat.st_mtime
            })
    return {"files": files, "count": len(files)}


@router.get("/download/{filename}")
def download_file(filename: str):
    """Download a file from storage."""
    filepath = os.path.join(STORAGE_DIR, filename)
    if not os.path.exists(filepath):
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(filepath, filename=filename)


@router.delete("/{filename}")
def delete_file(filename: str):
    """Delete a file from storage."""
    filepath = os.path.join(STORAGE_DIR, filename)
    if not os.path.exists(filepath):
        raise HTTPException(status_code=404, detail="File not found")
    os.remove(filepath)
    return {"status": "deleted", "filename": filename}
@router.get("/thumbnail/{filename}")
def get_thumbnail(filename: str, width: int = 320, height: int = 240):
    """Return a baseline JPEG thumbnail sized for the handheld display."""
    from PIL import Image

    filepath = os.path.join(STORAGE_DIR, filename)
    if not os.path.exists(filepath):
        raise HTTPException(status_code=404, detail="File not found")

    try:
        img = Image.open(filepath)
        img.thumbnail((width, height), Image.LANCZOS)

        # Convert to RGB if needed (handles RGBA/palette images)
        if img.mode != "RGB":
            img = img.convert("RGB")

        # Save as baseline JPEG (progressive=False is default)
        buffer = BytesIO()
        img.save(buffer, format="JPEG", quality=85, progressive=False)
        buffer.seek(0)

        return Response(content=buffer.getvalue(), media_type="image/jpeg")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Thumbnail failed: {str(e)}")
