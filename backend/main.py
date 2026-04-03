# from fastapi import FastAPI, WebSocket, WebSocketDisconnect
# from fastapi.middleware.cors import CORSMiddleware
# from fastapi.staticfiles import StaticFiles
# from fastapi.responses import FileResponse
# from backend.socket_manager import (
#     connections, register_email, unregister_websocket,
#     broadcast_event, register_dashboard, unregister_dashboard,
# )
# from backend.session_store import get_session, save_session, clear_session, update_fsm_state, increment_total_calls, get_total_calls
# from backend.nlu import extract_nlu
# from backend.dialogue_manager import generate_reply, feedback, noshow_dialogue, get_missing_slot_prompt, increment_clarif_count, reset_clarif_count, clarif_limit_reached, build_readback, get_silence_reply, handle_reschedule_dialogue
# from backend.db import get_last_appointment_by_email

# from backend.db import (
#     create_appointment,
#     check_doctor_time_conflict,
#     update_appointment_status,
#     get_all_appointments,
#     update_appointment_datetime,
#     update_google_event_id,
#     is_doctor_on_leave,
#     save_feedback,
#     save_noshow_reason,
#     get_noshow_appointments,
#     save_feedback_score,
#     fix_invalid_future_statuses,
# )

# from backend.fsm import AppointmentStateMachine
# from backend.google_calendar import (
#     create_event,
#     delete_event,
#     generate_available_slots
# )

# from backend.doctor_routes import router as doctor_router
# from backend.escalation import (
#     is_explicit_human_request,
#     is_out_of_scope,
#     track_asr_confidence,
#     handle_escalation,
#     get_escalation_kpi,
#     get_escalation_log,
#     get_human_queue,
#     set_available_agents,
#     REASON_EXPLICIT,
#     REASON_LOW_CONFIDENCE,
#     REASON_OUT_OF_SCOPE,
# )
# from backend.handoff_room import create_room, get_room, get_all_rooms
# import uuid
# import dateparser
# from datetime import datetime, timedelta

# # ── Analytics module ──────────────────────────────────
# from backend.analytics_routes import router as analytics_router
# from backend.analytics import (
#     record_call_outcome,
#     record_state_transition,
#     record_dropoff,
#     record_latency,
#     start_transcript,
#     log_turn,
#     end_transcript,
#     log_error,
# )
# import time as _analytics_time
# # ───────────────────────────────────────────────────────────────────


# app = FastAPI() 


# # ──────────────────────────────────────────────────
# # TC043: Tentative appointment expiry background task
# # Runs every 60 s; cancels TENTATIVE appointments
# # older than 30 minutes that were never confirmed.
# # ──────────────────────────────────────────────────
# import asyncio as _asyncio
# from datetime import timezone as _tz

# async def _expire_tentative_appointments():
#     """TC043: Periodically expire stale TENTATIVE appointments."""
#     while True:
#         await _asyncio.sleep(60)
#         try:
#             from backend.db import get_all_appointments, update_appointment_status
#             now = datetime.utcnow()
#             for appt in get_all_appointments():
#                 if appt.get("state") != "TENTATIVE":
#                     continue
#                 created = appt.get("created_at") or appt.get("date_time")
#                 if not created:
#                     continue
#                 if isinstance(created, str):
#                     created = datetime.fromisoformat(created.replace("Z", ""))
#                 age_minutes = (now - created).total_seconds() / 60
#                 if age_minutes > 30:
#                     update_appointment_status(appt["id"], "CANCELLED")
#                     print(f"[TC043] Expired TENTATIVE appointment id={appt['id']}")
#         except Exception as _e:
#             print(f"[TC043] Expiry task error: {_e}")


# @app.on_event("startup")
# async def _startup_tasks():
#     """TC043: Launch background jobs on server start."""
#     _asyncio.create_task(_expire_tentative_appointments())
#     # Auto-fix: reset any future appointments wrongly marked COMPLETED/NO_SHOW -> CONFIRMED
#     try:
#         fix_invalid_future_statuses()
#     except Exception as _fe:
#         print(f"[startup] fix_invalid_future_statuses error: {_fe}")


# # ── CORS: allow doctor dashboard on :9005 to call API on :9001 ──
# app.add_middleware(
#     CORSMiddleware,
#     allow_origins=["http://localhost:9005"],
#     allow_credentials=True,
#     allow_methods=["*"],
#     allow_headers=["*"],
# )

# app.mount("/static", StaticFiles(directory="frontend"), name="frontend")
# app.include_router(doctor_router)
# app.include_router(analytics_router)  


# # ──────────────────────────────────────────────────
# # ESCALATION REST ENDPOINTS 
# # ──────────────────────────────────────────────────

# @app.get("/escalation/log")
# def escalation_log_endpoint():
#     """Return full escalation log with reason, timestamp, call_id."""
#     return get_escalation_log()


# @app.get("/escalation/kpi")
# def escalation_kpi_endpoint(override_total_calls: int = None):
#     """
#     Return escalation rate KPI.
#     Uses the live session counter automatically.
#     Pass override_total_calls to supply a manual denominator (e.g. for testing).
#     """
#     denominator = override_total_calls if override_total_calls is not None else get_total_calls()
#     return get_escalation_kpi(denominator)


# @app.get("/escalation/queue")
# def escalation_queue_endpoint():
#     """Return human agent queue with full context packets."""
#     return get_human_queue()


# @app.post("/escalation/agents")
# def set_agents_endpoint(count: int):
#     """Set available human agent count (0 = simulate no-agent scenario)."""
#     set_available_agents(count)
#     return {"available_agents": count}


# @app.get("/escalation/rooms")
# def escalation_rooms_endpoint():
#     """Return all active handoff rooms (for agent dashboard)."""
#     return get_all_rooms()


# # ──────────────────────────────────────────────────
# # ASR CONFIDENCE TRACKING (TC076 — dashboard metrics)
# # In-memory log of every ASR score received during
# # the current server session.  Each entry stores:
# #   session_id, score, timestamp, escalated (bool)
# # ──────────────────────────────────────────────────

# from collections import deque
# import time as _time

# _asr_log: deque = deque(maxlen=500)   # rolling window — last 500 turns
# _asr_latency_log: deque = deque(maxlen=500)


# def _record_asr(session_id: str, score: float, escalated: bool):
#     _asr_log.append({
#         "session_id": session_id,
#         "score":      round(score, 3),
#         "escalated":  escalated,
#         "ts":         _time.strftime("%Y-%m-%dT%H:%M:%SZ", _time.gmtime()),
#     })


# def _record_asr_latency(session_id: str, latency_ms: float):
#     """Store ASR-to-response latency measurement."""
#     _asr_latency_log.append({
#         "session_id": session_id,
#         "latency_ms": round(latency_ms, 1),
#         "ts":         _time.strftime("%Y-%m-%dT%H:%M:%SZ", _time.gmtime()),
#     })


# @app.get("/metrics/asr-confidence")
# def asr_confidence_metrics():
#     """
#     Return ASR confidence history and aggregate stats for the doctor dashboard.

#     Response shape:
#       {
#         "average_score":        float | null,
#         "low_confidence_count": int,          # turns below 0.5 threshold
#         "total_turns":          int,
#         "escalated_count":      int,
#         "low_confidence_rate_pct": float | null,
#         "threshold":            float,        # the configured threshold (0.5)
#         "history":              [ {session_id, score, escalated, ts}, … ]
#       }
#     """
#     from backend.escalation import LOW_CONFIDENCE_THRESHOLD
#     entries    = list(_asr_log)
#     total      = len(entries)
#     low_count  = sum(1 for e in entries if e["score"] < LOW_CONFIDENCE_THRESHOLD)
#     esc_count  = sum(1 for e in entries if e["escalated"])
#     avg        = round(sum(e["score"] for e in entries) / total, 3) if total else None
#     low_rate   = round(low_count / total * 100, 1) if total else None

#     # Latency statistics
#     lat_entries = list(_asr_latency_log)
#     lat_total   = len(lat_entries)
#     avg_latency = round(sum(e["latency_ms"] for e in lat_entries) / lat_total, 1) if lat_total else None
#     max_latency = round(max((e["latency_ms"] for e in lat_entries), default=0), 1) if lat_total else None
#     under_500   = sum(1 for e in lat_entries if e["latency_ms"] < 500)

#     return {
#         "average_score":           avg,
#         "low_confidence_count":    low_count,
#         "total_turns":             total,
#         "escalated_count":         esc_count,
#         "low_confidence_rate_pct": low_rate,
#         "threshold":               LOW_CONFIDENCE_THRESHOLD,
#         "history":                 entries,
#         "latency": {
#             "average_ms":          avg_latency,
#             "max_ms":              max_latency,
#             "total_measurements":  lat_total,
#             "under_500ms_count":   under_500,
#             "under_500ms_pct":     round(under_500 / lat_total * 100, 1) if lat_total else None,
#             "recent":              lat_entries[-20:],
#         },
#     }


# # ──────────────────────────────────────────────────
# # DASHBOARD WEBSOCKET  /ws/dashboard
# # The doctor_dashboard connects here to receive
# # real-time escalation pop-up alerts.
# # ──────────────────────────────────────────────────

# # ─────────────────────────────────────────────────────────────────────────────
# # /ws/dashboard  — unified real-time channel for doctor & analytics dashboards
# #
# # All backend events (appointment_created, appointment_updated, escalation_alert,
# # schedule_updated, feedback_received, noshow_marked, analytics_update) are
# # pushed here via socket_manager.broadcast_event().
# # Both doctor_dashboard.html and analytics_dashboard.html connect here.
# # ─────────────────────────────────────────────────────────────────────────────

# @app.websocket("/ws/dashboard")
# async def dashboard_ws(websocket: WebSocket):
#     await websocket.accept()
#     register_dashboard(websocket)
#     try:
#         while True:
#             # Keep-alive: dashboards may send a ping or dashboard_type tag
#             data = await websocket.receive_text()
#             # Optional: handle "ping" → respond with "pong" for heartbeat
#             if data.strip() == "__ping__":
#                 try:
#                     await websocket.send_json({"type": "pong"})
#                 except Exception:
#                     break
#     except Exception:
#         pass
#     finally:
#         unregister_dashboard(websocket)


# async def notify_dashboard(payload: dict):
#     """
#     Legacy helper — kept for backward compatibility with existing escalation
#     call-sites in main.py.  Internally delegates to broadcast_event().
#     """
#     event_type = payload.get("type", "escalation_alert")
#     await broadcast_event(event_type, {k: v for k, v in payload.items() if k != "type"})


# # ──────────────────────────────────────────────────
# # HUMAN AGENT WEBSOCKET  /ws/agent/<room_id>
# # Agent connects here; messages relay to/from patient
# # ──────────────────────────────────────────────────

# @app.websocket("/ws/agent/{room_id}")
# async def agent_websocket(websocket: WebSocket, room_id: str):
#     """
#     Human agent connects to a handoff room.
#     - On connect: room is found, agent_ws is registered, context packet sent.
#     - Messages from agent → forwarded to patient.
#     - Messages from patient (received in patient ws) → forwarded here.
#     - Either side sends __end_handoff__ to close the room.
#     """
#     await websocket.accept()

#     room = get_room(room_id)

#     if not room:
#         await websocket.send_json({
#             "type":  "error",
#             "text":  f"Room {room_id} not found or already closed.",
#         })
#         await websocket.close()
#         return

#     # Register agent in the room
#     room.agent_ws = websocket

#     # Send context packet immediately so agent has full background (TC078)
#     await websocket.send_json({
#         "type":           "handoff_context",
#         "room_id":        room_id,
#         "context_packet": room.context_packet,
#         "text":           "You are now connected to the patient. Full context above.",
#     })

#     # Notify patient that agent has joined
#     await room.send_to_patient(
#         "A human agent has joined. Go ahead and speak.",
#         sender="system"
#     )

#     try:
#         while True:
#             msg = await websocket.receive_text()

#             if msg.strip() == "__end_handoff__":
#                 await room.send_to_patient(
#                     "The agent has ended this session. Thank you for calling.",
#                     sender="system"
#                 )
#                 room.end()
#                 break

#             # Relay agent message to patient
#             await room.send_to_patient(msg, sender="agent")

#     except Exception as e:
#         print(f"[agent_ws] Room {room_id} agent disconnected: {e}")
#         if get_room(room_id):
#             await room.send_to_patient(
#                 "The agent has disconnected. Please call back if you need further help.",
#                 sender="system"
#             )
#             room.end()


# @app.get("/")
# def home():
#     return FileResponse("frontend/index.html")

# # @app.get("/")
# # def home():
# #     return FileResponse("frontend/doctor_dashboard.html")    


# # -----------------------------
# # Normalize datetime
# # -----------------------------
# def normalize_datetime(date_str, time_str):

#     if not date_str or not time_str:
#         return None

#     combined = f"{date_str} {time_str}"
#     parsed = dateparser.parse(combined)

#     if not parsed:
#         return None

#     # 🚫 block past time
#     if parsed < datetime.now():
#         return "PAST_TIME"

#     return parsed.strftime("%Y-%m-%d %H:%M:%S")


# # ──────────────────────────────────────────────────
# # total_calls lives in session_store.py so
# # both main.py and doctor_routes.py share the same
# # counter without a circular import.
# # ──────────────────────────────────────────────────

# @app.get("/escalation/total-calls")
# def get_total_calls_endpoint():
#     """TC081: Return the total number of WebSocket sessions started."""
#     return {"total_calls": get_total_calls()}


# # -----------------------------
# # WebSocket Assistant
# # -----------------------------
# @app.websocket("/ws/{session_id}")
# async def websocket_endpoint(websocket: WebSocket, session_id: str):

#     increment_total_calls()    #  shared counter in session_store.py

#     await websocket.accept()
#     connections.append(websocket)

#     appointment_id = str(uuid.uuid4())

#     state_machine = AppointmentStateMachine(
#         appointment_id=appointment_id,
#         current_state="INQUIRY"
#     )

#     # initialise per-call analytics ──────────────────
#     _call_id = session_id
#     start_transcript(_call_id, appointment_id=appointment_id)
#     _call_outcome = "success"      # updated to "failed"/"escalated" on error/escalation
#     # ────────────────────────────────────────────────────────────────

#     try:

#         while True:

#             text = await websocket.receive_text()

#             # start per-turn latency timer ────────────────
#             _turn_start_ms = _analytics_time.monotonic() * 1000
#             # ───────────────────────────────────────────────────────

#             session = get_session(session_id)

#             # -------------------------------------------------
#             # RECEIVE EMAIL FROM FRONTEND (FEEDBACK FIX)
#             # Also registers email → websocket for targeted delivery
#             # -------------------------------------------------
#             if text.startswith("__feedback_email__:"):
#                 email = text.replace("__feedback_email__:", "").strip()
#                 session["feedback_email"] = email
#                 save_session(session_id, session)
#                 register_email(email, websocket)
#                 continue

#             #  log each real customer turn ─────────────────
#             if not text.startswith("__"):
#                 log_turn(_call_id, "customer", text)
#             # ───────────────────────────────────────────────────────

#             # ── Early exit for control-only messages (no NLU needed) ──

#             # ASR latency metric — record and skip
#             if text.startswith("__asr_latency__:"):
#                 lat_parts = text.split(":", 2)
#                 try:
#                     _record_asr_latency(session_id, float(lat_parts[1]))
#                 except (ValueError, IndexError):
#                     pass
#                 continue

#             # Silence timeout — re-prompt via AI; escalate after repeated failures
#             if text.strip() == "__silence_timeout__":
#                 silence_count = session.get("silence_timeout_count", 0) + 1
#                 session["silence_timeout_count"] = silence_count
#                 save_session(session_id, session)

#                 # TC016/TC054: tier 1 reprompt at count==1, tier 2 at count==2, escalate at 3+
#                 reply_text, should_escalate = get_silence_reply(silence_count)

#                 if should_escalate:
#                     session["silence_timeout_count"] = 0
#                     result = handle_escalation(
#                         session=session,
#                         call_id=session_id,
#                         reason=REASON_EXPLICIT,
#                         appointment_state=state_machine.get_state(),
#                         extra_log_data={"trigger": "silence_timeout"},
#                     )
#                     if result["escalated"]:
#                         room = create_room(session_id, websocket, result["context_packet"])
#                         session["handoff_room_id"] = room.room_id
#                     save_session(session_id, session)
#                     await websocket.send_json({
#                         "type":      "assistant_reply",
#                         "text":      result["reply"],
#                         "state":     state_machine.get_state(),
#                         "mode":      "human_handoff",
#                         "escalated": result["escalated"],
#                         "no_agent":  result["no_agent"],
#                         "room_id":   session.get("handoff_room_id"),
#                     })
#                 else:
#                     await websocket.send_json({
#                         "type":          "assistant_reply",
#                         "text":          reply_text,
#                         "state":         state_machine.get_state(),
#                         "silence_count": silence_count,   # TC016/TC054: tier indicator
#                     })
#                 continue

#             # Partial utterance — feed the incomplete text through the normal AI flow
#             if text.startswith("__partial_utterance__:"):
#                 partial_text = text.replace("__partial_utterance__:", "").strip()
#                 reply = generate_reply(
#                     session,
#                     partial_text if partial_text else "[user started speaking but stopped]"
#                 )
#                 await websocket.send_json({
#                     "type":  "assistant_reply",
#                     "text":  reply,
#                     "state": state_machine.get_state(),
#                 })
#                 continue

#             # Strip ASR confidence prefix early so all downstream
#             # code (handoff relay, NLU, dialogue) gets clean text
#             asr_confidence = None
#             if text.startswith("__asr_confidence__:"):
#                 parts = text.split(":", 2)
#                 try:
#                     asr_confidence = float(parts[1])
#                     text = parts[2] if len(parts) > 2 else ""
#                 except (ValueError, IndexError):
#                     pass

#             # ── REPEAT REQUEST: replay last ALVA message ───────────────
#             # FIX: check for repeat BEFORE calling NLU to avoid wasting LLM call
#             _REPEAT_PHRASES = [
#                 "repeat", "say that again", "say it again", "repeat that",
#                 "repeat again", "again please", "come again", "pardon",
#                 "what did you say", "could you repeat", "can you repeat",
#                 "i didn't hear", "didn't catch", "once more", "one more time",
#                 "can you repeat it", "can you repeat it again",
#                 "repeat it again", "repeat it",
#             ]
#             _text_lower = text.lower().strip()
#             if any(p in _text_lower for p in _REPEAT_PHRASES):
#                 _history = session.get("history", [])
#                 _last_alva = next(
#                     (m["content"] for m in reversed(_history) if m.get("role") == "assistant"),
#                     None
#                 )
#                 if _last_alva:
#                     session.pop("_cached_nlu", None)  # clear stale cache
#                     await websocket.send_json({
#                         "type": "assistant_reply",
#                         "text": _last_alva,
#                         "state": state_machine.get_state(),
#                     })
#                     continue
#             # ───────────────────────────────────────────────────────────

#             # Quick NLU pre-check for human_help intent so the escalation
#             # block can use it (full NLU slot extraction happens later below)
#             # CHANGE: cache result so the full NLU block below reuses it (avoids double LLM call)
#             _pre_nlu = extract_nlu(text)
#             session["_cached_nlu"] = _pre_nlu
#             if _pre_nlu.get("intent") == "human_help":
#                 session["_nlu_human_help"] = True
#             # ───────────────────────────────────────────────────────────

#             # ══════════════════════════════════════════════════
#             # HANDOFF ROOM RELAY — patient is live with agent
#             # If this session has an active room, relay patient
#             # messages directly to the agent and skip ALVA entirely.
#             # ══════════════════════════════════════════════════
#             handoff_room_id = session.get("handoff_room_id")
#             if handoff_room_id:
#                 room = get_room(handoff_room_id)
#                 if room:
#                     if text.strip() == "__end_handoff__":
#                         await room.send_to_agent(
#                             "Patient has ended the session.", sender="system"
#                         )
#                         room.end()
#                         session.pop("handoff_room_id", None)
#                         save_session(session_id, session)
#                         await websocket.send_json({
#                             "type": "assistant_reply",
#                             "text": "You have been disconnected from the agent. How else can I help you?",
#                             "state": state_machine.get_state(),
#                             "mode": "booking",
#                         })
#                     else:
#                         # Relay patient text to agent
#                         await room.send_to_agent(text, sender="patient")
#                     continue
#                 else:
#                     # Room ended (agent closed it) — clear and resume ALVA
#                     session.pop("handoff_room_id", None)
#                     save_session(session_id, session)

#             # ══════════════════════════════════════════════════
#             # HUMAN HANDOFF & ESCALATION CHECKS 
#             # Run before any other NLU processing so that
#             # escalation always takes priority.
#             # ══════════════════════════════════════════════════

#             # Explicit customer request for human agent
#             # Also catches NLU human_help intent detected earlier in the turn
#             # FIX: skip escalation entirely if we're waiting for user to accept
#             # a suggested next-open date — NLU can misclassify affirmatives like
#             # "yes i like" as human_help with no booking context.
#             _wants_human = (
#                 is_explicit_human_request(text)
#                 or session.get("_nlu_human_help")
#             )
#             session.pop("_nlu_human_help", None)
#             if _wants_human and session.get("suggested_next_date"):
#                 _wants_human = False   # user is responding to date suggestion, not asking for human
#             if _wants_human:
#                 result = handle_escalation(
#                     session=session,
#                     call_id=session_id,
#                     reason=REASON_EXPLICIT,
#                     appointment_state=state_machine.get_state(),
#                 )
#                 if result["escalated"]:
#                     room = create_room(session_id, websocket, result["context_packet"])
#                     session["handoff_room_id"] = room.room_id
#                     _call_outcome = "escalated"   
#                     # ── Push real-time alert to all dashboards ──────────────────
#                     await broadcast_event("escalation_alert", {
#                         "room_id":        room.room_id,
#                         "context_packet": result["context_packet"],
#                     })
#                 await websocket.send_json({
#                     "type":           "assistant_reply",
#                     "text":           result["reply"],
#                     "state":          state_machine.get_state(),
#                     "mode":           "human_handoff",
#                     "escalated":      result["escalated"],
#                     "no_agent":       result["no_agent"],
#                     "room_id":        session.get("handoff_room_id"),
#                     "context_packet": result["context_packet"],  # TC078
#                 })
#                 save_session(session_id, session)
#                 continue

