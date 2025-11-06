# app.py
"""
Single-file Streamlit app (merged + polished).
- Uses SQLite file 'users.db' in the repo / app folder.
- Password hashing: PBKDF2 (pure Python, no bcrypt).
- Verification flow: on-screen 4-digit code; verified users get 2 free uses.
- No search history stored (to keep DB light and deploy-friendly).
"""

# --- IMPORTS ---
import streamlit as st
import sqlite3
import time
import random
import json
import hashlib
import secrets
from difflib import get_close_matches
from typing import Optional, Tuple

# --- CONFIG ---
st.set_page_config(page_title="AI for Traditional Healing", page_icon="🌿", layout="centered")
DB_PATH = "users.db"

st.markdown(
    """
    <style>
    body { background-color: #f3fff5; }
    .stApp { color: #0b2f1b; }
    .stButton>button {
        color: white;
        background: linear-gradient(180deg,#2e8b57,#276a48);
        border-radius: 8px;
        padding: .6rem 1rem;
        font-weight: 600;
    }
    .stButton>button:hover {
        background: linear-gradient(180deg,#3ba469,#2b7d54);
    }
    .stTextInput>div>div>input, .stTextArea>div>div>textarea, .stSelectbox>div>div>select {
        background: #ffffff !important;
        color: #111111 !important;
        border: 1px solid #2e8b57 !important;
        border-radius: 6px !important;
        padding: .5rem !important;
    }
    h1,h2,h3 { color: #0b6623; font-weight:700; }
    .card { background: #fff; border-radius: 10px; padding: 1rem; box-shadow: 0 1px 6px rgba(0,0,0,0.05); margin-bottom: 0.9rem; border: 1px solid #dff3e6; }
    .subscription { background-color: #ffffff !important; color: #0b2f1b !important; padding: 1rem; border-radius: 10px; border: 1px solid #cfead6; }
    .hero { padding: 1rem; border-radius:12px; background: linear-gradient(180deg,#ffffff,#f1fff4); border:1px solid #dff3e6; }
    </style>
    """,
    unsafe_allow_html=True,
)

# --- UTILS: safe rerun ---
def safe_rerun():
    if hasattr(st, "rerun"):
        st.rerun()
    elif hasattr(st, "experimental_rerun"):
        st.experimental_rerun()

# --- DATABASE HELPERS (SQLite) ---
def get_connection():
    return sqlite3.connect(DB_PATH, check_same_thread=False)

def init_db(path: str = DB_PATH):
    """
    Creates the users table if missing. Uses DB_PATH file in working directory.
    """
    conn = get_connection()
    c = conn.cursor()
    c.execute("""
    CREATE TABLE IF NOT EXISTS users (
        email TEXT PRIMARY KEY,
        name TEXT,
        password_hash TEXT,
        verified INTEGER DEFAULT 0,
        verification_code TEXT,
        subscribed INTEGER DEFAULT 0,
        free_uses INTEGER DEFAULT 0
    )
    """)
    conn.commit()
    conn.close()

# --- PASSWORD (PBKDF2) ---
def hash_password(plain_password: str) -> str:
    """
    Returns salt$hash_hex. Uses PBKDF2-HMAC-SHA256 with 150,000 iterations.
    """
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", plain_password.encode("utf-8"), salt.encode("utf-8"), 150000)
    return f"{salt}${dk.hex()}"

def verify_password(plain_password: str, stored: str) -> bool:
    try:
        salt, hash_hex = stored.split("$", 1)
        dk = hashlib.pbkdf2_hmac("sha256", plain_password.encode("utf-8"), salt.encode("utf-8"), 150000)
        return dk.hex() == hash_hex
    except Exception:
        return False

# --- USER CRUD & AUTH ---
def create_user(db_path: str, name: str, email: str, password: str) -> Tuple[bool, str]:
    email = email.strip().lower()
    conn = get_connection()
    c = conn.cursor()
    c.execute("CREATE TABLE IF NOT EXISTS users (email TEXT PRIMARY KEY, name TEXT, password_hash TEXT, verified INTEGER DEFAULT 0, verification_code TEXT, subscribed INTEGER DEFAULT 0, free_uses INTEGER DEFAULT 0)")
    c.execute("SELECT email FROM users WHERE email = ?", (email,))
    if c.fetchone():
        conn.close()
        return False, "An account with that email already exists."
    pw_hash = hash_password(password)
    c.execute("INSERT INTO users (email, name, password_hash, verified, free_uses) VALUES (?, ?, ?, 0, 0)", (email, name, pw_hash))
    conn.commit()
    conn.close()
    return True, "Created"

def verify_user_code_in_db(db_path: str, email: str, code: str):
    email = email.strip().lower()
    conn = get_connection()
    c = conn.cursor()
    c.execute("UPDATE users SET verification_code = ? WHERE email = ?", (code, email))
    conn.commit()
    conn.close()

