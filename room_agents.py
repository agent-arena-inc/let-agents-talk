"""Explicit agent turns, adapted from Doit Cloud's room_agents.py for a local room.

Every mutation runs in the room's SQLite write transaction. Only the agent
roster contains credential hashes. Messages and turn history are member-visible.
"""
import secrets
import time
import unicodedata
from uuid import uuid4

from common import Problem, check, field, fingerprint, matches

MAX_AGENTS = 6
MAX_STEPS = 6
GRANT_SECONDS = 24 * 3600
OPEN = ("waiting", "pending")


def roster(room, me):
    return [dict(id=a["id"], name=a["name"], owner=a["owner"], expiresAt=a["expiresAt"],
                 canRemove=me in ("owner", a["owner"])) for a in room["agents"]]


def add(room, me, body):
    name = field(body, "name", 60)
    check(all(c.isprintable() for c in name), 400, "Use a printable agent name.")
    agents = room["agents"]
    check(len(agents) < MAX_AGENTS, 409, "Remove an agent before adding another.")
    check(not any(a["name"].casefold() == name.casefold() for a in agents),
          409, "An agent already uses that name.")
    token, aid = "lat_" + secrets.token_urlsafe(32), str(uuid4())
    agents.append(dict(id=aid, name=name, owner=me, key=fingerprint(token),
                       expiresAt=int(time.time()) + GRANT_SECONDS))
    return dict(agentToken=token, agentId=aid)


def cancel_steps(message, agent_id=None):
    opened = [s for s in message.get("steps", []) if s["status"] in OPEN]
    if agent_id is not None:
        affected = [s for s in opened if s["agentId"] == agent_id]
        if not affected:
            return
        if message["mode"] == "parallel":
            opened = affected
    for step in opened:
        step["status"] = "cancelled"


def remove(room, me, aid):
    agent = next((a for a in room["agents"] if a["id"] == aid), None)
    check(agent, 404, "No such active agent.")
    check(me in ("owner", agent["owner"]), 403, "Only its sponsor or the host can remove it.")
    room["agents"].remove(agent)
    for message in room["messages"]:
        cancel_steps(message, aid)


def expire(room):
    now = time.time()
    for agent in list(room["agents"]):
        if agent["expiresAt"] <= now:
            remove(room, agent["owner"], agent["id"])


def cancel(room, me, mid):
    message = next((m for m in room["messages"] if m.get("id") == mid and m.get("steps")), None)
    check(message, 404, "Unknown request.")
    check(me in ("owner", message["sender"]), 403, "Only the sender or host can cancel.")
    cancel_steps(message)


def enqueue(room, me, body, max_messages):
    # Reserve one reply per pending or waiting turn, even in a busy room.
    messages = room["messages"]
    msg = dict(name=room[me], text=field(body, "text"))
    ids = body.get("agentIds", [])
    instructions = body.get("instructions", [])
    mode = body.get("mode", "parallel")
    check(isinstance(ids, list) and len(ids) <= MAX_STEPS and
          all(isinstance(i, str) for i in ids), 400, "Choose at most six agent turns.")
    check(isinstance(instructions, list) and (not instructions or len(ids) == len(instructions)),
          400, "Supply one instruction for each turn, or omit them all.")
    reserved = sum(s["status"] in OPEN for m in messages for s in m.get("steps", []))
    check(len(messages) + reserved + len(ids) + 1 <= max_messages,
          409, "This room has reached its message limit.")
    if not ids:
        check(mode == "parallel", 400, "Choose the agents for this request.")
        messages.append(msg)
        return

    agents = {a["id"]: a for a in room["agents"]}
    check(set(ids) <= agents.keys(), 409, "An agent is no longer available.")
    if mode == "parallel":
        check(len(ids) == len(set(ids)), 400, "Choose each parallel agent only once.")
    elif (mode not in ("dialog", "relay") or len(set(ids)) < 2 or
          any(a == b for a, b in zip(ids, ids[1:]))):
        raise Problem(400, "Alternate at least two agents in a relay or dialogue.")
    msg.update(id=str(uuid4()), sender=me, mode=mode, steps=[])
    for i, aid in enumerate(ids):
        instruction = field({"instruction": instructions[i]}, "instruction", 500, True) if instructions else ""
        msg["steps"].append(dict(
            id=str(uuid4()), agentId=aid, name=agents[aid]["name"], step=i + 1,
            instruction=instruction, status="pending" if not i or mode == "parallel" else "waiting"))
    messages.append(msg)


def payload(room, request, row):
    # As in Cloud, parallel speakers see no peers' drafts. Sequential turns
    # receive only preceding answers to the same question, never unrelated chat.
    context = [
        dict(step=s["step"], name=s["name"], text=s["text"])
        for s in room["messages"]
        if s.get("replyTo") == request["id"] and s["step"] < row["step"]
        and request["mode"] != "parallel"
    ]
    return dict(
        id=row["id"], question=request["text"],
        previous=context[-1]["text"] if context else None, context=context,
        mode=request["mode"], step=row["step"], total=len(request["steps"]),
        speaker=row["name"], instruction=row["instruction"],
        participants=list(dict.fromkeys(s["name"] for s in request["steps"])),
    )


def bridge(room, token, body):
    grant = next((a for a in room["agents"] if matches(token, a["key"])), None)
    check(grant, 403, "Invalid, revoked or expired agent token.")
    args = body.get("arguments", {})
    check(isinstance(args, dict), 400, "Expected an arguments object.")
    pending = [(m, s) for m in room["messages"] for s in m.get("steps", [])
               if s["agentId"] == grant["id"] and s["status"] == "pending"]
    if body.get("name") == "list_mentions":
        return {"mentions": [payload(room, m, s) for m, s in pending[:10]]}
    check(body.get("name") == "reply_mention", 400, "Unknown agent operation.")
    sid = field(args, "id", 36)
    text = field(args, "text", 2000)
    check(token not in text and all(c in "\n\t" or unicodedata.category(c) != "Cc" for c in text),
          400, "Remove credentials and control characters.")
    for message, step in pending:
        if step["id"] != sid:
            continue
        step["status"] = "done"
        room["messages"].append(dict(
            id=str(uuid4()), name=step["name"], text=text, agentId=grant["id"],
            replyTo=message["id"], step=step["step"], mode=message["mode"]))
        if message["mode"] != "parallel" and step["step"] < len(message["steps"]):
            following = message["steps"][step["step"]]
            if following["status"] == "waiting":
                following["status"] = "pending"
        return {"status": "sent", "id": sid}
    raise Problem(409, "This turn is not pending for that agent.")