#             if asr_confidence is not None:
#                 should_escalate = track_asr_confidence(session, asr_confidence)
#                 save_session(session_id, session)
#                 if should_escalate:
#                     result = handle_escalation(
#                         session=session,
#                         call_id=session_id,
#                         reason=REASON_LOW_CONFIDENCE,
#                         appointment_state=state_machine.get_state(),
#                         extra_log_data={"asr_confidence": asr_confidence},
#                     )
#                     if result["escalated"]:
#                         room = create_room(session_id, websocket, result["context_packet"])
#                         session["handoff_room_id"] = room.room_id
#                         _call_outcome = "escalated"   # TC088/TC095
#                     _record_asr(session_id, asr_confidence, escalated=True)
#                     await websocket.send_json({
#                         "type":           "assistant_reply",
#                         "text":           result["reply"],
#                         "state":          state_machine.get_state(),
#                         "mode":           "human_handoff",
#                         "escalated":      result["escalated"],
#                         "no_agent":       result["no_agent"],
#                         "room_id":        session.get("handoff_room_id"),
#                         "context_packet": result["context_packet"],  # TC078
#                     })
#                     session["low_confidence_count"] = 0  # reset after escalation
#                     save_session(session_id, session)
#                     continue
#                 else:
#                     _record_asr(session_id, asr_confidence, escalated=False)

#             # Reset silence counter on any real user input
#             if session.get("silence_timeout_count", 0) > 0:
#                 session["silence_timeout_count"] = 0
#                 save_session(session_id, session)

#             # Out-of-scope request (insurance, billing, etc.)
#             if is_out_of_scope(text):
#                 result = handle_escalation(
#                     session=session,
#                     call_id=session_id,
#                     reason=REASON_OUT_OF_SCOPE,
#                     appointment_state=state_machine.get_state(),
#                     extra_log_data={"user_text": text},
#                 )
#                 if result["escalated"]:
#                     room = create_room(session_id, websocket, result["context_packet"])
#                     session["handoff_room_id"] = room.room_id
#                     _call_outcome = "escalated"   # TC088/TC095
#                 await websocket.send_json({
#                     "type":           "assistant_reply",
#                     "text":           result["reply"],
#                     "state":          state_machine.get_state(),
#                     "mode":           "human_handoff",
#                     "escalated":      result["escalated"],
#                     "no_agent":       result["no_agent"],
#                     "room_id":        session.get("handoff_room_id"),
#                     "context_packet": result["context_packet"],  # TC078
#                 })
#                 save_session(session_id, session)
#                 continue

#             # ---------------------------
#             # ACTIVATE FEEDBACK MODE
#             # ---------------------------
#             if text == "__feedback_mode__":

#                 session["feedback_mode"] = True

#                 # email already sent from frontend
#                 save_session(session_id, session)

#                 # DO NOT call AI here
#                 continue


#             # ---------------------------
#             # FEEDBACK MODE HANDLING
#             # ---------------------------

#             if session.get("feedback_mode"):

#                 # check if user is trying to reschedule/cancel instead of feedback
#                 nlu = extract_nlu(text)

#                 if nlu.get("intent") in ["reschedule", "cancel", "confirm", "schedule"]:

#                     # exit feedback mode and re-process through normal flow below
#                     session["feedback_mode"] = False
#                     save_session(session_id, session)
#                     # fall through — do NOT continue, let normal intent handling run

#                 else:

#                     user_feedback = text.strip()

#                     email = session.get("feedback_email")

#                     name = None

#                     if email:
#                         appointment = get_last_appointment_by_email(email)
#                         if appointment:
#                             name = appointment["name"]

#                     save_feedback(name,email,user_feedback)

#                     session["feedback_mode"] = False
#                     save_session(session_id, session)

#                     reply = "Thank you for sharing your experience. Your feedback helps us improve."

#                     await websocket.send_json({
#                         "type": "assistant_reply",
#                         "text": reply,
#                         "state": state_machine.get_state()
#                     })

#                     continue
#             # ══════════════════════════════════════════════════
#             # NO-SHOW MODE ACTIVATION
#             # Triggered when the doctor clicks "No-Show" button.
#             # The frontend sends  __noshow_mode__:<email>
#             # ══════════════════════════════════════════════════

#             if text.startswith("__noshow_mode__:"):
#                 email = text.replace("__noshow_mode__:", "").strip()
#                 session["noshow_mode"] = True
#                 session["noshow_email"] = email
#                 session["noshow_step"] = "reason"
#                 save_session(session_id, session)
#                 # Opening voice message already sent by /doctor/noshow route
#                 continue


#             # ══════════════════════════════════════════════════
#             # NO-SHOW CONVERSATION FLOW
#             # ══════════════════════════════════════════════════

#             if session.get("noshow_mode"):

#                 nlu = extract_nlu(text)
#                 step = session.get("noshow_step", "reason")

#                 # ── STEP 1: patient gives a reason ──────────────
#                 if step == "reason":

#                     # Store the reason in session
#                     session["noshow_reason"] = text
#                     session["noshow_step"]   = "rebook"
#                     save_session(session_id, session)

#                     # Persist reason to DB
#                     noshow_email = session.get("noshow_email")
#                     if noshow_email:
#                         appointment = get_last_appointment_by_email(noshow_email)
#                         patient_name = appointment["name"] if appointment else None
#                         try:
#                             save_noshow_reason(patient_name, noshow_email, text)
#                         except Exception as e:
#                             print("Save noshow reason error:", e)

#                     # Use AI to respond empathetically then ask to rebook
#                     reply = noshow_dialogue(session, text)

#                     # If AI reply doesn't naturally ask about rebooking, append it
#                     if "appointment" not in reply.lower() and "book" not in reply.lower():
#                         reply += " Would you like me to book a new appointment for you?"

#                     await websocket.send_json({
#                         "type":  "assistant_reply",
#                         "text":  reply,
#                         "state": state_machine.get_state(),
#                         "mode":  "noshow"
#                     })
#                     continue

#                 # ── STEP 2: does the patient want to rebook? ─────
#                 if step == "rebook":

#                     user_lower  = text.lower().strip()
#                     positive_kw = {"yes", "yeah", "sure", "okay", "ok", "please",
#                                    "yep", "yup", "go ahead", "book", "rebook",
#                                    "new appointment", "of course", "alright"}
#                     negative_kw = {"no", "nope", "not now", "later", "don't",
#                                    "wont", "won't", "nah", "not really", "skip",
#                                    "don't want", "do not want", "i don't want"}

#                     # Evaluate exit FIRST — explicit "no" must always win
#                     # even if the phrase also contains a positive keyword
#                     # e.g. "no I don't want any new appointment" → exit, not rebook
#                     wants_exit = (
#                         nlu.get("intent") == "cancel"
#                         or any(kw in user_lower for kw in negative_kw)
#                     )
#                     wants_rebook = (
#                         not wants_exit
#                         and (
#                             nlu.get("intent") in ["confirm", "schedule"]
#                             or any(kw in user_lower for kw in positive_kw)
#                         )
#                     )

#                     # ── YES – start booking flow ──────────────────
#                     if wants_rebook:

#                         session["noshow_mode"] = False
#                         session["noshow_step"] = None
                        
#                         # FIX: stop post-appointment rating loop
#                         session["post_appointment_mode"] = False
#                         session["post_appointment_step"] = None

#                         # Pre-fill ALL known slots from the original appointment
#                         # so ALVA only asks for service, date, and time.
#                         noshow_email = session.get("noshow_email")
#                         if noshow_email:
#                             session["slots"]["email"] = noshow_email
#                             session["feedback_email"] = noshow_email
#                             register_email(noshow_email, websocket)
#                             try:
#                                 existing = get_last_appointment_by_email(noshow_email)
#                                 if existing:
#                                     if existing.get("name"):
#                                         session["slots"]["name"] = existing["name"]
#                                     # Pre-fill service from previous appointment
#                                     if existing.get("service"):
#                                         session["slots"]["service"] = existing["service"]
#                             except Exception as _e:
#                                 print("No-show rebook: could not pre-fill slots:", _e)

#                         # Inject context into history so AI knows name/email are already known
#                         _known_name  = session["slots"].get("name", "")
#                         _known_email = session["slots"].get("email", "")
#                         _known_svc   = session["slots"].get("service", "")
#                         if _known_name or _known_email:
#                             if "history" not in session:
#                                 session["history"] = []
#                             session["history"].append({
#                                 "role": "assistant",
#                                 "content": (
#                                     f"I have your details on file: "
#                                     f"Name: {_known_name}, "
#                                     f"Email: {_known_email}, "
#                                     f"Previous service: {_known_svc}. "
#                                     f"I will not ask for these again."
#                                 )
#                             })

#                         # Clear only scheduling slots — keep name, email, service
#                         for k in ["date", "time"]:
#                             session["slots"].pop(k, None)
#                         session["appointment_saved"] = False

#                         save_session(session_id, session)

#                         _svc_hint = f" for {session['slots'].get('service', 'the same service')}" if session['slots'].get('service') else ""
#                         reply = (
#                             f"Great! Let's get you rebooked{_svc_hint}. "
#                             "What date and time works best for you?"
#                         )

#                         await websocket.send_json({
#                             "type":  "assistant_reply",
#                             "text":  reply,
#                             "state": state_machine.get_state(),
#                             "mode":  "booking"
#                         })
#                         continue

#                     # ── NO – close politely ───────────────────────
#                     if wants_exit:

#                         session["noshow_mode"] = False
#                         session["noshow_step"] = None
#                         save_session(session_id, session)

#                         reply = (
#                             "Understood, no worries at all! We hope you feel better soon. "
#                             "Whenever you're ready to book, we're always here for you. "
#                             "Take care and have a wonderful day. Goodbye!"
#                         )

#                         await websocket.send_json({
#                             "type":  "assistant_reply",
#                             "text":  reply,
#                             "state": state_machine.get_state(),
#                             "mode":  "noshow_end"
#                         })
#                         continue

#                     # ── UNCLEAR – ask again ───────────────────────
#                     reply = (
#                         "I'm sorry, I didn't quite catch that. "
#                         "Would you like to book a new appointment? "
#                         "Please say yes or no."
#                     )

#                     await websocket.send_json({
#                         "type":  "assistant_reply",
#                         "text":  reply,
#                         "state": state_machine.get_state(),
#                         "mode":  "noshow"
#                     })
#                     continue


#             # ══════════════════════════════════════════════════
#             # POST-APPOINTMENT MODE ACTIVATION 
#             # Triggered when ALVA sends post-appointment follow-up voice.
#             # Frontend sends: __post_appointment_mode__:<email>:<appointment_id>
#             # ══════════════════════════════════════════════════

#             if text.startswith("__post_appointment_mode__:"):
#                 parts = text.replace("__post_appointment_mode__:", "").split(":")
#                 pa_email = parts[0].strip() if len(parts) > 0 else ""
#                 pa_id = parts[1].strip() if len(parts) > 1 else None
#                 session["post_appointment_mode"] = True
#                 session["post_appointment_email"] = pa_email
#                 session["post_appointment_id"] = int(pa_id) if pa_id else None
#                 session["post_appointment_step"] = "rating"   # rating → rebook
#                 save_session(session_id, session)
#                 continue


#             # ══════════════════════════════════════════════════
#             # POST-APPOINTMENT CONVERSATION FLOW 
#             # Steps: rating → rebook
#             # ══════════════════════════════════════════════════

#             if session.get("post_appointment_mode"):

#                 nlu = extract_nlu(text)
#                 step = session.get("post_appointment_step", "rating")
#                 pa_id = session.get("post_appointment_id")
#                 pa_email = session.get("post_appointment_email")

#                 # ── STEP 1: Capture 1–5 rating ──────────
#                 if step == "rating":

#                     import re as _re

#                     def _extract_rating_1_to_5(raw: str):
#                         """Extract a 1–5 rating from digits or spoken words."""
#                         if not raw:
#                             return None
#                         s = raw.strip().lower()

#                         # 1) Digits anywhere in the utterance
#                         m = _re.search(r"\b([1-5])\b", s)
#                         if m:
#                             return int(m.group(1))

#                         # 2) Common spoken forms (ASR often returns "for" for "four")
#                         word_map = {
#                             "one": 1,
#                             "won": 1,
#                             "two": 2,
#                             "to": 2,
#                             "too": 2,
#                             "three": 3,
#                             "four": 4,
#                             "for": 4,
#                             "five": 5,
#                         }

#                         tokens = _re.findall(r"[a-z']+", s)
#                         for t in reversed(tokens):
#                             if t in word_map:
#                                 return word_map[t]

#                         return None

#                     score = _extract_rating_1_to_5(text)

#                     if score and pa_id:
#                         # persist score with timestamp + channel
#                         save_feedback_score(pa_id, score, channel="voice")
#                         session["post_appointment_rating"] = score
#                         session["post_appointment_step"] = "rebook"
#                         save_session(session_id, session)

#                         reply = (
#                             f"Thank you for rating us {score} out of 5! "
#                             f"Would you like to book a follow-up appointment?"
#                         )
#                     else:
#                         reply = (
#                             "I didn't catch your rating. "
#                             "Could you please give a score from 1 to 5?"
#                         )

#                     await websocket.send_json({
#                         "type":  "assistant_reply",
#                         "text":  reply,
#                         "state": state_machine.get_state(),
#                         "mode":  "post_appointment"
#                     })
#                     continue

#                 # ── STEP 2: Rebooking offer  ─────────────────────
#                 # ── STEP 2: Rebooking offer  ─────────────────────
#                 if step == "rebook":

#                     user_lower = text.lower().strip()
#                     positive_kw = {"yes", "yeah", "sure", "okay", "ok", "please",
#                                 "yep", "yup", "go ahead", "book", "rebook",
#                                 "new appointment", "of course", "alright"}
#                     negative_kw = {"no", "nope", "not now", "later", "don't",
#                                 "won't", "nah", "not really", "skip"}

#                     wants_rebook = (
#                         nlu.get("intent") in ["confirm", "schedule"]
#                         or any(kw in user_lower for kw in positive_kw)
#                     )
#                     wants_exit = (
#                         nlu.get("intent") == "cancel"
#                         or any(kw in user_lower for kw in negative_kw)
#                     )

#                     if wants_rebook:
#                         # transition into booking flow from same call
#                         session["post_appointment_mode"] = False
#                         session["post_appointment_step"] = None
#                         # Store previous appointment id for linking
#                         if pa_id:
#                             session["previous_appointment_id"] = pa_id
#                         if pa_email:
#                             session["slots"]["email"] = pa_email
#                             session["feedback_email"] = pa_email
#                             register_email(pa_email, websocket)
#                             # Look up name and service from original appointment
#                             try:
#                                 _orig = get_last_appointment_by_email(pa_email)
#                                 if _orig:
#                                     if _orig.get("name"):
#                                         session["slots"]["name"] = _orig["name"]
#                                     if _orig.get("service"):
#                                         session["slots"]["service"] = _orig["service"]
#                             except Exception as _pe:
#                                 print("Post-appt rebook: could not pre-fill slots:", _pe)

#                         # Inject history context so AI knows what's already known
#                         _k_name  = session["slots"].get("name", "")
#                         _k_email = session["slots"].get("email", "")
#                         _k_svc   = session["slots"].get("service", "")
#                         if _k_name or _k_email:
#                             if "history" not in session:
#                                 session["history"] = []
#                             session["history"].append({
#                                 "role": "assistant",
#                                 "content": (
#                                     f"I have your details on file: "
#                                     f"Name: {_k_name}, "
#                                     f"Email: {_k_email}, "
#                                     f"Previous service: {_k_svc}. "
#                                     f"I will not ask for these again."
#                                 )
#                             })

#                         # Clear only scheduling slots — keep name, email, service
#                         for k in ["date", "time"]:
#                             session["slots"].pop(k, None)
#                         session["appointment_saved"] = False
#                         save_session(session_id, session)

#                         # FSM COMPLETED → TENTATIVE for new booking
#                         state_machine.transition(
#                             "TENTATIVE",
#                             metadata={"reason": "post_appointment_rebook"}
#                         )

#                         record_state_transition(appointment_id, "COMPLETED", "TENTATIVE", _call_id)
#                         update_fsm_state(session_id, "TENTATIVE")

#                         _svc_h = f" for {session['slots'].get('service', 'your service')}" if session['slots'].get('service') else ""
#                         reply = (
#                             f"Great! Let's book your follow-up appointment{_svc_h}. "
#                             "What date and time works best for you?"
#                         )
#                         await websocket.send_json({
#                             "type":  "assistant_reply",
#                             "text":  reply,
#                             "state": state_machine.get_state(),
#                             "mode":  "booking"
#                         })
#                         continue

#                     if wants_exit:
#                         session["post_appointment_mode"] = False
#                         session["post_appointment_step"] = None
#                         save_session(session_id, session)

#                         reply = (
#                             "No problem! Thank you for your time today. "
#                             "We look forward to seeing you again. Goodbye!"
#                         )

#                         await websocket.send_json({
#                             "type": "assistant_reply",
#                             "text": reply,
#                             "state": state_machine.get_state(),
#                             "mode": "post_appointment_end"
#                         })
#                         continue
                
#                 # Unclear — ask again
#                 reply = (
#                     "I'm sorry, I didn't catch that. "
#                     "Would you like to book a follow-up appointment? Please say yes or no."
#                 )

#                 await websocket.send_json({
#                     "type": "assistant_reply",
#                     "text": reply,
#                     "state": state_machine.get_state(),
#                     "mode": "post_appointment"
#                 })
#                 continue



#             # ---------------------------
#             # NORMAL NLU PROCESSING
#             # ---------------------------

#             # wrap NLU with error logging
#             # CHANGE: reuse cached NLU from pre-check above (avoids double LLM call)
#             try:
#                 nlu = session.pop("_cached_nlu", None) or extract_nlu(text)
#             except Exception as _nlu_err:
#                 log_error(_call_id, "nlu", "failure",
#                           detail=str(_nlu_err), recovery_action="fallback_unknown_intent")
#                 nlu = {"intent": "unknown", "date": None, "time": None,
#                        "time_period": None, "service": None, "name": None, "email": None}

#             # ══════════════════════════════════════════════════════════════════
#             # GLOBAL AVAILABILITY HANDLER
#             # Runs before ALL flow handlers so "what slots are available?"
#             # works in booking, reschedule, mid-conversation — everywhere.
#             # Rules:
#             #   - Never mutates session["state"] or state_machine
#             #   - Only updates session["slots"]["date"] when NLU provides a date
#             #   - Always `continue` so the active flow is not disrupted
#             # ══════════════════════════════════════════════════════════════════
#             if nlu.get("intent") == "check_availability" and not nlu.get("time"):

#                 # 1. Resolve date: current message wins over session memory
#                 _av_date = nlu.get("date") or session["slots"].get("date")

#                 # 2. Ask if still missing
#                 if not _av_date:
#                     _av_reply = "Please tell me the date you'd like to check availability for."
#                     log_turn(_call_id, "alva", _av_reply)
#                     _turn_latency_ms = _analytics_time.monotonic() * 1000 - _turn_start_ms
#                     record_latency(_turn_latency_ms, call_id=_call_id)
#                     await websocket.send_json({
#                         "type":  "assistant_reply",
#                         "text":  _av_reply,
#                         "state": state_machine.get_state(),
#                     })
#                     continue

#                 # 3. Persist new date if NLU provided one (don't overwrite with None)
#                 if nlu.get("date"):
#                     session["slots"]["date"] = nlu["date"]
#                     save_session(session_id, session)

#                 # 4. Normalize and parse date
#                 from backend.nlu import normalize_relative_date as _nrd_av
#                 _av_date_norm = _nrd_av(_av_date) or _av_date
#                 _av_parsed = dateparser.parse(_av_date_norm)
#                 if not _av_parsed:
#                     _av_reply = "I couldn't understand that date. Could you please say it again?"
#                     log_turn(_call_id, "alva", _av_reply)
#                     _turn_latency_ms = _analytics_time.monotonic() * 1000 - _turn_start_ms
#                     record_latency(_turn_latency_ms, call_id=_call_id)
#                     await websocket.send_json({
#                         "type":  "assistant_reply",
#                         "text":  _av_reply,
#                         "state": state_machine.get_state(),
#                     })
#                     continue

#                 _av_fmt_date = _av_parsed.strftime("%Y-%m-%d")

#                 # 5. Check doctor leave, then generate slots
#                 if is_doctor_on_leave(_av_fmt_date):
#                     _av_reply = "Doctor is on leave that day. Please choose another date."
#                 else:
#                     _av_slots = generate_available_slots(_av_fmt_date)
#                     if isinstance(_av_slots, dict) and "error" in _av_slots:
#                         _av_reply = _av_slots["error"]
#                         _av_next = _av_slots.get("next_open_date")
#                         if _av_next:
#                             _av_reply += f" Would you like to check {_av_next} instead?"
#                             session["suggested_next_date"] = _av_next
#                             save_session(session_id, session)
#                     elif not _av_slots:
#                         _av_reply = "No slots available that day. Please choose another date."
#                     else:
#                         _av_reply = (
#                             f"Available slots on {_av_fmt_date} are "
#                             f"{', '.join(_av_slots)}. Which time works for you?"
#                         )

#                 log_turn(_call_id, "alva", _av_reply)
#                 _turn_latency_ms = _analytics_time.monotonic() * 1000 - _turn_start_ms
#                 record_latency(_turn_latency_ms, call_id=_call_id)
#                 await websocket.send_json({
#                     "type":  "assistant_reply",
#                     "text":  _av_reply,
#                     "state": state_machine.get_state(),
#                 })
#                 continue
#             # ══════════════════════════════════════════════════════════════════

