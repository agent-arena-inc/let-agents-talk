"""End-to-end checks for the no-model pitch demo."""
import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import demo


class DemoTests(unittest.TestCase):
    def trace(self, *args):
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(demo.main(["--json", *args]), 0)
        result = json.loads(output.getvalue())
        self.assertEqual(set(result), {"input", "limit", "mode", "agents", "turns", "pending"})
        self.assertEqual(result["agents"], "rule-based")
        self.assertEqual(result["pending"], 0)
        self.assertEqual([turn["name"] for turn in result["turns"]], ["Editor", "Checker"])
        for turn in result["turns"]:
            self.assertEqual(set(turn), {"step", "name", "previous", "text"})
        return result

    def test_same_pitch_different_context_over_the_live_bridge(self):
        relay = self.trace()
        parallel = self.trace("--parallel")
        draft, checked = relay["turns"]
        independent = parallel["turns"][1]
        self.assertEqual(relay["mode"], "relay")
        self.assertEqual(parallel["mode"], "parallel")
        self.assertEqual(draft, parallel["turns"][0])
        self.assertIsNone(draft["previous"])
        self.assertEqual(draft["text"], "Switch AI assistants without repeating yourself.")
        self.assertEqual(checked["previous"], draft["text"])
        self.assertEqual(checked["text"], "PASS  6/8 words · 8 words cut.")
        self.assertIsNone(independent["previous"])
        self.assertEqual(independent["text"], "REVISE  14/8 words · Cut 6 more words.")

    def test_custom_pitch_and_over_budget_feedback(self):
        result = self.trace("Our tool helps you turn meeting notes into tasks.", "--words", "4")
        self.assertEqual(result["turns"][1]["previous"], "Turn meeting notes into tasks.")
        self.assertEqual(result["turns"][1]["text"], "REVISE  5/4 words · Cut 1 more word.")
        parallel = self.trace("--parallel", "A clear plan.", "--words", "3")
        self.assertEqual(parallel["turns"][1]["text"], "PASS  3/3 words · Original fits.")

    def test_editing_keeps_compound_words_and_negations(self):
        cases = [
            ("Our app lets you utilize a really simple timer.", "Use a simple timer."),
            ("In order to begin, tap Start.", "To begin, tap Start."),
            ("We help you ship in just a few clicks.", "Ship in a few clicks."),
            ("Every artist can try it.", "Every artist can try it."),
            ("We do not utilize paid models.", "We do not use paid models."),
        ]
        for pitch, expected in cases:
            self.assertEqual(demo.editor({"question": pitch}), expected)

    def test_reject_bad_input_without_echoing_it_or_opening_a_room(self):
        with patch("demo.server.make_server") as bind:
            for args in [["   "], ["x" * 1001], ["lat_" + "a" * 43], ["desk_" + "b" * 64],
                         ["bad\x1b[31m"], ["--words", "0"]]:
                with self.subTest(args=args), redirect_stderr(io.StringIO()) as err:
                    with self.assertRaises(SystemExit) as exc:
                        demo.main(args)
                    self.assertEqual(exc.exception.code, 2)
                    if len(args) == 1 and args[0].strip():
                        self.assertNotIn(args[0], err.getvalue())
            bind.assert_not_called()

    def test_disposes_database_even_if_the_bridge_fails(self):
        with patch("demo.server.make_server", wraps=demo.server.make_server) as bind:
            with redirect_stdout(io.StringIO()) as output:
                self.assertEqual(demo.main([]), 0)
            self.assertIn("2 replies · 0 pending turns · Room deleted.", output.getvalue())
            self.assertNotIn("lat_", output.getvalue())
            self.assertFalse(Path(bind.call_args.args[2]).exists())
            with patch("demo.mentions.call", side_effect=demo.JobError("No bridge.")):
                with redirect_stderr(io.StringIO()) as err:
                    self.assertEqual(demo.main([]), 1)
                self.assertIn("No bridge.", err.getvalue())
            self.assertEqual(bind.call_args.args[:2], ("127.0.0.1", 0))
            self.assertFalse(Path(bind.call_args.args[2]).exists())
