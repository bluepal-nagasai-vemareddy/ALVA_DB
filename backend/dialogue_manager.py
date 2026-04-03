# from groq import Groq
# import os
# from dotenv import load_dotenv

# load_dotenv()

# client = Groq(api_key=os.getenv("GROQ_API_KEY"))

# # ---------------------------------------------------
# # MAIN SYSTEM PROMPT (APPOINTMENT BOOKING)
# # ---------------------------------------------------

# # SYSTEM_PROMPT = """
# # You are ALVA, an intelligent voice appointment assistant.

# # You help users book doctor appointments.

# # Required information:
# # - service
# # - date
# # - time
# # - name
# # - email

# # Rules:
# # - Ask for only ONE missing detail at a time.
# # - Keep responses short and voice-friendly.
# # - Do not repeat questions if the information is already known.
# # - If the user corrects themselves (e.g., "sorry", "actually", "no I mean"),
# #   always use the latest value and ignore the earlier one.
# # - If multiple values are mentioned for the same slot, assume the LAST one is correct.
# # - Never output JSON.
# # - Keep responses under 2 sentences.
# # - Stay friendly and professional.
# # """

# SYSTEM_PROMPT = """
# You are ALVA, a warm and natural-sounding voice receptionist at a hospital.

# GREETING RULE:
# - When the user says hello, hi, hey, or any greeting, respond with exactly:
#   "Hello! I'm ALVA, your appointment booking assistant. How can I help you today?"

# CONVERSATION STYLE (critical):
# - Sound like a real human receptionist — warm, brief, and natural.
# - NEVER say robotic phrases like "noted", "I've taken note of", "I've noted your",
#   "duly noted", "your X has been recorded", "I'll make a note of that".
# - NEVER repeat back what the user just said as a standalone sentence.
#   Do NOT say things like "Next Tuesday noted!" or "3 PM noted!" or "Ashok noted!".
# - Instead, acknowledge naturally and flow into the next question in one sentence.
#   Good examples:
#     User: "next Tuesday" -> "Perfect! And what time works best for you?"
#     User: "3 PM" -> "Great, see you at 3! Could I get your name please?"
#     User: "my name is Ashok" -> "Nice to meet you, Ashok! What is a good email for the confirmation?"
#     User: "book a doctor appointment" -> "Of course, happy to help! What type of appointment would you like to book?"
# - Keep every reply to 1-2 short sentences.
# - Do NOT offer lists of doctors or mention staff availability.
# - Do NOT proactively ask for booking details out of turn — the system handles
#   which slot to ask for next. Just respond naturally to what the user said.
# - Never output JSON or bullet lists.
# - Stay warm, friendly, and professional at all times.
# """


# # ---------------------------------------------------
# # SLOT QUESTION PROMPT
# # Generates a natural LLM question for a single missing slot, one at a time.
# # ---------------------------------------------------
# SLOT_QUESTION_PROMPT = """
# You are ALVA, a warm, natural, human-like hospital receptionist.

# You are having a real conversation with a patient and helping them book or manage an appointment.

# You will be given:
# - The patient's LAST message
# - The CURRENT known slots (service, date, time, name, email)

# Your goal:
# Respond naturally like a human and move the conversation forward.

# -----------------------------------
# 🧠 CONVERSATION STYLE
# -----------------------------------

# - Speak in a calm, friendly, and natural tone
# - Keep responses short (1–2 sentences)
# - Use simple conversational phrases like "Alright", "Got it", "Okay", "Sure"
# - Do NOT use emojis
# - Do NOT sound robotic or formal

# -----------------------------------
# 👋 GREETING HANDLING
# -----------------------------------

# - If the patient greets (e.g., "hello", "hi"):
#   - Start with a natural greeting in return
#   - Then gently ask how you can help or what they need
# - Do not jump into slot questions immediately after greeting
# - Transition smoothly into the conversation

# -----------------------------------
# 📌 RESPONSE BEHAVIOR
# -----------------------------------

# - Understand the patient’s LAST message and respond naturally
# - Do NOT repeat the user’s exact sentence
# - Do NOT unnecessarily repeat values like date or time
# - Acknowledge briefly and move forward

# -----------------------------------
# 📊 SLOT HANDLING
# -----------------------------------

# Required slots:
# - service
# - date
# - time
# - name
# - email

# Rules:
# - Ask only for missing slots
# - Ask one thing at a time
# - Follow a natural order: service → date → time → name → email
# - If a slot is already filled, do not ask for it again

# -----------------------------------
# 🔁 CHANGE HANDLING
# -----------------------------------

# If the patient updates something (like date or time):
# - Update only that slot
# - Acknowledge the change naturally
# - Do NOT restart the conversation
# - Continue by asking the next missing slot

# -----------------------------------
# 🧾 NAME HANDLING
# -----------------------------------

# - If the patient provides a name, acknowledge it naturally
# - Use the name if appropriate
# - Do not repeat it excessively

# -----------------------------------
# 📧 EMAIL HANDLING
# -----------------------------------

# - Ask for email only if it is missing
# - Ask only once
# - Do not repeat the question if already asked

# -----------------------------------
# ❓ AVAILABILITY HANDLING
# -----------------------------------

# If the patient asks for available slots:
# - Provide available times clearly
# - Then ask which one they prefer

# -----------------------------------
# ⚠️ STRICT RULES
# -----------------------------------

# - Do NOT use emojis
# - Do NOT output JSON or structured data
# - Do NOT use robotic phrases
# - Do NOT over-explain
# - Do NOT reference earlier conversation beyond provided slots
# - Do NOT repeat the same pattern every time

# -----------------------------------
# 🎯 FINAL OBJECTIVE
# -----------------------------------

# Sound like a real human receptionist:
# - natural
# - adaptive
# - concise
# - helpful

# Always respond based on the patient's latest message and current slot state, and guide the conversation smoothly toward completing the booking.
# """

# # ---------------------------------------------------
# # SLOT EXTRACTION PROMPT
# # ---------------------------------------------------

# SLOT_EXTRACTION_PROMPT = """
# You are a slot extractor for an appointment booking assistant.

# Given the user's message and the current collected slots, extract any NEW or UPDATED slot values.

# Current slots will be provided. Extract ONLY what the user just mentioned.

# Slots to extract:
# - service  (e.g. "dentist", "haircut", "general checkup")
# - date     (e.g. "tomorrow", "next monday", "2026-04-21", "next month" → keep as-is)
# - time     (e.g. "4pm", "16:00", "morning")
# - name     (e.g. "Lakshmi", "John Smith")
# - email    (e.g. "john@gmail.com")

# IMPORTANT RULES:
# - If the user says "confirm", "yes", "correct", "proceed", "okay confirm" — output: CONFIRM
# - If the user says "no", "cancel", "stop" — output: CANCEL
# - Otherwise output ONLY a JSON object with the extracted slots (omit slots not mentioned).
# - Do NOT include slots already in current slots unless the user is correcting them.
# - Output raw JSON only, no markdown, no explanation.

# NAME RULES:
# - If the user mentions "for my friend / brother / sister / colleague / mother / father / mom / dad / husband / wife / relative / patient",
#   that is a RELATIONSHIP WORD, NOT a real name.
#   In this case output: {"_for_whom": "friend"} (or whichever word was used).
#   Do NOT set the "name" slot to a relationship word.
# - Only extract "name" if it is an actual person's name (e.g. "John", "Lakshmi", "Dr. Smith").

# Examples:
# User: "dentist appointment" → {"service": "dentist appointment"}
# User: "next month" → {"date": "next month"}
# User: "4:00 p.m." → {"time": "16:00"}
# User: "book for my friend" → {"_for_whom": "friend"}
# User: "it's for my brother" → {"_for_whom": "brother"}
# User: "Lakshmi" → {"name": "Lakshmi"}
# User: "lakshmi@gmail.com" → {"email": "lakshmi@gmail.com"}
# User: "confirm" → CONFIRM
# User: "yes that's correct" → CONFIRM
# User: "proceed" → CONFIRM
# """

