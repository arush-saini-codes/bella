import hmac
import hashlib
import subprocess
import os
from fastapi import APIRouter, Request, HTTPException

router = APIRouter()

WEBHOOK_SECRET = os.getenv("GITHUB_WEBHOOK_SECRET", "")
REPO_PATH = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def verify_signature(payload_body: bytes, signature_header: str) -> bool:
    if not signature_header or not WEBHOOK_SECRET:
        return False
    hash_object = hmac.new(WEBHOOK_SECRET.encode(), msg=payload_body, digestmod=hashlib.sha256)
    expected_signature = "sha256=" + hash_object.hexdigest()
    return hmac.compare_digest(expected_signature, signature_header)

@router.post("/deploy/webhook")
async def github_webhook(request: Request):
    payload_body = await request.body()
    signature = request.headers.get("X-Hub-Signature-256", "")

    if not verify_signature(payload_body, signature):
        raise HTTPException(status_code=403, detail="Invalid signature")

    body = await request.json()
    if body.get("ref") != "refs/heads/main":
        return {"status": "ignored", "reason": "not main branch"}

    try:
        pull_result = subprocess.run(
            ["git", "pull", "origin", "main"],
            cwd=REPO_PATH, capture_output=True, text=True, timeout=30
        )
        restart_result = subprocess.run(
            ["sudo", "/bin/systemctl", "restart", "bella-server"],
            capture_output=True, text=True, timeout=30
        )
        return {
            "status": "deployed",
            "pull_output": pull_result.stdout + pull_result.stderr,
            "restart_status": restart_result.returncode
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
