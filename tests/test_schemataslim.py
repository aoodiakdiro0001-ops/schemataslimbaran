# -*- coding: utf-8 -*-
"""Tests for schemataslim.py - standard library only."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import schemataslim as slim  # noqa: E402

TOOLS = {"tools": [
    {"name": "read_file", "description": "Read a text file", "inputSchema": {}},
    {"name": "send_email", "description": "Send an email", "inputSchema": {}},
    {"name": "deploy", "description": "Deploy to production", "inputSchema": {}},
]}


def write(tmp, name, value):
    path = os.path.join(tmp, name)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(value, fh)
    return path


class SchemaTaxSlimTests(unittest.TestCase):
    def test_estimate_tokens(self):
        self.assertEqual(slim.estimate_tokens(""), 0)
        self.assertEqual(slim.estimate_tokens("abcd"), 1)
        self.assertEqual(slim.estimate_tokens("a" * 400), 100)

    def test_load_tools_shapes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write(tmp, "tools.json", TOOLS)
            self.assertEqual(len(slim.load_tools(path)), 3)
            path2 = write(tmp, "list.json", TOOLS["tools"])
            self.assertEqual(len(slim.load_tools(path2)), 3)
            path3 = write(tmp, "bad.json", {"nope": 1})
            with self.assertRaises(ValueError):
                slim.load_tools(path3)

    def test_route_picks_relevant_tool(self):
        selected, _ranked = slim.route(TOOLS["tools"], "read a text file", max_tools=2)
        self.assertEqual(len(selected), 2)
        self.assertEqual(selected[0]["name"], "read_file")

    def test_route_always_caps(self):
        selected, _ = slim.route(TOOLS["tools"], "zzz unknown", max_tools=1)
        self.assertEqual(len(selected), 1)

    def test_slim_drops_and_truncates(self):
        document = {"keep": "short", "empty": None, "items": list(range(10)),
                    "long": "x" * 400}
        result = slim.slim(document, keep=(), max_array=3, max_string=10)
        self.assertNotIn("empty", result)
        self.assertEqual(len(result["items"]), 3)
        self.assertTrue(result["long"].endswith("…"))
        self.assertEqual(len(result["long"]), 11)

    def test_slim_keep_field_survives_empty(self):
        result = slim.slim({"id": "", "other": None}, keep=("id",))
        self.assertIn("id", result)
        self.assertNotIn("other", result)

    def test_slim_document_stats(self):
        document = {"items": [{"description": "y" * 500} for _ in range(20)],
                    "meta": {"empty": None}}
        result, before, after, stats = slim.slim_document(document, max_array=2,
                                                         max_string=20)
        self.assertLess(after, before)
        self.assertIn("_slim", result)
        self.assertEqual(result["_slim"]["arrays_truncated"], 1)
        self.assertGreater(stats["strings"], 0)

    def test_guard_circuit_opens(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = os.path.join(tmp, "spend.json")
            with open(state, "w", encoding="utf-8") as fh:
                json.dump({"spent": 2.0, "calls": 1}, fh)
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(slim.guard(["/usr/bin/true"], 1.0, 0.003, state), 3)

    def test_guard_runs_and_records(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = os.path.join(tmp, "spend.json")
            with contextlib.redirect_stderr(io.StringIO()), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(slim.guard(["/usr/bin/true"], 1.0, 0.003, state), 0)
            self.assertEqual(slim.load_spend(state)["calls"], 1)

    def test_guard_reset(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = os.path.join(tmp, "spend.json")
            with contextlib.redirect_stdout(io.StringIO()), \
                    contextlib.redirect_stderr(io.StringIO()):
                slim.guard([], 1.0, 0.003, state, reset=True)
            self.assertEqual(slim.load_spend(state), {"spent": 0.0, "calls": 0})

    def test_main_route_outputs_valid_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write(tmp, "tools.json", TOOLS)
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = slim.main(["route", path, "--task", "read a file",
                                  "--max-tools", "2"])
        self.assertEqual(code, 0)
        payload = json.loads(out.getvalue())
        self.assertEqual(len(payload["tools"]), 2)
        self.assertIn("routed 2/3", err.getvalue())

    def test_main_slim_out_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write(tmp, "response.json", {"items": list(range(20))})
            out_path = os.path.join(tmp, "slim.json")
            with contextlib.redirect_stdout(io.StringIO()):
                code = slim.main(["slim", path, "--max-array", "4", "--out", out_path])
            self.assertEqual(code, 0)
            with open(out_path, encoding="utf-8") as fh:
                saved = json.load(fh)
        self.assertEqual(len(saved["items"]), 4)

    def test_demo(self):
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            self.assertEqual(slim.main(["demo"]), 0)
        self.assertIn("routed to 3", buffer.getvalue())


if __name__ == "__main__":
    unittest.main()