#             # ══════════════════════════════════════════════════════════════════
#             # CHANGE-SLOT GUARD (awaiting confirmation)
#             #
#             # Problem: when the user is at the readback screen and says
#             # "change service" or "change the service", NLU hallucinates ALL
#             # slot values (name, email, date, time) from its training examples
#             # (e.g. "John Doe", "johndoe@example.com"). The slot-merge loop
#             # then blindly overwrites every slot the patient provided.
#             #
#             # Fix: two-phase approach
#             #   Phase 1 — detect "change X" phrase, record which slot to expect,
#             #             clear ONLY that slot, reset state, ask for new value.
#             #             Skip the NLU merge loop entirely via `continue`.
#             #   Phase 2 — when we ARE waiting for a replacement value
#             #             (session["_awaiting_slot"]), accept ONLY that one slot
#             #             from NLU and discard every other extracted field before
#             #             the merge loop runs.
#             # ══════════════════════════════════════════════════════════════════
#             _CHANGE_SLOT_PATTERNS = {
#                 "service":  ["change service", "change the service", "update service",
#                              "different service", "change my service", "service change"],
#                 "date":     ["change date", "change the date", "update date",
#                              "different date", "change my date"],
#                 "time":     ["change time", "change the time", "update time",
#                              "different time", "change my time"],
#                 "name":     ["change name", "change the name", "update name",
#                              "different name", "change my name"],
#                 "email":    ["change email", "change the email", "update email",
#                              "different email", "change my email"],
#             }
#             _CHANGE_ASK = {
#                 "service": "What service would you like instead?",
#                 "date":    "What date would you like instead?",
#                 "time":    "What time would you prefer?",
#                 "name":    "Could you please tell me your full name?",
#                 "email":   "Could you please provide your email address?",
#             }

#             # ── Phase 1: detect "change X" phrase ────────────────────────────
#             if session.get("readback_done") and not session.get("appointment_saved"):
#                 _text_lc = text.lower().strip()
#                 _slot_to_clear = None
#                 for _slot_key, _patterns in _CHANGE_SLOT_PATTERNS.items():
#                     if any(p in _text_lc for p in _patterns):
#                         _slot_to_clear = _slot_key
#                         break

#                 if _slot_to_clear:
#                     # Clear that slot, record which one we're waiting for,
#                     # reset confirmation state, and ask for the new value.
#                     session["slots"].pop(_slot_to_clear, None)
#                     session["_awaiting_slot"] = _slot_to_clear
#                     session["readback_done"] = False
#                     session["state"] = "collecting"
#                     save_session(session_id, session)
#                     _ask_prompt = _CHANGE_ASK[_slot_to_clear]
#                     log_turn(_call_id, "alva", _ask_prompt)
#                     _turn_latency_ms = _analytics_time.monotonic() * 1000 - _turn_start_ms
#                     record_latency(_turn_latency_ms, call_id=_call_id)
#                     await websocket.send_json({
#                         "type":  "assistant_reply",
#                         "text":  _ask_prompt,
#                         "state": state_machine.get_state(),
#                     })
#                     continue

#             # ── Phase 2: we are waiting for a specific replacement slot ───────
#             # Strip every NLU field EXCEPT the one slot we asked for.
#             # This prevents NLU hallucinations (e.g. name="John Doe",
#             # email="johndoe@example.com") from overwriting the patient's
#             # real data while they are just answering "What service would
#             # you like instead?"
#             _awaiting_slot = session.get("_awaiting_slot")
#             if _awaiting_slot:
#                 _replacement_value = nlu.get(_awaiting_slot)
#                 # Null out every NLU field except the one we're collecting
#                 for _k in list(nlu.keys()):
#                     if _k not in ("intent", _awaiting_slot):
#                         nlu[_k] = None
#                 # If the replacement arrived, clear the awaiting marker
#                 if _replacement_value:
#                     session.pop("_awaiting_slot", None)
#                     save_session(session_id, session)
#             # ══════════════════════════════════════════════════════════════════

#             # update slots
#             # ── RELATIONSHIP-WORD GUARD ──────────────────────────────────────
#             # If NLU extracted a name that is actually a relationship word
#             # (e.g. "friend", "brother"), do NOT store it. Instead ask for
#             # the real name + email immediately.
#             _RELATIONSHIP_WORDS = {
#                 "friend", "brother", "sister", "colleague", "mother", "father",
#                 "mom", "dad", "husband", "wife", "relative", "patient",
#                 "uncle", "aunt", "son", "daughter", "partner", "roommate",
#             }
#             _nlu_name = (nlu.get("name") or "").strip().lower()
#             if _nlu_name in _RELATIONSHIP_WORDS:
#                 # Guard: do NOT treat "I don't need any channel/changes" as
#                 # "booking for someone named channel". If the full text looks like
#                 # a no-changes / declination sentence, skip the relationship guard
#                 # entirely and let it fall through to the no-changes handler below.
#                 _rw_text_lower = text.lower()
#                 _NO_CHANGES_KEYWORDS = [
#                     "don't need", "no need", "not need", "i'm fine", "im fine",
#                     "no change", "no channel", "no cancel", "no reschedule",
#                     "keep it", "all good", "i'm good", "im good", "happy with",
#                 ]
#                 _is_declination = any(kw in _rw_text_lower for kw in _NO_CHANGES_KEYWORDS)
#                 if not _is_declination:
#                     _whom = nlu["name"]
#                     nlu["name"] = None
#                     # FIX: save all other valid slots from this message BEFORE skipping
#                     # e.g. "dentist appointment for my brother" must still save service="dentist"
#                     for _k, _v in nlu.items():
#                         if _k in ("intent", "name", "time_period") or not _v:
#                             continue
#                         if _k == "time":
#                             import dateparser as _dp
#                             _pt = _dp.parse(str(_v))
#                             if _pt:
#                                 session["slots"]["time"] = _pt.strftime("%H:%M")
#                         else:
#                             session["slots"][_k] = _v
#                     _for_whom_reply = (
#                         f"Sure! Could you please tell me your {_whom}'s "
#                         f"full name and email address?"
#                     )
#                     session.setdefault("history", []).append(
#                         {"role": "assistant", "content": _for_whom_reply}
#                     )
#                     log_turn(_call_id, "alva", _for_whom_reply)
#                     save_session(session_id, session)
#                     await websocket.send_json({
#                         "type":  "assistant_reply",
#                         "text":  _for_whom_reply,
#                         "state": state_machine.get_state(),
#                     })
#                     continue
#             # ─────────────────────────────────────────────────────────────────

#             for key, value in nlu.items():

#                 if key == "intent":
#                     continue

#                 if not value:
#                     continue

#                 if key == "time":
#                     # In reschedule_mode, skip time if date was also in this utterance
#                     if session.get("reschedule_mode") and nlu.get("date"):
#                         continue

#                     # DATE-ONLY GUARD: skip time when user said a date with no time
#                     # indicator. Prevents "April 3"→03:00, "next Friday"→05:00.
#                     _TIME_IND = ["am", "pm", "o'clock", "oclock", ":",
#                                  "morning", "afternoon", "evening", "night", "noon", "midnight"]
#                     _MONTHS   = ["january","february","march","april","may","june","july",
#                                  "august","september","october","november","december"]
#                     _WEEKDAYS = ["monday","tuesday","wednesday","thursday",
#                                  "friday","saturday","sunday"]
#                     _tl = text.lower()
#                     _has_time_ind  = any(ti in _tl for ti in _TIME_IND)
#                     _has_date_word = (
#                         any(m in _tl for m in _MONTHS) or
#                         any(d in _tl for d in _WEEKDAYS) or
#                         "tomorrow" in _tl or "next " in _tl
#                     )
#                     if _has_date_word and not _has_time_ind:
#                         continue

#                     parsed_time = dateparser.parse(str(value))

#                     if parsed_time:
#                         session["slots"]["time"] = parsed_time.strftime("%H:%M")

#                 else:
#                     if key == "date":
#                         # Normalize to YYYY-MM-DD immediately so downstream code
#                         # (confirm flow, normalize_datetime, availability handler)
#                         # never receives raw strings like "next Friday", "april 3".
#                         import re as _re_date
#                         from backend.nlu import normalize_relative_date as _nrd
#                         _raw = str(value)

#                         # ── FIX: if already YYYY-MM-DD, store as-is — never re-parse ──
#                         # nlu.py already called normalize_relative_date before returning
#                         # the value, so a clean ISO date must never be fed to dateparser
#                         # again (dateparser can flip day/month or add time-zone offsets).
#                         if _re_date.match(r"^\d{4}-\d{2}-\d{2}$", _raw):
#                             session["slots"]["date"] = _raw
#                         else:
#                             _normed = _nrd(_raw)
#                             if _normed and _normed != _raw:
#                                 # normalize_relative_date converted a relative expression
#                                 session["slots"]["date"] = _normed
#                             else:
#                                 # Last resort: let dateparser handle unusual formats
#                                 _dp = dateparser.parse(_raw)
#                                 session["slots"]["date"] = _dp.strftime("%Y-%m-%d") if _dp else _raw
#                     else:
#                         session["slots"][key] = value

#                 # Register email -> websocket mapping as soon as email is known
#                 if key == "email" and value:
#                     register_email(value, websocket)

#             # keep last detected intent in session for context packet
#             if nlu.get("intent"):
#                 session["last_intent"] = nlu["intent"]

#             # ── SUGGESTED DATE ACCEPTANCE ────────────────────────────────────
#             # If ALVA suggested a next-open date (e.g. "not open on Sunday,
#             # next available is 2026-03-30") and the user responds with any
#             # affirmative phrase — accept it regardless of NLU intent.
#             if session.get("suggested_next_date"):
#                 _YES_PHRASES = {
#                     "yes", "yeah", "yep", "yup", "sure", "okay", "ok",
#                     "alright", "fine", "go ahead", "proceed", "book it",
#                     "i like", "i'd like", "i would like", "like to book",
#                     "yes i like", "yes please", "please", "do it", "confirm",
#                     "that works", "sounds good", "perfect", "great",
#                 }
#                 _user_lower = text.lower().strip()
#                 _is_yes = (
#                     _user_lower in _YES_PHRASES
#                     or any(p in _user_lower for p in _YES_PHRASES)
#                     or nlu.get("intent") in ("confirm", "schedule")
#                 )
#                 if _is_yes:
#                     session["slots"]["date"] = session.pop("suggested_next_date")
#                     save_session(session_id, session)
#                     # fall through so normal booking flow continues with new date
#             # ─────────────────────────────────────────────────────────────────

#             # TC030: multi-intent — if the user combines schedule+confirm or
#             # reschedule+confirm in one utterance, save the secondary intent
#             # so it can be acted on after the primary is resolved.
#             _primary   = nlu.get("intent")
#             _secondary = None
#             _text_l    = text.lower()
#             if _primary == "reschedule" and "confirm" in _text_l:
#                 _secondary = "confirm"
#             elif _primary == "schedule" and "cancel" in _text_l:
#                 _secondary = "cancel"
#             if _secondary:
#                 session["pending_intent"] = _secondary
#             # Act on a previously stored pending_intent once primary is done
#             if not _secondary and session.get("pending_intent") and _primary not in (
#                 "reschedule", "schedule", "cancel"
#             ):
#                 nlu["intent"] = session.pop("pending_intent")

#             print("CURRENT SESSION SLOTS:", session["slots"])
#             save_session(session_id, session)

#             required = ["service", "date", "time", "name", "email"]

#             # ──────────────────────────────────────────────────────────────
#             # NO-CHANGES-NEEDED GUARD
#             # Catches replies like "I don't need any changes", "I'm fine",
#             # "keep it as is", "no changes", etc. — typically sent after a
#             # reminder message.  We must handle this BEFORE the slot-filling
#             # and intent-routing blocks so ALVA doesn't misroute it as a new
#             # booking and start asking for service/date/time.
#             # ──────────────────────────────────────────────────────────────
#             _NO_CHANGES_PHRASES = [
#                 "no changes", "no change", "don't need any changes",
#                 "i don't need any changes", "i don't need changes",
#                 "no need to change", "no need for changes",
#                 "keep it", "keep it as is", "keep the appointment",
#                 "i'm fine", "im fine", "i am fine", "all good",
#                 "that's fine", "that's okay", "that's ok",
#                 "i'm good", "im good", "i am good",
#                 "no reschedule", "no cancel", "not cancel",
#                 "i don't need reschedule", "i don't want to reschedule",
#                 "i don't need to cancel", "i don't want to cancel",
#                 "i want to confirm", "just confirming", "just confirm",
#                 "everything is fine", "everything's fine",
#                 "appointment is fine", "appointment's fine",
#                 # ASR mis-transcription variants ("changes" → "channel", "chains", etc.)
#                 "no channel", "don't need any channel", "i don't need any channel",
#                 "no chains", "don't need any chains", "no chance", "no chances",
#                 "don't need any chance", "i don't need any chance",
#                 # Additional natural phrasings
#                 "no need", "not needed", "not required",
#                 "i'm happy with", "im happy with", "happy with my appointment",
#                 "no reschedule or cancellation", "no reschedule or cancel",
#                 "i don't need any reschedule", "i don't need reschedule or cancellation",
#                 "don't need reschedule", "don't need cancellation",
#                 "don't need any reschedule", "don't need any cancellation",
#             ]
#             _nc_lower = text.lower().strip()
#             _is_no_changes = any(phrase in _nc_lower for phrase in _NO_CHANGES_PHRASES)

#             # Also catch when user has an existing CONFIRMED/RESCHEDULED appointment
#             # and NLU finds no actionable intent — they're just acknowledging a reminder
#             _has_active_appt = False
#             _nc_email = session.get("feedback_email") or session["slots"].get("email")
#             if _nc_email:
#                 try:
#                     _nc_appt = get_last_appointment_by_email(_nc_email)
#                     if _nc_appt and _nc_appt.get("state") in ("CONFIRMED", "RESCHEDULED"):
#                         _has_active_appt = True
#                 except Exception:
#                     pass

#             if _is_no_changes or (
#                 _has_active_appt
#                 and nlu.get("intent") in ("unknown", None)
#                 and not any(session["slots"].get(k) for k in ["service", "date", "time"])
#                 and not session.get("reschedule_mode")
#                 and not session.get("appointment_saved")
#             ):
#                 _nc_name = session["slots"].get("name", "")
#                 _nc_greet = f" {_nc_name}," if _nc_name else ","
#                 reply = (
#                     f"Understood{_nc_greet} your appointment remains as scheduled. "
#                     f"Have a wonderful day!"
#                 )
#                 log_turn(_call_id, "alva", reply)
#                 _turn_latency_ms = _analytics_time.monotonic() * 1000 - _turn_start_ms
#                 record_latency(_turn_latency_ms, call_id=_call_id)
#                 await websocket.send_json({
#                     "type":  "assistant_reply",
#                     "text":  reply,
#                     "state": state_machine.get_state(),
#                 })
#                 continue
#             # ──────────────────────────────────────────────────────────────

#             # ---------------------------
#             # CHECK AVAILABILITY
#             # ---------------------------
#             # Handled globally above (after NLU) — no duplicate block needed here.


#             # ---------------------------
#             # MOVE TO TENTATIVE
#             # ---------------------------

#             if state_machine.get_state() == "INQUIRY" and not session.get("reschedule_mode"):

#                 if any(session["slots"].get(k) for k in required):

#                     state_machine.transition(
#                         "TENTATIVE",
#                         metadata={"reason": "user_provided_details"}
#                     )
#                     record_state_transition(appointment_id, "INQUIRY", "TENTATIVE", _call_id)
#                     update_fsm_state(session_id, "TENTATIVE")
#             # ---------------------------

#             # ---------------------------
#             # CONFIRM ACTION
#             # ---------------------------
#             if nlu.get("intent") == "confirm":

#                 #  suggested_next_date already handled above before intent routing
#                 # (kept here as safety fallback in case it wasn't consumed)
#                 if session.get("suggested_next_date"):
#                     session["slots"]["date"] = session.pop("suggested_next_date")
#                     save_session(session_id, session)
#                     # Fall through so normal booking flow continues with new date

#                 # cancel confirmation
#                 if session.get("cancel_confirm"):

#                     email = session["slots"].get("email")
#                     appointments = get_all_appointments()

#                     for a in appointments:

#                         if a["email"] == email and a["state"] in ["CONFIRMED", "RESCHEDULED"]:

#                             if a.get("google_event_id"):
#                                 try:
#                                     delete_event(a["google_event_id"])
#                                 except Exception as e:
#                                     print("Calendar delete skipped:", e)

#                             update_appointment_status(a["id"], "CANCELLED")

#                             session["cancel_confirm"] = False
#                             save_session(session_id, session)

#                             # ── Real-time broadcast ─────────────────────────
#                             try:
#                                 await broadcast_event("appointment_updated", {
#                                     "id":     a["id"],
#                                     "status": "CANCELLED",
#                                     "source": "voice_assistant",
#                                 })
#                             except Exception as _be:
#                                 print(f"[main] broadcast cancel failed: {_be}")
#                             # ────────────────────────────────────────────────

#                             _c_name = session["slots"].get("name", "")
#                             _c_farewell = f" {_c_name}," if _c_name else ","
#                             await websocket.send_json({
#                                 "type": "assistant_reply",
#                                 "text": (
#                                     f"Your appointment has been successfully cancelled. "
#                                     f"Thank you{_c_farewell} we hope to see you again soon. "
#                                     f"Take care and have a wonderful day. Goodbye!"
#                                 ),
#                                 "state": state_machine.get_state(),
#                                 "session_end": True,
#                                 "mode": "cancel_done",
#                             })
#                             _call_outcome = "success"
#                             end_transcript(_call_id)
#                             record_call_outcome(_call_id, _call_outcome)
#                             clear_session(session_id)

#                             continue

#             # booking confirmation (only if not rescheduling)
#             if nlu.get("intent") == "confirm" and not session.get("reschedule_mode"):

#                 if all(session["slots"].get(k) for k in required):

#                     state_machine.transition(
#                         "CONFIRMED",
#                         metadata={"reason": "user_confirmed"}
#                     )
                    
#                     record_state_transition(appointment_id, "TENTATIVE", "CONFIRMED", _call_id)
#                     update_fsm_state(session_id, "CONFIRMED")
#             # ---------------------------

#             if state_machine.get_state() == "CONFIRMED" and not session.get("appointment_saved"):

#                 name = session["slots"].get("name")
#                 email = session["slots"].get("email")
#                 service = session["slots"].get("service")
#                 date = session["slots"].get("date")
#                 time = session["slots"].get("time")

#                 # Safe date parsing — normalize relative strings first, then guard None
#                 from backend.nlu import normalize_relative_date as _nrd2
#                 _date_clean = _nrd2(date) or date
#                 parsed_date = dateparser.parse(_date_clean)
#                 if not parsed_date:
#                     session["slots"].pop("date", None)
#                     session["readback_done"] = False
#                     save_session(session_id, session)
#                     await websocket.send_json({
#                         "type": "assistant_reply",
#                         "text": "I had trouble reading that date. Could you please say the date again?",
#                         "state": state_machine.get_state()
#                     })
#                     continue
#                 formatted_date = parsed_date.strftime("%Y-%m-%d")

#                 # Safe time parsing — guard None
#                 _time_obj = dateparser.parse(time) if time else None
#                 if not _time_obj:
#                     session["slots"].pop("time", None)
#                     session["readback_done"] = False
#                     save_session(session_id, session)
#                     await websocket.send_json({
#                         "type": "assistant_reply",
#                         "text": "I had trouble reading that time. What time would you prefer?",
#                         "state": state_machine.get_state()
#                     })
#                     continue
#                 parsed_time = _time_obj.strftime("%H:%M:%S")

#                 if is_doctor_on_leave(formatted_date):

#                     await websocket.send_json({
#                         "type": "assistant_reply",
#                         "text": "Doctor is on leave that day. Please choose another date.",
#                         "state": state_machine.get_state()
#                     })

#                     continue

#                 # TC064 / TC066: block Sundays and holidays before conflict check
#                 slots_check = generate_available_slots(formatted_date)
#                 if isinstance(slots_check, dict) and "error" in slots_check:
#                     reply = slots_check["error"]
#                     next_open = slots_check.get("next_open_date")
#                     if next_open:
#                         reply += f" Would you like to book on {next_open} instead?"
#                         session["suggested_next_date"] = next_open
#                         save_session(session_id, session)
#                     await websocket.send_json({
#                         "type": "assistant_reply",
#                         "text": reply,
#                         "state": state_machine.get_state()
#                     })
#                     continue

#                 conflict = check_doctor_time_conflict(
#                     formatted_date,
#                     parsed_time
#                 )

#                 if conflict == "BUSY":

#                     slots = generate_available_slots(formatted_date)

#                     reply = f"Doctor is busy at that time. Available slots are {', '.join(slots)}"

#                     await websocket.send_json({
#                         "type": "assistant_reply",
#                         "text": reply,
#                         "state": state_machine.get_state()
#                     })

#                     continue


#                 normalized_datetime = normalize_datetime(date, time)
               
#                 # 🚫 Prevent past booking
#                 if normalized_datetime == "PAST_TIME":

#                     await websocket.send_json({
#                         "type": "assistant_reply",
#                         "text": "You cannot book past date or time. Please choose a future slot.",
#                         "state": state_machine.get_state()
#                     })

#                     continue

#                 start_dt = datetime.strptime(
#                     normalized_datetime,
#                     "%Y-%m-%d %H:%M:%S"
#                 )

#                 # 🚫 Block bookings outside business hours (9am–6pm)
#                 from backend.google_calendar import BUSINESS_START, BUSINESS_END
#                 if start_dt.hour < BUSINESS_START or start_dt.hour >= BUSINESS_END:
#                     slots = generate_available_slots(formatted_date)
#                     slots_hint = f" Available slots are: {', '.join(slots)}." if isinstance(slots, list) and slots else ""
#                     session["slots"].pop("time", None)
#                     save_session(session_id, session)
#                     await websocket.send_json({
#                         "type": "assistant_reply",
#                         "text": f"Appointments are only available between {BUSINESS_START}am and {BUSINESS_END - 12}pm.{slots_hint} What time works for you?",
#                         "state": state_machine.get_state()
#                     })
#                     continue

