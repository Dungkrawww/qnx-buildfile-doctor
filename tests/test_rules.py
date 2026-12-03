"""Rule tests: every fixture must produce exactly its expected findings."""

import sys
import unittest
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from qnx_buildfile_doctor.parser import parse_buildfile  # noqa: E402
from qnx_buildfile_doctor.rules import CheckContext, run_rules  # noqa: E402

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
SYSROOT = FIXTURES / "sysroot"


def check(name, sysroot=None):
    path = FIXTURES / name
    text = path.read_text(encoding="utf-8")
    parsed = parse_buildfile(str(path), text)
    ctx = CheckContext(sysroot=sysroot, buildfile_dir=path.parent)
    return run_rules(parsed, ctx)


def rules_of(findings):
    return Counter(f.rule for f in findings)


class TestFixtures(unittest.TestCase):
    def test_good_fixture_is_clean(self):
        findings = check("good-x86_64.build", sysroot=SYSROOT)
        self.assertEqual(findings, [], [str(f) for f in findings])

    def test_split_attrs(self):
        self.assertEqual(
            rules_of(check("bad-split-attrs.build")),
            Counter({"E002": 1, "W010": 1}),
        )

    def test_unknown_attr(self):
        self.assertEqual(
            rules_of(check("bad-unknown-attr.build")),
            Counter({"E003": 2, "W010": 1}),
        )

    def test_bad_values(self):
        self.assertEqual(
            rules_of(check("bad-values.build")),
            Counter({"E004": 5, "W010": 1}),
        )

    def test_equals_space(self):
        self.assertEqual(
            rules_of(check("bad-equals-space.build")),
            Counter({"E005": 1, "W010": 1}),
        )

    def test_virtual(self):
        self.assertEqual(
            rules_of(check("bad-virtual.build")),
            Counter({"E016": 2, "W017": 1}),
        )

    def test_bootstrap_order(self):
        self.assertEqual(
            rules_of(check("bad-bootstrap.build")),
            Counter({"E011": 2}),
        )

    def test_script_shell_features(self):
        self.assertEqual(
            rules_of(check("bad-script.build")),
            Counter({"E012": 6}),
        )

    def test_missing_host_file(self):
        self.assertEqual(
            rules_of(check("bad-missing-file.build", sysroot=SYSROOT)),
            Counter({"E014": 1}),
        )

    def test_missing_host_file_skipped_without_sysroot(self):
        # Without a sysroot the check is inconclusive for relative paths.
        self.assertEqual(
            rules_of(check("bad-missing-file.build")),
            Counter(),
        )

    def test_perms(self):
        self.assertEqual(
            rules_of(check("bad-perms.build")),
            Counter({"W014": 2, "W015": 1, "W010": 1}),
        )

    def test_duplicate_target(self):
        self.assertEqual(
            rules_of(check("bad-duplicate.build")),
            Counter({"W013": 1, "W010": 1}),
        )

    def test_ldqnx_link(self):
        self.assertEqual(
            rules_of(check("bad-ldqnx.build")),
            Counter({"W016": 1, "W010": 1}),
        )

    def test_unterminated_inline(self):
        self.assertEqual(
            rules_of(check("bad-unterminated.build")),
            Counter({"E001": 1, "W017": 1}),
        )

    def test_glued_hash(self):
        self.assertEqual(
            rules_of(check("bad-comment.build")),
            Counter({"W001": 1, "W010": 1}),
        )

    def test_image_size_budget(self):
        # The good fixture is tiny; a 1-byte budget must trip W018.
        path = FIXTURES / "good-x86_64.build"
        parsed = parse_buildfile(str(path), path.read_text(encoding="utf-8"))
        ctx = CheckContext(
            sysroot=SYSROOT, buildfile_dir=path.parent, max_image_size=1
        )
        self.assertIn("W018", rules_of(run_rules(parsed, ctx)))
        ctx = CheckContext(
            sysroot=SYSROOT, buildfile_dir=path.parent, max_image_size=10**9
        )
        self.assertNotIn("W018", rules_of(run_rules(parsed, ctx)))


if __name__ == "__main__":
    unittest.main()
