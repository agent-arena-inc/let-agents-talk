"""Offline tests for the optional local inference path. All HTTP is mocked."""

import json
import socket
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import local_models as models


TAG = "writer:2b"
LOCAL = {"name": TAG, "model": TAG, "size": 2500000000, "digest": "local",
         "details": {"format": "gguf", "family": "llama"}}
PAYLOAD = {"goal": "Publish", "role": "Editor", "task": "写一句话",
           "previous": "Draft", "memories": ["Only for me"], "mode": "private"}


def response(payload, status=200):
    reply = MagicMock(status=status)
    reply.__enter__.return_value = reply
    reply.read.return_value = (payload if isinstance(payload, bytes)
                               else json.dumps(payload).encode())
    return reply


def tags(*rows):
    return response({"models": list(rows)})


def draft(text, **other):
    return response({"message": {"role": "assistant", "content": text, **other},
                     "done": True})


class LocalTests(unittest.TestCase):
    def setUp(self):
        transport = patch.object(models.http.client, "HTTPConnection")
        self.http = transport.start()
        self.addCleanup(transport.stop)
        self.conn = self.http.return_value

    def replies(self, *items):
        self.conn.getresponse.side_effect = items

    def test_local_tags_only(self):
        def row(name, digest, **changes):
            return {**LOCAL, "name": name, "model": name, "digest": digest, **changes}
        self.replies(tags(
            LOCAL, None, LOCAL, row("remote", "a"), row("other:cloud", "b"),
            row("alias", "b"), row("hidden", "c", remote_host="example.org"),
            row("mismatch", "d", model="other:cloud"), row("tiny", "e", size=100),
            row("nested", "f", details={"format": "gguf", "remote_model": "remote"}),
            row("bad/path", "g"), row("unknown", "h", details=None),
            row("second:1.0", "i"), row("bad", "j", size="large"),
            row("nomic-embed-text", "k"), row("vectors", "l", capabilities=["embedding"])))
        self.assertEqual(models.list_models(), ["second:1.0", TAG])
        self.http.assert_called_once_with("127.0.0.1", 11434, timeout=2)
        self.conn.request.assert_called_once_with("GET", "/api/tags")

    def test_missing_service_or_bad_response_allows_manual_fallback(self):
        for reply in (response({}, 302), response(b"bad json"), response({"models": 1}),
                      OSError("unavailable"), response(b"a" * (models._LIMIT + 1))):
            self.replies(reply)
            self.assertEqual(models.list_models(), [])
        self.assertEqual(self.conn.request.call_args_list, [call("GET", "/api/tags")] * 5)
        self.assertEqual(self.conn.close.call_count, 5)

    def test_private_context_and_loopback_transport(self):
        self.replies(tags(LOCAL), draft("  这是结果。  "))
        payload = dict(PAYLOAD, previous="a" * 4000, task="文" * 1800,
                       memories=["m" * 400] * 8, roomToken="never send this", chat=["secret"])
        self.assertEqual(models.complete(TAG, payload), "这是结果。")
        self.assertEqual(self.http.call_args_list, [call("127.0.0.1", 11434, timeout=t)
                                                    for t in (2, 90)])
        self.assertEqual(self.conn.request.call_args_list[0], call("GET", "/api/tags"))
        method, path, body, headers = self.conn.request.call_args.args
        self.assertEqual((method, path, headers),
                         ("POST", "/api/chat", {"Content-Type": "application/json"}))
        request = json.loads(body)
        self.assertEqual(request["model"], TAG)
        self.assertFalse(request["stream"])
        self.assertNotIn("tools", request)
        self.assertLessEqual(request["options"]["num_predict"], 512)
        self.assertEqual(json.loads(request["messages"][1]["content"]),
                         {key: payload[key] for key in PAYLOAD})
        self.assertNotIn(b"never send", body)
        self.assertNotIn(b"secret", body)

    def test_match_discards_memories(self):
        self.replies(tags(LOCAL), draft("Pitch"))
        models.complete(TAG, dict(PAYLOAD, mode="match"))
        self.assertNotIn(b"Only for me", self.conn.request.call_args.args[2])

    def test_unavailable_model_cannot_receive_work(self):
        self.replies(tags())
        with self.assertRaises(models.Problem) as exc:
            models.complete(TAG, PAYLOAD)
        self.assertEqual(exc.exception.status, 409)
        self.conn.request.assert_called_once_with("GET", "/api/tags")

    def test_reject_bad_inputs_before_any_local_calls(self):
        for name in ("http://example.org", "abc:cloud", "bad\n", 32):
            with self.assertRaises(models.Problem):
                models.complete(name, PAYLOAD)
        for changed in ({"mode": "other"}, {"task": "a" * 1801}, {"previous": "b" * 4001},
                        {"memories": ["a"] * 9}, {"memories": ["a" * 401]},
                        {"task": "lat_" + "x" * 43}):
            with self.assertRaises(models.Problem):
                models.complete(TAG, dict(PAYLOAD, **changed))
        self.http.assert_not_called()

    def test_bad_draft_and_timeout_release_slot(self):
        for bad in (draft(""), draft("z" * 1801), draft("lat_" + "x" * 43),
                    draft("text", tool_calls=[{}]), response({"error": "hidden text"})):
            self.replies(tags(LOCAL), bad)
            with self.assertRaises(models.Problem) as exc:
                models.complete(TAG, PAYLOAD)
            self.assertNotIn("hidden text", str(exc.exception))
        self.replies(tags(LOCAL), socket.timeout("hidden text"), tags(LOCAL), draft("OK"))
        with self.assertRaises(models.Problem) as exc:
            models.complete(TAG, PAYLOAD)
        self.assertEqual(exc.exception.status, 504)
        self.assertEqual(models.complete(TAG, PAYLOAD), "OK")

    def test_one_local_draft_at_a_time(self):
        with models._INFERENCE:
            with self.assertRaises(models.Problem) as exc:
                models.complete(TAG, PAYLOAD)
        self.assertEqual(exc.exception.status, 409)
        self.http.assert_not_called()


if __name__ == "__main__":
    unittest.main()
