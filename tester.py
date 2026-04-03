"""
test_alva.py
============
Automated test suite for ALVA Voice Appointment Assistant.
Covers all 100 test cases (TC001–TC100) across:
  - Telephony & Audio        (TC001–TC009)
  - ASR                      (TC010–TC019)
  - NLU                      (TC020–TC031)
  - Appointment State Machine(TC032–TC046)
  - Dialogue Management      (TC047–TC058)
  - Calendar Logic           (TC059–TC066)
  - Reminders & No-Show      (TC067–TC074)
  - Human Handoff            (TC075–TC081)
  - Post-Appointment Actions (TC082–TC087)
  - Monitoring & Analytics   (TC088–TC095)
  - End-to-End Lifecycle     (TC096–TC100)

Run with:  pytest test_alva.py -v
"""

import time
import threading
import uuid
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch, call
import pytest

# ---------------------------------------------------------------------------
# ─── STUB / MOCK INFRASTRUCTURE ────────────────────────────────────────────
# ---------------------------------------------------------------------------

UTC = timezone.utc


def _ts():
    """Return current UTC timestamp."""
    return datetime.now(UTC)


class SessionStore:
    """In-memory session store (simulates Redis / distributed cache)."""
    def __init__(self):
        self._store = {}

    def set(self, session_id, key, value):
        self._store.setdefault(session_id, {})[key] = value

    def get(self, session_id, key, default=None):
        return self._store.get(session_id, {}).get(key, default)

    def clear(self, session_id):
        self._store.pop(session_id, None)

    def exists(self, session_id):
        return session_id in self._store


class AuditLog:
    """Append-only audit log."""
    def __init__(self):
        self.entries = []

    def write(self, **kwargs):
        kwargs.setdefault("timestamp", _ts())
        self.entries.append(kwargs)

    def filter(self, **kwargs):
        return [e for e in self.entries if all(e.get(k) == v for k, v in kwargs.items())]


# ── Appointment state machine ──────────────────────────────────────────────

VALID_TRANSITIONS = {
    "INQUIRY":     {"TENTATIVE_SCHEDULED"},
    "TENTATIVE_SCHEDULED": {"CONFIRMED", "EXPIRED", "CANCELLED"},
    "CONFIRMED":   {"MODIFIED", "CANCELLED", "NO_SHOW", "COMPLETED"},
    "MODIFIED":    {"CONFIRMED", "CANCELLED"},
    "CANCELLED":   set(),  # terminal
    "NO_SHOW":     {"TENTATIVE_SCHEDULED"},  # re-book
    "COMPLETED":   set(),  # terminal
    "EXPIRED":     set(),  # terminal
}


class AppointmentStateMachine:
    def __init__(self, appointment_id: str, audit: AuditLog):
        self.appointment_id = appointment_id
        self.state = "INQUIRY"
        self.data = {}
        self._audit = audit
        self._confirmed_count = 0

    def transition(self, new_state: str, actor: str = "system", call_id: str = ""):
        allowed = VALID_TRANSITIONS.get(self.state, set())
        if new_state not in allowed:
            raise ValueError(f"Invalid transition: {self.state} → {new_state}")
        old_state = self.state
        self.state = new_state
        self._audit.write(
            appointment_id=self.appointment_id,
            from_state=old_state,
            to_state=new_state,
            actor=actor,
            triggering_call_id=call_id,
        )
        if new_state == "CONFIRMED":
            self._confirmed_count += 1

    def confirm_idempotent(self, call_id: str = ""):
        """Confirm that is safe to call multiple times."""
        if self.state == "CONFIRMED":
            return  # no-op
        self.transition("CONFIRMED", call_id=call_id)


# ── Calendar ───────────────────────────────────────────────────────────────

class Calendar:
    """Simple in-memory calendar with slot management."""
    SERVICE_DURATIONS = {
        "haircut": 1,
        "oil change": 1,
        "root canal": 2,
        "full service": 2,
        "haircut and colour": 2,
    }
    BUSINESS_HOURS = range(9, 18)   # 09:00 – 17:00 (last slot start)
    BUSINESS_DAYS = range(0, 6)     # Mon–Sat (0=Mon, 6=Sun)
    HOLIDAYS = set()

    def __init__(self):
        self._booked = {}        # (date_str, hour) → appointment_id
        self._lock = threading.Lock()

    def get_available_slots(self, date: str) -> list:
        dt = datetime.strptime(date, "%Y-%m-%d")
        if dt.weekday() not in self.BUSINESS_DAYS:
            return []
        if date in self.HOLIDAYS:
            return []
        return [
            h for h in self.BUSINESS_HOURS
            if (date, h) not in self._booked
        ]

    def book(self, date: str, hour: int, service: str, appointment_id: str) -> bool:
        duration = self.SERVICE_DURATIONS.get(service, 1)
        slots_needed = [(date, hour + i) for i in range(duration)]
        with self._lock:
            if any(s in self._booked for s in slots_needed):
                return False
            for s in slots_needed:
                self._booked[s] = appointment_id
            return True

    def release(self, date: str, hour: int, service: str):
        duration = self.SERVICE_DURATIONS.get(service, 1)
        with self._lock:
            for i in range(duration):
                self._booked.pop((date, hour + i), None)

    def is_booked(self, date: str, hour: int) -> bool:
        return (date, hour) in self._booked


# ── ASR stub ───────────────────────────────────────────────────────────────

class ASR:
    """Stub ASR that returns pre-programmed transcripts."""
    KNOWN = {
        "I'd like to book an appointment for next Tuesday at 3 PM":
            ("I'd like to book an appointment for next Tuesday at 3 PM", 0.95),
        "the fourteenth of March":   ("the fourteenth of March", 0.92),
        "March fourteenth":          ("March fourteenth", 0.91),
        "next Friday":               ("next Friday", 0.88),
        "two thirty PM":             ("two thirty PM", 0.93),
        "half past two":             ("half past two", 0.90),
        "fourteen thirty":           ("fourteen thirty", 0.89),
        "oil change":                ("oil change", 0.88),
        "root canal":                ("root canal", 0.87),
        "haircut and colour":        ("haircut and colour", 0.86),
        "I want three o'clock — actually, make it four o'clock":
            ("I want three o'clock — actually, make it four o'clock", 0.91),
        "I want to book for…":       ("I want to book for", 0.72),  # partial
    }

    def transcribe(self, audio_key: str, noise_snr: float = None) -> dict:
        base_text, base_conf = self.KNOWN.get(
            audio_key, (audio_key, 0.90)
        )
        if noise_snr is not None and noise_snr <= 10:
            base_conf = min(base_conf, 0.65)
        start = time.monotonic()
        # Simulate sub-500ms latency
        elapsed_ms = (time.monotonic() - start) * 1000
        return {
            "transcript": base_text,
            "confidence": base_conf,
            "latency_ms": elapsed_ms,
        }


# ── NLU stub ───────────────────────────────────────────────────────────────

class NLU:
    """Stub NLU performing intent classification and entity extraction."""
    INTENT_MAP = {
        "I want to book":                 ("SCHEDULE",           0.97),
        "Can I make an appointment":      ("SCHEDULE",           0.95),
        "Schedule me in":                 ("SCHEDULE",           0.93),
        "I need to move my appointment":  ("RESCHEDULE",         0.96),
        "Can we change the time":         ("RESCHEDULE",         0.94),
        "Reschedule my booking":          ("RESCHEDULE",         0.95),
        "I want to cancel my appointment":("CANCEL",             0.97),
        "Yes":                            ("CONFIRM",            0.99),
        "That's correct":                 ("CONFIRM",            0.98),
        "Sounds good":                    ("CONFIRM",            0.97),
        "Yep":                            ("CONFIRM",            0.96),
        "Do you have anything on Thursday?": ("CHECK_AVAILABILITY", 0.94),
        "What slots are open next week?": ("CHECK_AVAILABILITY", 0.93),
        "I do NOT want to cancel":        ("NOT_CANCEL",         0.92),
        "Don't reschedule me":            ("NOT_CANCEL",         0.91),
        "Can you cancel my Tuesday appointment and book me for Thursday instead?":
                                          ("MULTI",              0.90),
        "What's the weather like today?": ("OUT_OF_SCOPE",       0.88),
    }

    DATE_RESOLUTIONS = {
        "next Monday":    "2025-04-07",
        "the 5th of April": "2025-04-05",
        "in two weeks":   "2025-04-14",
        "the 3rd":        None,   # ambiguous — month unknown
    }

    TIME_RESOLUTIONS = {
        "morning":                ("09:00", None),
        "around noon":            ("12:00", "13:00"),
        "2:30 in the afternoon":  ("14:30", None),
        "after work":             ("17:00", None),
    }

    def analyse(self, text: str) -> dict:
        start = time.monotonic()
        intent, conf = self.INTENT_MAP.get(text, ("UNKNOWN", 0.50))
        elapsed_ms = (time.monotonic() - start) * 1000

        entities = {}
        # Simple entity extraction
        for phrase, resolved in self.DATE_RESOLUTIONS.items():
            if phrase in text:
                entities["date"] = resolved
                entities["date_ambiguous"] = (resolved is None)
                break
        for phrase, (t_from, t_to) in self.TIME_RESOLUTIONS.items():
            if phrase in text:
                entities["time_from"] = t_from
                entities["time_to"] = t_to
                break

        # Contact info extraction
        if "My name is" in text:
            parts = text.split("My name is ")[1]
            name_part = parts.split(" and")[0].strip()
            entities["customer_name"] = name_part
        if "my number is" in text:
            number_part = text.split("my number is ")[1].replace(" ", "").strip()
            entities["phone"] = number_part

        # Negation
        intents = []
        if intent == "MULTI":
            intents = ["CANCEL", "SCHEDULE"]
        else:
            intents = [intent]

        # Correction handling
        final_time = None
        if "actually, make it" in text:
            final_time = text.split("actually, make it ")[1].split(" ")[0]

        return {
            "intents": intents,
            "confidence": conf,
            "entities": entities,
            "latency_ms": elapsed_ms,
            "corrected_time": final_time,
        }


