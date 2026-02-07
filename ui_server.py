#!/usr/bin/env python3
"""
Minimal web UI for the I Can Help Feasibility Engine.

FastAPI server:
  GET /  → HTML page (statement textbox, verbose checkbox, submit, output panel)
  POST /analyze → JSON { statement, verbose } → returns can_help, ring_id, plan, reasons

Run:
  pip install fastapi uvicorn
  uvicorn ui_server:app --host 127.0.0.1 --port 8000
Then open http://localhost:8000
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

# Project root and .env
_root = Path(__file__).resolve().parent
_env_file = _root / ".env"
if _env_file.exists():
    try:
        from dotenv import load_dotenv
        load_dotenv(_env_file)
    except ImportError:
        pass
    if not os.environ.get("OPENAI_API_KEY"):
        for line in _env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, _, val = line.partition("=")
                if key.strip() == "OPENAI_API_KEY" and val.strip():
                    os.environ["OPENAI_API_KEY"] = val.strip()
                    break

if str(_root) not in sys.path:
    sys.path.insert(0, str(_root))

from typing import Any

from fastapi import FastAPI, Body
from fastapi.responses import HTMLResponse, JSONResponse

from can_help import create_engine, evaluate_statement

# Load rings once at startup
_rings, _evaluate = create_engine()

app = FastAPI(title="I Can Help Feasibility Engine", version="1.0")


# Phase 5-style UI: single green box with raw JSON. Restored after Phase 6 broke rendering.
# What broke: Phase 6 added 3-panel explanation UI and .then()/esc() logic; click sometimes
# did nothing (handler timing or JS error). Fix: revert to simple fetch + pre with JSON.
HTML_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>I Can Help</title>
  <style>
    * { box-sizing: border-box; }
    body { font-family: system-ui, sans-serif; max-width: 720px; margin: 2rem auto; padding: 0 1rem; }
    h1 { font-size: 1.5rem; margin-bottom: 1rem; }
    label { display: block; margin-top: 0.75rem; font-weight: 500; }
    textarea { width: 100%; min-height: 80px; padding: 0.5rem; margin-top: 0.25rem; }
    button { margin-top: 1rem; padding: 0.5rem 1rem; background: #2563eb; color: white; border: none; border-radius: 6px; cursor: pointer; }
    button:hover { background: #1d4ed8; }
    .output { margin-top: 1.5rem; padding: 1rem; border: 1px solid #e5e7eb; border-radius: 8px; background: #f9fafb; white-space: pre-wrap; font-size: 0.9rem; display: none; }
    .output.success { border-color: #22c55e; background: #f0fdf4; }
    .output.failure { border-color: #ef4444; background: #fef2f2; }
  </style>
</head>
<body>
  <h1>I Can Help — Feasibility Engine</h1>
  <form id="form">
    <label for="statement">Meeting statement (question or claim)</label>
    <textarea id="statement" name="statement" placeholder="e.g. average age of students in three credit courses"></textarea>
    <label><input type="checkbox" id="verbose" name="verbose"> Verbose / debug</label>
    <button type="submit">Analyze</button>
  </form>
  <div id="output" class="output"></div>
  <script>
    document.getElementById("form").addEventListener("submit", function(e) {
      e.preventDefault();
      var statement = document.getElementById("statement").value.trim();
      var verbose = document.getElementById("verbose").checked;
      var outEl = document.getElementById("output");
      outEl.style.display = "block";
      outEl.textContent = "Analyzing...";
      outEl.className = "output";
      fetch("/analyze", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ statement: statement, verbose: verbose })
      }).then(function(res) {
        return res.json().then(function(data) {
          outEl.textContent = JSON.stringify(data, null, 2);
          outEl.className = "output " + (data && data.can_help ? "success" : "failure");
        });
      }).catch(function(err) {
        outEl.textContent = "Error: " + err.message;
        outEl.className = "output failure";
      });
    });
  </script>
</body>
</html>
"""


@app.get("/", response_class=HTMLResponse)
def index() -> HTMLResponse:
    """Render the main page with statement textbox, verbose checkbox, submit, output panel."""
    return HTMLResponse(HTML_PAGE)


@app.post("/analyze")
def analyze(body: dict[str, Any] = Body(default={"statement": "", "verbose": False})) -> JSONResponse:
    """Accept JSON { statement, verbose }, run can_help pipeline, return JSON."""
    statement = (body.get("statement") or "").strip()
    verbose = bool(body.get("verbose"))
    print("[analyze] POST /analyze received, statement=%r" % (statement[:50] + "..." if len(statement) > 50 else statement))
    if not statement:
        print("[analyze] returning 400 Missing statement")
        return JSONResponse(
            {"can_help": False, "reasons": ["Missing statement"], "plan": None, "intent": None},
            status_code=400,
        )
    try:
        result = evaluate_statement(statement, _rings, top_k=3, verbose=verbose)
    except Exception as e:
        print("[analyze] evaluate_statement failed: %s" % e)
        raise
    out = {
        "can_help": result["can_help"],
        "ring_id": result.get("ring_id"),
        "intent": result.get("intent"),
        "plan": result.get("plan"),
        "reasons": result.get("reasons", []),
    }
    if verbose and result.get("detailed_reasons"):
        out["detailed_reasons"] = result["detailed_reasons"]
    if result.get("explanation"):
        out["explanation"] = result["explanation"]
    print("[analyze] returning can_help=%s ring_id=%s" % (result["can_help"], result.get("ring_id")))
    return JSONResponse(out)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)
