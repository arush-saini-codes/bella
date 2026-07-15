"""
App update endpoint — serves version info and the APK for wireless installs.
"""
from fastapi import APIRouter, UploadFile, File, Form, HTTPException, Header
from fastapi.responses import FileResponse
import os
import json
from datetime import datetime

router = APIRouter(prefix="/updates", tags=["updates"])

UPDATES_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "updates")
LATEST_JSON_PATH = os.path.join(UPDATES_DIR, "latest.json")

os.makedirs(UPDATES_DIR, exist_ok=True)

# Legacy endpoints
CURRENT_VERSION = "1.0.0"
UPLOAD_DIR = os.path.join(os.path.dirname(__file__), "..", "uploads")

@router.get("/version.json")
def get_version():
    return {
        "version": CURRENT_VERSION,
        "url": "/updates/bella-phone.apk",
        "notes": "Latest Bella phone app build"
    }

@router.get("/bella-phone.apk")
def get_apk():
    apk_path = os.path.join(UPLOAD_DIR, "bella-phone.apk")
    if not os.path.exists(apk_path):
        raise HTTPException(status_code=404, detail="Legacy APK not found")
    return FileResponse(apk_path, media_type="application/vnd.android.package-archive", filename="bella-phone.apk")


# New Auto-Update Endpoints
@router.post("/upload-apk")
async def upload_apk(
    version: str = Form(...),
    file: UploadFile = File(...),
    x_deploy_token: str = Header(None)
):
    expected_token = os.environ.get("BELLA_DEPLOY_TOKEN", "super-secret-token")
    if x_deploy_token != expected_token:
        raise HTTPException(status_code=401, detail="Invalid deploy token")

    if not file.filename.endswith(".apk"):
        raise HTTPException(status_code=400, detail="File must be an APK")

    filename = f"bella-phone-{version}.apk"
    apk_path = os.path.join(UPDATES_DIR, filename)

    content = await file.read()
    with open(apk_path, "wb") as f:
        f.write(content)

    latest_info = {
        "version": version,
        "filename": filename,
        "uploaded_at": datetime.now().isoformat()
    }
    
    with open(LATEST_JSON_PATH, "w") as f:
        json.dump(latest_info, f)

    return {"status": "success", "info": latest_info}


@router.get("/check")
def check_update():
    if not os.path.exists(LATEST_JSON_PATH):
        return {"version": None, "download_url": None}
        
    with open(LATEST_JSON_PATH, "r") as f:
        latest_info = json.load(f)
        
    return {
        "version": latest_info.get("version"),
        "download_url": "/updates/download"
    }


@router.get("/download")
def download_update():
    if not os.path.exists(LATEST_JSON_PATH):
        raise HTTPException(status_code=404, detail="No updates available")
        
    with open(LATEST_JSON_PATH, "r") as f:
        latest_info = json.load(f)
        
    filename = latest_info.get("filename")
    if not filename:
        raise HTTPException(status_code=404, detail="Invalid latest.json")
        
    apk_path = os.path.join(UPDATES_DIR, filename)
    if not os.path.exists(apk_path):
        raise HTTPException(status_code=404, detail="APK file not found")
        
    return FileResponse(apk_path, media_type="application/vnd.android.package-archive", filename=filename)
