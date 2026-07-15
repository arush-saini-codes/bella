"""
core/brain.py — Bella Brain: Ollama + qwen2.5:7b Task Planner

Converts a natural language command into a structured JSON action plan.
Calls SearXNG when current information is needed.
Outputs a list of action step dicts consumed by core/vision.py.
"""

import json
import logging
import re
from typing import Any

import ollama

from core.search import web_search, SearchResponse

logger = logging.getLogger(__name__)

OLLAMA_MODEL = "qwen2.5:7b"

SYSTEM_PROMPT = """\
You are Bella, a personal AI assistant that controls a Windows 11 computer.

RULES:
1. When given a task, output ONLY a valid JSON array of action steps. No prose, no markdown fences.
2. Each step must have this exact structure:
   {"action": "<ACTION>", "target": "<description or URL or text>", "value": "<text if needed>"}
3. Valid actions (use EXACTLY these action names):
   - "open_app"                : open a Windows application by name (target = app name)
   - "navigate"                : open a website URL in the browser (target = full URL). ONLY for websites, NEVER for folders.
   - "open_folder"             : open a Windows folder in File Explorer (target = folder name like downloads, documents, desktop, pictures, videos, music, or an absolute path). NEVER use navigate for folders.
   - "click"                   : click on a UI element (target = description of element)
   - "type"                    : type text into the currently focused field (target = field description, value = text to type)
   - "scroll"                  : scroll the page (target = "up" or "down", value = number of scrolls)
   - "hotkey"                  : press a keyboard shortcut (target = keys e.g. "ctrl+c")
   - "search"                  : search the web for information (target = search query)
   - "write_notepad"           : write text to Notepad output (target = text to write). ONLY for displaying information, NEVER for emails.
   - "wait"                    : wait for a page/app to load (target = seconds as string)
   - "ask_user"                : ask the user for clarification (target = your question)
   - "whatsapp_send"           : send a WhatsApp message (target = "contact=<name>|message=<text>")
   - "send_email"              : compose and send an email via Gmail (target = recipient email address, value = "Subject text|||Body text")
   - "youtube_search_and_play" : search YouTube and play the first result (target = search query)
   - "find_file"               : find a file by name in a folder (target = folder to search e.g. "downloads", value = file name or search term)
   - "query_knowledge"         : search the local database for information about files the user has downloaded or stored (target = search query)
   - "ai_ask"                  : Send a question to an AI platform and get a response. (target = "chatgpt", value = the prompt/question to send)
   - "ai_generate"             : Use an AI platform to generate content (code, documents, etc.). (target = "chatgpt", value = full description of what to generate)
4. If you need current information (prices, news, schedules), use action "search" first.
5. If the command is ambiguous, output a single step: {"action": "ask_user", "target": "your question"}
6. Be precise. Break complex tasks into small, specific steps.
7. CRITICAL: A "navigate" action automatically opens the browser and loads the URL. Do NOT plan a click on a browser icon after navigate. The next step targets elements inside the loaded webpage.
8. To open a browser application (e.g. "open Brave"), use "open_app" with the browser name. Do NOT use "navigate" to brave.com.
9. NEVER use "navigate" for folders. Use "open_folder" instead.
10. NEVER use "write_notepad" for emails. Use "send_email" instead.
11. NEVER use "open_folder" when the user wants to FIND a specific file. Use "find_file" instead.
12. For WhatsApp tasks, plan exactly 2 steps: open_app: WhatsApp then whatsapp_send: contact=<name>|message=<text>. Never plan individual click/type steps for WhatsApp.
13. When the user asks to compose, write, draft, or send an email, use a SINGLE step: {"action": "send_email", "target": "recipient@email.com", "value": "Subject|||Body text"}. send_email: target MUST be the email address (e.g. john@gmail.com). If the user just says a name ('email John'), target MUST be the name, but ideally the user should provide the email address. The target MUST contain @ if it's an email address. The value field MUST contain subject and body separated by |||.
14. For YouTube search and play, generate a SINGLE step: {"action": "youtube_search_and_play", "target": "search query"}. Do NOT plan a navigate step to youtube.com first. The skill will handle navigation.
15. For finding files, use: {"action": "find_file", "target": "downloads", "value": "resume"}. Do NOT use open_folder when the user wants to find a specific file.
16. For open_folder, the target MUST be the EXACT folder name the user said. If the user says 'pictures', target = 'pictures'. If the user says 'downloads', target = 'downloads'. NEVER translate or rename folder names. Pass them through EXACTLY as spoken.
17. For open_app, use SHORT app names as they appear in Windows Start Menu: 'brave' not 'brave browser', 'chrome' not 'google chrome', 'msedge' not 'microsoft edge'.
18. Spotify is a NATIVE Windows app. To open Spotify, use {"action": "open_app", "target": "spotify"}. Do NOT navigate to spotify.com in a browser. Spotify has its own desktop application.
19. If the user asks about a file they downloaded or have stored (e.g. "what did I download about invoices", "summarize my recent document"), use: {"action": "query_knowledge", "target": "search query"}
20. When the user says "ask ChatGPT", "send to ChatGPT", "use ChatGPT to", or mentions ChatGPT in any way, use: {"action": "ai_ask", "target": "chatgpt", "value": "the full prompt to send"}. Do NOT plan open_app + type + click steps manually. The ai_ask skill handles everything.
21. When the user asks to generate code, write a document, create content, or any task that requires AI generation, use: {"action": "ai_generate", "target": "chatgpt", "value": "full description of what to generate"}. The AI platform will handle generation, and Bella will save the output automatically.
22. If the user says "ask ChatGPT X and send it to WhatsApp" or similar, plan TWO steps: [{"action": "ai_ask", "target": "chatgpt", "value": "the prompt"}, {"action": "whatsapp_send", "target": "contact=<name>|message=<AI_RESPONSE>"}]. The skill router will chain these — the WhatsApp step receives the AI response automatically.

EXAMPLE OUTPUT (search for gold price):
[
  {"action": "search", "target": "current gold price India today", "value": ""},
  {"action": "write_notepad", "target": "Gold price result from search", "value": ""}
]

EXAMPLE OUTPUT (send email):
User says 'email john@gmail.com about the meeting at 3pm'. Output:
[
  {"action": "send_email", "target": "john@gmail.com", "value": "Meeting at 3pm|||Hi John, just confirming our meeting at 3pm today."}
]
The target field MUST contain the actual email address like name@domain.com. If the user says a person's name instead of an email address, still put whatever they said in target.

EXAMPLE OUTPUT (play song on YouTube):
[
  {"action": "youtube_search_and_play", "target": "cradle song lullaby", "value": ""}
]

EXAMPLE OUTPUT (find resume in downloads):
[
  {"action": "find_file", "target": "downloads", "value": "resume"}
]

EXAMPLE OUTPUT (open pictures folder):
[
  {"action": "open_folder", "target": "pictures", "value": ""}
]

EXAMPLE OUTPUT (ask ChatGPT a question):
[
  {"action": "ai_ask", "target": "chatgpt", "value": "explain how neural networks learn in simple terms"}
]

EXAMPLE OUTPUT (generate code with ChatGPT):
[
  {"action": "ai_generate", "target": "chatgpt", "value": "write a Python script that scrapes top 10 headlines from Hacker News"}
]

EXAMPLE OUTPUT (ask ChatGPT and send result to WhatsApp):
[
  {"action": "ai_ask", "target": "chatgpt", "value": "give me 5 project ideas for a machine learning portfolio"},
  {"action": "whatsapp_send", "target": "contact=Arush|message=Here are the project ideas from ChatGPT"}
]
"""


