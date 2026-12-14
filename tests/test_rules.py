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


def check_text(text, sysroot=None):
    parsed = parse_buildfile("test.build", text)
    ctx = CheckContext(sysroot=sysroot, buildfile_dir=FIXTURES)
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
        # mkifs errors and exits on duplicates without [+dupignore].
        self.assertEqual(
            rules_of(check("bad-duplicate.build")),
            Counter({"E013": 1, "W010": 1}),
        )

    def test_dupignore_allows_duplicate(self):
        self.assertEqual(rules_of(check("good-dupignore.build")), Counter())

    def test_physical_not_implemented(self):
        self.assertEqual(
            rules_of(check("bad-physical.build")),
            Counter({"W019": 1}),
        )

    def test_optional_bootstrap_forbidden(self):
        self.assertEqual(
            rules_of(check("bad-optional-bootstrap.build")),
            Counter({"E017": 1}),
        )

    def test_virtual_cpu_mismatch(self):
        self.assertEqual(
            rules_of(check("bad-virtual-cpu-mismatch.build")),
            Counter({"E016": 1}),
        )

    def test_bad_values_8_0(self):
        self.assertEqual(
            rules_of(check("bad-values-8.0.build")),
            Counter({"E004": 7, "W010": 1}),
        )

    def test_good_values_8_0(self):
        # Also covers: [+compress], reopen with wait time, [+critical],
        # and [+include] of a missing file skipping E014.
        self.assertEqual(
            rules_of(check("good-values-8.0.build", sysroot=SYSROOT)),
            Counter(),
        )

    def test_virtual_slash_and_raw_cpu(self):
        findings = check_text(
            "[virtual=aarch64le/raw] boot = {\n"
            "    startup-aarch64\n"
            "    procnto-smp-instr\n"
            "}\n"
            "[+script] .script = {\n"
            "    display_msg hi\n"
            "}\n"
        )
        self.assertEqual(rules_of(findings), Counter())

    def test_compress_1_warns_not_bootable(self):
        findings = check_text(
            "[virtual=x86_64,multiboot] boot = {\n"
            "    startup-x86\n"
            "    procnto-smp-instr\n"
            "}\n"
            "[+script] .script = {\n"
            "    display_msg hi\n"
            "}\n"
            "[compress=1] file1\n"
        )
        self.assertEqual(rules_of(findings), Counter({"W020": 1}))

    def test_reopen_bad_wait_time(self):
        findings = check_text(
            "[virtual=x86_64,multiboot] boot = {\n"
            "    startup-x86\n"
            "    procnto-smp-instr\n"
            "}\n"
            "[+script] .script = {\n"
            "    reopen /dev/console soon\n"
            "}\n"
        )
        self.assertEqual(rules_of(findings), Counter({"E012": 1}))

    def test_bootstrap_must_be_first_file_entry(self):
        findings = check_text(
            "libc.so\n"
            "[virtual=x86_64,multiboot] boot = {\n"
            "    startup-x86\n"
            "    procnto-smp-instr\n"
            "}\n"
            "[+script] .script = {\n"
            "    display_msg hi\n"
            "}\n"
        )
        self.assertEqual(rules_of(findings), Counter({"E011": 1}))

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
