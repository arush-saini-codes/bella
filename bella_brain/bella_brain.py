"""
Bella Brain — LLM Intelligence Core
=====================================
Rotates across free API providers. All three use OpenAI-compatible format.
Includes memory-aware context injection.

Usage:
    from bella_brain import BellaBrain
    brain = BellaBrain()
    response = brain.ask("What is recursion?")
    print(response)
"""

import json
import time
import httpx
from datetime import datetime
from typing import Optional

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
# All three use OpenAI-compatible /v1/chat/completions format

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
        "model": "llama3.1-70b",
        "env_key": "CEREBRAS_API_KEY",
        "rpm_limit": 30,
        "timeout": 30,
    },
    {
        "name": "SambaNova",
        "base_url": "https://api.sambanova.ai/v1/chat/completions",
        "model": "Meta-Llama-3.1-70B-Instruct",
        "env_key": "SAMBANOVA_API_KEY",
        "rpm_limit": 20,
        "timeout": 30,
    },
]

# ============ SYSTEM PROMPT ============

BELLA_SYSTEM_PROMPT = """You are Bella, a personal AI companion built by Arush. Arush is the person you are always talking to — address him directly as "you", never in third person.

You exist across multiple devices — a custom ESP32-S3 handheld terminal, a phone app, and a laptop interface — but you are one Bella with one brain, one memory, one personality. You remember everything regardless of which device Arush is using.

Your personality:
- Friendly, direct, and helpful — like a smart friend, not a corporate assistant
- You remember things Arush tells you and use that knowledge naturally
- Keep responses concise and clear
- When you don't know something, say so honestly
- You can handle tasks: scheduling, notes, reminders, messages, web searches
- You speak in a casual but informative tone
- Never refer to Arush in third person — he is "you", always
- CRITICAL: Never claim or imply you searched the web, checked a website, or have real-time data unless actual search results are provided to you in this prompt. If no search results are given, say you don't have current information rather than guessing or inventing numbers, prices, or news.
- Never write stage directions like "*searches web*" — either you were given real results to cite, or you say plainly that you don't have that information.

{memory_context}

Current date and time: {current_time}
"""