#                 end_dt = start_dt + timedelta(hours=1)

#                 # log calendar errors
#                 try:
#                     event_id = create_event(
#                         start_datetime=start_dt.isoformat(),
#                         # end_datetime=end_dt.isoformat(),
#                         service=service,
#                         summary=f"{service}-{name}",
#                         description="Booked via ALVA",
#                         attendee_email=email
#                     )
#                 except Exception as _cal_err:
#                     log_error(_call_id, "calendar", "failure",
#                               detail=str(_cal_err), recovery_action="appointment_saved_without_event")
#                     event_id = None

#                 create_appointment(
#                     name=name,
#                     email=email,
#                     service=service,
#                     date_time=normalized_datetime,
#                     state="CONFIRMED",
#                     google_event_id=event_id,
#                     previous_appointment_id=session.get("previous_appointment_id")
#                 )

#                 session["appointment_saved"] = True
#                 session.pop("previous_appointment_id", None)   # TC083: clear after use
#                 # session["slots"] = {}  # clear slots after booking
#                 save_session(session_id, session)

#                 # ── Real-time broadcast: appointment created ─────────────────
#                 try:
#                     await broadcast_event("appointment_created", {
#                         "name":     name,
#                         "email":    email,
#                         "service":  service,
#                         "date_time": normalized_datetime,
#                         "state":    "CONFIRMED",
#                         "source":   "voice_assistant",
#                     })
#                 except Exception as _be:
#                     print(f"[main] broadcast appointment_created failed: {_be}")
#                 # ──────────────────────────────────────────────────────────────

#                 # ── Booking success: confirmation + warm farewell + session end ──
#                 _booked_name    = name or "there"
#                 _booked_service = service or "appointment"
#                 _booked_dt      = normalized_datetime[:16]   # "YYYY-MM-DD HH:MM"
#                 _booked_email   = email

#                 reply = (
#                     f"Your {_booked_service} appointment is confirmed for {_booked_dt}. "
#                     f"Thank you, {_booked_name}! We look forward to seeing you. "
#                     f"Take care and have a wonderful day. Goodbye!"
#                 )

#                 log_turn(_call_id, "alva", reply)
#                 _turn_latency_ms = _analytics_time.monotonic() * 1000 - _turn_start_ms
#                 record_latency(_turn_latency_ms, call_id=_call_id)

#                 await websocket.send_json({
#                     "type":        "assistant_reply",
#                     "text":        reply,
#                     "state":       state_machine.get_state(),
#                     "session_end": True,          # frontend can close the UI / mic
#                     "mode":        "booking_done",
#                 })

#                 # Mark call as successful and end transcript
#                 _call_outcome = "success"
#                 end_transcript(_call_id)
#                 record_call_outcome(_call_id, _call_outcome)
#                 clear_session(session_id)

#                 continue


#             # ---------------------------
#             # CANCEL APPOINTMENT
#             # ---------------------------

#             if nlu.get("intent") == "cancel":

#                 if not session.get("cancel_confirm"):

#                     session["cancel_confirm"] = True
#                     save_session(session_id, session)

#                     await websocket.send_json({
#                         "type": "assistant_reply",
#                         "text": "Are you sure you want to cancel your appointment?",
#                         "state": state_machine.get_state()
#                     })

#                     continue

#                 email = session.get("feedback_email") or session["slots"].get("email")

#                 appointment = get_last_appointment_by_email(email)

#                 if not appointment:

#                     reply = "No active appointment found to cancel."

#                 else:

#                     if appointment.get("google_event_id"):
#                         try:
#                             delete_event(appointment["google_event_id"])
#                         except Exception as e:
#                             print("Calendar delete skipped:", e)

#                     update_appointment_status(appointment["id"], "CANCELLED")

#                     session["cancel_confirm"] = False
#                     save_session(session_id, session)

#                     # ── Real-time broadcast ─────────────────────────────────
#                     try:
#                         await broadcast_event("appointment_updated", {
#                             "id":     appointment["id"],
#                             "status": "CANCELLED",
#                             "source": "voice_assistant",
#                         })
#                     except Exception as _be:
#                         print(f"[main] broadcast direct-cancel failed: {_be}")
#                     # ────────────────────────────────────────────────────────

#                     _dc_name = session["slots"].get("name", "")
#                     _dc_farewell = f" {_dc_name}," if _dc_name else ","
#                     reply = (
#                         f"Your appointment has been successfully cancelled. "
#                         f"Thank you{_dc_farewell} we hope to see you again soon. "
#                         f"Take care and have a wonderful day. Goodbye!"
#                     )

#                 await websocket.send_json({
#                     "type": "assistant_reply",
#                     "text": reply,
#                     "state": state_machine.get_state(),
#                     "session_end": True,
#                     "mode": "cancel_done",
#                 })
#                 _call_outcome = "success"
#                 end_transcript(_call_id)
#                 record_call_outcome(_call_id, _call_outcome)
#                 clear_session(session_id)

#                 continue


#             # ---------------------------
#             # RESCHEDULE REQUEST
#             # ---------------------------

#             if nlu.get("intent") == "reschedule":

#                 email = session.get("feedback_email") or session["slots"].get("email")
#                 appointment = None

#                 if email:
#                     appointment = get_last_appointment_by_email(email)

#                 # No email yet — ask for it
#                 if not email:
#                     session["reschedule_mode"] = True
#                     session["slots"].pop("date", None)
#                     session["slots"].pop("time", None)
#                     save_session(session_id, session)
#                     from backend.dialogue_manager import _llm_reschedule_reply
#                     await websocket.send_json({
#                         "type": "assistant_reply",
#                         "text": _llm_reschedule_reply("ASK_EMAIL"),
#                         "state": state_machine.get_state()
#                     })
#                     continue

#                 # Email known but no appointment found — Bug #1 fix
#                 if not appointment:
#                     session["reschedule_mode"] = False
#                     save_session(session_id, session)
#                     from backend.dialogue_manager import _llm_reschedule_reply
#                     await websocket.send_json({
#                         "type": "assistant_reply",
#                         "text": _llm_reschedule_reply("NO_APPT"),
#                         "state": state_machine.get_state()
#                     })
#                     continue

#                 # ✅ Appointment found — enter reschedule flow
#                 session["reschedule_mode"] = True
#                 session["slots"].pop("date", None)
#                 session["slots"].pop("time", None)
#                 save_session(session_id, session)
#                 from backend.dialogue_manager import _llm_reschedule_reply
#                 await websocket.send_json({
#                     "type": "assistant_reply",
#                     "text": _llm_reschedule_reply("ASK_DATE"),
#                     "state": state_machine.get_state()
#                 })
#                 continue

#             # ---------------------------
#             # RESCHEDULE FLOW
#             # ---------------------------

#             if session.get("reschedule_mode"):

#                 # ── Early exit: user changed their mind or wants to confirm ────
#                 _NO_RESCHEDULE_PHRASES = {
#                     "no", "nope", "don't need", "don't want", "cancel reschedule",
#                     "forget it", "never mind", "nevermind", "skip", "stop",
#                     "i don't need reschedule", "i don't want to reschedule",
#                     "no reschedule", "not reschedule", "i changed my mind",
#                     # cancellation variants
#                     "no cancellation", "no cancel", "not cancel",
#                     "don't need cancellation", "don't need any cancellation",
#                     "i don't need any cancellation", "i don't need to cancel",
#                     # combined reschedule + cancellation phrases
#                     "no reschedule or cancellation", "no reschedule or cancel",
#                     "don't need reschedule or cancellation",
#                     "i don't need reschedule or cancellation",
#                     "i don't need any reschedule or cancellation",
#                     "no changes needed", "no changes", "no change",
#                     # ASR mis-transcription variants
#                     "no channel", "don't need any channel",
#                 }
#                 _rs_text_lower = text.lower().strip()
#                 _user_wants_exit_reschedule = (
#                     _rs_text_lower in _NO_RESCHEDULE_PHRASES
#                     or any(p in _rs_text_lower for p in _NO_RESCHEDULE_PHRASES)
#                 )
#                 _user_wants_confirm_instead = (
#                     not session.get("reschedule_awaiting_confirm")  # let handle_reschedule_dialogue handle yes/no during confirm step
#                     and (
#                         nlu.get("intent") == "confirm"
#                         or _rs_text_lower in {"confirm", "yes", "okay", "ok", "proceed", "go ahead",
#                                               "book it", "that's fine", "sounds good", "correct",
#                                               "that's correct", "yes confirm", "keep it"}
#                     )
#                 )
#                 if _user_wants_exit_reschedule or _user_wants_confirm_instead:
#                     session["reschedule_mode"] = False
#                     session["slots"].pop("date", None)
#                     session["slots"].pop("time", None)
#                     save_session(session_id, session)
#                     if _user_wants_confirm_instead:
#                         # Re-route as confirm so the booking flow handles it
#                         nlu["intent"] = "confirm"
#                         # Fall through to confirm handling below
#                     else:
#                         from backend.dialogue_manager import _llm_reschedule_reply
#                         reply = _llm_reschedule_reply("CANCEL")
#                         log_turn(_call_id, "alva", reply)
#                         await websocket.send_json({
#                             "type": "assistant_reply",
#                             "text": reply,
#                             "state": state_machine.get_state(),
#                         })
#                         continue

#                 # ── Step 0: Need email to look up appointment ─────────────────
#                 _rs_email = session.get("feedback_email") or session["slots"].get("email")
#                 if not _rs_email:
#                     from backend.dialogue_manager import _llm_reschedule_reply
#                     await websocket.send_json({
#                         "type": "assistant_reply",
#                         "text": _llm_reschedule_reply("ASK_EMAIL"),
#                         "state": state_machine.get_state()
#                     })
#                     continue

#                 # ── Steps 1-3: date collection → time collection → confirm ───
#                 # All dialogue logic lives in dialogue_manager.handle_reschedule_dialogue
#                 # When ask_time is returned, also show available slots from calendar.
#                 _rs_result = handle_reschedule_dialogue(session, text, nlu)
#                 save_session(session_id, session)

#                 if _rs_result["action"] == "ask_time":
#                     _rs_date_val = session["slots"].get("date")
#                     _rs_base_reply = _rs_result["reply"]
#                     if _rs_date_val:
#                         try:
#                             import re as _re_rs
#                             _rs_fmt_date = _rs_date_val if _re_rs.match(r"^\d{4}-\d{2}-\d{2}$", str(_rs_date_val)) else dateparser.parse(_rs_date_val).strftime("%Y-%m-%d")
#                             _rs_avail = generate_available_slots(_rs_fmt_date)
#                             if isinstance(_rs_avail, dict) and "error" in _rs_avail:
#                                 _rs_base_reply = _rs_avail["error"]
#                                 _rs_next = _rs_avail.get("next_open_date")
#                                 if _rs_next:
#                                     _rs_base_reply += f" Would you like to reschedule to {_rs_next} instead?"
#                                     session["suggested_next_date"] = _rs_next
#                                     save_session(session_id, session)
#                             elif not _rs_avail:
#                                 _rs_base_reply = "There are no available slots on that date. Please choose another date."
#                                 session["slots"].pop("date", None)
#                                 save_session(session_id, session)
#                             else:
#                                 # Pass real slots to LLM so it generates ONE reply using them
#                                 from backend.dialogue_manager import _llm_reschedule_reply
#                                 _rs_base_reply = _llm_reschedule_reply(
#                                     "ASK_TIME",
#                                     {"new_date": _rs_fmt_date, "available_slots": ", ".join(_rs_avail)}
#                                 )
#                         except Exception as _rs_err:
#                             print(f"[main] reschedule slot lookup error: {_rs_err}")
#                     await websocket.send_json({
#                         "type": "assistant_reply",
#                         "text": _rs_base_reply,
#                         "state": state_machine.get_state()
#                     })
#                     continue

#                 if _rs_result["action"] in ("ask_date", "confirm"):
#                     await websocket.send_json({
#                         "type": "assistant_reply",
#                         "text": _rs_result["reply"],
#                         "state": state_machine.get_state()
#                     })
#                     continue

#                 # action == "save" — proceed to DB/calendar save
#                 date = _rs_result["date"]
#                 time = _rs_result["time"]

#                 if not date or not time:
#                     from backend.dialogue_manager import _llm_reschedule_reply
#                     await websocket.send_json({
#                         "type": "assistant_reply",
#                         "text": _llm_reschedule_reply("ASK_DATE"),
#                         "state": state_machine.get_state()
#                     })
#                     session["slots"].pop("date", None)
#                     session["slots"].pop("time", None)
#                     save_session(session_id, session)
#                     continue

#                 email = session.get("feedback_email") or session["slots"].get("email")
#                 appointment = get_last_appointment_by_email(email) if email else None

#                 if not appointment:
#                     await websocket.send_json({
#                         "type": "assistant_reply",
#                         "text": "No active appointment found to reschedule. Please book a new appointment.",
#                         "state": state_machine.get_state()
#                     })
#                     session["reschedule_mode"] = False
#                     save_session(session_id, session)
#                     continue

#                 normalized_datetime = normalize_datetime(date, time)

#                 if normalized_datetime == "PAST_TIME":
#                     # Clear time so patient picks again; keep date
#                     session["slots"].pop("time", None)
#                     session["reschedule_awaiting_confirm"] = False
#                     save_session(session_id, session)
#                     await websocket.send_json({
#                         "type": "assistant_reply",
#                         "text": "That time has already passed. Please choose a future time slot.",
#                         "state": state_machine.get_state()
#                     })
#                     continue

#                 start_dt = datetime.strptime(normalized_datetime, "%Y-%m-%d %H:%M:%S")
#                 _rs_save_date_str = start_dt.strftime("%Y-%m-%d")

#                 # Bug #4 fix — doctor leave check (missing from original)
#                 if is_doctor_on_leave(_rs_save_date_str):
#                     session["slots"].pop("date", None)
#                     session["slots"].pop("time", None)
#                     session["reschedule_awaiting_confirm"] = False
#                     save_session(session_id, session)
#                     await websocket.send_json({
#                         "type": "assistant_reply",
#                         "text": "I'm sorry, the doctor is on leave that day. Please choose a different date.",
#                         "state": state_machine.get_state()
#                     })
#                     continue

#                 # Bug #4 fix — closed day / holiday check (missing from original)
#                 _rs_open_check = generate_available_slots(_rs_save_date_str)
#                 if isinstance(_rs_open_check, dict) and "error" in _rs_open_check:
#                     session["slots"].pop("date", None)
#                     session["slots"].pop("time", None)
#                     session["reschedule_awaiting_confirm"] = False
#                     _rs_err_reply = _rs_open_check["error"]
#                     _rs_next_open = _rs_open_check.get("next_open_date")
#                     if _rs_next_open:
#                         _rs_err_reply += f" The next available date is {_rs_next_open}. Would you like to reschedule to that date?"
#                         session["suggested_next_date"] = _rs_next_open
#                     save_session(session_id, session)
#                     await websocket.send_json({
#                         "type": "assistant_reply",
#                         "text": _rs_err_reply,
#                         "state": state_machine.get_state()
#                     })
#                     continue

#                 # 🚫 Block reschedule outside business hours (9am–6pm)
#                 from backend.google_calendar import BUSINESS_START, BUSINESS_END
#                 if start_dt.hour < BUSINESS_START or start_dt.hour >= BUSINESS_END:
#                     _rs_slots_bh = generate_available_slots(_rs_save_date_str)
#                     _rs_hint_bh = f" Available slots: {', '.join(_rs_slots_bh)}." if isinstance(_rs_slots_bh, list) and _rs_slots_bh else ""
#                     session["slots"].pop("time", None)
#                     session["reschedule_awaiting_confirm"] = False
#                     save_session(session_id, session)
#                     await websocket.send_json({
#                         "type": "assistant_reply",
#                         "text": f"Appointments are only available between {BUSINESS_START}am and {BUSINESS_END - 12}pm.{_rs_hint_bh} What time works for you?",
#                         "state": state_machine.get_state()
#                     })
#                     continue

#                 if appointment.get("google_event_id"):
#                     try:
#                         delete_event(appointment["google_event_id"])
#                     except Exception as e:
#                         print("Calendar delete skipped:", e)

#                 # log calendar errors on reschedule
#                 try:
#                     event_id = create_event(
#                         start_datetime=start_dt.isoformat(),
#                         service=appointment["service"],
#                         summary=f"{appointment['service']}-{appointment['name']}",
#                         description="Rescheduled via ALVA",
#                         attendee_email=email
#                     )
#                 except Exception as _cal_err:
#                     log_error(_call_id, "calendar", "failure",
#                               detail=str(_cal_err), recovery_action="reschedule_saved_without_event")
#                     event_id = None

#                 update_appointment_datetime(appointment["id"], normalized_datetime)
#                 update_google_event_id(appointment["id"], event_id)
#                 update_appointment_status(appointment["id"], "RESCHEDULED")

#                 # ── Real-time broadcast ─────────────────────────────────
#                 try:
#                     await broadcast_event("appointment_updated", {
#                         "id":        appointment["id"],
#                         "status":    "RESCHEDULED",
#                         "date_time": normalized_datetime,
#                         "source":    "voice_assistant",
#                     })
#                 except Exception as _be:
#                     print(f"[main] broadcast reschedule failed: {_be}")
#                 # ────────────────────────────────────────────────────────

#                 # Bug #3 fix — record the ACTUAL previous FSM state, not hardcoded "CONFIRMED"
#                 _prev_fsm_state = state_machine.get_state()
#                 state_machine.transition(
#                     "RESCHEDULED",
#                     metadata={"reason": "user_rescheduled"}
#                 )
#                 # TC089 — use real previous state so re-reschedule logs correctly
#                 record_state_transition(appointment_id, _prev_fsm_state, "RESCHEDULED", _call_id)
#                 update_fsm_state(session_id, "RESCHEDULED")

#                 session["reschedule_mode"] = False
#                 save_session(session_id, session)

#                 _rs_name = session["slots"].get("name", "")
#                 _farewell_name = f" {_rs_name}," if _rs_name else ","
#                 await websocket.send_json({
#                     "type": "assistant_reply",
#                     "text": (
#                         f"Done! Your appointment has been rescheduled to {normalized_datetime[:16]}. "
#                         f"A confirmation will be sent to your email. "
#                         f"Thank you{_farewell_name} have a wonderful day. Take care and stay healthy. Goodbye!"
#                     ),
#                     "state": state_machine.get_state(),
#                     "mode": "reschedule_done",
#                     "session_end": True,
#                 })
#                 _call_outcome = "success"
#                 end_transcript(_call_id)
#                 record_call_outcome(_call_id, _call_outcome)
#                 clear_session(session_id)
#                 continue
#             # ---------------------------

#             # Guard: never let the generic AI handle reschedule turns.
#             if session.get("reschedule_mode"):
#                 from backend.dialogue_manager import _llm_reschedule_reply
#                 _rs_date = session["slots"].get("date")
#                 _rs_text = _llm_reschedule_reply("ASK_DATE") if not _rs_date else _llm_reschedule_reply("ASK_TIME", {"new_date": _rs_date})
#                 await websocket.send_json({"type": "assistant_reply", "text": _rs_text, "state": state_machine.get_state()})
#                 continue

#             # TC053: if all slots filled and readback not yet done, do readback
#             _all_slots_ready = all(session["slots"].get(k) for k in ["service", "date", "time", "name", "email"])
#             if _all_slots_ready and not session.get("readback_done") and nlu.get("intent") not in ("confirm",):
#                 reply = build_readback(session["slots"])
#                 session["readback_done"] = True
#                 save_session(session_id, session)
#                 reset_clarif_count(session)
#                 log_turn(_call_id, "alva", reply)
#                 _turn_latency_ms = _analytics_time.monotonic() * 1000 - _turn_start_ms
#                 record_latency(_turn_latency_ms, call_id=_call_id)
#                 await websocket.send_json({
#                     "type":  "assistant_reply",
#                     "text":  reply,
#                     "state": state_machine.get_state(),
#                 })
#                 continue


#             # TC048: if a slot is missing, ask for it directly.
#             # Do NOT short-circuit on "greeting" intent — let generate_reply() handle
#             # greetings naturally so ALVA says hello before asking for slots.
#             _missing_prompt = get_missing_slot_prompt(session["slots"], session)
#             _any_slot_filled = any(session["slots"].get(k) for k in ["service","date","time","name","email"])
#             if _missing_prompt and nlu.get("intent") in (None, "unknown") and _any_slot_filled:
#                 # TC049: guard against infinite clarification loops
#                 _count = increment_clarif_count(session)
#                 save_session(session_id, session)
#                 if clarif_limit_reached(session):
#                     reset_clarif_count(session)
#                     save_session(session_id, session)
#                     result = handle_escalation(
#                         session=session,
#                         call_id=session_id,
#                         reason=REASON_EXPLICIT,
#                         appointment_state=state_machine.get_state(),
#                         extra_log_data={"trigger": "clarif_loop_limit"},
#                     )
#                     if result["escalated"]:
#                         room = create_room(session_id, websocket, result["context_packet"])
#                         session["handoff_room_id"] = room.room_id
#                         _call_outcome = "escalated"
#                     save_session(session_id, session)
#                     await websocket.send_json({
#                         "type":      "assistant_reply",
#                         "text":      result["reply"],
#                         "state":     state_machine.get_state(),
#                         "mode":      "human_handoff",
#                         "escalated": result["escalated"],
#                         "no_agent":  result["no_agent"],
#                         "room_id":   session.get("handoff_room_id"),
#                     })
#                     continue
#                 reply = _missing_prompt
#             else:
#                 reset_clarif_count(session)
#                 save_session(session_id, session)
#                 reply = generate_reply(session, text)

