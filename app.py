# app.py
# Streamlit + LangChain (Gemini) Survey Chatbot (navbar + tag ratings + no sidebar)

import os
import re
import json
import pathlib
from datetime import datetime
from typing import Dict, Any

import streamlit as st
from dotenv import load_dotenv
load_dotenv()
# add near the top with other imports
from gemini_logging import get_gemini_callbacks


# LangChain / Gemini
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.messages import SystemMessage, HumanMessage

# ------------------------------
# Config
# ------------------------------

# at the top with other imports
from sheetIntegration import append_survey_row_env

# ... inside step == 11, after you compute `summary`, build `save_text`, and before/after file saves:
spreadsheet_id = os.getenv("SPREADSHEET_ID")
worksheet_title = os.getenv("WORKSHEET_TITLE", "Sheet1")


st.set_page_config(page_title="Survey Companion", page_icon="📋", layout="wide")
# load_dotenv()

GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY")
if not GOOGLE_API_KEY:
    st.error("Missing GOOGLE_API_KEY. Create a .env file with GOOGLE_API_KEY=your_key")
    st.stop()

LLM_MODEL = os.getenv("GEMINI_MODEL_NAME", "gemini-1.5-flash")

SERVICES = ["Purchase", "Repair/Service", "Trade-in", "Accessories"]
PRODUCTS = [
    "Pixel 8 Pro", "iPhone 15", "Samsung S24 Ultra", "OnePlus 12",
    "Xiaomi 14 Pro", "Nothing Phone 2a", "Realme GT 6"
]
RATING_FIELDS = [
    ("quality", "Product Quality"),
    ("customer_support", "Customer Support"),
    ("manual_clarity", "Manual Instruction Clarity"),
    ("networking", "Network/Connectivity"),
    ("camera", "Camera Performance"),
]

SAVE_DIR = pathlib.Path("results")
SAVE_DIR.mkdir(exist_ok=True)

# ------------------------------
# LLM helpers (cached)
# ------------------------------
@st.cache_resource(show_spinner=False)
def get_llm():
    return ChatGoogleGenerativeAI(
        model=LLM_MODEL,
        google_api_key=GOOGLE_API_KEY,
        temperature=0.5,
        max_output_tokens=300,
    )

LLM = get_llm()

SYSTEM_PROMPT = (
    "You are a friendly, concise survey assistant for a mobile phone store. "
    "Keep messages to one or two sentences. Guide users step-by-step through the survey. "
    "Be supportive, polite, and crisp."
)

def _llm_safe_invoke(msgs, context: str = ""):
    try:
        resp = LLM.invoke(msgs, config={"callbacks": get_gemini_callbacks(context)})
        return (getattr(resp, "content", "") or "").strip()
    except Exception:
        return ""

def get_prompt_for_task(task: str, fallback: str) -> str:
    st.session_state.setdefault("prompt_cache", {})
    cache = st.session_state["prompt_cache"]
    if task in cache:
        return cache[task]
    msgs = [
        SystemMessage(content=SYSTEM_PROMPT),
        HumanMessage(content=(
            "Write ONE short, friendly sentence (no list, no prefix) that " + task +
            ". Keep it under ~25 words."
        )),
    ]
    line = _llm_safe_invoke(msgs, context=f"prompt:{task}") or fallback
    cache[task] = line
    return line

def llm_summarize(answers: Dict[str, Any]) -> str:
    payload = json.dumps(answers, ensure_ascii=False, indent=2)
    msgs = [
        SystemMessage(content=SYSTEM_PROMPT),
        HumanMessage(content=(
            "Summarize the following survey responses into 3–6 crisp bullet points, "
            "highlighting sentiment, highs/lows, and overall recommendation.\n\n"
            f"{payload}"
        )),
    ]
    return _llm_safe_invoke(msgs, context="summary") or "Overall: feedback captured. Thanks for your time!"

# ------------------------------
# Session state
# ------------------------------
def init_state():
    st.session_state.setdefault("step", 0)
    st.session_state.setdefault("chat", [])  # [{role, content}]
    st.session_state.setdefault("final_summary", None)
    st.session_state.setdefault("answers", {
        "name": None,
        "email": None,
        "service": None,
        "product": None,
        "ratings": {k: None for k, _ in RATING_FIELDS},
        "comments": None,
        "timestamp": None,
    })
    st.session_state.setdefault("announced_steps", set())

def reset_survey():
    for k in ["step", "chat", "answers", "prompt_cache", "announced_steps","final_summary"]:
        if k in st.session_state:
            del st.session_state[k]
    init_state()

init_state()

