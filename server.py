#!/usr/bin/env python3
"""Let Agents Talk, a local two-person room. Python 3.9+, standard library only."""
import argparse
import json
import secrets
import sqlite3
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import room_agents
import handoffs
from common import Problem, check, field, fingerprint, matches

INDEX = Path(__file__).with_name("index.html")
MAX_BODY = 128 * 1024
MAX_MESSAGES = 100
TEMPLATE_LIMITS = {
    "title": 140, "goal": 500, "author": 140, "source": 140,
    "roleA": 140, "roleB": 140, "stepA": 500, "stepB": 500,
    "deliverable": 500, "approval": 5,
}


def template(obj):
    check(isinstance(obj, dict), 400, "A template is required.")
    clean = {key: field(obj, key, limit, key == "source")
             for key, limit in TEMPLATE_LIMITS.items()}
    check(clean["approval"] in ("both", "owner"), 400, "Invalid approval setting.")
    return clean


def new_room(body):
    key = secrets.token_urlsafe(32)
    room = dict(id=secrets.token_urlsafe(16), template=template(body.get("template")),
                brief=field(body, "brief", optional=True), owner=field(body, "name", 60),
                guest="", stage="a", a="", b="", approvals=[], messages=[],
                agents=[], invite=secrets.token_urlsafe(32), pending="", pendingBy="", publicId=None,
                ownerKey=fingerprint(key), guestKey=None, jobKey=None, summary="")
    return room, dict(id=room["id"], token=key, invite=room["invite"])


def member_view(r, me):
    keys = ("id", "template", "brief", "owner", "guest", "stage", "a", "b",
            "approvals", "messages", "pending", "pendingBy")
    data = {k: r[k] for k in keys}
    data.update(me=me, fit=handoffs.fit_view(r, me), agents=room_agents.roster(r, me), published=bool(r["publicId"]))
    if me == "owner":
        data["invite"] = r["invite"]
    if r["publicId"]:
        data["publicId"] = r["publicId"]
    return data


def submit(r, slot, body):
    check(slot in ("a", "b") and slot == r["stage"], 409, "That step is not active.")
    r[slot] = field(body, "text")
    r["stage"] = "b" if slot == "a" else "review"
    r["pending"], r["pendingBy"], r["jobKey"] = "", "", None


