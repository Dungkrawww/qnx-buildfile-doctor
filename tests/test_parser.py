"""Tests for the buildfile parser."""

import unittest
from pathlib import Path

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from qnx_buildfile_doctor.parser import parse_buildfile  # noqa: E402


def parse(text):
    return parse_buildfile("test.build", text)


class TestCommentsAndLines(unittest.TestCase):
    def test_plain_comment(self):
        bf = parse("# comment\nlibc.so # trailing\n")
        self.assertEqual([f.rule for f in bf.findings], [])
        self.assertEqual(len(bf.entries), 1)
        self.assertEqual(bf.entries[0].target, "libc.so")

    def test_glued_hash_flagged(self):
        bf = parse("libc.so# no space\n")
        self.assertEqual([f.rule for f in bf.findings], ["W001"])
        self.assertEqual(bf.entries[0].target, "libc.so")

    def test_blank_lines_ignored(self):
        bf = parse("\n\nlibc.so\n\n")
        self.assertEqual(len(bf.entries), 1)


class TestAttributes(unittest.TestCase):
    def test_combined_attributes(self):
        bf = parse("[uid=5 gid=5] filename\n")
        self.assertEqual(bf.findings, [])
        self.assertEqual(
            {a.name for a in bf.entries[0].attrs}, {"uid", "gid"}
        )

    def test_split_attributes_flagged(self):
        bf = parse("[uid=5] [gid=5] filename\n")
        self.assertIn("E002", [f.rule for f in bf.findings])

    def test_sticky_attributes(self):
        bf = parse("[uid=7]\nfile1\nfile2\n")
        self.assertEqual(len(bf.entries), 3)
        self.assertEqual(bf.entries[1].effective_attrs["uid"].value, "7")
        self.assertEqual(bf.entries[2].effective_attrs["uid"].value, "7")

    def test_quoted_value_with_space(self):
        bf = parse('[virtual="aarch64le,srec -b"] boot = {\n}\n')
        self.assertEqual(bf.findings, [])
        attr = bf.entries[0].attrs[0]
        self.assertEqual(attr.value, "aarch64le,srec -b")

    def test_continuation_joins_lines(self):
        bf = parse("[uid=0 \\\n gid=0] file1\n")
        self.assertEqual(bf.findings, [])
        self.assertEqual(
            {a.name for a in bf.entries[0].attrs}, {"uid", "gid"}
        )

    def test_conditional_attribute(self):
        bf = parse("[?+bigendian] file1\n")
        self.assertEqual(bf.findings, [])
        attr = bf.entries[0].attrs[0]
        self.assertTrue(attr.conditional)
        self.assertEqual(attr.sign, "+")

    def test_bare_compress_ok(self):
        bf = parse("[compress] file1\n")
        self.assertEqual(bf.findings, [])
        self.assertEqual(bf.entries[0].attrs[0].value, "")

    def test_processor_slash_form(self):
        # [virtual=aarch64le/uefi]: slash separator; the processor must
        # be aarch64le, not the x86_64 default. (uefi is x86_64-only in
        # 8.0 — that mismatch is E016's job, not the parser's.)
        bf = parse("[virtual=aarch64le/uefi] boot = {\n}\n")
        self.assertEqual(bf.processor, "aarch64le")

    def test_include_entry_flagged(self):
        bf = parse("[+include] other.build\n")
        self.assertTrue(bf.entries[0].is_include)


class TestFileSpecs(unittest.TestCase):
    def test_target_equals_host(self):
        bf = parse("/proc/boot/myapp=myapp\n")
        entry = bf.entries[0]
        self.assertEqual(entry.target, "/proc/boot/myapp")
        self.assertEqual(entry.host, "myapp")

    def test_bare_path(self):
        bf = parse("libc.so\n")
        entry = bf.entries[0]
        self.assertEqual(entry.target, "libc.so")
        self.assertEqual(entry.host, "libc.so")

    def test_quoted_filename(self):
        bf = parse('"my file" = hostfile\n')
        entry = bf.entries[0]
        self.assertEqual(entry.target, "my file")

    def test_prefix_applies_to_bare_paths(self):
        bf = parse("[prefix=/opt]\nmyapp\n")
        self.assertEqual(bf.entries[1].effective_target(), "/opt/myapp")


class TestInlineFiles(unittest.TestCase):
    def test_inline_content_preserved(self):
        bf = parse("[+script] .script = {\n    display_msg hi\n    waitfor /dev/ser1 4\n}\n")
        self.assertEqual(bf.findings, [])
        entry = bf.entries[0]
        self.assertIsNotNone(entry.inline)
        self.assertEqual(len(entry.inline), 2)
        # Leading spaces count inside inline files.
        self.assertEqual(entry.inline[0].text, "    display_msg hi")

    def test_hash_not_comment_inside_inline(self):
        bf = parse("[+script] .script = {\n    # a comment line\n    display_msg hi\n}\n")
        entry = bf.entries[0]
        self.assertEqual(len(entry.inline), 2)
        self.assertEqual(entry.inline[0].text, "    # a comment line")

    def test_unterminated_inline(self):
        bf = parse("[virtual=x86_64,multiboot] boot = {\n    startup-x86\n")
        self.assertIn("E001", [f.rule for f in bf.findings])

    def test_content_on_brace_line_flagged(self):
        bf = parse("[+script] .script = { display_msg hi\n}\n")
        self.assertIn("W002", [f.rule for f in bf.findings])


if __name__ == "__main__":
    unittest.main()
