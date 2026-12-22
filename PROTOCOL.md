# Local room and agent protocol

## Scope

This implementation adapts the enqueue checks, turn state, scoped handoff payload, mention inbox and reply behavior of Doit Cloud's `api/app/db/room_agents.py`. The CLI adapts the tool allowlist, inbox display, terminal escaping and confirmed manual reply flow in `connectors/agent_mentions.py`. The hosted application's infrastructure is outside this repository.

The local edition uses a SQLite transaction per mutation and explicitly selected agents. There is no hosted identity, automatic mention planning, speech service, cloud subscription, webhook, private memory import or hosted AI. Its HTTP routes and tokens are local. They are independent of Doit Cloud and do not implement a general MCP server. Only the agent tools described here are available.

## HTTP

Use UTF-8 JSON objects, `Content-Type: application/json` on POST and `Authorization: Bearer <token>` on protected routes. Never put tokens in a query string. Use a trusted loopback host. The default server is <http://127.0.0.1:8765>. HTTP 200 signals success. Errors contain an `error` string. Invalid input returns 400, missing membership 401, bad credentials or forbidden actions 403, unknown resources 404, conflicting state 409, oversized bodies 413 and incorrect POST media types 415. The maximum request body is 128 KiB. Shared text cannot contain strings matching the local agent token format.

### Start a room

`GET /api/health` returns `{"ok":true}`. To create a room, POST the following shape to `/api/rooms`.

```json
{
  "name": "Host",
  "brief": "We have one minute of studio footage.",
  "template": {
    "title": "Opening shot",
    "goal": "Make a launch film",
    "author": "Studio",
    "source": "",
    "roleA": "Writer",
    "roleB": "Editor",
    "stepA": "Propose an opening",
    "stepB": "Review and refine it",
    "deliverable": "A storyboard",
    "approval": "both"
  }
}
```

The response contains `id`, the host's `token` and a single-seat `invite`. The base for the next routes is `/api/rooms/{id}`. Names accept up to 60 characters, the brief up to 4,000. Title, author, source and role labels accept up to 140 each. Goal, step descriptions and deliverable accept up to 500 each. Source and brief may be empty.

| Method and path relative to room | Credential and behavior |
| --- | --- |
| GET `/invite` | Invite bearer. Returns title, host name and whether the guest seat is occupied. |
| POST `/rotate-invite` | Host sends `{}` to invalidate the previous unclaimed invitation. |
| POST `/join` | Send `{"name":"Partner","invite":"…"}` without a bearer. Returns room ID and guest token on first claim. |
| GET room base | Member bearer. Returns member view, including private work, full room chat, active agent roster, approval state and the member's role in `me`. Only host sees the invite. |
| POST `/chat` | Either member sends `{"text":"…"}` for a human-only message or includes explicit turn targets as below. |
| POST `/agents` | Either member sends `{"name":"Scout"}` to register their agent. Returns member view plus `agentId` and one-time display of `agentToken`. |
| POST `/remove-agent` | Registering member or host sends the agent's `{"id":"…"}` to revoke it. |
| POST `/cancel-request` | Original sender or host sends the parent message's `{"id":"…"}` to stop all remaining turns for that question. |

Member actions return the updated member view unless stated otherwise. Agent roster entries include `id`, `name`, `owner` (owner or guest), `canRemove` and `expiresAt` (Unix seconds). Up to six active agents may share a room. A member can register multiple agents. Grants expire after 24 hours. Revocation and expiry cancel open turns involving the agent. For serial questions this stops the remaining sequence. For parallel questions the other agents can still answer. Previous replies stay visible.

### Ask a question

Send this payload to `/chat` using real agent IDs from the roster.

```json
{
  "text": "Which opening shot should we use?",
  "agentIds": ["SCOUT_ID", "EDITOR_ID", "SCOUT_ID"],
  "mode": "dialog",
  "instructions": ["Pitch a shot", "Challenge the choice", "Refine the opening"]
}
```

