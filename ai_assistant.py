import os
import re
from flask import Blueprint, render_template, request, jsonify
from flask_login import login_required
from dotenv import load_dotenv
from google import genai
from google.genai import types

# 1. Read the secret key from the .env file
load_dotenv()
# No key -> the rest of the site still runs; only the AI says it's unavailable
API_KEY = os.getenv("GEMINI_API_KEY")
client = genai.Client(api_key=API_KEY) if API_KEY else None
MODEL = "gemini-3.5-flash"

# 2. A "Blueprint" = a separate part of the website (only for the AI)
ai_bp = Blueprint("ai", __name__)

# 3. Danger words -> we tell the owner to go to the clinic NOW
# Each one must start a word: "poisoned" counts, but "benefits" is not a "fit".
EMERGENCY_WORDS = [
    "poison", "seizure", r"fits?\b", "not breathing", "can't breathe",
    "bleeding a lot", "hit by", "accident", "collapsed", "unconscious",
    "can't pee", "cannot urinate", "swollen belly",
]
EMERGENCY_PATTERN = re.compile(r"\b(?:" + "|".join(EMERGENCY_WORDS) + ")", re.IGNORECASE)

# 4. Instructions for the AI (prompt engineering)
SYSTEM_PROMPT = """
You are the Happy Pets Clinic AI Care Assistant in Sri Lanka.
You help pet owners with dogs and cats.

Rules:
- Give simple first-aid advice only. Never give a diagnosis.
- Never tell the owner to give human medicine.
- Use short, simple English.
- The FIRST line must be exactly one of these:
  URGENCY: Emergency
  URGENCY: Visit clinic soon
  URGENCY: Home care
- Then give 3 to 5 short tips.
- End with: "Please consult a veterinarian at Happy Pets Clinic."
"""

# 5. Show the chat page
@ai_bp.route("/ai-assistant")
@login_required
def ai_page():
    return render_template("ai_assistant.html")

# 6. Get the question, ask Gemini, send back the answer
@ai_bp.route("/ai-assistant/ask", methods=["POST"])
@login_required
def ask_ai():
    data = request.get_json(silent=True) or {}
    message = (data.get("message") or "").strip()

    if not message:
        return jsonify(error="Please type your pet's problem."), 400

    # Safety check first (works even if the AI is down)
    # (phones often type a curly apostrophe in "can't")
    if EMERGENCY_PATTERN.search(message.replace("\u2019", "'")):
        return jsonify(
            urgency="Emergency",
            reply="This sounds serious. Please come to Happy Pets Clinic "
                  "now or call 077 2303599.",
        )

    if client is None:
        return jsonify(error="The AI is not set up (no GEMINI_API_KEY). "
                             "Please call the clinic: 077 2303599."), 500

    try:
        response = client.models.generate_content(
            model=MODEL,
            contents=message,
            config=types.GenerateContentConfig(system_instruction=SYSTEM_PROMPT),
        )
        text = response.text or ""
        lines = text.strip().split("\n", 1)
        urgency = "Visit clinic soon"
        reply = text
        if lines[0].upper().startswith("URGENCY:"):
            urgency = lines[0].split(":", 1)[1].strip()
            reply = lines[1].strip() if len(lines) > 1 else ""
        return jsonify(urgency=urgency, reply=reply)

    except Exception as error:
        print("AI error:", error)
        return jsonify(error="The AI is not available now. Please try again "
                             "or call the clinic: 077 2303599."), 500
