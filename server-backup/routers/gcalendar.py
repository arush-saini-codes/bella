"""
Google Calendar Router — read, create, and manage calendar events.
=================================================================
Phase A-3: read events, create events, conflict detection, daily briefing.

Endpoints:
  GET  /calendar/today     — today's events
  GET  /calendar/upcoming  — next N days of events
  POST /calendar/create    — create a new event
  GET  /calendar/briefing  — LLM-generated daily briefing
  DELETE /calendar/{event_id} — delete an event
"""
import json
import re
from datetime import datetime, timedelta

from fastapi import APIRouter, Query
from pydantic import BaseModel
from typing import Optional

from database import get_db, log_event
from google_auth import get_calendar_service, account_email
from bella_brain import BellaBrain

router = APIRouter(prefix="/calendar", tags=["calendar"])

_brain = BellaBrain()

IST_OFFSET = "+05:30"


def _now_ist():
    """Current time as ISO string with IST offset."""
    return datetime.now().strftime("%Y-%m-%dT%H:%M:%S") + IST_OFFSET


def _today_start():
    today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    return today.strftime("%Y-%m-%dT%H:%M:%S") + IST_OFFSET


def _today_end():
    today = datetime.now().replace(hour=23, minute=59, second=59, microsecond=0)
    return today.strftime("%Y-%m-%dT%H:%M:%S") + IST_OFFSET


def _days_from_now(days: int):
    future = datetime.now() + timedelta(days=days)
    return future.replace(hour=23, minute=59, second=59).strftime("%Y-%m-%dT%H:%M:%S") + IST_OFFSET


def _parse_event(event: dict) -> dict:
    """Flatten a Google Calendar event into a clean dict."""
    start = event.get("start", {})
    end = event.get("end", {})
    return {
        "event_id": event.get("id", ""),
        "summary": event.get("summary", "(no title)"),
        "description": event.get("description", ""),
        "location": event.get("location", ""),
        "start": start.get("dateTime", start.get("date", "")),
        "end": end.get("dateTime", end.get("date", "")),
        "all_day": "date" in start and "dateTime" not in start,
        "status": event.get("status", ""),
        "html_link": event.get("htmlLink", ""),
    }


@router.get("/today")
def today_events(account: str = "personal"):
    """All events for today."""
    service = get_calendar_service(account)
    if not service:
        return {"error": f"Could not connect to Calendar for '{account}'", "events": []}

    try:
        result = service.events().list(
            calendarId="primary",
            timeMin=_today_start(),
            timeMax=_today_end(),
            singleEvents=True,
            orderBy="startTime",
        ).execute()
    except Exception as e:
        log_event("error", "calendar", f"Calendar list failed: {e}")
        return {"error": str(e), "events": []}

    events = [_parse_event(e) for e in result.get("items", [])]
    return {
        "date": datetime.now().strftime("%Y-%m-%d"),
        "account": account,
        "events": events,
        "count": len(events),
    }


@router.get("/upcoming")
def upcoming_events(account: str = "personal", days: int = Query(default=7, le=30)):
    """Events for the next N days."""
    service = get_calendar_service(account)
    if not service:
        return {"error": f"Could not connect to Calendar for '{account}'", "events": []}

    try:
        result = service.events().list(
            calendarId="primary",
            timeMin=_now_ist(),
            timeMax=_days_from_now(days),
            singleEvents=True,
            orderBy="startTime",
            maxResults=50,
        ).execute()
    except Exception as e:
        log_event("error", "calendar", f"Calendar upcoming failed: {e}")
        return {"error": str(e), "events": []}

    events = [_parse_event(e) for e in result.get("items", [])]
    return {
        "account": account,
        "days": days,
        "events": events,
        "count": len(events),
    }


class EventCreate(BaseModel):
    summary: str
    start_time: str          # ISO format: "2026-07-01T14:00:00"
    end_time: Optional[str] = None  # defaults to start + 1 hour
    description: Optional[str] = ""
    location: Optional[str] = ""
    all_day: Optional[bool] = False
    account: Optional[str] = "personal"