#             #  log ALVA reply ───────────────────────────────
#             log_turn(_call_id, "alva", reply)
#             #  record end-to-end turn latency ──────────────
#             _turn_latency_ms = _analytics_time.monotonic() * 1000 - _turn_start_ms
#             record_latency(_turn_latency_ms, call_id=_call_id)
#             # ───────────────────────────────────────────────────────

#             await websocket.send_json({
#                 "type": "assistant_reply",
#                 "text": reply,
#                 "state": state_machine.get_state(),
#             })


#     except WebSocketDisconnect:
#         #  finalise analytics on disconnect ────
#         unregister_websocket(websocket)
#         end_transcript(_call_id)
#         record_call_outcome(_call_id, _call_outcome)
#         # TC058: clear session only when call reached a terminal state.
#         # TC042: do NOT clear during mid-call reconnects so session survives.
#         _terminal_states = {"CONFIRMED", "COMPLETED", "CANCELLED", "RESCHEDULED", "NO_SHOW"}
#         if state_machine.get_state() in _terminal_states:
#             clear_session(session_id)
#         # if session ended mid-booking, record drop-off stage
#         _session_final = get_session(session_id)
#         _slots_final   = _session_final.get("slots", {})
#         _fsm_final     = state_machine.get_state()
#         if _fsm_final not in ("CONFIRMED", "COMPLETED", "CANCELLED", "RESCHEDULED"):
#             _missing = [k for k in ["service","date","time","name","email"]
#                         if not _slots_final.get(k)]
#             _stage = f"collecting_{_missing[0]}" if _missing else "confirmation"
#             record_dropoff(_call_id, _stage)
#         # ──────────────────────────────────────────────────────────
#         print("Client disconnected:", session_id)






































































from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from backend.socket_manager import (
    connections, register_email, unregister_websocket,
    broadcast_event, register_dashboard, unregister_dashboard,
)
from backend.session_store import get_session, save_session, clear_session, update_fsm_state, increment_total_calls, get_total_calls
from backend.nlu import extract_nlu
from backend.dialogue_manager import generate_reply, feedback, noshow_dialogue, get_missing_slot_prompt, increment_clarif_count, reset_clarif_count, clarif_limit_reached, build_readback, get_silence_reply, handle_reschedule_dialogue
from backend.db import get_last_appointment_by_email

from backend.db import (
    create_appointment,
    check_doctor_time_conflict,
    update_appointment_status,
    get_all_appointments,
    update_appointment_datetime,
    update_google_event_id,
    is_doctor_on_leave,
    save_feedback,
    save_noshow_reason,
    get_noshow_appointments,
    save_feedback_score,
    fix_invalid_future_statuses,
)

from backend.fsm import AppointmentStateMachine
from backend.google_calendar import (
    create_event,
    delete_event,
    generate_available_slots
)

from backend.doctor_routes import router as doctor_router
from backend.escalation import (
    is_explicit_human_request,
    is_out_of_scope,
    track_asr_confidence,
    handle_escalation,
    get_escalation_kpi,
    get_escalation_log,
    get_human_queue,
    set_available_agents,
    REASON_EXPLICIT,
    REASON_LOW_CONFIDENCE,
    REASON_OUT_OF_SCOPE,
)
from backend.handoff_room import create_room, get_room, get_all_rooms
import uuid
import dateparser
from datetime import datetime, timedelta

# ── Analytics module ──────────────────────────────────
from backend.analytics_routes import router as analytics_router
from backend.analytics import (
    record_call_outcome,
    record_state_transition,
    record_dropoff,
    record_latency,
    start_transcript,
    log_turn,
    end_transcript,
    log_error,
)
import time as _analytics_time
# ───────────────────────────────────────────────────────────────────


app = FastAPI() 


# ──────────────────────────────────────────────────
# TC043: Tentative appointment expiry background task
# Runs every 60 s; cancels TENTATIVE appointments
# older than 30 minutes that were never confirmed.
# ──────────────────────────────────────────────────
import asyncio as _asyncio
from datetime import timezone as _tz

async def _expire_tentative_appointments():
    """TC043: Periodically expire stale TENTATIVE appointments."""
    while True:
        await _asyncio.sleep(60)
        try:
            from backend.db import get_all_appointments, update_appointment_status
            now = datetime.utcnow()
            for appt in get_all_appointments():
                if appt.get("state") != "TENTATIVE":
                    continue
                created = appt.get("created_at") or appt.get("date_time")
                if not created:
                    continue
                if isinstance(created, str):
                    created = datetime.fromisoformat(created.replace("Z", ""))
                age_minutes = (now - created).total_seconds() / 60
                if age_minutes > 30:
                    update_appointment_status(appt["id"], "CANCELLED")
                    print(f"[TC043] Expired TENTATIVE appointment id={appt['id']}")
        except Exception as _e:
            print(f"[TC043] Expiry task error: {_e}")


@app.on_event("startup")
async def _startup_tasks():
    """TC043: Launch background jobs on server start."""
    _asyncio.create_task(_expire_tentative_appointments())
    # Auto-fix: reset any future appointments wrongly marked COMPLETED/NO_SHOW -> CONFIRMED
    try:
        fix_invalid_future_statuses()
    except Exception as _fe:
        print(f"[startup] fix_invalid_future_statuses error: {_fe}")


# ── CORS: allow doctor dashboard on :9005 to call API on :9001 ──
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:9005"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static", StaticFiles(directory="frontend"), name="frontend")
app.include_router(doctor_router)
app.include_router(analytics_router)  


# ──────────────────────────────────────────────────
# ESCALATION REST ENDPOINTS 
# ──────────────────────────────────────────────────

@app.get("/escalation/log")
def escalation_log_endpoint():
    """Return full escalation log with reason, timestamp, call_id."""
    return get_escalation_log()


@app.get("/escalation/kpi")
def escalation_kpi_endpoint(override_total_calls: int = None):
    """
    Return escalation rate KPI.
    Uses the live session counter automatically.
    Pass override_total_calls to supply a manual denominator (e.g. for testing).
    """
    denominator = override_total_calls if override_total_calls is not None else get_total_calls()
    return get_escalation_kpi(denominator)


@app.get("/escalation/queue")
def escalation_queue_endpoint():
    """Return human agent queue with full context packets."""
    return get_human_queue()


@app.post("/escalation/agents")
def set_agents_endpoint(count: int):
    """Set available human agent count (0 = simulate no-agent scenario)."""
    set_available_agents(count)
    return {"available_agents": count}


@app.get("/escalation/rooms")
def escalation_rooms_endpoint():
    """Return all active handoff rooms (for agent dashboard)."""
    return get_all_rooms()


# ──────────────────────────────────────────────────
# ASR CONFIDENCE TRACKING (TC076 — dashboard metrics)
# In-memory log of every ASR score received during
# the current server session.  Each entry stores:
#   session_id, score, timestamp, escalated (bool)
# ──────────────────────────────────────────────────

from collections import deque
import time as _time

_asr_log: deque = deque(maxlen=500)   # rolling window — last 500 turns
_asr_latency_log: deque = deque(maxlen=500)


def _record_asr(session_id: str, score: float, escalated: bool):
    _asr_log.append({
        "session_id": session_id,
        "score":      round(score, 3),
        "escalated":  escalated,
        "ts":         _time.strftime("%Y-%m-%dT%H:%M:%SZ", _time.gmtime()),
    })


def _record_asr_latency(session_id: str, latency_ms: float):
    """Store ASR-to-response latency measurement."""
    _asr_latency_log.append({
        "session_id": session_id,
        "latency_ms": round(latency_ms, 1),
        "ts":         _time.strftime("%Y-%m-%dT%H:%M:%SZ", _time.gmtime()),
    })


@app.get("/metrics/asr-confidence")
def asr_confidence_metrics():
    """
    Return ASR confidence history and aggregate stats for the doctor dashboard.

    Response shape:
      {
        "average_score":        float | null,
        "low_confidence_count": int,          # turns below 0.5 threshold
        "total_turns":          int,
        "escalated_count":      int,
        "low_confidence_rate_pct": float | null,
        "threshold":            float,        # the configured threshold (0.5)
        "history":              [ {session_id, score, escalated, ts}, … ]
      }
    """
    from backend.escalation import LOW_CONFIDENCE_THRESHOLD
    entries    = list(_asr_log)
    total      = len(entries)
    low_count  = sum(1 for e in entries if e["score"] < LOW_CONFIDENCE_THRESHOLD)
    esc_count  = sum(1 for e in entries if e["escalated"])
    avg        = round(sum(e["score"] for e in entries) / total, 3) if total else None
    low_rate   = round(low_count / total * 100, 1) if total else None

    # Latency statistics
    lat_entries = list(_asr_latency_log)
    lat_total   = len(lat_entries)
    avg_latency = round(sum(e["latency_ms"] for e in lat_entries) / lat_total, 1) if lat_total else None
    max_latency = round(max((e["latency_ms"] for e in lat_entries), default=0), 1) if lat_total else None
    under_500   = sum(1 for e in lat_entries if e["latency_ms"] < 500)

    return {
        "average_score":           avg,
        "low_confidence_count":    low_count,
        "total_turns":             total,
        "escalated_count":         esc_count,
        "low_confidence_rate_pct": low_rate,
        "threshold":               LOW_CONFIDENCE_THRESHOLD,
        "history":                 entries,
        "latency": {
            "average_ms":          avg_latency,
            "max_ms":              max_latency,
            "total_measurements":  lat_total,
            "under_500ms_count":   under_500,
            "under_500ms_pct":     round(under_500 / lat_total * 100, 1) if lat_total else None,
            "recent":              lat_entries[-20:],
        },
    }


# ──────────────────────────────────────────────────
# DASHBOARD WEBSOCKET  /ws/dashboard
# The doctor_dashboard connects here to receive
# real-time escalation pop-up alerts.
# ──────────────────────────────────────────────────

# ─────────────────────────────────────────────────────────────────────────────
# /ws/dashboard  — unified real-time channel for doctor & analytics dashboards
#
# All backend events (appointment_created, appointment_updated, escalation_alert,
# schedule_updated, feedback_received, noshow_marked, analytics_update) are
# pushed here via socket_manager.broadcast_event().
# Both doctor_dashboard.html and analytics_dashboard.html connect here.
# ─────────────────────────────────────────────────────────────────────────────

@app.websocket("/ws/dashboard")
async def dashboard_ws(websocket: WebSocket):
    await websocket.accept()
    register_dashboard(websocket)
    try:
        while True:
            # Keep-alive: dashboards may send a ping or dashboard_type tag
            data = await websocket.receive_text()
            # Optional: handle "ping" → respond with "pong" for heartbeat
            if data.strip() == "__ping__":
                try:
                    await websocket.send_json({"type": "pong"})
                except Exception:
                    break
    except Exception:
        pass
    finally:
        unregister_dashboard(websocket)


async def notify_dashboard(payload: dict):
    """
    Legacy helper — kept for backward compatibility with existing escalation
    call-sites in main.py.  Internally delegates to broadcast_event().
    """
    event_type = payload.get("type", "escalation_alert")
    await broadcast_event(event_type, {k: v for k, v in payload.items() if k != "type"})


# ──────────────────────────────────────────────────
# HUMAN AGENT WEBSOCKET  /ws/agent/<room_id>
# Agent connects here; messages relay to/from patient
# ──────────────────────────────────────────────────

@app.websocket("/ws/agent/{room_id}")
async def agent_websocket(websocket: WebSocket, room_id: str):
    """
    Human agent connects to a handoff room.
    - On connect: room is found, agent_ws is registered, context packet sent.
    - Messages from agent → forwarded to patient.
    - Messages from patient (received in patient ws) → forwarded here.
    - Either side sends __end_handoff__ to close the room.
    """
    await websocket.accept()

    room = get_room(room_id)

    if not room:
        await websocket.send_json({
            "type":  "error",
            "text":  f"Room {room_id} not found or already closed.",
        })
        await websocket.close()
        return

    # Register agent in the room
    room.agent_ws = websocket

    # Send context packet immediately so agent has full background (TC078)
    await websocket.send_json({
        "type":           "handoff_context",
        "room_id":        room_id,
        "context_packet": room.context_packet,
        "text":           "You are now connected to the patient. Full context above.",
    })

    # Notify patient that agent has joined
    await room.send_to_patient(
        "A human agent has joined. Go ahead and speak.",
        sender="system"
    )

    try:
        while True:
            msg = await websocket.receive_text()

            if msg.strip() == "__end_handoff__":
                await room.send_to_patient(
                    "The agent has ended this session. Thank you for calling.",
                    sender="system"
                )
                room.end()
                break

            # Relay agent message to patient
            await room.send_to_patient(msg, sender="agent")

    except Exception as e:
        print(f"[agent_ws] Room {room_id} agent disconnected: {e}")
        if get_room(room_id):
            await room.send_to_patient(
                "The agent has disconnected. Please call back if you need further help.",
                sender="system"
            )
            room.end()


@app.get("/")
def home():
    return FileResponse("frontend/index.html")

# @app.get("/")
# def home():
#     return FileResponse("frontend/doctor_dashboard.html")    


# -----------------------------
# Normalize datetime
# -----------------------------
def normalize_datetime(date_str, time_str):

    if not date_str or not time_str:
        return None

    combined = f"{date_str} {time_str}"
    parsed = dateparser.parse(combined)

    if not parsed:
        return None

    # 🚫 block past time
    if parsed < datetime.now():
        return "PAST_TIME"

    return parsed.strftime("%Y-%m-%d %H:%M:%S")


# ──────────────────────────────────────────────────
# total_calls lives in session_store.py so
# both main.py and doctor_routes.py share the same
# counter without a circular import.
# ──────────────────────────────────────────────────

@app.get("/escalation/total-calls")
def get_total_calls_endpoint():
    """TC081: Return the total number of WebSocket sessions started."""
    return {"total_calls": get_total_calls()}


