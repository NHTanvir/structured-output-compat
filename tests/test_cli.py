import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from structured_output_compat.budgets import check_request
from structured_output_compat.cli import main

GOOD = {"type": "object", "properties": {"a": {"type": "string"}}, "required": ["a"], "additionalProperties": False}


class Cli(unittest.TestCase):
    def run_cli(self, command, schema, *options):
        out, err = io.StringIO(), io.StringIO()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "s.json")
            path.write_text(schema if isinstance(schema, str) else json.dumps(schema))
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main([command, str(path), *options])
        return code, out.getvalue(), err.getvalue()

    def test_check(self):
        code, out, _ = self.run_cli("check", GOOD)
        self.assertEqual(code, 1)  # Gemini's subset has no additionalProperties
        self.assertIn("openai-strict: ok", out)
        self.assertEqual(self.run_cli("check", GOOD, "--target", "openai-strict")[0], 0)

    def test_fix(self):
        schema = {"type": "object", "properties": {"a": {"type": "string", "format": "uri"}}}
        code, out, err = self.run_cli("fix", schema, "--target", "openai-strict")
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out)["required"], ["a"])
        self.assertIn("SO106", err)
        self.assertEqual(self.run_cli("fix", schema, "--target", "openai-strict", "--allow-lossy")[0], 0)

    def test_bad_input(self):
        self.assertEqual(self.run_cli("check", "{oops")[0], 2)
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(["check", "missing.json"]), 2)


class Budgets(unittest.TestCase):
    def test_limits(self):
        self.assertEqual(check_request([GOOD] * 20), [])
        self.assertEqual(check_request([GOOD] * 21), ["21 strict tools, the limit is 20"])
        loose = {"type": "object", "properties": {f"p{i}": {"type": ["string", "null"]} for i in range(25)}}
        self.assertEqual(
            check_request([loose]),
            ["25 optional parameters, the limit is 24", "25 union-typed parameters, the limit is 16"],
        )


if __name__ == "__main__":
    unittest.main()
