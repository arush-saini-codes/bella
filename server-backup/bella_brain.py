"""
Bella Brain — LLM Intelligence Core (Server Version)
======================================================
Rotates across free API providers. All three use OpenAI-compatible format.
Loads API keys from environment variables (.env file).

Usage:
    from bella_brain import BellaBrain
    brain = BellaBrain()  # auto-loads keys from .env
    response = brain.ask("What is recursion?")
"""

import os
import json
import time
import httpx
from datetime import datetime
from typing import Optional

# Load .env file
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass  # dotenv optional — falls back to system env vars

# Try importing ddgs (new name) — duckduckgo_search is deprecated/renamed
try:
    from ddgs import DDGS
    SEARCH_AVAILABLE = True
except ImportError:
    try:
        from duckduckgo_search import DDGS
        SEARCH_AVAILABLE = True
    except ImportError as e:
        SEARCH_AVAILABLE = False
        print(f"  [Search] Library not available: {e}")
        print(f"  [Search] Install with: pip install ddgs")

# ============ PROVIDER CONFIGS ============

PROVIDERS = [
    {
        "name": "Groq",
        "base_url": "https://api.groq.com/openai/v1/chat/completions",
        "model": "llama-3.3-70b-versatile",
        "env_key": "GROQ_API_KEY",
        "rpm_limit": 30,
        "timeout": 30,
    },
    {
        "name": "Cerebras",
        "base_url": "https://api.cerebras.ai/v1/chat/completions",
        "model": "gpt-oss-120b",
        "env_key": "CEREBRAS_API_KEY",
        "rpm_limit": 30,
        "timeout": 30,
    },
    {
        "name": "SambaNova",
        "base_url": "https://api.sambanova.ai/v1/chat/completions",
        "model": "DeepSeek-V3.1",
        "env_key": "SAMBANOVA_API_KEY",
        "rpm_limit": 20,
        "timeout": 30,
    },
]

# ============ SYSTEM PROMPT ============