def handle_room(r, method, path, token, body):
    room_agents.expire(r)
    if method == "POST" and path == ["bridge"]:
        return room_agents.bridge(r, token, body)
    # Invite, agent and member credentials have disjoint privileges.
    if method == "GET" and path == ["invite"]:
        check(matches(token, fingerprint(r["invite"])), 403, "Invalid invitation.")
        return dict(title=r["template"]["title"], owner=r["owner"], guest=bool(r["guest"]))
    if method == "POST" and path == ["join"]:
        check(matches(field(body, "invite", 128), fingerprint(r["invite"])), 403,
              "Invalid invitation.")
        check(not r["guest"], 409, "The guest seat has already been taken.")
        key = secrets.token_urlsafe(32)
        r["guest"], r["guestKey"] = field(body, "name", 60), fingerprint(key)
        return dict(id=r["id"], token=key)
    if len(path) == 2 and path[0] == "jobs":
        slot = path[1]
        check(matches(token, r["jobKey"]) and slot == r["pending"] == r["stage"],
              403, "This job key is invalid or no longer active.")
        if method == "GET":
            t = r["template"]
            return dict(slot=slot, role=t["role" + slot.upper()], goal=t["goal"],
                        task=t["step" + slot.upper()], brief=r["brief"],
                        previous=r["a"] if slot == "b" else "", deliverable=t["deliverable"])
        submit(r, slot, body)
        return {"ok": True}

    me = next((who for who in ("owner", "guest") if matches(token, r[who + "Key"])), None)
    check(me, 401, "Open this room with a valid member key.")
    if method == "GET" and not path:
        return member_view(r, me)
    check(method == "POST" and len(path) == 1, 404, "Unknown route.")
    action = path[0]
    can_work = (r["template"]["approval"] == "both" and r["stage"] == "b"
                and body.get("slot") == "b" and action in ("assign", "submit"))
    can_cancel = action == "cancel" and r["pendingBy"] == me
    shared = ("chat", "approve", "agents", "remove-agent", "cancel-request")
    check(me == "owner" or action in shared or can_work or can_cancel, 403,
          "Only the owner can do that.")
    if action == "chat":
        room_agents.enqueue(r, me, body, MAX_MESSAGES)
    elif action == "agents":
        grant = room_agents.add(r, me, body)
        return dict(member_view(r, me), **grant)
    elif action == "remove-agent":
        room_agents.remove(r, me, field(body, "id", 36))
    elif action == "cancel-request":
        room_agents.cancel(r, me, field(body, "id", 36))
    elif action == "rotate-invite":
        check(not r["guest"], 409, "This seat is already occupied.")
        r["invite"] = secrets.token_urlsafe(32)
    elif action == "submit":
        check(not r["pending"], 409, "Cancel the assigned job first.")
        submit(r, body.get("slot"), body)
    elif action == "assign":
        slot = body.get("slot")
        check(slot in ("a", "b") and slot == r["stage"], 409, "That step is not active.")
        key = secrets.token_urlsafe(32)
        check(not r["pending"] or r["pendingBy"] == me, 409,
              "Ask the person who assigned the job to cancel it, or ask the host.")
        r["pending"], r["pendingBy"], r["jobKey"] = slot, me, fingerprint(key)
        return dict(member_view(r, me), jobToken=key)
    elif action == "cancel":
        r["pending"], r["pendingBy"], r["jobKey"] = "", "", None
    elif action == "approve":
        check(r["stage"] == "review", 409, "Both steps must be ready for review.")
        required = ("owner", "guest") if r["template"]["approval"] == "both" else ("owner",)
        check(me in required, 403, "Only the owner approves this room.")
        if me not in r["approvals"]:
            r["approvals"].append(me)
        if all(role in r["approvals"] for role in required):
            r["stage"] = "done"
    elif action == "publish":
        check(r["stage"] == "done", 409, "Finish review before publishing.")
        r["summary"] = field(body, "summary")
        r["publicId"] = r["publicId"] or secrets.token_urlsafe(16)
    elif action == "unpublish":
        r["publicId"], r["summary"] = None, ""
    else:
        raise Problem(404, "Unknown route.")
    return member_view(r, me)


class Rooms:
    def __init__(self, directory):
        directory = Path(directory).expanduser()
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.file = directory / "rooms.sqlite3"
        with closing(sqlite3.connect(self.file)) as db:
            db.execute("CREATE TABLE IF NOT EXISTS desks (id TEXT PRIMARY KEY, data TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS rooms "
                       "(id TEXT PRIMARY KEY, public_id TEXT UNIQUE, data TEXT NOT NULL)")

    def api(self, method, path, token, body):
        if path == "/api/health" and method == "GET":
            return {"ok": True}
        parts = path.split("/")
        check(parts[:2] == ["", "api"] and len(parts) >= 3, 404, "Unknown route.")
        if parts[2] == "desk":
            return handoffs.desk(self.file, method, parts[3:], token, body)
        if method == "POST" and len(parts) == 5 and parts[2] == "rooms" and parts[4] == "fit":
            return member_view(*handoffs.match(self.file, parts[3], token, body))
        with closing(sqlite3.connect(self.file)) as db, db:
            if method == "POST":
                # Lock before reading, so even concurrent claims/answers are single-use.
                db.execute("BEGIN IMMEDIATE")
            if parts[2] == "public" and len(parts) == 4 and method == "GET":
                row = db.execute("SELECT data FROM rooms WHERE public_id=?", (parts[3],)).fetchone()
                check(row, 404, "This result is private or unavailable.")
                r = json.loads(row[0])
                return dict(template=r["template"], summary=r["summary"])
            check(parts[2] == "rooms", 404, "Unknown route.")
            if len(parts) == 3 and method == "POST":
                r, result = new_room(body)
                db.execute("INSERT INTO rooms(id,data) VALUES(?,?)", (r["id"], json.dumps(r)))
                return result
            check(len(parts) >= 4, 404, "Unknown route.")
            row = db.execute("SELECT data FROM rooms WHERE id=?", (parts[3],)).fetchone()
            check(row, 404, "Room not found.")
            room = json.loads(row[0])
            result = handle_room(room, method, parts[4:], token, body)
            if method == "POST":
                db.execute("UPDATE rooms SET public_id=?, data=? WHERE id=?",
                           (room["publicId"], json.dumps(room), room["id"]))
            return result


