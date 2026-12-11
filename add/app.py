"""
FastAPI wrapper for the circuit parameter-extraction agent.

Run (from the `add/` directory):
    pip install -r requirements.txt
    python app.py
    # or: uvicorn app:app --host 127.0.0.1 --port 5000 --reload

Docs UI: http://localhost:5000/docs

Chat history: every session's transcript is saved to
    output/sessions/<session_id>.json
and served back by GET /history/<session_id>, so the chat dialog can restore
the conversation after it is closed and reopened (or the server restarts).
"""

import json
import os
import re
import threading
import time
import uuid

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from agent import feedback, service

app = FastAPI(title="Circuit Agent API")

# Allow the CircuitJS page (any origin) to call this server during local
# development. Tighten allow_origins for anything beyond that.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

SESSIONS_DIR = service.OUTPUT_DIR / "sessions"
SESSIONS_DIR.mkdir(parents=True, exist_ok=True)

# Targets: each one is a separate "mode" with its own tools, system prompt, sessions and history. A service.py that
# predates targets only knows "circuitjs", and then behaves exactly as before. To add a mode, service.py must provide
#   TARGETS                              e.g. ("circuitjs", "spice")
#   new_conversation(target)             -> system prompt for that mode
#   run_turn(messages, target)           -> (reply, circuits) using only that mode's functions
#   tools_for(target)                    -> names of that mode's functions (shown by /health)
DEFAULT_TARGET = "circuitjs"
TARGETS = tuple(getattr(service, "TARGETS", (DEFAULT_TARGET,)))


def _target(name: str | None) -> str:
    name = (name or DEFAULT_TARGET).strip().lower()
    if name not in TARGETS:
        raise HTTPException(status_code=400, detail=f"Unknown target '{name}'. Available: {', '.join(TARGETS)}")
    return name


def _new_conversation(target: str) -> list[dict]:
    return service.new_conversation() if target == DEFAULT_TARGET and not hasattr(service, "TARGETS") \
        else service.new_conversation(target)


def _run_turn(messages: list[dict], target: str):
    return service.run_turn(messages) if target == DEFAULT_TARGET and not hasattr(service, "TARGETS") \
        else service.run_turn(messages, target)


def _tools(target: str) -> list[str]:
    if hasattr(service, "tools_for"):
        return list(service.tools_for(target))
    return list(service.available_functions)

# Session ids come from the client and end up in a file path, so only accept
# a safe character set (blocks "../" style tricks).
_SID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

# {(target, session_id): {"messages": [...model context...], "transcript": [...], "lock": Lock}}
# The target is part of the key, so two modes never share context even if a client reuses a session id.
_sessions: dict[tuple[str, str], dict] = {}
_sessions_guard = threading.Lock()


# ---------------------------------------------------------------------------
# Transcript persistence
# ---------------------------------------------------------------------------

def _session_file(sid: str, target: str = DEFAULT_TARGET):
    # circuitjs keeps its original location so existing saved chats still load; other targets get a folder each.
    if target == DEFAULT_TARGET:
        return SESSIONS_DIR / f"{sid}.json"
    folder = SESSIONS_DIR / target
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{sid}.json"


def _load_transcript(sid: str, target: str = DEFAULT_TARGET) -> list[dict]:
    try:
        data = json.loads(_session_file(sid, target).read_text(encoding="utf-8"))
        return list(data.get("messages", []))
    except (OSError, ValueError, AttributeError):
        return []


def _save_transcript(sid: str, transcript: list[dict], target: str = DEFAULT_TARGET) -> None:
    path = _session_file(sid, target)
    tmp = path.with_suffix(".tmp")
    payload = {
        "session_id": sid,
        "target": target,
        "updated": time.strftime("%Y-%m-%d %H:%M:%S"),
        "messages": transcript,
    }
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)  # atomic: never leaves a half-written file


