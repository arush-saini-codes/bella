"""
Scratch: Full interaction simulation — mimics what JS does on pywebview's UI thread
from app load through to clicking "Start Live Session".
This is the exact same blocking sequence that would freeze the WinForms message pump.
"""
import time
import sys
sys.path.insert(0, '.')
from api_client import BellaAPI

api = BellaAPI()
print("=" * 60)
print("Simulating JS initApp() sequence on 'UI thread'")
print("=" * 60)

# --- initApp() steps ---
print("\n[initApp #1] is_connected() ...")
t = time.time(); result = api.connect(); elapsed = time.time() - t
print(f"  connect() => {result}, base={api.base_url} ({elapsed:.3f}s)")

print("\n[initApp #2] get_config() ...")
t = time.time()
from config import load_config; cfg = load_config()
elapsed = time.time() - t
print(f"  load_config() => ok ({elapsed:.3f}s)")

print("\n[initApp #3] get_history(50) ...")
t = time.time(); result = api.get_history(50); elapsed = time.time() - t
print(f"  get_history() => {list(result.keys())} ({elapsed:.3f}s)")

print("\n--- App is now 'loaded'. Simulating user clicks... ---\n")

# --- User sends chat message ---
print("[CLICK] sendChatMessage('hello')")
t = time.time(); result = api.chat("hello"); elapsed = time.time() - t
print(f"  chat() => {elapsed:.3f}s | keys={list(result.keys())}")
if elapsed > 3:
    print(f"  *** SLOW: {elapsed:.1f}s would feel sluggish but not freeze ***")

time.sleep(1)

# --- User clicks Bella Live -> Start Live Session ---
print("\n[CLICK] toggleBellaLive() -> openBellaLive() [pure DOM, no bridge]")
print("[CLICK] toggleLiveSessionState() -> startLiveSession()")
print(f"  => calling live_start('desktop_live') at {time.strftime('%H:%M:%S')}")
print(f"  timeout={api.timeout}s — waiting...")
t = time.time()
result = api.live_start('desktop_live')
elapsed = time.time() - t
print(f"\n  live_start() returned after {elapsed:.3f}s at {time.strftime('%H:%M:%S')}")
print(f"  Result: {result}")

if elapsed > 5:
    print(f"\n  *** CONFIRMED HANG: {elapsed:.1f}s blocked on UI thread ***")
    print(f"  *** Window would show 'Not Responding' for this entire duration ***")
    if 'error' in result:
        print(f"  *** After thaw: JS would show error: {result['error']} ***")
    else:
        print(f"  *** After thaw: session_id={result.get('session_id')} — session started despite freeze ***")
elif 'error' in result:
    print(f"\n  ERROR (fast): {result['error']}")
    print(f"  *** Error path, not timeout — different failure mode ***")
else:
    session_id = result.get('session_id', 'NONE')
    print(f"\n  Fast success. session_id={session_id}")
    print(f"  [Next] JS would call live_talk(text, '{session_id}') on speech recognized")

print("\n" + "=" * 60)
print("Simulation complete.")
