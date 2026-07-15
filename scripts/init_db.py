"""
scripts/init_db.py — Initialize Bella Database

Run this script once to create the local SQLite database and tables.
"""
import sys
import logging
from pathlib import Path

# Add project root to python path so we can import core
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from core.db import create_tables

logging.basicConfig(level=logging.INFO)

if __name__ == "__main__":
    print("Initializing Bella Database...")
    create_tables()
    print("Database initialized successfully at bella.db.")
