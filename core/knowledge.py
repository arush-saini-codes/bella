"""
core/knowledge.py — Bella Knowledge Retrieval & Storage

Interfaces with the SQLite database to store and retrieve knowledge
about the user's files and documents.
"""
import logging
from typing import List, Dict, Any
from core.db import get_connection

logger = logging.getLogger(__name__)

def add_file_knowledge(filename: str, filepath: str, summary: str, category: str) -> bool:
    """Store or update knowledge about a file in the database."""
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO file_knowledge (filename, filepath, summary, category)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(filepath) DO UPDATE SET
                filename = excluded.filename,
                summary = excluded.summary,
                category = excluded.category,
                added_at = CURRENT_TIMESTAMP
        ''', (filename, filepath, summary, category))
        conn.commit()
        logger.info(f"Added knowledge for file: {filename}")
        return True
    except Exception as e:
        logger.error(f"Failed to add file knowledge: {e}")
        return False
    finally:
        conn.close()

def get_file_summary(filename: str) -> Dict[str, Any] | None:
    """Retrieve summary for a specific file by its name."""
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT * FROM file_knowledge 
            WHERE filename LIKE ? 
            ORDER BY added_at DESC LIMIT 1
        ''', (f"%{filename}%",))
        row = cursor.fetchone()
        if row:
            return dict(row)
        return None
    except Exception as e:
        logger.error(f"Failed to get file summary: {e}")
        return None
    finally:
        conn.close()

def search_knowledge(query: str) -> List[Dict[str, Any]]:
    """Search for files related to a query based on their summary or filename."""
    conn = get_connection()
    try:
        cursor = conn.cursor()
        # Simple LIKE search. For production, full-text search (FTS) is better.
        search_term = f"%{query}%"
        cursor.execute('''
            SELECT * FROM file_knowledge 
            WHERE summary LIKE ? OR filename LIKE ?
            ORDER BY added_at DESC
            LIMIT 5
        ''', (search_term, search_term))
        return [dict(row) for row in cursor.fetchall()]
    except Exception as e:
        logger.error(f"Failed to search knowledge: {e}")
        return []
    finally:
        conn.close()