class Handler(BaseHTTPRequestHandler):
    timeout = 10

    def log_message(self, *args):
        # Never put links, bearer credentials or request bodies in access logs.
        pass

    def respond(self, status, payload, content_type="application/json; charset=utf-8"):
        if not isinstance(payload, bytes):
            payload = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(payload)

    def request_body(self):
        check(self.headers.get_content_type() == "application/json", 415, "Use application/json.")
        check("Transfer-Encoding" not in self.headers and
              len(self.headers.get_all("Content-Length", [])) == 1, 400, "Invalid request length.")
        value = self.headers["Content-Length"]
        check(value.isascii() and value.isdigit() and len(value) < 10, 400, "Invalid length.")
        length = int(value)
        check(length <= MAX_BODY, 413, "Request too large.")
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, RecursionError):
            raise Problem(400, "Invalid JSON.")
        check(isinstance(body, dict), 400, "Expected a JSON object.")
        return body

    def handle_api(self):
        try:
            host = self.headers.get("Host", "").lower()
            if self.server.server_address[0].startswith("127."):
                check(host.split(":")[0] in ("localhost", self.server.server_address[0]),
                      403, "Local access only.")
            origin = self.headers.get("Origin")
            check(origin is None or origin.lower() in ("http://" + host, "https://" + host),
                  403, "Use this server's origin.")
            path = self.path.split("?", 1)[0]
            if self.command == "GET" and path in ("/", "/index.html"):
                page = INDEX.read_bytes()
                # The same file also works without a backend on any static host.
                page = page.replace(b"<head>", b'<head><meta name="room-server" content="1">', 1)
                if not self.server.server_address[0].startswith("127."):
                    page = page.replace(b"<head>", b'<head><meta name="lan-mode" content="1">', 1)
                return self.respond(200, page, "text/html; charset=utf-8")
            if path.startswith("/api/desk") or path.endswith("/fit"):
                check(self.client_address[0].startswith("127.") and
                      self.server.server_address[0].startswith("127."),
                      403, "Use a local-only server for private handoffs and matching.")
            body = self.request_body() if self.command == "POST" else None
            auth = self.headers.get("Authorization", "")
            token = auth[7:] if auth.lower().startswith("bearer ") else ""
            self.respond(200, self.server.rooms.api(self.command, path, token, body))
        except Problem as exc:
            self.respond(exc.status, {"error": str(exc)})
        except (sqlite3.Error, OSError):
            self.respond(503, {"error": "Local room storage or page unavailable."})

    do_GET = do_POST = handle_api


def make_server(host, port, data):
    server = ThreadingHTTPServer((host, port), Handler)
    server.rooms = Rooms(data)
    return server


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--host", default="127.0.0.1", help="Loopback recommended. HTTP only.")
    cli.add_argument("--port", type=int, default=8765)
    cli.add_argument("--data", default="~/.local/share/let-agents-talk", help="Private storage directory")
    args = cli.parse_args()
    with make_server(args.host, args.port, args.data) as http:
        if not http.server_address[0].startswith("127."):
            print("LAN mode. No TLS or account verification. Use a trusted test network only.")
        print("Let Agents Talk at http://%s:%s/" % http.server_address, flush=True)
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass
