"""Command-line interface for qnx-buildfile-doctor.

Usage:
    qbdoctor check <buildfile> [--sysroot DIR] [--root DIR ...]
                               [--format text|json]
                               [--max-image-size BYTES] [--strict]

Exit codes: 0 = no errors (warnings allowed), 1 = one or more errors
(or warnings with --strict), 2 = usage error / unreadable buildfile.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .parser import parse_buildfile
from .report import render_json, render_text, summarize
from .rules import CheckContext, run_rules

__all__ = ["main", "build_parser"]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="qbdoctor",
        description=(
            "Lint and validate a QNX mkifs buildfile before you run mkifs: "
            "grammar, attributes, bootstrap order, startup-script rules, "
            "host-file existence and more."
        ),
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    check = sub.add_parser(
        "check", help="Check a buildfile and report findings."
    )
    check.add_argument("buildfile", type=Path, help="Path to the .build file.")
    check.add_argument(
        "--sysroot",
        type=Path,
        default=None,
        help="Root of an SDP sysroot (QNX_TARGET) used to resolve host "
        "files. Without it, relative host files cannot be verified and "
        "E014 is skipped for them.",
    )
    check.add_argument(
        "--root",
        type=Path,
        action="append",
        default=[],
        metavar="DIR",
        help="Rootdir (mkifs -r): search the default binary paths under "
        "this directory before ${QNX_TARGET}. Repeatable; evaluated "
        "left to right.",
    )
    check.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="Output format (default: text).",
    )
    check.add_argument(
        "--max-image-size",
        type=int,
        default=None,
        metavar="BYTES",
        help="Warn (W018) when the estimated image size exceeds BYTES.",
    )
    check.add_argument(
        "--strict",
        action="store_true",
        help="Treat warnings as errors for the exit code.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command != "check":
        return 2
    buildfile_path: Path = args.buildfile
    try:
        text = buildfile_path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        print(f"qbdoctor: cannot read {buildfile_path}: {exc}", file=sys.stderr)
        return 2

    parsed = parse_buildfile(str(buildfile_path), text)
    ctx = CheckContext(
        sysroot=args.sysroot,
        buildfile_dir=buildfile_path.resolve().parent,
        max_image_size=args.max_image_size,
        rootdirs=args.root,
    )
    findings = run_rules(parsed, ctx)
    summary = summarize(findings)

    if args.format == "json":
        print(render_json(str(buildfile_path), findings))
    else:
        print(render_text(str(buildfile_path), findings))
        if ctx.sysroot is None:
            print(
                "note: no --sysroot given; host-file checks (E014) were "
                "skipped for relative paths (pass --sysroot and/or "
                "--root to enable them).",
                file=sys.stderr,
            )

    if summary["errors"] > 0:
        return 1
    if args.strict and summary["warnings"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
