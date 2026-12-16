"""Meeting CRM API server. Run: uvicorn app.main:app (see README)."""

import json
from datetime import date
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import ai, db

STATIC = Path(__file__).resolve().parent.parent / "static"

app = FastAPI(title="Meeting CRM")
db.init()


# ---------- analysis worker ----------

def run_analysis(call_id: int) -> None:
    with db.connect() as conn:
        call = conn.execute(
            "SELECT c.*, co.name AS company FROM calls c LEFT JOIN companies co ON co.id = c.company_id WHERE c.id = ?",
            (call_id,),
        ).fetchone()
        if not call:
            return
        prev = conn.execute("SELECT stage FROM deals WHERE company_id = ?", (call["company_id"],)).fetchone()
        known = [r["name"] for r in conn.execute("SELECT name FROM people ORDER BY id DESC LIMIT 200")]
    try:
        analysis = ai.analyze_call(
            call["transcript"], call["title"], call["call_date"], call["company"] or "",
            prev["stage"] if prev else None, known,
        )
    except ai.AIError as e:
        with db.connect() as conn:
            conn.execute("UPDATE calls SET status = 'error', error = ? WHERE id = ?", (str(e), call_id))
        return
    except Exception as e:  # keep the worker from dying silently
        with db.connect() as conn:
            conn.execute("UPDATE calls SET status = 'error', error = ? WHERE id = ?", (f"Unexpected error: {e}", call_id))
        return
    with db.connect() as conn:
        db.save_analysis(conn, call_id, analysis)


# ---------- read ----------

@app.get("/api/state")
def state():
    with db.connect() as conn:
        calls = db.rows(conn, """
            SELECT c.id, c.title, c.call_date, c.summary, c.score, c.status, c.error, c.created_at,
                   co.name AS company, co.kind AS company_kind
            FROM calls c LEFT JOIN companies co ON co.id = c.company_id
            ORDER BY c.call_date DESC, c.id DESC""")
        companies = db.rows(conn, """
            SELECT co.*, (SELECT COUNT(*) FROM calls WHERE company_id = co.id) AS calls
            FROM companies co ORDER BY co.name""")
        people = db.rows(conn, """
            SELECT p.*, co.name AS company FROM people p LEFT JOIN companies co ON co.id = p.company_id
            ORDER BY p.name""")
        promises = db.rows(conn, """
            SELECT pr.*, co.name AS company, c.title AS call_title FROM promises pr
            LEFT JOIN companies co ON co.id = pr.company_id LEFT JOIN calls c ON c.id = pr.call_id
            ORDER BY pr.done, CASE WHEN pr.due = '' THEN 1 ELSE 0 END, pr.due""")
        followups = db.rows(conn, """
            SELECT f.*, c.title AS call_title, co.name AS company FROM followups f
            JOIN calls c ON c.id = f.call_id LEFT JOIN companies co ON co.id = c.company_id
            ORDER BY f.sent, f.id DESC""")
        deals = db.rows(conn, """
            SELECT d.*, co.name AS company FROM deals d JOIN companies co ON co.id = d.company_id
            ORDER BY d.updated_at DESC""")
    scored = [c["score"] for c in calls if c["score"] is not None]
    stats = {
        "calls": len(calls),
        "avg_score": round(sum(scored) / len(scored)) if scored else None,
        "people": len(people),
        "open_promises": sum(1 for p in promises if not p["done"]),
        "emails_drafted": len(followups),
        "emails_sent": sum(1 for f in followups if f["sent"]),
        "deals_open": sum(1 for d in deals if d["stage"] not in ("Won", "Lost")),
        "deals_won": sum(1 for d in deals if d["stage"] == "Won"),
    }
    return {"stats": stats, "calls": calls, "companies": companies, "people": people,
            "promises": promises, "followups": followups, "deals": deals}


