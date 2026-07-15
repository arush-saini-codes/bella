"""
Bella Chat — Server Client
=============================
Talks to the REAL server brain via /chat/ endpoint — full memory,
conversation history, and task processing, all live on the Ubuntu server.

This is a temporary terminal interface until the laptop app (Phase 10)
and phone app (Phase 9) are built.

Usage:
    pip install requests
    python bella_chat.py
"""

import requests
import sys

# Update this if you're not on the same WiFi as the server.
# Local IP works when on home network; swap to the Funnel URL otherwise.
SERVER_URL_LOCAL = "http://YOUR_LOCAL_IP:8000"
SERVER_URL_FUNNEL = "https://arush-saini-vivobook-asuslaptop-x515ja-x515ja.tailcec657.ts.net"

DEVICE_ID = "laptop-chat"


def pick_server() -> str:
    """Try local first, fall back to Funnel."""
    try:
        r = requests.get(f"{SERVER_URL_LOCAL}/", timeout=3)
        if r.status_code == 200:
            print(f"  Connected to server (local): {SERVER_URL_LOCAL}")
            return SERVER_URL_LOCAL
    except requests.exceptions.RequestException:
        pass

    try:
        r = requests.get(f"{SERVER_URL_FUNNEL}/", timeout=5)
        if r.status_code == 200:
            print(f"  Connected to server (funnel): {SERVER_URL_FUNNEL}")
            return SERVER_URL_FUNNEL
    except requests.exceptions.RequestException:
        pass

    print("  Could not reach the server on local IP or Funnel.")
    print("  Check that bella-server is running and you have network access.")
    sys.exit(1)


def main():
    print("=" * 50)
    print("  BELLA CHAT — Live Server Client")
    print("=" * 50)
    print()

    base_url = pick_server()

    print()
    print("  Type your message and press Enter.")
    print("  Commands:")
    print("    /history  — Show recent conversation history")
    print("    /clear    — Clear conversation history (this device only)")
    print("    /search   — Force a web search for your next message")
    print("    /quit     — Exit")
    print()
    print("-" * 50)

    force_search_next = False

    while True:
        try:
            user_input = input("\n  You: ").strip()
        except (KeyboardInterrupt, EOFError):
            print("\n\n  Bye!")
            break

        if not user_input:
            continue

        if user_input.startswith("/"):
            cmd = user_input.lower()

            if cmd in ("/quit", "/exit"):
                print("  Bye!")
                break

            elif cmd == "/clear":
                try:
                    r = requests.delete(f"{base_url}/chat/history", params={"device_id": DEVICE_ID}, timeout=5)
                    print(f"  History cleared: {r.json()}")
                except requests.exceptions.RequestException as e:
                    print(f"  Error: {e}")
                continue

            elif cmd == "/history":
                try:
                    r = requests.get(f"{base_url}/chat/history", params={"device_id": DEVICE_ID, "limit": 20}, timeout=5)
                    data = r.json()
                    print(f"\n  Last {data['count']} messages:")
                    for msg in data["history"]:
                        role = "You" if msg["role"] == "user" else "Bella"
                        print(f"    [{role}] {msg['content'][:100]}")
                except requests.exceptions.RequestException as e:
                    print(f"  Error: {e}")
                continue

            elif cmd == "/search":
                force_search_next = True
                print("  Next message will force a web search.")
                continue

            else:
                print(f"  Unknown command: {cmd}")
                continue

        # Send the message to the real server brain
        try:
            r = requests.post(
                f"{base_url}/chat/",
                json={
                    "message": user_input,
                    "device_id": DEVICE_ID,
                    "force_search": force_search_next
                },
                timeout=30
            )
            force_search_next = False  # reset after use

            data = r.json()

            if data.get("error"):
                print(f"\n  Error: {data['error']}")
            else:
                tag = f" [{data['provider']}]"
                if data.get("searched"):
                    tag += f" [searched: {len(data.get('search_results', []))} results]"
                print(f"\n  Bella{tag}: {data['response']}")

        except requests.exceptions.RequestException as e:
            print(f"\n  Connection error: {e}")


if __name__ == "__main__":
    main()