def mark_user_verified(email: str):
    conn = get_connection()
    c = conn.cursor()
    c.execute("UPDATE users SET verified = 1, verification_code = NULL, free_uses = 2 WHERE email = ?", (email.strip().lower(),))
    conn.commit()
    conn.close()

def verify_login(db_path: str, email: str, password: str) -> bool:
    email = email.strip().lower()
    conn = get_connection()
    c = conn.cursor()
    c.execute("SELECT password_hash FROM users WHERE email = ?", (email,))
    row = c.fetchone()
    conn.close()
    if not row:
        return False
    stored_hash = row[0]
    return verify_password(password, stored_hash)

def get_user_by_email(db_path: str, email: str) -> Optional[dict]:
    email = email.strip().lower()
    conn = get_connection()
    c = conn.cursor()
    c.execute("SELECT email, name, verified, subscribed, free_uses FROM users WHERE email = ?", (email,))
    row = c.fetchone()
    conn.close()
    if not row:
        return None
    return {
        "email": row[0],
        "name": row[1],
        "verified": bool(row[2]),
        "subscribed": bool(row[3]),
        "free_uses": row[4]
    }

def update_free_uses(db_path: str, email: str, free_uses: int):
    email = email.strip().lower()
    conn = get_connection()
    c = conn.cursor()
    c.execute("UPDATE users SET free_uses = ? WHERE email = ?", (int(free_uses), email))
    conn.commit()
    conn.close()

def grant_subscription(db_path: str, email: str):
    email = email.strip().lower()
    conn = get_connection()
    c = conn.cursor()
    c.execute("UPDATE users SET subscribed = 1, free_uses = 999 WHERE email = ?", (email,))
    conn.commit()
    conn.close()

