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


def call_gemini(prompt):
    list_url = f"https://generativelanguage.googleapis.com/v1beta/models?key={GEMINI_API_KEY}"
    r = requests.get(list_url, timeout=20)
    r.raise_for_status()

    candidates = [
        m["name"]
        for m in r.json().get("models", [])
        if "generateContent" in m.get("supportedGenerationMethods", [])
        and "gemini" in m.get("name", "")
        and "2.5-flash" not in m.get("name", "")
    ]
    print("Candidate models:", candidates)

    last_err = None
    for model_name in candidates:
        gen_url = f"https://generativelanguage.googleapis.com/v1beta/{model_name}:generateContent?key={GEMINI_API_KEY}"
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json"},
        }
                try:
            resp = requests.post(gen_url, json=payload, timeout=120)
        except requests.exceptions.Timeout:
            last_err = f"{model_name} -> Read timeout (120s)"
            print("Timeout on model, skipping:", last_err)
            continue

        if resp.status_code == 200:
            print("Working model used:", model_name)
            return resp.json()["candidates"][0]["content"]["parts"][0]["text"]
        last_err = f"{model_name} -> {resp.status_code}: {resp.text[:200]}"
        print("Skipping model:", last_err)

    raise RuntimeError(f"कोई मॉडल काम नहीं कर सका। अंतिम एरर: {last_err}")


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
    raw_text = call_gemini(prompt)
    return json.loads(raw_text)


def send_telegram_poll(q):
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendPoll"
    payload = {
        "chat_id": CHANNEL_ID,
        "question": str(q["question"])[:295],
        "options": json.dumps([str(opt)[:95] for opt in q["options"][:4]]),
        "type": "quiz",
        "correct_option_id": int(q.get("correct_index", 0)),
        "explanation": str(q.get("explanation", ""))[:195],
        "is_anonymous": True,
    }
    res = requests.post(url, data=payload, timeout=15)
    print(res.status_code, res.text)


def send_telegram_message(text):
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    payload = {
        "chat_id": CHANNEL_ID,
        "text": text,
        "parse_mode": "HTML",
    }
    res = requests.post(url, data=payload, timeout=15)
    print("Message status:", res.status_code, res.text)


if __name__ == "__main__":
    quizzes = generate_quizzes(QUIZ_TYPE)

    topic_label = {
        "hindi": "सामान्य हिंदी",
        "gs": "सामान्य अध्ययन (GS)",
        "ca": "करंट अफेयर्स",
    }.get(QUIZ_TYPE, QUIZ_TYPE.upper())

    whatsapp_url = "https://whatsapp.com/channel/0029VbCRI3SAjPXKLm5rY31j"

    # 1. क्विज़ शुरू होने से पहले का मैसेज
    start_msg = (
        f"🚀 <b>{topic_label} क्विज़ शुरू होने जा रहा है!</b>\n"
        f"कुल प्रश्न: <b>{len(quizzes)}</b> | हर पोल के बीच <b>20 सेकंड</b> का अंतर रहेगा।\n"
        f"सभी साथी ध्यान से अटेम्प्ट करें और व्याख्या पढ़ें।\n\n"
        f"📲 WhatsApp चैनल: <a href='{whatsapp_url}'>Exam Junction 360°</a>\n"
        f"🔔 <b>Exam Junction 360°</b>"
    )
    send_telegram_message(start_msg)
    time.sleep(5)

    # 2. सभी पोल्स भेजना (हर पोल के बीच 20 सेकंड का गैप)
    for i, q in enumerate(quizzes, start=1):
        send_telegram_poll(q)
        if i < len(quizzes):
            time.sleep(20)

    # 3. क्विज़ खत्म होने के बाद का मैसेज
    end_msg = (
        f"✅ <b>आज का {topic_label} क्विज़ पूरा हुआ!</b>\n"
        f"गलत हुए प्रश्नों की व्याख्या दोबारा पढ़ें और मुख्य बिंदु नोट कर लें।\n"
        f"अगले सेशन में फिर मिलते हैं!\n\n"
        f"📲 WhatsApp चैनल: <a href='{whatsapp_url}'>Exam Junction 360°</a>\n"
        f"🔔 <b>Exam Junction 360°</b>"
    )
    send_telegram_message(end_msg)