@router.post("/create")
def create_event(req: EventCreate):
    """Create a calendar event. Checks for conflicts first."""
    service = get_calendar_service(req.account)
    if not service:
        return {"error": f"Could not connect to Calendar for '{req.account}'"}

    # Default end time: start + 1 hour
    if not req.end_time and not req.all_day:
        try:
            start_dt = datetime.fromisoformat(req.start_time)
            end_dt = start_dt + timedelta(hours=1)
            end_time = end_dt.strftime("%Y-%m-%dT%H:%M:%S")
        except Exception:
            end_time = req.start_time
    else:
        end_time = req.end_time or req.start_time

    # Build event body
    if req.all_day:
        # All-day events use 'date' not 'dateTime'
        start_date = req.start_time[:10]  # "2026-07-01"
        end_date = end_time[:10] if end_time else start_date
        event_body = {
            "summary": req.summary,
            "description": req.description,
            "location": req.location,
            "start": {"date": start_date},
            "end": {"date": end_date},
        }
        conflict_min = start_date + "T00:00:00" + IST_OFFSET
        conflict_max = start_date + "T23:59:59" + IST_OFFSET
    else:
        event_body = {
            "summary": req.summary,
            "description": req.description,
            "location": req.location,
            "start": {"dateTime": req.start_time + IST_OFFSET, "timeZone": "Asia/Kolkata"},
            "end": {"dateTime": end_time + IST_OFFSET, "timeZone": "Asia/Kolkata"},
        }
        conflict_min = req.start_time + IST_OFFSET
        conflict_max = end_time + IST_OFFSET

    # Check for conflicts
    try:
        existing = service.events().list(
            calendarId="primary",
            timeMin=conflict_min,
            timeMax=conflict_max,
            singleEvents=True,
        ).execute()
        conflicts = [_parse_event(e) for e in existing.get("items", [])]
    except Exception:
        conflicts = []

    # Create the event
    try:
        created = service.events().insert(calendarId="primary", body=event_body).execute()
    except Exception as e:
        log_event("error", "calendar", f"Event creation failed: {e}")
        return {"error": f"Failed to create event: {e}"}

    log_event("info", "calendar", f"Created event: {req.summary} at {req.start_time}")

    result = _parse_event(created)
    result["conflicts"] = conflicts
    result["has_conflicts"] = len(conflicts) > 0
    return result


def update_event(event_id: str, account: str = "personal", summary: Optional[str] = None) -> dict:
    """Update an existing calendar event's summary."""
    service = get_calendar_service(account)
    if not service:
        return {"error": f"Could not connect to Calendar for '{account}'"}
    
    try:
        body = {}
        if summary is not None:
            body["summary"] = summary
            
        updated = service.events().patch(calendarId="primary", eventId=event_id, body=body).execute()
        log_event("info", "calendar", f"Updated event: {event_id}")
        
        result = _parse_event(updated)
        result["success"] = True
        return result
    except Exception as e:
        log_event("error", "calendar", f"Event update failed: {e}")
        return {"error": f"Failed to update event: {e}"}


@router.delete("/{event_id}")
def delete_event(event_id: str, account: str = "personal"):
    """Delete a calendar event by its Google event ID."""
    service = get_calendar_service(account)
    if not service:
        return {"error": f"Could not connect to Calendar for '{account}'"}

    try:
        service.events().delete(calendarId="primary", eventId=event_id).execute()
    except Exception as e:
        log_event("error", "calendar", f"Event deletion failed: {e}")
        return {"error": f"Failed to delete event: {e}"}

    log_event("info", "calendar", f"Deleted event: {event_id}")
    return {"deleted": True, "event_id": event_id}


@router.get("/briefing")
def daily_briefing(account: str = "personal"):
    """LLM-generated conversational summary of today's schedule."""
    service = get_calendar_service(account)
    if not service:
        return {"error": f"Could not connect to Calendar for '{account}'", "briefing": ""}

    try:
        result = service.events().list(
            calendarId="primary",
            timeMin=_today_start(),
            timeMax=_today_end(),
            singleEvents=True,
            orderBy="startTime",
        ).execute()
    except Exception as e:
        return {"error": str(e), "briefing": ""}

    events = result.get("items", [])

    if not events:
        return {
            "briefing": "Nothing on the calendar today — you're free!",
            "count": 0,
            "date": datetime.now().strftime("%Y-%m-%d"),
        }

    lines = []
    for e in events:
        start = e.get("start", {})
        time_str = start.get("dateTime", start.get("date", ""))
        summary = e.get("summary", "(no title)")
        location = e.get("location", "")
        loc_part = f" at {location}" if location else ""
        lines.append(f"- {time_str}: {summary}{loc_part}")
    schedule = "\n".join(lines)

    prompt = f"""Here is Arush's schedule for today ({datetime.now().strftime('%A, %B %d')}):

{schedule}

Give him a quick, friendly spoken briefing of his day. Keep it to 2-4 sentences,
conversational, mention the most important things first. No bullet points."""

    brain_result = _brain.ask(prompt, include_history=False)
    briefing = brain_result["response"] if not brain_result["error"] else "Couldn't generate a briefing right now."

    return {
        "briefing": briefing,
        "count": len(events),
        "date": datetime.now().strftime("%Y-%m-%d"),
    }
