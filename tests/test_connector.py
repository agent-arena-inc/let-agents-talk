"""Protocol tests. No servers, models, secrets or network required."""

import io
import json
import os
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import connector


TOKEN = "x" * 43
PATH = "/api/rooms/" + "y" * 22 + "/jobs/"
BASE = "http://127.0.0.1:8765" + PATH


def assignment(slot):
    return {"slot": slot, "role": "Writer", "goal": "Launch an app",
            "task": "Produce a tagline", "brief": "No buzzwords",
            "previous": "Use plain English." if slot == "b" else "",
            "deliverable": "A launch headline"}


def reply(payload, status=200):
    response = Mock(status=status)
    response.read.return_value = json.dumps(payload).encode()
    return response


class ConnectorTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"DOIT_JOB_TOKEN": TOKEN})
        env.start()
        self.addCleanup(env.stop)
        model_list = patch.object(connector.local_models, "list_models",
                                  return_value=["local", "llama3.2:3b"])
        model_list.start()
        self.addCleanup(model_list.stop)
        transport = patch.object(connector.http.client, "HTTPConnection")
        self.conn = transport.start()
        self.addCleanup(transport.stop)

    def invoke(self, args, *responses):
        self.conn.return_value.getresponse.side_effect = responses
        output = io.StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            status = connector.main(args)
        self.output = output.getvalue()
        self.assertNotIn(TOKEN, self.output)
        self.calls = self.conn.return_value.request.call_args_list
        return status

    def test_default_reads_then_submits_only_the_assigned_step(self):
        self.assertEqual(self.invoke([BASE + "a"], reply(assignment("a")), reply({"ok": True})), 0)
        self.assertIn("Demo mode", self.output)
        self.assertEqual(len(self.calls), 2)
        for call, method in zip(self.calls, ("GET", "POST")):
            self.assertEqual(call.args[:2], (method, PATH + "a"))
            self.assertEqual(call.args[3]["Authorization"], "Bearer " + TOKEN)
        data = json.loads(self.calls[1].args[2])
        self.assertEqual(set(data), {"text"})
        self.assertIn("No buzzwords", data["text"])
        self.assertIn("[Demo", data["text"])

    def test_second_template_uses_the_handoff(self):
        self.assertEqual(self.invoke([BASE + "b", "--demo"],
                                     reply(assignment("b")), reply({"ok": True})), 0)
        self.assertIn("Use plain English.", json.loads(self.calls[-1].args[2])["text"])

    def test_local_model_only_sees_the_brief_and_permitted_previous_draft(self):
        job = dict(assignment("b"), chat="unrelated messages", token=TOKEN)
        self.assertEqual(self.invoke([BASE + "b", "--model", "llama3.2:3b"],
                                     reply(job), reply({"message": {"content": "Launch day."}}),
                                     reply({"ok": True})), 0)
        self.assertEqual(len(self.calls), 3)
        self.assertEqual(self.conn.call_args_list[1].args, ("127.0.0.1", 11434))
        method, path, data, headers = self.calls[1].args
        self.assertEqual((method, path), ("POST", "/api/chat"))
        self.assertNotIn("Authorization", headers)
        self.assertNotIn(TOKEN.encode(), data)
        model_input = json.loads(data)
        self.assertFalse(model_input["stream"])
        self.assertEqual(json.loads(model_input["messages"][1]["content"]), assignment("b"))
        self.assertEqual(json.loads(self.calls[2].args[2]), {"text": "Launch day."})

    def test_first_slot_drops_unexpected_previous_content(self):
        job = dict(assignment("a"), previous="information outside this step")
        self.invoke([BASE + "a", "--model", "local"], reply(job), reply({"message": {}}))
        self.assertNotIn(job["previous"].encode(), self.calls[1].args[2])
        self.assertEqual(len(self.calls), 2)

    def test_manual_draft_and_hidden_prompt(self):
        del os.environ["DOIT_JOB_TOKEN"]
        with patch("getpass.getpass", return_value=TOKEN) as prompt, \
             patch("builtins.input", side_effect=["One", "Two", "."]):
            self.assertEqual(self.invoke([BASE + "a", "--manual"],
                                         reply(assignment("a")), reply({"ok": True})), 0)
        prompt.assert_called_once()
        self.assertEqual(json.loads(self.calls[-1].args[2]), {"text": "One\nTwo"})

    def test_invalid_endpoints_and_cloud_model_never_open_connection(self):
        for args in ([BASE.replace("127.0.0.1", "example.test") + "a"],
                     [BASE + "b?access=secret"], [BASE + "b#token"],
                     [BASE.replace(":8765", ":11434") + "a"], [BASE + "c"],
                     [BASE + "a", "--model", "example:cloud"]):
            self.assertEqual(self.invoke(args), 1)
        self.conn.assert_not_called()

    def test_unlisted_model_never_receives_the_draft(self):
        self.assertEqual(self.invoke([BASE + "a", "--model", "uninstalled"],
                                     reply(assignment("a"))), 1)
        self.assertEqual(len(self.calls), 1)

    def test_no_submit_on_redirect_or_wrong_slot(self):
        for response in (reply({"error": TOKEN}, 302), reply(assignment("b")), reply({})):
            self.conn.reset_mock()
            self.assertEqual(self.invoke([BASE + "a"], response), 1)
            self.assertEqual(len(self.calls), 1)

    def test_failed_submission_not_replayed(self):
        self.assertEqual(self.invoke([BASE + "a"], reply(assignment("a")),
                                     reply({"error": TOKEN}, 409)), 1)
        self.assertEqual(len(self.calls), 2)
        self.assertIn("Check the room", self.output)

    def test_model_cannot_return_actions_empty_drafts_or_job_credentials(self):
        for message in ({"content": " ", "tool_calls": ["send"]}, {"content": "  "},
                        {"content": "a" * 4001}, {"content": TOKEN},
                        {"content": "OK", "tool_calls": ["send"]}):
            self.conn.reset_mock()
            self.assertEqual(self.invoke([BASE + "a", "--model", "local"],
                                         reply(assignment("a")), reply({"message": message})), 1)
            self.assertEqual(len(self.calls), 2)


if __name__ == "__main__":
    unittest.main()
