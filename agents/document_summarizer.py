"""
agents/document_summarizer.py — AI agent for summarizing documents
"""
import logging
from pathlib import Path
import ollama

from core.prompts import DOC_SUMMARIZER_PROMPT
from core.brain import OLLAMA_MODEL
from core.knowledge import add_file_knowledge

logger = logging.getLogger(__name__)

def extract_text(filepath: str) -> str | None:
    """Extract text from supported file types."""
    path = Path(filepath)
    ext = path.suffix.lower()
    
    if ext in ['.txt', '.md', '.csv', '.json', '.py', '.js', '.html']:
        try:
            with open(path, 'r', encoding='utf-8') as f:
                # Read up to first 5000 characters to prevent huge token usage
                return f.read(5000)
        except Exception as e:
            logger.error(f"Error reading text from {filepath}: {e}")
            return None
            
    # For unsupported files like .pdf or .docx, we would use external libs like PyPDF2
    # For now, we'll return None and rely on the filename
    return None

def summarize_document(filepath: str, category: str = "Uncategorized") -> bool:
    """
    Reads a document, generates a summary using Ollama, and stores it in the DB.
    """
    path = Path(filepath)
    if not path.exists():
        logger.error(f"File to summarize does not exist: {filepath}")
        return False
        
    filename = path.name
    content = extract_text(filepath)
    
    if not content:
        # If we can't read the content, just store a generic summary based on filename
        summary = f"A file named {filename}. Content could not be automatically read."
        return add_file_knowledge(filename, filepath, summary, category)
        
    try:
        response = ollama.chat(
            model=OLLAMA_MODEL,
            messages=[
                {"role": "system", "content": DOC_SUMMARIZER_PROMPT},
                {"role": "user", "content": f"Document Name: {filename}\n\nContent:\n{content}"}
            ],
            options={"temperature": 0.2}
        )
        
        summary = response["message"]["content"].strip()
        
        # Save to DB
        return add_file_knowledge(filename, filepath, summary, category)
        
    except Exception as e:
        logger.error(f"Failed to summarize document {filename}: {e}")
        return False
