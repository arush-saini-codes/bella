import sys
import os
sys.path.insert(0, os.path.dirname(__file__))

from bella_brain import sync_task_to_calendar, BellaBrain
from database import get_db

with get_db() as db:
    cursor = db.execute("INSERT INTO tasks (title, due_info, created_at, updated_at) VALUES ('Test Task', 'tomorrow', 'now', 'now')")
    task_id = cursor.lastrowid
    db.commit()

brain = BellaBrain()
event_id = sync_task_to_calendar(task_id, "Test Task", "tomorrow", brain)
print(f"Returned event_id: {event_id}")

with get_db() as db:
    row = db.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    print(f"DB calendar_event_id: {dict(row).get('calendar_event_id')}")
