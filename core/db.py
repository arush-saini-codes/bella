"""
core/db.py — Bella SQLite Database Connection

Handles connection to the local bella.db database.
"""
import sqlite3
import os
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DB_FILE = PROJECT_ROOT / "bella.db"

def get_connection() -> sqlite3.Connection:
    """Returns a connection to the Bella SQLite database."""
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    return conn

def create_tables() -> None:
    """Initialize database schemas."""
    conn = get_connection()
    try:
        cursor = conn.cursor()
        
        # Create file_knowledge table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS file_knowledge (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                filename TEXT NOT NULL,
                filepath TEXT NOT NULL UNIQUE,
                summary TEXT,
                category TEXT,
                added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        conn.commit()
        logger.info("Database tables initialized successfully.")
    except Exception as e:
        logger.error(f"Failed to create tables: {e}")
    finally:
        conn.close()
