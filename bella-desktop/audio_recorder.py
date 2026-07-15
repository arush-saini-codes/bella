"""
Bella Desktop — Audio Recorder

Captures microphone audio using sounddevice and saves it as a 16kHz
mono 16-bit PCM WAV file — the format the Bella server's Whisper
endpoint expects.
"""

import os
import time
import tempfile

import numpy as np
import sounddevice as sd
import wave


class AudioRecorder:
    """Click-to-record microphone capture."""

    def __init__(self, sample_rate: int = 16000):
        self.sample_rate = sample_rate
        self.recording = False
        self._frames: list[np.ndarray] = []
        self._stream: sd.InputStream | None = None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def start(self) -> None:
        """Begin capturing audio from the default microphone."""
        self._frames = []
        self.recording = True
        self._stream = sd.InputStream(
            samplerate=self.sample_rate,
            channels=1,
            dtype="int16",
            callback=self._callback,
        )
        self._stream.start()

    def stop(self) -> str:
        """
        Stop recording and write captured audio to a temporary WAV file.
        Returns the absolute path to the WAV file.
        """
        self.recording = False
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None

        if not self._frames:
            raise RuntimeError("No audio frames were captured.")

        audio = np.concatenate(self._frames, axis=0)
        path = os.path.join(
            tempfile.gettempdir(),
            f"bella_voice_{int(time.time())}.wav",
        )
        with wave.open(path, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(self.sample_rate)
            wf.writeframes(audio.tobytes())
        return path

    @property
    def is_recording(self) -> bool:
        return self.recording

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _callback(self, indata, frame_count, time_info, status):
        """sounddevice stream callback — buffers incoming audio."""
        if self.recording:
            self._frames.append(indata.copy())

    @staticmethod
    def cleanup(path: str) -> None:
        """Remove a temporary WAV file if it exists."""
        try:
            if path and os.path.exists(path):
                os.remove(path)
        except OSError:
            pass
