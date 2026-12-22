"""Private handoffs and mutual introductions. Never run inference under a DB lock."""
import json
import re
import secrets
import sqlite3
import threading
from contextlib import closing, contextmanager

import local_models
from common import check, field, fingerprint, matches


_ACTIVE = threading.Lock()


@contextmanager
def one_run():
    check(_ACTIVE.acquire(blocking=False), 409, "A handoff is running. Try again shortly.")
    try:
        yield
    finally:
        _ACTIVE.release()


def load_desk(db, key):
    row = db.execute("SELECT data FROM desks WHERE id=?", (key,)).fetchone()
    return json.loads(row[0]) if row else dict(version=0, memories=[], work=[])


def handoff(data, body):
    ids = body.get("memoryIds", [])
    memories = {m["id"]: m["text"] for m in data["memories"]}
    check(isinstance(ids, list) and len(ids) <= 8 and
          all(isinstance(i, str) and i in memories for i in ids) and len(set(ids)) == len(ids),
          400, "Select up to eight saved memories.")
    check(len(data["work"]) < 40, 409, "Delete an old handoff first.")
    item = dict(id=secrets.token_urlsafe(12), sender=field(body, "sender", 60),
                recipient=field(body, "recipient", 60), task=field(body, "task", 1800),
                previous=field(body, "previous", optional=True), memoryIds=ids)
    return item, [memories[i] for i in ids]


def desk(file, method, path, token, body):
    check(re.fullmatch(r"desk_[0-9a-f]{64}", token), 401, "Use your private browser key.")
    key = fingerprint(token)
    if method == "GET" and path == ["models"]:
        return {"models": local_models.list_models()}
    with closing(sqlite3.connect(file)) as db:
        data = load_desk(db, key)
        if method == "GET" and not path:
            return data
        check(method == "POST" and len(path) == 1, 404, "Unknown route.")
        version = body.get("version")
        check(type(version) is int and data["version"] == version, 409,
              "Your private workspace changed. Reload it first.")
        action = path[0]
        if action in ("memory", "forget", "drop"):
            rows = data["work" if action == "drop" else "memories"]
            mid = field(body, "id", 32, optional=action == "memory")
            found = next((m for m in rows if m["id"] == mid), None)
            if mid:
                check(found, 404, "Item not found.")
            if action == "memory":
                text = field(body, "text", 400)
                if found:
                    found["text"] = text
                else:
                    check(len(rows) < 32, 409, "Delete an old memory first.")
                    rows.insert(0, dict(id=secrets.token_urlsafe(12), text=text))
            else:
                rows.remove(found)
                if action == "forget":
                    for w in data["work"]:
                        w["memoryIds"] = [i for i in w["memoryIds"] if i != mid]
        elif action in ("save", "run"):
            item, selected = handoff(data, body)
            if action == "save":
                item.update(firstModel="", model="", text=field(body, "text"))
            else:
                model = field(body, "model", 127)
                first = field(body, "firstModel", 127, optional=True)
                context = dict(mode="private", goal=item["task"], task=item["task"],
                               previous=item["previous"], memories=selected)
                with one_run():
                    if first:
                        draft = local_models.complete(first, dict(
                            context, role=item["sender"],
                            task="Prepare a short working draft for " + item["recipient"]))
                        check(load_desk(db, key)["version"] == version, 409,
                              "The handoff changed. Run again.")
                        context["previous"] = draft
                    answer = local_models.complete(model, dict(context, role=item["recipient"]))
                item.update(firstModel=first, model=model, text=answer)
            data["work"].insert(0, item)
        else:
            check(False, 404, "Unknown route.")
        with db:
            db.execute("BEGIN IMMEDIATE")
            check(load_desk(db, key)["version"] == version, 409,
                  "Your private workspace changed. Reload it first.")
            data["version"] += 1
            db.execute("INSERT OR REPLACE INTO desks(id,data) VALUES(?,?)", (key, json.dumps(data)))
        return data


# Interests are never added to a recipe, agent inbox or job.
TOPICS = {"film", "design", "code", "research", "testing", "outreach", "writing", "events"}


def fit_view(room, me):
    pair = room.get("fit", {})
    other = "guest" if me == "owner" else "owner"
    return {"mine": pair.get(me), "ready": other in pair,
            "result": pair.get("result"), "revision": pair.get("revision", "")}


def proposal(room, pair, consent_current):
    a, b = pair["owner"], pair["guest"]
    # Require at least one explicit need/offer overlap even when AI is available.
    offers = [speaker for speaker, other in (("owner", "guest"), ("guest", "owner"))
              if pair[speaker]["offer"] == pair[other]["need"]]
    if not offers:
        return dict(offers=[], text="", turns=0)
    profiles = [{k: pair[p][k] for k in ("offer", "need", "detail")} for p in ("owner", "guest")]
    task = json.dumps(profiles, ensure_ascii=False)
    answer, turns = "", 0
    for i, profile in enumerate((a, b)):
        if profile["model"]:
            check(consent_current(), 409, "The introduction changed. Refresh first.")
            answer = local_models.complete(profile["model"], dict(
                mode="match", goal=room["template"]["goal"],
                role=("Host's assistant" if not i else "Guest's assistant"),
                task="Use the language of the room goal. Host then guest. Suggest one small joint action. "
                     "Refer to each person by role. The final answer is visible to both. " + task,
                previous=answer, memories=[]))
            turns += 1
    return dict(offers=offers, text=answer, turns=turns)


def match(file, room_id, token, body):
    def read():
        row = db.execute("SELECT data FROM rooms WHERE id=?", (room_id,)).fetchone()
        check(row, 404, "Room not found.")
        room = json.loads(row[0])
        who = next((p for p in ("owner", "guest") if matches(token, room[p + "Key"])), None)
        check(who, 401, "Use your member key.")
        return room, who

    with closing(sqlite3.connect(file)) as db:
        room, me = read()
        pair = room.get("fit", {})
        revision = pair.get("revision", "")
        check(body.get("revision") == revision, 409, "The introduction changed. Refresh first.")

        def consent_current():
            return read()[0].get("fit", {}).get("revision", "") == revision

        if body.get("withdraw") is True:
            check(me in pair, 409, "You have no active card.")
            # Invalidate both consents after a result; don't reuse a person's card.
            pair = {} if "result" in pair else {k: v for k, v in pair.items() if k != me}
        else:
            check(me not in pair, 409, "Withdraw your previous card first.")
            card = dict(need=field(body, "need", 20), offer=field(body, "offer", 20),
                        detail=field(body, "detail", 350, optional=True),
                        model=field(body, "model", 127, optional=True))
            check({card["need"], card["offer"]} <= TOPICS, 400, "Unknown interest.")
            if card["model"]:
                check(card["model"] in local_models.list_models(), 409,
                      "Choose an installed local model or match by category.")
            pair[me] = card
            if "owner" in pair and "guest" in pair:
                with one_run():
                    pair["result"] = proposal(room, pair, consent_current)
        with db:
            db.execute("BEGIN IMMEDIATE")
            current, me = read()
            check(current.get("fit", {}).get("revision", "") == revision, 409,
                  "The introduction changed. Refresh first.")
            pair["revision"] = secrets.token_urlsafe(12)
            current["fit"] = pair
            db.execute("UPDATE rooms SET data=? WHERE id=?", (json.dumps(current), room_id))
            return current, me
