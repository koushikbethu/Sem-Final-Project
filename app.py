"""Agentic FinOps Autopilot - demo-safe local control plane.

Run: python app.py
Open: http://localhost:8080
"""
from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).parent
DB_PATH = ROOT / "finops.db"


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    return db


def risk(resource: dict) -> int:
    score = {"production": 40, "unknown": 25, "staging": 15}.get(resource["environment"], 0)
    deps = resource["dependencies"]
    score += 20 if deps >= 3 else 10 if deps else 0
    score += 20 if resource["action"] == "snapshot_delete" else 0
    score += 15 if resource["restarted_recently"] else 0
    score += 10 if resource["periodic_traffic"] else 0
    score -= 10 if resource["idle_days"] >= 30 else 0
    return max(0, min(score, 100))


def decision(score: int) -> str:
    return "auto_execute" if score < 30 else "approval_required" if score < 60 else "advisory"


def init_db() -> None:
    with connect() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS resources (
          id TEXT PRIMARY KEY, name TEXT NOT NULL, type TEXT NOT NULL, region TEXT NOT NULL,
          environment TEXT NOT NULL, owner TEXT NOT NULL, monthly_cost REAL NOT NULL,
          cpu REAL NOT NULL, network_mb REAL NOT NULL, idle_days INTEGER NOT NULL,
          dependencies INTEGER NOT NULL, action TEXT NOT NULL, status TEXT NOT NULL,
          restarted_recently INTEGER NOT NULL DEFAULT 0, periodic_traffic INTEGER NOT NULL DEFAULT 0,
          risk INTEGER NOT NULL, decision TEXT NOT NULL, reason TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS audit_log (
          id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL, resource_id TEXT NOT NULL,
          event TEXT NOT NULL, actor TEXT NOT NULL, detail TEXT NOT NULL
        );
        """)
        if db.execute("SELECT COUNT(*) FROM resources").fetchone()[0]:
            return
        seeds = [
          ("i-0c1a9b2d", "payments-staging-api", "EC2", "ap-south-1", "staging", "platform@acme.io", 284, 1.8, 0.7, 21, 0, "stop", "running", 0, 0, "CPU 1.8% and network 0.7 MB/day for 21 days"),
          ("i-09f12aa3", "analytics-dev-worker", "EC2", "ap-south-1", "dev", "data@acme.io", 168, 2.2, 1.2, 34, 0, "stop", "running", 0, 0, "CPU 2.2% and network 1.2 MB/day for 34 days"),
          ("vol-0ea11b", "orphaned-build-cache", "EBS", "ap-south-1", "unknown", "unassigned", 76, 0, 0, 17, 0, "snapshot_delete", "unattached", 0, 0, "Unattached volume for 17 days"),
          ("eipalloc-06bc", "legacy-public-ip", "Elastic IP", "ap-south-1", "unknown", "network@acme.io", 3.6, 0, 0, 12, 0, "release", "unassociated", 0, 0, "Unassociated Elastic IP for 12 days"),
          ("db-dev-reporting", "reporting-dev", "RDS", "ap-south-1", "dev", "data@acme.io", 192, 1.1, 0, 16, 1, "stop", "available", 0, 0, "CPU 1.1% for 16 days and zero connections for 48h"),
          ("i-0prod8a4", "checkout-production", "EC2", "ap-south-1", "production", "payments@acme.io", 611, 3.9, 3.8, 19, 4, "stop", "running", 0, 1, "Low usage but production dependencies and periodic traffic"),
        ]
        for row in seeds:
            data = dict(zip(["id","name","type","region","environment","owner","monthly_cost","cpu","network_mb","idle_days","dependencies","action","status","restarted_recently","periodic_traffic","reason"], row))
            data["risk"] = risk(data); data["decision"] = decision(data["risk"]); data["updated_at"] = now()
            db.execute("""INSERT INTO resources VALUES (:id,:name,:type,:region,:environment,:owner,:monthly_cost,:cpu,:network_mb,:idle_days,:dependencies,:action,:status,:restarted_recently,:periodic_traffic,:risk,:decision,:reason,:updated_at)""", data)
            db.execute("INSERT INTO audit_log (created_at,resource_id,event,actor,detail) VALUES (?,?,?,?,?)", (now(), data["id"], "candidate_detected", "finops-agent", data["reason"]))


def rows(query: str, args=()):
    with connect() as db:
        return [dict(x) for x in db.execute(query, args).fetchall()]


def payload() -> dict:
    resources = rows("SELECT * FROM resources ORDER BY risk ASC, monthly_cost DESC")
    active = [x for x in resources if x["status"] not in ("stopped", "deleted", "released")]
    return {
      "resources": resources, "audit": rows("SELECT * FROM audit_log ORDER BY id DESC LIMIT 25"),
      "summary": {"monthly_savings": round(sum(x["monthly_cost"] for x in resources if x["status"] in ("stopped","deleted","released")),2),
        "opportunity": round(sum(x["monthly_cost"] for x in active),2),
        "pending": sum(x["decision"] == "approval_required" and x["status"] not in ("stopped","deleted","released") for x in resources),
        "protected": sum(x["decision"] == "advisory" for x in resources)}
    }


def log(db, resource_id: str, event: str, actor: str, detail: str):
    db.execute("INSERT INTO audit_log (created_at,resource_id,event,actor,detail) VALUES (?,?,?,?,?)", (now(), resource_id, event, actor, detail))


def completed_status(action: str) -> str:
    return "deleted" if action == "snapshot_delete" else "released" if action == "release" else "stopped"


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs): super().__init__(*args, directory=str(ROOT / "web"), **kwargs)
    def send_json(self, body, code=200):
        data = json.dumps(body).encode(); self.send_response(code); self.send_header("Content-Type","application/json"); self.send_header("Content-Length",str(len(data))); self.end_headers(); self.wfile.write(data)
    def do_GET(self):
        if urlparse(self.path).path == "/api/state": return self.send_json(payload())
        return super().do_GET()
    def do_POST(self):
        path = urlparse(self.path).path
        try: data = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or "{}")
        except json.JSONDecodeError: return self.send_json({"error":"Invalid JSON"}, 400)
        if path == "/api/scans/run":
            with connect() as db:
                for item in [dict(x) for x in db.execute("SELECT * FROM resources WHERE status NOT IN ('stopped','deleted','released')")]:
                    score = risk(item); dec = decision(score)
                    if dec == "auto_execute":
                        db.execute("UPDATE resources SET risk=?,decision=?,status=?,updated_at=? WHERE id=?", (score,dec,completed_status(item["action"]),now(),item["id"]))
                        log(db,item["id"],"auto_action_executed","finops-agent",f"{item['action']} executed after {score}/100 low-risk assessment")
                    else:
                        db.execute("UPDATE resources SET risk=?,decision=?,updated_at=? WHERE id=?", (score,dec,now(),item["id"]))
                        log(db,item["id"],"scan_completed","finops-agent",f"Risk score refreshed: {score}/100 ({dec})")
            return self.send_json(payload())
        resource_id = data.get("resource_id")
        if path in ("/api/approvals/approve", "/api/actions/restore") and not resource_id: return self.send_json({"error":"resource_id is required"},400)
        with connect() as db:
            item = db.execute("SELECT * FROM resources WHERE id=?", (resource_id,)).fetchone()
            if not item: return self.send_json({"error":"Resource not found"},404)
            item = dict(item)
            if path == "/api/approvals/approve":
                target = completed_status(item["action"])
                db.execute("UPDATE resources SET status=?,updated_at=? WHERE id=?",(target,now(),resource_id)); log(db,resource_id,"action_approved_and_executed","owner",f"{item['action']} completed in demo-safe mode")
            elif path == "/api/actions/restore":
                db.execute("UPDATE resources SET status='running',restarted_recently=1,updated_at=? WHERE id=?",(now(),resource_id)); log(db,resource_id,"resource_restored","operator","Restore requested; risk will be elevated on next scan")
            else: return self.send_json({"error":"Not found"},404)
        return self.send_json(payload())


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8099"))
    init_db(); print(f"Agentic FinOps Autopilot running at http://localhost:{port}")
    ThreadingHTTPServer(("127.0.0.1",port), Handler).serve_forever()