# --- HERBAL DATA (your dataset) ---
HERBS_DATA = {
    "Common Cold": {
        "keywords": ["sneezing", "runny nose", "sore throat", "cough"],
        "herbs": {"English": ["Ginger", "Lemon", "Honey"], "Kiswahili": ["Tangawizi", "Ndimu", "Asali"]},
        "actions": ["Drink warm herbal tea", "Rest", "Stay hydrated"],
        "safety": "If fever persists >3 days, see a doctor."
    },
    "Flu": {
        "keywords": ["fever", "body ache", "cough", "chills"],
        "herbs": {"English": ["Ginger", "Garlic", "Lemon"], "Kiswahili": ["Tangawizi", "Kitunguu saumu", "Ndimu"]},
        "actions": ["Rest", "Fluids", "Warm teas"],
        "safety": "Seek care for breathing difficulty or very high fever."
    },
    "Malaria": {
        "keywords": ["fever", "chills", "sweating", "rigors"],
        "herbs": {"English": ["Artemisia", "Neem", "Lemongrass"], "Kiswahili": ["Artemisia", "Mwarobaini", "Lemongrass"]},
        "actions": ["Test for malaria", "Rest", "Hydration"],
        "safety": "High fever needs prompt hospital care."
    },
    "Typhoid": {
        "keywords": ["abdominal pain", "fever", "weakness", "loss of appetite"],
        "herbs": {"English": ["Neem", "Clove", "Garlic"], "Kiswahili": ["Mwarobaini", "Karafuu", "Kitunguu saumu"]},
        "actions": ["Maintain hygiene", "Hydration", "Seek medical care if severe"],
        "safety": "Seek hospital care for prolonged high fever."
    },
    "Diarrhea": {
        "keywords": ["loose stool", "stomach cramps", "dehydration"],
        "herbs": {"English": ["Guava leaves", "Ginger", "Banana"], "Kiswahili": ["Majani ya mpera", "Tangawizi", "Ndizi"]},
        "actions": ["Oral rehydration", "Soft foods", "Guava leaf tea"],
        "safety": "If lasts >2 days or blood in stool, seek care."
    },
    "Dysentery": {
        "keywords": ["bloody stool", "severe abdominal pain", "fever"],
        "herbs": {"English": ["Guava leaf", "Neem"], "Kiswahili": ["Majani ya mpera", "Mwarobaini"]},
        "actions": ["Hydration", "Seek medical attention"],
        "safety": "Urgent care if severe dehydration or bloody stool."
    },
    "Indigestion": {
        "keywords": ["bloating", "heartburn", "acid", "sour taste"],
        "herbs": {"English": ["Ginger", "Chamomile", "Fennel"], "Kiswahili": ["Tangawizi", "Chamomile", "Mfenel"]},
        "actions": ["Avoid spicy foods", "Small meals", "Ginger tea"],
        "safety": "Seek care if severe pain or vomiting blood."
    },
    "Acid Reflux": {
        "keywords": ["heartburn", "burning chest", "regurgitation"],
        "herbs": {"English": ["Aloe vera", "Chamomile", "Ginger"], "Kiswahili": ["Mshubiri", "Chamomile", "Tangawizi"]},
        "actions": ["Elevate head when sleeping", "Avoid trigger foods"],
        "safety": "Severe symptoms require medical review."
    },
    "Ulcer": {
        "keywords": ["stomach pain", "burning stomach", "ulcer"],
        "herbs": {"English": ["Aloe vera", "Licorice", "Banana"], "Kiswahili": ["Mshubiri", "Licorice", "Ndizi"]},
        "actions": ["Avoid NSAIDs", "Eat small meals"],
        "safety": "Black stools or severe pain — seek care."
    },
    "Headache": {
        "keywords": ["headache", "migraine", "throbbing head"],
        "herbs": {"English": ["Peppermint", "Feverfew", "Lavender"], "Kiswahili": ["Mint", "Feverfew", "Lavender"]},
        "actions": ["Rest", "Hydration", "Peppermint inhalation"],
        "safety": "Seek urgent care for sudden severe headache."
    },
    "Migraine": {
        "keywords": ["migraine", "aura", "sensitive to light"],
        "herbs": {"English": ["Feverfew", "Butterbur", "Peppermint"], "Kiswahili": ["Feverfew", "Butterbur", "Mint"]},
        "actions": ["Rest in dark room", "Hydrate", "Cold compress"],
        "safety": "See doctor for persistent migraines."
    },
    "Hypertension": {
        "keywords": ["high blood pressure", "dizziness", "headache"],
        "herbs": {"English": ["Garlic", "Hibiscus", "Celery"], "Kiswahili": ["Kitunguu saumu", "Hibiscus", "Celery"]},
        "actions": ["Reduce salt", "Exercise", "Monitor BP"],
        "safety": "Follow prescribed medications from a clinician."
    },
    "Hypotension": {
        "keywords": ["low blood pressure", "fainting", "lightheaded"],
        "herbs": {"English": ["Licorice (cautious)"], "Kiswahili": ["Licorice"]},
        "actions": ["Increase fluids", "Slow position changes"],
        "safety": "Persistent fainting — see a clinician."
    },
    "Diabetes": {
        "keywords": ["thirst", "frequent urination", "blurred vision"],
        "herbs": {"English": ["Moringa", "Bitter gourd", "Cinnamon"], "Kiswahili": ["Mlonge", "Karela", "Mdalasini"]},
        "actions": ["Monitor sugar", "Exercise", "Diet control"],
        "safety": "Regular medical monitoring required."
    },
    "Asthma": {
        "keywords": ["wheezing", "shortness of breath", "chest tightness"],
        "herbs": {"English": ["Ginger", "Peppermint", "Licorice"], "Kiswahili": ["Tangawizi", "Mint", "Licorice"]},
        "actions": ["Avoid triggers", "Steam inhalation", "Follow inhaler plan"],
        "safety": "Severe attack — seek emergency care."
    },
    "Bronchitis": {
        "keywords": ["productive cough", "chest congestion", "phlegm"],
        "herbs": {"English": ["Honey", "Ginger", "Thyme"], "Kiswahili": ["Asali", "Tangawizi", "Thyme"]},
        "actions": ["Steam", "Hydration", "Warm teas"],
        "safety": "High fever or breathing difficulty — see a doctor."
    },
    "Pneumonia": {
        "keywords": ["difficulty breathing", "chest pain", "high fever"],
        "herbs": {"English": ["Eucalyptus", "Garlic", "Ginger"], "Kiswahili": ["Eucalyptus", "Kitunguu saumu", "Tangawizi"]},
        "actions": ["Seek medical care", "Keep warm", "Hydration"],
        "safety": "Medical attention urgently recommended."
    },
    "Sinusitis": {
        "keywords": ["sinus pain", "facial pressure", "blocked nose"],
        "herbs": {"English": ["Peppermint", "Eucalyptus", "Ginger"], "Kiswahili": ["Mint", "Eucalyptus", "Tangawizi"]},
        "actions": ["Steam inhalation", "Saline rinses"],
        "safety": "Persistent pain or vision changes — see clinician."
    },
    "Allergy": {
        "keywords": ["itchy eyes", "sneezing", "hives"],
        "herbs": {"English": ["Nettle", "Butterbur", "Chamomile"], "Kiswahili": ["Nettle", "Butterbur", "Chamomile"]},
        "actions": ["Avoid allergen", "Antihistamines (if advised)"],
        "safety": "Anaphylaxis requires emergency care."
    },
    "Skin Rash": {
        "keywords": ["rash", "itching", "redness"],
        "herbs": {"English": ["Aloe vera", "Neem", "Turmeric"], "Kiswahili": ["Mshubiri", "Mwarobaini", "Manjano"]},
        "actions": ["Keep clean", "Apply aloe vera gel"],
        "safety": "Rapid spreading or fever — seek care."
    },
    "Eczema": {
        "keywords": ["dry skin", "itchy patches", "eczema"],
        "herbs": {"English": ["Oatmeal baths", "Aloe vera", "Chamomile"], "Kiswahili": ["Oatmeal", "Mshubiri", "Chamomile"]},
        "actions": ["Moisturize", "Avoid irritants"],
        "safety": "Seek dermatologist for severe cases."
    },
    "Psoriasis": {
        "keywords": ["silvery scales", "thick patches"],
        "herbs": {"English": ["Aloe vera", "Turmeric"], "Kiswahili": ["Mshubiri", "Manjano"]},
        "actions": ["Moisturize", "Avoid triggers"],
        "safety": "Chronic condition — specialist care advised."
    },
    "Acne": {
        "keywords": ["pimples", "blackheads", "whiteheads"],
        "herbs": {"English": ["Tea tree oil (diluted)", "Neem"], "Kiswahili": ["Tea tree", "Mwarobaini"]},
        "actions": ["Gentle cleansing", "Avoid heavy cosmetics"],
        "safety": "Severe cystic acne — see clinician."
    },
    "UTI": {
        "keywords": ["burning urination", "frequent urination", "urine smell"],
        "herbs": {"English": ["Cranberry", "Garlic", "Parsley"], "Kiswahili": ["Cranberry", "Kitunguu saumu", "Parsley"]},
        "actions": ["Hydration", "See clinician for antibiotics if needed"],
        "safety": "Fever or back pain — urgent care."
    },
    "Kidney Stones": {
        "keywords": ["severe flank pain", "blood in urine", "colic pain"],
        "herbs": {"English": ["Lemon water", "Nettle"], "Kiswahili": ["Ndimu", "Nettle"]},
        "actions": ["Hydration", "Seek medical imaging if severe"],
        "safety": "Severe pain or inability to pass urine — emergency."
    },
    "Arthritis": {
        "keywords": ["joint pain", "stiffness", "swelling"],
        "herbs": {"English": ["Turmeric", "Ginger", "Boswellia"], "Kiswahili": ["Manjano", "Tangawizi", "Boswellia"]},
        "actions": ["Warm compress", "Gentle exercise"],
        "safety": "Chronic swelling needs clinician review."
    },
    "Gout": {
        "keywords": ["sudden joint pain", "big toe pain", "red swollen joint"],
        "herbs": {"English": ["Cherry", "Turmeric"], "Kiswahili": ["Cherry", "Manjano"]},
        "actions": ["Limit purine foods", "Hydration"],
        "safety": "Severe attacks — see clinician."
    },
    "Back Pain": {
        "keywords": ["lower back pain", "stiff back", "sciatica"],
        "herbs": {"English": ["Turmeric", "Ginger", "Arnica (topical)"], "Kiswahili": ["Manjano", "Tangawizi", "Arnica"]},
        "actions": ["Gentle stretching", "Heat therapy"],
        "safety": "Numbness, weakness or bowel/bladder changes — urgent care."
    },
    "Toothache": {
        "keywords": ["tooth pain", "toothache", "sensitive tooth"],
        "herbs": {"English": ["Clove oil", "Garlic"], "Kiswahili": ["Karafuu", "Kitunguu saumu"]},
        "actions": ["Saltwater rinse", "See dentist"],
        "safety": "Severe swelling or fever — urgent dental care."
    },
    "Sore Throat": {
        "keywords": ["sore throat", "painful swallow", "pharyngitis"],
        "herbs": {"English": ["Honey", "Gargle salt water", "Ginger"], "Kiswahili": ["Asali", "Chumvi ya kumwagika", "Tangawizi"]},
        "actions": ["Warm drinks", "Salt gargle"],
        "safety": "Trouble breathing — seek emergency care."
    },
    "Tonsillitis": {
        "keywords": ["swollen tonsils", "sore throat", "fever"],
        "herbs": {"English": ["Garlic", "Honey"], "Kiswahili": ["Kitunguu saumu", "Asali"]},
        "actions": ["Hydration", "See clinician if persistent"],
        "safety": "Difficulty breathing or severe fever — urgent."
    },
    "Ear Infection": {
        "keywords": ["ear pain", "ear discharge", "hearing loss"],
        "herbs": {"English": ["Garlic oil (careful)", "Warm compress"], "Kiswahili": ["Kitunguu saumu", "Compress ya joto"]},
        "actions": ["See clinician for ear exam"],
        "safety": "High fever or severe pain — urgent."
    },
    "Conjunctivitis": {
        "keywords": ["red eye", "eye discharge", "itchy eyes"],
        "herbs": {"English": ["Chamomile compress", "Clean water rinses"], "Kiswahili": ["Chamomile", "Maji safi"]},
        "actions": ["Avoid touching eyes", "Cleanliness"],
        "safety": "Severe pain or vision change — see clinician."
    },
    "Insomnia": {
        "keywords": ["can't sleep", "sleeplessness", "restless night"],
        "herbs": {"English": ["Chamomile", "Valerian", "Lavender"], "Kiswahili": ["Chamomile", "Valerian", "Lavender"]},
        "actions": ["Sleep routine", "Avoid caffeine"],
        "safety": "Chronic insomnia — seek medical advice."
    },
    "Anxiety": {
        "keywords": ["anxiety", "nervousness", "panic"],
        "herbs": {"English": ["Lemon balm", "Chamomile", "Lavender"], "Kiswahili": ["Lemon balm", "Chamomile", "Lavender"]},
        "actions": ["Breathing exercises", "Counseling"],
        "safety": "Severe panic or self-harm thoughts — seek immediate help."
    },
    "Depression": {
        "keywords": ["low mood", "hopelessness", "loss of interest"],
        "herbs": {"English": ["St. John's Wort (interacts with meds)", "Rhodiola"], "Kiswahili": ["St. John's Wort", "Rhodiola"]},
        "actions": ["Social support", "Professional help"],
        "safety": "Suicidal thoughts — seek urgent help."
    },
    "Menstrual Cramps": {
        "keywords": ["period pain", "cramps", "dysmenorrhea"],
        "herbs": {"English": ["Ginger", "Cinnamon", "Chamomile"], "Kiswahili": ["Tangawizi", "Mdalasini", "Chamomile"]},
        "actions": ["Heat pad", "Gentle exercise"],
        "safety": "Heavy bleeding or severe pain — see clinician."
    },
    "Infertility (general)": {
        "keywords": ["fertility issues", "can't conceive"],
        "herbs": {"English": ["Maca (consult clinician)", "Vitex"], "Kiswahili": ["Maca", "Vitex"]},
        "actions": ["Medical evaluation", "Healthy lifestyle"],
        "safety": "See fertility specialist for investigation."
    },
    "Vaginal Infection": {
        "keywords": ["vaginal discharge", "itching", "odor"],
        "herbs": {"English": ["Yogurt (probiotics)", "Tea tree oil (diluted)"], "Kiswahili": ["Yogurt", "Tea tree"]},
        "actions": ["See clinician for diagnosis", "Avoid self-medication"],
        "safety": "Pain or fever — seek care."
    },
    "Prostatitis": {
        "keywords": ["pelvic pain", "urinary symptoms", "fever"],
        "herbs": {"English": ["Saw palmetto", "Pumpkin seed"], "Kiswahili": ["Saw palmetto", "Pumpkin seed"]},
        "actions": ["See clinician", "Hydration"],
        "safety": "Fever or severe pain — urgent care."
    },
    "Cold Sores": {
        "keywords": ["blisters on lip", "tingling lip", "cold sore"],
        "herbs": {"English": ["Lemon balm", "Aloe vera"], "Kiswahili": ["Lemon balm", "Mshubiri"]},
        "actions": ["Topical care", "Avoid sharing utensils"],
        "safety": "Severe spreading — see clinician."
    },
    "Fungal Nail": {
        "keywords": ["thick nail", "discolored nail", "fungal nail"],
        "herbs": {"English": ["Tea tree oil (diluted)", "Vinegar soaks"], "Kiswahili": ["Tea tree", "Siki"]},
        "actions": ["Keep nails dry", "Topical treatments"],
        "safety": "See podiatrist for severe cases."
    },
    "Ringworm": {
        "keywords": ["ring-shaped rash", "scaly patch"],
        "herbs": {"English": ["Turmeric paste", "Neem"], "Kiswahili": ["Manjano", "Mwarobaini"]},
        "actions": ["Keep area clean", "Topical remedies"],
        "safety": "Spreading rash — see clinician."
    },
    "Contact Dermatitis": {
        "keywords": ["itchy rash after contact", "blisters"],
        "herbs": {"English": ["Oatmeal baths", "Aloe vera"], "Kiswahili": ["Oatmeal", "Mshubiri"]},
        "actions": ["Wash area", "Avoid scratching"],
        "safety": "Severe swelling or breathing trouble — emergency."
    },
    "Motion Sickness": {
        "keywords": ["nausea in vehicle", "dizziness on travel"],
        "herbs": {"English": ["Ginger", "Peppermint"], "Kiswahili": ["Tangawizi", "Mint"]},
        "actions": ["Fresh air", "Ginger candy or tea"],
        "safety": "Severe vomiting — see clinician."
    },
    "Nausea": {
        "keywords": ["nausea", "feeling sick", "want to vomit"],
        "herbs": {"English": ["Ginger", "Peppermint"], "Kiswahili": ["Tangawizi", "Mint"]},
        "actions": ["Small sips of clear fluids", "Ginger tea"],
        "safety": "Persistent vomiting — seek care."
    },
    "Hemorrhoids": {
        "keywords": ["bleeding from anus", "painful lump", "hemorrhoid"],
        "herbs": {"English": ["Witch hazel", "Aloe vera"], "Kiswahili": ["Witch hazel", "Mshubiri"]},
        "actions": ["Sitz baths", "Fiber and fluids"],
        "safety": "Heavy bleeding — seek medical attention."
    },
    "Anemia": {
        "keywords": ["fatigue", "pale", "weakness"],
        "herbs": {"English": ["Iron-rich foods", "Moringa"], "Kiswahili": ["Vyenye chuma", "Mlonge"]},
        "actions": ["Dietary iron", "See clinician for testing"],
        "safety": "Severe symptoms — urgent evaluation."
    },
    "Cold Hands/Feet": {
        "keywords": ["cold hands", "cold feet", "poor circulation"],
        "herbs": {"English": ["Ginger", "Cayenne (cautious)"], "Kiswahili": ["Tangawizi", "Cayenne"]},
        "actions": ["Keep warm", "Exercise"],
        "safety": "Persistent ischemia — seek clinician."
    },
    "Nosebleed": {
        "keywords": ["nose bleed", "epistaxis"],
        "herbs": {"English": ["Apply pressure", "Keep head forward"], "Kiswahili": ["Shinikiza pua", "Kaa mbele"]},
        "actions": ["Pinch nose for 10-15 minutes", "Seek care if recurrent"],
        "safety": "Heavy bleeding or after head injury — emergency."
    },
    "Hypoglycemia": {
        "keywords": ["sweating", "shakiness", "low blood sugar"],
        "herbs": {"English": ["Quick sugar (juice)"], "Kiswahili": ["Juisi ya sukari"]},
        "actions": ["Give fast-acting sugar", "Seek medical help if severe"],
        "safety": "Loss of consciousness — emergency."
    }
}

