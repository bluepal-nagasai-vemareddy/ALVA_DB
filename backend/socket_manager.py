# socket_manager.py
"""
socket_manager.py — WebSocket connection registry + broadcast hub

TWO connection pools:
  1. patient connections  (/ws/{session_id})   — existing voice assistant sessions
  2. dashboard connections (/ws/dashboard)      — doctor & analytics dashboards

Dashboard broadcast:
  Call  broadcast_event(event_type, payload)  from ANY route/handler
  whenever backend state changes.  All connected dashboards receive the
  message instantly — no polling required.

Event-type catalogue (add freely):
  "appointment_created"   — new appointment saved to DB
  "appointment_updated"   — status / datetime changed
  "appointment_deleted"   — record removed
  "escalation_alert"      — patient requested human handoff
  "schedule_updated"      — doctor availability block changed
  "feedback_received"     — patient submitted rating
  "noshow_marked"         — appointment marked NO_SHOW
  "analytics_update"      — generic analytics KPI change

Message shape sent to every dashboard WebSocket:
  {
    "type":      "<event_type>",   // one of the catalogue values above
    "payload":   { … },            // event-specific data dict
    "timestamp": "2026-03-26T…Z"  // UTC ISO-8601
  }
"""

from datetime import datetime, timezone
from typing import Any

# ── Patient connections ─────────────────────────────────────────────────────

# Raw list of all connected patient WebSocket objects (used for broadcast)
connections: list = []

# Email -> WebSocket mapping so we can target a specific patient.
# Key: patient email (str, lower-cased)   Value: WebSocket object
email_connections: dict[str, Any] = {}

# Pending message queue: messages queued when a patient is not yet connected.
# Flushed automatically when the patient registers their email.
# Key: patient email (str)   Value: list of payload dicts
pending_messages: dict[str, list] = {}

# Modes that must NEVER be broadcast to all connections.
PRIVATE_MODES = {"post_appointment", "feedback", "noshow"}

# ── Dashboard connections ───────────────────────────────────────────────────

# All connected doctor / analytics dashboard WebSockets.
# Both dashboard types register here; they distinguish themselves by the
# "dashboard_type" field they send on connect (optional — not required for
# receiving events).
dashboard_connections: list = []


# ═══════════════════════════════════════════════════════════════════════════
# PATIENT HELPERS (unchanged from original)
# ═══════════════════════════════════════════════════════════════════════════

def register_email(email: str, websocket):
    """
    Called when a patient identifies their email over the WebSocket.
    Also flushes any pending messages queued while they were offline.
    """
    if not email:
        return

    key = email.strip().lower()
    email_connections[key] = websocket

    # Flush pending messages for this email
    queued = pending_messages.pop(key, [])
    if queued:
        import asyncio
        loop = None
        try:
            loop = asyncio.get_event_loop()
        except RuntimeError:
            pass

        async def _flush():
            for payload in queued:
                try:
                    await websocket.send_json(payload)
                except Exception as e:
                    print(f"[socket_manager] Failed to flush pending message: {e}")

        if loop and loop.is_running():
            asyncio.ensure_future(_flush())
        print(f"[socket_manager] Flushed {len(queued)} pending message(s) to {email}")


def unregister_websocket(websocket):
    """Clean up both patient registries when a client disconnects."""
    if websocket in connections:
        connections.remove(websocket)
    to_remove = [k for k, v in email_connections.items() if v is websocket]
    for k in to_remove:
        del email_connections[k]


async def send_voice_message(
    message: str,
    email: str = None,
    mode: str = "feedback",
    appointment_id: int = None,
):
    """
    Send a voice notification to a specific patient (or broadcast).

    Targeting rules:
    - email provided + patient connected  → deliver immediately
    - email provided + patient offline    → queue (private) or broadcast (non-private)
    - no email                            → broadcast to all patient connections
    """
    payload = {
        "type":           "voice_notification",
        "text":           message,
        "mode":           mode,
        "email":          email,
        "appointment_id": appointment_id,
    }

    if email:
        key = email.strip().lower()
        target = email_connections.get(key)

        if target:
            await target.send_json(payload)
            return

        if mode in PRIVATE_MODES:
            if key not in pending_messages:
                pending_messages[key] = []
            pending_messages[key].append(payload)
            print(f"[socket_manager] Patient {email} not connected; "
                  f"queued mode='{mode}' message (will deliver on connect).")
            return

    for conn in connections:
        await conn.send_json(payload)


# ═══════════════════════════════════════════════════════════════════════════
# DASHBOARD HELPERS  ←── NEW
# ═══════════════════════════════════════════════════════════════════════════

def register_dashboard(websocket):
    """Add a dashboard WebSocket to the broadcast pool."""
    if websocket not in dashboard_connections:
        dashboard_connections.append(websocket)
        print(f"[socket_manager] Dashboard connected. "
              f"Total dashboards: {len(dashboard_connections)}")


def unregister_dashboard(websocket):
    """Remove a dashboard WebSocket from the broadcast pool."""
    if websocket in dashboard_connections:
        dashboard_connections.remove(websocket)
        print(f"[socket_manager] Dashboard disconnected. "
              f"Total dashboards: {len(dashboard_connections)}")


async def broadcast_event(event_type: str, payload: dict):
    """
    Broadcast a structured event to ALL connected dashboards (doctor + analytics).

    Usage example (from any route):
        from backend.socket_manager import broadcast_event
        await broadcast_event("appointment_created", {"id": appt_id, "name": name, ...})

    The message shape every dashboard receives:
        {
            "type":      "appointment_created",
            "payload":   { "id": 42, "name": "Alice", ... },
            "timestamp": "2026-03-26T09:15:00Z"
        }
    """
    message = {
        "type":      event_type,
        "payload":   payload,
        "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }

    dead: list = []
    for ws in dashboard_connections:
        try:
            await ws.send_json(message)
        except Exception as e:
            print(f"[socket_manager] Dead dashboard connection removed: {e}")
            dead.append(ws)

    for ws in dead:
        unregister_dashboard(ws)

    if dashboard_connections:
        print(f"[socket_manager] Broadcast '{event_type}' → "
              f"{len(dashboard_connections)} dashboard(s)")