def _get_session(session_id: str | None, target: str = DEFAULT_TARGET) -> tuple[str, dict]:
    if session_id and not _SID_RE.match(session_id):
        session_id = None

    with _sessions_guard:
        if session_id and (target, session_id) in _sessions:
            return session_id, _sessions[(target, session_id)]

        sid = session_id or uuid.uuid4().hex

        # Known id but not in memory (e.g. server restarted): rebuild the
        # model's context from the saved transcript.
        transcript = _load_transcript(sid, target)
        messages = _new_conversation(target)
        for m in transcript:
            if m.get("role") in ("user", "assistant") and m.get("text"):
                messages.append({"role": m["role"], "content": m["text"]})

        _sessions[(target, sid)] = {
            "messages": messages,
            "transcript": transcript,
            "lock": threading.Lock(),
        }
        return sid, _sessions[(target, sid)]


def _handle_turn(session_id: str | None, text: str, target: str = DEFAULT_TARGET) -> tuple[str, str, list[dict]]:
    """Run one user turn, record it in the transcript, return (sid, reply, circuits)."""
    sid, session = _get_session(session_id, target)

    with session["lock"]:  # one in-flight turn per session
        text = text.strip()
        mark = len(session["messages"])
        session["messages"].append({"role": "user", "content": text})
        try:
            reply, circuits = _run_turn(session["messages"], target)
        except Exception:
            del session["messages"][mark:]  # don't leave a dangling user turn
            raise

        reply = reply or "Done."
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        session["transcript"].append({"role": "user", "text": text, "time": now})
        entry = {"role": "assistant", "text": reply, "time": now}
        if circuits:
            entry["circuit"] = circuits[-1]["netlist"]  # latest circuit only
        session["transcript"].append(entry)

        try:
            _save_transcript(sid, session["transcript"], target)
        except OSError as e:
            print(f"Warning: could not save transcript for {sid}: {e}")

        if circuits:  # the newest generated circuit and its confirmed parameters are what "explain my changes" compares against
            feedback.record_baseline(service.OUTPUT_DIR, target, sid, circuits[-1])

    return sid, reply, circuits


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------

class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1)
    session_id: str | None = None
    target: str = DEFAULT_TARGET


class Circuit(BaseModel):
    circuit: str
    arguments: dict
    saved_to: str
    netlist: str


class ChatResponse(BaseModel):
    session_id: str
    target: str = DEFAULT_TARGET
    reply: str
    circuits: list[Circuit]


class ExplainRequest(BaseModel):
    session_id: str
    target: str = DEFAULT_TARGET
    netlist: str = Field(..., min_length=1, max_length=feedback.session.MAX_NETLIST_CHARS)   # the workspace circuit as text
    # SPICE canvas only: the canvas netlist captured when the circuit was drawn, and {canvas element id: part name} for
    # both netlists. They make part matching exact. Leave them out when the user edited the netlist text instead.
    refs: dict[str, str] | None = None
    baseline_netlist: str | None = Field(None, max_length=feedback.session.MAX_NETLIST_CHARS)
    baseline_refs: dict[str, str] | None = None


class DialogQuery(BaseModel):
    query: str = Field(..., min_length=1)
    session_id: str | None = None
    target: str = DEFAULT_TARGET


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

# Plain `def` (not async) on purpose: the Ollama client is blocking, so
# FastAPI runs these in its threadpool and the event loop stays free.
@app.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest):
    target = _target(req.target)
    try:
        sid, reply, circuits = _handle_turn(req.session_id, req.message, target)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Model call failed: {e}")
    return ChatResponse(session_id=sid, target=target, reply=reply, circuits=circuits)


# Compatibility endpoint for the CircuitJS1 AIChatbotDialog:
# {"query": ...} in, {"success", "response", "circuit_text"?, "error"?} out.
@app.post("/query")
@app.post("/simple-query")
def dialog_query(req: DialogQuery):
    try:
        target = _target(req.target)
    except HTTPException as e:
        return {"success": False, "error": e.detail, "session_id": req.session_id}
    try:
        sid, reply, circuits = _handle_turn(req.session_id, req.query, target)
    except Exception as e:
        return {"success": False, "error": str(e), "session_id": req.session_id}

    out = {"success": True, "response": reply, "session_id": sid, "target": target}
    if circuits:
        out["circuit_text"] = circuits[-1]["netlist"]
    return out


