import os
import sys
import json
import time
import requests
import xml.etree.ElementTree as ET
from datetime import datetime

TELEGRAM_TOKEN = os.environ["TELEGRAM_TOKEN"]
CHANNEL_ID = os.environ["CHANNEL_ID"]
GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]
QUIZ_TYPE = sys.argv[1] if len(sys.argv) > 1 else "hindi"


def get_latest_news():
    try:
        url = "https://news.google.com/rss?hl=hi&gl=IN&ceid=IN:hi"
        resp = requests.get(url, timeout=15)
        root = ET.fromstring(resp.content)
        headlines = [item.find("title").text for item in root.findall(".//item")[:12]]
        return "\n".join(headlines)
    except Exception:
        return "भारत और उत्तर प्रदेश से जुड़ी आज की प्रमुख समसामयिक घटनाएं"


def get_working_model():
    url = f"https://generativelanguage.googleapis.com/v1beta/models?key={GEMINI_API_KEY}"
    resp = requests.get(url, timeout=20)
    resp.raise_for_status()
    models = resp.json().get("models", [])
    available = [
        m["name"]
        for m in models
        if "generateContent" in m.get("supportedGenerationMethods", [])
    ]
    print("Available models:", available)

    for p in ["models/gemini-2.0-flash", "models/gemini-1.5-flash", "models/gemini-1.5-pro"]:
        if p in available:
            return p

    for name in available:
        if "gemini" in name and "2.5-flash" not in name:
            return name

    raise RuntimeError(f"कोई अन्य Gemini मॉडल नहीं मिला। उपलब्ध: {available}")


def generate_quizzes(quiz_type):
    day_name = datetime.now().strftime("%A")

    if quiz_type == "hindi":
        topic = "UPPSC RO/ARO सामान्य हिंदी (विलोम, पर्यायवाची, तत्सम-तद्भव, अनेक शब्दों के एक शब्द, विशेष्य-विशेषण, वर्तनी शुद्धि)"
        extra = f"आज {day_name} है, इसलिए रोज़ से अलग और नए PYQ स्तर के प्रश्न बनाएं।"
    elif quiz_type == "gs":
        topic = "UPPSC RO/ARO सामान्य अध्ययन (इतिहास, भूगोल, भारतीय राजव्यवस्था, यूपी स्पेशल, विज्ञान)"
        extra = f"आज {day_name} है, मिक्स लेकिन परीक्षा के लिए महत्वपूर्ण और नए प्रश्न बनाएं।"
    else:
        news = get_latest_news()
        topic = "UPPSC RO/ARO करंट अफेयर्स (भारत, यूपी और अंतर्राष्ट्रीय)"
        extra = f"इन ताज़ा खबरों के आधार पर परीक्षा उपयोगी प्रश्न बनाएं:\n{news}"

    prompt = f"""
    आप UPPSC RO/ARO परीक्षा के विशेषज्ञ हैं। {topic} पर 7 बेहतरीन MCQ प्रश्न हिंदी में बनाएं।
    {extra}

    नियम:
    1. प्रश्न 250 अक्षरों से कम हो।
    2. हर प्रश्न के ठीक 4 विकल्प हों और हर विकल्प 90 अक्षरों से कम हो।
    3. explanation (व्याख्या) 180 अक्षरों से कम और सटीक हो।
    4. आउटपुट केवल valid JSON array में दें:
    [
      {{
        "question": "प्रश्न यहाँ?",
        "options": ["विकल्प 1", "विकल्प 2", "विकल्प 3", "विकल्प 4"],
        "correct_index": 0,
        "explanation": "संक्षिप्त व्याख्या"
      }}
    ]
    """

    model_name = get_working_model()
    print("Using model:", model_name)
    clean_model = model_name.replace("models/", "", 1)
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{clean_model}:generateContent?key={GEMINI_API_KEY}"
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json"},
    }
    resp = requests.post(url, json=payload, timeout=60)
    resp.raise_for_status()
    data = resp.json()
    text = data["candidates"][0]["content"]["parts"][0]["text"]
    parsed = json.loads(text)
    if isinstance(parsed, dict) and "quizzes" in parsed:
        return parsed["quizzes"]
    return parsed


def send_telegram_poll(q):
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendPoll"
    correct_idx = q.get("correct_index", q.get("correct_option_id", 0))
    payload = {
        "chat_id": CHANNEL_ID,
        "question": str(q["question"])[:295],
        "options": json.dumps([str(opt)[:95] for opt in q["options"][:4]]),
        "type": "quiz",
        "correct_option_id": int(correct_idx),
        "explanation": str(q.get("explanation", ""))[:195],
        "is_anonymous": True,
    }
    r = requests.post(url, data=payload, timeout=15)
    print(r.status_code, r.text)


if __name__ == "__main__":
    quizzes = generate_quizzes(QUIZ_TYPE)
    for q in quizzes:
        send_telegram_poll(q)
        time.sleep(3)
