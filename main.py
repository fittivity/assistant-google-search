# main.py (safe startup)
import os
import json
import time
import requests
from flask import Flask, request, jsonify

# --- Lazy import OpenAI to avoid crashing if key missing at import time ---
try:
    from openai import OpenAI
except Exception:
    OpenAI = None  # we'll check later

app = Flask(__name__)

# Read env vars safely (None if missing)
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY")
GOOGLE_CX      = os.getenv("GOOGLE_CX")
ASSISTANT_ID   = os.getenv("ASSISTANT_ID")

def env_status():
    return {
        "OPENAI_API_KEY": bool(OPENAI_API_KEY),
        "GOOGLE_API_KEY": bool(GOOGLE_API_KEY),
        "GOOGLE_CX": bool(GOOGLE_CX),
        "ASSISTANT_ID": bool(ASSISTANT_ID),
    }

def get_openai_client():
    if not OPENAI_API_KEY:
        raise RuntimeError("Missing OPENAI_API_KEY env var.")
    if OpenAI is None:
        raise RuntimeError("OpenAI SDK not available.")
    return OpenAI(api_key=OPENAI_API_KEY)

# ---- the actual google call ----
def google_search(query: str, num: int = 5, start: int = 1):
    if not GOOGLE_API_KEY or not GOOGLE_CX:
        raise RuntimeError("Missing GOOGLE_API_KEY or G
