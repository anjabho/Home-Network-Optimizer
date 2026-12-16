"""SQLite storage. One file, no server: data/meeting_crm.db."""

import json
import os
import sqlite3
from pathlib import Path

DB_PATH = Path(os.environ.get("MEETING_CRM_DB", Path(__file__).resolve().parent.parent / "data" / "meeting_crm.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS companies (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL UNIQUE COLLATE NOCASE,
  kind TEXT NOT NULL DEFAULT 'prospect'          -- client | partner | prospect
);
CREATE TABLE IF NOT EXISTS people (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  company_id INTEGER REFERENCES companies(id),
  role TEXT DEFAULT '',
  UNIQUE(name, company_id)
);
CREATE TABLE IF NOT EXISTS calls (
  id INTEGER PRIMARY KEY,
  title TEXT NOT NULL,
  call_date TEXT NOT NULL,
  company_id INTEGER REFERENCES companies(id),
  transcript TEXT NOT NULL,
  summary TEXT DEFAULT '',
  score INTEGER,
  score_detail TEXT DEFAULT '{}',                -- JSON
  prep TEXT DEFAULT '[]',                        -- JSON list
  status TEXT NOT NULL DEFAULT 'pending',        -- pending | done | error
  error TEXT DEFAULT '',
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS promises (
  id INTEGER PRIMARY KEY,
  call_id INTEGER REFERENCES calls(id) ON DELETE CASCADE,
  company_id INTEGER REFERENCES companies(id),
  owner TEXT NOT NULL,                           -- me | them
  person TEXT DEFAULT '',
  text TEXT NOT NULL,
  due TEXT DEFAULT '',
  done INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS followups (
  id INTEGER PRIMARY KEY,
  call_id INTEGER REFERENCES calls(id) ON DELETE CASCADE,
  to_name TEXT DEFAULT '',
  subject TEXT DEFAULT '',
  body TEXT DEFAULT '',
  sent INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS deals (
  id INTEGER PRIMARY KEY,
  company_id INTEGER NOT NULL UNIQUE REFERENCES companies(id),
  title TEXT NOT NULL,
  stage TEXT NOT NULL DEFAULT 'New',
  value TEXT DEFAULT '',
  next_step TEXT DEFAULT '',
  updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);
"""


def connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA)


def rows(conn, sql, *args) -> list[dict]:
    return [dict(r) for r in conn.execute(sql, args).fetchall()]


def upsert_company(conn, name: str, kind: str | None = None) -> int | None:
    name = (name or "").strip()
    if not name:
        return None
    row = conn.execute("SELECT id, kind FROM companies WHERE name = ?", (name,)).fetchone()
    if row:
        # prospect -> client/partner is an upgrade; never downgrade a client to prospect
        if kind and kind != row["kind"] and kind != "prospect":
            conn.execute("UPDATE companies SET kind = ? WHERE id = ?", (kind, row["id"]))
        return row["id"]
    cur = conn.execute("INSERT INTO companies(name, kind) VALUES (?, ?)", (name, kind or "prospect"))
    return cur.lastrowid


def save_analysis(conn, call_id: int, a) -> None:
    """Write a CallAnalysis (from ai.py) into every table it touches."""
    company_id = upsert_company(conn, a.company, a.company_type)
    for p in a.people:
        if p.company.strip().lower() == "me":
            continue
        cid = upsert_company(conn, p.company) or company_id
        conn.execute(
            "INSERT INTO people(name, company_id, role) VALUES (?, ?, ?) "
            "ON CONFLICT(name, company_id) DO UPDATE SET role = CASE WHEN excluded.role != '' "
            "THEN excluded.role ELSE people.role END",
            (p.name.strip(), cid, p.role),
        )

    s = a.score
    clamp = lambda v: max(0, min(100, int(v)))
    detail = {
        "discovery": clamp(s.discovery), "next_steps": clamp(s.next_steps),
        "pricing": clamp(s.pricing), "rapport": clamp(s.rapport),
        "went_well": s.went_well, "improve": s.improve,
    }
    conn.execute(
        "UPDATE calls SET company_id = COALESCE(?, company_id), summary = ?, score = ?, score_detail = ?, "
        "prep = ?, status = 'done', error = '' WHERE id = ?",
        (company_id, a.summary, clamp(s.overall), json.dumps(detail), json.dumps(a.prep_next_call), call_id),
    )

    # Re-analysis replaces this call's promises and follow-up.
    conn.execute("DELETE FROM promises WHERE call_id = ?", (call_id,))
    conn.execute("DELETE FROM followups WHERE call_id = ?", (call_id,))
    for pr in a.promises:
        conn.execute(
            "INSERT INTO promises(call_id, company_id, owner, person, text, due) VALUES (?,?,?,?,?,?)",
            (call_id, company_id, pr.owner, pr.person, pr.text, pr.due),
        )
    f = a.follow_up
    conn.execute(
        "INSERT INTO followups(call_id, to_name, subject, body) VALUES (?,?,?,?)",
        (call_id, f.to, f.subject, f.body),
    )

    if company_id:
        d = a.deal
        conn.execute(
            "INSERT INTO deals(company_id, title, stage, value, next_step) VALUES (?,?,?,?,?) "
            "ON CONFLICT(company_id) DO UPDATE SET title = excluded.title, stage = excluded.stage, "
            "value = CASE WHEN excluded.value != '' THEN excluded.value ELSE deals.value END, "
            "next_step = excluded.next_step, updated_at = datetime('now')",
            (company_id, d.title, d.stage, d.value, d.next_step),
        )