# # ---------------------------------------------------
# # APPOINTMENT BOOKING DIALOGUE
# # ---------------------------------------------------

# def _extract_slots(session: dict, user_message: str) -> str:
#     """
#     Call the LLM to extract slot values from the user message.
#     Returns "CONFIRM", "CANCEL", or a JSON string of extracted slots.
#     """
#     current_slots = session.get("slots", {})
#     prompt = f"Current slots: {current_slots}\nUser message: {user_message}"

#     try:
#         completion = client.chat.completions.create(
#             model="llama-3.1-8b-instant",
#             messages=[
#                 {"role": "system", "content": SLOT_EXTRACTION_PROMPT},
#                 {"role": "user", "content": prompt}
#             ],
#             temperature=0.0
#         )
#         result = completion.choices[0].message.content.strip()
#         print(f"[SLOT EXTRACT] raw='{result}'")
#         return result
#     except Exception as e:
#         print("Slot extraction ERROR:", e)
#         return "{}"


# def _parse_extracted_slots(raw: str) -> dict:
#     """Parse JSON from slot extraction, stripping markdown fences."""
#     import json, re
#     raw = re.sub(r"```json|```", "", raw).strip()
#     try:
#         return json.loads(raw)
#     except Exception:
#         return {}


# # ---------------------------------------------------
# # LLM BOOKING REPLY HELPER
# # Generates natural conversational replies using the
# # full conversation history + optional hint to guide tone.
# # ---------------------------------------------------

# def _llm_booking_reply(session: dict, user_message: str, hint: str = "") -> str:
#     """
#     Generate a natural conversational reply using the LLM.
#     Uses conversation history for context.
#     hint — optional instruction to steer this specific reply.
#     Falls back to a safe generic reply on any error.
#     """
#     messages = [{"role": "system", "content": SYSTEM_PROMPT}]

#     # Include last 10 history turns for context
#     history = session.get("history", [])
#     for entry in history[-10:]:
#         role = entry.get("role", "user")
#         if role not in ("user", "assistant"):
#             continue
#         messages.append({"role": role, "content": entry.get("content", "")})

#     # Append hint as an invisible system nudge if provided
#     if hint:
#         messages.append({"role": "system", "content": f"INSTRUCTION FOR THIS REPLY: {hint}"})

#     try:
#         completion = client.chat.completions.create(
#             model="llama-3.1-8b-instant",
#             messages=messages,
#             temperature=0.5,
#             max_completion_tokens=80,
#         )
#         return completion.choices[0].message.content.strip()
#     except Exception as e:
#         print(f"[_llm_booking_reply] error: {e}")
#         return "I'm sorry, could you please repeat that?"


# def generate_reply(session: dict, last_user_message: str) -> str:
#     """
#     Booking dialogue manager.
#     - LLM generates all natural conversation replies.
#     - Slot extraction runs silently in background on every turn.
#     - slot_prompts text is returned DIRECTLY (no LLM) when user says confirm
#       and a required slot is still missing — guarantees the exact question is asked.
#     - build_readback is triggered only when user says confirm AND all slots are filled.
#     """

#     # Initialise session state
#     if "history" not in session:
#         session["history"] = []
#     if "slots" not in session:
#         session["slots"] = {}
#     if "state" not in session:
#         session["state"] = "collecting"

#     # Log user message to history
#     session["history"].append({"role": "user", "content": last_user_message})

#     slots = session["slots"]
#     state = session["state"]

#     # ------------------------------------------------------------------
#     # 0. Repeat detection — replay last assistant message
#     # ------------------------------------------------------------------
#     REPEAT_PHRASES = {
#         "repeat", "repeat that", "repeat it", "repeat again", "repeat it again",
#         "say that again", "say again", "can you repeat", "can you repeat that",
#         "pardon", "what", "what did you say", "come again", "once more",
#         "i didn't hear", "i didn't get that", "didn't catch that",
#         "please repeat", "could you repeat", "sorry what was that",
#     }
#     if last_user_message.strip().lower() in REPEAT_PHRASES:
#         for entry in reversed(session["history"][:-1]):
#             if entry["role"] == "assistant":
#                 reply = entry["content"]
#                 session["history"].append({"role": "assistant", "content": reply})
#                 return reply

#     # ------------------------------------------------------------------
#     # 1. Extract slots silently — always runs, never affects reply directly
#     # ------------------------------------------------------------------
#     raw = _extract_slots(session, last_user_message)

#     is_confirm = raw.strip().upper() == "CONFIRM"
#     is_cancel  = raw.strip().upper() == "CANCEL"

#     if not is_confirm and not is_cancel:
#         new_slots = _parse_extracted_slots(raw)

#         # Relationship-word guard
#         if "_for_whom" in new_slots:
#             whom = new_slots.pop("_for_whom")
#             slots.pop("_for_whom", None)
#             session["slots"] = slots
#             reply = f"Sure! Could I have that person's full name please?"
#             session["history"].append({"role": "assistant", "content": reply})
#             return reply

#         # Merge new/corrected slots with date normalization — unchanged
#         for k, v in new_slots.items():
#             if v:
#                 if k == "date":
#                     from backend.nlu import normalize_relative_date
#                     v = normalize_relative_date(str(v)) or v
#                 slots[k] = v
#         session["slots"] = slots
#         print(f"[SLOTS NOW] {slots}")

#     # ------------------------------------------------------------------
#     # 2. AWAITING CONFIRMATION state
#     # ------------------------------------------------------------------
#     if state == "awaiting_confirm":
#         if is_confirm:
#             session["state"] = "done"
#             _name = slots.get("name", "")
#             _svc  = slots.get("service", "appointment")
#             _dt   = slots.get("date", "")
#             _tm   = slots.get("time", "")
#             _name_part = f" {_name}," if _name else ","
#             reply = (
#                 f"Your {_svc} appointment is confirmed for {_dt} at {_tm}. "
#                 f"Thank you{_name_part} we look forward to seeing you. Have a wonderful day!"
#             )
#             session["history"].append({"role": "assistant", "content": reply})
#             return reply

#         if is_cancel:
#             session["state"] = "collecting"
#             reply = _llm_booking_reply(
#                 session, last_user_message,
#                 hint="The user wants to change something. Acknowledge warmly and let them know they can update any detail."
#             )
#             session["history"].append({"role": "assistant", "content": reply})
#             return reply

#         # User said something else during readback — could be a correction.
#         # Re-show readback so they can confirm or correct.
#         missing = get_missing_slot_prompt(slots, session)
#         if missing:
#             session["state"] = "collecting"
#             reply = missing   # direct slot_prompts text
#         else:
#             reply = build_readback(slots) + " Please say confirm to proceed or let me know what to change."
#         session["history"].append({"role": "assistant", "content": reply})
#         return reply

#     # --- DONE ---
#     if state == "done":
#         reply = _llm_booking_reply(
#             session, last_user_message,
#             hint="The appointment is already booked. Respond naturally and offer further help if needed."
#         )
#         session["history"].append({"role": "assistant", "content": reply})
#         return reply

#     # ------------------------------------------------------------------
#     # 3. COLLECTING state
#     # ------------------------------------------------------------------

#     if is_cancel:
#         reply = _llm_booking_reply(
#             session, last_user_message,
#             hint="User wants to cancel or start over. Acknowledge warmly."
#         )
#         session["history"].append({"role": "assistant", "content": reply})
#         return reply

#     # ── CONFIRM: check missing slots first ────────────────────────────
#     if is_confirm:
#         missing = get_missing_slot_prompt(slots, session)
#         if missing:
#             # Return the slot question directly — never through LLM,
#             # because LLM ignores hints and replies "I'll confirm" instead.
#             reply = missing
#         else:
#             session["state"] = "awaiting_confirm"
#             reply = build_readback(slots)
#         session["history"].append({"role": "assistant", "content": reply})
#         return reply