# ------------------------------
# Styles (right user, left AI + pills look + top navbar)
# ------------------------------
st.markdown(
    """
    <style>
      /* Top navbar */
      .topbar {position: sticky; top: 0; z-index: 999; background: white;
               border-bottom: 1px solid #e5e7eb; padding: 12px 8px; }
      .topbar h1 {font-size: 1.1rem; margin: 0; padding: 0;}
      /* Chat alignment */
      [data-testid="stChatMessage"] .stMarkdown {max-width: 100%;}
      [data-testid="stChatMessage"] {display:flex; align-items:flex-start;}
      [data-testid="stChatMessageUser"] {justify-content:flex-end;}
      [data-testid="stChatMessageUser"] > div:nth-child(2) {
        background:#fee2e2; border-radius:14px; padding:10px 12px;
      }
      [data-testid="stChatMessageAssistant"] > div:nth-child(2) {
        background:#f1f5f9; border-radius:14px; padding:10px 12px;
      }
      /* Radio -> pill chips */
      div[role="radiogroup"] label { 
        border: 1px solid #d1d5db; border-radius: 999px; padding: 6px 10px; margin: 4px;
      }
      div[role="radiogroup"] label:hover { border-color:#94a3b8; }
      /* Hide default radio circles */
      div[role="radiogroup"] input[type="radio"] { display: none; }
      /* Gradient legend bar */
      .spectrum {
        height: 8px; border-radius: 999px; margin: 6px 0 2px 0;
        background: linear-gradient(90deg, #ef4444, #f59e0b, #22c55e);
      }
    </style>
    """,
    unsafe_allow_html=True,
)

# ------------------------------
# Chat helpers
# ------------------------------
def say(role: str, text: str):
    st.session_state.chat.append({"role": role, "content": text})
    st.chat_message(role).write(text)

def render_history():
    for m in st.session_state.chat:
        st.chat_message(m["role"]).write(m["content"])

def announce_once(step_key: str, task: str, fallback: str):
    if step_key in st.session_state.announced_steps:
        return
    line = get_prompt_for_task(task, fallback)
    say("assistant", line)
    st.session_state.announced_steps.add(step_key)

# ------------------------------
# Validation
# ------------------------------
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
def valid_email(s: str) -> bool:
    return bool(EMAIL_RE.match(s or ""))

# ------------------------------
# Top navbar (no sidebar)
# ------------------------------
with st.container():
    st.markdown('<div class="topbar">', unsafe_allow_html=True)
    nav_l, nav_r = st.columns([0.8, 0.2], vertical_alignment="center")
    with nav_l:
        st.markdown("### 📋 Survey Companion Bot")
    with nav_r:
        if st.button("🔄 Reset Survey", use_container_width=True):
            reset_survey()
            st.rerun()
    st.markdown('</div>', unsafe_allow_html=True)

# ------------------------------
# Body
# ------------------------------
render_history()
step = st.session_state.step

# Helper to render a 1..10 single-select pill group with spectrum & emojis
EMOJI_SCALE = {
    1:"😡", 2:"😠", 3:"🙁", 4:"😕", 5:"😐",
    6:"🙂", 7:"😊", 8:"😄", 9:"😁", 10:"😍"
}
def rating_pills(field_key: str, label: str):
    st.markdown(f"**Rate {label}**")
    st.markdown('<div class="spectrum"></div>', unsafe_allow_html=True)
    options = [f"{n} {EMOJI_SCALE[n]}" for n in range(1, 11)]
    current = st.session_state.answers["ratings"][field_key]
    # Map current value back to label for selection
    index = None
    if current is not None:
        index = current - 1
    choice = st.radio(
        " ", options, index=index, horizontal=True, label_visibility="collapsed",
        key=f"radio_{field_key}"
    )
    # Store the numeric value immediately (no LLM call happens here)
    if choice:
        st.session_state.answers["ratings"][field_key] = int(choice.split()[0])

# ------------------------------
# Steps (each inside a form; only Next/Finish submits)
# ------------------------------

# Step 0: Greeting
if step == 0:
    announce_once("s0",
        "greets the user and explains you will collect a quick survey in a few short steps",
        "Hi! I’ll guide you through a quick survey in a few short steps.")
    st.session_state.step = 1
    st.rerun()

# Step 1: Name
elif step == 1:
    announce_once("s1", "asks for the user's full name", "What’s your full name?")
    with st.chat_message("assistant"):
        with st.form("name_form", clear_on_submit=False):
            name = st.text_input("Your full name", placeholder="e.g., Akshay Pratap Singh")
            submitted = st.form_submit_button("Next ▶")
            if submitted:
                if not name.strip():
                    st.warning("Please enter your name.")
                else:
                    say("user", name.strip())
                    st.session_state.answers["name"] = name.strip()
                    st.session_state.step = 2
                    st.rerun()

# Step 2: Email
elif step == 2:
    announce_once("s2", "politely asks for the user's email address for follow-up",
                  "Please share your email address for follow-up.")
    with st.chat_message("assistant"):
        with st.form("email_form", clear_on_submit=False):
            email = st.text_input("Email", placeholder="you@example.com")
            submitted = st.form_submit_button("Next ▶")
            if submitted:
                if not valid_email(email):
                    st.warning("Please enter a valid email address.")
                else:
                    say("user", email.strip())
                    st.session_state.answers["email"] = email.strip()
                    st.session_state.step = 3
                    st.rerun()