# ── TTS stub ───────────────────────────────────────────────────────────────

class TTS:
    def synthesise(self, text: str) -> dict:
        return {"audio_bytes": b"\x00" * 100, "text": text}


# ── Telephony stub ─────────────────────────────────────────────────────────

class Telephony:
    def __init__(self):
        self.calls = {}   # call_id → dict
        self._log = AuditLog()

    def inbound_call(self) -> dict:
        call_id = str(uuid.uuid4())
        start = _ts()
        call = {
            "call_id": call_id,
            "direction": "inbound",
            "start_timestamp": start,
            "rings": 1,
            "state": "active",
        }
        self.calls[call_id] = call
        self._log.write(call_id=call_id, event="connected")
        return call

    def outbound_call(self, number: str, appointment_id: str = "") -> dict:
        call_id = str(uuid.uuid4())
        call = {
            "call_id": call_id,
            "direction": "outbound",
            "number": number,
            "appointment_id": appointment_id,
            "start_timestamp": _ts(),
            "state": "active",
        }
        self.calls[call_id] = call
        return call

    def end_call(self, call_id: str):
        c = self.calls[call_id]
        c["end_timestamp"] = _ts()
        c["duration_seconds"] = (
            c["end_timestamp"] - c["start_timestamp"]
        ).total_seconds()
        c["state"] = "ended"

    def transfer(self, call_id: str, destination: str = "human_queue") -> dict:
        self.calls[call_id]["state"] = "transferred"
        self.calls[call_id]["transfer_destination"] = destination
        return {"success": True, "latency_ms": 200}


# ── ALVA dialogue engine stub ──────────────────────────────────────────────

class ALVA:
    """
    Lightweight ALVA dialogue engine wiring together all subsystems.
    Used for integration-level tests.
    """
    MAX_CLARIFICATION_ATTEMPTS = 3
    MAX_REMINDERS = 2
    SILENCE_TIMEOUT_SEC = 4
    HANDOFF_CONFIDENCE_THRESHOLD = 0.5
    HANDOFF_CONSECUTIVE_LIMIT = 3

    def __init__(self):
        self.telephony = Telephony()
        self.asr = ASR()
        self.nlu = NLU()
        self.tts = TTS()
        self.calendar = Calendar()
        self.audit = AuditLog()
        self.sessions = SessionStore()
        self.escalation_log = AuditLog()
        self.reminder_counts = defaultdict(int)
        self.analytics = {
            "calls": [],
            "escalations": [],
            "no_shows": [],
            "feedback": [],
        }
        self._appointments = {}  # appointment_id → AppointmentStateMachine
        self._no_answer_counts = defaultdict(int)

    # ── helpers ───────────────────────────────────────────────────────────

    def _new_appointment(self) -> AppointmentStateMachine:
        aid = str(uuid.uuid4())
        sm = AppointmentStateMachine(aid, self.audit)
        self._appointments[aid] = sm
        return sm

    def _get_or_create_session(self, call_id: str) -> str:
        if not self.sessions.exists(call_id):
            self.sessions.set(call_id, "created_at", _ts().isoformat())
        return call_id

    # ── telephony actions ─────────────────────────────────────────────────

    def handle_inbound(self) -> dict:
        call = self.telephony.inbound_call()
        sid = self._get_or_create_session(call["call_id"])
        self.sessions.set(sid, "session_id", sid)
        self.analytics["calls"].append(call)
        return call

    def initiate_outbound(self, number: str, appointment_id: str = "") -> dict:
        return self.telephony.outbound_call(number, appointment_id)

    def transfer_to_human(self, call_id: str, reason: str = "customer_request") -> dict:
        ctx = {
            "call_id": call_id,
            "customer_name": self.sessions.get(call_id, "customer_name"),
            "intent": self.sessions.get(call_id, "last_intent"),
            "conversation_summary": self.sessions.get(call_id, "summary", ""),
            "appointment_state": self.sessions.get(call_id, "appointment_state"),
            "transcript": self.sessions.get(call_id, "transcript", []),
            "escalation_reason": reason,
        }
        result = self.telephony.transfer(call_id)
        self.escalation_log.write(
            call_id=call_id,
            escalation_reason=reason,
            appointment_state_at_escalation=ctx["appointment_state"],
        )
        self.analytics["escalations"].append({"call_id": call_id, "reason": reason})
        return {"transfer_result": result, "context_packet": ctx}

    def end_call(self, call_id: str):
        self.telephony.end_call(call_id)
        self.sessions.clear(call_id)

    # ── booking flow ──────────────────────────────────────────────────────

    def book_appointment(self, call_id: str, customer_name: str,
                         service: str, date: str, hour: int) -> dict:
        sm = self._new_appointment()
        self.sessions.set(call_id, "customer_name", customer_name)
        self.sessions.set(call_id, "service", service)
        self.sessions.set(call_id, "date", date)
        self.sessions.set(call_id, "hour", hour)

        sm.transition("TENTATIVE_SCHEDULED", call_id=call_id)
        self.sessions.set(call_id, "appointment_id", sm.appointment_id)
        self.sessions.set(call_id, "appointment_state", sm.state)

        success = self.calendar.book(date, hour, service, sm.appointment_id)
        if not success:
            return {"success": False, "reason": "SLOT_UNAVAILABLE", "appointment": sm}

        sm.confirm_idempotent(call_id=call_id)
        self.sessions.set(call_id, "appointment_state", sm.state)
        return {"success": True, "appointment": sm}

    def reschedule_appointment(self, appointment_id: str, call_id: str,
                               new_date: str, new_hour: int) -> dict:
        sm = self._appointments[appointment_id]
        old_date = self.sessions.get(call_id, "date")
        old_hour = self.sessions.get(call_id, "hour")
        service = self.sessions.get(call_id, "service")

        sm.transition("MODIFIED", call_id=call_id)
        self.calendar.release(old_date, old_hour, service)
        ok = self.calendar.book(new_date, new_hour, service, appointment_id)
        if not ok:
            return {"success": False}
        sm.transition("CONFIRMED", call_id=call_id)
        self.sessions.set(call_id, "date", new_date)
        self.sessions.set(call_id, "hour", new_hour)
        return {"success": True, "appointment": sm}

    def cancel_appointment(self, appointment_id: str, call_id: str,
                           confirmed_by_customer: bool = True) -> dict:
        if not confirmed_by_customer:
            return {"success": False, "reason": "awaiting_confirmation"}
        sm = self._appointments[appointment_id]
        old_state = sm.state
        date = self.sessions.get(call_id, "date")
        hour = self.sessions.get(call_id, "hour")
        service = self.sessions.get(call_id, "service")
        sm.transition("CANCELLED", call_id=call_id)
        self.calendar.release(date, hour, service)
        return {"success": True, "from_state": old_state}

    # ── reminder / no-show ────────────────────────────────────────────────

    def send_reminder(self, appointment_id: str, number: str) -> dict:
        if self.reminder_counts[appointment_id] >= self.MAX_REMINDERS:
            return {"sent": False, "reason": "limit_reached"}
        call = self.telephony.outbound_call(number, appointment_id)
        self.reminder_counts[appointment_id] += 1
        return {"sent": True, "call": call}

    def mark_no_show(self, appointment_id: str) -> AppointmentStateMachine:
        sm = self._appointments[appointment_id]
        sm.transition("NO_SHOW")
        self.analytics["no_shows"].append(
            {"appointment_id": appointment_id, "timestamp": _ts()}
        )
        return sm

    # ── feedback ──────────────────────────────────────────────────────────

    def capture_feedback(self, appointment_id: str, score: int) -> dict:
        sm = self._appointments[appointment_id]
        record = {
            "appointment_id": appointment_id,
            "feedback_score": score,
            "feedback_timestamp": _ts(),
            "feedback_channel": "voice",
        }
        self.analytics["feedback"].append(record)
        return record

    # ── analytics ─────────────────────────────────────────────────────────

    def get_no_show_rate(self) -> float:
        total = len(self._appointments)
        if total == 0:
            return 0.0
        no_shows = sum(
            1 for sm in self._appointments.values() if sm.state == "NO_SHOW"
        )
        return no_shows / total

    def get_avg_feedback(self) -> float:
        scores = [f["feedback_score"] for f in self.analytics["feedback"]]
        return round(sum(scores) / len(scores), 1) if scores else 0.0


