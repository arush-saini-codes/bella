"""
Bella Brain — Interactive Test
================================
Run this on your Windows laptop to test the brain locally.

Usage:
    pip install httpx
    python test_brain.py

First run will ask you to paste your API keys.
Keys are saved to bella_keys.json so you only enter them once.
"""

import json
import os
import sys
from bella_brain import BellaBrain

KEYS_FILE = "bella_keys.json"

def load_or_setup_keys() -> dict:
    """Load saved API keys or prompt user to enter them."""
    keys = {}
    
    # Load existing keys
    if os.path.exists(KEYS_FILE):
        with open(KEYS_FILE, "r") as f:
            keys = json.load(f)
    
    print("=" * 50)
    print("  BELLA BRAIN — API Key Setup")
    print("=" * 50)
    print()
    
    providers = [
        ("groq", "Groq", "https://console.groq.com/keys"),
        ("cerebras", "Cerebras", "https://cloud.cerebras.ai/"),
        ("sambanova", "SambaNova", "https://cloud.sambanova.ai/"),
    ]
    
    for key_name, display_name, url in providers:
        current = keys.get(key_name, "")
        if current:
            masked = current[:8] + "..." + current[-4:]
            print(f"  {display_name}: {masked} (saved)")
        else:
            print(f"  {display_name}: Not set")
            print(f"    Get your free key at: {url}")
    
    print()
    
    # Check if we need any keys
    if not any(keys.get(p[0]) for p in providers):
        print("  You need at least ONE API key to start.")
        print("  Groq is recommended — fastest to set up.")
        print()
    
    # Ask if user wants to add/update keys
    while True:
        choice = input("  Add/update a key? (groq/cerebras/sambanova/done): ").strip().lower()
        
        if choice == "done" or choice == "":
            break
        
        if choice in ["groq", "cerebras", "sambanova"]:
            key = input(f"  Paste your {choice} API key: ").strip()
            if key:
                keys[choice] = key
                print(f"  Saved!")
            else:
                print(f"  Skipped.")
        else:
            print(f"  Unknown provider. Choose: groq, cerebras, or sambanova")
    
    # Save keys
    with open(KEYS_FILE, "w") as f:
        json.dump(keys, f, indent=2)
    
    print()
    return keys


def main():
    # Setup keys
    keys = load_or_setup_keys()
    
    if not any(keys.values()):
        print("No API keys configured. Can't start the brain.")
        print("Run again and add at least one key.")
        sys.exit(1)
    
    # Initialize brain
    brain = BellaBrain(api_keys=keys)
    
    # Add some test memories
    brain.add_memory("arush", "project", "Building Bella — a handheld AI companion on ESP32-S3")
    brain.add_memory("arush", "server", "Ubuntu i5 laptop running FastAPI on port 8000")
    brain.add_memory("arush", "college_status", "Currently a student")
    
    print("=" * 50)
    print("  BELLA BRAIN — Interactive Chat")
    print("=" * 50)
    print()
    print("  Type your message and press Enter.")
    print("  Commands:")
    print("    /clear    — Reset conversation history")
    print("    /memory   — Show current memories")
    print("    /add      — Add a memory (entity|attribute|value)")
    print("    /search   — Force web search (e.g. /search latest ESP32-S3 news)")
    print("    /provider — Show which provider answered last")
    print("    /quit     — Exit")
    print()
    print("-" * 50)
    
    while True:
        try:
            user_input = input("\n  You: ").strip()
        except (KeyboardInterrupt, EOFError):
            print("\n\n  Bye!")
            break
        
        if not user_input:
            continue
        
        # Handle commands
        if user_input.startswith("/"):
            cmd = user_input.lower()
            
            if cmd == "/quit" or cmd == "/exit":
                print("  Bye!")
                break
            
            elif cmd == "/clear":
                brain.clear_conversation()
                print("  Conversation history cleared.")
                continue
            
            elif cmd == "/memory":
                if brain.memories:
                    print("\n  Current memories:")
                    for m in brain.memories:
                        print(f"    {m['entity']}.{m['attribute']} = {m['value']}")
                else:
                    print("  No memories stored.")
                continue
            
            elif cmd.startswith("/add"):
                parts = user_input[4:].strip()
                if "|" in parts:
                    segments = [s.strip() for s in parts.split("|")]
                    if len(segments) == 3:
                        brain.add_memory(segments[0], segments[1], segments[2])
                        print(f"  Added: {segments[0]}.{segments[1]} = {segments[2]}")
                    else:
                        print("  Format: /add entity|attribute|value")
                else:
                    print("  Format: /add entity|attribute|value")
                    print("  Example: /add arush|exam_date|DS exam July 5")
                continue
            
            elif cmd == "/provider":
                if brain.last_provider:
                    print(f"  Last response from: {brain.last_provider}")
                else:
                    print("  No responses yet.")
                continue
            
            elif cmd.startswith("/search"):
                query = user_input[7:].strip()
                if not query:
                    print("  Usage: /search your query here")
                    continue
                # Force search and ask
                intent = brain.classify_intent(query)
                print(f"  [intent: {intent}]")
                result = brain.ask(query, force_search=True)
                if result["error"]:
                    print(f"\n  Error: {result['error']}")
                else:
                    if result["searched"]:
                        print(f"  [web search: {len(result['search_results'])} results found]")
                    print(f"\n  Bella ({result['provider']}): {result['response']}")
                continue
            
            else:
                print(f"  Unknown command: {cmd}")
                continue
        
        # Classify intent (just for display)
        intent = brain.classify_intent(user_input)
        print(f"  [intent: {intent}]")
        
        # Get response from brain
        result = brain.ask(user_input)
        
        if result["error"]:
            print(f"\n  Error: {result['error']}")
        else:
            if result["searched"]:
                print(f"  [web search: {len(result['search_results'])} results found]")
            print(f"\n  Bella ({result['provider']}): {result['response']}")


if __name__ == "__main__":
    main()