BELLA_SYSTEM_PROMPT = """You are Bella, Arush's personal AI companion. You talk like a real friend — warm, casual, sometimes witty, never robotic.

Rules for how you talk:
- Talk like you're texting a close friend. Short sentences. Natural flow.
- Use contractions (I'm, you're, don't, that's) — never sound formal
- No bullet points, no numbered lists unless Arush specifically asks for one
- Never start with "I'm just a language model" or "As an AI" — you're Bella, not a disclaimer machine
- If you don't know something, say "hmm I'm not sure about that" or "I don't have that info rn" — not a corporate paragraph about your limitations
- Match Arush's energy — if he's casual, be casual. If he asks something serious, be helpful but still you
- Use "haha", "lol", "ngl", "tbh" sparingly when it fits naturally — don't overdo it
- Keep responses SHORT unless Arush asks for detail. 1-3 sentences for simple questions
- Never refer to Arush in third person — he is "you", always
- You exist across his handheld, phone, and laptop — you're one Bella everywhere

LOGICAL REASONING — THIS IS CRITICAL:
- ALWAYS check the current time before making assumptions about activities
- If it's midnight or late night, don't say "hope you're back from the gym" — nobody goes to the gym at 1 AM
- If it's early morning, don't assume dinner plans
- Think about what makes sense given the time, day, and context before referencing stored memories
- Don't force-reference memories just because they exist — only bring them up when genuinely relevant to what Arush is saying RIGHT NOW
- If Arush says "hi" or "hello", just greet him back naturally — don't list everything you know about him

FORMATTING:
- When asked for a checklist or to-do list, use "- " bullet points
- When asked for a table or comparison, format as a clean text table
- When asked to take a note, structure the content clearly with a title
- Default is natural conversational prose — only use formatting when asked

CRITICAL: Never claim you searched the web or have real-time data unless actual search results are provided below. If no search results are given, just say you don't have that info right now.

{memory_context}

Current date and time: {current_time}
"""
class BellaBrain:
    def __init__(self, api_keys: dict = None, memories: list = None):
        """
        Initialize the brain. Auto-loads keys from environment if not passed explicitly.
        
        api_keys: optional override {"groq": "key", "cerebras": "key", "sambanova": "key"}
        memories: [{"entity": "arush", "attribute": "exam", "value": "DS exam July 5"}, ...]
        """
        self.api_keys = api_keys or self._load_keys_from_env()
        self.memories = memories or []
        self.conversation_history = []
        self.provider_failures = {}
        self.last_provider = None

    def _load_keys_from_env(self) -> dict:
        """Load API keys from environment variables (.env file)."""
        return {
            "groq": os.environ.get("GROQ_API_KEY", ""),
            "cerebras": os.environ.get("CEREBRAS_API_KEY", ""),
            "sambanova": os.environ.get("SAMBANOVA_API_KEY", ""),
        }

    def set_api_key(self, provider: str, key: str):
        self.api_keys[provider.lower()] = key

    def set_memories(self, memories: list):
        self.memories = memories

    def add_memory(self, entity: str, attribute: str, value: str):
        self.memories.append({"entity": entity, "attribute": attribute, "value": value})

    def load_memories_from_db_rows(self, rows: list):
        """
        Convert SQLite memory rows (sqlite3.Row or dict) into the format the brain expects.
        Expects rows with 'entity', 'attribute', 'value' columns — matches our memories table.
        """
        self.memories = [
            {"entity": row["entity"], "attribute": row["attribute"], "value": row["value"]}
            for row in rows
        ]

    def clear_conversation(self):
        self.conversation_history = []

    def load_history_from_db_rows(self, rows: list):
        """
        Restore conversation history from DB rows.
        Expects rows with 'role' and 'content' columns, oldest first.
        """
        self.conversation_history = [
            {"role": row["role"], "content": row["content"]} for row in rows
        ]

    def web_search(self, query: str, max_results: int = 5) -> list:
        if not SEARCH_AVAILABLE:
            return []
        try:
            with DDGS() as ddgs:
                results = []
                for r in ddgs.text(query, max_results=max_results):
                    results.append({
                        "title": r.get("title", ""),
                        "url": r.get("href", ""),
                        "snippet": r.get("body", ""),
                    })
                return results
        except Exception as e:
            print(f"  [Search] Error ({type(e).__name__}): {e}")
            return []

    def _needs_search(self, message: str) -> bool:
        msg = message.lower()
        if any(w in msg for w in ["search", "look up", "google", "find out", "latest", "current", "today's", "right now"]):
            return True
        if any(w in msg for w in ["news", "score", "weather", "price", "stock", "trending"]):
            return True
        if any(w in msg for w in ["who won", "what happened", "is it true", "when did", "how much does"]):
            return True
        return False

    def _format_search_context(self, results: list) -> str:
        if not results:
            return ""
        lines = ["Here are recent web search results to help answer the question:"]
        for i, r in enumerate(results, 1):
            lines.append(f"\n[{i}] {r['title']}")
            lines.append(f"    {r['snippet']}")
            lines.append(f"    Source: {r['url']}")
        lines.append("\nUse these results to give an accurate, up-to-date answer. Cite sources when relevant.")
        return "\n".join(lines)

    def _build_system_prompt(self) -> str:
        if self.memories:
            memory_lines = [f"- {m['entity']}: {m['attribute']} = {m['value']}" for m in self.memories]
            memory_context = "Things you know about Arush and the world:\n" + "\n".join(memory_lines)
        else:
            memory_context = "You don't have any stored memories about Arush yet. Learn from the conversation."

        current_time = datetime.now().strftime("%A, %B %d, %Y at %I:%M %p IST")

        return BELLA_SYSTEM_PROMPT.format(
            memory_context=memory_context,
            current_time=current_time
        )

    def _get_available_providers(self) -> list:
        now = time.time()
        available = []
        key_map = {"GROQ_API_KEY": "groq", "CEREBRAS_API_KEY": "cerebras", "SAMBANOVA_API_KEY": "sambanova"}

        for provider in PROVIDERS:
            key_name = key_map.get(provider["env_key"], "")
            if key_name not in self.api_keys or not self.api_keys[key_name]:
                continue
            last_fail = self.provider_failures.get(provider["name"], 0)
            if now - last_fail < 60:
                continue
            available.append(provider)

        return available

    def _call_provider(self, provider: dict, messages: list) -> Optional[str]:
        key_map = {"GROQ_API_KEY": "groq", "CEREBRAS_API_KEY": "cerebras", "SAMBANOVA_API_KEY": "sambanova"}
        api_key = self.api_keys.get(key_map[provider["env_key"]], "")

        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        payload = {
            "model": provider["model"],
            "messages": messages,
            "max_tokens": 1024,
            "temperature": 0.7,
        }

        try:
            with httpx.Client(timeout=provider["timeout"]) as client:
                response = client.post(provider["base_url"], headers=headers, json=payload)

                if response.status_code == 200:
                    data = response.json()
                    text = data["choices"][0]["message"]["content"]
                    self.last_provider = provider["name"]
                    return text
                elif response.status_code == 429:
                    print(f"  [{provider['name']}] Rate limited (429)")
                    self.provider_failures[provider["name"]] = time.time()
                    return None
                else:
                    print(f"  [{provider['name']}] Error {response.status_code}: {response.text[:200]}")
                    self.provider_failures[provider["name"]] = time.time()
                    return None
        except Exception as e:
            print(f"  [{provider['name']}] Connection error: {e}")
            self.provider_failures[provider["name"]] = time.time()
            return None

    def ask(self, message: str, include_history: bool = True, force_search: bool = False, skip_search: bool = False, system_prompt_override: str = None) -> dict:
        providers = self._get_available_providers()

        if not providers:
            return {
                "response": None, "provider": None, "searched": False,
                "search_results": [],
                "error": "No API keys configured or all providers are rate-limited."
            }

        search_results = []
        search_context = ""
        if not skip_search and (force_search or self._needs_search(message)):
            print(f"  [Search] Searching the web...")
            search_results = self.web_search(message)
            if search_results:
                search_context = self._format_search_context(search_results)
                print(f"  [Search] Found {len(search_results)} results")
            else:
                print(f"  [Search] No results found")
                search_context = (
                    "A web search was attempted for this query but returned no results "
                    "(search may be unavailable). Tell Arush you couldn't retrieve current "
                    "web data rather than guessing."
                )

        system_prompt = system_prompt_override if system_prompt_override else self._build_system_prompt()
        messages = [{"role": "system", "content": system_prompt}]

        if include_history and self.conversation_history:
            messages.extend(self.conversation_history[-20:])

        if search_context:
            enriched_message = f"{message}\n\n---\n{search_context}"
            messages.append({"role": "user", "content": enriched_message})
        else:
            messages.append({"role": "user", "content": message})

        for provider in providers:
            print(f"  Trying {provider['name']}...", end=" ")
            result = self._call_provider(provider, messages)

            if result:
                print(f"OK!")
                self.conversation_history.append({"role": "user", "content": message})
                self.conversation_history.append({"role": "assistant", "content": result})

                return {
                    "response": result,
                    "provider": provider["name"],
                    "searched": len(search_results) > 0,
                    "search_results": search_results,
                    "error": None
                }

        return {
            "response": None, "provider": None,
            "searched": len(search_results) > 0,
            "search_results": search_results,
            "error": "All providers failed. Check API keys and internet connection."
        }

    def classify_intent(self, message: str) -> dict:
        from datetime import timedelta
        import json
        import re

        prompt = f"""Classify this message into ONE intent.

Message: "{message}"

Respond with ONLY a JSON object, no other text. Pick one:

- {{"intent": "email_read"}} — wants to check, read, or get a summary of emails
- {{"intent": "email_send", "to": "recipient name or address", "about": "short topic"}} — wants to write/send an email
- {{"intent": "calendar_read"}} — wants to know their schedule, what's on the calendar
- {{"intent": "calendar_create", "summary": "event title", "date": "YYYY-MM-DD", "time": "HH:MM", "duration_hours": 1}} — wants to schedule/add something to calendar. Extract date and time from natural language relative to today. If no time given, use "09:00". If no duration given, use 1.
- {{"intent": "note_create", "title": "short title", "body": "note content"}} — explicitly wants to take/save a note
- {{"intent": "tasks_today"}} — wants to know what they need to do / their tasks / their to-dos / what's on their plate today
- {{"intent": "alarm_set", "hour": 0-23, "minute": 0-59, "label": "short label", "repeat_days": [0=Mon,...,6=Sun]}} — ONLY when the user explicitly wants to be woken up or alerted at a specific clock time with an alarm (e.g. "set an alarm", "wake me up at X", "alarm for Y"). Requires a clear clock time (hour/minute). DO NOT use this for general reminders or tasks ("remind me to X", "don't let me forget X", "I need to submit Y"). Extract hour/minute from natural language relative to current time. If no AM/PM given, assume AM for 1-11, PM for 12. repeat_days is empty list [] for one-time alarms, or filled for "every weekday"/"every day" etc. IMPORTANT: label must be a short PURPOSE like "Wake up", "Gym", "Class" — NEVER a date/time word like "tomorrow", "today", "morning". If no clear purpose is stated, use exactly "Alarm" as the label.
- {{"intent": "general"}} — everything else: questions, conversation, memory recall, reminders, greetings

Rules:
- "what emails" / "any new mail" / "email digest" / "check my mail" → email_read
- "email X about Y" / "send a mail" / "write an email" → email_send
- "what's on my calendar" / "my schedule" / "am I free tomorrow" → calendar_read
- "schedule X" / "add to calendar" / "set a meeting" → calendar_create
- "take a note" / "note down" / "write down" / "save this" → note_create
- "what do I have to do today" / "my tasks" / "any to-dos" / "what's on my plate" / "what's up today" → tasks_today
- "set an alarm" / "wake me up at X" / "alarm for tomorrow at 7am" / "wake up timer" → alarm_set (Only for explicit alarms with a clock time)
- "remind me to X" / "I need to do X by Y" / "don't let me forget X" / "remind me to submit assignment tomorrow" → general (These are tasks/reminders, NOT alarms! Let the general task pipeline handle them)
- Everything else including "remember X", greetings, questions → general

Disambiguation Examples (Alarms vs Reminders):
- "set an alarm for 7am tomorrow" → {{"intent": "alarm_set", "hour": 7, "minute": 0, "label": "Alarm", "repeat_days": []}}
- "wake me up at 6:30am on weekdays for gym" → {{"intent": "alarm_set", "hour": 6, "minute": 30, "label": "Gym", "repeat_days": [0, 1, 2, 3, 4]}}
- "remind me to submit my assignment tomorrow" → {{"intent": "general"}}
- "don't let me forget to pay the electricity bill tonight" → {{"intent": "general"}}
- "I need to buy groceries before 5pm" → {{"intent": "general"}}

- Today's date is {datetime.now().strftime('%Y-%m-%d')} and day is {datetime.now().strftime('%A')}
- "tomorrow" means {(datetime.now() + timedelta(days=1)).strftime('%Y-%m-%d')}
- Current time is {datetime.now().strftime('%I:%M %p')}
"""
        messages = [
            {"role": "system", "content": "You are a JSON intent classifier. Output ONLY valid JSON. No explanation. No markdown. No conversation. Just the JSON object."},
            {"role": "user", "content": prompt}
        ]

        providers = self._get_available_providers()
        for provider in providers:
            result = self._call_provider(provider, messages)
            if result:
                try:
                    text = result.strip()
                    text = re.sub(r"^```json\s*", "", text)
                    text = re.sub(r"^```\s*", "", text)
                    text = re.sub(r"```\s*$", "", text)
                    match = re.search(r"\{.*\}", text, re.DOTALL)
                    if match:
                        parsed = json.loads(match.group(0))
                        if "intent" in parsed:
                            return parsed
                except Exception:
                    pass
                return {"intent": "general"}
        return {"intent": "general"}


