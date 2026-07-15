<h1 align="center">Bella</h1>

<p align="center">
  <b>A fully self-hosted, multi-platform personal AI agent — running on commodity hardware with zero paid API subscriptions.</b>
</p>

<p align="center">
  <img alt="Python" src="https://img.shields.io/badge/Python-FastAPI-3776AB">
  <img alt="Flutter" src="https://img.shields.io/badge/Flutter-Dart-02569B">
  <img alt="ESP32-S3" src="https://img.shields.io/badge/ESP32--S3-C%2B%2B%20%2F%20FreeRTOS-E7352C">
  <img alt="License" src="https://img.shields.io/badge/License-MIT-green">
</p>

---

Bella is a "pocket Jarvis" that spans **four hardware platforms** — a phone app, a desktop app, a custom-built handheld device, and a home server — unified into a single ecosystem. Every user utterance is classified by an LLM-based intent router that decides how to handle it (chat, memory, task, tool call) with **no hard-coded keyword matching**. The entire stack runs on an old laptop over a private mesh VPN, with **no cloud VM, no port forwarding, and no monthly bills**.

Built solo as a second-year engineering student. In daily use.

## Highlights

- **Four platforms, one system** — Android (Flutter), Windows desktop (Python/pywebview), a custom **ESP32-S3 handheld with its own PCB, TFT display, microphone and SD card**, and a FastAPI server, all talking to each other.
- **LLM intent routing with three-way memory classification** — utterances are routed into permanent memory, time-bound tasks, or conversational replies, avoiding the classic failure where "remind me at 5pm" gets stored as a permanent fact.
- **Zero-cost inference** — round-robins across free-tier LLM providers with automatic failover; local Whisper (CPU) for speech-to-text; free neural TTS. No paid API keys anywhere.
- **Resilient distributed design** — SD-backed upload queues, circuit breakers, and automatic direct-IP → HTTPS-funnel fallback networking.
- **~26,400 lines** across 119 source files; **3,200+ files** managed by the built-in self-hosted drive.

## Architecture

```mermaid
graph TD
    subgraph Clients
        P[Phone App<br/>Flutter / Dart]
        D[Desktop App<br/>Python / pywebview]
        H[Handheld<br/>ESP32-S3 · C++/FreeRTOS]
    end

    subgraph Network
        TS[Tailscale Mesh VPN<br/>direct IP + HTTPS funnel fallback]
    end

    subgraph Server[Home Server · Ubuntu 24 · FastAPI]
        R[LLM Intent Router]
        DB[(SQLite<br/>memories · tasks · alarms · drive)]
        W[faster-whisper STT]
        T[edge-tts]
        L[LLM provider rotation<br/>free tiers, auto-failover]
        WA[WhatsApp bridge · Node.js]
    end

    P --> TS
    D --> TS
    H --> TS
    TS --> R
    R --> DB
    R --> W
    R --> T
    R --> L
    R --> WA
    R -->|Gmail / Calendar APIs| G[Google OAuth 2.0]
```

Every client attempts a direct LAN-latency connection first and transparently falls back to a public HTTPS URL when unreachable — no exposed ports on the home network.

## The four interfaces

| Interface | Platform | Stack | Deployment |
|---|---|---|---|
| **Phone** | Android | Flutter / Dart | One-command build → upload → version bump → push; phone polls and **self-installs** (no Play Store) |
| **Desktop** | Windows | Python / pywebview + HTML/JS | PyInstaller build |
| **Handheld** | Custom ESP32-S3 PCB | C++ / Arduino + FreeRTOS | USB flash; fetches config from server on boot with SD-card offline caching |
| **Server** | Ubuntu 24 laptop | Python / FastAPI | `git push` → webhook → auto-pull + systemd restart |

## Features

- **Lecture capture → notes & summaries** — record on phone or handheld, server-side Whisper transcription, LLM-structured notes (key points, summary, action items).
- **Calendar & email** — natural-language Google Calendar and Gmail via OAuth 2.0 across multiple accounts; LLM extracts structured parameters from plain speech.
- **Self-hosted drive with Smart Clear** — camera-roll backup with **hash-based deduplication** and a **two-phase safe-delete** (server verifies backups by hash before any local file is cleared), 5-worker concurrent upload pool with a circuit breaker.
- **Smart alarm** — dismissal requires solving a difficulty-scaled math problem; alarms are stored server-side (sync across devices) but fired by the native scheduler (reliable offline).
- **Voice mode** — end-to-end speech in, speech out.
- **WhatsApp relay** — message bridge via an unofficial Web-protocol connector.

## Embedded system (ESP32-S3 handheld)

A physical device, not a breadboard prototype:

- **MCU** ESP32-S3-WROOM-2 (dual-core LX7, Octal PSRAM) · **Display** ILI9341 2.4" TFT (SPI) · **Mic** INMP441 I2S MEMS · **Storage** MicroSD (SPI) · **Battery** ADC monitoring via voltage divider with multi-sample averaging.
- **I2S audio pipeline** records raw PCM to SD, then builds a correctly-formatted upload file post-capture (working around ESP32 `O_APPEND` behavior), with a persistent SD-backed FreeRTOS upload queue for resilience.
- **Dual-core task split** — UI on Core 1, network + audio upload on Core 0, single network task to respect the non-thread-safe TLS layer.
- Debugged real hardware constraints along the way (e.g. GPIO 33–37 unusable due to PSRAM bonding, remapped I2S pins after PCB rework).

## Tech stack

**Server** FastAPI · Uvicorn · faster-whisper · edge-tts · google-api-python-client · httpx · SQLite
**Phone** Flutter · alarm · speech_to_text · just_audio · photo_manager · work_manager · dio
**Handheld** Arduino + FreeRTOS · TFT_eSPI · TJpg_Decoder · I2S driver · SD/FS
**Bridge** Node.js · Baileys
**Networking** Tailscale (WireGuard) · HTTP/HTTPS · OAuth 2.0 · I2S · SPI

## Self-hosting

Bella is built around a specific home setup and is shared as a **reference architecture / portfolio project** rather than a turnkey install. Secrets are supplied via a local `.env` (never committed). To adapt it you will need your own free-tier LLM API keys, a Google Cloud OAuth client, and a Tailscale network. See component subdirectories for per-module notes.

## Repository structure

```
bella/
├── server-backup/   FastAPI backend — routers for chat, notes, tasks,
│                     alarms, drive, gmail, calendar, devices (15+ modules)
├── bella_phone/     Flutter Android app
├── bella-desktop/   Python + webview desktop client
├── bella_brain/     LLM provider rotation & intent layer
├── core/            shared utilities (audio, DB, STT/TTS, vision)
├── skills/          external integrations (YouTube, WhatsApp, browser)
└── firmware/        ESP32-S3 handheld (C++ / Arduino)
```

## Roadmap

- BLE phone ↔ handheld offline relay
- Test suite + CI
- Publishing the intent-routing + memory-classification design as a short technical writeup

## Author

**Arush Saini** — B.E. Robotics & Artificial Intelligence, Thapar Institute of Engineering and Technology.

## License

MIT — see [`LICENSE`](./LICENSE).
