"""
agents/file_sorter.py — AI agent for sorting files
"""
import os
import shutil
import logging
from pathlib import Path
import ollama

from core.prompts import FILE_SORTER_PROMPT
from core.brain import OLLAMA_MODEL

logger = logging.getLogger(__name__)

def get_target_directory(category: str, base_dir: Path) -> Path:
    """Map a category to a specific directory inside base_dir."""
    cat_dir = base_dir / category
    if not cat_dir.exists():
        cat_dir.mkdir(parents=True, exist_ok=True)
    return cat_dir

def sort_file(filepath: str, base_destination_dir: str) -> str | None:
    """
    Uses Ollama to determine the category for a file and moves it there.
    Returns the new path of the file, or None if failed.
    """
    file_path_obj = Path(filepath)
    if not file_path_obj.exists():
        logger.error(f"File to sort does not exist: {filepath}")
        return None

    filename = file_path_obj.name
    
    try:
        response = ollama.chat(
            model=OLLAMA_MODEL,
            messages=[
                {"role": "system", "content": FILE_SORTER_PROMPT},
                {"role": "user", "content": f"File name: {filename}"}
            ],
            options={"temperature": 0.1}
        )
        
        category = response["message"]["content"].strip()
        # Clean up output just in case
        valid_categories = ["Documents", "Images", "Code", "Spreadsheets", "Archives", "Executables", "Others"]
        if category not in valid_categories:
            # Fallback for hallucinated categories
            for valid in valid_categories:
                if valid.lower() in category.lower():
                    category = valid
                    break
            else:
                category = "Others"
                
        target_dir = get_target_directory(category, Path(base_destination_dir))
        new_filepath = target_dir / filename
        
        # Handle conflicts
        counter = 1
        while new_filepath.exists():
            new_filepath = target_dir / f"{file_path_obj.stem}_{counter}{file_path_obj.suffix}"
            counter += 1
            
        shutil.move(str(file_path_obj), str(new_filepath))
        logger.info(f"Moved {filename} -> {new_filepath} (Category: {category})")
        return str(new_filepath)
        
    except Exception as e:
        logger.error(f"Failed to sort file {filename}: {e}")
        return None
