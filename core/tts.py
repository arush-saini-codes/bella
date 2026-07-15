"""
core/tts.py — Bella Text-to-Speech via Piper TTS

Piper TTS is a fast, offline neural TTS engine.
This module wraps the piper.exe binary — no Python binding needed.
Voice model: en_US-amy-medium (female, US English)

Piper exe location : D:\\Bella\\piper\\piper.exe
Voice model        : D:\\Bella\\piper\\voices\\en_US-amy-medium.onnx
"""

import subprocess
import tempfile
import logging
import threading
import wave
import os
from pathlib import Path

logger = logging.getLogger(__name__)

# ── Paths — derived from project root, never hardcoded ────────────────────────
PROJECT_ROOT = Path(__file__).resolve().parent.parent
PIPER_EXE    = PROJECT_ROOT / "piper" / "piper.exe"
VOICE_MODEL  = PROJECT_ROOT / "piper" / "voices" / "en_US-amy-medium.onnx"
TEMP_DIR     = Path(tempfile.gettempdir())

# ── Internal state ─────────────────────────────────────────────────────────────
_speak_lock = threading.Lock()   # prevent overlapping speech


# ── Core speak function ────────────────────────────────────────────────────────

def speak(text: str, blocking: bool = True) -> None:
    """
    Convert text to speech and play it through the default audio device.

    Args:
        text:     The text to speak. Kept to ≤ 500 chars for responsiveness.
        blocking: If True (default), block until speech finishes.
                  If False, speak in a background thread.

    Raises:
        FileNotFoundError: If piper.exe or the voice model is missing.
        RuntimeError: If piper.exe exits with a non-zero return code.
    """
    if not text or not text.strip():
        return

    if blocking:
        _speak_blocking(text.strip())
    else:
        t = threading.Thread(target=_speak_blocking, args=(text.strip(),), daemon=True)
        t.start()


def _speak_blocking(text: str) -> None:
    """Internal: run Piper synchronously, play resulting WAV, clean up."""
    with _speak_lock:
        _validate_piper()

        wav_path = TEMP_DIR / "_bella_tts_output.wav"

        try:
            # Piper reads from stdin, writes WAV to --output_file
            result = subprocess.run(
                [
                    str(PIPER_EXE),
                    "--model",       str(VOICE_MODEL),
                    "--output_file", str(wav_path),
                ],
                input=text.encode("utf-8"),
                capture_output=True,
                timeout=30,
            )

            if result.returncode != 0:
                stderr = result.stderr.decode("utf-8", errors="replace")
                raise RuntimeError(f"Piper TTS failed (exit {result.returncode}): {stderr}")

            _play_wav(wav_path)

        except subprocess.TimeoutExpired:
            logger.error("Piper TTS timed out after 30 seconds.")
        except Exception as e:
            logger.error(f"TTS error: {e}")
            # Graceful degradation — print to console so Bella is not silent
            print(f"[Bella] {text}")
        finally:
            if wav_path.exists():
                try:
                    wav_path.unlink()
                except OSError:
                    pass


def _play_wav(wav_path: Path) -> None:
    """Play a WAV file using Windows built-in winsound (no extra deps)."""
    try:
        import winsound
        winsound.PlaySound(str(wav_path), winsound.SND_FILENAME)
    except ImportError:
        # Fallback for non-Windows or missing winsound
        _play_wav_sounddevice(wav_path)
    except Exception as e:
        logger.error(f"Audio playback error: {e}")
        # Silent fallback — still print text
        with open(wav_path, "rb") as f:
            logger.debug(f"WAV file size: {len(f.read())} bytes")


def _play_wav_sounddevice(wav_path: Path) -> None:
    """Fallback WAV playback using sounddevice + wave."""
    try:
        import sounddevice as sd
        import numpy as np

        with wave.open(str(wav_path), "rb") as wf:
            samplerate = wf.getframerate()
            frames = wf.readframes(wf.getnframes())
            n_channels = wf.getnchannels()
            sampwidth = wf.getsampwidth()

        # Convert bytes to numpy array
        dtype_map = {1: np.int8, 2: np.int16, 4: np.int32}
        dtype = dtype_map.get(sampwidth, np.int16)
        audio = np.frombuffer(frames, dtype=dtype)

        if n_channels > 1:
            audio = audio.reshape(-1, n_channels)

        sd.play(audio, samplerate=samplerate)
        sd.wait()

    except Exception as e:
        logger.error(f"sounddevice fallback playback failed: {e}")
        print(f"[Bella TTS fallback] {wav_path} could not be played.")


# ── Validation ─────────────────────────────────────────────────────────────────

def _validate_piper() -> None:
    """Raise FileNotFoundError if piper.exe or voice model is missing."""
    if not PIPER_EXE.exists():
        raise FileNotFoundError(
            f"Piper executable not found at: {PIPER_EXE}\n"
            "Download from: https://github.com/rhasspy/piper/releases\n"
            "Extract piper.exe to D:\\Bella\\piper\\"
        )
    if not VOICE_MODEL.exists():
        raise FileNotFoundError(
            f"Voice model not found at: {VOICE_MODEL}\n"
            "Download en_US-amy-medium.onnx from:\n"
            "https://huggingface.co/rhasspy/piper-voices\n"
            "Place in D:\\Bella\\piper\\voices\\"
        )


def piper_available() -> bool:
    """Return True if Piper TTS is fully configured and usable."""
    return PIPER_EXE.exists() and VOICE_MODEL.exists()


# ── Quick test ─────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    print(f"Piper exe   : {PIPER_EXE} — {'found' if PIPER_EXE.exists() else 'MISSING'}")
    print(f"Voice model : {VOICE_MODEL} — {'found' if VOICE_MODEL.exists() else 'MISSING'}")
    if piper_available():
        speak("Hello! I am Bella, your personal AI assistant. Ready to help.")
    else:
        print("Piper not configured — skipping audio test.")