# --- INITIALIZE DB ---
init_db(DB_PATH)

# --- SESSION DEFAULTS ---
DEFAULTS = {
    "page": "🏠 Home",
    "logged_in": False,
    "email": None,
    "free_uses": 0,
    "pending_user": None,
    "next_action": None,
}
for k, v in DEFAULTS.items():
    if k not in st.session_state:
        st.session_state[k] = v

def navigate_to(page):
    st.session_state.page = page
    try:
        safe_rerun()
    except Exception:
        pass

# --- SIDEBAR NAVIGATION ---
menu = st.sidebar.radio(
    "Navigation",
    ["🏠 Home", "🔐 Register/Login", "💳 Subscription", "🌿 AI Tool"],
    index=["🏠 Home", "🔐 Register/Login", "💳 Subscription", "🌿 AI Tool"].index(st.session_state.page),
)
st.session_state.page = menu

# --- HOME PAGE ---
if st.session_state.page == "🏠 Home":
    st.markdown("<div class='hero'>", unsafe_allow_html=True)
    st.title("🌿 AI for Traditional Healing")
    st.markdown("### Intelligent guidance, rooted in local herbal knowledge")
    st.write(
        "Welcome! This app helps you translate symptoms (English or Kiswahili) into suggested local herbal remedies, "
        "simple healing actions, and safety guidance. It is informational only — not a replacement for medical care."
    )
    st.markdown("---")
    st.subheader("Why this matters")
    st.write(
        "- Preserve traditional knowledge while adding an easy-to-use interface.\n"
        "- Designed for accessibility and quick community usage.\n"
        "- Simple verification & free trial to let users test the tool."
    )
    st.markdown("---")
    st.subheader("How to use (quick)")
    st.write(
        "1. Register — create an account (name, email, password).  \n"
        "2. Verify — a 4-digit code will appear on-screen; enter it to activate your trial.  \n"
        "3. Try — you get **2 free checks**; the AI suggests herbs + safety tips.  \n"
        "4. Subscribe — unlock unlimited access (demo payments not included)."
    )
    c1, c2 = st.columns([2,1])
    with c2:
        if st.button("🚀 Start — Register"):
            st.session_state.next_action = "Register"
            navigate_to("🔐 Register/Login")
    st.caption("© 2025 AI for Traditional Healing — Built with care.")
    st.markdown("</div>", unsafe_allow_html=True)