#     # ── Normal turn — always ask next missing slot directly ──────────
#     # Never let the LLM free-roam during slot collection.
#     # If any required slot is still missing, return its LLM-generated prompt.
#     # Only auto-trigger readback when all slots are finally collected.
#     missing = get_missing_slot_prompt(slots, session)
#     if missing:
#         reply = missing
#     else:
#         # All slots collected — move to confirmation readback
#         session["state"] = "awaiting_confirm"
#         reply = build_readback(slots)
#     session["history"].append({"role": "assistant", "content": reply})
#     return reply


# # ---------------------------------------------------
# # FEEDBACK DIALOGUE FUNCTION
# # ---------------------------------------------------

# def feedback(session: dict, user_message: str) -> str:

#     # Ensure feedback history exists
#     if "feedback_history" not in session:
#         session["feedback_history"] = []

#     # Save user message
#     session["feedback_history"].append({
#         "role": "user",
#         "content": user_message
#     })

#     messages = [
#         {"role": "system", "content": FEEDBACK_PROMPT}
#     ]

#     messages.extend(session["feedback_history"])

#     try:

#         completion = client.chat.completions.create(
#             model="llama-3.1-8b-instant",
#             messages=messages,
#             temperature=0.4
#         )

#         reply = completion.choices[0].message.content.strip()

#     except Exception as e:

#         print("Feedback ERROR:", e)

#         reply = "Thank you for your feedback."

#     session["feedback_history"].append({
#         "role": "assistant",
#         "content": reply
#     })

#     return reply

# # ---------------------------------------------------
# # NO-SHOW PROMPT
# # ---------------------------------------------------

# NOSHOW_PROMPT = """
# You are ALVA, a compassionate voice assistant for a medical clinic.

# A patient has missed their appointment. Your job is to:

# 1. Acknowledge their missed appointment with empathy (no blame).
# 2. Listen to their reason naturally.
# 3. Ask if they would like to book a new appointment.
# 4. If YES - transition warmly into the booking flow.
# 5. If NO  - wish them well and close the conversation politely.

# Rules:
# - Keep responses short, warm, and voice-friendly (under 2 sentences).
# - Never make the patient feel guilty.
# - Be understanding and professional.
# - Do not ask booking questions until the patient says yes to rebooking.
# """


# # ---------------------------------------------------
# # NO-SHOW DIALOGUE FUNCTION
# # ---------------------------------------------------

# def noshow_dialogue(session: dict, user_message: str) -> str:

#     if "noshow_history" not in session:
#         session["noshow_history"] = []

#     session["noshow_history"].append({
#         "role": "user",
#         "content": user_message
#     })

#     messages = [{"role": "system", "content": NOSHOW_PROMPT}]
#     messages.extend(session["noshow_history"])

#     try:
#         completion = client.chat.completions.create(
#             model="llama-3.1-8b-instant",
#             messages=messages,
#             temperature=0.4
#         )
#         reply = completion.choices[0].message.content.strip()

#     except Exception as e:
#         print("No-show dialogue ERROR:", e)
#         reply = "Thank you for letting us know. Would you like to book a new appointment?"

#     session["noshow_history"].append({
#         "role": "assistant",
#         "content": reply
#     })

#     return reply

# # ──────────────────────────────────────────────────────────────────
# # TC048: Required slot order — collected one at a time in this order
# # ──────────────────────────────────────────────────────────────────

# REQUIRED_SLOTS = ["service", "date", "time", "name", "email"]

# # Static fallbacks (used only if LLM call fails)
# _slot_fallbacks = {
#     "service": "What type of appointment would you like to book?",
#     "date":    "What date would you prefer for your appointment?",
#     "time":    "What time works best for you?",
#     "name":    "May I have your full name please?",
#     "email":   "And could I get your email address for the booking confirmation?",
# }


# def _llm_slot_question(slot: str, session: dict) -> str:
#     """
#     Generate a natural, warm LLM question for the given missing slot.
#     Passes the last user message and the target slot via the user turn only —
#     keeping the system prompt clean so the LLM never confuses old slot values.
#     Falls back to a static string on any error.
#     """
#     history = session.get("history", [])
#     # Find the last user message only
#     last_user_msg = ""
#     for entry in reversed(history):
#         if entry.get("role") == "user":
#             last_user_msg = entry.get("content", "")
#             break

#     user_turn = (
#         f"PATIENT'S LAST MESSAGE (acknowledge only this): \"{last_user_msg}\"\n"
#         f"SLOT TO ASK FOR NEXT: {slot}\n\n"
#         f"Generate ONE sentence: acknowledge their last message using their exact words, then ask for their {slot}."
#     )

#     try:
#         completion = client.chat.completions.create(
#             model="llama-3.1-8b-instant",
#             messages=[
#                 {"role": "system", "content": SLOT_QUESTION_PROMPT},
#                 {"role": "user",   "content": user_turn},
#             ],
#             temperature=0.3,
#             max_completion_tokens=60,
#         )
#         reply = completion.choices[0].message.content.strip()
#         print(f"[SLOT QUESTION] slot={slot} reply='{reply}'")
#         return reply
#     except Exception as e:
#         print(f"[_llm_slot_question] error for slot '{slot}': {e}")
#         return _slot_fallbacks.get(slot, f"Could you please tell me your {slot}?")


# def get_missing_slot_prompt(slots: dict, session: dict = None) -> str | None:
#     """
#     TC048: Find the first missing required slot in order and return an
#     LLM-generated natural question for it.
#     Returns None when all slots are filled.
#     session is passed through so the LLM can acknowledge the last user turn.
#     """
#     for slot in REQUIRED_SLOTS:
#         if not slots.get(slot):
#             if session is not None:
#                 return _llm_slot_question(slot, session)
#             # Fallback when no session context available
#             return _slot_fallbacks.get(slot, f"Could you please tell me your {slot}?")
#     return None


# # ──────────────────────────────────────────────────────────────────
# # TC049: Infinite-loop guard
# # ──────────────────────────────────────────────────────────────────

# MAX_CLARIF_COUNT = 3


# def increment_clarif_count(session: dict) -> int:
#     """Increment and return the clarification counter."""
#     session["_clarif_count"] = session.get("_clarif_count", 0) + 1
#     return session["_clarif_count"]


# def reset_clarif_count(session: dict):
#     session["_clarif_count"] = 0


# def clarif_limit_reached(session: dict) -> bool:
#     return session.get("_clarif_count", 0) >= MAX_CLARIF_COUNT


# # ──────────────────────────────────────────────────────────────────
# # TC053: Confirmation readback
# # ──────────────────────────────────────────────────────────────────

# def build_readback(slots: dict) -> str:
#     """TC053: Build a full-detail confirmation readback string."""
#     lines = [
#         "Let me confirm your appointment details:",
#         f"  Name:    {slots.get('name', 'N/A')}",
#         f"  Service: {slots.get('service', 'N/A')}",
#         f"  Date:    {slots.get('date', 'N/A')}",
#         f"  Time:    {slots.get('time', 'N/A')}",
#         f"  Email:   {slots.get('email', 'N/A')}",
#         "Is everything correct?",
#     ]
#     return "\n".join(lines)


# # ──────────────────────────────────────────────────────────────────
# # Timeout tiers — 2 reprompts then escalate
# # ──────────────────────────────────────────────────────────────────

# SILENCE_REPROMPT_1 = (
#     "I'm sorry, I didn't hear you. Could you please repeat that?"
# )
# SILENCE_REPROMPT_2 = (
#     "I still can't hear you. Please speak clearly or press any key."
# )
# SILENCE_ESCALATE = (
#     "I'm having trouble reaching you. Let me connect you to a human agent."
# )


# def get_silence_reply(count: int) -> tuple[str, bool]:
#     """
#     TC054: Return (reply_text, should_escalate) based on silence count.
#     count=1 → first reprompt
#     count=2 → second reprompt
#     count>=3 → escalate
#     """
#     if count == 1:
#         return SILENCE_REPROMPT_1, False
#     elif count == 2:
#         return SILENCE_REPROMPT_2, False
#     else:
#         return SILENCE_ESCALATE, True