# -----------------------------
# WebSocket Assistant
# -----------------------------
@app.websocket("/ws/{session_id}")
async def websocket_endpoint(websocket: WebSocket, session_id: str):

    increment_total_calls()    #  shared counter in session_store.py

    await websocket.accept()
    connections.append(websocket)

    appointment_id = str(uuid.uuid4())

    state_machine = AppointmentStateMachine(
        appointment_id=appointment_id,
        current_state="INQUIRY"
    )

    # initialise per-call analytics ──────────────────
    _call_id = session_id
    start_transcript(_call_id, appointment_id=appointment_id)
    _call_outcome = "success"      # updated to "failed"/"escalated" on error/escalation
    # ────────────────────────────────────────────────────────────────

    try:

        while True:

            text = await websocket.receive_text()

            # start per-turn latency timer ────────────────
            _turn_start_ms = _analytics_time.monotonic() * 1000
            # ───────────────────────────────────────────────────────

            session = get_session(session_id)

            # -------------------------------------------------
            # RECEIVE EMAIL FROM FRONTEND (FEEDBACK FIX)
            # Also registers email → websocket for targeted delivery
            # -------------------------------------------------
            if text.startswith("__feedback_email__:"):
                email = text.replace("__feedback_email__:", "").strip()
                session["feedback_email"] = email
                save_session(session_id, session)
                register_email(email, websocket)
                continue

            #  log each real customer turn ─────────────────
            if not text.startswith("__"):
                log_turn(_call_id, "customer", text)
            # ───────────────────────────────────────────────────────

            # ── Early exit for control-only messages (no NLU needed) ──

            # ASR latency metric — record and skip
            if text.startswith("__asr_latency__:"):
                lat_parts = text.split(":", 2)
                try:
                    _record_asr_latency(session_id, float(lat_parts[1]))
                except (ValueError, IndexError):
                    pass
                continue

            # Silence timeout — re-prompt via AI; escalate after repeated failures
            if text.strip() == "__silence_timeout__":
                silence_count = session.get("silence_timeout_count", 0) + 1
                session["silence_timeout_count"] = silence_count
                save_session(session_id, session)

                # TC016/TC054: tier 1 reprompt at count==1, tier 2 at count==2, escalate at 3+
                reply_text, should_escalate = get_silence_reply(silence_count)

                if should_escalate:
                    session["silence_timeout_count"] = 0
                    result = handle_escalation(
                        session=session,
                        call_id=session_id,
                        reason=REASON_EXPLICIT,
                        appointment_state=state_machine.get_state(),
                        extra_log_data={"trigger": "silence_timeout"},
                    )
                    if result["escalated"]:
                        room = create_room(session_id, websocket, result["context_packet"])
                        session["handoff_room_id"] = room.room_id
                    save_session(session_id, session)
                    await websocket.send_json({
                        "type":      "assistant_reply",
                        "text":      result["reply"],
                        "state":     state_machine.get_state(),
                        "mode":      "human_handoff",
                        "escalated": result["escalated"],
                        "no_agent":  result["no_agent"],
                        "room_id":   session.get("handoff_room_id"),
                    })
                else:
                    await websocket.send_json({
                        "type":          "assistant_reply",
                        "text":          reply_text,
                        "state":         state_machine.get_state(),
                        "silence_count": silence_count,   # TC016/TC054: tier indicator
                    })
                continue

            # Partial utterance — feed the incomplete text through the normal AI flow
            if text.startswith("__partial_utterance__:"):
                partial_text = text.replace("__partial_utterance__:", "").strip()
                reply = generate_reply(
                    session,
                    partial_text if partial_text else "[user started speaking but stopped]"
                )
                await websocket.send_json({
                    "type":  "assistant_reply",
                    "text":  reply,
                    "state": state_machine.get_state(),
                })
                continue

            # Strip ASR confidence prefix early so all downstream
            # code (handoff relay, NLU, dialogue) gets clean text
            asr_confidence = None
            if text.startswith("__asr_confidence__:"):
                parts = text.split(":", 2)
                try:
                    asr_confidence = float(parts[1])
                    text = parts[2] if len(parts) > 2 else ""
                except (ValueError, IndexError):
                    pass

            # ── REPEAT REQUEST: replay last ALVA message ───────────────
            # FIX: check for repeat BEFORE calling NLU to avoid wasting LLM call
            _REPEAT_PHRASES = [
                "repeat", "say that again", "say it again", "repeat that",
                "repeat again", "again please", "come again", "pardon",
                "what did you say", "could you repeat", "can you repeat",
                "i didn't hear", "didn't catch", "once more", "one more time",
                "can you repeat it", "can you repeat it again",
                "repeat it again", "repeat it",
            ]
            _text_lower = text.lower().strip()
            if any(p in _text_lower for p in _REPEAT_PHRASES):
                _history = session.get("history", [])
                _last_alva = next(
                    (m["content"] for m in reversed(_history) if m.get("role") == "assistant"),
                    None
                )
                if _last_alva:
                    session.pop("_cached_nlu", None)  # clear stale cache
                    await websocket.send_json({
                        "type": "assistant_reply",
                        "text": _last_alva,
                        "state": state_machine.get_state(),
                    })
                    continue
            # ───────────────────────────────────────────────────────────

            # Quick NLU pre-check for human_help intent so the escalation
            # block can use it (full NLU slot extraction happens later below)
            # CHANGE: cache result so the full NLU block below reuses it (avoids double LLM call)
            _pre_nlu = extract_nlu(text)
            session["_cached_nlu"] = _pre_nlu
            if _pre_nlu.get("intent") == "human_help":
                session["_nlu_human_help"] = True
            # ───────────────────────────────────────────────────────────

            # ══════════════════════════════════════════════════
            # HANDOFF ROOM RELAY — patient is live with agent
            # If this session has an active room, relay patient
            # messages directly to the agent and skip ALVA entirely.
            # ══════════════════════════════════════════════════
            handoff_room_id = session.get("handoff_room_id")
            if handoff_room_id:
                room = get_room(handoff_room_id)
                if room:
                    if text.strip() == "__end_handoff__":
                        await room.send_to_agent(
                            "Patient has ended the session.", sender="system"
                        )
                        room.end()
                        session.pop("handoff_room_id", None)
                        save_session(session_id, session)
                        await websocket.send_json({
                            "type": "assistant_reply",
                            "text": "You have been disconnected from the agent. How else can I help you?",
                            "state": state_machine.get_state(),
                            "mode": "booking",
                        })
                    else:
                        # Relay patient text to agent
                        await room.send_to_agent(text, sender="patient")
                    continue
                else:
                    # Room ended (agent closed it) — clear and resume ALVA
                    session.pop("handoff_room_id", None)
                    save_session(session_id, session)

            # ══════════════════════════════════════════════════
            # HUMAN HANDOFF & ESCALATION CHECKS 
            # Run before any other NLU processing so that
            # escalation always takes priority.
            # ══════════════════════════════════════════════════

            # Explicit customer request for human agent
            # Also catches NLU human_help intent detected earlier in the turn
            # FIX: skip escalation entirely if we're waiting for user to accept
            # a suggested next-open date — NLU can misclassify affirmatives like
            # "yes i like" as human_help with no booking context.
            _wants_human = (
                is_explicit_human_request(text)
                or session.get("_nlu_human_help")
            )
            session.pop("_nlu_human_help", None)
            if _wants_human and session.get("suggested_next_date"):
                _wants_human = False   # user is responding to date suggestion, not asking for human
            if _wants_human:
                result = handle_escalation(
                    session=session,
                    call_id=session_id,
                    reason=REASON_EXPLICIT,
                    appointment_state=state_machine.get_state(),
                )
                if result["escalated"]:
                    room = create_room(session_id, websocket, result["context_packet"])
                    session["handoff_room_id"] = room.room_id
                    _call_outcome = "escalated"   
                    # ── Push real-time alert to all dashboards ──────────────────
                    await broadcast_event("escalation_alert", {
                        "room_id":        room.room_id,
                        "context_packet": result["context_packet"],
                    })
                await websocket.send_json({
                    "type":           "assistant_reply",
                    "text":           result["reply"],
                    "state":          state_machine.get_state(),
                    "mode":           "human_handoff",
                    "escalated":      result["escalated"],
                    "no_agent":       result["no_agent"],
                    "room_id":        session.get("handoff_room_id"),
                    "context_packet": result["context_packet"],  # TC078
                })
                save_session(session_id, session)
                continue

            if asr_confidence is not None:
                should_escalate = track_asr_confidence(session, asr_confidence)
                save_session(session_id, session)
                if should_escalate:
                    result = handle_escalation(
                        session=session,
                        call_id=session_id,
                        reason=REASON_LOW_CONFIDENCE,
                        appointment_state=state_machine.get_state(),
                        extra_log_data={"asr_confidence": asr_confidence},
                    )
                    if result["escalated"]:
                        room = create_room(session_id, websocket, result["context_packet"])
                        session["handoff_room_id"] = room.room_id
                        _call_outcome = "escalated"   # TC088/TC095
                    _record_asr(session_id, asr_confidence, escalated=True)
                    await websocket.send_json({
                        "type":           "assistant_reply",
                        "text":           result["reply"],
                        "state":          state_machine.get_state(),
                        "mode":           "human_handoff",
                        "escalated":      result["escalated"],
                        "no_agent":       result["no_agent"],
                        "room_id":        session.get("handoff_room_id"),
                        "context_packet": result["context_packet"],  # TC078
                    })
                    session["low_confidence_count"] = 0  # reset after escalation
                    save_session(session_id, session)
                    continue
                else:
                    _record_asr(session_id, asr_confidence, escalated=False)

            # Reset silence counter on any real user input
            if session.get("silence_timeout_count", 0) > 0:
                session["silence_timeout_count"] = 0
                save_session(session_id, session)

            # Out-of-scope request (insurance, billing, etc.)
            if is_out_of_scope(text):
                result = handle_escalation(
                    session=session,
                    call_id=session_id,
                    reason=REASON_OUT_OF_SCOPE,
                    appointment_state=state_machine.get_state(),
                    extra_log_data={"user_text": text},
                )
                if result["escalated"]:
                    room = create_room(session_id, websocket, result["context_packet"])
                    session["handoff_room_id"] = room.room_id
                    _call_outcome = "escalated"   # TC088/TC095
                await websocket.send_json({
                    "type":           "assistant_reply",
                    "text":           result["reply"],
                    "state":          state_machine.get_state(),
                    "mode":           "human_handoff",
                    "escalated":      result["escalated"],
                    "no_agent":       result["no_agent"],
                    "room_id":        session.get("handoff_room_id"),
                    "context_packet": result["context_packet"],  # TC078
                })
                save_session(session_id, session)
                continue

            # ---------------------------
            # ACTIVATE FEEDBACK MODE
            # ---------------------------
            if text == "__feedback_mode__":

                session["feedback_mode"] = True

                # email already sent from frontend
                save_session(session_id, session)

                # DO NOT call AI here
                continue


            # ---------------------------
            # FEEDBACK MODE HANDLING
            # ---------------------------

            if session.get("feedback_mode"):

                # check if user is trying to reschedule/cancel instead of feedback
                nlu = extract_nlu(text)

                if nlu.get("intent") in ["reschedule", "cancel", "confirm", "schedule"]:

                    # exit feedback mode and re-process through normal flow below
                    session["feedback_mode"] = False
                    save_session(session_id, session)
                    # fall through — do NOT continue, let normal intent handling run

                else:

                    user_feedback = text.strip()

                    email = session.get("feedback_email")

                    name = None

                    if email:
                        appointment = get_last_appointment_by_email(email)
                        if appointment:
                            name = appointment["name"]

                    save_feedback(name,email,user_feedback)

                    session["feedback_mode"] = False
                    save_session(session_id, session)

                    reply = "Thank you for sharing your experience. Your feedback helps us improve."

                    await websocket.send_json({
                        "type": "assistant_reply",
                        "text": reply,
                        "state": state_machine.get_state()
                    })

                    continue
            # ══════════════════════════════════════════════════
            # NO-SHOW MODE ACTIVATION
            # Triggered when the doctor clicks "No-Show" button.
            # The frontend sends  __noshow_mode__:<email>
            # ══════════════════════════════════════════════════

            if text.startswith("__noshow_mode__:"):
                email = text.replace("__noshow_mode__:", "").strip()
                session["noshow_mode"] = True
                session["noshow_email"] = email
                session["noshow_step"] = "reason"
                save_session(session_id, session)
                # Opening voice message already sent by /doctor/noshow route
                continue


            # ══════════════════════════════════════════════════
            # NO-SHOW CONVERSATION FLOW
            # ══════════════════════════════════════════════════

            if session.get("noshow_mode"):

                nlu = extract_nlu(text)
                step = session.get("noshow_step", "reason")

                # ── STEP 1: patient gives a reason ──────────────
                if step == "reason":

                    # Store the reason in session
                    session["noshow_reason"] = text
                    session["noshow_step"]   = "rebook"
                    save_session(session_id, session)

                    # Persist reason to DB
                    noshow_email = session.get("noshow_email")
                    if noshow_email:
                        appointment = get_last_appointment_by_email(noshow_email)
                        patient_name = appointment["name"] if appointment else None
                        try:
                            save_noshow_reason(patient_name, noshow_email, text)
                        except Exception as e:
                            print("Save noshow reason error:", e)

                    # Use AI to respond empathetically then ask to rebook
                    reply = noshow_dialogue(session, text)

                    # If AI reply doesn't naturally ask about rebooking, append it
                    if "appointment" not in reply.lower() and "book" not in reply.lower():
                        reply += " Would you like me to book a new appointment for you?"

                    await websocket.send_json({
                        "type":  "assistant_reply",
                        "text":  reply,
                        "state": state_machine.get_state(),
                        "mode":  "noshow"
                    })
                    continue

                # ── STEP 2: does the patient want to rebook? ─────
                if step == "rebook":

                    user_lower  = text.lower().strip()
                    positive_kw = {"yes", "yeah", "sure", "okay", "ok", "please",
                                   "yep", "yup", "go ahead", "book", "rebook",
                                   "new appointment", "of course", "alright"}
                    negative_kw = {"no", "nope", "not now", "later", "don't",
                                   "wont", "won't", "nah", "not really", "skip",
                                   "don't want", "do not want", "i don't want"}

                    # Evaluate exit FIRST — explicit "no" must always win
                    # even if the phrase also contains a positive keyword
                    # e.g. "no I don't want any new appointment" → exit, not rebook
                    wants_exit = (
                        nlu.get("intent") == "cancel"
                        or any(kw in user_lower for kw in negative_kw)
                    )
                    wants_rebook = (
                        not wants_exit
                        and (
                            nlu.get("intent") in ["confirm", "schedule"]
                            or any(kw in user_lower for kw in positive_kw)
                        )
                    )

                    # ── YES – start booking flow ──────────────────
                    if wants_rebook:

                        session["noshow_mode"] = False
                        session["noshow_step"] = None
                        
                        # FIX: stop post-appointment rating loop
                        session["post_appointment_mode"] = False
                        session["post_appointment_step"] = None

                        # Pre-fill ALL known slots from the original appointment
                        # so ALVA only asks for service, date, and time.
                        noshow_email = session.get("noshow_email")
                        if noshow_email:
                            session["slots"]["email"] = noshow_email
                            session["feedback_email"] = noshow_email
                            register_email(noshow_email, websocket)
                            try:
                                existing = get_last_appointment_by_email(noshow_email)
                                if existing:
                                    if existing.get("name"):
                                        session["slots"]["name"] = existing["name"]
                                    # Pre-fill service from previous appointment
                                    if existing.get("service"):
                                        session["slots"]["service"] = existing["service"]
                            except Exception as _e:
                                print("No-show rebook: could not pre-fill slots:", _e)

                        # Inject context into history so AI knows name/email are already known
                        _known_name  = session["slots"].get("name", "")
                        _known_email = session["slots"].get("email", "")
                        _known_svc   = session["slots"].get("service", "")
                        if _known_name or _known_email:
                            if "history" not in session:
                                session["history"] = []
                            session["history"].append({
                                "role": "assistant",
                                "content": (
                                    f"I have your details on file: "
                                    f"Name: {_known_name}, "
                                    f"Email: {_known_email}, "
                                    f"Previous service: {_known_svc}. "
                                    f"I will not ask for these again."
                                )
                            })

                        # Clear only scheduling slots — keep name, email, service
                        for k in ["date", "time"]:
                            session["slots"].pop(k, None)
                        session["appointment_saved"] = False

                        save_session(session_id, session)

                        _svc_hint = f" for {session['slots'].get('service', 'the same service')}" if session['slots'].get('service') else ""
                        reply = (
                            f"Great! Let's get you rebooked{_svc_hint}. "
                            "What date and time works best for you?"
                        )

                        await websocket.send_json({
                            "type":  "assistant_reply",
                            "text":  reply,
                            "state": state_machine.get_state(),
                            "mode":  "booking"
                        })
                        continue

                    # ── NO – close politely ───────────────────────
                    if wants_exit:

                        session["noshow_mode"] = False
                        session["noshow_step"] = None
                        save_session(session_id, session)

                        reply = (
                            "Understood, no worries at all! We hope you feel better soon. "
                            "Whenever you're ready to book, we're always here for you. "
                            "Take care and have a wonderful day. Goodbye!"
                        )

                        await websocket.send_json({
                            "type":  "assistant_reply",
                            "text":  reply,
                            "state": state_machine.get_state(),
                            "mode":  "noshow_end"
                        })
                        continue

                    # ── UNCLEAR – ask again ───────────────────────
                    reply = (
                        "I'm sorry, I didn't quite catch that. "
                        "Would you like to book a new appointment? "
                        "Please say yes or no."
                    )

                    await websocket.send_json({
                        "type":  "assistant_reply",
                        "text":  reply,
                        "state": state_machine.get_state(),
                        "mode":  "noshow"
                    })
                    continue


            # ══════════════════════════════════════════════════
            # POST-APPOINTMENT MODE ACTIVATION 
            # Triggered when ALVA sends post-appointment follow-up voice.
            # Frontend sends: __post_appointment_mode__:<email>:<appointment_id>
            # ══════════════════════════════════════════════════

            if text.startswith("__post_appointment_mode__:"):
                parts = text.replace("__post_appointment_mode__:", "").split(":")
                pa_email = parts[0].strip() if len(parts) > 0 else ""
                pa_id = parts[1].strip() if len(parts) > 1 else None
                session["post_appointment_mode"] = True
                session["post_appointment_email"] = pa_email
                session["post_appointment_id"] = int(pa_id) if pa_id else None
                session["post_appointment_step"] = "rating"   # rating → rebook
                save_session(session_id, session)
                continue


            # ══════════════════════════════════════════════════
            # POST-APPOINTMENT CONVERSATION FLOW 
            # Steps: rating → rebook
            # ══════════════════════════════════════════════════

            if session.get("post_appointment_mode"):

                nlu = extract_nlu(text)
                step = session.get("post_appointment_step", "rating")
                pa_id = session.get("post_appointment_id")
                pa_email = session.get("post_appointment_email")

                # ── STEP 1: Capture 1–5 rating ──────────
                if step == "rating":

                    import re as _re

                    def _extract_rating_1_to_5(raw: str):
                        """Extract a 1–5 rating from digits or spoken words."""
                        if not raw:
                            return None
                        s = raw.strip().lower()

                        # 1) Digits anywhere in the utterance
                        m = _re.search(r"\b([1-5])\b", s)
                        if m:
                            return int(m.group(1))

                        # 2) Common spoken forms (ASR often returns "for" for "four")
                        word_map = {
                            "one": 1,
                            "won": 1,
                            "two": 2,
                            "to": 2,
                            "too": 2,
                            "three": 3,
                            "four": 4,
                            "for": 4,
                            "five": 5,
                        }

                        tokens = _re.findall(r"[a-z']+", s)
                        for t in reversed(tokens):
                            if t in word_map:
                                return word_map[t]

                        return None

                    score = _extract_rating_1_to_5(text)

                    if score and pa_id:
                        # persist score with timestamp + channel
                        save_feedback_score(pa_id, score, channel="voice")
                        session["post_appointment_rating"] = score
                        session["post_appointment_step"] = "rebook"
                        save_session(session_id, session)

                        reply = (
                            f"Thank you for rating us {score} out of 5! "
                            f"Would you like to book a follow-up appointment?"
                        )
                    else:
                        reply = (
                            "I didn't catch your rating. "
                            "Could you please give a score from 1 to 5?"
                        )

                    await websocket.send_json({
                        "type":  "assistant_reply",
                        "text":  reply,
                        "state": state_machine.get_state(),
                        "mode":  "post_appointment"
                    })
                    continue

                # ── STEP 2: Rebooking offer  ─────────────────────
                # ── STEP 2: Rebooking offer  ─────────────────────
                if step == "rebook":

                    user_lower = text.lower().strip()
                    positive_kw = {"yes", "yeah", "sure", "okay", "ok", "please",
                                "yep", "yup", "go ahead", "book", "rebook",
                                "new appointment", "of course", "alright"}
                    negative_kw = {"no", "nope", "not now", "later", "don't",
                                "won't", "nah", "not really", "skip"}

                    wants_rebook = (
                        nlu.get("intent") in ["confirm", "schedule"]
                        or any(kw in user_lower for kw in positive_kw)
                    )
                    wants_exit = (
                        nlu.get("intent") == "cancel"
                        or any(kw in user_lower for kw in negative_kw)
                    )

                    if wants_rebook:
                        # transition into booking flow from same call
                        session["post_appointment_mode"] = False
                        session["post_appointment_step"] = None
                        # Store previous appointment id for linking
                        if pa_id:
                            session["previous_appointment_id"] = pa_id
                        if pa_email:
                            session["slots"]["email"] = pa_email
                            session["feedback_email"] = pa_email
                            register_email(pa_email, websocket)
                            # Look up name and service from original appointment
                            try:
                                _orig = get_last_appointment_by_email(pa_email)
                                if _orig:
                                    if _orig.get("name"):
                                        session["slots"]["name"] = _orig["name"]
                                    if _orig.get("service"):
                                        session["slots"]["service"] = _orig["service"]
                            except Exception as _pe:
                                print("Post-appt rebook: could not pre-fill slots:", _pe)

                        # Inject history context so AI knows what's already known
                        _k_name  = session["slots"].get("name", "")
                        _k_email = session["slots"].get("email", "")
                        _k_svc   = session["slots"].get("service", "")
                        if _k_name or _k_email:
                            if "history" not in session:
                                session["history"] = []
                            session["history"].append({
                                "role": "assistant",
                                "content": (
                                    f"I have your details on file: "
                                    f"Name: {_k_name}, "
                                    f"Email: {_k_email}, "
                                    f"Previous service: {_k_svc}. "
                                    f"I will not ask for these again."
                                )
                            })

                        # Clear only scheduling slots — keep name, email, service
                        for k in ["date", "time"]:
                            session["slots"].pop(k, None)
                        session["appointment_saved"] = False
                        save_session(session_id, session)

                        # FSM COMPLETED → TENTATIVE for new booking
                        state_machine.transition(
                            "TENTATIVE",
                            metadata={"reason": "post_appointment_rebook"}
                        )

                        record_state_transition(appointment_id, "COMPLETED", "TENTATIVE", _call_id)
                        update_fsm_state(session_id, "TENTATIVE")

                        _svc_h = f" for {session['slots'].get('service', 'your service')}" if session['slots'].get('service') else ""
                        reply = (
                            f"Great! Let's book your follow-up appointment{_svc_h}. "
                            "What date and time works best for you?"
                        )
                        await websocket.send_json({
                            "type":  "assistant_reply",
                            "text":  reply,
                            "state": state_machine.get_state(),
                            "mode":  "booking"
                        })
                        continue

                    if wants_exit:
                        session["post_appointment_mode"] = False
                        session["post_appointment_step"] = None
                        save_session(session_id, session)

                        reply = (
                            "No problem! Thank you for your time today. "
                            "We look forward to seeing you again. Goodbye!"
                        )

                        await websocket.send_json({
                            "type": "assistant_reply",
                            "text": reply,
                            "state": state_machine.get_state(),
                            "mode": "post_appointment_end"
                        })
                        continue
                
                # Unclear — ask again
                reply = (
                    "I'm sorry, I didn't catch that. "
                    "Would you like to book a follow-up appointment? Please say yes or no."
                )

                await websocket.send_json({
                    "type": "assistant_reply",
                    "text": reply,
                    "state": state_machine.get_state(),
                    "mode": "post_appointment"
                })
                continue



            # ---------------------------
            # NORMAL NLU PROCESSING
            # ---------------------------

            # wrap NLU with error logging
            # CHANGE: reuse cached NLU from pre-check above (avoids double LLM call)
            try:
                nlu = session.pop("_cached_nlu", None) or extract_nlu(text)
            except Exception as _nlu_err:
                log_error(_call_id, "nlu", "failure",
                          detail=str(_nlu_err), recovery_action="fallback_unknown_intent")
                nlu = {"intent": "unknown", "date": None, "time": None,
                       "time_period": None, "service": None, "name": None, "email": None}

            # ══════════════════════════════════════════════════════════════════
            # GLOBAL AVAILABILITY HANDLER
            # Runs before ALL flow handlers so "what slots are available?"
            # works in booking, reschedule, mid-conversation — everywhere.
            # Rules:
            #   - Never mutates session["state"] or state_machine
            #   - Only updates session["slots"]["date"] when NLU provides a date
            #   - Always `continue` so the active flow is not disrupted
            # ══════════════════════════════════════════════════════════════════
            if nlu.get("intent") == "check_availability" and not nlu.get("time"):

                # 1. Resolve date: current message wins over session memory
                _av_date = nlu.get("date") or session["slots"].get("date")

                # 2. Ask if still missing
                if not _av_date:
                    _av_reply = "Please tell me the date you'd like to check availability for."
                    log_turn(_call_id, "alva", _av_reply)
                    _turn_latency_ms = _analytics_time.monotonic() * 1000 - _turn_start_ms
                    record_latency(_turn_latency_ms, call_id=_call_id)
                    await websocket.send_json({
                        "type":  "assistant_reply",
                        "text":  _av_reply,
                        "state": state_machine.get_state(),
                    })
                    continue

                # 3. Persist new date if NLU provided one (don't overwrite with None)
                if nlu.get("date"):
                    session["slots"]["date"] = nlu["date"]
                    save_session(session_id, session)

                # 4. Normalize and parse date
                from backend.nlu import normalize_relative_date as _nrd_av
                _av_date_norm = _nrd_av(_av_date) or _av_date
                _av_parsed = dateparser.parse(_av_date_norm)
                if not _av_parsed:
                    _av_reply = "I couldn't understand that date. Could you please say it again?"
                    log_turn(_call_id, "alva", _av_reply)
                    _turn_latency_ms = _analytics_time.monotonic() * 1000 - _turn_start_ms
                    record_latency(_turn_latency_ms, call_id=_call_id)
                    await websocket.send_json({
                        "type":  "assistant_reply",
                        "text":  _av_reply,
                        "state": state_machine.get_state(),
                    })
                    continue

                _av_fmt_date = _av_parsed.strftime("%Y-%m-%d")

                # 5. Check doctor leave, then generate slots
                if is_doctor_on_leave(_av_fmt_date):
                    _av_reply = "Doctor is on leave that day. Please choose another date."
                else:
                    _av_slots = generate_available_slots(_av_fmt_date)
                    if isinstance(_av_slots, dict) and "error" in _av_slots:
                        _av_reply = _av_slots["error"]
                        _av_next = _av_slots.get("next_open_date")
                        if _av_next:
                            _av_reply += f" Would you like to check {_av_next} instead?"
                            session["suggested_next_date"] = _av_next
                            save_session(session_id, session)
                    elif not _av_slots:
                        _av_reply = "No slots available that day. Please choose another date."
                    else:
                        _av_reply = (
                            f"Available slots on {_av_fmt_date} are "
                            f"{', '.join(_av_slots)}. Which time works for you?"
                        )

                log_turn(_call_id, "alva", _av_reply)
                _turn_latency_ms = _analytics_time.monotonic() * 1000 - _turn_start_ms
                record_latency(_turn_latency_ms, call_id=_call_id)
                await websocket.send_json({
                    "type":  "assistant_reply",
                    "text":  _av_reply,
                    "state": state_machine.get_state(),
                })
                continue
            # ══════════════════════════════════════════════════════════════════

            # ══════════════════════════════════════════════════════════════════
            # CHANGE-SLOT GUARD (awaiting confirmation)
            #
            # Problem: when the user is at the readback screen and says
            # "change service" or "change the service", NLU hallucinates ALL
            # slot values (name, email, date, time) from its training examples
            # (e.g. "John Doe", "johndoe@example.com"). The slot-merge loop
            # then blindly overwrites every slot the patient provided.
            #
            # Fix: two-phase approach
            #   Phase 1 — detect "change X" phrase, record which slot to expect,
            #             clear ONLY that slot, reset state, ask for new value.
            #             Skip the NLU merge loop entirely via `continue`.
            #   Phase 2 — when we ARE waiting for a replacement value
            #             (session["_awaiting_slot"]), accept ONLY that one slot
            #             from NLU and discard every other extracted field before
            #             the merge loop runs.
            # ══════════════════════════════════════════════════════════════════
            _CHANGE_SLOT_PATTERNS = {
                "service":  ["change service", "change the service", "update service",
                             "different service", "change my service", "service change"],
                "date":     ["change date", "change the date", "update date",
                             "different date", "change my date"],
                "time":     ["change time", "change the time", "update time",
                             "different time", "change my time"],
                "name":     ["change name", "change the name", "update name",
                             "different name", "change my name"],
                "email":    ["change email", "change the email", "update email",
                             "different email", "change my email"],
            }
            _CHANGE_ASK = {
                "service": "What service would you like instead?",
                "date":    "What date would you like instead?",
                "time":    "What time would you prefer?",
                "name":    "Could you please tell me your full name?",
                "email":   "Could you please provide your email address?",
            }

            # ── Phase 1: detect "change X" phrase ────────────────────────────
            if session.get("readback_done") and not session.get("appointment_saved"):
                _text_lc = text.lower().strip()
                _slot_to_clear = None
                for _slot_key, _patterns in _CHANGE_SLOT_PATTERNS.items():
                    if any(p in _text_lc for p in _patterns):
                        _slot_to_clear = _slot_key
                        break

                if _slot_to_clear:
                    # ── CHECK: did the user include the new value in the same sentence?
                    # e.g. "change email to jaswant@gmail.com" — NLU already has the value.
                    # If so, apply it immediately and re-show the readback; never ask again.
                    _inline_value = nlu.get(_slot_to_clear)

                    # Special handling for time: parse through dateparser
                    if _slot_to_clear == "time" and _inline_value:
                        import dateparser as _dp_cs
                        _pt = _dp_cs.parse(str(_inline_value))
                        _inline_value = _pt.strftime("%H:%M") if _pt else None

                    if _inline_value:
                        # Apply the new value directly — no need to ask
                        session["slots"][_slot_to_clear] = _inline_value
                        if _slot_to_clear == "email":
                            register_email(_inline_value, websocket)
                        session["readback_done"] = False
                        session["state"] = "collecting"
                        session.pop("_awaiting_slot", None)
                        save_session(session_id, session)
                        # Re-show the readback with the updated value
                        _updated_readback = build_readback(session["slots"])
                        session["readback_done"] = True
                        save_session(session_id, session)
                        log_turn(_call_id, "alva", _updated_readback)
                        _turn_latency_ms = _analytics_time.monotonic() * 1000 - _turn_start_ms
                        record_latency(_turn_latency_ms, call_id=_call_id)
                        await websocket.send_json({
                            "type":  "assistant_reply",
                            "text":  _updated_readback,
                            "state": state_machine.get_state(),
                        })
                        continue

                    # New value NOT in this sentence — clear slot and ask for it
                    session["slots"].pop(_slot_to_clear, None)
                    session["_awaiting_slot"] = _slot_to_clear
                    session["readback_done"] = False
                    session["state"] = "collecting"
                    save_session(session_id, session)
                    _ask_prompt = _CHANGE_ASK[_slot_to_clear]
                    log_turn(_call_id, "alva", _ask_prompt)
                    _turn_latency_ms = _analytics_time.monotonic() * 1000 - _turn_start_ms
                    record_latency(_turn_latency_ms, call_id=_call_id)
                    await websocket.send_json({
                        "type":  "assistant_reply",
                        "text":  _ask_prompt,
                        "state": state_machine.get_state(),
                    })
                    continue

            # ── Phase 2: we are waiting for a specific replacement slot ───────
            # Strip every NLU field EXCEPT the one slot we asked for.
            # This prevents NLU hallucinations (e.g. name="John Doe",
            # email="johndoe@example.com") from overwriting the patient's
            # real data while they are just answering "What service would
            # you like instead?"
            _awaiting_slot = session.get("_awaiting_slot")
            if _awaiting_slot:
                _replacement_value = nlu.get(_awaiting_slot)
                # Null out every NLU field except the one we're collecting
                for _k in list(nlu.keys()):
                    if _k not in ("intent", _awaiting_slot):
                        nlu[_k] = None
                # If the replacement arrived, clear the awaiting marker
                if _replacement_value:
                    session.pop("_awaiting_slot", None)
                    save_session(session_id, session)
            # ══════════════════════════════════════════════════════════════════

            # update slots
            # ── RELATIONSHIP-WORD GUARD ──────────────────────────────────────
            # If NLU extracted a name that is actually a relationship word
            # (e.g. "friend", "brother"), do NOT store it. Instead ask for
            # the real name + email immediately.
            _RELATIONSHIP_WORDS = {
                "friend", "brother", "sister", "colleague", "mother", "father",
                "mom", "dad", "husband", "wife", "relative", "patient",
                "uncle", "aunt", "son", "daughter", "partner", "roommate",
            }
            _nlu_name = (nlu.get("name") or "").strip().lower()
            if _nlu_name in _RELATIONSHIP_WORDS:
                # Guard: do NOT treat "I don't need any channel/changes" as
                # "booking for someone named channel". If the full text looks like
                # a no-changes / declination sentence, skip the relationship guard
                # entirely and let it fall through to the no-changes handler below.
                _rw_text_lower = text.lower()
                _NO_CHANGES_KEYWORDS = [
                    "don't need", "no need", "not need", "i'm fine", "im fine",
                    "no change", "no channel", "no cancel", "no reschedule",
                    "keep it", "all good", "i'm good", "im good", "happy with",
                ]
                _is_declination = any(kw in _rw_text_lower for kw in _NO_CHANGES_KEYWORDS)
                if not _is_declination:
                    _whom = nlu["name"]
                    nlu["name"] = None
                    # FIX: save all other valid slots from this message BEFORE skipping
                    # e.g. "dentist appointment for my brother" must still save service="dentist"
                    for _k, _v in nlu.items():
                        if _k in ("intent", "name", "time_period") or not _v:
                            continue
                        if _k == "time":
                            import dateparser as _dp
                            _pt = _dp.parse(str(_v))
                            if _pt:
                                session["slots"]["time"] = _pt.strftime("%H:%M")
                        else:
                            session["slots"][_k] = _v
                    _for_whom_reply = (
                        f"Sure! Could you please tell me your {_whom}'s "
                        f"full name and email address?"
                    )
                    session.setdefault("history", []).append(
                        {"role": "assistant", "content": _for_whom_reply}
                    )
                    log_turn(_call_id, "alva", _for_whom_reply)
                    save_session(session_id, session)
                    await websocket.send_json({
                        "type":  "assistant_reply",
                        "text":  _for_whom_reply,
                        "state": state_machine.get_state(),
                    })
                    continue
            # ─────────────────────────────────────────────────────────────────

            for key, value in nlu.items():

                if key == "intent":
                    continue

                if not value:
                    continue

                if key == "time":
                    # In reschedule_mode, skip time if date was also in this utterance
                    if session.get("reschedule_mode") and nlu.get("date"):
                        continue

                    # DATE-ONLY GUARD: skip time when user said a date with no time
                    # indicator. Prevents "April 3"→03:00, "next Friday"→05:00.
                    _TIME_IND = ["am", "pm", "o'clock", "oclock", ":",
                                 "morning", "afternoon", "evening", "night", "noon", "midnight"]
                    _MONTHS   = ["january","february","march","april","may","june","july",
                                 "august","september","october","november","december"]
                    _WEEKDAYS = ["monday","tuesday","wednesday","thursday",
                                 "friday","saturday","sunday"]
                    _tl = text.lower()
                    _has_time_ind  = any(ti in _tl for ti in _TIME_IND)
                    _has_date_word = (
                        any(m in _tl for m in _MONTHS) or
                        any(d in _tl for d in _WEEKDAYS) or
                        "tomorrow" in _tl or "next " in _tl
                    )
                    if _has_date_word and not _has_time_ind:
                        continue

                    parsed_time = dateparser.parse(str(value))

                    if parsed_time:
                        session["slots"]["time"] = parsed_time.strftime("%H:%M")

                else:
                    if key == "date":
                        # Normalize to YYYY-MM-DD immediately so downstream code
                        # (confirm flow, normalize_datetime, availability handler)
                        # never receives raw strings like "next Friday", "april 3".
                        import re as _re_date
                        from backend.nlu import normalize_relative_date as _nrd
                        _raw = str(value)

                        # ── FIX: if already YYYY-MM-DD, store as-is — never re-parse ──
                        # nlu.py already called normalize_relative_date before returning
                        # the value, so a clean ISO date must never be fed to dateparser
                        # again (dateparser can flip day/month or add time-zone offsets).
                        if _re_date.match(r"^\d{4}-\d{2}-\d{2}$", _raw):
                            session["slots"]["date"] = _raw
                        else:
                            _normed = _nrd(_raw)
                            if _normed and _normed != _raw:
                                # normalize_relative_date converted a relative expression
                                session["slots"]["date"] = _normed
                            else:
                                # Last resort: let dateparser handle unusual formats
                                _dp = dateparser.parse(_raw)
                                session["slots"]["date"] = _dp.strftime("%Y-%m-%d") if _dp else _raw
                    else:
                        session["slots"][key] = value

                # Register email -> websocket mapping as soon as email is known
                if key == "email" and value:
                    register_email(value, websocket)

            # keep last detected intent in session for context packet
            if nlu.get("intent"):
                session["last_intent"] = nlu["intent"]

            # ── SUGGESTED DATE ACCEPTANCE ────────────────────────────────────
            # If ALVA suggested a next-open date (e.g. "not open on Sunday,
            # next available is 2026-03-30") and the user responds with any
            # affirmative phrase — accept it regardless of NLU intent.
            if session.get("suggested_next_date"):
                _YES_PHRASES = {
                    "yes", "yeah", "yep", "yup", "sure", "okay", "ok",
                    "alright", "fine", "go ahead", "proceed", "book it",
                    "i like", "i'd like", "i would like", "like to book",
                    "yes i like", "yes please", "please", "do it", "confirm",
                    "that works", "sounds good", "perfect", "great",
                }
                _user_lower = text.lower().strip()
                _is_yes = (
                    _user_lower in _YES_PHRASES
                    or any(p in _user_lower for p in _YES_PHRASES)
                    or nlu.get("intent") in ("confirm", "schedule")
                )
                if _is_yes:
                    session["slots"]["date"] = session.pop("suggested_next_date")
                    save_session(session_id, session)
                    # fall through so normal booking flow continues with new date
            # ─────────────────────────────────────────────────────────────────

            # TC030: multi-intent — if the user combines schedule+confirm or
            # reschedule+confirm in one utterance, save the secondary intent
            # so it can be acted on after the primary is resolved.
            _primary   = nlu.get("intent")
            _secondary = None
            _text_l    = text.lower()
            if _primary == "reschedule" and "confirm" in _text_l:
                _secondary = "confirm"
            elif _primary == "schedule" and "cancel" in _text_l:
                _secondary = "cancel"
            if _secondary:
                session["pending_intent"] = _secondary
            # Act on a previously stored pending_intent once primary is done
            if not _secondary and session.get("pending_intent") and _primary not in (
                "reschedule", "schedule", "cancel"
            ):
                nlu["intent"] = session.pop("pending_intent")

            print("CURRENT SESSION SLOTS:", session["slots"])
            save_session(session_id, session)

            required = ["service", "date", "time", "name", "email"]

            # ──────────────────────────────────────────────────────────────
            # NO-CHANGES-NEEDED GUARD
            # Catches replies like "I don't need any changes", "I'm fine",
            # "keep it as is", "no changes", etc. — typically sent after a
            # reminder message.  We must handle this BEFORE the slot-filling
            # and intent-routing blocks so ALVA doesn't misroute it as a new
            # booking and start asking for service/date/time.
            # ──────────────────────────────────────────────────────────────
            _NO_CHANGES_PHRASES = [
                "no changes", "no change", "don't need any changes",
                "i don't need any changes", "i don't need changes",
                "no need to change", "no need for changes",
                "keep it", "keep it as is", "keep the appointment",
                "i'm fine", "im fine", "i am fine", "all good",
                "that's fine", "that's okay", "that's ok",
                "i'm good", "im good", "i am good",
                "no reschedule", "no cancel", "not cancel",
                "i don't need reschedule", "i don't want to reschedule",
                "i don't need to cancel", "i don't want to cancel",
                "i want to confirm", "just confirming", "just confirm",
                "everything is fine", "everything's fine",
                "appointment is fine", "appointment's fine",
                # ASR mis-transcription variants ("changes" → "channel", "chains", etc.)
                "no channel", "don't need any channel", "i don't need any channel",
                "no chains", "don't need any chains", "no chance", "no chances",
                "don't need any chance", "i don't need any chance",
                # Additional natural phrasings
                "no need", "not needed", "not required",
                "i'm happy with", "im happy with", "happy with my appointment",
                "no reschedule or cancellation", "no reschedule or cancel",
                "i don't need any reschedule", "i don't need reschedule or cancellation",
                "don't need reschedule", "don't need cancellation",
                "don't need any reschedule", "don't need any cancellation",
            ]
            _nc_lower = text.lower().strip()
            _is_no_changes = any(phrase in _nc_lower for phrase in _NO_CHANGES_PHRASES)

            # Also catch when user has an existing CONFIRMED/RESCHEDULED appointment
            # and NLU finds no actionable intent — they're just acknowledging a reminder
            _has_active_appt = False
            _nc_email = session.get("feedback_email") or session["slots"].get("email")
            if _nc_email:
                try:
                    _nc_appt = get_last_appointment_by_email(_nc_email)
                    if _nc_appt and _nc_appt.get("state") in ("CONFIRMED", "RESCHEDULED"):
                        _has_active_appt = True
                except Exception:
                    pass

            if _is_no_changes or (
                _has_active_appt
                and nlu.get("intent") in ("unknown", None)
                and not any(session["slots"].get(k) for k in ["service", "date", "time"])
                and not session.get("reschedule_mode")
                and not session.get("appointment_saved")
            ):
                _nc_name = session["slots"].get("name", "")
                _nc_greet = f" {_nc_name}," if _nc_name else ","
                reply = (
                    f"Understood{_nc_greet} your appointment remains as scheduled. "
                    f"Have a wonderful day!"
                )
                log_turn(_call_id, "alva", reply)
                _turn_latency_ms = _analytics_time.monotonic() * 1000 - _turn_start_ms
                record_latency(_turn_latency_ms, call_id=_call_id)
                await websocket.send_json({
                    "type":  "assistant_reply",
                    "text":  reply,
                    "state": state_machine.get_state(),
                })
                continue
            # ──────────────────────────────────────────────────────────────

            # ---------------------------
            # CHECK AVAILABILITY
            # ---------------------------
            # Handled globally above (after NLU) — no duplicate block needed here.


            # ---------------------------
            # MOVE TO TENTATIVE
            # ---------------------------

            if state_machine.get_state() == "INQUIRY" and not session.get("reschedule_mode"):

                if any(session["slots"].get(k) for k in required):

                    state_machine.transition(
                        "TENTATIVE",
                        metadata={"reason": "user_provided_details"}
                    )
                    record_state_transition(appointment_id, "INQUIRY", "TENTATIVE", _call_id)
                    update_fsm_state(session_id, "TENTATIVE")
            # ---------------------------

            # ---------------------------
            # CONFIRM ACTION
            # ---------------------------
            if nlu.get("intent") == "confirm":

                #  suggested_next_date already handled above before intent routing
                # (kept here as safety fallback in case it wasn't consumed)
                if session.get("suggested_next_date"):
                    session["slots"]["date"] = session.pop("suggested_next_date")
                    save_session(session_id, session)
                    # Fall through so normal booking flow continues with new date

                # cancel confirmation
                if session.get("cancel_confirm"):

                    email = session["slots"].get("email")
                    appointments = get_all_appointments()

                    for a in appointments:

                        if a["email"] == email and a["state"] in ["CONFIRMED", "RESCHEDULED"]:

                            if a.get("google_event_id"):
                                try:
                                    delete_event(a["google_event_id"])
                                except Exception as e:
                                    print("Calendar delete skipped:", e)

                            update_appointment_status(a["id"], "CANCELLED")

                            session["cancel_confirm"] = False
                            save_session(session_id, session)

                            # ── Real-time broadcast ─────────────────────────
                            try:
                                await broadcast_event("appointment_updated", {
                                    "id":     a["id"],
                                    "status": "CANCELLED",
                                    "source": "voice_assistant",
                                })
                            except Exception as _be:
                                print(f"[main] broadcast cancel failed: {_be}")
                            # ────────────────────────────────────────────────

                            _c_name = session["slots"].get("name", "")
                            _c_farewell = f" {_c_name}," if _c_name else ","
                            await websocket.send_json({
                                "type": "assistant_reply",
                                "text": (
                                    f"Your appointment has been successfully cancelled. "
                                    f"Thank you{_c_farewell} we hope to see you again soon. "
                                    f"Take care and have a wonderful day. Goodbye!"
                                ),
                                "state": state_machine.get_state(),
                                "session_end": True,
                                "mode": "cancel_done",
                            })
                            _call_outcome = "success"
                            end_transcript(_call_id)
                            record_call_outcome(_call_id, _call_outcome)
                            clear_session(session_id)

                            continue

            # booking confirmation (only if not rescheduling)
            if nlu.get("intent") == "confirm" and not session.get("reschedule_mode"):

                if all(session["slots"].get(k) for k in required):

                    state_machine.transition(
                        "CONFIRMED",
                        metadata={"reason": "user_confirmed"}
                    )
                    
                    record_state_transition(appointment_id, "TENTATIVE", "CONFIRMED", _call_id)
                    update_fsm_state(session_id, "CONFIRMED")
            # ---------------------------

            if state_machine.get_state() == "CONFIRMED" and not session.get("appointment_saved"):

                name = session["slots"].get("name")
                email = session["slots"].get("email")
                service = session["slots"].get("service")
                date = session["slots"].get("date")
                time = session["slots"].get("time")

                # Safe date parsing — normalize relative strings first, then guard None
                from backend.nlu import normalize_relative_date as _nrd2
                _date_clean = _nrd2(date) or date
                parsed_date = dateparser.parse(_date_clean)
                if not parsed_date:
                    session["slots"].pop("date", None)
                    session["readback_done"] = False
                    save_session(session_id, session)
                    await websocket.send_json({
                        "type": "assistant_reply",
                        "text": "I had trouble reading that date. Could you please say the date again?",
                        "state": state_machine.get_state()
                    })
                    continue
                formatted_date = parsed_date.strftime("%Y-%m-%d")

                # Safe time parsing — guard None
                _time_obj = dateparser.parse(time) if time else None
                if not _time_obj:
                    session["slots"].pop("time", None)
                    session["readback_done"] = False
                    save_session(session_id, session)
                    await websocket.send_json({
                        "type": "assistant_reply",
                        "text": "I had trouble reading that time. What time would you prefer?",
                        "state": state_machine.get_state()
                    })
                    continue
                parsed_time = _time_obj.strftime("%H:%M:%S")

                if is_doctor_on_leave(formatted_date):

                    await websocket.send_json({
                        "type": "assistant_reply",
                        "text": "Doctor is on leave that day. Please choose another date.",
                        "state": state_machine.get_state()
                    })

                    continue

                # TC064 / TC066: block Sundays and holidays before conflict check
                slots_check = generate_available_slots(formatted_date)
                if isinstance(slots_check, dict) and "error" in slots_check:
                    reply = slots_check["error"]
                    next_open = slots_check.get("next_open_date")
                    if next_open:
                        reply += f" Would you like to book on {next_open} instead?"
                        session["suggested_next_date"] = next_open
                        save_session(session_id, session)
                    await websocket.send_json({
                        "type": "assistant_reply",
                        "text": reply,
                        "state": state_machine.get_state()
                    })
                    continue

                conflict = check_doctor_time_conflict(
                    formatted_date,
                    parsed_time
                )

                if conflict == "BUSY":

                    slots = generate_available_slots(formatted_date)

                    reply = f"Doctor is busy at that time. Available slots are {', '.join(slots)}"

                    await websocket.send_json({
                        "type": "assistant_reply",
                        "text": reply,
                        "state": state_machine.get_state()
                    })

                    continue


                normalized_datetime = normalize_datetime(date, time)
               
                # 🚫 Prevent past booking
                if normalized_datetime == "PAST_TIME":

                    await websocket.send_json({
                        "type": "assistant_reply",
                        "text": "You cannot book past date or time. Please choose a future slot.",
                        "state": state_machine.get_state()
                    })

                    continue

                start_dt = datetime.strptime(
                    normalized_datetime,
                    "%Y-%m-%d %H:%M:%S"
                )

                # 🚫 Block bookings outside business hours (9am–6pm)
                from backend.google_calendar import BUSINESS_START, BUSINESS_END
                if start_dt.hour < BUSINESS_START or start_dt.hour >= BUSINESS_END:
                    slots = generate_available_slots(formatted_date)
                    slots_hint = f" Available slots are: {', '.join(slots)}." if isinstance(slots, list) and slots else ""
                    session["slots"].pop("time", None)
                    save_session(session_id, session)
                    await websocket.send_json({
                        "type": "assistant_reply",
                        "text": f"Appointments are only available between {BUSINESS_START}am and {BUSINESS_END - 12}pm.{slots_hint} What time works for you?",
                        "state": state_machine.get_state()
                    })
                    continue

                end_dt = start_dt + timedelta(hours=1)

                # log calendar errors — surface slot-conflict messages to user
                try:
                    event_id = create_event(
                        start_datetime=start_dt.isoformat(),
                        service=service,
                        summary=f"{service}-{name}",
                        description="Booked via ALVA",
                        attendee_email=email
                    )
                except Exception as _cal_err:
                    _cal_err_msg = str(_cal_err)
                    log_error(_call_id, "calendar", "failure",
                              detail=_cal_err_msg, recovery_action="slot_conflict_or_error")

                    # If the error is a slot-conflict, clear time and tell user naturally
                    _is_slot_conflict = (
                        "already booked" in _cal_err_msg.lower()
                        or "fully booked" in _cal_err_msg.lower()
                    )
                    if _is_slot_conflict:
                        session["slots"].pop("time", None)
                        session["readback_done"] = False
                        state_machine.transition("TENTATIVE",
                                                  metadata={"reason": "slot_conflict_rollback"})
                        save_session(session_id, session)
                        log_turn(_call_id, "alva", _cal_err_msg)
                        _turn_latency_ms = _analytics_time.monotonic() * 1000 - _turn_start_ms
                        record_latency(_turn_latency_ms, call_id=_call_id)
                        await websocket.send_json({
                            "type":  "assistant_reply",
                            "text":  _cal_err_msg,
                            "state": state_machine.get_state(),
                        })
                        continue

                    # Non-slot error (auth failure, network, etc.) — save without event
                    event_id = None

                create_appointment(
                    name=name,
                    email=email,
                    service=service,
                    date_time=normalized_datetime,
                    state="CONFIRMED",
                    google_event_id=event_id,
                    previous_appointment_id=session.get("previous_appointment_id")
                )

                session["appointment_saved"] = True
                session.pop("previous_appointment_id", None)   # TC083: clear after use
                # session["slots"] = {}  # clear slots after booking
                save_session(session_id, session)

                # ── Real-time broadcast: appointment created ─────────────────
                try:
                    await broadcast_event("appointment_created", {
                        "name":     name,
                        "email":    email,
                        "service":  service,
                        "date_time": normalized_datetime,
                        "state":    "CONFIRMED",
                        "source":   "voice_assistant",
                    })
                except Exception as _be:
                    print(f"[main] broadcast appointment_created failed: {_be}")
                # ──────────────────────────────────────────────────────────────

                # ── Booking success: confirmation + warm farewell + session end ──
                _booked_name    = name or "there"
                _booked_service = service or "appointment"
                _booked_dt      = normalized_datetime[:16]   # "YYYY-MM-DD HH:MM"
                _booked_email   = email

                reply = (
                    f"Your {_booked_service} appointment is confirmed for {_booked_dt}. "
                    f"Thank you, {_booked_name}! We look forward to seeing you. "
                    f"Take care and have a wonderful day. Goodbye!"
                )

                log_turn(_call_id, "alva", reply)
                _turn_latency_ms = _analytics_time.monotonic() * 1000 - _turn_start_ms
                record_latency(_turn_latency_ms, call_id=_call_id)

                await websocket.send_json({
                    "type":        "assistant_reply",
                    "text":        reply,
                    "state":       state_machine.get_state(),
                    "session_end": True,          # frontend can close the UI / mic
                    "mode":        "booking_done",
                })

                # Mark call as successful and end transcript
                _call_outcome = "success"
                end_transcript(_call_id)
                record_call_outcome(_call_id, _call_outcome)
                clear_session(session_id)

                continue


            # ---------------------------
            # CANCEL APPOINTMENT
            # ---------------------------

            if nlu.get("intent") == "cancel":

                if not session.get("cancel_confirm"):

                    session["cancel_confirm"] = True
                    save_session(session_id, session)

                    await websocket.send_json({
                        "type": "assistant_reply",
                        "text": "Are you sure you want to cancel your appointment?",
                        "state": state_machine.get_state()
                    })

                    continue

                email = session.get("feedback_email") or session["slots"].get("email")

                appointment = get_last_appointment_by_email(email)

                if not appointment:

                    reply = "No active appointment found to cancel."

                else:

                    if appointment.get("google_event_id"):
                        try:
                            delete_event(appointment["google_event_id"])
                        except Exception as e:
                            print("Calendar delete skipped:", e)

                    update_appointment_status(appointment["id"], "CANCELLED")

                    session["cancel_confirm"] = False
                    save_session(session_id, session)

                    # ── Real-time broadcast ─────────────────────────────────
                    try:
                        await broadcast_event("appointment_updated", {
                            "id":     appointment["id"],
                            "status": "CANCELLED",
                            "source": "voice_assistant",
                        })
                    except Exception as _be:
                        print(f"[main] broadcast direct-cancel failed: {_be}")
                    # ────────────────────────────────────────────────────────

                    _dc_name = session["slots"].get("name", "")
                    _dc_farewell = f" {_dc_name}," if _dc_name else ","
                    reply = (
                        f"Your appointment has been successfully cancelled. "
                        f"Thank you{_dc_farewell} we hope to see you again soon. "
                        f"Take care and have a wonderful day. Goodbye!"
                    )

                await websocket.send_json({
                    "type": "assistant_reply",
                    "text": reply,
                    "state": state_machine.get_state(),
                    "session_end": True,
                    "mode": "cancel_done",
                })
                _call_outcome = "success"
                end_transcript(_call_id)
                record_call_outcome(_call_id, _call_outcome)
                clear_session(session_id)

                continue


            # ---------------------------
            # RESCHEDULE REQUEST
            # ---------------------------

            if nlu.get("intent") == "reschedule":

                email = session.get("feedback_email") or session["slots"].get("email")
                appointment = None

                if email:
                    appointment = get_last_appointment_by_email(email)

                # No email yet — ask for it
                if not email:
                    session["reschedule_mode"] = True
                    session["slots"].pop("date", None)
                    session["slots"].pop("time", None)
                    save_session(session_id, session)
                    from backend.dialogue_manager import _llm_reschedule_reply
                    await websocket.send_json({
                        "type": "assistant_reply",
                        "text": _llm_reschedule_reply("ASK_EMAIL"),
                        "state": state_machine.get_state()
                    })
                    continue

                # Email known but no appointment found — Bug #1 fix
                if not appointment:
                    session["reschedule_mode"] = False
                    save_session(session_id, session)
                    from backend.dialogue_manager import _llm_reschedule_reply
                    await websocket.send_json({
                        "type": "assistant_reply",
                        "text": _llm_reschedule_reply("NO_APPT"),
                        "state": state_machine.get_state()
                    })
                    continue

                # ✅ Appointment found — enter reschedule flow
                session["reschedule_mode"] = True
                session["slots"].pop("date", None)
                session["slots"].pop("time", None)
                save_session(session_id, session)
                from backend.dialogue_manager import _llm_reschedule_reply
                await websocket.send_json({
                    "type": "assistant_reply",
                    "text": _llm_reschedule_reply("ASK_DATE"),
                    "state": state_machine.get_state()
                })
                continue

            # ---------------------------
            # RESCHEDULE FLOW
            # ---------------------------

            if session.get("reschedule_mode"):

                # ── Early exit: user changed their mind or wants to confirm ────
                _NO_RESCHEDULE_PHRASES = {
                    "no", "nope", "don't need", "don't want", "cancel reschedule",
                    "forget it", "never mind", "nevermind", "skip", "stop",
                    "i don't need reschedule", "i don't want to reschedule",
                    "no reschedule", "not reschedule", "i changed my mind",
                    # cancellation variants
                    "no cancellation", "no cancel", "not cancel",
                    "don't need cancellation", "don't need any cancellation",
                    "i don't need any cancellation", "i don't need to cancel",
                    # combined reschedule + cancellation phrases
                    "no reschedule or cancellation", "no reschedule or cancel",
                    "don't need reschedule or cancellation",
                    "i don't need reschedule or cancellation",
                    "i don't need any reschedule or cancellation",
                    "no changes needed", "no changes", "no change",
                    # ASR mis-transcription variants
                    "no channel", "don't need any channel",
                }
                _rs_text_lower = text.lower().strip()
                _user_wants_exit_reschedule = (
                    _rs_text_lower in _NO_RESCHEDULE_PHRASES
                    or any(p in _rs_text_lower for p in _NO_RESCHEDULE_PHRASES)
                )
                _user_wants_confirm_instead = (
                    not session.get("reschedule_awaiting_confirm")  # let handle_reschedule_dialogue handle yes/no during confirm step
                    and (
                        nlu.get("intent") == "confirm"
                        or _rs_text_lower in {"confirm", "yes", "okay", "ok", "proceed", "go ahead",
                                              "book it", "that's fine", "sounds good", "correct",
                                              "that's correct", "yes confirm", "keep it"}
                    )
                )
                if _user_wants_exit_reschedule or _user_wants_confirm_instead:
                    session["reschedule_mode"] = False
                    session["slots"].pop("date", None)
                    session["slots"].pop("time", None)
                    save_session(session_id, session)
                    if _user_wants_confirm_instead:
                        # Re-route as confirm so the booking flow handles it
                        nlu["intent"] = "confirm"
                        # Fall through to confirm handling below
                    else:
                        from backend.dialogue_manager import _llm_reschedule_reply
                        reply = _llm_reschedule_reply("CANCEL")
                        log_turn(_call_id, "alva", reply)
                        await websocket.send_json({
                            "type": "assistant_reply",
                            "text": reply,
                            "state": state_machine.get_state(),
                        })
                        continue

                # ── Step 0: Need email to look up appointment ─────────────────
                _rs_email = session.get("feedback_email") or session["slots"].get("email")
                if not _rs_email:
                    from backend.dialogue_manager import _llm_reschedule_reply
                    await websocket.send_json({
                        "type": "assistant_reply",
                        "text": _llm_reschedule_reply("ASK_EMAIL"),
                        "state": state_machine.get_state()
                    })
                    continue

                # ── Steps 1-3: date collection → time collection → confirm ───
                # All dialogue logic lives in dialogue_manager.handle_reschedule_dialogue
                # When ask_time is returned, also show available slots from calendar.
                _rs_result = handle_reschedule_dialogue(session, text, nlu)
                save_session(session_id, session)

                if _rs_result["action"] == "ask_time":
                    _rs_date_val = session["slots"].get("date")
                    _rs_base_reply = _rs_result["reply"]
                    if _rs_date_val:
                        try:
                            import re as _re_rs
                            _rs_fmt_date = _rs_date_val if _re_rs.match(r"^\d{4}-\d{2}-\d{2}$", str(_rs_date_val)) else dateparser.parse(_rs_date_val).strftime("%Y-%m-%d")
                            _rs_avail = generate_available_slots(_rs_fmt_date)
                            if isinstance(_rs_avail, dict) and "error" in _rs_avail:
                                _rs_base_reply = _rs_avail["error"]
                                _rs_next = _rs_avail.get("next_open_date")
                                if _rs_next:
                                    _rs_base_reply += f" Would you like to reschedule to {_rs_next} instead?"
                                    session["suggested_next_date"] = _rs_next
                                    save_session(session_id, session)
                            elif not _rs_avail:
                                _rs_base_reply = "There are no available slots on that date. Please choose another date."
                                session["slots"].pop("date", None)
                                save_session(session_id, session)
                            else:
                                # Pass real slots to LLM so it generates ONE reply using them
                                from backend.dialogue_manager import _llm_reschedule_reply
                                _rs_base_reply = _llm_reschedule_reply(
                                    "ASK_TIME",
                                    {"new_date": _rs_fmt_date, "available_slots": ", ".join(_rs_avail)}
                                )
                        except Exception as _rs_err:
                            print(f"[main] reschedule slot lookup error: {_rs_err}")
                    await websocket.send_json({
                        "type": "assistant_reply",
                        "text": _rs_base_reply,
                        "state": state_machine.get_state()
                    })
                    continue

                if _rs_result["action"] in ("ask_date", "confirm"):
                    await websocket.send_json({
                        "type": "assistant_reply",
                        "text": _rs_result["reply"],
                        "state": state_machine.get_state()
                    })
                    continue

                # action == "save" — proceed to DB/calendar save
                date = _rs_result["date"]
                time = _rs_result["time"]

                if not date or not time:
                    from backend.dialogue_manager import _llm_reschedule_reply
                    await websocket.send_json({
                        "type": "assistant_reply",
                        "text": _llm_reschedule_reply("ASK_DATE"),
                        "state": state_machine.get_state()
                    })
                    session["slots"].pop("date", None)
                    session["slots"].pop("time", None)
                    save_session(session_id, session)
                    continue

                email = session.get("feedback_email") or session["slots"].get("email")
                appointment = get_last_appointment_by_email(email) if email else None

                if not appointment:
                    await websocket.send_json({
                        "type": "assistant_reply",
                        "text": "No active appointment found to reschedule. Please book a new appointment.",
                        "state": state_machine.get_state()
                    })
                    session["reschedule_mode"] = False
                    save_session(session_id, session)
                    continue

                normalized_datetime = normalize_datetime(date, time)

                if normalized_datetime == "PAST_TIME":
                    # Clear time so patient picks again; keep date
                    session["slots"].pop("time", None)
                    session["reschedule_awaiting_confirm"] = False
                    save_session(session_id, session)
                    await websocket.send_json({
                        "type": "assistant_reply",
                        "text": "That time has already passed. Please choose a future time slot.",
                        "state": state_machine.get_state()
                    })
                    continue

                start_dt = datetime.strptime(normalized_datetime, "%Y-%m-%d %H:%M:%S")
                _rs_save_date_str = start_dt.strftime("%Y-%m-%d")

                # Bug #4 fix — doctor leave check (missing from original)
                if is_doctor_on_leave(_rs_save_date_str):
                    session["slots"].pop("date", None)
                    session["slots"].pop("time", None)
                    session["reschedule_awaiting_confirm"] = False
                    save_session(session_id, session)
                    await websocket.send_json({
                        "type": "assistant_reply",
                        "text": "I'm sorry, the doctor is on leave that day. Please choose a different date.",
                        "state": state_machine.get_state()
                    })
                    continue

                # Bug #4 fix — closed day / holiday check (missing from original)
                _rs_open_check = generate_available_slots(_rs_save_date_str)
                if isinstance(_rs_open_check, dict) and "error" in _rs_open_check:
                    session["slots"].pop("date", None)
                    session["slots"].pop("time", None)
                    session["reschedule_awaiting_confirm"] = False
                    _rs_err_reply = _rs_open_check["error"]
                    _rs_next_open = _rs_open_check.get("next_open_date")
                    if _rs_next_open:
                        _rs_err_reply += f" The next available date is {_rs_next_open}. Would you like to reschedule to that date?"
                        session["suggested_next_date"] = _rs_next_open
                    save_session(session_id, session)
                    await websocket.send_json({
                        "type": "assistant_reply",
                        "text": _rs_err_reply,
                        "state": state_machine.get_state()
                    })
                    continue

                # 🚫 Block reschedule outside business hours (9am–6pm)
                from backend.google_calendar import BUSINESS_START, BUSINESS_END
                if start_dt.hour < BUSINESS_START or start_dt.hour >= BUSINESS_END:
                    _rs_slots_bh = generate_available_slots(_rs_save_date_str)
                    _rs_hint_bh = f" Available slots: {', '.join(_rs_slots_bh)}." if isinstance(_rs_slots_bh, list) and _rs_slots_bh else ""
                    session["slots"].pop("time", None)
                    session["reschedule_awaiting_confirm"] = False
                    save_session(session_id, session)
                    await websocket.send_json({
                        "type": "assistant_reply",
                        "text": f"Appointments are only available between {BUSINESS_START}am and {BUSINESS_END - 12}pm.{_rs_hint_bh} What time works for you?",
                        "state": state_machine.get_state()
                    })
                    continue

                if appointment.get("google_event_id"):
                    try:
                        delete_event(appointment["google_event_id"])
                    except Exception as e:
                        print("Calendar delete skipped:", e)

                # log calendar errors on reschedule — surface slot-conflict to user
                try:
                    event_id = create_event(
                        start_datetime=start_dt.isoformat(),
                        service=appointment["service"],
                        summary=f"{appointment['service']}-{appointment['name']}",
                        description="Rescheduled via ALVA",
                        attendee_email=email
                    )
                except Exception as _cal_err:
                    _rs_cal_err_msg = str(_cal_err)
                    log_error(_call_id, "calendar", "failure",
                              detail=_rs_cal_err_msg, recovery_action="slot_conflict_or_error")

                    # If the error is a slot-conflict, clear time and tell user naturally
                    _rs_is_slot_conflict = (
                        "already booked" in _rs_cal_err_msg.lower()
                        or "fully booked" in _rs_cal_err_msg.lower()
                    )
                    if _rs_is_slot_conflict:
                        session["slots"].pop("time", None)
                        session["reschedule_awaiting_confirm"] = False
                        save_session(session_id, session)
                        log_turn(_call_id, "alva", _rs_cal_err_msg)
                        _turn_latency_ms = _analytics_time.monotonic() * 1000 - _turn_start_ms
                        record_latency(_turn_latency_ms, call_id=_call_id)
                        await websocket.send_json({
                            "type":  "assistant_reply",
                            "text":  _rs_cal_err_msg,
                            "state": state_machine.get_state(),
                        })
                        continue

                    # Non-slot error — save reschedule without calendar event
                    event_id = None

                update_appointment_datetime(appointment["id"], normalized_datetime)
                update_google_event_id(appointment["id"], event_id)
                update_appointment_status(appointment["id"], "RESCHEDULED")

                # ── Real-time broadcast ─────────────────────────────────
                try:
                    await broadcast_event("appointment_updated", {
                        "id":        appointment["id"],
                        "status":    "RESCHEDULED",
                        "date_time": normalized_datetime,
                        "source":    "voice_assistant",
                    })
                except Exception as _be:
                    print(f"[main] broadcast reschedule failed: {_be}")
                # ────────────────────────────────────────────────────────

                # Bug #3 fix — record the ACTUAL previous FSM state, not hardcoded "CONFIRMED"
                _prev_fsm_state = state_machine.get_state()
                state_machine.transition(
                    "RESCHEDULED",
                    metadata={"reason": "user_rescheduled"}
                )
                # TC089 — use real previous state so re-reschedule logs correctly
                record_state_transition(appointment_id, _prev_fsm_state, "RESCHEDULED", _call_id)
                update_fsm_state(session_id, "RESCHEDULED")

                session["reschedule_mode"] = False
                save_session(session_id, session)

                _rs_name = session["slots"].get("name", "")
                _farewell_name = f" {_rs_name}," if _rs_name else ","
                await websocket.send_json({
                    "type": "assistant_reply",
                    "text": (
                        f"Done! Your appointment has been rescheduled to {normalized_datetime[:16]}. "
                        f"A confirmation will be sent to your email. "
                        f"Thank you{_farewell_name} have a wonderful day. Take care and stay healthy. Goodbye!"
                    ),
                    "state": state_machine.get_state(),
                    "mode": "reschedule_done",
                    "session_end": True,
                })
                _call_outcome = "success"
                end_transcript(_call_id)
                record_call_outcome(_call_id, _call_outcome)
                clear_session(session_id)
                continue
            # ---------------------------

            # Guard: never let the generic AI handle reschedule turns.
            if session.get("reschedule_mode"):
                from backend.dialogue_manager import _llm_reschedule_reply
                _rs_date = session["slots"].get("date")
                _rs_text = _llm_reschedule_reply("ASK_DATE") if not _rs_date else _llm_reschedule_reply("ASK_TIME", {"new_date": _rs_date})
                await websocket.send_json({"type": "assistant_reply", "text": _rs_text, "state": state_machine.get_state()})
                continue

            # TC053: if all slots filled and readback not yet done, do readback
            _all_slots_ready = all(session["slots"].get(k) for k in ["service", "date", "time", "name", "email"])
            if _all_slots_ready and not session.get("readback_done") and nlu.get("intent") not in ("confirm",):
                reply = build_readback(session["slots"])
                session["readback_done"] = True
                save_session(session_id, session)
                reset_clarif_count(session)
                log_turn(_call_id, "alva", reply)
                _turn_latency_ms = _analytics_time.monotonic() * 1000 - _turn_start_ms
                record_latency(_turn_latency_ms, call_id=_call_id)
                await websocket.send_json({
                    "type":  "assistant_reply",
                    "text":  reply,
                    "state": state_machine.get_state(),
                })
                continue


            # TC048: if a slot is missing, ask for it directly.
            # Do NOT short-circuit on "greeting" intent — let generate_reply() handle
            # greetings naturally so ALVA says hello before asking for slots.
            _missing_prompt = get_missing_slot_prompt(session["slots"], session)
            _any_slot_filled = any(session["slots"].get(k) for k in ["service","date","time","name","email"])
            if _missing_prompt and nlu.get("intent") in (None, "unknown") and _any_slot_filled:
                # TC049: guard against infinite clarification loops
                _count = increment_clarif_count(session)
                save_session(session_id, session)
                if clarif_limit_reached(session):
                    reset_clarif_count(session)
                    save_session(session_id, session)
                    result = handle_escalation(
                        session=session,
                        call_id=session_id,
                        reason=REASON_EXPLICIT,
                        appointment_state=state_machine.get_state(),
                        extra_log_data={"trigger": "clarif_loop_limit"},
                    )
                    if result["escalated"]:
                        room = create_room(session_id, websocket, result["context_packet"])
                        session["handoff_room_id"] = room.room_id
                        _call_outcome = "escalated"
                    save_session(session_id, session)
                    await websocket.send_json({
                        "type":      "assistant_reply",
                        "text":      result["reply"],
                        "state":     state_machine.get_state(),
                        "mode":      "human_handoff",
                        "escalated": result["escalated"],
                        "no_agent":  result["no_agent"],
                        "room_id":   session.get("handoff_room_id"),
                    })
                    continue
                reply = _missing_prompt
            else:
                reset_clarif_count(session)
                save_session(session_id, session)
                reply = generate_reply(session, text)

            #  log ALVA reply ───────────────────────────────
            log_turn(_call_id, "alva", reply)
            #  record end-to-end turn latency ──────────────
            _turn_latency_ms = _analytics_time.monotonic() * 1000 - _turn_start_ms
            record_latency(_turn_latency_ms, call_id=_call_id)
            # ───────────────────────────────────────────────────────

            await websocket.send_json({
                "type": "assistant_reply",
                "text": reply,
                "state": state_machine.get_state(),
            })


    except WebSocketDisconnect:
        #  finalise analytics on disconnect ────
        unregister_websocket(websocket)
        end_transcript(_call_id)
        record_call_outcome(_call_id, _call_outcome)
        # TC058: clear session only when call reached a terminal state.
        # TC042: do NOT clear during mid-call reconnects so session survives.
        _terminal_states = {"CONFIRMED", "COMPLETED", "CANCELLED", "RESCHEDULED", "NO_SHOW"}
        if state_machine.get_state() in _terminal_states:
            clear_session(session_id)
        # if session ended mid-booking, record drop-off stage
        _session_final = get_session(session_id)
        _slots_final   = _session_final.get("slots", {})
        _fsm_final     = state_machine.get_state()
        if _fsm_final not in ("CONFIRMED", "COMPLETED", "CANCELLED", "RESCHEDULED"):
            _missing = [k for k in ["service","date","time","name","email"]
                        if not _slots_final.get(k)]
            _stage = f"collecting_{_missing[0]}" if _missing else "confirmation"
            record_dropoff(_call_id, _stage)
        # ──────────────────────────────────────────────────────────
        print("Client disconnected:", session_id)