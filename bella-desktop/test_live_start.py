"""
Scratch diagnostic: calls api_client.live_start() directly and times it.
Identical to what happens when JS calls window.pywebview.api.live_start('desktop_live').
Run with: python test_live_start.py
"""
import time
import sys
sys.path.insert(0, '.')
from api_client import BellaAPI

print("=== Bella Live Start — Direct API Test ===")
api = BellaAPI()

print(f"Local URL:  {api.local_url}")
print(f"Funnel URL: {api.funnel_url}")
print(f"Device ID:  {api.device_id}")
print()

# Step 1: connect (same as bridge.connect() in main.py)
print("[1] Connecting to server...")
t0 = time.time()
connected = api.connect()
t1 = time.time()
print(f"    connect() => {connected}, base_url={api.base_url} ({t1-t0:.2f}s)")
print()

# Step 2: call live_start — this is the suspect call
print("[2] Calling live_start('desktop_live') ...")
print("    (timeout=45s — waiting...)")
t2 = time.time()
result = api.live_start('desktop_live')
t3 = time.time()
elapsed = t3 - t2
print(f"    live_start() returned after {elapsed:.2f}s")
print(f"    Result: {result}")
print()

if elapsed > 5:
    print(f"*** SLOW RESPONSE: {elapsed:.1f}s — this WOULD freeze the pywebview UI thread ***")
elif 'error' in result:
    print(f"*** ERROR RESPONSE: {result['error']} ***")
else:
    print("=== Response was fast — live_start is working correctly ===")