# Step 3: Service
elif step == 3:
    announce_once("s3", "asks the user to pick the service category they interacted with",
                  "Which service did you use?")
    with st.chat_message("assistant"):
        with st.form("service_form", clear_on_submit=False):
            service = st.radio("Select a service", SERVICES, index=None, horizontal=True)
            submitted = st.form_submit_button("Next ▶")
            if submitted:
                if not service:
                    st.warning("Please select a service.")
                else:
                    say("user", service)
                    st.session_state.answers["service"] = service
                    st.session_state.step = 4
                    st.rerun()

# Step 4: Product
elif step == 4:
    announce_once("s4", "asks which phone model the user bought; they should choose exactly one",
                  "Which phone model did you buy?")
    with st.chat_message("assistant"):
        with st.form("product_form", clear_on_submit=False):
            product = st.radio("Which product did you buy?", PRODUCTS, index=None)
            submitted = st.form_submit_button("Next ▶")
            if submitted:
                if not product:
                    st.warning("Please pick one product.")
                else:
                    say("user", product)
                    st.session_state.answers["product"] = product
                    st.session_state.step = 5
                    st.rerun()

# Steps 5-9: Ratings (tag-like chips, single select)
elif 5 <= step < 10:
    idx = step - 5
    key, label = RATING_FIELDS[idx]
    announce_once(f"s_rating_{key}",
                  f"asks the user to rate **{label}** on a scale of 1 to 10",
                  f"On a scale of 1 to 10, how would you rate {label.lower()}?")
    with st.chat_message("assistant"):
        with st.form(f"rating_form_{key}", clear_on_submit=False):
            rating_pills(key, label)
            submitted = st.form_submit_button("Next ▶")
            if submitted:
                val = st.session_state.answers["ratings"][key]
                if val is None:
                    st.warning("Please choose one rating.")
                else:
                    say("user", f"{val} {EMOJI_SCALE[val]}")
                    st.session_state.step += 1
                    st.rerun()

# Step 10: Comments
elif step == 10:
    announce_once("s10", "asks for any additional comments about the product or experience",
                  "Any additional comments about the product or your experience?")
    with st.chat_message("assistant"):
        with st.form("comments_form", clear_on_submit=False):
            comments = st.text_area(
                "Your comments (optional)",
                placeholder="Share anything else you'd like us to know...",
                height=120,
            )
            submitted = st.form_submit_button("Finish ▶")
            if submitted:
                say("user", comments or "(No additional comments)")
                st.session_state.answers["comments"] = (comments or "").strip()
                st.session_state.step = 11
                st.rerun()

# Step 11: Summarize + Save (env-only; no local files)
elif step == 11:
    a = st.session_state.answers
    a["timestamp"] = datetime.now().isoformat(timespec="seconds")

    # ✔️ Only compute once per submission
    if st.session_state.final_summary is None:
        with st.spinner("Generating a brief summary..."):
            st.session_state.final_summary = llm_summarize(a)
    summary = st.session_state.final_summary

    # Build display text (in-memory only)
    lines = []
    lines.append("---- Survey Record ----")
    lines.append(f"Timestamp: {a['timestamp']}")
    lines.append(f"Name: {a['name']}")
    lines.append(f"Email: {a['email']}")
    lines.append(f"Service: {a['service']}")
    lines.append(f"Product: {a['product']}")
    lines.append("Ratings (1-10):")
    rating_values = []
    for k, label in RATING_FIELDS:
        val = a['ratings'][k]
        lines.append(f"  - {label}: {val}")
        if val is not None:
            rating_values.append(int(val))
    avg = round(sum(rating_values) / len(rating_values), 2) if rating_values else 0.0
    lines.append(f"Average Rating: {avg}")
    lines.append(f"Comments: {a['comments'] or '(none)'}")
    lines.append("")
    lines.append("Summary:")
    lines.append(summary.strip())
    lines.append("-----------------------\n")

    save_text = "\n".join(lines)

    # Show the record to the user
    st.code(save_text, language="markdown")

    # Append to Google Sheet via environment-only writer
    try:
        append_survey_row_env(a, summary)   # <-- uses env: SPREADSHEET_ID, WORKSHEET_TITLE, GOOGLE_SERVICE_ACCOUNT_JSON/BASE64
        st.success("Saved to Google Sheet ✅")
    except Exception as e:
        st.error(f"Google Sheet append failed: {e}")

    # Offer TXT download (in-memory; no disk write)
    st.download_button(
        "⬇️ Download result.txt",
        data=save_text,
        file_name=f"result_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt",
        mime="text/plain",
        use_container_width=True,
    )

    if st.button("Start a new survey", type="primary"):
        reset_survey()
        st.rerun()