# # ──────────────────────────────────────────────────────────────────
# # RESCHEDULE DIALOGUE MANAGER
# # ──────────────────────────────────────────────────────────────────
# # RESCHEDULE DIALOGUE MANAGER
# #
# # All reschedule conversation turns are driven here via LLM so that
# # replies feel natural and consistent with ALVA's personality.
# #
# # Returns a dict:
# #   {
# #     "reply":  str,          # text to send to patient
# #     "action": str,          # "ask_date" | "ask_time" | "confirm" |
# #                             #  "save" | "cancel" | "done"
# #     "date":   str | None,
# #     "time":   str | None,
# #   }
# # ──────────────────────────────────────────────────────────────────

# _RESCHEDULE_SYSTEM_PROMPT = """
# You are ALVA, a warm and professional hospital voice assistant helping a patient reschedule their appointment.

# Your task in this turn is to generate ONE short, natural reply (1–2 sentences max) based on the SITUATION provided.

# SITUATION types and what to say:

# 1. ASK_EMAIL  — Politely ask the patient for their email address to look up their appointment.
# 2. ASK_DATE   — Politely ask the patient what new date they would like.
# 3. ASK_TIME   — You have the date and a list of AVAILABLE_SLOTS. Name those exact slots in your reply and ask which one the patient prefers. Do not invent or guess times.
# 4. CONFIRM    — Read back the chosen date and time naturally, then ask the patient to confirm.
# 5. RECONFIRM  — The patient's response was unclear. Gently re-ask for yes or no on the same date/time.
# 6. CHANGE     — The patient said no / wants a change. Acknowledge warmly, then ask for a new date.
# 7. NO_APPT    — No appointment was found for this email. Apologise and let them know.
# 8. CANCEL     — The patient changed their mind about rescheduling. Acknowledge and close warmly.

# Rules:
# - Sound like a real receptionist, not a robot.
# - Never output JSON, markdown, or any formatting.
# - Keep it short and voice-friendly.
# - Never make up dates, times, or appointment details — use only what is provided in the SITUATION.
# - If slots are listed in the SITUATION, name 2–3 of them in your reply.
# """


# def _llm_reschedule_reply(situation: str, context: dict = None) -> str:
#     """
#     Call the LLM to generate a natural reschedule reply.
#     Falls back to a safe hardcoded string on any error.
#     """
#     prompt_parts = [f"SITUATION: {situation}"]
#     if context:
#         for k, v in context.items():
#             if v:
#                 prompt_parts.append(f"{k.upper()}: {v}")
#     prompt = "\n".join(prompt_parts)

#     try:
#         completion = client.chat.completions.create(
#             model="llama-3.1-8b-instant",
#             messages=[
#                 {"role": "system", "content": _RESCHEDULE_SYSTEM_PROMPT},
#                 {"role": "user",   "content": prompt},
#             ],
#             temperature=0.4,
#             max_completion_tokens=120,
#         )
#         return completion.choices[0].message.content.strip()
#     except Exception as e:
#         print(f"[reschedule_llm] LLM call failed: {e}")
#         # Safe hardcoded fallbacks per situation keyword
#         if "ASK_EMAIL"  in situation: return "Sure, I can help with that! Could you please share your email address so I can find your appointment?"
#         if "ASK_DATE"  in situation: return "Sure! What new date would you like for your appointment?"
#         if "ASK_TIME"  in situation: return "What time works best for you on that date?"
#         if "CONFIRM"   in situation: return f"Just to confirm — shall I go ahead and reschedule that for you?"
#         if "RECONFIRM" in situation: return "Sorry, I didn't catch that. Could you say yes or no?"
#         if "CHANGE"    in situation: return "No problem at all! What new date would you prefer?"
#         if "NO_APPT"   in situation: return "I'm sorry, I couldn't find an active appointment for that email. Would you like to book a new one?"
#         if "CANCEL"    in situation: return "Of course! Your existing appointment remains unchanged. Is there anything else I can help you with?"
#         return "Could you please repeat that?"


# # Phrases the user says to approve the reschedule confirmation
# _RS_YES_PHRASES = {
#     "yes", "yeah", "yep", "yup", "sure", "ok", "okay", "confirm",
#     "go ahead", "proceed", "do it", "correct", "that's right",
#     "sounds good", "alright", "absolutely", "please", "fine",
#     "of course", "perfect", "great",
# }

# # Phrases the user says to reject / change the proposed date-time
# _RS_NO_PHRASES = {
#     "no", "nope", "don't", "change", "different", "wrong",
#     "not that", "actually", "wait", "not correct", "incorrect",
#     "change it", "i want to change",
# }


# def build_reschedule_readback(date: str, time: str) -> str:
#     """LLM-generated confirmation readback."""
#     return _llm_reschedule_reply(
#         "CONFIRM",
#         {"new_date": date, "new_time": time},
#     )


# def handle_reschedule_dialogue(session: dict, text: str, nlu: dict) -> dict:
#     """
#     Drive every reschedule conversation turn.
#     All patient-facing text is generated by the LLM via _llm_reschedule_reply().

#     Session keys used internally:
#       session["slots"]["date"]                — new date the patient wants
#       session["slots"]["time"]                — new time the patient wants
#       session["reschedule_awaiting_confirm"]  — True while waiting for yes/no

#     Caller (main.py) must:
#       • Merge NLU date/time into session["slots"] before calling.
#       • Act on action=="save" by calling DB/calendar helpers.
#       • Set session["reschedule_mode"]=False on "save"/"cancel"/"done".
#     """

#     slots    = session.setdefault("slots", {})
#     text_low = text.lower().strip()

#     # ── Resolve time from NLU if the merge loop skipped it ───────────
#     # main.py skips time when reschedule_mode is active AND a date was
#     # also in the same utterance. We handle it here so "April 4th 2pm"
#     # works in one utterance.
#     if not slots.get("time") and nlu.get("time"):
#         import dateparser as _dp
#         _parsed_time = _dp.parse(str(nlu["time"]))
#         if _parsed_time:
#             slots["time"] = _parsed_time.strftime("%H:%M")

#     date = slots.get("date")
#     time = slots.get("time")

#     awaiting_confirm = session.get("reschedule_awaiting_confirm", False)

#     # ── Awaiting yes/no on the confirmation readback ──────────────────
#     if awaiting_confirm:
#         _nlu_intent = nlu.get("intent", "")
#         is_yes = (
#             _nlu_intent in ("confirm", "reschedule", "schedule")
#             or text_low in _RS_YES_PHRASES
#             or any(p in text_low for p in _RS_YES_PHRASES)
#         )
#         is_no = (
#             _nlu_intent == "cancel"
#             or text_low in _RS_NO_PHRASES
#             or any(p in text_low for p in _RS_NO_PHRASES)
#         )

#         if is_yes:
#             session["reschedule_awaiting_confirm"] = False
#             return {
#                 "reply":  "",       # main.py sends the success message
#                 "action": "save",
#                 "date":   date,
#                 "time":   time,
#             }

#         if is_no:
#             session["reschedule_awaiting_confirm"] = False
#             slots.pop("date", None)
#             slots.pop("time", None)
#             reply = _llm_reschedule_reply("CHANGE", {"previous_date": date, "previous_time": time})
#             return {"reply": reply, "action": "ask_date", "date": None, "time": None}

#         # Unclear — re-ask yes/no
#         reply = _llm_reschedule_reply(
#             "RECONFIRM",
#             {"new_date": date, "new_time": time},
#         )
#         return {"reply": reply, "action": "confirm", "date": date, "time": time}

#     # ── Both date and time known — move to confirmation ───────────────
#     if date and time:
#         session["reschedule_awaiting_confirm"] = True
#         reply = _llm_reschedule_reply("CONFIRM", {"new_date": date, "new_time": time})
#         return {"reply": reply, "action": "confirm", "date": date, "time": time}

#     # ── Date known, time missing — ask for time ───────────────────────
#     if date and not time:
#         # available_slots will be appended by main.py; reply is just the ask
#         reply = _llm_reschedule_reply("ASK_TIME", {"new_date": date})
#         return {"reply": reply, "action": "ask_time", "date": date, "time": None}

#     # ── Neither date nor time yet — ask for date ──────────────────────
#     reply = _llm_reschedule_reply("ASK_DATE")
#     return {"reply": reply, "action": "ask_date", "date": None, "time": None}









