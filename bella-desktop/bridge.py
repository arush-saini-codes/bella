import webview
import json
import threading
import time
import os
import tempfile
import base64
from api_client import BellaAPI
from audio_recorder import AudioRecorder
from config import load_config, save_config

class BellaBridge:
    """
    Exposed to JavaScript via pywebview. JS calls these methods like:
    window.pywebview.api.send_message("hello")
    """
    def __init__(self):
        self.api = BellaAPI()
        self.recorder = AudioRecorder()
        self.config = load_config()
        self._connected = False
    
    def connect(self) -> str:
        """Connect to server. Returns JSON string with connection status."""
        result = self.api.connect()
        self._connected = result
        return json.dumps({
            "connected": result,
            "url": self.api.base_url or "none",
            "mode": "local" if self.api.base_url and "192.168" in self.api.base_url else "funnel",
            "version": self.api.server_version or "unknown"
        })
    
    def send_message(self, message: str, force_search: bool = False) -> str:
        """Send a chat message. Returns JSON string with response."""
        result = self.api.chat(message, force_search=force_search)
        return json.dumps(result)
    
    def get_history(self, limit: int = 50) -> str:
        """Get chat history. Returns JSON string."""
        result = self.api.get_history(limit=limit)
        return json.dumps(result)
    
    def clear_history(self) -> str:
        """Clear chat history."""
        result = self.api.clear_history()
        return json.dumps(result)
    
    def get_memories(self) -> str:
        """Get all current memories."""
        result = self.api.get_all_memories()
        return json.dumps(result)
    
    def search_memories(self, query: str) -> str:
        """Search memories."""
        result = self.api.search_memories(query)
        return json.dumps(result)
    
    def get_notes(self) -> str:
        """Get all notes."""
        result = self.api.get_notes()
        return json.dumps(result)
    
    def create_note(self, title: str, body: str) -> str:
        """Create a new note."""
        result = self.api.create_note(title, body)
        return json.dumps(result)
    
    def update_note(self, note_id: int, title: str, body: str) -> str:
        """Update an existing note."""
        result = self.api.update_note(note_id, title, body)
        return json.dumps(result)
    
    def delete_note(self, note_id: int) -> str:
        """Delete a note."""
        result = self.api.delete_note(note_id)
        return json.dumps(result)
    
    def sync_email(self, account: str, max_results: int = 15) -> str:
        """Sync email for an account."""
        result = self.api.sync_email(account, max_results)
        return json.dumps(result)

    def get_email_list(self, limit: int = 50) -> str:
        """Get list of emails."""
        result = self.api.get_email_list(limit)
        return json.dumps(result)

    def get_email(self, email_id: str) -> str:
        """Get specific email by ID."""
        result = self.api.get_email(email_id)
        return json.dumps(result)

    def get_files(self) -> str:
        """List all files on server. Called from JS."""
        result = self.api.list_files()
        return json.dumps(result)

    def upload_file(self) -> str:
        """Open a file picker dialog and upload the selected file."""
        import webview
        window = webview.windows[0]
        file_types = ('All Files (*.*)',)
        result = window.create_file_dialog(webview.OPEN_DIALOG, allow_multiple=False, file_types=file_types)
        if result and len(result) > 0:
            filepath = result[0]
            upload_result = self.api.upload_file(filepath)
            return json.dumps(upload_result)
        return json.dumps({"error": "No file selected"})

    def download_file(self, filename: str) -> str:
        """Open a save dialog and download the file."""
        import webview
        window = webview.windows[0]
        save_path = window.create_file_dialog(webview.SAVE_DIALOG, save_filename=filename)
        if save_path:
            if isinstance(save_path, tuple):
                save_path = save_path[0]
            result = self.api.download_file(filename, save_path)
            return json.dumps(result)
        return json.dumps({"error": "No save location selected"})

    def delete_file(self, filename: str) -> str:
        """Delete a file from the server."""
        result = self.api.delete_file(filename)
        return json.dumps(result)
    
    def get_server_stats(self) -> str:
        """Get server health stats."""
        result = self.api.get_server_stats()
        return json.dumps(result)
    
    def start_recording(self) -> str:
        """Start mic recording."""
        try:
            self.recorder.start()
            return json.dumps({"status": "recording"})
        except Exception as e:
            return json.dumps({"error": str(e)})
    
    def stop_and_send_recording(self) -> str:
        """Stop recording and send to server for transcription + brain response."""
        try:
            wav_path = self.recorder.stop()
            file_size = os.path.getsize(wav_path)
            if file_size < 1000:
                return json.dumps({"error": "Recording too short"})
            result = self.api.send_audio(wav_path)
            # Cleanup temp file
            try:
                os.remove(wav_path)
            except:
                pass
            return json.dumps(result)
        except Exception as e:
            return json.dumps({"error": str(e)})
    
    def is_connected(self) -> str:
        """Check if we're connected to the server."""
        return json.dumps({
            "connected": self._connected, 
            "url": self.api.base_url,
            "version": self.api.server_version or "unknown"
        })
    
    def get_config(self) -> str:
        """Get current config."""
        return json.dumps(self.config)
        
    def save_settings(self, local_url: str, funnel_url: str, device_id: str) -> str:
        self.config["local_url"] = local_url
        self.config["funnel_url"] = funnel_url
        self.config["device_id"] = device_id
        save_config(self.config)
        
        self.api.local_url = local_url
        self.api.funnel_url = funnel_url
        self.api.device_id = device_id
        
        return json.dumps({"status": "saved"})

    def send_chat_audio_webm(self, base64_str: str) -> str:
        """Receive base64 webm audio from JS, save to temp file, send to /audio/."""
        try:
            if "," in base64_str:
                base64_str = base64_str.split(",", 1)[1]
            audio_bytes = base64.b64decode(base64_str)
            with tempfile.NamedTemporaryFile(suffix=".webm", delete=False) as f:
                f.write(audio_bytes)
                temp_path = f.name
            try:
                result = self.api.send_audio_webm(temp_path, is_note=False)
            finally:
                try:
                    os.remove(temp_path)
                except Exception:
                    pass
            return json.dumps(result)
        except Exception as e:
            return json.dumps({"error": str(e)})

    def send_note_audio_webm(self, base64_str: str) -> str:
        """Receive base64 webm audio from JS, save to temp file, send to /notes/from-audio."""
        try:
            if "," in base64_str:
                base64_str = base64_str.split(",", 1)[1]
            audio_bytes = base64.b64decode(base64_str)
            with tempfile.NamedTemporaryFile(suffix=".webm", delete=False) as f:
                f.write(audio_bytes)
                temp_path = f.name
            try:
                result = self.api.send_audio_webm(temp_path, is_note=True)
            finally:
                try:
                    os.remove(temp_path)
                except Exception:
                    pass
            return json.dumps(result)
        except Exception as e:
            return json.dumps({"error": str(e)})

    def get_devices(self) -> str:
        """Get registered devices."""
        result = self.api.get_devices()
        return json.dumps(result)

    def get_device_stats(self, device_id: str) -> str:
        """Get stats for a specific device."""
        result = self.api.get_device_stats(device_id)
        return json.dumps(result)

    def live_start(self, device_id: str = "desktop_live") -> str:
        """Start a Bella Live continuous voice session."""
        result = self.api.live_start(device_id)
        return json.dumps(result)

    def live_talk(self, text: str, session_id: str) -> str:
        """Send recognized speech text to Bella Live conversation."""
        result = self.api.live_talk(text, session_id)
        return json.dumps(result)

    def live_end(self, session_id: str) -> str:
        """End Bella Live session and clean up TTS files."""
        result = self.api.live_end(session_id)
        return json.dumps(result)

    def get_base_url(self) -> str:
        """Get active base URL for audio playback."""
        base = self.api.base_url or self.api.funnel_url
        return json.dumps({"base_url": base})

