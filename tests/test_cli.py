"""CLI tests: exit codes and output formats."""

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from qnx_buildfile_doctor.cli import main  # noqa: E402

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
SYSROOT = FIXTURES / "sysroot"


def run_cli(argv):
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = main(argv)
    return code, buf.getvalue()


class TestCli(unittest.TestCase):
    def test_good_fixture_exits_zero(self):
        code, out = run_cli([
            "check", str(FIXTURES / "good-x86_64.build"),
            "--sysroot", str(SYSROOT),
        ])
        self.assertEqual(code, 0)
        self.assertIn("clean", out)

    def test_bad_fixture_exits_one(self):
        code, out = run_cli(["check", str(FIXTURES / "bad-bootstrap.build")])
        self.assertEqual(code, 1)
        self.assertIn("E011", out)

    def test_missing_file_exits_two(self):
        code, _out = run_cli(["check", str(FIXTURES / "does-not-exist.build")])
        self.assertEqual(code, 2)

    def test_json_output_parses(self):
        code, out = run_cli([
            "check", str(FIXTURES / "bad-bootstrap.build"), "--format", "json",
        ])
        self.assertEqual(code, 1)
        data = json.loads(out)
        self.assertEqual(data["summary"]["errors"], 2)
        self.assertEqual(data["findings"][0]["rule"], "E011")

    def test_root_searches_before_sysroot(self):
        # mkifs -r: with an empty sysroot, --root fixtures/sysroot must
        # still resolve every host file in the good fixture.
        with tempfile.TemporaryDirectory() as empty:
            code, out = run_cli([
                "check", str(FIXTURES / "good-x86_64.build"),
                "--sysroot", empty,
                "--root", str(SYSROOT),
            ])
        self.assertEqual(code, 0)
        self.assertIn("clean", out)

    def test_strict_turns_warnings_into_errors(self):
        code, _out = run_cli(["check", str(FIXTURES / "bad-perms.build")])
        self.assertEqual(code, 0)  # warnings only
        code, _out = run_cli(
            ["check", str(FIXTURES / "bad-perms.build"), "--strict"]
        )
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