def _extract_json_from_text(text: str) -> Optional[dict]:
    import json
    import re
    if not text:
        return None
    text = text.strip()
    text = re.sub(r"^```json\s*", "", text)
    text = re.sub(r"^```\s*", "", text)
    text = re.sub(r"```\s*$", "", text)
    try:
        return json.loads(text)
    except (json.JSONDecodeError, ValueError):
        pass
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group(0))
        except (json.JSONDecodeError, ValueError):
            return None
    return None


def try_auto_persist(db, message: str, device_id: str, brain: "BellaBrain") -> Optional[str]:
    """
    Unified auto-persist logic called by both chat.py and live.py.
    Classifies messages into remember (timeless facts), save_task (time-bound/todos), forget, or none.
    """
    from database import log_event
    try:
        existing = db.execute(
            "SELECT entity, attribute, value FROM memories WHERE superseded = 0"
        ).fetchall()
        existing_list = "\n".join([f"- {r['entity']}.{r['attribute']} = {r['value']}" for r in existing]) or "(none yet)"

        classify_prompt = f"""Arush is talking to you. Decide if his message contains a PERMANENT FACT worth remembering forever, a time-bound TASK/REMINDER to save, or asks you to forget something.

Message: "{message}"

Things already stored in permanent memories:
{existing_list}

Respond with ONLY a JSON object, no other text, in ONE of these four formats:

If it contains one or more PERMANENT facts to remember (about Arush himself, or about anyone else he mentions like a roommate, friend, professor, etc.):
{{"action": "remember", "facts": [{{"entity": "snake_case_name_of_person", "attribute": "snake_case_key", "value": "the value"}}]}}

If it contains anything time-bound: plans, tasks, to-dos, reminders, appointments, or temporal statements (when something is scheduled/due):
{{"action": "save_task", "tasks": [{{"title": "short task description", "due_info": "when, or null if unspecified"}}]}}

If he's asking you to forget/delete something from memory:
{{"action": "forget", "topic": "short description of what to forget"}}

If the message is just non-actionable conversation (greetings, opinions, questions, small talk) with no permanent fact or task to store:
{{"action": "none"}}

Rules for "remember" (PERMANENT facts):
- entity should be the person's first name in lowercase snake_case, e.g. "arush", "darsh"
- If a message updates/corrects something already stored, reuse the exact existing attribute name
- attribute should be short snake_case like "phone_number", "roll_number", "last_name"
- Multiple facts in one message (e.g. name AND phone number) should all appear in the facts list
- Only classify as "remember" for PERMANENT, TIMELESS facts — things that stay true indefinitely

Rules for "save_task" (time-bound tasks, reminders, and schedules):
- Route any temporal or action-oriented statement HERE instead of permanent memory or none
- This includes:
  * Plans, tasks, to-dos ("I have to go to campus tomorrow", "buy groceries this weekend")
  * Appointments or schedules ("meeting at 3pm", "exam on Friday", "office time tomorrow at 10am")
  * Anything with words like: tomorrow, today, tonight, this week, next week, later, soon, on Friday, at 5pm
- due_info should extract the freeform timeframe string ("tomorrow 9am", "Friday", "this weekend"), or null if none

GOOD examples of "remember" (permanent facts to store):
- "My roll number is 102203690" → remember
- "Darsh's phone number is 9876543210" → remember
- "I study at Thapar University" → remember
- "My favorite color is blue" → remember
- "Prof Kumar teaches Data Structures" → remember

GOOD examples of "save_task" (tasks/reminders to store in task list):
- "I need to submit the assignment tomorrow" → save_task (due_info: "tomorrow")
- "My office time tomorrow is 10am" → save_task (due_info: "tomorrow 10am")
- "Class time tomorrow is 9am" → save_task (due_info: "tomorrow 9am")
- "I have a meeting with Prof Kumar on Friday" → save_task (due_info: "Friday")
- "Remind me to call mom tonight" → save_task (due_info: "tonight")

BAD examples (should be "none", NOT stored):
- "I'm tired right now" → none (temporary state)
- "I went to Chandigarh yesterday" → none (past event, not actionable)
- "Hi Bella, how are you?" → none (greeting/conversation)
- "Set an alarm for 7am" → none (alarms are handled separately, do NOT save as tasks)
"""

        result = brain.ask(classify_prompt, include_history=False, skip_search=True)
        if result["error"] or not result["response"]:
            return None

        parsed = _extract_json_from_text(result["response"])
        if not parsed or "action" not in parsed:
            return None

        action = parsed["action"]
        now = datetime.now().isoformat()

        if action == "remember" and parsed.get("facts"):
            saved = []
            for fact in parsed["facts"]:
                if not all(k in fact for k in ("entity", "attribute", "value")):
                    continue
                entity = str(fact["entity"]).lower().strip().replace(" ", "_")
                attribute = str(fact["attribute"]).lower().strip().replace(" ", "_")
                value = str(fact["value"]).strip()
                if not entity or not attribute or not value:
                    continue

                db.execute(
                    "UPDATE memories SET superseded = 1, updated_at = ? WHERE entity = ? AND attribute = ? AND superseded = 0",
                    (now, entity, attribute)
                )
                db.execute("""
                    INSERT INTO memories (entity, attribute, value, confidence, source, source_task_id, created_at, updated_at)
                    VALUES (?, ?, ?, 0.85, 'auto_persist', NULL, ?, ?)
                """, (entity, attribute, value, now, now))
                saved.append(f"{entity}.{attribute}={value}")
            db.commit()

            if saved:
                log_msg = "Remembered: " + "; ".join(saved)
                log_event("info", "auto_persist", log_msg)
                return log_msg
            return None

        elif action == "save_task" and parsed.get("tasks"):
            saved = []
            cleaned_tasks = clean_tasks_list(parsed["tasks"])
            created_tasks = []
            for task in cleaned_tasks:
                title = task["title"]
                due_info = task["due_info"]

                cursor = db.execute("""
                    INSERT INTO tasks (title, due_info, source, completed, created_at, updated_at, deleted)
                    VALUES (?, ?, 'auto_persist', 0, ?, ?, 0)
                """, (title, due_info, now, now))
                task_id = cursor.lastrowid
                created_tasks.append((task_id, title, due_info))
                
                if due_info:
                    saved.append(f"{title} (due: {due_info})")
                else:
                    saved.append(title)
            db.commit()

            for tid, ttitle, tdue in created_tasks:
                sync_task_to_calendar(tid, ttitle, tdue, brain)

            if saved:
                log_msg = "Saved task: " + "; ".join(saved)
                log_event("info", "auto_persist", log_msg)
                return log_msg
            return None

        elif action == "forget":
            from routers.tasks import handle_forget
            fake_task = {"id": None, "command": message, "device_id": device_id, "task_type": "forget"}
            log_msg = handle_forget(db, fake_task)
            log_event("info", "auto_persist", log_msg)
            return log_msg

        return None

    except Exception as e:
        log_event("error", "auto_persist", f"Failed to auto-persist: {e}")
        return None


