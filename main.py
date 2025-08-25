# main.py (safe startup, no wrapped strings)
import os
import json
import time
import requests
from flask import Flask, request, jsonify

# Lazy import so we don't crash at import time if OpenAI isn't installed/ready
try:
    from openai import OpenAI
except Exception:
    OpenAI = None

app = Flask(__name__)

# --- Env vars (None if missing) ---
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

# ---- Google search tool ----
def google_search(query: str, num: int = 5, start: int = 1):
    if not GOOGLE_API_KEY or not GOOGLE_CX:
        raise RuntimeError("Missing GOOGLE_API_KEY or GOOGLE_CX env var.")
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

FUNCTIONS = {"google_search": google_search}

def run_assistant_once(user_message: str) -> str:
    if not ASSISTANT_ID:
        raise RuntimeError("Missing ASSISTANT_ID env var.")
    client = get_openai_client()

    # 1) create thread
    thread = client.beta.threads.create(messages=[{"role": "user", "content": user_message}])

    # 2) start run
    run = client.beta.threads.runs.create(
        thread_id=thread.id,
        assistant_id=ASSISTANT_ID
    )

    # 3) handle tool calls
    while True:
        run = client.beta.threads.runs.retrieve(thread_id=thread.id, run_id=run.id)

        if run.status == "requires_action":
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

            client.beta.threads.runs.submit_tool_outputs(
                thread_id=thread.id,
                run_id=run.id,
                tool_outputs=tool_outputs
            )

        elif run.status in ("completed", "failed", "cancelled", "expired"):
            break
        else:
            time.sleep(0.7)

    # 4) fetch final assistant text
    msgs = client.beta.threads.messages.list(thread_id=thread.id).data
    for m in msgs:
        if m.role == "assistant":
            for c in m.content:
                if c.type == "text":
                    return c.text.value
    return "No assistant message produced."

# ---- Flask routes ----
@app.get("/health")
def health():
    return {"ok": True, "env": env_status()}

@app.post("/ask")
def ask():
    data = request.get_json(force=True, silent=True) or {}
    q = data.get("q") or data.get("question") or ""
    if not q:
        return jsonify({"error": "Send JSON: {\"q\":\"your question\"}"}), 400
    try:
        answer = run_assistant_once(q)
        return jsonify({"answer": answer})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    app.run(host="0.0.0.0", port=port)