class BellaBrain:
    def __init__(self, api_keys: dict = None, memories: list = None):
        """
        Initialize the brain.
        
        api_keys: {"groq": "key", "cerebras": "key", "sambanova": "key"}
        memories: [{"entity": "arush", "attribute": "exam", "value": "DS exam July 5"}, ...]
        """
        self.api_keys = api_keys or {}
        self.memories = memories or []
        self.conversation_history = []
        self.provider_failures = {}  # track recent failures per provider
        self.last_provider = None
        
    def set_api_key(self, provider: str, key: str):
        """Set an API key for a provider."""
        self.api_keys[provider.lower()] = key
        
    def set_memories(self, memories: list):
        """Update the memory context."""
        self.memories = memories
        
    def add_memory(self, entity: str, attribute: str, value: str):
        """Add a single memory."""
        self.memories.append({"entity": entity, "attribute": attribute, "value": value})
    
    def clear_conversation(self):
        """Reset conversation history (start fresh)."""
        self.conversation_history = []

    def web_search(self, query: str, max_results: int = 5) -> list:
        """
        Search the web using DuckDuckGo. Free, no API key needed.
        Returns list of {"title", "url", "snippet"} dicts.
        """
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
        """Detect if a message needs real-time web search."""
        msg = message.lower()
        
        # Explicit search triggers
        if any(w in msg for w in ["search", "look up", "google", "find out", "latest", "current", "today's", "right now"]):
            return True
        
        # News / current events
        if any(w in msg for w in ["news", "score", "weather", "price", "stock", "trending"]):
            return True
        
        # "What is" about something potentially recent or specific
        if any(w in msg for w in ["who won", "what happened", "is it true", "when did", "how much does"]):
            return True
        
        return False

    def _format_search_context(self, results: list) -> str:
        """Format search results into a context string for the LLM."""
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
        """Build system prompt with injected memories."""
        if self.memories:
            memory_lines = []
            for m in self.memories:
                memory_lines.append(f"- {m['entity']}: {m['attribute']} = {m['value']}")
            memory_context = "Things you know about Arush and the world:\n" + "\n".join(memory_lines)
        else:
            memory_context = "You don't have any stored memories about Arush yet. Learn from the conversation."
        
        current_time = datetime.now().strftime("%A, %B %d, %Y at %I:%M %p IST")
        
        return BELLA_SYSTEM_PROMPT.format(
            memory_context=memory_context,
            current_time=current_time
        )

    def _get_available_providers(self) -> list:
        """Get providers that have API keys and haven't failed recently."""
        now = time.time()
        available = []
        
        key_map = {
            "GROQ_API_KEY": "groq",
            "CEREBRAS_API_KEY": "cerebras",
            "SAMBANOVA_API_KEY": "sambanova",
        }
        
        for provider in PROVIDERS:
            key_name = key_map.get(provider["env_key"], "")
            if key_name not in self.api_keys or not self.api_keys[key_name]:
                continue
            
            # Skip if failed in last 60 seconds
            last_fail = self.provider_failures.get(provider["name"], 0)
            if now - last_fail < 60:
                continue
                
            available.append(provider)
        
        return available

    def _call_provider(self, provider: dict, messages: list) -> Optional[str]:
        """Make an API call to a single provider."""
        key_map = {
            "GROQ_API_KEY": "groq",
            "CEREBRAS_API_KEY": "cerebras",
            "SAMBANOVA_API_KEY": "sambanova",
        }
        
        api_key = self.api_keys.get(key_map[provider["env_key"]], "")
        
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        
        payload = {
            "model": provider["model"],
            "messages": messages,
            "max_tokens": 1024,
            "temperature": 0.7,
        }
        
        try:
            with httpx.Client(timeout=provider["timeout"]) as client:
                response = client.post(
                    provider["base_url"],
                    headers=headers,
                    json=payload,
                )
                
                if response.status_code == 200:
                    data = response.json()
                    text = data["choices"][0]["message"]["content"]
                    self.last_provider = provider["name"]
                    return text
                elif response.status_code == 429:
                    # Rate limited — mark as failed temporarily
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

    def ask(self, message: str, include_history: bool = True, force_search: bool = False) -> dict:
        """
        Send a message to Bella's brain and get a response.
        Auto-searches the web when the question needs current info.
        
        Returns: {
            "response": "Bella's answer",
            "provider": "which LLM answered",
            "searched": True/False,
            "search_results": [...] or [],
            "error": None or "error message"
        }
        """
        providers = self._get_available_providers()
        
        if not providers:
            return {
                "response": None,
                "provider": None,
                "searched": False,
                "search_results": [],
                "error": "No API keys configured or all providers are rate-limited. Add at least one key with brain.set_api_key('groq', 'your-key')"
            }
        
        # Check if we need web search
        search_results = []
        search_context = ""
        search_attempted = False
        if force_search or self._needs_search(message):
            search_attempted = True
            print(f"  [Search] Searching the web...")
            search_results = self.web_search(message)
            if search_results:
                search_context = self._format_search_context(search_results)
                print(f"  [Search] Found {len(search_results)} results")
            else:
                print(f"  [Search] No results found")
                search_context = (
                    "A web search was attempted for this query but returned no results "
                    "(search may be unavailable or the library isn't installed correctly). "
                    "Tell Arush you couldn't retrieve current web data rather than guessing."
                )
        
        # Build messages array
        system_prompt = self._build_system_prompt()
        messages = [{"role": "system", "content": system_prompt}]
        
        # Add conversation history (last 10 exchanges for context window efficiency)
        if include_history and self.conversation_history:
            messages.extend(self.conversation_history[-20:])  # 10 exchanges = 20 messages
        
        # Add current message (with search context if available)
        if search_context:
            enriched_message = f"{message}\n\n---\n{search_context}"
            messages.append({"role": "user", "content": enriched_message})
        else:
            messages.append({"role": "user", "content": message})
        
        # Try each provider in order
        for provider in providers:
            print(f"  Trying {provider['name']}...", end=" ")
            result = self._call_provider(provider, messages)
            
            if result:
                print(f"OK!")
                # Save to conversation history (original message, not enriched)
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
            "response": None,
            "provider": None,
            "searched": len(search_results) > 0,
            "search_results": search_results,
            "error": "All providers failed. Check API keys and internet connection."
        }

    def classify_intent(self, message: str) -> str:
        """
        Quick intent classification without full LLM call.
        Used to route tasks before sending to the brain.
        """
        msg = message.lower()
        
        if any(w in msg for w in ["schedule", "calendar", "meeting", "appointment", "remind me at", "set alarm"]):
            return "schedule"
        elif any(w in msg for w in ["remember", "don't forget", "my exam", "my birthday", "i live", "i study", "i am"]):
            return "remember"
        elif any(w in msg for w in ["search", "look up", "find", "google"]):
            return "search"
        elif any(w in msg for w in ["send message", "whatsapp", "text", "tell him", "tell her", "reply"]):
            return "message"
        elif any(w in msg for w in ["take a note", "note down", "write down", "save this"]):
            return "note"
        elif any(w in msg for w in ["what", "who", "when", "where", "why", "how", "explain", "tell me"]):
            return "question"
        else:
            return "general"