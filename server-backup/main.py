"""
Bella Server — Main Application
================================
Version: 1.1.0 (Step 1 — Foundation Upgrade)

Endpoints:
  GET  /                          — Health check (backward-compatible)
  POST /heartbeat                 — Device heartbeat (backward-compatible)  
  GET  /heartbeat                 — All device statuses (backward-compatible)
  POST /command                   — Command echo (placeholder)
  POST /audio                    — Audio upload
  GET  /devices/                  — List all devices
  GET  /devices/{id}              — Device detail
  GET  /devices/{id}/heartbeats   — Heartbeat history
  GET  /devices/{id}/stats        — Device statistics
  GET  /server/stats              — Server health dashboard
  GET  /server/logs               — Server event logs
  GET  /docs                      — Swagger UI (auto-generated)
"""

import sys
import os

# Add project root to path so routers can import database
sys.path.insert(0, os.path.dirname(__file__))

from fastapi import FastAPI
from database import init_db, log_event
from routers import heartbeat, devices, command, audio, server_stats, notes, tasks, memories, chat, files, updates, gmail, gcalendar, live, deploy, drive, alarms, handheld

app = FastAPI(
    title="Bella Server",
    description="Backend for the Bella AI Companion Handheld",
    version="1.3.0"
)

# Initialize database on startup
@app.on_event("startup")
def startup():
    init_db()
    log_event("info", "server", "Bella Server v1.3.0 started")

# Root health check — unchanged from Phase 1
@app.get("/")
def root():
    return {"status": "Bella server is running", "version": "1.3.0"}

# Mount routers
app.include_router(heartbeat.router)
app.include_router(devices.router)
app.include_router(command.router)
app.include_router(audio.router)
app.include_router(server_stats.router)
app.include_router(notes.router)
app.include_router(tasks.router)
app.include_router(memories.router)
app.include_router(chat.router)
app.include_router(files.router)
app.include_router(drive.router)
app.include_router(updates.router)
app.include_router(gmail.router)
app.include_router(gcalendar.router)
app.include_router(live.router)
app.include_router(deploy.router)
app.include_router(alarms.router)
app.include_router(handheld.router)