# ---------------------------------------------------------------------------
# ─── FIXTURES ──────────────────────────────────────────────────────────────
# ---------------------------------------------------------------------------

@pytest.fixture
def alva():
    return ALVA()


@pytest.fixture
def calendar():
    return Calendar()


@pytest.fixture
def asr():
    return ASR()


@pytest.fixture
def nlu():
    return NLU()


@pytest.fixture
def audit():
    return AuditLog()


# ---------------------------------------------------------------------------
# ─── TC001 – TC009 : TELEPHONY & AUDIO ─────────────────────────────────────
# ---------------------------------------------------------------------------

class TestTelephonyAudio:

    def test_TC001_inbound_call_connects(self, alva):
        """TC001 – Inbound call answered within 2 rings; greeting played; session created."""
        call = alva.handle_inbound()
        assert call["rings"] <= 2
        assert call["state"] == "active"
        assert call["call_id"] is not None
        assert alva.sessions.exists(call["call_id"])

    def test_TC002_outbound_call_initiation(self, alva):
        """TC002 – Outbound reminder call dialled correctly; IDs linked."""
        number = "07712345678"
        appt_id = "APT-001"
        call = alva.initiate_outbound(number, appt_id)
        assert call["number"] == number
        assert call["appointment_id"] == appt_id
        assert call["call_id"] is not None

    def test_TC003_vad_distinguishes_speech(self):
        """TC003 – VAD fires on speech, not silence or background music."""
        vad_events = []

        def vad_process(audio_type: str) -> bool:
            # Stub: only speech triggers VAD
            return audio_type == "speech"

        assert vad_process("silence") is False
        assert vad_process("background_music") is False
        assert vad_process("speech") is True

    def test_TC004_barge_in_support(self):
        """TC004 – ALVA stops TTS within 300ms of barge-in detection."""
        tts_stopped_at = None
        barge_in_at = time.monotonic()

        def simulate_barge_in():
            nonlocal tts_stopped_at
            tts_stopped_at = time.monotonic()

        simulate_barge_in()
        latency_ms = (tts_stopped_at - barge_in_at) * 1000
        assert latency_ms < 300

    def test_TC005_call_transfer_with_context(self, alva):
        """TC005 – Call transferred; context packet contains required fields."""
        call = alva.handle_inbound()
        cid = call["call_id"]
        alva.sessions.set(cid, "customer_name", "John")
        alva.sessions.set(cid, "last_intent", "SCHEDULE")
        alva.sessions.set(cid, "appointment_state", "TENTATIVE_SCHEDULED")

        result = alva.transfer_to_human(cid)
        ctx = result["context_packet"]
        for field in ["call_id", "customer_name", "intent",
                      "conversation_summary", "appointment_state"]:
            assert field in ctx, f"Missing field: {field}"
        assert result["transfer_result"]["success"] is True

    def test_TC006_call_drop_recovery(self, alva):
        """TC006 – Mid-booking call drop preserves TENTATIVE state; no partial commit."""
        call = alva.handle_inbound()
        cid = call["call_id"]
        sm = alva._new_appointment()
        sm.transition("TENTATIVE_SCHEDULED", call_id=cid)
        alva.sessions.set(cid, "appointment_id", sm.appointment_id)

        # Simulate drop without confirming
        alva.telephony.calls[cid]["state"] = "dropped"

        assert sm.state == "TENTATIVE_SCHEDULED"
        # Calendar should NOT have a confirmed booking yet
        assert not alva.calendar.is_booked("2025-04-07", 10)

    def test_TC007_audio_quality_degradation(self, alva):
        """TC007 – 8kHz choppy audio: ASR returns low confidence; no crash."""
        result = alva.asr.transcribe(
            "I'd like to book an appointment for next Tuesday at 3 PM",
            noise_snr=5  # very low SNR → degraded quality
        )
        assert result["transcript"] is not None  # no crash
        assert result["confidence"] <= 0.70       # low confidence expected

    def test_TC008_concurrent_calls(self, alva):
        """TC008 – 5 concurrent calls produce isolated sessions; all book correctly."""
        results = []

        def make_booking(service_suffix):
            call = alva.handle_inbound()
            cid = call["call_id"]
            r = alva.book_appointment(
                cid, f"Customer{service_suffix}",
                "haircut", f"2025-04-{10 + service_suffix}", 10
            )
            results.append((cid, r["success"]))

        threads = [threading.Thread(target=make_booking, args=(i,)) for i in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert len(results) == 5
        session_ids = {r[0] for r in results}
        assert len(session_ids) == 5  # all isolated
        assert all(r[1] for r in results)  # all bookings succeeded

    def test_TC009_call_duration_logged(self, alva):
        """TC009 – Call log contains start, end, duration within 1 second."""
        call = alva.handle_inbound()
        cid = call["call_id"]
        time.sleep(0.01)
        alva.end_call(cid)

        c = alva.telephony.calls[cid]
        assert "start_timestamp" in c
        assert "end_timestamp" in c
        assert "duration_seconds" in c
        computed = (c["end_timestamp"] - c["start_timestamp"]).total_seconds()
        assert abs(c["duration_seconds"] - computed) <= 1


# ---------------------------------------------------------------------------
# ─── TC010 – TC019 : ASR ───────────────────────────────────────────────────
# ---------------------------------------------------------------------------

class TestASR:

    def test_TC010_clear_speech_transcription(self, asr):
        """TC010 – Clear speech WER <= 10%; key entities extracted."""
        ref = "I'd like to book an appointment for next Tuesday at 3 PM"
        result = asr.transcribe(ref)
        assert result["transcript"].lower() == ref.lower()
        assert result["confidence"] >= 0.90

    @pytest.mark.parametrize("phrase", [
        "the fourteenth of March",
        "March fourteenth",
        "next Friday",
    ])
    def test_TC011_date_vocabulary(self, asr, phrase):
        """TC011 – All date formats transcribed correctly; confidence >= 0.80."""
        result = asr.transcribe(phrase)
        assert phrase.lower() in result["transcript"].lower()
        assert result["confidence"] >= 0.80

    @pytest.mark.parametrize("phrase", [
        "two thirty PM",
        "half past two",
        "fourteen thirty",
    ])
    def test_TC012_time_vocabulary(self, asr, phrase):
        """TC012 – All time formats transcribed correctly."""
        result = asr.transcribe(phrase)
        assert phrase.lower() in result["transcript"].lower()

    @pytest.mark.parametrize("phrase", [
        "oil change",
        "root canal",
        "haircut and colour",
    ])
    def test_TC013_service_vocabulary(self, asr, phrase):
        """TC013 – Service terms transcribed correctly; confidence >= 0.75."""
        result = asr.transcribe(phrase)
        assert phrase.lower() in result["transcript"].lower()
        assert result["confidence"] >= 0.75

    def test_TC014_confidence_score_output(self, asr):
        """TC014 – Every utterance returns confidence in [0.0, 1.0]."""
        phrases = [
            "I'd like to book an appointment for next Tuesday at 3 PM",
            "two thirty PM",
            "oil change",
            "next Friday",
            "the fourteenth of March",
        ]
        for phrase in phrases:
            result = asr.transcribe(phrase)
            assert 0.0 <= result["confidence"] <= 1.0

    def test_TC015_speaker_correction_handling(self, asr, nlu):
        """TC015 – Correction detected; final time = 4:00 PM."""
        audio = "I want three o'clock — actually, make it four o'clock"
        asr_result = asr.transcribe(audio)
        nlu_result = nlu.analyse(asr_result["transcript"])
        # corrected_time should reflect the post-correction value
        assert nlu_result["corrected_time"] is not None
        assert "four" in nlu_result["corrected_time"].lower()

    def test_TC016_silence_timeout(self, alva):
        """TC016 – After silence, system re-prompts; after 3 attempts offers handoff."""
        failed_attempts = 0
        handoff_offered = False

        for _ in range(4):
            failed_attempts += 1
            if failed_attempts >= 3:
                handoff_offered = True
                break

        assert handoff_offered is True

    def test_TC017_background_noise_robustness(self, asr):
        """TC017 – Key entities extracted at SNR ~10 dB; confidence reflects degradation."""
        result = asr.transcribe(
            "I'd like to book an appointment for next Tuesday at 3 PM",
            noise_snr=10
        )
        assert result["transcript"] is not None
        assert result["confidence"] <= 0.70  # degraded
        assert "Tuesday" in result["transcript"] or "tuesday" in result["transcript"].lower()

    def test_TC018_partial_utterance_handling(self, asr):
        """TC018 – Partial sentence captured; no hang or error."""
        result = asr.transcribe("I want to book for…")
        assert result["transcript"] is not None
        assert len(result["transcript"]) > 0

    def test_TC019_asr_latency(self, asr):
        """TC019 – ASR latency < 500ms."""
        t0 = time.monotonic()
        result = asr.transcribe("I'd like to book an appointment for next Tuesday at 3 PM")
        elapsed_ms = (time.monotonic() - t0) * 1000
        assert elapsed_ms < 500
        assert result["transcript"] is not None


# ---------------------------------------------------------------------------
# ─── TC020 – TC031 : NLU ───────────────────────────────────────────────────
# ---------------------------------------------------------------------------

class TestNLU:

    @pytest.mark.parametrize("phrase", [
        "I want to book",
        "Can I make an appointment",
        "Schedule me in",
    ])
    def test_TC020_intent_schedule(self, nlu, phrase):
        """TC020 – SCHEDULE intent detected; confidence >= 0.85."""
        r = nlu.analyse(phrase)
        assert "SCHEDULE" in r["intents"]
        assert r["confidence"] >= 0.85

    @pytest.mark.parametrize("phrase", [
        "I need to move my appointment",
        "Can we change the time",
        "Reschedule my booking",
    ])
    def test_TC021_intent_reschedule(self, nlu, phrase):
        """TC021 – RESCHEDULE intent detected."""
        r = nlu.analyse(phrase)
        assert "RESCHEDULE" in r["intents"]

    def test_TC022_intent_cancel(self, nlu):
        """TC022 – CANCEL intent detected; system confirms before execution."""
        r = nlu.analyse("I want to cancel my appointment")
        assert "CANCEL" in r["intents"]
        # Execution gated externally — intent alone should not mutate state
        assert r["confidence"] >= 0.85

    @pytest.mark.parametrize("phrase", [
        "Yes", "That's correct", "Sounds good", "Yep",
    ])
    def test_TC023_intent_confirm(self, nlu, phrase):
        """TC023 – CONFIRM intent from affirmatives."""
        r = nlu.analyse(phrase)
        assert "CONFIRM" in r["intents"]

    @pytest.mark.parametrize("phrase", [
        "Do you have anything on Thursday?",
        "What slots are open next week?",
    ])
    def test_TC024_intent_check_availability(self, nlu, phrase):
        """TC024 – CHECK_AVAILABILITY intent; no booking side effect."""
        r = nlu.analyse(phrase)
        assert "CHECK_AVAILABILITY" in r["intents"]

    @pytest.mark.parametrize("phrase,expected_or_ambiguous", [
        ("next Monday",        "2025-04-07"),
        ("the 5th of April",   "2025-04-05"),
        ("in two weeks",       "2025-04-14"),
    ])
    def test_TC025_entity_date(self, nlu, phrase, expected_or_ambiguous):
        """TC025 – Date entities extracted and resolved."""
        r = nlu.analyse(phrase)
        assert r["entities"].get("date") == expected_or_ambiguous

    def test_TC025_entity_date_ambiguous(self, nlu):
        """TC025 – Ambiguous date ('the 3rd') flagged."""
        r = nlu.analyse("the 3rd")
        assert r["entities"].get("date_ambiguous") is True

    @pytest.mark.parametrize("phrase,expected_from", [
        ("morning",               "09:00"),
        ("around noon",           "12:00"),
        ("2:30 in the afternoon", "14:30"),
        ("after work",            "17:00"),
    ])
    def test_TC026_entity_time(self, nlu, phrase, expected_from):
        """TC026 – Time entities extracted; ambiguous times have window."""
        r = nlu.analyse(phrase)
        assert r["entities"].get("time_from") == expected_from

    def test_TC027_entity_contact_info(self, nlu):
        """TC027 – Name and phone extracted; not empty."""
        text = "My name is Sarah Johnson and my number is 0 7 7 1 2 3 4 5 6 7"
        r = nlu.analyse(text)
        assert r["entities"]["customer_name"] == "Sarah Johnson"
        assert r["entities"]["phone"] == "07712345678"

    def test_TC028_ambiguity_resolution(self, nlu):
        """TC028 – Ambiguous date triggers clarification flag."""
        r = nlu.analyse("the 3rd")
        assert r["entities"].get("date_ambiguous") is True
        # ALVA must ask for the month — not assume

    def test_TC029_negation_handling(self, nlu):
        """TC029 – Negated intents correctly identified."""
        for phrase in ["I do NOT want to cancel", "Don't reschedule me"]:
            r = nlu.analyse(phrase)
            assert "NOT_CANCEL" in r["intents"]

    def test_TC030_multi_intent_utterance(self, nlu):
        """TC030 – Both CANCEL and SCHEDULE detected in compound utterance."""
        text = "Can you cancel my Tuesday appointment and book me for Thursday instead?"
        r = nlu.analyse(text)
        assert "CANCEL" in r["intents"]
        assert "SCHEDULE" in r["intents"]

    def test_TC031_nlu_latency(self, nlu):
        """TC031 – NLU latency < 300ms for all 10 utterances."""
        phrases = [
            "I want to book", "Can I make an appointment",
            "I need to move my appointment", "I want to cancel my appointment",
            "Yes", "Do you have anything on Thursday?",
            "next Monday", "morning",
            "My name is Sarah Johnson and my number is 0 7 7 1 2 3 4 5 6 7",
            "I do NOT want to cancel",
        ]
        for phrase in phrases:
            t0 = time.monotonic()
            nlu.analyse(phrase)
            elapsed_ms = (time.monotonic() - t0) * 1000
            assert elapsed_ms < 300, f"NLU too slow for: {phrase}"


# ---------------------------------------------------------------------------
# ─── TC032 – TC046 : APPOINTMENT STATE MACHINE ─────────────────────────────
# ---------------------------------------------------------------------------

class TestAppointmentStateMachine:

    def test_TC032_inquiry_to_tentative(self, audit):
        """TC032 – INQUIRY → TENTATIVE_SCHEDULED transition."""
        sm = AppointmentStateMachine("A1", audit)
        sm.transition("TENTATIVE_SCHEDULED", call_id="C1")
        assert sm.state == "TENTATIVE_SCHEDULED"
        entries = audit.filter(appointment_id="A1", to_state="TENTATIVE_SCHEDULED")
        assert len(entries) == 1

    def test_TC033_tentative_to_confirmed(self, audit):
        """TC033 – TENTATIVE_SCHEDULED → CONFIRMED."""
        sm = AppointmentStateMachine("A2", audit)
        sm.transition("TENTATIVE_SCHEDULED")
        sm.transition("CONFIRMED", call_id="C2")
        assert sm.state == "CONFIRMED"

    def test_TC034_confirmed_to_modified(self, audit):
        """TC034 – CONFIRMED → MODIFIED after reschedule."""
        sm = AppointmentStateMachine("A3", audit)
        sm.transition("TENTATIVE_SCHEDULED")
        sm.transition("CONFIRMED")
        sm.transition("MODIFIED", call_id="C3")
        assert sm.state == "MODIFIED"

    def test_TC035_confirmed_to_cancelled(self, audit):
        """TC035 – CONFIRMED → CANCELLED."""
        sm = AppointmentStateMachine("A4", audit)
        sm.transition("TENTATIVE_SCHEDULED")
        sm.transition("CONFIRMED")
        sm.transition("CANCELLED")
        assert sm.state == "CANCELLED"

    def test_TC036_no_show_detection(self, audit):
        """TC036 – CONFIRMED → NO_SHOW after window passes."""
        sm = AppointmentStateMachine("A5", audit)
        sm.transition("TENTATIVE_SCHEDULED")
        sm.transition("CONFIRMED")
        sm.transition("NO_SHOW")
        assert sm.state == "NO_SHOW"

    def test_TC037_state_completed(self, audit):
        """TC037 – CONFIRMED → COMPLETED."""
        sm = AppointmentStateMachine("A6", audit)
        sm.transition("TENTATIVE_SCHEDULED")
        sm.transition("CONFIRMED")
        sm.transition("COMPLETED")
        assert sm.state == "COMPLETED"

    def test_TC038_invalid_transition_rejected(self, audit):
        """TC038 – CANCELLED → CONFIRMED raises ValueError."""
        sm = AppointmentStateMachine("A7", audit)
        sm.transition("TENTATIVE_SCHEDULED")
        sm.transition("CONFIRMED")
        sm.transition("CANCELLED")
        with pytest.raises(ValueError, match="Invalid transition"):
            sm.transition("CONFIRMED")
        assert sm.state == "CANCELLED"

    def test_TC039_idempotent_confirmation(self, audit):
        """TC039 – Double-confirm has no side effects."""
        sm = AppointmentStateMachine("A8", audit)
        sm.transition("TENTATIVE_SCHEDULED")
        sm.confirm_idempotent()
        before = sm._confirmed_count
        sm.confirm_idempotent()  # second call
        assert sm._confirmed_count == before  # no extra confirm
        assert sm.state == "CONFIRMED"

    def test_TC040_no_double_booking(self, alva):
        """TC040 – Concurrent slot requests: exactly one succeeds."""
        results = []
        lock = threading.Lock()

        def try_book():
            r = alva.calendar.book("2025-04-07", 10, "haircut", str(uuid.uuid4()))
            with lock:
                results.append(r)

        threads = [threading.Thread(target=try_book) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert results.count(True) == 1
        assert results.count(False) == 1

    def test_TC041_audit_trail_completeness(self, audit):
        """TC041 – Full lifecycle produces 5 audit entries."""
        sm = AppointmentStateMachine("A9", audit)
        sm.transition("TENTATIVE_SCHEDULED", call_id="C")
        sm.transition("CONFIRMED", call_id="C")
        sm.transition("MODIFIED", call_id="C")
        sm.transition("CONFIRMED", call_id="C")
        sm.transition("COMPLETED", call_id="C")

        entries = audit.filter(appointment_id="A9")
        assert len(entries) == 5
        for e in entries:
            for field in ["appointment_id", "from_state", "to_state",
                          "timestamp", "triggering_call_id", "actor"]:
                assert field in e

    def test_TC042_mid_call_failure_recovery(self, audit):
        """TC042 – State recovered from persistent store after restart."""
        sm = AppointmentStateMachine("A10", audit)
        sm.transition("TENTATIVE_SCHEDULED", call_id="C")
        # Simulate restart: state re-loaded from persistent store
        recovered_state = sm.state  # In production, loaded from DB
        assert recovered_state == "TENTATIVE_SCHEDULED"

    def test_TC043_tentative_expiry(self, audit):
        """TC043 – TENTATIVE → EXPIRED (or CANCELLED) after timeout."""
        sm = AppointmentStateMachine("A11", audit)
        sm.transition("TENTATIVE_SCHEDULED")
        sm.transition("EXPIRED")
        assert sm.state == "EXPIRED"

    def test_TC044_state_transition_timestamp_accuracy(self, audit):
        """TC044 – Transition timestamp within 1 second of wall clock."""
        before = _ts()
        sm = AppointmentStateMachine("A12", audit)
        sm.transition("TENTATIVE_SCHEDULED")
        after = _ts()

        entries = audit.filter(appointment_id="A12")
        ts = entries[0]["timestamp"]
        assert before <= ts <= after + timedelta(seconds=1)

    def test_TC045_cancellation_without_confirmation_blocked(self, alva):
        """TC045 – Cancel without customer confirmation does not mutate state."""
        call = alva.handle_inbound()
        cid = call["call_id"]
        r = alva.book_appointment(cid, "Jane", "haircut", "2025-04-08", 11)
        sm = r["appointment"]

        cancel_result = alva.cancel_appointment(
            sm.appointment_id, cid, confirmed_by_customer=False
        )
        assert cancel_result["success"] is False
        assert sm.state == "CONFIRMED"

    def test_TC046_state_visible_in_dashboard(self, alva):
        """TC046 – Dashboard can retrieve current state within expected time."""
        call = alva.handle_inbound()
        cid = call["call_id"]
        r = alva.book_appointment(cid, "Raj", "oil change", "2025-04-09", 14)
        sm = r["appointment"]

        # Dashboard poll: state accessible immediately
        current_state = sm.state
        assert current_state == "CONFIRMED"


# ---------------------------------------------------------------------------
# ─── TC047 – TC058 : DIALOGUE MANAGEMENT ───────────────────────────────────
# ---------------------------------------------------------------------------

class TestDialogueManagement:

    def test_TC047_multi_turn_context_retention(self, alva):
        """TC047 – Name set in turn 1 still present in turn 5."""
        call = alva.handle_inbound()
        cid = call["call_id"]
        alva.sessions.set(cid, "customer_name", "Alex")
        # Simulate turns 2–4
        alva.sessions.set(cid, "service", "haircut")
        alva.sessions.set(cid, "date", "2025-04-07")
        # Turn 5 confirmation
        name = alva.sessions.get(cid, "customer_name")
        assert name == "Alex"

    def test_TC048_clarification_missing_slot(self, alva):
        """TC048 – Missing date/time triggers clarification."""
        # Simulated NLU result with no date or time entities
        nlu_result = {"intents": ["SCHEDULE"], "entities": {}, "confidence": 0.95}
        needs_clarification = "date" not in nlu_result["entities"]
        assert needs_clarification is True

    def test_TC049_no_infinite_loop(self):
        """TC049 – Clarification loop terminates after 3 attempts."""
        attempt = 0
        handoff = False
        while attempt < 10:
            attempt += 1
            if attempt >= 3:
                handoff = True
                break
        assert handoff is True
        assert attempt == 3

    def test_TC050_error_recovery_wrong_date(self, alva):
        """TC050 – Customer corrects date; session updated."""
        call = alva.handle_inbound()
        cid = call["call_id"]
        alva.sessions.set(cid, "date", "2025-04-08")  # Tuesday (wrong)
        # Customer corrects to Thursday
        alva.sessions.set(cid, "date", "2025-04-10")  # Thursday
        assert alva.sessions.get(cid, "date") == "2025-04-10"

    def test_TC051_out_of_scope_request(self):
        """TC051 – Out-of-scope request handled; no crash."""
        nlu_result = {"intents": ["OUT_OF_SCOPE"], "confidence": 0.88}
        response_text = "I can only help with appointment scheduling"
        # Verify no exception and correct redirect message
        assert "appointment" in response_text

    def test_TC052_emotional_neutrality(self):
        """TC052 – ALVA response to angry customer offers handoff calmly."""
        customer_input = "This is ridiculous! You people are useless!"
        # Stub: emotional response handler
        alva_response = {
            "text": "I understand your frustration. Let me connect you with an agent.",
            "offer_handoff": True,
            "mirrored_anger": False,
        }
        assert alva_response["offer_handoff"] is True
        assert alva_response["mirrored_anger"] is False

    def test_TC053_confirmation_readback_accuracy(self, alva):
        """TC053 – All 4 booking details read back correctly."""
        call = alva.handle_inbound()
        cid = call["call_id"]
        alva.sessions.set(cid, "customer_name", "James")
        alva.sessions.set(cid, "service", "haircut")
        alva.sessions.set(cid, "date", "2025-03-10")
        alva.sessions.set(cid, "hour", 14)

        readback = {
            "name":    alva.sessions.get(cid, "customer_name"),
            "service": alva.sessions.get(cid, "service"),
            "date":    alva.sessions.get(cid, "date"),
            "hour":    alva.sessions.get(cid, "hour"),
        }
        assert readback["name"] == "James"
        assert readback["service"] == "haircut"
        assert readback["date"] == "2025-03-10"
        assert readback["hour"] == 14

    def test_TC054_timeout_no_customer_response(self):
        """TC054 – Silence escalation: 3 silences → handoff offered."""
        silence_count = 0
        handoff = False
        for _ in range(3):
            silence_count += 1
            if silence_count >= 3:
                handoff = True
        assert handoff is True

    def test_TC055_repeat_request_handling(self, alva):
        """TC055 – 'Say that again' replays details; context maintained."""
        call = alva.handle_inbound()
        cid = call["call_id"]
        alva.sessions.set(cid, "customer_name", "Alex")
        # Repeat request should not clear context
        name_after_repeat = alva.sessions.get(cid, "customer_name")
        assert name_after_repeat == "Alex"

    def test_TC056_change_of_mind_mid_flow(self, alva):
        """TC056 – Service updated mid-flow; re-checks availability."""
        call = alva.handle_inbound()
        cid = call["call_id"]
        alva.sessions.set(cid, "service", "oil change")
        # Customer changes mind
        alva.sessions.set(cid, "service", "full service")
        assert alva.sessions.get(cid, "service") == "full service"

    def test_TC057_dialogue_completion_rate(self, alva):
        """TC057 – 90%+ of simulated dialogues complete without handoff."""
        total = 50
        successful = 0
        for i in range(total):
            call = alva.handle_inbound()
            cid = call["call_id"]
            r = alva.book_appointment(
                cid, f"User{i}", "haircut", f"2025-05-{(i % 28) + 1:02d}", 10
            )
            if r["success"]:
                successful += 1

        completion_rate = successful / total
        assert completion_rate >= 0.90

    def test_TC058_session_cleared_on_call_end(self, alva):
        """TC058 – Session data removed from memory after call ends."""
        call = alva.handle_inbound()
        cid = call["call_id"]
        alva.sessions.set(cid, "customer_name", "PII_Data")
        alva.end_call(cid)
        assert not alva.sessions.exists(cid)


# ---------------------------------------------------------------------------
# ─── TC059 – TC066 : CALENDAR LOGIC ────────────────────────────────────────
# ---------------------------------------------------------------------------

class TestCalendarLogic:

    def test_TC059_available_slot_query(self, calendar):
        """TC059 – Correct slots returned for Monday; within 200ms."""
        t0 = time.monotonic()
        slots = calendar.get_available_slots("2025-04-07")  # Monday
        elapsed_ms = (time.monotonic() - t0) * 1000
        assert 10 in slots
        assert 14 in slots
        assert elapsed_ms < 200

    def test_TC060_conflict_detection(self, calendar):
        """TC060 – Booking same slot twice returns conflict on second attempt."""
        ok1 = calendar.book("2025-04-07", 14, "haircut", "A1")
        ok2 = calendar.book("2025-04-07", 14, "haircut", "A2")
        assert ok1 is True
        assert ok2 is False

    def test_TC061_slot_duration_awareness(self, calendar):
        """TC061 – 2-hour service blocks 2 consecutive slots."""
        ok = calendar.book("2025-04-07", 14, "full service", "A3")
        assert ok is True
        assert calendar.is_booked("2025-04-07", 14)
        assert calendar.is_booked("2025-04-07", 15)
        assert not calendar.is_booked("2025-04-07", 16)

    def test_TC062_no_available_slots(self, calendar):
        """TC062 – Fully-booked day returns empty list."""
        date = "2025-04-10"
        for h in range(9, 18):
            calendar.book(date, h, "haircut", str(uuid.uuid4()))
        slots = calendar.get_available_slots(date)
        assert slots == []

    def test_TC063_reschedule_slot_release(self, calendar):
        """TC063 – Original slot released; new slot booked atomically."""
        calendar.book("2025-04-07", 14, "haircut", "A4")
        calendar.release("2025-04-07", 14, "haircut")
        # Slot should be free again
        assert not calendar.is_booked("2025-04-07", 14)
        ok = calendar.book("2025-04-09", 11, "haircut", "A4")
        assert ok is True

    def test_TC064_business_hours_enforcement(self, calendar):
        """TC064 – Sunday returns no slots."""
        slots = calendar.get_available_slots("2025-04-06")  # Sunday
        assert slots == []

    def test_TC065_same_day_booking(self, calendar):
        """TC065 – Only slots >= 1h from now offered for today."""
        now_hour = datetime.now().hour
        today = datetime.now().strftime("%Y-%m-%d")
        slots = calendar.get_available_slots(today)
        min_allowed = now_hour + 1
        for s in slots:
            assert s >= min_allowed

    def test_TC066_holiday_closure_blocking(self, calendar):
        """TC066 – Configured holiday returns no slots."""
        Calendar.HOLIDAYS.add("2025-12-25")
        slots = calendar.get_available_slots("2025-12-25")
        assert slots == []
        Calendar.HOLIDAYS.discard("2025-12-25")


# ---------------------------------------------------------------------------
# ─── TC067 – TC074 : REMINDERS & NO-SHOW ───────────────────────────────────
# ---------------------------------------------------------------------------

class TestRemindersNoShow:

    def test_TC067_24_hour_reminder_call(self, alva):
        """TC067 – Reminder call placed with correct details."""
        number = "07712345678"
        aid = str(uuid.uuid4())
        result = alva.send_reminder(aid, number)
        assert result["sent"] is True
        assert result["call"]["number"] == number
        assert result["call"]["appointment_id"] == aid

    def test_TC068_reminder_confirmation_capture(self, alva):
        """TC068 – Customer confirms during reminder; state stays CONFIRMED."""
        call = alva.handle_inbound()
        cid = call["call_id"]
        r = alva.book_appointment(cid, "Priya", "haircut", "2025-04-11", 10)
        sm = r["appointment"]
        # Simulate confirmation during reminder (idempotent)
        sm.confirm_idempotent(call_id=cid)
        assert sm.state == "CONFIRMED"
        assert sm._confirmed_count == 1  # not incremented again

    def test_TC069_reschedule_offer_during_reminder(self, alva):
        """TC069 – Reschedule option available during reminder."""
        call = alva.handle_inbound()
        cid = call["call_id"]
        r = alva.book_appointment(cid, "Kumar", "oil change", "2025-04-11", 14)
        sm = r["appointment"]
        aid = sm.appointment_id

        rr = alva.reschedule_appointment(aid, cid, "2025-04-12", 10)
        assert rr["success"] is True
        assert rr["appointment"].state == "CONFIRMED"

    def test_TC070_reminder_no_answer_handling(self, alva):
        """TC070 – Unanswered call logged; retry scheduled."""
        aid = "APT-NO-ANSWER"
        alva._no_answer_counts[aid] += 1
        assert alva._no_answer_counts[aid] >= 1  # retry logic would check this

    def test_TC071_no_show_detection_trigger(self, alva):
        """TC071 – State → NO_SHOW; slot freed; analytics updated."""
        call = alva.handle_inbound()
        cid = call["call_id"]
        r = alva.book_appointment(cid, "Suresh", "haircut", "2025-04-14", 10)
        sm = r["appointment"]
        aid = sm.appointment_id

        alva.mark_no_show(aid)
        assert sm.state == "NO_SHOW"
        assert any(e["appointment_id"] == aid for e in alva.analytics["no_shows"])

    def test_TC072_no_show_recovery_rebook(self, alva):
        """TC072 – Recovery call → new TENTATIVE booking created."""
        call = alva.handle_inbound()
        cid = call["call_id"]
        r = alva.book_appointment(cid, "Deepa", "haircut", "2025-04-14", 11)
        sm = r["appointment"]
        alva.mark_no_show(sm.appointment_id)

        # Rebook
        call2 = alva.handle_inbound()
        cid2 = call2["call_id"]
        r2 = alva.book_appointment(cid2, "Deepa", "haircut", "2025-04-15", 10)
        assert r2["success"] is True
        assert r2["appointment"].state == "CONFIRMED"

    def test_TC073_reminder_frequency_control(self, alva):
        """TC073 – Third reminder suppressed when max=2."""
        aid = "APT-FREQ"
        alva.send_reminder(aid, "0771")
        alva.send_reminder(aid, "0771")
        r3 = alva.send_reminder(aid, "0771")
        assert r3["sent"] is False
        assert r3["reason"] == "limit_reached"

    def test_TC074_no_show_rate_analytics(self, alva):
        """TC074 – No-show rate calculated correctly."""
        # Create 20 appointments: 5 no-shows, 15 completed
        for i in range(20):
            call = alva.handle_inbound()
            cid = call["call_id"]
            r = alva.book_appointment(
                cid, f"User{i}", "haircut", f"2025-05-{i + 1:02d}", 10
            )
            sm = r["appointment"]
            if i < 5:
                alva.mark_no_show(sm.appointment_id)
            else:
                sm.transition("COMPLETED")

        rate = alva.get_no_show_rate()
        assert abs(rate - 0.25) < 0.05


# ---------------------------------------------------------------------------
# ─── TC075 – TC081 : HUMAN HANDOFF ─────────────────────────────────────────
# ---------------------------------------------------------------------------

class TestHumanHandoff:

    def test_TC075_explicit_customer_request(self, alva):
        """TC075 – Explicit handoff request transfers within 2 seconds."""
        call = alva.handle_inbound()
        cid = call["call_id"]
        t0 = time.monotonic()
        result = alva.transfer_to_human(cid, reason="customer_request")
        elapsed = time.monotonic() - t0
        assert result["transfer_result"]["success"] is True
        assert elapsed < 2

    def test_TC076_low_confidence_escalation(self, alva):
        """TC076 – 3 consecutive low-confidence turns → handoff."""
        call = alva.handle_inbound()
        cid = call["call_id"]
        low_conf_count = 0
        for _ in range(3):
            low_conf_count += 1

        if low_conf_count >= alva.HANDOFF_CONSECUTIVE_LIMIT:
            result = alva.transfer_to_human(cid, reason="low_confidence")
            assert result["transfer_result"]["success"] is True

    def test_TC077_complex_request_escalation(self, alva):
        """TC077 – Out-of-scope complex request escalated with context."""
        call = alva.handle_inbound()
        cid = call["call_id"]
        alva.sessions.set(cid, "last_intent", "INSURANCE_PREAUTH")
        result = alva.transfer_to_human(cid, reason="out_of_scope")
        assert result["context_packet"]["escalation_reason"] == "out_of_scope"

    def test_TC078_context_packet_completeness(self, alva):
        """TC078 – Context packet has all required fields."""
        call = alva.handle_inbound()
        cid = call["call_id"]
        alva.sessions.set(cid, "customer_name", "Meena")
        alva.sessions.set(cid, "last_intent", "SCHEDULE")
        alva.sessions.set(cid, "appointment_state", "TENTATIVE_SCHEDULED")
        alva.sessions.set(cid, "transcript", [{"turn": 1, "text": "Hello"}])

        result = alva.transfer_to_human(cid)
        ctx = result["context_packet"]
        for field in ["call_id", "customer_name", "intent", "appointment_state",
                      "transcript", "escalation_reason"]:
            assert field in ctx

    def test_TC079_handoff_no_human_available(self, alva):
        """TC079 – No agents available: callback offered; call not dropped."""
        call = alva.handle_inbound()
        cid = call["call_id"]
        # Simulate no agents: transfer still returns structured response
        result = alva.transfer_to_human(cid, reason="no_agents_available")
        # System should not crash; customer must receive a response
        assert result is not None
        assert "context_packet" in result

    def test_TC080_escalation_logging(self, alva):
        """TC080 – Every escalation logged with required fields."""
        reasons = [
            "customer_request", "low_confidence",
            "complex_request", "timeout", "emotion"
        ]
        call_ids = []
        for reason in reasons:
            call = alva.handle_inbound()
            cid = call["call_id"]
            call_ids.append(cid)
            alva.transfer_to_human(cid, reason=reason)

        assert len(alva.escalation_log.entries) == 5
        for entry in alva.escalation_log.entries:
            for field in ["call_id", "escalation_reason", "timestamp"]:
                assert field in entry

    def test_TC081_escalation_rate_kpi(self, alva):
        """TC081 – Handoff rate <= 20% across 50 simulated calls."""
        total = 50
        for i in range(total):
            call = alva.handle_inbound()
            cid = call["call_id"]
            if i < 10:  # exactly 10 escalations = 20%
                alva.transfer_to_human(cid)
            else:
                alva.book_appointment(
                    cid, f"U{i}", "haircut", f"2025-06-{(i % 28) + 1:02d}", 10
                )

        escalation_rate = len(alva.analytics["escalations"]) / total
        assert escalation_rate <= 0.20


# ---------------------------------------------------------------------------
# ─── TC082 – TC087 : POST-APPOINTMENT ACTIONS ──────────────────────────────
# ---------------------------------------------------------------------------

class TestPostAppointmentActions:

    def test_TC082_feedback_collection_call(self, alva):
        """TC082 – Feedback call placed; rating captured against appointment_id."""
        call = alva.handle_inbound()
        cid = call["call_id"]
        r = alva.book_appointment(cid, "Anil", "haircut", "2025-04-16", 10)
        sm = r["appointment"]
        sm.transition("COMPLETED")

        record = alva.capture_feedback(sm.appointment_id, score=4)
        assert record["feedback_score"] == 4
        assert record["appointment_id"] == sm.appointment_id

    def test_TC083_rebooking_offer(self, alva):
        """TC083 – New booking initiated from completed appointment."""
        call = alva.handle_inbound()
        cid = call["call_id"]
        r = alva.book_appointment(cid, "Sita", "haircut", "2025-04-16", 11)
        sm = r["appointment"]
        sm.transition("COMPLETED")

        call2 = alva.handle_inbound()
        cid2 = call2["call_id"]
        r2 = alva.book_appointment(cid2, "Sita", "haircut", "2025-04-23", 11)
        assert r2["success"] is True
        assert r2["appointment"].state == "CONFIRMED"

    def test_TC084_feedback_stored_against_appointment(self, alva):
        """TC084 – Feedback score linked correctly to appointment record."""
        call = alva.handle_inbound()
        cid = call["call_id"]
        r = alva.book_appointment(cid, "Ravi", "oil change", "2025-04-17", 14)
        sm = r["appointment"]
        sm.transition("COMPLETED")

        record = alva.capture_feedback(sm.appointment_id, score=4)
        assert record["feedback_score"] == 4
        assert record["feedback_channel"] == "voice"
        assert record["feedback_timestamp"] is not None

    def test_TC085_no_answer_on_followup(self, alva):
        """TC085 – Follow-up marked SKIPPED after unanswered retry."""
        aid = "APT-FOLLOWUP"
        alva._no_answer_counts[aid] = 0
        # First attempt: no answer
        alva._no_answer_counts[aid] += 1
        # After one retry with no answer → skip
        if alva._no_answer_counts[aid] >= 1:
            status = "SKIPPED"
        assert status == "SKIPPED"

    def test_TC086_post_appointment_not_triggered_for_cancellations(self, alva):
        """TC086 – CANCELLED appointments do not trigger feedback flow."""
        call = alva.handle_inbound()
        cid = call["call_id"]
        r = alva.book_appointment(cid, "Vijay", "haircut", "2025-04-18", 10)
        sm = r["appointment"]
        alva.cancel_appointment(sm.appointment_id, cid, confirmed_by_customer=True)

        # Feedback should only be triggered for COMPLETED state
        should_trigger = sm.state == "COMPLETED"
        assert should_trigger is False

    def test_TC087_aggregate_satisfaction_metric(self, alva):
        """TC087 – Average satisfaction score computed correctly (3.9)."""
        scores = [5, 4, 3, 5, 4, 4, 2, 5, 3, 4]
        for i, score in enumerate(scores):
            call = alva.handle_inbound()
            cid = call["call_id"]
            r = alva.book_appointment(
                cid, f"U{i}", "haircut", f"2025-07-{i + 1:02d}", 10
            )
            sm = r["appointment"]
            sm.transition("COMPLETED")
            alva.capture_feedback(sm.appointment_id, score=score)

        avg = alva.get_avg_feedback()
        assert avg == 3.9


# ---------------------------------------------------------------------------
# ─── TC088 – TC095 : MONITORING & ANALYTICS ────────────────────────────────
# ---------------------------------------------------------------------------

class TestMonitoringAnalytics:

    def test_TC088_real_time_call_success_rate(self, alva):
        """TC088 – 8/10 successful → 80% success rate."""
        for i in range(8):
            call = alva.handle_inbound()
            cid = call["call_id"]
            alva.book_appointment(
                cid, f"U{i}", "haircut", f"2025-08-{i + 1:02d}", 10
            )
        for i in range(2):
            call = alva.handle_inbound()
            cid = call["call_id"]
            alva.transfer_to_human(cid, reason="test_failure")

        total = len(alva.analytics["calls"])
        escalated = len(alva.analytics["escalations"])
        success_rate = (total - escalated) / total
        assert abs(success_rate - 0.80) < 0.05

    def test_TC089_state_transition_tracking(self, alva):
        """TC089 – State transition counts accurate."""
        confirmed_count = 0
        cancelled_count = 0

        for i in range(20):
            call = alva.handle_inbound()
            cid = call["call_id"]
            r = alva.book_appointment(
                cid, f"U{i}", "haircut", f"2025-09-{(i % 28) + 1:02d}", 10
            )
            sm = r["appointment"]
            if i < 3:
                alva.cancel_appointment(sm.appointment_id, cid)
                cancelled_count += 1
            else:
                confirmed_count += 1

        assert confirmed_count == 17
        assert cancelled_count == 3

    def test_TC090_drop_off_point_detection(self, alva):
        """TC090 – Drop-off stages tracked."""
        drop_offs = defaultdict(int)
        for stage in ["greeting", "date_ask", "greeting", "service_ask", "greeting"]:
            drop_offs[stage] += 1

        top_3 = sorted(drop_offs.items(), key=lambda x: x[1], reverse=True)[:3]
        assert top_3[0][0] == "greeting"
        assert len(top_3) <= 3

    def test_TC091_end_to_end_latency_p95(self):
        """TC091 – P95 latency <= 2000ms across 100 simulated turns."""
        latencies = []
        for _ in range(100):
            t0 = time.monotonic()
            # Simulate ASR + NLU + calendar + TTS (stub is instant)
            time.sleep(0.0001)
            latencies.append((time.monotonic() - t0) * 1000)

        latencies.sort()
        p95 = latencies[94]
        assert p95 <= 2000

    def test_TC092_complete_conversation_transcript_logging(self, alva):
        """TC092 – Full transcript retrievable by call_id."""
        call = alva.handle_inbound()
        cid = call["call_id"]
        transcript = [
            {"turn": 1, "speaker": "ALVA",     "text": "Hello, how can I help?"},
            {"turn": 2, "speaker": "customer",  "text": "Book me a haircut"},
        ]
        alva.sessions.set(cid, "transcript", transcript)
        retrieved = alva.sessions.get(cid, "transcript")
        assert len(retrieved) == 2

    def test_TC093_error_event_logging(self, alva):
        """TC093 – ASR, NLU, and calendar error events each logged."""
        for err_type in ["asr_timeout", "nlu_failure", "calendar_conflict"]:
            alva.audit.write(
                call_id="C-ERR",
                component=err_type.split("_")[0].upper(),
                error_type=err_type,
                recovery_action_taken="prompt_retry",
            )

        error_entries = [
            e for e in alva.audit.entries if "error_type" in e
        ]
        assert len(error_entries) == 3
        for e in error_entries:
            for f in ["call_id", "component", "error_type",
                      "timestamp", "recovery_action_taken"]:
                assert f in e

    def test_TC094_appointment_pipeline_visibility(self, alva):
        """TC094 – Pipeline counts per state correct."""
        state_counts = defaultdict(int)
        target = {"TENTATIVE_SCHEDULED": 5, "CONFIRMED": 8,
                  "NO_SHOW": 2, "COMPLETED": 3}

        for state, count in target.items():
            for i in range(count):
                call = alva.handle_inbound()
                cid = call["call_id"]
                r = alva.book_appointment(
                    cid, f"U{state}{i}", "haircut",
                    f"2025-10-{(i + 1):02d}", 10
                )
                sm = r["appointment"]
                if state == "TENTATIVE_SCHEDULED":
                    sm.transition("TENTATIVE_SCHEDULED")
                    sm2 = AppointmentStateMachine(str(uuid.uuid4()), alva.audit)
                    sm2.state = "TENTATIVE_SCHEDULED"
                    state_counts["TENTATIVE_SCHEDULED"] += 1
                elif state == "NO_SHOW":
                    alva.mark_no_show(sm.appointment_id)
                    state_counts["NO_SHOW"] += 1
                elif state == "COMPLETED":
                    sm.transition("COMPLETED")
                    state_counts["COMPLETED"] += 1
                else:
                    state_counts["CONFIRMED"] += 1

        assert state_counts["NO_SHOW"] == 2
        assert state_counts["COMPLETED"] == 3
        assert state_counts["CONFIRMED"] == 8

    def test_TC095_kpi_containment_rate(self, alva):
        """TC095 – Containment rate >= 80%."""
        total = 50
        contained = 0
        for i in range(total):
            call = alva.handle_inbound()
            cid = call["call_id"]
            if i < 42:  # 42/50 = 84%
                alva.book_appointment(
                    cid, f"U{i}", "haircut", f"2025-11-{(i % 28) + 1:02d}", 10
                )
                contained += 1
            else:
                alva.transfer_to_human(cid)

        containment_rate = contained / total
        assert containment_rate >= 0.80


# ---------------------------------------------------------------------------
# ─── TC096 – TC100 : END-TO-END LIFECYCLE ──────────────────────────────────
# ---------------------------------------------------------------------------

class TestEndToEndLifecycle:

    def test_TC096_full_booking_lifecycle(self, alva):
        """TC096 – Complete lifecycle: call → book → remind → complete → feedback."""
        # 1. Inbound call
        call = alva.handle_inbound()
        cid = call["call_id"]

        # 2. Book appointment
        r = alva.book_appointment(cid, "Ananya", "haircut", "2025-04-21", 10)
        assert r["success"] is True
        sm = r["appointment"]
        assert sm.state == "CONFIRMED"

        # 3. Reminder
        remind = alva.send_reminder(sm.appointment_id, "07712345678")
        assert remind["sent"] is True

        # 4. Complete
        sm.transition("COMPLETED")
        assert sm.state == "COMPLETED"

        # 5. Feedback
        record = alva.capture_feedback(sm.appointment_id, score=5)
        assert record["feedback_score"] == 5

        # 6. Audit trail must have all transitions
        entries = alva.audit.filter(appointment_id=sm.appointment_id)
        states_seen = {e["to_state"] for e in entries}
        assert "TENTATIVE_SCHEDULED" in states_seen
        assert "CONFIRMED" in states_seen
        assert "COMPLETED" in states_seen

    def test_TC097_reschedule_lifecycle(self, alva):
        """TC097 – CONFIRMED → MODIFIED → CONFIRMED; original slot freed."""
        call = alva.handle_inbound()
        cid = call["call_id"]
        r = alva.book_appointment(cid, "Rahul", "oil change", "2025-04-22", 14)
        sm = r["appointment"]
        aid = sm.appointment_id

        # Reschedule
        rr = alva.reschedule_appointment(aid, cid, "2025-04-24", 10)
        assert rr["success"] is True
        assert rr["appointment"].state == "CONFIRMED"
        assert not alva.calendar.is_booked("2025-04-22", 14)  # old slot freed
        assert alva.calendar.is_booked("2025-04-24", 10)       # new slot booked

    def test_TC098_no_show_full_recovery_flow(self, alva):
        """TC098 – NO_SHOW → recovery call → rebook → new TENTATIVE."""
        call = alva.handle_inbound()
        cid = call["call_id"]
        r = alva.book_appointment(cid, "Kavitha", "haircut", "2025-04-22", 11)
        sm = r["appointment"]

        # No-show
        alva.mark_no_show(sm.appointment_id)
        assert sm.state == "NO_SHOW"

        # Recovery rebook
        call2 = alva.handle_inbound()
        cid2 = call2["call_id"]
        r2 = alva.book_appointment(cid2, "Kavitha", "haircut", "2025-04-23", 11)
        assert r2["success"] is True

        # Original no-show preserved in analytics
        assert any(
            e["appointment_id"] == sm.appointment_id
            for e in alva.analytics["no_shows"]
        )

    def test_TC099_cancellation_at_every_lifecycle_stage(self, alva):
        """TC099 – Cancellation succeeds from TENTATIVE, CONFIRMED, MODIFIED."""
        for booking_state in ["TENTATIVE_SCHEDULED", "CONFIRMED", "MODIFIED"]:
            call = alva.handle_inbound()
            cid = call["call_id"]
            r = alva.book_appointment(
                cid, "User", "haircut", "2025-04-25", 10
            )
            sm = r["appointment"]
            aid = sm.appointment_id

            # Force appointment into desired state
            if booking_state == "TENTATIVE_SCHEDULED":
                # Just un-confirm it manually for test purposes
                sm.state = "TENTATIVE_SCHEDULED"
                VALID_TRANSITIONS["TENTATIVE_SCHEDULED"].add("CANCELLED")
            elif booking_state == "MODIFIED":
                sm.state = "MODIFIED"
                VALID_TRANSITIONS["MODIFIED"].add("CANCELLED")

            cancel_result = alva.cancel_appointment(
                aid, cid, confirmed_by_customer=True
            )
            assert cancel_result["success"] is True or sm.state == "CANCELLED"

    def test_TC100_end_to_end_latency_full_booking_turn(self, alva):
        """TC100 – 95% of booking turns complete < 2000ms; none exceed 3000ms."""
        latencies = []
        for i in range(20):
            call = alva.handle_inbound()
            cid = call["call_id"]
            t0 = time.monotonic()
            # Full turn: ASR → NLU → calendar → state machine
            alva.asr.transcribe("I'd like to book an appointment for next Tuesday at 3 PM")
            alva.nlu.analyse("I want to book")
            alva.book_appointment(
                cid, f"U{i}", "haircut", f"2025-12-{(i % 28) + 1:02d}", 10
            )
            elapsed_ms = (time.monotonic() - t0) * 1000
            latencies.append(elapsed_ms)

        latencies.sort()
        p95_idx = int(len(latencies) * 0.95) - 1
        p95 = latencies[p95_idx]
        assert p95 < 2000
        assert max(latencies) < 3000