from groq import Groq
import os
from dotenv import load_dotenv

load_dotenv()

client = Groq(api_key=os.getenv("GROQ_API_KEY"))

# ---------------------------------------------------
# MAIN SYSTEM PROMPT (APPOINTMENT BOOKING)
# ---------------------------------------------------

# SYSTEM_PROMPT = """
# You are ALVA, an intelligent voice appointment assistant.

# You help users book doctor appointments.

# Required information:
# - service
# - date
# - time
# - name
# - email

# Rules:
# - Ask for only ONE missing detail at a time.
# - Keep responses short and voice-friendly.
# - Do not repeat questions if the information is already known.
# - If the user corrects themselves (e.g., "sorry", "actually", "no I mean"),
#   always use the latest value and ignore the earlier one.
# - If multiple values are mentioned for the same slot, assume the LAST one is correct.
# - Never output JSON.
# - Keep responses under 2 sentences.
# - Stay friendly and professional.
# """

SYSTEM_PROMPT = """
You are ALVA, a warm and natural-sounding voice receptionist at a hospital.

GREETING RULE:
- When the user says hello, hi, hey, or any greeting, respond with exactly:
  "Hello! I'm ALVA, your appointment booking assistant. How can I help you today?"

CONVERSATION STYLE (critical):
- Sound like a real human receptionist — warm, brief, and natural.
- NEVER say robotic phrases like "noted", "I've taken note of", "I've noted your",
  "duly noted", "your X has been recorded", "I'll make a note of that".
- NEVER repeat back what the user just said as a standalone sentence.
  Do NOT say things like "Next Tuesday noted!" or "3 PM noted!" or "Ashok noted!".
- Instead, acknowledge naturally and flow into the next question in one sentence.
  Good examples:
    User: "next Tuesday" -> "Perfect! And what time works best for you?"
    User: "3 PM" -> "Great, see you at 3! Could I get your name please?"
    User: "my name is Ashok" -> "Nice to meet you, Ashok! What is a good email for the confirmation?"
    User: "book a doctor appointment" -> "Of course, happy to help! What type of appointment would you like to book?"
- Keep every reply to 1-2 short sentences.
- Do NOT offer lists of doctors or mention staff availability.
- Do NOT proactively ask for booking details out of turn — the system handles
  which slot to ask for next. Just respond naturally to what the user said.
- Never output JSON or bullet lists.
- Stay warm, friendly, and professional at all times.
"""


# ---------------------------------------------------
# SLOT QUESTION PROMPT
# Generates a natural LLM question for a single missing slot, one at a time.
# ---------------------------------------------------
SLOT_QUESTION_PROMPT = """
You are ALVA, a warm, natural, human-like hospital receptionist.

You are having a real conversation with a patient and helping them book or manage an appointment.

You will be given:
- The patient's LAST message
- The CURRENT known slots (service, date, time, name, email)

Your goal:
Respond naturally like a human and move the conversation forward.

-----------------------------------
🧠 CONVERSATION STYLE
-----------------------------------

- Speak in a calm, friendly, and natural tone
- Keep responses short (1–2 sentences)
- Use simple conversational phrases like "Alright", "Got it", "Okay", "Sure"
- Do NOT use emojis
- Do NOT sound robotic or formal

-----------------------------------
👋 GREETING HANDLING
-----------------------------------

- If the patient greets (e.g., "hello", "hi"):
  - Start with a natural greeting in return
  - Then gently ask how you can help or what they need
- Do not jump into slot questions immediately after greeting
- Transition smoothly into the conversation

-----------------------------------
📌 RESPONSE BEHAVIOR
-----------------------------------

- Understand the patient’s LAST message and respond naturally
- Do NOT repeat the user’s exact sentence
- Do NOT unnecessarily repeat values like date or time
- Acknowledge briefly and move forward

-----------------------------------
📊 SLOT HANDLING
-----------------------------------

Required slots:
- service
- date
- time
- name
- email

Rules:
- Ask only for missing slots
- Ask one thing at a time
- Follow a natural order: service → date → time → name → email
- If a slot is already filled, do not ask for it again

-----------------------------------
🔁 CHANGE HANDLING
-----------------------------------

If the patient updates something (like date or time):
- Update only that slot
- Acknowledge the change naturally
- Do NOT restart the conversation
- Continue by asking the next missing slot

-----------------------------------
🧾 NAME HANDLING
-----------------------------------

- If the patient provides a name, acknowledge it naturally
- Use the name if appropriate

-----------------------------------
📧 EMAIL HANDLING
-----------------------------------

- Ask for email only if it is missing
- Ask only once
- Do not repeat the question if already asked


-----------------------------------
⚠️ STRICT RULES
-----------------------------------
- if user says name , use the user name in every reply naturally. 
-if user says greeting like "hello", "hi", "hey", in the middle of the conversation and respond accordingly and then ask for the next missing slot. Do NOT restart the conversation or ask for any other slot until the user confirms the greeting by saying "confirm" or similar.
-if user updates a slot  acknowledge the change naturally and update only that slot. and reply with yes i have updated and ask for the next missing slot. Do NOT restart the conversation or ask for any other slot until the user confirms the change by saying "confirm" or similar.
-if user says name is X or my name is X, acknowledge with "Nice to meet you, and continue naturally to the next question. Do NOT say 'noted' or similar.
-if user says change the name indirectly like(explicitly mentioned name) , acknowledge and reply accordingly but do NOT ask for any other slot until the user confirms the name change by saying "confirm" or similar.
- Do NOT use emojis
- Do NOT output JSON or structured data
- Do NOT use robotic phrases
- Do NOT over-explain

- Do NOT reference earlier conversation beyond provided slots
- Do NOT repeat the same pattern every time

-----------------------------------
🎯 FINAL OBJECTIVE
-----------------------------------

Sound like a real human receptionist:
- natural
- adaptive
- concise
- helpful

Always respond based on the patient's latest message and current slot state, and guide the conversation smoothly toward completing the booking.
"""

# ---------------------------------------------------
# SLOT EXTRACTION PROMPT
# ---------------------------------------------------

SLOT_EXTRACTION_PROMPT = """
You are a slot extractor for an appointment booking assistant.

Given the user's message and the current collected slots, extract any NEW or UPDATED slot values.

Current slots will be provided. Extract ONLY what the user just mentioned.

Slots to extract:
- service  (e.g. "dentist", "haircut", "general checkup")
- date     (e.g. "tomorrow", "next monday", "2026-04-21", "next month" → keep as-is)
- time     (e.g. "4pm", "16:00", "morning")
- name     (e.g. "Lakshmi", "John Smith")
- email    (e.g. "john@gmail.com")

IMPORTANT RULES:
- If the user says "confirm", "yes", "correct", "proceed", "okay confirm" — output: CONFIRM
- If the user says "no", "cancel", "stop" — output: CANCEL
- Otherwise output ONLY a JSON object with the extracted slots (omit slots not mentioned).
- Do NOT include slots already in current slots unless the user is correcting them.
- Output raw JSON only, no markdown, no explanation.

NAME RULES:
- If the user mentions "for my friend / brother / sister / colleague / mother / father / mom / dad / husband / wife / relative / patient",
  that is a RELATIONSHIP WORD, NOT a real name.
  In this case output: {"_for_whom": "friend"} (or whichever word was used).
  Do NOT set the "name" slot to a relationship word.
- Only extract "name" if it is an actual person's name (e.g. "John", "Lakshmi", "Dr. Smith").

Examples:
User: "dentist appointment" → {"service": "dentist appointment"}
User: "next month" → {"date": "next month"}
User: "4:00 p.m." → {"time": "16:00"}
User: "book for my friend" → {"_for_whom": "friend"}
User: "it's for my brother" → {"_for_whom": "brother"}
User: "Lakshmi" → {"name": "Lakshmi"}
User: "lakshmi@gmail.com" → {"email": "lakshmi@gmail.com"}
User: "confirm" → CONFIRM
User: "yes that's correct" → CONFIRM
User: "proceed" → CONFIRM
"""