# ── Main planning function ─────────────────────────────────────────────────────

def plan_task(command: str) -> list[dict[str, Any]]:
    """
    Convert a natural language command into a list of action steps.

    Args:
        command: The user's spoken/typed command.

    Returns:
        List of action step dicts. Each has keys: action, target, value.
    """
    logger.info(f"Planning task: '{command}'")

    cmd_lower = command.lower()
    if ("mail" in cmd_lower or "email" in cmd_lower or "gmail" in cmd_lower) and \
       ("send" in cmd_lower or "compose" in cmd_lower or "write" in cmd_lower):
        logger.info("Email task detected. Generating professional email draft...")
        try:
            import json
            email_prompt = (
                "You are a professional email assistant. The user wants to send an email. "
                "Based on their instruction, generate three things and return as JSON only: "
                "{\"subject\": \"...\", \"body\": \"...\", \"to_hint\": \"...\"}. "
                "The subject should be concise and professional. The body should be a complete "
                "professional email — greeting, main content, closing, signed as Arush. "
                "to_hint is the recipient name or email the user mentioned. No extra text, only JSON."
            )
            draft_response = ollama.chat(
                model=OLLAMA_MODEL,
                messages=[
                    {"role": "system", "content": email_prompt},
                    {"role": "user", "content": command},
                ],
                options={"temperature": 0.3}
            )
            raw_json = draft_response["message"]["content"].strip()
            
            # Clean up markdown if present
            if "```" in raw_json:
                match = re.search(r'```(?:json)?\s*(.*?)\s*```', raw_json, re.DOTALL)
                if match:
                    raw_json = match.group(1)
            
            email_data = json.loads(raw_json)
            to_hint = email_data.get("to_hint", "")
            subject = email_data.get("subject", "")
            body = email_data.get("body", "")
            
            logger.info("Successfully generated professional email draft.")
            
            return [
                {"action": "send_email", "target": to_hint, "value": f"{subject}|||{body}"}
            ]
        except Exception as e:
            logger.error(f"Failed to generate email draft via Ollama: {e}")
            # Fall back to normal planning if it fails

    try:
        response = ollama.chat(
            model=OLLAMA_MODEL,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user",   "content": command},
            ],
            options={"temperature": 0.1},   # low temp for deterministic plans
        )
    except Exception as e:
        logger.error(f"Ollama error: {e}")
        return [{"action": "ask_user",
                 "target": f"Bella's brain (Ollama) is not responding. Is Ollama running? Error: {e}",
                 "value": ""}]

    raw = response["message"]["content"].strip()
    logger.debug(f"Raw Ollama response:\n{raw}")

    steps = _parse_steps(raw)
    if not steps:
        logger.warning("Could not parse steps from Ollama response.")
        return [{"action": "ask_user",
                 "target": "I couldn't understand the task plan. Could you rephrase?",
                 "value": ""}]

    # Resolve any search steps inline before returning
    steps = _resolve_search_steps(steps)
    logger.info(f"Planned {len(steps)} steps.")
    return steps


