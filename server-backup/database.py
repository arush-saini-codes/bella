"""
Bella Server — SQLite Database Layer
Persistent storage for heartbeats, devices, notes, tasks, memories.
"""

import sqlite3
import os
from datetime import datetime
from contextlib import contextmanager

DB_PATH = os.path.join(os.path.dirname(__file__), "data", "bella.db")

def init_db():
    """Create tables if they don't exist."""
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    with get_db() as db:
        # Device registry
        db.execute("""
            CREATE TABLE IF NOT EXISTS devices (
                device_id TEXT PRIMARY KEY,
                status TEXT DEFAULT 'online',
                first_seen TEXT NOT NULL,
                last_seen TEXT NOT NULL,
                total_heartbeats INTEGER DEFAULT 0,
                last_ip TEXT,
                last_rssi INTEGER,
                last_ssid TEXT,
                firmware_version TEXT
            )
        """)

        # Heartbeat log
        db.execute("""
            CREATE TABLE IF NOT EXISTS heartbeat_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_id TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                status TEXT DEFAULT 'online',
                ip_address TEXT,
                rssi INTEGER,
                ssid TEXT,
                endpoint_used TEXT,
                FOREIGN KEY (device_id) REFERENCES devices(device_id)
            )
        """)

        # Notes
        db.execute("""
            CREATE TABLE IF NOT EXISTS notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_id TEXT,
                title TEXT NOT NULL,
                body TEXT DEFAULT '',
                transcript TEXT DEFAULT '',
                summary TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                synced INTEGER DEFAULT 0,
                deleted INTEGER DEFAULT 0
            )
        """)

        # Note jobs for tracking background tasks
        db.execute("""
            CREATE TABLE IF NOT EXISTS note_jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_id TEXT,
                status TEXT DEFAULT 'pending',   -- 'pending', 'processing', 'done', 'failed'
                file_path TEXT,
                hint TEXT,
                note_id INTEGER,                  -- filled in once the note is created
                error TEXT,                       -- filled in if status='failed'
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (note_id) REFERENCES notes(id)
            )
        """)


        # Tasks — user to-dos, reminders, and time-bound items
        db.execute("""
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                due_info TEXT,           -- freeform: "tomorrow 9am", "Friday", "this weekend", NULL if none
                calendar_event_id TEXT,  -- Google Calendar event ID
                source TEXT DEFAULT 'auto_persist',   -- 'auto_persist' or 'manual' or 'note_transcript'
                completed INTEGER DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                deleted INTEGER DEFAULT 0
            )
        """)

        # Task queue
        db.execute("""
            CREATE TABLE IF NOT EXISTS task_queue (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_id TEXT,
                command TEXT NOT NULL,
                task_type TEXT DEFAULT 'general',
                priority INTEGER DEFAULT 0,
                status TEXT DEFAULT 'pending',
                created_at TEXT NOT NULL,
                processed_at TEXT,
                result TEXT,
                error TEXT,
                synced INTEGER DEFAULT 0
            )
        """)

        # Memories — facts Bella learns from conversations
        db.execute("""
            CREATE TABLE IF NOT EXISTS memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                entity TEXT NOT NULL,
                attribute TEXT NOT NULL,
                value TEXT NOT NULL,
                confidence REAL DEFAULT 1.0,
                source TEXT DEFAULT 'conversation',
                source_task_id INTEGER,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                superseded INTEGER DEFAULT 0,
                FOREIGN KEY (source_task_id) REFERENCES task_queue(id)
            )
        """)

        # Index for fast memory lookups
        db.execute("""
            CREATE INDEX IF NOT EXISTS idx_memories_entity 
            ON memories(entity, attribute) WHERE superseded = 0
        """)

        # Server events log
        db.execute("""
            CREATE TABLE IF NOT EXISTS server_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                level TEXT DEFAULT 'info',
                source TEXT,
                message TEXT
            )
        """)

        # Bella Drive
        db.execute("""
            CREATE TABLE IF NOT EXISTS drive_files (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                original_filename TEXT NOT NULL,
                stored_path TEXT NOT NULL,
                album TEXT NOT NULL,
                file_size INTEGER,
                mime_type TEXT,
                file_hash TEXT,
                thumbnail_path TEXT,
                uploaded_at TEXT NOT NULL,
                deleted INTEGER DEFAULT 0,
                uploaded_by TEXT,
                upload_date TEXT
            )
        """)

        cursor = db.execute("PRAGMA table_info(drive_files)")
        drive_cols = {row["name"] for row in cursor.fetchall()}
        if "uploaded_by" not in drive_cols:
            db.execute("ALTER TABLE drive_files ADD COLUMN uploaded_by TEXT")
        if "upload_date" not in drive_cols:
            db.execute("ALTER TABLE drive_files ADD COLUMN upload_date TEXT")

        db.execute("CREATE INDEX IF NOT EXISTS idx_drive_files_hash ON drive_files(file_hash)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_drive_files_user ON drive_files(uploaded_by)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_drive_files_date ON drive_files(upload_date)")

        # Alarms
        db.execute("""
            CREATE TABLE IF NOT EXISTS alarms (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                hour INTEGER NOT NULL,          -- 0-23
                minute INTEGER NOT NULL,        -- 0-59
                label TEXT DEFAULT '',
                enabled INTEGER DEFAULT 1,      -- 0 = off, 1 = on
                repeat_days TEXT DEFAULT '[]',  -- JSON array e.g. [0,1,2,3,4] for weekdays, [] for one-time
                sound TEXT DEFAULT 'default',
                device_id TEXT DEFAULT 'bella-phone',  -- which device created it
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                deleted INTEGER DEFAULT 0       -- soft delete
            )
        """)

        # Handheld WiFi Credentials
        db.execute("""
            CREATE TABLE IF NOT EXISTS wifi_credentials (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ssid TEXT NOT NULL,
                password TEXT NOT NULL,
                priority INTEGER DEFAULT 0,    -- higher = try first
                added_by TEXT DEFAULT 'bella-phone',  -- which device added it
                created_at TEXT NOT NULL,
                deleted INTEGER DEFAULT 0
            )
        """)

        # Handheld Private Files
        db.execute("""
            CREATE TABLE IF NOT EXISTS handheld_files (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                original_filename TEXT NOT NULL,
                stored_path TEXT NOT NULL,       -- relative path inside data/handheld/files/
                file_size INTEGER,
                mime_type TEXT,
                label TEXT DEFAULT '',           -- user-friendly label e.g. "College ID", "Bus Pass"
                created_at TEXT NOT NULL,
                deleted INTEGER DEFAULT 0
            )
        """)

        # --- Schema Migrations ---
        # 1. Ensure tasks table has calendar_event_id column
        cursor = db.execute("PRAGMA table_info(tasks)")
        columns = [row["name"] for row in cursor.fetchall()]
        if "calendar_event_id" not in columns:
            db.execute("ALTER TABLE tasks ADD COLUMN calendar_event_id TEXT")
        
        # 2. Ensure drive_files has new metadata columns
        cursor = db.execute("PRAGMA table_info(drive_files)")
        drive_columns = [row["name"] for row in cursor.fetchall()]
        if "original_created_at" not in drive_columns:
            db.execute("ALTER TABLE drive_files ADD COLUMN original_created_at TEXT")
        if "device_id" not in drive_columns:
            db.execute("ALTER TABLE drive_files ADD COLUMN device_id TEXT")
        if "original_path" not in drive_columns:
            db.execute("ALTER TABLE drive_files ADD COLUMN original_path TEXT")
        if "duration_seconds" not in drive_columns:
            db.execute("ALTER TABLE drive_files ADD COLUMN duration_seconds REAL")
        
        db.commit()

@contextmanager
def get_db():
    """Context manager for database connections."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    try:
        yield conn
    finally:
        conn.close()

def log_event(level: str, source: str, message: str):
    """Write to the server event log."""
    with get_db() as db:
        db.execute(
            "INSERT INTO server_log (timestamp, level, source, message) VALUES (?, ?, ?, ?)",
            (datetime.now().isoformat(), level, source, message)
        )
        db.commit()
