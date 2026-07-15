"""
core/voice.py — Bella Push-to-Talk + Whisper Speech-to-Text

Hold F9 to record. Release to transcribe.
Whisper small model runs on CPU (GPU reserved for UI-TARS vision).
Audio captured at 16kHz mono (Whisper's native format).
"""

import logging
import threading
import numpy as np
import sounddevice as sd
import whisper
import keyboard

logger = logging.getLogger(__name__)

# ── Whisper model — loaded once at import time ─────────────────────────────────
# Loading takes ~2-5 seconds; subsequent calls are fast.
_model: whisper.Whisper | None = None
_model_lock = threading.Lock()

WHISPER_MODEL_SIZE = "small"   # "small" ≈ 244M params, good speed/accuracy balance
SAMPLE_RATE        = 16_000    # Hz — Whisper's native rate
CHANNELS           = 1         # mono
BLOCK_SIZE         = 1024      # frames per sounddevice read


def _load_model() -> whisper.Whisper:
    """Load Whisper model lazily (only when first command is requested)."""
    global _model
    with _model_lock:
        if _model is None:
            logger.info(f"Loading Whisper '{WHISPER_MODEL_SIZE}' model on CPU (GPU reserved for UI-TARS)...")
            print(f"[voice] Loading Whisper {WHISPER_MODEL_SIZE} on CPU — first load takes ~5s...")
            _model = whisper.load_model(WHISPER_MODEL_SIZE, device="cpu")
            logger.info("Whisper model loaded successfully on CPU.")
            print("[voice] Whisper ready.")
    return _model


# ── Push-to-talk recording ─────────────────────────────────────────────────────

def listen_for_command(hotkey: str = "f9") -> str | None:
    """
    Block until the user holds the hotkey, capture audio while held,
    transcribe with Whisper when released.

    Args:
        hotkey: Keyboard key name understood by the `keyboard` library.
                Default is "f9".

    Returns:
        Transcribed text string, or None if no audio was captured or
        transcription returned empty.

    Raises:
        RuntimeError: If the microphone cannot be opened.
    """
    model = _load_model()

    print(f"\n[Bella] Waiting — hold {hotkey.upper()} to speak...")
    logger.debug(f"Waiting for hotkey '{hotkey}'...")

    # Wait until the key is pressed (blocking)
    keyboard.wait(hotkey)

    logger.info(f"'{hotkey}' pressed — recording started.")
    print("[voice] Recording... (release key to stop)")

    audio_chunks: list[np.ndarray] = []

    try:
        with sd.InputStream(
            samplerate=SAMPLE_RATE,
            channels=CHANNELS,
            dtype="float32",
            blocksize=BLOCK_SIZE,
        ) as stream:
            while keyboard.is_pressed(hotkey):
                chunk, overflowed = stream.read(BLOCK_SIZE)
                if overflowed:
                    logger.warning("Audio input overflowed — some samples may be lost.")
                audio_chunks.append(chunk.copy())
    except sd.PortAudioError as e:
        raise RuntimeError(f"Microphone error: {e}") from e

    if not audio_chunks:
        logger.warning("No audio captured — key released immediately.")
        return None

    # Flatten list of chunks into a 1D float32 array
    audio = np.concatenate(audio_chunks, axis=0).flatten()
    duration = len(audio) / SAMPLE_RATE

    if duration < 0.5:
        logger.warning(f"Audio duration {duration:.2f}s is shorter than the minimum hold duration of 0.5s. Ignoring.")
        print(f"[voice] Recording too short ({duration:.2f}s) — ignoring.")
        return None

    logger.info(f"Captured {duration:.1f}s of audio — transcribing...")
    print(f"[voice] Transcribing {duration:.1f}s of audio...")

    return _transcribe(model, audio)


# ── Transcription ──────────────────────────────────────────────────────────────

def _transcribe(model: whisper.Whisper, audio: np.ndarray) -> str | None:
    """
    Run Whisper on the captured audio array.

    Args:
        model: Loaded Whisper model.
        audio: 1D float32 numpy array at SAMPLE_RATE Hz.

    Returns:
        Stripped transcription string, or None if empty.
    """
    try:
        result = model.transcribe(
            audio,
            language="en",
            fp16=False,      # CPU does not support FP16
            task="transcribe",
        )
        text = result.get("text", "").strip()
        if text:
            logger.info(f"Transcribed: '{text}'")
            print(f"[voice] You said: \"{text}\"")
            return text
        else:
            logger.warning("Whisper returned empty transcription.")
            return None
    except Exception as e:
        logger.error(f"Transcription failed: {e}")
        return None


# ── Preload (call at startup to avoid first-command delay) ─────────────────────

def preload_model() -> None:
    """Eagerly load the Whisper model. Call during Bella startup."""
    _load_model()


# ── Module self-test ───────────────────────────────────────────────────────────

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    print("Voice module test — hold F9 and speak, release to transcribe.")
    text = listen_for_command("f9")
    print(f"Result: '{text}'")