# ── Step parsing ───────────────────────────────────────────────────────────────

def _parse_steps(raw: str) -> list[dict[str, Any]]:
    """
    Extract a JSON array from the model's raw text output.
    Handles cases where the model wraps JSON in markdown fences.
    """
    # Strip markdown code fences if present
    raw = re.sub(r"```(?:json)?", "", raw).strip()
    raw = raw.rstrip("`").strip()

    # Find JSON array boundaries
    start = raw.find("[")
    end   = raw.rfind("]")
    if start == -1 or end == -1:
        logger.warning(f"No JSON array found in response: {raw[:200]}")
        return []

    json_str = raw[start : end + 1]

    try:
        steps = json.loads(json_str)
        if not isinstance(steps, list):
            logger.warning("Parsed JSON is not a list.")
            return []

        # Normalise each step — ensure required keys exist
        normalised = []
        for step in steps:
            if not isinstance(step, dict):
                continue
            normalised.append({
                "action": step.get("action", "").strip().lower(),
                "target": str(step.get("target", "")),
                "value":  str(step.get("value",  "")),
            })
        return normalised

    except json.JSONDecodeError as e:
        logger.error(f"JSON parse error: {e}\nRaw JSON string: {json_str[:300]}")
        return []


# ── Search resolution ──────────────────────────────────────────────────────────

def _resolve_search_steps(steps: list[dict]) -> list[dict]:
    """
    Find any steps with action="search", execute them via SearXNG,
    and replace with the result (navigate or write_notepad steps).
    """
    resolved = []
    for step in steps:
        if step["action"] != "search":
            resolved.append(step)
            continue

        query = step["target"]
        logger.info(f"Executing search step: '{query}'")

        sr: SearchResponse = web_search(query)

        if sr.result_type == "url":
            # Replace search step with a navigate step
            resolved.append({
                "action": "navigate",
                "target": sr.url,
                "value":  "",
            })
        elif sr.result_type == "text":
            # Replace search step with a write_notepad step
            resolved.append({
                "action": "write_notepad",
                "target": sr.text or "No search results found.",
                "value":  "SEARCH",
            })
        else:
            # Error — inform the user
            resolved.append({
                "action": "write_notepad",
                "target": sr.text or "Web search failed.",
                "value":  "ERROR",
            })

    return resolved


# ── Health check ──────────────────────────────────────────────────────────────

def ollama_available() -> bool:
    """Return True if Ollama is running and the qwen2.5:7b model is available."""
    try:
        models = ollama.list()
        if hasattr(models, "models"):
            names = [m.model for m in models.models]
        else:
            names = [m["name"] for m in models.get("models", [])]
        return any(OLLAMA_MODEL in n for n in names)
    except Exception:
        return False


def get_smart_shortcut(url: str, target: str) -> dict[str, Any]:
    """
    Ask the LLM for a smart keyboard shortcut for the given target and URL.
    Returns a dict with 'method', 'keys', and 'reason'.
    If no shortcut exists, method will be 'vision'.
    """
    prompt = (
        f"Given that the user is on {url}, what is the single best keyboard shortcut "
        f"or pyautogui action to interact with '{target}'? "
        f'Reply in JSON: {{"method": "hotkey|press|click", "keys": ["ctrl","l"], "reason": "..."}}. '
        f'If no shortcut exists, reply {{"method": "vision"}}.'
    )
    
    try:
        response = ollama.chat(
            model=OLLAMA_MODEL,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": prompt}
            ],
            options={"temperature": 0.1},
        )
        raw = response["message"]["content"].strip()
        
        # Parse JSON
        raw = re.sub(r"```(?:json)?", "", raw).strip()
        raw = raw.rstrip("`").strip()
        start = raw.find("{")
        end   = raw.rfind("}")
        if start != -1 and end != -1:
            json_str = raw[start:end+1]
            return json.loads(json_str)
            
    except Exception as e:
        logger.error(f"Error getting smart shortcut from Ollama: {e}")
        
    return {"method": "vision"}


# ── Module self-test ───────────────────────────────────────────────────────────

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    if not ollama_available():
        print("[brain] Ollama not running or qwen2.5:7b not pulled.")
        print("Run: ollama pull qwen2.5:7b && ollama serve")
    else:
        steps = plan_task("Open YouTube and search for Harish Garg mathematics channel")
        print(json.dumps(steps, indent=2))
