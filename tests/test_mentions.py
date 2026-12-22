"""Integration tests with disposable local rooms and model doubles."""
import io
import json
import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from unittest.mock import patch

from test_server import RoomFixture
import mentions


class GroupTests(RoomFixture):
    def setUp(self):
        self.create()
        self.guest = self.api(self.url + "/join", body=self.guest_body)["token"]
        self.a, self.ta = self.add(self.key, "Research")
        self.b, self.tb = self.add(self.guest, "Review")

    def add(self, member, name):
        data = self.api(self.url + "/agents", member, {"name": name})
        return data["agentId"], data["agentToken"]

    def ask(self, mode, *ids, expect=200, **opts):
        body = dict(text="Which demo?", mode=mode, agentIds=list(ids), **opts)
        return self.api(self.url + "/chat", self.key, body, expect)

    def inbox(self, token, expect=200):
        return self.api(self.url + "/bridge", token, {"name": "list_mentions"}, expect).get("mentions")

    def reply(self, token, sid, text="Reply", expect=200):
        data = dict(name="reply_mention", arguments=dict(id=sid, text=text))
        return self.api(self.url + "/bridge", token, data, expect)

    def test_independent_people_and_relay(self):
        self.api(self.url + "/chat", self.guest, {"text": "Unrelated private words"})
        room = self.ask("relay", self.a, self.b, instructions=["Choose", "Refine"])
        self.assertEqual([a["owner"] for a in room["agents"]], ["owner", "guest"])
        guest = self.api(self.url, self.guest)
        self.assertEqual([a["canRemove"] for a in guest["agents"]], [False, True])
        for value in [self.ta, self.tb, "agentToken", "ownerKey", "jobKey"]:
            self.assertNotIn(value, str(room) + str(guest))
        request = room["messages"][-1]
        one, two = request["steps"]
        self.assertEqual(self.inbox(self.tb), [])
        self.assertEqual(self.inbox(self.ta), [dict(
            id=one["id"], question="Which demo?", previous=None, context=[], mode="relay",
            step=1, total=2, speaker="Research", instruction="Choose", participants=["Research", "Review"])])
        self.reply(self.tb, one["id"], expect=409)
        self.reply(self.tb, two["id"], expect=409)
        self.assertEqual(self.reply(self.ta, one["id"], "A storyboard"),
                         dict(status="sent", id=one["id"]))
        self.reply(self.ta, one["id"], expect=409)
        self.assertEqual(self.inbox(self.ta), [])
        second = self.inbox(self.tb)[0]
        self.assertEqual(second["context"], [dict(step=1, name="Research", text="A storyboard")])
        self.assertEqual(second["previous"], "A storyboard")
        self.assertEqual(second["instruction"], "Refine")
        self.assertNotIn("Secret brief", str(second))
        self.assertNotIn("Unrelated", str(second))
        self.reply(self.tb, two["id"], "Two shots")
        room = self.api(self.url, self.guest)
        self.assertEqual([s["status"] for s in room["messages"][1]["steps"]], ["done", "done"])
        self.assertEqual(room["messages"][-1]["replyTo"], request["id"])
        self.assertEqual(room["messages"][-1]["agentId"], self.b)
        self.assertEqual(room["stage"], "a")

    def test_permission_boundaries_and_revocation(self):
        self.api(self.url, self.ta, expect=401)
        self.inbox(self.key, 403)
        self.api(self.url + "/bridge", self.ta, {"name": "publish"}, 400)
        self.api(self.url + "/remove-agent", self.guest, {"id": self.a}, 403)
        msg = self.ask("dialog", self.a, self.b, self.a)["messages"][0]
        self.api(self.url + "/cancel-request", self.guest, {"id": msg["id"]}, 403)
        data = self.api(self.url + "/remove-agent", self.guest, {"id": self.b})
        self.assertEqual([s["status"] for s in data["messages"][0]["steps"]], ["cancelled"] * 3)
        self.inbox(self.tb, 403)
        self.assertEqual(self.inbox(self.ta), [])
        self.reply(self.ta, msg["steps"][0]["id"], expect=409)
        _, new = self.add(self.guest, "Review")
        self.assertEqual(self.inbox(new), [])
        self.inbox(self.tb, 403)
        self.create()
        self.inbox(new, 403)

    def test_expiry_does_not_reactivate_turns(self):
        self.ask("relay", self.a, self.b)
        with patch("room_agents.time.time", return_value=10**11):
            self.inbox(self.ta, 403)
            self.assertEqual(self.api(self.url, self.key)["agents"], [])
            self.add(self.key, "Research")
        self.inbox(self.ta, 403)
        self.assertEqual(self.api(self.url, self.key)["messages"][0]["steps"][0]["status"], "cancelled")

    def test_parallel_isolation_and_cancellation(self):
        self.ask("parallel", self.a, self.b)
        self.reply(self.ta, self.inbox(self.ta)[0]["id"], "A private guess")
        other = self.inbox(self.tb)[0]
        self.assertIsNone(other["previous"])
        self.assertEqual(other["context"], [])
        self.reply(self.tb, other["id"])
        mid = self.ask("parallel", self.a, self.b)["messages"][-1]["id"]
        self.api(self.url + "/remove-agent", self.key, {"id": self.b})
        self.assertEqual(len(self.inbox(self.ta)), 1)
        self.api(self.url + "/cancel-request", self.key, {"id": mid})
        self.assertEqual(self.inbox(self.ta), [])

    def test_bounded_inputs_and_concurrent_replies(self):
        self.ask("parallel", self.a, self.a, expect=400)
        self.ask("parallel", {}, expect=400)
        self.ask("dialog", self.a, self.a, self.b, expect=400)
        self.ask("dialog", *([self.a, self.b] * 4), expect=400)
        self.ask("relay", self.a, self.b, instructions=["only one"], expect=400)
        self.ask("relay", self.a, "unknown", expect=409)
        self.api(self.url + "/agents", self.guest, {"name": "RESEARCH"}, 409)
        for name in ("C", "D", "E", "F"):
            self.add(self.key, name)
        self.api(self.url + "/agents", self.key, {"name": "Extra"}, 409)
        for _ in range(11):
            self.ask("parallel", self.a)
        self.assertEqual(len(self.inbox(self.ta)), 10)
        sid = self.inbox(self.ta)[0]["id"]
        for text in ("", "x" * 2001, self.ta, "x\0"):
            self.reply(self.ta, sid, text, 400)
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = pool.map(lambda _: self.reply(self.ta, sid, expect=None), range(4))
            self.assertEqual(sorted(results), [200, 409, 409, 409])
        self.assertEqual(len(self.inbox(self.ta)), 10)

    def test_guest_can_own_second_job_only_in_shared_review(self):
        self.api(self.url + "/assign", self.guest, {"slot": "a"}, 403)
        self.api(self.url + "/submit", self.key, {"slot": "a", "text": "Draft"})
        job = self.api(self.url + "/assign", self.guest, {"slot": "b"})
        self.assertEqual(job["pendingBy"], "guest")
        self.api(self.url + "/assign", self.key, {"slot": "b"}, 409)
        self.api(self.url + "/cancel", self.key, {})
        self.api(self.url + "/jobs/b", job["jobToken"], expect=403)
        self.api(self.url + "/submit", self.guest, {"slot": "b", "text": "Edited"})
        self.create("owner")
        guest = self.api(self.url + "/join", body=self.guest_body)["token"]
        self.api(self.url + "/submit", self.key, {"slot": "a", "text": "Draft"})
        self.api(self.url + "/assign", guest, {"slot": "b"}, 403)

    def test_rotating_guest_link(self):
        self.create()
        invite = self.api(self.url + "/rotate-invite", self.key, {})["invite"]
        self.api(self.url + "/invite", self.invite, expect=403)
        self.api(self.url + "/join", body=self.guest_body, expect=403)
        self.api(self.url + "/join", body=dict(self.guest_body, invite=invite))
        self.api(self.url + "/rotate-invite", self.key, {}, 409)

    def test_cli_and_agent_handoff_over_http(self):
        url = f"http://127.0.0.1:{self.http.server_port}/api/{self.url}/bridge"
        self.ask("dialog", self.a, self.b, self.a)
        def run(token, *args):
            output = io.StringIO()
            with patch.dict(os.environ, LAT_AGENT_TOKEN=token), redirect_stdout(output):
                self.assertEqual(mentions.main([url, *args]), 0)
            self.assertNotIn(token, output.getvalue())
        run(self.ta)
        self.assertEqual(len(self.inbox(self.ta)), 1)
        run(self.ta, "--demo")
        with patch("mentions.local_chat", return_value="Text contribution") as generate:
            run(self.tb, "--model", "local")
            args = generate.call_args.args[2]
            self.assertIn("[Demo", args["previous"])
            self.assertNotIn(self.tb, json.dumps(args))
            self.assertNotIn("Secret brief", json.dumps(args))
        with patch("builtins.input", side_effect=["No draft", "cancel"]):
            run(self.ta, "--manual")
        self.assertEqual(len(self.inbox(self.ta)[0]["context"]), 2)
        with patch("builtins.input", side_effect=["Done", "SEND"]):
            run(self.ta, "--manual")
        self.assertEqual(self.inbox(self.ta), [])
        self.assertEqual(self.api(self.url, self.key)["messages"][-1]["text"], "Done")

    def test_cli_rejects_remote_hosts_and_wrong_tokens(self):
        url = f"http://127.0.0.1:8765/api/{self.url}/bridge"
        with patch("mentions.request") as request:
            for bad in (url + "?q=x", url + "#secret", url.replace("127.0.0.1", "example.org"),
                        url.replace("8765", "11434")):
                with self.assertRaises(mentions.JobError):
                    mentions.call(bad, self.ta, "list_mentions", {})
            with self.assertRaises(mentions.JobError):
                mentions.call(url, self.key, "list_mentions", {})
            request.assert_not_called()

    def test_shared_summary_excludes_chat_and_grants(self):
        self.ask("relay", self.a, self.b)
        self.reply(self.ta, self.inbox(self.ta)[0]["id"], "Private feedback")
        self.reply(self.tb, self.inbox(self.tb)[0]["id"], "Private review")
        self.api(self.url + "/submit", self.key, {"slot": "a", "text": "Private draft"})
        self.api(self.url + "/submit", self.guest, {"slot": "b", "text": "Private conclusion"})
        self.api(self.url + "/approve", self.key, {})
        self.api(self.url + "/approve", self.guest, {})
        self.api(self.url + "/publish", self.key, {"summary": self.tb}, 400)
        room = self.api(self.url + "/publish", self.key, {"summary": "A shared idea"})
        public = self.api("public/" + room["publicId"])
        self.assertEqual(public, {"template": room["template"], "summary": "A shared idea"})

    def test_pending_turns_reserve_space(self):
        with patch("server.MAX_MESSAGES", 3):
            self.ask("relay", self.a, self.b)
            self.api(self.url + "/chat", self.guest, {"text": "Must wait"}, 409)
            self.reply(self.ta, self.inbox(self.ta)[0]["id"])
            self.reply(self.tb, self.inbox(self.tb)[0]["id"])
            self.assertEqual(len(self.api(self.url, self.guest)["messages"]), 3)

    def test_model_input_drops_unrelated_fields_and_forbidden_context(self):
        self.ask("parallel", self.a)
        row = self.inbox(self.ta)[0]
        row.update(secret=self.ta, previous="Hidden", context=[{"text": "Hidden"}])
        data = mentions.content(row)
        self.assertNotIn("secret", data)
        self.assertEqual(data["context"], [])
        self.assertIsNone(data["previous"])
        self.api(self.url + "/chat", self.key, {"text": "My key is " + self.ta}, 400)
