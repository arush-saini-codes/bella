"""
core/file_watcher.py — Background process to monitor files
"""
import os
import time
import logging
from pathlib import Path
from threading import Thread

from agents.file_sorter import sort_file
from agents.document_summarizer import summarize_document
from core.executor import COMMON_FOLDERS

logger = logging.getLogger(__name__)

class FileWatcher:
    def __init__(self, watch_dirs: list[str], check_interval: int = 10):
        self.watch_dirs = watch_dirs
        self.check_interval = check_interval
        self.running = False
        self._thread = None
        self._seen_files = set()

    def _get_current_files(self) -> set:
        """Get a set of all file paths in the watched directories."""
        files = set()
        for watch_dir in self.watch_dirs:
            path = Path(watch_dir)
            if not path.exists():
                continue
                
            for item in path.iterdir():
                if item.is_file():
                    files.add(str(item))
        return files

    def _loop(self):
        logger.info(f"FileWatcher started. Monitoring: {self.watch_dirs}")
        
        # Initialize seen files so we don't process everything on startup
        self._seen_files = self._get_current_files()
        
        while self.running:
            try:
                time.sleep(self.check_interval)
                current_files = self._get_current_files()
                
                new_files = current_files - self._seen_files
                
                for file_path in new_files:
                    self._process_new_file(file_path)
                    
                self._seen_files = current_files
                
            except Exception as e:
                logger.error(f"Error in FileWatcher loop: {e}")
                time.sleep(self.check_interval)

    def _process_new_file(self, file_path: str):
        """Sort and summarize the new file."""
        logger.info(f"New file detected: {file_path}")
        
        # We'll use Documents as the base destination for sorting if it's from Downloads
        base_dest = COMMON_FOLDERS.get("documents", os.path.expanduser("~/Documents"))
        
        # 1. Sort the file
        new_path = sort_file(file_path, base_dest)
        
        # 2. Summarize the file (using the new path if it was moved, else original)
        target_path = new_path if new_path else file_path
        
        # Extract category from the directory name if it was moved
        category = "Uncategorized"
        if new_path:
            category = Path(new_path).parent.name
            
        summarize_document(target_path, category)

    def start(self):
        """Start the background watcher thread."""
        if self.running:
            return
        self.running = True
        self._thread = Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self):
        """Stop the background watcher thread."""
        self.running = False
        if self._thread:
            self._thread.join(timeout=2)

def start_file_watcher():
    """Convenience function to start default watcher."""
    downloads_dir = COMMON_FOLDERS.get("downloads", os.path.expanduser("~/Downloads"))
    documents_dir = COMMON_FOLDERS.get("documents", os.path.expanduser("~/Documents"))
    
    # We primarily want to watch Downloads for new incoming files
    watcher = FileWatcher(watch_dirs=[downloads_dir], check_interval=10)
    watcher.start()
    return watcher