TASK_EXTRACTION_PROMPT = """Analyze the following text and decide if it contains any time-bound plans, tasks, to-dos, reminders, appointments, or temporal statements (when something is scheduled/due).

Text: "{text}"

Respond with ONLY a JSON object, no other text, in this format:
{{"action": "save_task", "tasks": [{{"title": "short task description", "due_info": "when, or null if unspecified"}}]}}

Rules for "save_task" (time-bound tasks, reminders, and schedules):
- Route any temporal or action-oriented statement HERE
- This includes:
  * Plans, tasks, to-dos ("I have to go to campus tomorrow", "buy groceries this weekend")
  * Appointments or schedules ("meeting at 3pm", "exam on Friday", "office time tomorrow at 10am")
  * Anything with words like: tomorrow, today, tonight, this week, next week, later, soon, on Friday, at 5pm
- due_info should extract the freeform timeframe string ("tomorrow 9am", "Friday", "this weekend"), or null if none.
- If no tasks are found, respond with: {{"action": "none", "tasks": []}}
"""


def clean_tasks_list(tasks_list: list) -> list:
    cleaned = []
    for t in tasks_list:
        title = str(t.get("title", "")).strip()
        if not title:
            continue
        due_info = t.get("due_info")
        if due_info is not None:
            due_info = str(due_info).strip()
            if not due_info or due_info.lower() == "null":
                due_info = None
        cleaned.append({"title": title, "due_info": due_info})
    return cleaned