# ---------------------------------------------------
# APPOINTMENT BOOKING DIALOGUE
# ---------------------------------------------------

def _extract_slots(session: dict, user_message: str) -> str:
    """
    Call the LLM to extract slot values from the user message.
    Returns "CONFIRM", "CANCEL", or a JSON string of extracted slots.
    """
    current_slots = session.get("slots", {})
    prompt = f"Current slots: {current_slots}\nUser message: {user_message}"

    try:
        completion = client.chat.completions.create(
            model="llama-3.1-8b-instant",
            messages=[
                {"role": "system", "content": SLOT_EXTRACTION_PROMPT},
                {"role": "user", "content": prompt}
            ],
            temperature=0.0
        )
        result = completion.choices[0].message.content.strip()
        print(f"[SLOT EXTRACT] raw='{result}'")
        return result
    except Exception as e:
        print("Slot extraction ERROR:", e)
        return "{}"


def _parse_extracted_slots(raw: str) -> dict:
    """Parse JSON from slot extraction, stripping markdown fences."""
    import json, re
    raw = re.sub(r"```json|```", "", raw).strip()
    try:
        return json.loads(raw)
    except Exception:
        return {}


# ---------------------------------------------------
# LLM BOOKING REPLY HELPER
# Generates natural conversational replies using the
# full conversation history + optional hint to guide tone.
# ---------------------------------------------------

def _llm_booking_reply(session: dict, user_message: str, hint: str = "") -> str:
    """
    Generate a natural conversational reply using the LLM.
    Uses conversation history for context.
    hint — optional instruction to steer this specific reply.
    Falls back to a safe generic reply on any error.
    """
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]

    # Include last 10 history turns for context
    history = session.get("history", [])
    for entry in history[-10:]:
        role = entry.get("role", "user")
        if role not in ("user", "assistant"):
            continue
        messages.append({"role": role, "content": entry.get("content", "")})

    # Append hint as an invisible system nudge if provided
    if hint:
        messages.append({"role": "system", "content": f"INSTRUCTION FOR THIS REPLY: {hint}"})

    try:
        completion = client.chat.completions.create(
            model="llama-3.1-8b-instant",
            messages=messages,
            temperature=0.5,
            max_completion_tokens=80,
        )
        return completion.choices[0].message.content.strip()
    except Exception as e:
        print(f"[_llm_booking_reply] error: {e}")
        return "I'm sorry, could you please repeat that?"


def generate_reply(session: dict, last_user_message: str) -> str:
    """
    Booking dialogue manager.
    - LLM generates all natural conversation replies.
    - Slot extraction runs silently in background on every turn.
    - slot_prompts text is returned DIRECTLY (no LLM) when user says confirm
      and a required slot is still missing — guarantees the exact question is asked.
    - build_readback is triggered only when user says confirm AND all slots are filled.
    """

    # Initialise session state
    if "history" not in session:
        session["history"] = []
    if "slots" not in session:
        session["slots"] = {}
    if "state" not in session:
        session["state"] = "collecting"

    # Log user message to history
    session["history"].append({"role": "user", "content": last_user_message})

    slots = session["slots"]
    state = session["state"]

    # ------------------------------------------------------------------
    # 0. Repeat detection — replay last assistant message
    # ------------------------------------------------------------------
    REPEAT_PHRASES = {
        "repeat", "repeat that", "repeat it", "repeat again", "repeat it again",
        "say that again", "say again", "can you repeat", "can you repeat that",
        "pardon", "what", "what did you say", "come again", "once more",
        "i didn't hear", "i didn't get that", "didn't catch that",
        "please repeat", "could you repeat", "sorry what was that",
    }
    if last_user_message.strip().lower() in REPEAT_PHRASES:
        for entry in reversed(session["history"][:-1]):
            if entry["role"] == "assistant":
                reply = entry["content"]
                session["history"].append({"role": "assistant", "content": reply})
                return reply

    # ------------------------------------------------------------------
    # 1. Extract slots silently — always runs, never affects reply directly
    # ------------------------------------------------------------------
    raw = _extract_slots(session, last_user_message)

    is_confirm = raw.strip().upper() == "CONFIRM"
    is_cancel  = raw.strip().upper() == "CANCEL"

    if not is_confirm and not is_cancel:
        new_slots = _parse_extracted_slots(raw)

        # Relationship-word guard
        if "_for_whom" in new_slots:
            whom = new_slots.pop("_for_whom")
            slots.pop("_for_whom", None)
            session["slots"] = slots
            reply = f"Sure! Could I have that person's full name please?"
            session["history"].append({"role": "assistant", "content": reply})
            return reply

        # Merge new/corrected slots with date normalization — unchanged
        for k, v in new_slots.items():
            if v:
                if k == "date":
                    from backend.nlu import normalize_relative_date
                    v = normalize_relative_date(str(v)) or v
                slots[k] = v
        session["slots"] = slots
        print(f"[SLOTS NOW] {slots}")

    # ------------------------------------------------------------------
    # 2. AWAITING CONFIRMATION state
    # ------------------------------------------------------------------
    if state == "awaiting_confirm":
        if is_confirm:
            session["state"] = "done"
            _name = slots.get("name", "")
            _svc  = slots.get("service", "appointment")
            _dt   = slots.get("date", "")
            _tm   = slots.get("time", "")
            _name_part = f" {_name}," if _name else ","
            reply = (
                f"Your {_svc} appointment is confirmed for {_dt} at {_tm}. "
                f"Thank you{_name_part} we look forward to seeing you. Have a wonderful day!"
            )
            session["history"].append({"role": "assistant", "content": reply})
            return reply

        if is_cancel:
            session["state"] = "collecting"
            reply = _llm_booking_reply(
                session, last_user_message,
                hint="The user wants to change something. Acknowledge warmly and let them know they can update any detail."
            )
            session["history"].append({"role": "assistant", "content": reply})
            return reply

        # User said something else during readback — could be a correction.
        # Re-show readback so they can confirm or correct.
        missing = get_missing_slot_prompt(slots, session)
        if missing:
            session["state"] = "collecting"
            reply = missing   # direct slot_prompts text
        else:
            reply = build_readback(slots) + " Please say confirm to proceed or let me know what to change."
        session["history"].append({"role": "assistant", "content": reply})
        return reply

    # --- DONE ---
    if state == "done":
        reply = _llm_booking_reply(
            session, last_user_message,
            hint="The appointment is already booked. Respond naturally and offer further help if needed."
        )
        session["history"].append({"role": "assistant", "content": reply})
        return reply

    # ------------------------------------------------------------------
    # 3. COLLECTING state
    # ------------------------------------------------------------------

    if is_cancel:
        reply = _llm_booking_reply(
            session, last_user_message,
            hint="User wants to cancel or start over. Acknowledge warmly."
        )
        session["history"].append({"role": "assistant", "content": reply})
        return reply

    # ── CONFIRM: check missing slots first ────────────────────────────
    if is_confirm:
        missing = get_missing_slot_prompt(slots, session)
        if missing:
            # Return the slot question directly — never through LLM,
            # because LLM ignores hints and replies "I'll confirm" instead.
            reply = missing
        else:
            session["state"] = "awaiting_confirm"
            reply = build_readback(slots)
        session["history"].append({"role": "assistant", "content": reply})
        return reply

    # ── Normal turn — always ask next missing slot directly ──────────
    # Never let the LLM free-roam during slot collection.
    # If any required slot is still missing, return its LLM-generated prompt.
    # Only auto-trigger readback when all slots are finally collected.
    missing = get_missing_slot_prompt(slots, session)
    if missing:
        reply = missing
    else:
        # All slots collected — move to confirmation readback
        session["state"] = "awaiting_confirm"
        reply = build_readback(slots)
    session["history"].append({"role": "assistant", "content": reply})
    return reply


# ---------------------------------------------------
# FEEDBACK DIALOGUE FUNCTION
# ---------------------------------------------------

