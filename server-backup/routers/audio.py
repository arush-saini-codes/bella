"""
Audio endpoint — receives audio, transcribes with Whisper, routes through brain.

Single-call voice pipeline:
  1. ESP32/phone/laptop sends audio file via POST /audio
  2. faster-whisper transcribes it on CPU
  3. Transcribed text goes through the same /chat/ logic (auto-persist, memory, brain)
  4. Response includes both the transcript AND Bella's reply
  5. Device speaks the reply back (Phase 7 on handheld)

Also supports:
  POST /audio/transcribe  — transcribe only, no brain response
"""

from fastapi import APIRouter, UploadFile, File, Form
from datetime import datetime
from database import get_db, log_event
from bella_brain import BellaBrain
from typing import Optional
import os
import time

_whisper_models = {}  # keyed by model name: "small", "medium"

def get_whisper_model(model_name: str = "small"):
    """Lazy-load and cache whisper models by name."""
    if model_name not in ("small", "medium"):
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="Model must be 'small' or 'medium'")
    if model_name not in _whisper_models:
        from faster_whisper import WhisperModel
        print(f"[Whisper] Loading model '{model_name}' (first call only)...")
        start = time.time()
        _whisper_models[model_name] = WhisperModel(model_name, device="cpu", compute_type="int8")
        print(f"[Whisper] Model '{model_name}' loaded in {time.time() - start:.1f}s")
    return _whisper_models[model_name]


router = APIRouter(prefix="/audio", tags=["audio"])

UPLOAD_DIR = os.path.join(os.path.dirname(__file__), "..", "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

# Brain instance for generating replies to transcribed speech
_brain = BellaBrain()


def transcribe_file(file_path: str, model_name: str = "small") -> dict:
    """
    Transcribe an audio file using faster-whisper.
    Returns {"text": "full transcript", "language": "en", "duration": 3.2, "processing_time": 1.5}
    """
    if model_name not in ("small", "medium"):
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="Model must be 'small' or 'medium'")
    model = get_whisper_model(model_name)

    start = time.time()
    segments, info = model.transcribe(
        file_path,
        beam_size=5,
        language=None,      # auto-detect (was incorrectly hardcoded to "en" before)
        # VAD disabled — was silently truncating longer recordings partway through (confirmed via direct testing on a 3-min lecture: only 89s transcribed with VAD on vs full 197s with VAD off). Trade-off: slightly slower processing on files with genuine silence, but correctness matters more here.
        vad_filter=False,
    )

    # Collect all segment texts
    full_text = " ".join([seg.text.strip() for seg in segments])
    processing_time = time.time() - start

    return {
        "text": full_text,
        "language": info.language,
        "language_probability": round(info.language_probability, 2),
        "duration": round(info.duration, 2),
        "processing_time": round(processing_time, 2),
    }


@router.post("/")
async def post_audio(
    file: UploadFile = File(...),
    device_id: Optional[str] = Form("bella-handheld"),
    chat_response: Optional[bool] = Form(True),
    model: Optional[str] = Form("small"),
):
    """
    Full voice pipeline: upload audio → transcribe → brain response.

    Parameters:
      - file: audio file (wav, mp3, webm, ogg, m4a — anything ffmpeg supports)
      - device_id: which device sent this (for conversation history tracking)
      - chat_response: if True (default), also sends the transcript through
        the brain and returns Bella's reply. Set to False for transcribe-only.

    Returns:
      - transcript: the spoken words
      - whisper: model stats (language, duration, processing time)
      - bella_response: Bella's reply (only if chat_response=True)
      - persisted: what facts were auto-saved (if any)
    """
    # Save the uploaded file
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_filename = f"{device_id}_{timestamp}_{file.filename}"
    save_path = os.path.join(UPLOAD_DIR, safe_filename)

    content = await file.read()
    with open(save_path, "wb") as f:
        f.write(content)

    log_event("info", "audio", f"Received {safe_filename} ({len(content)} bytes)")

    # Transcribe
    try:
        whisper_result = transcribe_file(save_path, model_name=model or "small")
    except Exception as e:
        log_event("error", "audio", f"Transcription failed: {e}")
        return {
            "transcript": None,
            "whisper": {"error": str(e)},
            "bella_response": None,
            "persisted": None,
            "error": f"Transcription failed: {e}"
        }

    transcript = whisper_result["text"]
    log_event("info", "audio", f"Transcribed ({whisper_result['processing_time']}s): {transcript[:100]}")

    # If no meaningful text was transcribed
    if not transcript or transcript.strip() == "":
        return {
            "transcript": "",
            "whisper": whisper_result,
            "bella_response": None,
            "persisted": None,
            "error": "No speech detected in audio"
        }

    # Optionally route through the brain for a response
    bella_response = None
    persisted = None

    if chat_response:
        # Import chat's auto-persist and brain logic
        from routers.chat import _try_auto_persist, _load_current_memories, _load_recent_history, _save_message

        with get_db() as db:
            memories = _load_current_memories(db)
            history = _load_recent_history(db, device_id)
            _save_message(db, device_id, "user", transcript)

            _brain.load_memories_from_db_rows(memories)
            _brain.load_history_from_db_rows(history)
            
            intent = _brain.classify_intent(transcript)

            persisted = None
            if intent.get("intent") != "alarm_set":
                # Auto-persist any facts from the spoken words
                persisted = _try_auto_persist(db, transcript, device_id)
                if persisted:
                    memories = _load_current_memories(db)
                    _brain.load_memories_from_db_rows(memories)

        result = _brain.ask(transcript)

        if not result["error"]:
            bella_response = result["response"]
            with get_db() as db:
                _save_message(db, device_id, "assistant", bella_response, provider=result["provider"])
            log_event("info", "audio", f"Brain replied ({result['provider']}): {bella_response[:80]}")
        else:
            log_event("error", "audio", f"Brain error: {result['error']}")

    return {
        "transcript": transcript,
        "whisper": {
            "language": whisper_result["language"],
            "language_probability": whisper_result["language_probability"],
            "audio_duration": whisper_result["duration"],
            "processing_time": whisper_result["processing_time"],
        },
        "bella_response": bella_response,
        "persisted": persisted,
        "error": None
    }


@router.post("/transcribe")
async def transcribe_only(
    file: UploadFile = File(...),
    model: Optional[str] = Form("small"),
):
    """
    Transcribe-only endpoint. No brain, no chat history, just speech-to-text.
    Useful for recording lectures or voice notes where you don't need a reply.
    """
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_filename = f"transcribe_{timestamp}_{file.filename}"
    save_path = os.path.join(UPLOAD_DIR, safe_filename)

    content = await file.read()
    with open(save_path, "wb") as f:
        f.write(content)

    try:
        result = transcribe_file(save_path, model_name=model or "small")
    except Exception as e:
        return {"transcript": None, "error": str(e)}

    return {
        "transcript": result["text"],
        "language": result["language"],
        "audio_duration": result["duration"],
        "processing_time": result["processing_time"],
    }