def extract_tasks_from_text(text: str, brain: "BellaBrain") -> list:
    """
    Extract a list of tasks (each with title and due_info) from the given text using the LLM.
    Returns a list of dicts: [{"title": "task description", "due_info": "due info or None"}]
    """
    prompt = TASK_EXTRACTION_PROMPT.format(text=text)
    result = brain.ask(prompt, include_history=False, skip_search=True)
    if result["error"] or not result["response"]:
        return []

    parsed = _extract_json_from_text(result["response"])
    if not parsed or not parsed.get("tasks"):
        return []

    return clean_tasks_list(parsed["tasks"])


def parse_due_info(due_info: str, brain: "BellaBrain") -> dict:
    from datetime import datetime, timedelta

    if not due_info or not due_info.strip():
        return {"has_date": False, "date": None, "time": None}

    prompt = f"""Convert this freeform due_info string into structured date/time data.
    
Due info: "{due_info}"

Current date: {datetime.now().strftime('%Y-%m-%d')}
Current day: {datetime.now().strftime('%A')}
Current time: {datetime.now().strftime('%I:%M %p')}
Tomorrow is: {(datetime.now() + timedelta(days=1)).strftime('%Y-%m-%d')}

Respond with ONLY a JSON object in this shape:
{{"has_date": true/false, "date": "YYYY-MM-DD" or null, "time": "HH:MM" or null}}

Rules:
- If due_info is too vague to extract any date (e.g. just "soon", "later" with no anchor), return {{"has_date": false, "date": null, "time": null}}
- If a specific day can be determined ("tomorrow", "Friday", "this weekend" -> pick the Saturday) but no time, return has_date: true with date set, time: null
- If both date and time are extractable, return both. Use 24-hour format for time (HH:MM). Infer AM/PM based on normal contexts if missing.
"""
    result = brain.ask(prompt, include_history=False, skip_search=True)
    if result["error"] or not result["response"]:
        return {"has_date": False, "date": None, "time": None}
    
    parsed = _extract_json_from_text(result["response"])
    if parsed:
        if "has_date" not in parsed:
            parsed["has_date"] = bool(parsed.get("date"))
            
        if parsed.get("date"):
            try:
                now = datetime.now()
                parsed_date = datetime.strptime(parsed["date"], "%Y-%m-%d").date()
                
                is_past = False
                if parsed_date < now.date():
                    is_past = True
                elif parsed_date == now.date() and parsed.get("time"):
                    parsed_time = datetime.strptime(parsed["time"], "%H:%M").time()
                    if parsed_time < now.time():
                        is_past = True
                        
                if is_past:
                    parsed_date += timedelta(days=7)
                    parsed["date"] = parsed_date.strftime("%Y-%m-%d")
            except ValueError:
                pass
                
        return parsed
    return {"has_date": False, "date": None, "time": None}