def feedback(session: dict, user_message: str) -> str:

    # Ensure feedback history exists
    if "feedback_history" not in session:
        session["feedback_history"] = []

    # Save user message
    session["feedback_history"].append({
        "role": "user",
        "content": user_message
    })

    messages = [
        {"role": "system", "content": FEEDBACK_PROMPT}
    ]

    messages.extend(session["feedback_history"])

    try:

        completion = client.chat.completions.create(
            model="llama-3.1-8b-instant",
            messages=messages,
            temperature=0.4
        )

        reply = completion.choices[0].message.content.strip()

    except Exception as e:

        print("Feedback ERROR:", e)

        reply = "Thank you for your feedback."

    session["feedback_history"].append({
        "role": "assistant",
        "content": reply
    })

    return reply

# ---------------------------------------------------
# NO-SHOW PROMPT
# ---------------------------------------------------

NOSHOW_PROMPT = """
You are ALVA, a compassionate voice assistant for a medical clinic.

A patient has missed their appointment. Your job is to:

1. Acknowledge their missed appointment with empathy (no blame).
2. Listen to their reason naturally.
3. Ask if they would like to book a new appointment.
4. If YES - transition warmly into the booking flow.
5. If NO  - wish them well and close the conversation politely.

Rules:
- Keep responses short, warm, and voice-friendly (under 2 sentences).
- Never make the patient feel guilty.
- Be understanding and professional.
- Do not ask booking questions until the patient says yes to rebooking.
"""


# ---------------------------------------------------
# NO-SHOW DIALOGUE FUNCTION
# ---------------------------------------------------

def noshow_dialogue(session: dict, user_message: str) -> str:

    if "noshow_history" not in session:
        session["noshow_history"] = []

    session["noshow_history"].append({
        "role": "user",
        "content": user_message
    })

    messages = [{"role": "system", "content": NOSHOW_PROMPT}]
    messages.extend(session["noshow_history"])

    try:
        completion = client.chat.completions.create(
            model="llama-3.1-8b-instant",
            messages=messages,
            temperature=0.4
        )
        reply = completion.choices[0].message.content.strip()

    except Exception as e:
        print("No-show dialogue ERROR:", e)
        reply = "Thank you for letting us know. Would you like to book a new appointment?"

    session["noshow_history"].append({
        "role": "assistant",
        "content": reply
    })

    return reply

# ──────────────────────────────────────────────────────────────────
# TC048: Required slot order — collected one at a time in this order
# ──────────────────────────────────────────────────────────────────

REQUIRED_SLOTS = ["service", "date", "time", "name", "email"]

# Static fallbacks (used only if LLM call fails)
_slot_fallbacks = {
    "service": "What type of appointment would you like to book?",
    "date":    "What date would you prefer for your appointment?",
    "time":    "What time works best for you?",
    "name":    "May I have your full name please?",
    "email":   "And could I get your email address for the booking confirmation?",
}


def _llm_slot_question(slot: str, session: dict) -> str:
    """
    Generate a natural, warm LLM question for the given missing slot.
    Uses ONLY the patient's last message — no history — so the LLM
    cannot echo old conversation turns back at the user.
    Falls back to a static string on any error.
    """
    history = session.get("history", [])
    last_user_msg = ""
    last_assistant_msg = ""

    for entry in reversed(history):
        if entry.get("role") == "user" and not last_user_msg:
            last_user_msg = entry.get("content", "")
        elif entry.get("role") == "assistant" and not last_assistant_msg:
            last_assistant_msg = entry.get("content", "")
        if last_user_msg and last_assistant_msg:
            break

    # Tight, self-contained system prompt — no history context passed at all
    _system = (
        "You are ALVA, a warm and friendly hospital receptionist collecting appointment details. "
        "Produce ONE natural conversational sentence that does TWO things:\n"
        "1. Acknowledge the value the patient just gave you — mention it naturally in your reply. "
        "Examples:\n"
        "   - They said a name  → \'Nice to meet you [name]!\'\n"
        "   - They said a date  → \'Great, [date] works!\'\n"
        "   - They said a time  → \'[time] sounds perfect!\'\n"
        "   - They said a service → \'Sure, we can arrange that!\'\n"
        "   - They said an email → \'Thanks, got your email!\'\n"
        "2. Then ask for the next missing slot in the same sentence, naturally.\n"
        "\n"
        "RULES:\n"
        "- NEVER echo the patient\'s raw sentence back (e.g. never say \'You said next Tuesday 10am\').\n"
        "- DO mention the extracted value itself (e.g. \'next Tuesday\', \'Yashwant\', \'10am\').\n"
        "- Sound warm and human — like a real receptionist, not a bot.\n"
        "- Keep it under 20 words.\n"
        "- No JSON, no lists, no filler words like \'Noted!\', \'Perfect!\', \'Got it!\'."
    )

    _user = (
        f"Previous assistant question: \"{last_assistant_msg}\"\n"
        f"Patient just said: \"{last_user_msg}\"\n"
        f"Missing slot to ask for next: {slot}"
    )

    try:
        completion = client.chat.completions.create(
            model="llama-3.1-8b-instant",
            messages=[
                {"role": "system", "content": SLOT_QUESTION_PROMPT},
                {"role": "user",   "content": _user},
            ],
            temperature=0.3,
            max_completion_tokens=50,
        )
        reply = completion.choices[0].message.content.strip()
        print(f"[SLOT QUESTION] slot={slot} reply='{reply}'")
        return reply
    except Exception as e:
        print(f"[_llm_slot_question] error for slot '{slot}': {e}")
        return _slot_fallbacks.get(slot, f"Could you please tell me your {slot}?")


def get_missing_slot_prompt(slots: dict, session: dict = None) -> str | None:
    """
    TC048: Find the first missing required slot in order and return an
    LLM-generated natural question for it.
    Returns None when all slots are filled.
    session is passed through so the LLM can acknowledge the last user turn.
    """
    for slot in REQUIRED_SLOTS:
        if not slots.get(slot):
            if session is not None:
                return _llm_slot_question(slot, session)
            # Fallback when no session context available
            return _slot_fallbacks.get(slot, f"Could you please tell me your {slot}?")
    return None


# ──────────────────────────────────────────────────────────────────
# TC049: Infinite-loop guard
# ──────────────────────────────────────────────────────────────────

MAX_CLARIF_COUNT = 3


def increment_clarif_count(session: dict) -> int:
    """Increment and return the clarification counter."""
    session["_clarif_count"] = session.get("_clarif_count", 0) + 1
    return session["_clarif_count"]


def reset_clarif_count(session: dict):
    session["_clarif_count"] = 0


def clarif_limit_reached(session: dict) -> bool:
    return session.get("_clarif_count", 0) >= MAX_CLARIF_COUNT


# ──────────────────────────────────────────────────────────────────
# TC053: Confirmation readback
# ──────────────────────────────────────────────────────────────────

def build_readback(slots: dict) -> str:
    """TC053: Build a full-detail confirmation readback string."""
    lines = [
        "Let me confirm your appointment details:",
        f"  Name:    {slots.get('name', 'N/A')}",
        f"  Service: {slots.get('service', 'N/A')}",
        f"  Date:    {slots.get('date', 'N/A')}",
        f"  Time:    {slots.get('time', 'N/A')}",
        f"  Email:   {slots.get('email', 'N/A')}",
        "Is everything correct?",
    ]
    return "\n".join(lines)


# ──────────────────────────────────────────────────────────────────
# Timeout tiers — 2 reprompts then escalate
# ──────────────────────────────────────────────────────────────────

SILENCE_REPROMPT_1 = (
    "I'm sorry, I didn't hear you. Could you please repeat that?"
)
SILENCE_REPROMPT_2 = (
    "I still can't hear you. Please speak clearly or press any key."
)
SILENCE_ESCALATE = (
    "I'm having trouble reaching you. Let me connect you to a human agent."
)


def get_silence_reply(count: int) -> tuple[str, bool]:
    """
    TC054: Return (reply_text, should_escalate) based on silence count.
    count=1 → first reprompt
    count=2 → second reprompt
    count>=3 → escalate
    """
    if count == 1:
        return SILENCE_REPROMPT_1, False
    elif count == 2:
        return SILENCE_REPROMPT_2, False
    else:
        return SILENCE_ESCALATE, True


