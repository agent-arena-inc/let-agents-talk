"""Local HTTP integration tests. Model discovery and generation are always mocked."""
import http.client
import secrets
from unittest.mock import patch

from test_server import RoomFixture, Rooms, TEMPLATE
import local_models


WORK = dict(sender="Writer", recipient="Editor", task="Refine the intro",
            previous="Start here.")
HOST = dict(offer="film", need="code", detail="Unpublished storyboard", model="writer:2b")
GUEST = dict(offer="code", need="film", detail="Private prototype", model="editor:3b")


class HandoffTests(RoomFixture):
    def setUp(self):
        super().setUp()
        self.desk = "desk_" + secrets.token_hex(32)
        self.guest = self.api(self.url + "/join", body=self.guest_body)["token"]
        self.fit = self.url + "/fit"
        listing = patch.object(local_models, "list_models", return_value=["writer:2b", "editor:3b"])
        self.models = listing.start()
        self.addCleanup(listing.stop)
        run = patch.object(local_models, "complete", return_value="One final draft")
        self.complete = run.start()
        self.addCleanup(run.stop)

    def test_lan_binding_disables_both_model_and_private_routes(self):
        address = self.http.server_address
        with patch.object(self.http, "server_address", ("0.0.0.0", address[1])):
            for endpoint in ("desk", "desk/models", self.fit):
                conn = http.client.HTTPConnection(*address, timeout=4)
                try:
                    conn.request("GET", "/api/" + endpoint, headers={
                        "Authorization": "Bearer " + self.desk})
                    self.assertEqual(conn.getresponse().status, 403)
                finally:
                    conn.close()
        self.models.assert_not_called()
        self.complete.assert_not_called()

    def test_authorization_boundaries(self):
        agent = self.api(self.url + "/agents", self.key, {"name": "Agent"})["agentToken"]
        for token in ("", self.invite, self.key, self.guest, agent, "desk_bad"):
            self.api("desk", token, expect=401)
            self.api("desk/models", token, expect=401)
            self.api("desk/memory", token, dict(version=0, text="x"), 401)
        self.models.assert_not_called()
        for token in ("", self.invite, self.desk, agent):
            self.api(self.fit, token, dict(HOST, revision=""), 401)
        self.api(self.url + "/chat", self.key, dict(text=self.desk), 400)
        self.assertEqual(self.api("desk/models", self.desk)["models"], ["writer:2b", "editor:3b"])
        self.complete.assert_not_called()

    def test_manual_private_lifecycle_and_persistence(self):
        desk = self.desk
        empty = dict(version=0, memories=[], work=[])
        self.assertEqual(self.api("desk", desk), empty)
        saved = self.api("desk/memory", desk, dict(version=0, text="Only on my desk"))
        mid = saved["memories"][0]["id"]
        self.assertEqual(saved["version"], 1)
        for stale in (0, 2, True, None):
            self.api("desk/memory", desk, dict(id=mid, version=stale, text="Stale"), 409)
        updated = self.api("desk/memory", desk, dict(version=1, id=mid, text="Private revision"))
        self.assertEqual(updated["memories"], [dict(id=mid, text="Private revision")])
        other = "desk_" + secrets.token_hex(32)
        self.assertEqual(self.api("desk", other), empty)
        self.api("desk/forget", other, dict(version=0, id=mid), 404)
        self.api("desk/save", other, dict(WORK, version=0, memoryIds=[mid], text="Copy"), 400)
        manual = self.api("desk/save", desk, dict(WORK, version=2, memoryIds=[mid], text="Personal work"))
        record = manual["work"][0]
        self.assertEqual(record["text"], "Personal work")
        self.assertEqual(record["memoryIds"], [mid])
        self.assertEqual(Rooms(self.tmp.name).api("GET", "/api/desk", desk, None), manual)
        self.assertEqual(self.api("desk", other), empty)
        for key in (self.key, self.guest):
            room = str(self.api(self.url, key))
            for private in (mid, desk, "Personal work", "Private revision"):
                self.assertNotIn(private, room)
        forgotten = self.api("desk/forget", desk, dict(version=3, id=mid))
        self.assertFalse(forgotten["memories"])
        self.assertEqual(forgotten["work"][0]["memoryIds"], [])
        self.api("desk/save", desk, dict(WORK, version=4, memoryIds=[mid], text="Stale"), 400)
        self.assertEqual(self.api("desk/drop", desk, dict(version=4, id=record["id"])),
                         dict(empty, version=5))
        self.complete.assert_not_called()

    def test_two_private_models_and_continuation_use_only_selected_memories(self):
        added = self.api("desk/memory", self.desk, dict(version=0, text="Selected context"))
        mid = added["memories"][0]["id"]
        self.api("desk/memory", self.desk, dict(version=1, text="Never share this"))
        request = dict(WORK, version=2, memoryIds=[mid], firstModel="writer:2b", model="editor:3b")
        for bad in ([mid, mid], ["missing"], [None], "string"):
            self.api("desk/run", self.desk, dict(request, memoryIds=bad), 400)
        self.complete.assert_not_called()
        self.complete.side_effect = ["Intermediate only", "Finished copy", "Next task"]
        result = self.api("desk/run", self.desk, request)
        self.assertEqual(len(result["work"]), 1)
        self.assertNotIn("Intermediate only", str(result))
        self.assertEqual(result["work"][0]["text"], "Finished copy")
        first, second = (c.args for c in self.complete.call_args_list)
        self.assertEqual((first[0], second[0]), ("writer:2b", "editor:3b"))
        self.assertEqual(first[1]["previous"], WORK["previous"])
        self.assertEqual(second[1]["previous"], "Intermediate only")
        for _, payload in (first, second):
            self.assertEqual(payload["mode"], "private")
            self.assertEqual(payload["memories"], ["Selected context"])
            self.assertNotIn("Never share this", str(payload))
            self.assertNotIn(self.desk, str(payload))
        next_task = dict(WORK, previous=result["work"][0]["text"], model="editor:3b", version=3)
        self.api("desk/run", self.desk, next_task)
        self.assertEqual(self.complete.call_args.args[1]["previous"], "Finished copy")
        self.assertEqual(self.complete.call_args.args[1]["memories"], [])

    def test_memory_changed_during_generation_stops_handoff(self):
        def edit_while_running(*args):
            self.api("desk/memory", self.desk, dict(version=0, text="Newer change"))
            return "Outdated draft"

        self.complete.side_effect = edit_while_running
        self.api("desk/run", self.desk, dict(WORK, version=0, firstModel="a", model="b"), 409)
        self.complete.assert_called_once()
        saved = self.api("desk", self.desk)
        self.assertEqual(saved["version"], 1)
        self.assertEqual(saved["work"], [])

    def test_matching_runs_once_after_both_submit_and_keeps_only_final_proposal(self):
        self.api("desk/memory", self.desk, dict(version=0, text="Desk secret"))
        host = self.api(self.fit, self.key, dict(HOST, revision=""))["fit"]
        rev = host["revision"]
        self.assertTrue(rev)
        self.assertFalse(host["ready"])
        self.assertIsNone(host["result"])
        waiting = self.api(self.url, self.guest)["fit"]
        self.assertTrue(waiting["ready"])
        self.assertIsNone(waiting["mine"])
        self.assertNotIn(HOST["detail"], str(waiting))
        self.api(self.fit, self.key, dict(HOST, revision=rev), 409)
        self.api(self.fit, self.guest, dict(GUEST, revision=""), 409)
        self.complete.assert_not_called()
        self.complete.side_effect = ["Intermediate idea", "Co-create a short demo"]
        both = self.api(self.fit, self.guest, dict(GUEST, revision=rev))
        self.assertEqual(both["messages"], [])
        self.assertEqual(both["fit"]["result"],
                         dict(offers=["owner", "guest"], text="Co-create a short demo", turns=2))
        self.assertNotIn("Intermediate idea", str(both))
        self.assertNotIn(HOST["detail"], str(both))
        other = self.api(self.url, self.key)["fit"]
        self.assertEqual(other["result"], both["fit"]["result"])
        self.assertNotIn(GUEST["detail"], str(other))
        first, second = (c.args for c in self.complete.call_args_list)
        self.assertEqual((first[0], second[0]), (HOST["model"], GUEST["model"]))
        self.assertEqual((first[1]["previous"], second[1]["previous"]), ("", "Intermediate idea"))
        for _, payload in (first, second):
            self.assertEqual(payload["mode"], "match")
            self.assertEqual(payload["memories"], [])
            for private in ("Desk secret", "Secret brief", self.key, self.guest):
                self.assertNotIn(private, str(payload))
        self.api(self.fit, self.guest, dict(GUEST, revision=rev), 409)
        self.assertEqual(self.complete.call_count, 2)
        job = self.api(self.url + "/assign", self.key, dict(slot="a"))["jobToken"]
        assignment = self.api(self.url + "/jobs/a", job)
        for private in (HOST["detail"], GUEST["detail"], "Co-create", "Desk secret"):
            self.assertNotIn(private, str(assignment))
        self.api(self.url + "/jobs/a", job, dict(text="One"))
        self.api(self.url + "/submit", self.guest, dict(slot="b", text="Two"))
        for key in (self.key, self.guest):
            self.api(self.url + "/approve", key, {})
        shared = self.api(self.url + "/publish", self.key, dict(summary="Approved"))
        self.assertEqual(self.api("public/" + shared["publicId"]),
                         dict(template=TEMPLATE, summary="Approved"))

    def test_manual_fit_no_overlap_and_reconsent(self):
        self.api(self.fit, self.key, dict(HOST, revision="", offer="invalid"), 400)
        self.api(self.fit, self.key, dict(HOST, revision="", model="remote:cloud"), 409)
        host = self.api(self.fit, self.key, dict(HOST, revision=""))["fit"]
        mismatch = dict(GUEST, need="events", offer="writing", revision=host["revision"])
        pair = self.api(self.fit, self.guest, mismatch)["fit"]
        self.assertEqual(pair["result"], dict(offers=[], text="", turns=0))
        reset = self.api(self.fit, self.key, dict(withdraw=True, revision=pair["revision"]))["fit"]
        self.assertIsNone(reset["mine"])
        self.assertIsNone(reset["result"])
        self.assertFalse(reset["ready"])
        self.assertIsNone(self.api(self.url, self.guest)["fit"]["mine"])
        self.api(self.fit, self.guest, mismatch, 409)
        new = self.api(self.fit, self.guest, dict(GUEST, model="", revision=reset["revision"]))["fit"]
        self.assertIsNone(new["result"])
        manual = dict(HOST, model="", need="design", revision=new["revision"])
        result = self.api(self.fit, self.key, manual)["fit"]["result"]
        self.assertEqual(result, dict(offers=["owner"], text="", turns=0))
        self.complete.assert_not_called()

    def test_withdrawal_during_inference_prevents_publishing_stale_result(self):
        host = self.api(self.fit, self.key, dict(HOST, revision=""))["fit"]

        def withdraw(*args):
            self.api(self.fit, self.key, dict(withdraw=True, revision=host["revision"]))
            return "Stale result"

        self.complete.side_effect = withdraw
        self.api(self.fit, self.guest, dict(GUEST, revision=host["revision"]), 409)
        self.complete.assert_called_once()
        fit = self.api(self.url, self.guest)["fit"]
        self.assertIsNone(fit["result"])
        self.assertFalse(fit["ready"])
        self.assertIsNone(fit["mine"])
