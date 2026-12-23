#!/usr/bin/env python3
"""Give two rule-based agents a pitch in a disposable local room. No model required."""
import argparse
import json
import re
import sqlite3
import sys
import tempfile
import threading

import mentions
import server
from common import Problem, field
from connector import JobError, request

PITCH = "Our platform makes it easy for you to switch AI assistants without repeating yourself."
OPENING = re.compile(
    r"^(?:(?:our|this) (?:platform|app|tool|product)|we) "
    r"(?:makes? it easy for you to|helps? you(?: to)?|allows? you to|enables? you to|lets? you) "
    r"(?=\w)", re.I)
SHORTER = {
    "in order to": "to", "utilize": "use", "utilizes": "uses",
    "with the help of": "with", "a large number of": "many",
    "at this point in time": "now", "in the event that": "if",
    "in just a few clicks": "in a few clicks",
}
INTENSIFIER = re.compile(
    r"\b(?:really (?:very )?|very )(?=(?:easy|simple|fast|quick|quickly|useful|helpful|"
    r"powerful|clear|smart|reliable|efficient|good|great)\b)", re.I)


def editor(job):
    """Suggest a shorter version without cutting the sentence off at the limit."""
    line = OPENING.sub("", job["question"])
    for phrase, replacement in SHORTER.items():
        line = re.sub(r"\b" + phrase + r"\b", replacement, line, flags=re.I)
    line = INTENSIFIER.sub("", line)
    return line[:1].upper() + line[1:]


def checker(job, limit):
    """Check exactly what the bridge delivers. Parallel peers see only the original."""
    line = job["previous"] if job["previous"] is not None else job["question"]
    words = len(line.split())
    cut = len(job["question"].split()) - words
    if words > limit:
        extra = words - limit
        return f"REVISE  {words}/{limit} words · Cut {extra} more word{'s' if extra != 1 else ''}."
    if job["previous"] is None:
        return f"PASS  {words}/{limit} words · Original fits."
    return f"PASS  {words}/{limit} words · {cut} word{'s' if cut != 1 else ''} cut."


def exchange(port, pitch, limit, mode):
    recipe = dict(title="Pitch clinic", goal="Shorten a launch pitch.", author="Let Agents Talk",
                  roleA="Editor", roleB="Checker", stepA="Cut filler.",
                  stepB=f"Check the draft against a limit of {limit} words.",
                  deliverable="A headline and its word count.", approval="owner")
    room = request(port, "/api/rooms", data=dict(name="You", template=recipe))
    path = "/api/rooms/" + room["id"]
    bridge = f"http://127.0.0.1:{port}{path}/bridge"
    agents = [request(port, path + "/agents", room["token"], {"name": name})
              for name in ("Editor", "Checker")]
    request(port, path + "/chat", room["token"], dict(
        text=pitch, mode=mode, agentIds=[a["agentId"] for a in agents],
        instructions=[recipe["stepA"], recipe["stepB"]]))

    def inbox(agent):
        return mentions.call(bridge, agent["agentToken"], "list_mentions", {})["mentions"]

    if bool(inbox(agents[1])) != (mode == "parallel"):
        raise JobError("Unexpected turn order.")
    turns = []
    for agent, respond in zip(agents, (editor, lambda job: checker(job, limit))):
        row, = inbox(agent)
        job = mentions.content(row)
        expected = turns[-1]["text"] if turns and mode == "relay" else None
        if job["mode"] != mode or job["previous"] != expected:
            raise JobError("Unexpected handoff context.")
        answer = respond(job)
        result = mentions.call(bridge, agent["agentToken"], "reply_mention",
                               {"id": row["id"], "text": answer})
        if result != {"id": row["id"], "status": "sent"}:
            raise JobError("The room did not confirm the reply.")
        # Allowlist the trace fields. Keep room IDs, tokens and invites out.
        turns.append(dict(step=job["step"], name=job["speaker"], previous=job["previous"],
                          text=answer))

    pending = sum(len(inbox(agent)) for agent in agents)
    messages = request(port, path, room["token"])["messages"]
    if pending or [m["text"] for m in messages[1:]] != [t["text"] for t in turns]:
        raise JobError("The room did not finish both turns.")
    return dict(mode=messages[0]["mode"], agents="rule-based", input=pitch,
                limit=limit, turns=turns, pending=pending)


def run(pitch, limit, mode="relay"):
    with tempfile.TemporaryDirectory() as directory, server.make_server(
            "127.0.0.1", 0, directory) as http:
        worker = threading.Thread(target=http.serve_forever, args=(0.02,), daemon=True)
        worker.start()
        try:
            return exchange(http.server_port, pitch, limit, mode)
        finally:
            http.shutdown()
            worker.join()


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("pitch", nargs="?", default=PITCH,
                     help="a quoted launch pitch, up to 1,000 characters (use sample data)")
    cli.add_argument("--words", type=int, default=8, help="limit in whitespace-separated words (default 8)")
    cli.add_argument("--parallel", action="store_true", help="let both agents see only the original pitch")
    cli.add_argument("--json", action="store_true", help="print the input and handoff trace as JSON")
    args = cli.parse_args(argv)
    if not 1 <= args.words <= 1000:
        cli.error("Choose a limit from 1 to 1000 words.")
    try:
        pitch = " ".join(field(vars(args), "pitch", 1000).split())
        if not pitch.isprintable():
            cli.error("Use printable text.")
        trace = run(pitch, args.words, "parallel" if args.parallel else "relay")
    except Problem as exc:
        cli.error(str(exc))
    except JobError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except (OSError, sqlite3.Error, ValueError, KeyError, IndexError, TypeError):
        print("Could not run the room. Check loopback and temporary storage.", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(trace, ensure_ascii=False, indent=2))
    else:
        label = "Live parallel run" if args.parallel else "Live local relay"
        print(f"Let Agents Talk  /  {label}  /  Rule-based agents\n")
        print("You       " + pitch)
        for turn in trace["turns"]:
            print(f"{turn['name']:<10}{turn['text']}")
        print(f"\n{len(trace['turns'])} replies · {trace['pending']} pending turns · Room deleted.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