# --- REGISTER / VERIFY / LOGIN ---
elif st.session_state.page == "🔐 Register/Login":
    st.header("Register / Verify / Login")

    options = ["Register", "Verify Account", "Login"]
    default_index = 0
    next_action = st.session_state.get("next_action")
    if next_action in options:
        default_index = options.index(next_action)

    action = next_action if next_action else st.selectbox("Action", options, index=default_index)
    if next_action:
        st.session_state.pop("next_action")

    # REGISTER
    if action == "Register":
        st.subheader("Create an account")
        name = st.text_input("Full name", key="reg_name", placeholder="e.g. Asha Mohamed")
        email = st.text_input("Email address", key="reg_email", placeholder="you@example.com")
        password = st.text_input("Password", type="password", key="reg_password", placeholder="Choose a secure password")

        if st.button("Register"):
            if not (name and email and password):
                st.warning("Please complete all fields.")
            else:
                email_l = email.strip().lower()
                ok, msg = create_user(DB_PATH, name.strip(), email_l, password)
                if not ok:
                    st.error(msg)
                else:
                    code = str(random.randint(1000, 9999))
                    verify_user_code_in_db(DB_PATH, email_l, code)
                    # store pending info in session so we can show it in the verify step
                    st.session_state.pending_user = {"name": name.strip(), "email": email_l, "code": code}
                    st.balloons()
                    st.success(f"Account created for {name.strip()} — verification code: **{code}** (demo).")
                    st.info("Enter this 4-digit code in the next step to activate your 2 free checks.")
                    st.session_state.next_action = "Verify Account"
                    time.sleep(0.9)
                    safe_rerun()

    # VERIFY ACCOUNT
    elif action == "Verify Account":
        st.subheader("Account Verification")
        st.write("Enter the code displayed during registration:")

        # Prefer verification code saved in session pending_user, otherwise fetch from DB
        displayed_code = None
        if st.session_state.get("pending_user") and st.session_state["pending_user"].get("code"):
            displayed_code = st.session_state["pending_user"]["code"]
        else:
            # try to fetch code from DB if user provided email earlier
            pending = st.session_state.get("pending_user")
            if pending and pending.get("email"):
                conn = get_connection()
                c = conn.cursor()
                c.execute("SELECT verification_code FROM users WHERE email = ?", (pending["email"],))
                r = c.fetchone()
                conn.close()
                if r:
                    displayed_code = r[0]

        # For demo: show code on screen (in real app you'd send via email/SMS)
        st.info(f"Your verification code: {displayed_code if displayed_code else 'N/A'}")

        entered_code = st.text_input("Enter verification code", key="verify_code")

        if st.button("Verify Account"):
            # determine which email we're verifying
            verifying_email = None
            if st.session_state.get("pending_user") and st.session_state["pending_user"].get("email"):
                verifying_email = st.session_state["pending_user"]["email"]
            else:
                st.error("No pending user found. Please register first or enter your email below.")
                verifying_email = st.text_input("Email used to register", key="verify_email_manual")
                if not verifying_email:
                    st.stop()

            # fetch the saved code from DB to compare (more robust)
            conn = get_connection()
            c = conn.cursor()
            c.execute("SELECT verification_code FROM users WHERE email = ?", (verifying_email.strip().lower(),))
            row = c.fetchone()
            conn.close()
            saved_code = row[0] if row else None

            if not saved_code:
                st.error("No verification code found for that email. Make sure you registered or try re-registering.")
            else:
                if entered_code.strip() == saved_code:
                    # mark verified in DB and grant 2 free uses
                    mark_user_verified(verifying_email)
                    # update session to reflect verification
                    st.session_state["pending_user_verified"] = verifying_email.strip().lower()
                    st.success("✅ Account verified successfully! You can now log in.")
                    # clear pending_user but keep a small hint
                    st.session_state.pop("pending_user", None)
                    # set next action to Login and rerun to bring up login UI
                    st.session_state.next_action = "Login"
                    time.sleep(0.6)
                    safe_rerun()
                else:
                    st.error("❌ Incorrect verification code. Please try again.")

    # LOGIN
    elif action == "Login":
        st.subheader("Login")
        st.markdown("Use your registered email and password.")
        email_in = st.text_input("Email", key="login_email", placeholder="you@example.com")
        pw_in = st.text_input("Password", type="password", key="login_pw", placeholder="Your password")

        if st.button("Login"):
            if not (email_in and pw_in):
                st.warning("Enter both email and password.")
            else:
                login_ok = verify_login(DB_PATH, email_in.strip().lower(), pw_in)
                if not login_ok:
                    st.error("Invalid email or password.")
                else:
                    user = get_user_by_email(DB_PATH, email_in.strip().lower())
                    if not user:
                        st.error("Account not found. Please register.")
                    elif not user.get("verified"):
                        st.warning("Account not yet verified. Please verify before logging in.")
                        st.session_state.next_action = "Verify Account"
                        time.sleep(0.5)
                        safe_rerun()
                    else:
                        st.session_state.logged_in = True
                        st.session_state.email = user.get("email")
                        if user.get("subscribed"):
                            st.session_state.free_uses = 999
                        else:
                            # use DB value (should be 2 for newly verified users)
                            st.session_state.free_uses = user.get("free_uses", 2)
                        st.success("✅ Login successful — redirecting to AI Tool")
                        time.sleep(0.6)
                        navigate_to("🌿 AI Tool")

