"""
Bella Desktop — API Client

Wraps all HTTP communication with the Bella FastAPI server.
Every public method returns a dict (parsed JSON on success, or an
{"error": "..."} dict on failure) so callers never need to handle
raw exceptions.
"""

import os
import requests
from config import load_config


class BellaAPI:
    """Stateful HTTP client for the Bella server."""

    def __init__(self):
        cfg = load_config()
        self.local_url: str = cfg["local_url"]
        self.funnel_url: str = cfg["funnel_url"]
        self.device_id: str = cfg["device_id"]
        self.base_url: str | None = None
        self.server_version: str | None = None
        self.timeout = 45       # seconds for normal calls
        self.audio_timeout = 60  # Whisper can take a while

    # ------------------------------------------------------------------
    # Connection
    # ------------------------------------------------------------------

    def connect(self) -> bool:
        """Try local URL, then funnel. Returns True if connected."""
        for url in [self.local_url, self.funnel_url]:
            try:
                r = requests.get(f"{url}/", timeout=3)
                if r.status_code == 200:
                    self.base_url = url
                    data = r.json()
                    self.server_version = data.get("version")
                    return True
            except Exception:
                continue
        self.base_url = None
        return False

    @property
    def is_connected(self) -> bool:
        return self.base_url is not None

    @property
    def connection_label(self) -> str:
        """Human-readable label for the active connection."""
        if not self.base_url:
            return "Disconnected"
        if self.base_url == self.local_url:
            return "Local"
        return "Funnel"

    # ------------------------------------------------------------------
    # Chat
    # ------------------------------------------------------------------

    def chat(self, message: str, force_search: bool = False) -> dict:
        return self._post("/chat/", json={
            "message": message,
            "device_id": self.device_id,
            "force_search": force_search,
        })

    def get_history(self, limit: int = 50) -> dict:
        return self._get("/chat/history", params={
            "device_id": self.device_id,
            "limit": limit,
        })

    def clear_history(self) -> dict:
        return self._delete("/chat/history", params={
            "device_id": self.device_id,
        })

    # ------------------------------------------------------------------
    # Voice / Audio
    # ------------------------------------------------------------------

    def send_audio(self, wav_path: str) -> dict:
        try:
            with open(wav_path, "rb") as f:
                r = requests.post(
                    f"{self.base_url}/audio/",
                    files={"file": ("voice.wav", f, "audio/wav")},
                    data={
                        "device_id": self.device_id,
                        "chat_response": "true",
                    },
                    timeout=self.audio_timeout,
                )
            return r.json()
        except Exception as exc:
            return {"error": str(exc)}

    def send_audio_webm(self, file_path: str, is_note: bool = False) -> dict:
        try:
            if not self.base_url:
                if not self.connect():
                    return {"error": "Not connected to server"}
            endpoint = "/notes/from-audio" if is_note else "/audio/"
            with open(file_path, "rb") as f:
                files = {"file": ("voice.webm", f, "audio/webm")}
                data = {"device_id": "bella-desktop"}
                if not is_note:
                    data["chat_response"] = "true"
                r = requests.post(
                    f"{self.base_url}{endpoint}",
                    files=files,
                    data=data,
                    timeout=self.audio_timeout,
                )
            return r.json()
        except Exception as exc:
            return {"error": str(exc)}

    # ------------------------------------------------------------------
    # Memories
    # ------------------------------------------------------------------

    def get_memories(self) -> dict:
        return self._get("/memories/")
        
    def get_all_memories(self) -> dict:
        return self._get("/memories/", params={"include_superseded": "false"})

    def get_memories_about(self, entity: str) -> dict:
        return self._get(f"/memories/about/{entity}")

    def search_memories(self, query: str) -> dict:
        return self._get("/memories/search", params={"q": query})

    # ------------------------------------------------------------------
    # Notes
    # ------------------------------------------------------------------

    def get_notes(self) -> dict:
        return self._get("/notes/")

    def create_note(self, title: str, body: str) -> dict:
        return self._post("/notes/", json={"title": title, "body": body})

    def update_note(self, note_id: int, title: str, body: str) -> dict:
        return self._put(f"/notes/{note_id}", json={
            "title": title, "body": body,
        })

    def delete_note(self, note_id: int) -> dict:
        return self._delete(f"/notes/{note_id}")

    # ------------------------------------------------------------------
    # Files
    # ------------------------------------------------------------------

    def upload_file(self, filepath):
        """Upload a file to the server. filepath is the local path to the file."""
        try:
            filename = os.path.basename(filepath)
            with open(filepath, 'rb') as f:
                files = {'file': (filename, f)}
                response = requests.post(f"{self.base_url}/files/upload", files=files, timeout=30)
                response.raise_for_status()
                return response.json()
        except Exception as e:
            return {"error": str(e)}

    def list_files(self):
        """List all files on the server."""
        try:
            response = requests.get(f"{self.base_url}/files/", timeout=10)
            response.raise_for_status()
            return response.json()
        except Exception as e:
            return {"error": str(e)}

    def download_file(self, filename, save_to):
        """Download a file from server and save locally."""
        try:
            response = requests.get(f"{self.base_url}/files/download/{filename}", timeout=30, stream=True)
            response.raise_for_status()
            with open(save_to, 'wb') as f:
                for chunk in response.iter_content(chunk_size=8192):
                    f.write(chunk)
            return {"status": "downloaded", "filename": filename, "saved_to": save_to}
        except Exception as e:
            return {"error": str(e)}

    def delete_file(self, filename):
        """Delete a file from the server."""
        try:
            response = requests.delete(f"{self.base_url}/files/{filename}", timeout=10)
            response.raise_for_status()
            return response.json()
        except Exception as e:
            return {"error": str(e)}

    # ------------------------------------------------------------------
    # Email
    # ------------------------------------------------------------------

    def sync_email(self, account: str, max_results: int = 15) -> dict:
        base = self.base_url or self.funnel_url
        try:
            r = requests.post(
                f"{base}/email/sync",
                params={"account": account, "max_results": max_results},
                json={"account": account, "max_results": max_results},
                timeout=self.timeout,
            )
            return r.json()
        except Exception as exc:
            return {"error": str(exc)}

    def get_email_list(self, limit: int = 50) -> dict:
        base = self.base_url or self.funnel_url
        try:
            r = requests.get(
                f"{base}/email/list",
                params={"limit": limit},
                timeout=self.timeout,
            )
            return r.json()
        except Exception as exc:
            return {"error": str(exc)}

    def get_email(self, email_id: str) -> dict:
        base = self.base_url or self.funnel_url
        try:
            r = requests.get(
                f"{base}/email/{email_id}",
                timeout=self.timeout,
            )
            return r.json()
        except Exception as exc:
            return {"error": str(exc)}

    # ------------------------------------------------------------------
    # Server info
    # ------------------------------------------------------------------

    def health_check(self) -> dict:
        return self._get("/")

    def get_server_stats(self) -> dict:
        return self._get("/server/stats")

    def get_devices(self) -> dict:
        if not self.base_url:
            if not self.connect():
                return {"error": "Not connected to server"}
        return self._get("/devices/")

    def get_device_stats(self, device_id: str) -> dict:
        if not self.base_url:
            if not self.connect():
                return {"error": "Not connected to server"}
        return self._get(f"/devices/{device_id}/stats")

    # ------------------------------------------------------------------
    # Bella Live (Continuous Voice Mode)
    # ------------------------------------------------------------------

    def live_start(self, device_id: str = "desktop_live") -> dict:
        base = self.base_url or self.funnel_url
        try:
            r = requests.post(f"{base}/live/start", json={"device_id": device_id}, timeout=self.timeout)
            return r.json()
        except Exception as exc:
            return {"error": str(exc)}

    def live_talk(self, text: str, session_id: str) -> dict:
        base = self.base_url or self.funnel_url
        try:
            r = requests.post(f"{base}/live/talk", json={"text": text, "session_id": session_id}, timeout=self.timeout)
            return r.json()
        except Exception as exc:
            return {"error": str(exc)}

    def live_end(self, session_id: str) -> dict:
        base = self.base_url or self.funnel_url
        try:
            r = requests.post(f"{base}/live/end", params={"session_id": session_id}, timeout=self.timeout)
            return r.json()
        except Exception as exc:
            return {"error": str(exc)}

    # ------------------------------------------------------------------
    # Internal HTTP helpers
    # ------------------------------------------------------------------

    def _get(self, path: str, params: dict | None = None) -> dict:
        try:
            r = requests.get(
                f"{self.base_url}{path}",
                params=params,
                timeout=self.timeout,
            )
            return r.json()
        except Exception as exc:
            return {"error": str(exc)}

    def _post(self, path: str, json: dict | None = None) -> dict:
        try:
            r = requests.post(
                f"{self.base_url}{path}",
                json=json,
                timeout=self.timeout,
            )
            return r.json()
        except Exception as exc:
            return {"error": str(exc)}

    def _put(self, path: str, json: dict | None = None) -> dict:
        try:
            r = requests.put(
                f"{self.base_url}{path}",
                json=json,
                timeout=self.timeout,
            )
            return r.json()
        except Exception as exc:
            return {"error": str(exc)}

    def _delete(self, path: str, params: dict | None = None) -> dict:
        try:
            r = requests.delete(
                f"{self.base_url}{path}",
                params=params,
                timeout=self.timeout,
            )
            return r.json()
        except Exception as exc:
            return {"error": str(exc)}
