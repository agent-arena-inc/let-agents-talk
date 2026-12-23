"""Run from the project root with python3 -B -m unittest discover -s tests."""
import http.client
import io
import json
import os
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import connector
from server import MAX_BODY, Rooms, make_server


TEMPLATE = dict(title="Demo", goal="Organize a launch", author="Example", source="",
                roleA="Writer", roleB="Editor", stepA="Draft", stepB="Review",
                deliverable="Outline", approval="both")


class RoomFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.http = make_server("127.0.0.1", 0, cls.tmp.name)
        cls.thread = threading.Thread(target=cls.http.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.thread.join()
        cls.http.server_close()
        cls.tmp.cleanup()

    def api(self, path, key="", body=None, expect=200, headers=None):
        conn = http.client.HTTPConnection(*self.http.server_address, timeout=5)
        fields = {"Authorization": "Bearer " + key}
        if body is not None:
            fields["Content-Type"] = "application/json"
            if not isinstance(body, bytes):
                body = json.dumps(body).encode()
        fields.update(headers or {})
        try:
            conn.request("POST" if body is not None else "GET", "/api/" + path, body, fields)
            reply = conn.getresponse()
            self.assertEqual(reply.getheader("Cache-Control"), "no-store")
            result = json.loads(reply.read())
            if expect is None:
                return reply.status
            self.assertEqual(reply.status, expect, result)
            if expect >= 400:
                self.assertIsInstance(result.get("error"), str)
            return result
        finally:
            conn.close()

    def create(self, approval="both"):
        payload = dict(template=dict(TEMPLATE, approval=approval, extra="private"),
                       name="Zoe", brief="Secret brief")
        result = self.api("rooms", body=payload)
        self.assertEqual(set(result), {"id", "token", "invite"})
        self.url = "rooms/" + result["id"]
        self.key = result["token"]
        self.invite = result["invite"]
        self.guest_body = dict(name="Leo", invite=self.invite)

    def setUp(self):
        self.create()


class RoomTest(RoomFixture):
    def test_server_enables_live_rooms_only_on_served_copy(self):
        marker = b'<meta name="room-server" content="1">'
        static = (Path(__file__).resolve().parents[1] / "index.html").read_bytes()
        self.assertNotIn(marker, static)
        for path in ("/", "/index.html"):
            conn = http.client.HTTPConnection(*self.http.server_address, timeout=5)
            try:
                conn.request("GET", path)
                response = conn.getresponse()
                self.assertEqual(response.status, 200)
                self.assertEqual(response.read(), static.replace(b"<head>", b"<head>" + marker, 1))
            finally:
                conn.close()

    def test_two_people_and_revocable_result(self):
        url, key = self.url, self.key
        self.assertEqual(self.api("health"), {"ok": True})
        self.api(url + "/invite?invite=" + self.invite, expect=403)
        self.assertEqual(self.api(url + "/invite", self.invite),
                         {"owner": "Zoe", "guest": False, "title": "Demo"})
        self.api(url, self.invite, expect=401)
        self.api(url + "/join", body=dict(name="Leo", invite="bad"), expect=403)
        guest = self.api(url + "/join", body=self.guest_body)["token"]
        self.api(url + "/join", body=self.guest_body, expect=409)
        self.assertTrue(self.api(url + "/invite", self.invite)["guest"])
        self.api(url + "/submit", key, dict(slot="b", text="early"), 409)
        self.api(url + "/approve", key, {}, 409)
        self.api(url + "/publish", key, dict(summary="early"), 409)
        for action in ("submit", "publish", "unpublish", "assign", "cancel"):
            self.api(url + "/" + action, guest, {}, 403)
        chat = self.api(url + "/chat", guest, dict(name="Zoe", text="Hello"))
        self.assertEqual(chat["messages"], [dict(name="Leo", text="Hello")])
        self.assertNotIn("invite", chat)
        self.assertNotIn(self.invite, str(chat))
        self.assertEqual(chat["me"], "guest")
        first = self.api(url + "/submit", key, dict(slot="a", text="Private proposal"))
        self.assertEqual(first["stage"], "b")
        self.api(url + "/submit", key, dict(slot="a", text="again"), 409)
        second = self.api(url + "/submit", key, dict(slot="b", text="Private revision"))
        self.assertEqual(second["stage"], "review")
        self.assertEqual(self.api(url + "/approve", guest, {})["approvals"], ["guest"])
        self.assertEqual(self.api(url + "/approve", guest, {})["stage"], "review")
        self.api(url + "/publish", key, dict(summary="early"), 409)
        self.assertEqual(self.api(url + "/approve", key, {})["stage"], "done")
        result = self.api(url + "/publish", key, dict(summary="Approved", messages=["private"]))
        public = "public/" + result["publicId"]
        self.assertEqual(self.api(public), dict(template=TEMPLATE, summary="Approved"))
        self.assertEqual(Rooms(self.tmp.name).api("GET", "/api/" + url, key, None), result)
        self.api(url + "/unpublish", key, {})
        self.api(public, expect=404)
        newer = self.api(url + "/publish", key, dict(summary="Updated"))
        self.assertNotEqual(result["publicId"], newer["publicId"])
        self.api(public, expect=404)

    def test_agent_isolation_and_handoff(self):
        self.create("owner")
        url, key = self.url, self.key
        self.api(url + "/chat", key, dict(text="Never visible to agents"))
        self.api(url + "/assign", key, dict(slot="b"), 409)
        old = self.api(url + "/assign", key, dict(slot="a"))["jobToken"]
        job = self.api(url + "/assign", key, dict(slot="a"))["jobToken"]
        self.api(url + "/jobs/a", old, expect=403)
        self.api(url + "/jobs/b", job, expect=403)
        self.api(url, job, expect=401)
        self.api(url + "/approve", job, {}, 401)
        self.api(url + "/jobs/a", key, expect=403)
        self.api(url + "/submit", key, dict(slot="a", text="override"), 409)
        self.assertNotIn("jobToken", self.api(url, key))
        self.assertEqual(self.api(url + "/jobs/a", job),
                         dict(slot="a", role="Writer", goal=TEMPLATE["goal"], task="Draft",
                              brief="Secret brief", previous="", deliverable="Outline"))
        self.api(url + "/jobs/a", job, dict(text=" "), 400)
        self.assertEqual(self.api(url + "/jobs/a", job, dict(text="A")), dict(ok=True))
        self.api(url + "/jobs/a", job, dict(text="Replay"), 403)
        next_job = self.api(url + "/assign", key, dict(slot="b"))["jobToken"]
        self.assertEqual(self.api(url + "/jobs/b", next_job)["previous"], "A")
        self.api(url + "/cancel", key, {})
        self.api(url + "/jobs/b", next_job, dict(text="Late"), 403)
        self.api(url + "/submit", key, dict(slot="b", text="B"))
        self.assertEqual(self.api(url + "/approve", key, {})["stage"], "done")
        late = self.api(url + "/join", body=self.guest_body)["token"]
        self.assertEqual(self.api(url, late)["stage"], "done")

    def test_claim_and_agent_replay_races(self):
        job = self.api(self.url + "/assign", self.key, dict(slot="a"))["jobToken"]
        with ThreadPoolExecutor(max_workers=4) as pool:
            claims = pool.map(lambda _: self.api(self.url + "/join", "", self.guest_body, None), range(4))
            self.assertEqual(sorted(claims), [200, 409, 409, 409])
            jobs = pool.map(lambda i: self.api(self.url + "/jobs/a", job, {"text": str(i)}, None), range(4))
            self.assertEqual(sorted(jobs), [200, 403, 403, 403])

    def test_demo_connector_both_steps_over_http(self):
        base = f"http://127.0.0.1:{self.http.server_port}/api/{self.url}/jobs/"
        self.api(self.url + "/chat", self.key, dict(text="Room chat stays private"))
        for slot in ("a", "b"):
            job = self.api(self.url + "/assign", self.key, dict(slot=slot))
            with patch.dict(os.environ, DOIT_JOB_TOKEN=job["jobToken"]), redirect_stdout(io.StringIO()):
                self.assertEqual(connector.main([base + slot, "--demo"]), 0)
            self.api(self.url + "/jobs/" + slot, job["jobToken"], expect=403)
        room = self.api(self.url, self.key)
        self.assertEqual(room["stage"], "review")
        self.assertIn("Secret brief", room["a"])
        self.assertIn("Secret brief", room["b"])
        self.assertIn("Writer", room["b"])
        self.assertIn("Editor", room["b"])
        self.assertNotIn("Room chat stays private", room["a"] + room["b"])

    def test_input_limits_and_boundaries(self):
        self.api("rooms", body={}, expect=400)
        self.api("rooms", body=b"{", expect=400)
        self.api("rooms", body=b"[" + b" " * MAX_BODY + b"]", expect=413)
        self.api("rooms", body={}, expect=415, headers={"Content-Type": "text/plain"})
        self.api("rooms", body={}, expect=403, headers={"Origin": "https://example.org"})
        self.api("health", expect=403, headers={"Host": "example.org"})
        self.api("../server.py", expect=404)
        self.api(self.url + "/chat", self.key, dict(text="a" * 4001), 400)
        self.api(self.url + "/chat", self.key, dict(text="\ud800"), 400)
        other_key = self.key
        self.create()
        self.api(self.url, other_key, expect=401)


if __name__ == "__main__":
    unittest.main()