@app.get("/api/calls/{call_id}")
def get_call(call_id: int):
    with db.connect() as conn:
        call = conn.execute(
            "SELECT c.*, co.name AS company FROM calls c LEFT JOIN companies co ON co.id = c.company_id WHERE c.id = ?",
            (call_id,),
        ).fetchone()
        if not call:
            raise HTTPException(404, "Call not found")
        call = dict(call)
        call["score_detail"] = json.loads(call["score_detail"] or "{}")
        call["prep"] = json.loads(call["prep"] or "[]")
        call["promises"] = db.rows(conn, "SELECT * FROM promises WHERE call_id = ? ORDER BY owner, id", call_id)
        call["followup"] = next(iter(db.rows(conn, "SELECT * FROM followups WHERE call_id = ?", call_id)), None)
        call["deal"] = next(iter(db.rows(conn, "SELECT * FROM deals WHERE company_id = ?", call["company_id"])), None)
    return call


# ---------- write ----------

class NewCall(BaseModel):
    title: str
    transcript: str
    call_date: str = ""
    company: str = ""


@app.post("/api/calls")
def create_call(body: NewCall, tasks: BackgroundTasks):
    if not body.transcript.strip():
        raise HTTPException(400, "Transcript is empty")
    with db.connect() as conn:
        company_id = db.upsert_company(conn, body.company)
        cur = conn.execute(
            "INSERT INTO calls(title, call_date, company_id, transcript) VALUES (?, ?, ?, ?)",
            (body.title.strip() or "Untitled call", body.call_date or date.today().isoformat(),
             company_id, body.transcript),
        )
        call_id = cur.lastrowid
    tasks.add_task(run_analysis, call_id)
    return {"id": call_id}


@app.post("/api/calls/{call_id}/analyze")
def reanalyze(call_id: int, tasks: BackgroundTasks):
    with db.connect() as conn:
        if not conn.execute("UPDATE calls SET status = 'pending', error = '' WHERE id = ?", (call_id,)).rowcount:
            raise HTTPException(404, "Call not found")
    tasks.add_task(run_analysis, call_id)
    return {"ok": True}


@app.delete("/api/calls/{call_id}")
def delete_call(call_id: int):
    with db.connect() as conn:
        conn.execute("DELETE FROM calls WHERE id = ?", (call_id,))
    return {"ok": True}


class PromisePatch(BaseModel):
    done: bool


@app.patch("/api/promises/{pid}")
def patch_promise(pid: int, body: PromisePatch):
    with db.connect() as conn:
        conn.execute("UPDATE promises SET done = ? WHERE id = ?", (int(body.done), pid))
    return {"ok": True}


class FollowupPatch(BaseModel):
    sent: bool | None = None
    subject: str | None = None
    body: str | None = None


@app.patch("/api/followups/{fid}")
def patch_followup(fid: int, body: FollowupPatch):
    with db.connect() as conn:
        for field in ("sent", "subject", "body"):
            val = getattr(body, field)
            if val is not None:
                conn.execute(f"UPDATE followups SET {field} = ? WHERE id = ?",
                             (int(val) if field == "sent" else val, fid))
    return {"ok": True}


STAGES = {"New", "Scoping", "Proposal", "Negotiation", "Won", "Lost"}


class DealPatch(BaseModel):
    stage: str


@app.patch("/api/deals/{did}")
def patch_deal(did: int, body: DealPatch):
    if body.stage not in STAGES:
        raise HTTPException(400, "Unknown stage")
    with db.connect() as conn:
        conn.execute("UPDATE deals SET stage = ?, updated_at = datetime('now') WHERE id = ?", (body.stage, did))
    return {"ok": True}


class Question(BaseModel):
    question: str


@app.post("/api/ask")
def ask(body: Question):
    snapshot = state()
    with db.connect() as conn:
        for c in snapshot["calls"]:
            row = conn.execute("SELECT prep, score_detail FROM calls WHERE id = ?", (c["id"],)).fetchone()
            c["prep_next_call"] = json.loads(row["prep"] or "[]")
            c["coaching"] = json.loads(row["score_detail"] or "{}").get("improve", [])
    snapshot.pop("followups", None)  # email bodies are long and rarely needed
    try:
        return {"answer": ai.ask(body.question, snapshot)}
    except ai.AIError as e:
        raise HTTPException(502, str(e))


@app.post("/api/demo")
def load_demo():
    from .seed import seed
    seed()
    return {"ok": True}


# ---------- frontend ----------

app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")