def _tool_functions(target: str) -> dict:
    """The functions of one mode, for their docstrings. Older service.py files only have available_functions."""
    return getattr(service, "_FUNCTIONS", {}).get(target) or getattr(service, "available_functions", {})


class WorkspaceBaseline(BaseModel):
    session_id: str
    target: str = DEFAULT_TARGET
    netlist: str = Field(..., min_length=1, max_length=feedback.session.MAX_NETLIST_CHARS)


@app.post("/workspace-baseline")
def workspace_baseline(req: WorkspaceBaseline):
    """The workspace dump taken right after the user imported the generated circuit (see feedback.session)."""
    target = _target(req.target)
    if not _SID_RE.match(req.session_id):
        raise HTTPException(status_code=404, detail="Unknown session")
    return {"saved": feedback.record_workspace_baseline(service.OUTPUT_DIR, target, req.session_id, req.netlist)}


@app.post("/explain-changes")
def explain_changes(req: ExplainRequest):
    """Compare the user's workspace circuit with the circuit generated in this session and explain the differences.
    Code does the comparison; the model only words it. The reply always says the requirement was not re-checked."""
    target = _target(req.target)
    if not _SID_RE.match(req.session_id):
        raise HTTPException(status_code=404, detail="Unknown session")
    result = feedback.explain(
        service.OUTPUT_DIR, target, req.session_id, req.netlist, _tool_functions(target), feedback.default_llm(service),
        refs=req.refs, baseline_netlist=req.baseline_netlist, baseline_refs=req.baseline_refs)
    return {"success": True, "session_id": req.session_id, "target": target, **result}


@app.get("/history/{session_id}")
def history(session_id: str, target: str = DEFAULT_TARGET):
    """Transcript for a session (empty list if unknown) so the dialog can restore it."""
    target = _target(target)
    if not _SID_RE.match(session_id):
        raise HTTPException(status_code=404, detail="Unknown session")
    with _sessions_guard:
        session = _sessions.get((target, session_id))
        messages = list(session["transcript"]) if session else _load_transcript(session_id, target)
    return {"session_id": session_id, "target": target, "messages": messages}


@app.post("/reset/{session_id}")
def reset(session_id: str, target: str = DEFAULT_TARGET):
    """Forget the conversation and delete its saved transcript."""
    target = _target(target)
    if not _SID_RE.match(session_id):
        raise HTTPException(status_code=404, detail="Unknown session")
    with _sessions_guard:
        session = _sessions.get((target, session_id))
    if session:
        with session["lock"]:
            session["messages"] = _new_conversation(target)
            session["transcript"] = []
    _session_file(session_id, target).unlink(missing_ok=True)
    feedback.clear_baseline(service.OUTPUT_DIR, target, session_id)
    return {"session_id": session_id, "target": target, "status": "reset"}


@app.delete("/sessions/{session_id}")
def delete_session(session_id: str, target: str = DEFAULT_TARGET):
    target = _target(target)
    if not _SID_RE.match(session_id):
        raise HTTPException(status_code=404, detail="Unknown session")
    with _sessions_guard:
        _sessions.pop((target, session_id), None)
    _session_file(session_id, target).unlink(missing_ok=True)
    feedback.clear_baseline(service.OUTPUT_DIR, target, session_id)
    return {"session_id": session_id, "target": target, "status": "deleted"}


@app.get("/health")
def health():
    return {"status": "ok", "model": service.MODEL, "targets": list(TARGETS),
            "tools": {t: _tools(t) for t in TARGETS}}


if __name__ == "__main__":
    # HOST/PORT/RELOAD come from the environment so the container can listen on 0.0.0.0 (defaults are unchanged).
    uvicorn.run("app:app", host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", "5000")),
                reload=os.environ.get("RELOAD", "1") != "0")