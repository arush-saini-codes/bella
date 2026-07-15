# Bella Progress — Session Log
**Date:** 2026-05-30

---

## What Was Done

### 1. UI-TARS Quantization (Speed Fix)
**Problem:** UI-TARS inference taking 30–90 seconds on RTX 4060.

**Root cause:** Unspecified quantization (likely Q8_0 ~8GB VRAM, leaving no room for KV cache) + full-resolution screenshots sent as vision input.

**Fixes:**
- `scripts/uitars_modelfile` — Ollama Modelfile specifying:
  - `Q4_K_M` quantization (~4.7GB VRAM, ~2x faster than Q8_0)
  - `num_gpu 99` — all layers on GPU, zero CPU offloading
  - `num_ctx 2048` — smaller context = faster generation
  - `num_batch 512` — faster prompt processing
  - `keep_alive -1` — model stays in VRAM permanently
- `scripts/setup_uitars.ps1` — one-click setup script (run once)
- `core/vision.py` changes:
  - Model changed to `bella-vision` (our optimized model)
  - Screenshot resized to max 960x540 before sending (~4x fewer pixels = fewer vision tokens)
  - JPEG quality reduced from 85 → 65 (smaller payload)
  - Auto-fallback: if `bella-vision` not found, uses any available UI-TARS variant
  - TTS feedback on timeout: *"Vision is taking too long. Trying an alternative approach."*
  - `MAX_VISION_RETRIES` reduced from 3 → 2 (fail faster)

**Expected result:** 8–20 second inference instead of 30–90 seconds.

**Action required:** Run `.\scripts\setup_uitars.ps1` once to build the optimized model.

---

### 2. WhatsApp BUG-01 — Contact Not Found → Silent Failure
**Problem:** When contact not found in WhatsApp search, script silently continues and sends message to wrong place.

**Fix in `skills/whatsapp.py`:**
- Added `_is_chat_open()` — takes a screenshot after pressing Enter to open contact, samples pixel brightness at the message input region (~75% width, ~92% height). Light = chat open, dark = still in search/no-chat state.
- If chat not detected: speaks *"I couldn't find [contact] in WhatsApp. Please check the contact name and try again."*, presses Escape, returns `False`.
- `send_whatsapp_message()` now returns `bool` instead of `None`.

---

### 3. WhatsApp BUG-06 — STT Run-Together Contact Names
**Problem:** Whisper produces "JatinBahia" instead of "Jatin Bhai", breaking contact lookup.

**Fix:**
- `_normalize_contact_name()` in `skills/whatsapp.py` — splits camelCase with regex before passing to WhatsApp search.
- `core/normalizer.py` (new file) — global STT cleaner applied to ALL commands in `bella.py` before brain planning:
  - camelCase splitting
  - 3+ repeated character collapse
  - leading punctuation stripping
  - multiple space collapse

---

## Files Changed
| File | Change |
|------|--------|
| `scripts/uitars_modelfile` | NEW — Ollama Modelfile for Q4_K_M optimized UI-TARS |
| `scripts/setup_uitars.ps1` | NEW — one-click model setup script |
| `core/vision.py` | Smaller screenshots, new model name, timeout TTS, fallback detection |
| `core/normalizer.py` | NEW — post-Whisper STT text cleaner |
| `skills/whatsapp.py` | Contact normalizer + chat open verification + TTS failure feedback |
| `bella.py` | Normalizer wired into main command pipeline |

---

## Next Up (from Bug Backlog)
- BUG-02: Vision timeout crash recovery (partial — TTS added, full fallback to Layer 2 skill router pending)
- BUG-03: Gmail Tesseract hardcoded path
- BUG-04: PortAudio crash on unconfigured audio input
- BUG-05: Brain JSON parse failures (retry logic)