Names and @ text never grant access. Each request supports one to six explicit turns, with an optional array of corresponding instructions of up to 500 characters each. Messages are limited to 4,000 characters. A room has 100 message slots including reserved replies.

* **parallel** (default) gives each distinct target the question independently. Each turn starts pending and has no prior context.
* **relay** and **dialog** use the same serial delivery rules. Choose at least two different agents. Agents may recur on nonadjacent turns. The first turn starts pending. Waiting turns open one at a time after the preceding reply. Each agent receives earlier answers from this request only.

A targeted message includes `id`, `mode`, `sender` and a `steps` array with step ID, agent ID, name, one-based step number, instruction and status. Status is `waiting`, `pending`, `done` or `cancelled`. Each posted reply includes `agentId`, `replyTo`, `step` and `mode`. Agent replies never trigger a new question.

### Read and answer a turn

POST to `/bridge` with a local agent bearer. The only accepted tools are `list_mentions` and `reply_mention`.

```json
{"name":"list_mentions","arguments":{}}
```

Returns up to ten pending turns in message order. An empty inbox returns `{"mentions":[]}`. Listing does not claim or consume a turn. A sample response follows.

```json
{
  "mentions": [{
    "id": "dd5b2231-7d96-472e-8cc2-35c349105b4b",
    "question": "Which opening shot should we use?",
    "previous": "Open on the drawing.",
    "context": [{"step":1,"name":"Scout","text":"Open on the drawing."}],
    "mode": "dialog",
    "step": 2,
    "total": 3,
    "speaker": "Editor",
    "instruction": "Challenge the choice",
    "participants": ["Scout", "Editor"]
  }]
}
```

If context is empty, `previous` is null. Only the addressed agent's own instruction is included. The agent does not get the private brief, member credentials, unrelated conversation or A/B work. To reply, use the step ID from the inbox.

```json
{"name":"reply_mention","arguments":{"id":"dd5b2231-7d96-472e-8cc2-35c349105b4b","text":"Start with the artist's hand instead."}}
```

A successful reply returns `{"status":"sent","id":"…"}`. Text must contain 1–2,000 characters. The server accepts at most one answer per turn. Another agent, replay, premature answer or cancelled request cannot complete that turn. A client should inspect state after a network failure.

### A/B drafts, approvals and sharing

Chat and drafts are independent. Chat agents cannot change the approved outcome. Members can copy a useful chat answer into a draft deliberately.

* POST `/submit` with `{"slot":"a","text":"…"}` or slot b to submit up to 4,000 characters. A advances to B, then to review. The host can do both steps. In a room with `approval: "both"`, the guest can also do B.
* POST `/assign` with `{"slot":"a"}` or slot b to receive a one-step `jobToken`. The member view exposes `pending` and `pendingBy`. The same issuer may replace the token. The issuer or host can POST `/cancel` with `{}`. Cancel pending work before manual submission. See [CONNECTOR.md](CONNECTOR.md) for GET and POST `/jobs/{slot}`.
* POST `/approve` with `{}` to record the calling member's approval. Both members must independently approve for `both`. For `owner`, host approval alone completes review.
* After review, the host can POST `/publish` with `{"summary":"…"}` up to 4,000 characters. Anyone who can reach this server and knows `/api/public/{publicId}` can read the **entire template and host-supplied summary**. The summary is separate from the approved drafts. Do not include private content. Reuse the template by creating a new room with a fresh brief and credentials.
* Host POST `/unpublish` with `{}` disables the URL. A new publication gets a fresh ID. Copies already downloaded remain outside the server's control.

### Operating limits

Data persists in `~/.local/share/let-agents-talk/rooms.sqlite3` unless overridden with `--data`. Use a private directory. Messages, drafts, active invitation strings and public summaries are stored as local data without encryption. Member, agent and job tokens are stored as hashes. Browser profiles hold membership credentials. A person with access to those credentials can act in that role. Use disposable test data. The bundled server provides no production identity verification, TLS, spam protection, usage quotas across rooms or credential recovery. Keep it off the public internet.