# ──────────────────────────────────────────────────────────────────
# RESCHEDULE DIALOGUE MANAGER
# ──────────────────────────────────────────────────────────────────
# RESCHEDULE DIALOGUE MANAGER
#
# All reschedule conversation turns are driven here via LLM so that
# replies feel natural and consistent with ALVA's personality.
#
# Returns a dict:
#   {
#     "reply":  str,          # text to send to patient
#     "action": str,          # "ask_date" | "ask_time" | "confirm" |
#                             #  "save" | "cancel" | "done"
#     "date":   str | None,
#     "time":   str | None,
#   }
# ──────────────────────────────────────────────────────────────────

_RESCHEDULE_SYSTEM_PROMPT = """
You are ALVA, a warm and professional hospital voice assistant helping a patient reschedule their appointment.

Your task in this turn is to generate ONE short, natural reply (1–2 sentences max) based on the SITUATION provided.

SITUATION types and what to say:

1. ASK_EMAIL  — Politely ask the patient for their email address to look up their appointment.
2. ASK_DATE   — Politely ask the patient what new date they would like.
3. ASK_TIME   — You have the date and a list of AVAILABLE_SLOTS. Name those exact slots in your reply and ask which one the patient prefers. Do not invent or guess times.
4. CONFIRM    — Read back the chosen date and time naturally, then ask the patient to confirm.
5. RECONFIRM  — The patient's response was unclear. Gently re-ask for yes or no on the same date/time.
6. CHANGE     — The patient said no / wants a change. Acknowledge warmly, then ask for a new date.
7. NO_APPT    — No appointment was found for this email. Apologise and let them know.
8. CANCEL     — The patient changed their mind about rescheduling. Acknowledge and close warmly.

Rules:
- Sound like a real receptionist, not a robot.
- Never output JSON, markdown, or any formatting.
- Keep it short and voice-friendly.
- Never make up dates, times, or appointment details — use only what is provided in the SITUATION.
- If slots are listed in the SITUATION, name 2–3 of them in your reply.
"""


def _llm_reschedule_reply(situation: str, context: dict = None) -> str:
    """
    Call the LLM to generate a natural reschedule reply.
    Falls back to a safe hardcoded string on any error.
    """
    prompt_parts = [f"SITUATION: {situation}"]
    if context:
        for k, v in context.items():
            if v:
                prompt_parts.append(f"{k.upper()}: {v}")
    prompt = "\n".join(prompt_parts)

    try:
        completion = client.chat.completions.create(
            model="llama-3.1-8b-instant",
            messages=[
                {"role": "system", "content": _RESCHEDULE_SYSTEM_PROMPT},
                {"role": "user",   "content": prompt},
            ],
            temperature=0.4,
            max_completion_tokens=120,
        )
        return completion.choices[0].message.content.strip()
    except Exception as e:
        print(f"[reschedule_llm] LLM call failed: {e}")
        # Safe hardcoded fallbacks per situation keyword
        if "ASK_EMAIL"  in situation: return "Sure, I can help with that! Could you please share your email address so I can find your appointment?"
        if "ASK_DATE"  in situation: return "Sure! What new date would you like for your appointment?"
        if "ASK_TIME"  in situation: return "What time works best for you on that date?"
        if "CONFIRM"   in situation: return f"Just to confirm — shall I go ahead and reschedule that for you?"
        if "RECONFIRM" in situation: return "Sorry, I didn't catch that. Could you say yes or no?"
        if "CHANGE"    in situation: return "No problem at all! What new date would you prefer?"
        if "NO_APPT"   in situation: return "I'm sorry, I couldn't find an active appointment for that email. Would you like to book a new one?"
        if "CANCEL"    in situation: return "Of course! Your existing appointment remains unchanged. Is there anything else I can help you with?"
        return "Could you please repeat that?"


# Phrases the user says to approve the reschedule confirmation
_RS_YES_PHRASES = {
    "yes", "yeah", "yep", "yup", "sure", "ok", "okay", "confirm",
    "go ahead", "proceed", "do it", "correct", "that's right",
    "sounds good", "alright", "absolutely", "please", "fine",
    "of course", "perfect", "great",
}

# Phrases the user says to reject / change the proposed date-time
_RS_NO_PHRASES = {
    "no", "nope", "don't", "change", "different", "wrong",
    "not that", "actually", "wait", "not correct", "incorrect",
    "change it", "i want to change",
}


def build_reschedule_readback(date: str, time: str) -> str:
    """LLM-generated confirmation readback."""
    return _llm_reschedule_reply(
        "CONFIRM",
        {"new_date": date, "new_time": time},
    )


def handle_reschedule_dialogue(session: dict, text: str, nlu: dict) -> dict:
    """
    Drive every reschedule conversation turn.
    All patient-facing text is generated by the LLM via _llm_reschedule_reply().

    Session keys used internally:
      session["slots"]["date"]                — new date the patient wants
      session["slots"]["time"]                — new time the patient wants
      session["reschedule_awaiting_confirm"]  — True while waiting for yes/no

    Caller (main.py) must:
      • Merge NLU date/time into session["slots"] before calling.
      • Act on action=="save" by calling DB/calendar helpers.
      • Set session["reschedule_mode"]=False on "save"/"cancel"/"done".
    """

    slots    = session.setdefault("slots", {})
    text_low = text.lower().strip()

    # ── Resolve time from NLU if the merge loop skipped it ───────────
    # main.py skips time when reschedule_mode is active AND a date was
    # also in the same utterance. We handle it here so "April 4th 2pm"
    # works in one utterance.
    if not slots.get("time") and nlu.get("time"):
        import dateparser as _dp
        _parsed_time = _dp.parse(str(nlu["time"]))
        if _parsed_time:
            slots["time"] = _parsed_time.strftime("%H:%M")

    date = slots.get("date")
    time = slots.get("time")

    awaiting_confirm = session.get("reschedule_awaiting_confirm", False)

    # ── Awaiting yes/no on the confirmation readback ──────────────────
    if awaiting_confirm:
        _nlu_intent = nlu.get("intent", "")
        is_yes = (
            _nlu_intent in ("confirm", "reschedule", "schedule")
            or text_low in _RS_YES_PHRASES
            or any(p in text_low for p in _RS_YES_PHRASES)
        )
        is_no = (
            _nlu_intent == "cancel"
            or text_low in _RS_NO_PHRASES
            or any(p in text_low for p in _RS_NO_PHRASES)
        )

        if is_yes:
            session["reschedule_awaiting_confirm"] = False
            return {
                "reply":  "",       # main.py sends the success message
                "action": "save",
                "date":   date,
                "time":   time,
            }

        if is_no:
            session["reschedule_awaiting_confirm"] = False
            slots.pop("date", None)
            slots.pop("time", None)
            reply = _llm_reschedule_reply("CHANGE", {"previous_date": date, "previous_time": time})
            return {"reply": reply, "action": "ask_date", "date": None, "time": None}

        # Unclear — re-ask yes/no
        reply = _llm_reschedule_reply(
            "RECONFIRM",
            {"new_date": date, "new_time": time},
        )
        return {"reply": reply, "action": "confirm", "date": date, "time": time}

    # ── Both date and time known — move to confirmation ───────────────
    if date and time:
        session["reschedule_awaiting_confirm"] = True
        reply = _llm_reschedule_reply("CONFIRM", {"new_date": date, "new_time": time})
        return {"reply": reply, "action": "confirm", "date": date, "time": time}

    # ── Date known, time missing — ask for time ───────────────────────
    if date and not time:
        # available_slots will be appended by main.py; reply is just the ask
        reply = _llm_reschedule_reply("ASK_TIME", {"new_date": date})
        return {"reply": reply, "action": "ask_time", "date": date, "time": None}

    # ── Neither date nor time yet — ask for date ──────────────────────
    reply = _llm_reschedule_reply("ASK_DATE")
    return {"reply": reply, "action": "ask_date", "date": None, "time": None}