# main.py
# Minimal backend for Assistants API + Google Search on Render
# - Exposes POST /ask {"q":"your question"}
# - Creates an Assistants run, handles tool calls, returns the final answer.

import os
import json
import time
import requests
from flask import Flask, request, jsonify
from openai import OpenAI

# ====== ENV VARS ======
# Set these in Render: Dashboard → Your Service → Environment
OPENAI_API_KEY = os.environ["OPENAI_API_KEY"]
GOOGLE_API_KEY = os.environ["GOOGLE_API_KEY"]
GOOGLE_CX      = os.environ["GOOGLE_CX"]
ASSISTANT_ID   = os.environ["ASSISTANT_ID"]  # From the Assistants UI (top-right panel)

# ====== OPENAI CLIENT ======
client = OpenAI(api_key=OPENAI_API_KEY)

# ====== THE TOOL (actual Google call) ======
def google_search(query: str, num: int = 5, start: int = 1):
    """
    Calls Google Programmable Search JSON API and returns compact results.
    """
    url = "https://www.googleapis.com/customsearch/v1"
    params = {
        "key": GOOGLE_API_KEY.strip(),
        "cx": GOOGLE_CX.strip(),
        "q": query,
        "num": max(1, min(int(num), 10)),
        "start": max(1, int(start)),
    }
    r = requests.get(url, params=params, timeout=30)
    r.raise_for_status()
    data = r.json()

    items = []
    for it in data.get("items", []) or []:
        items.append({
            "title": it.get("title"),
            "url": it.get("link"),
            "snippet": it.get("snippet"),
            "displayLink": it.get("displayLink"),
        })

    return {
        "query": query,
        "results": items,
        "searchInformation": data.get("searchInformation", {})
    }

# Map tool name -> Python function
FUNCTIONS = {"google_search": google_search}

# ====== CORE: run one Assistant turn with tool-calling ======
def run_assistant_once(user_message: str) -> str:
    """
    Creates a thread + run, executes any required tools, returns the final assistant text.
    """
    # 1) Create a thread with the user's message
    thread = client.beta.threads.create(messages=[{"role": "user", "content": user_message}])

    # 2) Start a run
    run = client.beta.threads.runs.create(
        thread_id=thread.id,
        assistant_id=ASSISTANT_ID
    )

    # 3) Poll until the run completes or asks for tools
    while True:
        run = client.beta.threads.runs.retrieve(thread_id=thread.id, run_id=run.id)

        if run.status == "requires_action":
            # The assistant wants to call our function(s)
            tool_outputs = []
            for call in run.required_action.submit_tool_outputs.tool_calls:
                name = call.function.name
                args = json.loads(call.function.arguments or "{}")
                try:
                    result = FUNCTIONS[name](**args)
                    tool_outputs.append({
                        "tool_call_id": call.id,
                        "output": json.dumps(result)
                    })
                except Exception as e:
                    tool_outputs.append({
                        "tool_call_id": call.id,
                        "output": json.dumps({"error": str(e)})
                    })

            # Send tool results back
            client.beta.threads.runs.submit_tool_outputs(
                thread_id=thread.id,
                run_id=run.id,
                tool_outputs=tool_outputs
            )

        elif run.status in ("completed", "failed", "cancelled", "expired"):
            break
        else:
            time.sleep(0.7)

    # 4) Fetch the latest assistant message
    msgs = client.beta.threads.messages.list(thread_id=thread.id).data
    for m in msgs:
        if m.role == "assistant":
            # pull the first text block we find
            for c in m.content:
                if c.type == "text":
                    return c.text.value
    return "No assistant message produced."

# ====== FLASK APP (so Render keeps it running) ======
app = Flask(__name__)

@app.get("/health")
def health():
    return {"ok": True}

@app.post("/ask")
def ask():
    data = reque