# --- SUBSCRIPTION ---
elif st.session_state.page == "💳 Subscription":
    st.header("Subscription (Demo)")
    st.write("After using your free checks, subscribe to continue. (No real payments in this demo.)")
    st.markdown("<div class='subscription'>", unsafe_allow_html=True)
    plans = {"Daily": "$1", "Weekly": "$5", "Monthly": "$15", "Yearly": "$50"}
    for name, price in plans.items():
        st.markdown(f"**{name} — {price}**")
        if st.button(f"Subscribe — {name}", key=f"sub_{name}"):
            if not st.session_state.logged_in:
                st.warning("Please login first to subscribe.")
            else:
                grant_subscription(DB_PATH, st.session_state.email)
                st.session_state.free_uses = 999
                st.success(f"Subscribed to {name} (demo). Unlimited access unlocked.")
    st.markdown("</div>", unsafe_allow_html=True)

# --- AI TOOL (symptom checker) ---
elif st.session_state.page == "🌿 AI Tool":
    st.header("AI Symptom Checker 🌿")
    if not st.session_state.logged_in:
        st.warning("Please login to use the AI tool.")
        if st.button("Go to Login"):
            navigate_to("🔐 Register/Login")
    else:
        st.write(f"Logged in as: **{st.session_state.email}**")
        st.write(f"Free uses remaining: **{st.session_state.free_uses}**")
        language = st.selectbox("Language / Lugha", ["English", "Kiswahili"], index=0)
        symptoms = st.text_area("Describe your symptoms (English or Kiswahili):", placeholder="e.g. fever and headache, or 'homa na maumivu ya kichwa'")

        col1, col2 = st.columns([2,1])
        with col1:
            if st.button("Analyze Symptoms"):
                if not symptoms or not symptoms.strip():
                    st.warning("Please enter some symptoms.")
                elif st.session_state.free_uses <= 0:
                    st.warning("No free checks left. Please subscribe.")
                    if st.button("Go to Subscription"):
                        navigate_to("💳 Subscription")
                else:
                    # consume a free use and update DB
                    st.session_state.free_uses -= 1
                    if st.session_state.email:
                        update_free_uses(DB_PATH, st.session_state.email, st.session_state.free_uses)

                    user_text = symptoms.lower().strip()
                    tokens = [t.strip() for t in user_text.replace(',', ' ').split() if t.strip()]

                    best_match = None
                    best_score = 0.0
                    best_matches_detail = {}

                    for disease, info in HERBS_DATA.items():
                        score = 0.0
                        matched_keywords = []
                        for kw in info["keywords"]:
                            kw_l = kw.lower()
                            if kw_l in user_text:
                                score += 2.0
                                matched_keywords.append((kw, "exact"))
                            else:
                                close = get_close_matches(kw_l, [user_text], n=1, cutoff=0.6)
                                if close:
                                    score += 1.2
                                    matched_keywords.append((kw, "fuzzy"))
                                else:
                                    for tok in tokens:
                                        if tok and (tok in kw_l or kw_l in tok):
                                            score += 0.6
                                            matched_keywords.append((kw, f"partial:{tok}"))
                                            break
                        norm = max(1, len(info["keywords"]))
                        final_score = score / norm
                        if final_score > best_score:
                            best_score = final_score
                            best_match = disease
                            best_matches_detail = {"matched": matched_keywords, "score": final_score}

                    if best_match and best_score >= 0.35:
                        data = HERBS_DATA[best_match]
                        st.success(f"🌿 Possible condition: **{best_match}** — confidence {best_score:.2f}")
                        st.markdown("**Matched evidence:**")
                        if best_matches_detail["matched"]:
                            for m_kw, m_type in best_matches_detail["matched"]:
                                st.write(f"- {m_kw} ({m_type})")
                        herbs = data["herbs"].get(language, data["herbs"]["English"])
                        st.subheader("Recommended Herbs")
                        st.write(", ".join(herbs))
                        st.subheader("Healing Actions")
                        for act in data["actions"]:
                            st.write(f"- {act}")
                        st.info(f"⚕️ Safety: {data['safety']}")
                    else:
                        st.error("Could not identify a clear condition. Try clearer symptoms or different keywords.")

        with col2:
            st.subheader("Account")
            st.write("Use the sidebar to register, verify, login, or subscribe.")
            st.write("If you need help, re-open the Register/Login page.")

# --- END ---