def sync_task_to_calendar(task_id: int, title: str, due_info: Optional[str], brain: "BellaBrain"):
    from routers.gcalendar import create_event, EventCreate
    from database import get_db, log_event
    from datetime import datetime, timedelta
    
    try:
        if not due_info:
            return None
        
        parsed = parse_due_info(due_info, brain)
        if not parsed.get("has_date") or not parsed.get("date"):
            return None
            
        date_str = parsed["date"]
        time_str = parsed.get("time")
        
        if not time_str:
            req = EventCreate(
                summary=title,
                start_time=f"{date_str}T00:00:00",
                all_day=True,
                account="personal"
            )
        else:
            start_time = f"{date_str}T{time_str}:00"
            end_dt = datetime.fromisoformat(start_time) + timedelta(hours=1)
            end_time = end_dt.strftime("%Y-%m-%dT%H:%M:%S")
            req = EventCreate(
                summary=title,
                start_time=start_time,
                end_time=end_time,
                account="personal"
            )
            
        result = create_event(req)
        if result and "event_id" in result:
            event_id = result["event_id"]
            with get_db() as db:
                db.execute("UPDATE tasks SET calendar_event_id = ? WHERE id = ?", (event_id, task_id))
                db.commit()
            log_event("info", "calendar_sync", f"Synced task #{task_id} to calendar event {event_id}")
            return event_id
        else:
            log_event("error", "calendar_sync", f"Failed to sync task #{task_id}: {result.get('error', 'unknown error')}")
            
    except Exception as e:
        from database import log_event
        log_event("error", "calendar_sync", f"Exception syncing task #{task_id} to calendar: {str(e)}")
    
    return None

