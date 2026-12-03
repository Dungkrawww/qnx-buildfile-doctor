"""Lint rules for mkifs buildfiles.

Rule ids (stable; see docs/rules.md for the catalog and the verification
status of every rule):

  E001  parse error (unterminated inline file / bracket, malformed token)
  E002  attributes split across two bracket groups on one line
  E003  unknown attribute name
  E004  invalid value for a known attribute
  E005  space around '=' inside an attribute
  W001  '#' glued to the preceding token (docs require a space)
  W002  content on the same line as an inline file's '{' or '}'
  W010  no bootstrap [virtual=...]/[physical=...] section
  E011  bootstrap order: first entry must be startup-*, last procnto
  E012  startup script uses unsupported shell features / bad modifiers
  W013  duplicate target path in the image
  E014  referenced host file not found
  W014  world-writable permissions (perms with other-write)
  W015  setuid/setgid bits set
  W016  [type=link] for ldqnx.so.2 (docs prefer procmgr_symlink)
  E016  unknown CPU or bootfile in [virtual=...]
  W017  bootstrap present but no [+script] section
  W018  estimated image size exceeds --max-image-size

E001/E002/E005/W001/W002 are emitted by the parser; this module adds the
rest. Rules that need the SDP docs (not yet installed) are marked
UNVERIFIED in docs/rules.md and are either skipped or kept conservative.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

from .attributes import (
    KNOWN_ATTRIBUTES,
    KNOWN_BOOTFILES,
    KNOWN_CPUS,
    REMOVED_ATTRIBUTES,
    SCRIPT_MODIFIERS,
)
from .parser import Buildfile, Entry, Finding

__all__ = ["CheckContext", "run_rules", "SEARCH_SUBDIRS"]

#: mkifs host search paths (7.1 mkifs "-r" docs), relative to the sysroot.
#: {proc} = PROCESSOR, {base} = PROCESSOR_BASE.
SEARCH_SUBDIRS = [
    "{proc}/sbin",
    "{proc}/usr/sbin",
    "{proc}/boot/sys",
    "{base}/boot/sys",
    "{proc}/bin",
    "{proc}/usr/bin",
    "{proc}/lib",
    "{proc}/lib/dll",
    "{proc}/usr/lib",
]


@dataclass
class CheckContext:
    """Options that affect rule evaluation."""

    sysroot: Path | None = None
    buildfile_dir: Path = Path(".")
    max_image_size: int | None = None


def processor_base(processor: str) -> str:
    """PROCESSOR_BASE for a PROCESSOR.

    armle-v7 -> armle; anything else is used as-is. The exact mapping is
    UNVERIFIED against SDP 8.0 docs (derived from the 7.1 search-path
    docs, which only name the variables).
    """
    if processor == "armle-v7":
        return "armle"
    return processor


# ---------------------------------------------------------------------------
# Host-file resolution (E014)
# ---------------------------------------------------------------------------

def _search_dirs(entry: Entry, buildfile: Buildfile, ctx: CheckContext) -> list[Path]:
    dirs: list[Path] = [ctx.buildfile_dir]
    search = entry.effective_attrs.get("search")
    if search and search.value:
        for part in search.value.split(":"):
            p = Path(part)
            dirs.append(p if p.is_absolute() else ctx.buildfile_dir / p)
    if ctx.sysroot is not None:
        proc = buildfile.processor
        base = processor_base(proc)
        for sub in SEARCH_SUBDIRS:
            dirs.append(ctx.sysroot / sub.format(proc=proc, base=base))
    return dirs


def resolve_host(entry: Entry, buildfile: Buildfile, ctx: CheckContext):
    """Resolve an entry's host file.

    Returns (path, complete) where path is the found Path or None, and
    complete is True when the check is conclusive (absolute host path, or
    a sysroot was given so all search locations were tried). When the
    check is incomplete (relative path, no sysroot) a missing file is NOT
    reported — the linter cannot know where mkifs would find it.
    """
    host = entry.host
    if host is None or entry.inline is not None:
        return None, False
    if entry.file_type in ("link", "dir"):
        return None, False  # not a host file at all
    if os.path.isabs(host):
        p = Path(host)
        return (p if p.exists() else None), True
    for d in _search_dirs(entry, buildfile, ctx):
        cand = d / host
        if cand.exists():
            return cand, True
    complete = ctx.sysroot is not None
    return None, complete


# ---------------------------------------------------------------------------
# Rule implementations
# ---------------------------------------------------------------------------

def _rule_attributes(buildfile: Buildfile) -> list[Finding]:
    """E003 unknown attribute, E004 invalid value (except virtual)."""
    out: list[Finding] = []
    for entry in buildfile.entries:
        for attr in entry.attrs:
            if attr.name not in KNOWN_ATTRIBUTES:
                if attr.name in REMOVED_ATTRIBUTES:
                    out.append(Finding(
                        "E003", "error", attr.line,
                        f"Unknown attribute '[{attr.raw}]': {REMOVED_ATTRIBUTES[attr.name]}",
                        "Remove it or check the SDP 8.0 mkifs docs; the "
                        "7.1 list has no 'data' attribute.",
                    ))
                else:
                    out.append(Finding(
                        "E003", "error", attr.line,
                        f"Unknown attribute '[{attr.raw}]' (not in the "
                        f"mkifs 7.1 attribute list).",
                        "Check the spelling, or re-verify against the SDP "
                        "8.0 mkifs docs if this is a new 8.0 attribute.",
                    ))
                continue
            kind, validator, _note = KNOWN_ATTRIBUTES[attr.name]
            if kind == "bool" and attr.value is not None:
                out.append(Finding(
                    "E004", "error", attr.line,
                    f"Boolean attribute '[{attr.raw}]' must not take a value.",
                    f"Write [+{attr.name}] or [-{attr.name}].",
                ))
            elif kind == "value" and attr.name != "virtual":
                if attr.value is None or not validator(attr.value):
                    out.append(Finding(
                        "E004", "error", attr.line,
                        f"Invalid value for '[{attr.raw}]'.",
                        _value_hint(attr.name),
                    ))
    return out


def _value_hint(name: str) -> str:
    hints = {
        "perms": "Use an octal mode (e.g. 0755) or a symbolic mode "
                 "(e.g. a+xr); several may be comma-separated.",
        "dperms": "Use an octal mode (e.g. 0755) or a symbolic mode.",
        "uid": "Use a number or '*' (take the uid from the host file).",
        "gid": "Use a number or '*' (take the gid from the host file).",
        "type": "Allowed types: link, fifo, file, dir.",
        "sha256": "Use exactly 64 hexadecimal digits.",
        "cksum": "Use a plain number.",
        "compress": "Use bare [compress] or a level 0-9, e.g. [compress=3].",
        "image": "Use a hex address, e.g. image=0x10800000.",
        "ram": "Use a hex address, e.g. ram=0x10000000.",
        "chain": "Use a hex address, e.g. chain=0x10000000.",
    }
    return hints.get(name, "Check the mkifs docs for this attribute.")


def _rule_virtual(buildfile: Buildfile) -> list[Finding]:
    """E016 unknown CPU or bootfile in [virtual=...]."""
    out: list[Finding] = []
    for entry in buildfile.entries:
        for attr in entry.attrs:
            if attr.name != "virtual" or not attr.value:
                continue
            head = attr.value.split(None, 1)[0]
            parts = head.split(",")
            if len(parts) == 1:
                cpu, boot = None, parts[0]
            elif len(parts) == 2:
                cpu, boot = parts
            else:
                out.append(Finding(
                    "E016", "error", attr.line,
                    f"Malformed [virtual={attr.value}]: expected "
                    f"[cpu,]bootfile.",
                    "Example: [virtual=x86_64,multiboot] or "
                    "[virtual=aarch64le,elf].",
                ))
                continue
            if cpu is not None and cpu not in KNOWN_CPUS:
                out.append(Finding(
                    "E016", "error", attr.line,
                    f"Unknown CPU '{cpu}' in [virtual={attr.value}].",
                    f"CPUs in the 7.1 docs: {', '.join(sorted(KNOWN_CPUS))}.",
                ))
            boot = boot[:-5] if boot.endswith(".boot") else boot
            if boot not in KNOWN_BOOTFILES:
                out.append(Finding(
                    "E016", "error", attr.line,
                    f"Unknown bootfile '{boot}' in [virtual={attr.value}].",
                    f"Bootfiles in the 7.1 docs: "
                    f"{', '.join(sorted(KNOWN_BOOTFILES))}.",
                ))
    return out


def _bootstrap_commands(entry: Entry) -> list[tuple[int, str]] | None:
    """Command lines of a bootstrap inline file.

    Returns [(lineno, command), ...] or None when the entry has no inline
    body. Comment/blank lines are dropped; backslash continuations are
    joined; leading ``[modifier]`` groups and ``VAR=value`` assignments
    are stripped so the first word is the executable.
    """
    if entry.inline is None:
        return None
    commands: list[tuple[int, str]] = []
    buf = ""
    buf_line = 0
    for line in entry.inline:
        text = line.text
        if not buf:
            buf_line = line.lineno
        if text.rstrip().endswith("\\") and not text.rstrip().endswith("\\\\"):
            buf += text.rstrip()[:-1] + " "
            continue
        buf += text
        logical = buf
        buf = ""
        stripped = logical.strip()
        if not stripped or stripped.startswith("#"):
            continue
        # Strip a leading [modifier] group.
        if stripped.startswith("["):
            close = stripped.find("]")
            if close != -1:
                stripped = stripped[close + 1:].strip()
        # Strip VAR=value assignments.
        tokens = stripped.split()
        while tokens and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", tokens[0]):
            tokens.pop(0)
        if tokens:
            commands.append((buf_line, tokens[0]))
    return commands


def _rule_bootstrap(buildfile: Buildfile) -> list[Finding]:
    """W010 no bootstrap; E011 bootstrap order."""
    out: list[Finding] = []
    bootstraps = [e for e in buildfile.entries if e.is_bootstrap and not e.sticky_only]
    if not bootstraps:
        out.append(Finding(
            "W010", "warning", 1,
            "No bootstrap section: no [virtual=...] or [physical=...] entry.",
            "Without a bootstrap the image cannot boot; add e.g. "
            "[virtual=x86_64,multiboot] boot = { startup-x86 ... procnto }.",
        ))
        return out
    for entry in bootstraps:
        commands = _bootstrap_commands(entry)
        if commands is None:
            continue  # bootstrap from a host file: cannot inspect
        if not commands:
            out.append(Finding(
                "E011", "error", entry.lineno,
                "Bootstrap inline file is empty.",
                "List the bootstrap executables, e.g. startup-x86 then "
                "procnto-smp-instr.",
            ))
            continue
        first = commands[0][1]
        last = commands[-1][1]
        if not first.startswith("startup-"):
            out.append(Finding(
                "E011", "error", commands[0][0],
                f"First bootstrap executable is '{first}', not a startup-* program.",
                "QNX docs: the first executable must be the startup program "
                "(startup-*) for the target.",
            ))
        if not last.startswith("procnto"):
            out.append(Finding(
                "E011", "error", commands[-1][0],
                f"Last bootstrap executable is '{last}', not procnto.",
                "QNX docs: the last bootstrap executable must be procnto; "
                "set PATH/LD_LIBRARY_PATH on the procnto line itself.",
            ))
    return out


# ---------------------------------------------------------------------------
# Script checks (E012)
# ---------------------------------------------------------------------------

_SHELL_OPS = [">", "|", "&&", "||", "$(", "`", ";"]
_SHELL_WORDS = {"if", "for", "while", "until", "case", "then", "do", "done",
                "fi", "esac", "elif", "else"}


def _scan_unquoted(text: str, needles: list[str]) -> str | None:
    """First needle found outside double quotes, else None."""
    in_quote = False
    escaped = False
    i = 0
    while i < len(text):
        ch = text[i]
        if escaped:
            escaped = False
            i += 1
            continue
        if ch == "\\":
            escaped = True
            i += 1
            continue
        if ch == '"':
            in_quote = not in_quote
            i += 1
            continue
        if not in_quote:
            for needle in needles:
                if text.startswith(needle, i):
                    return needle
        i += 1
    return None


def _script_logical_lines(entry: Entry) -> list[tuple[int, str]]:
    """Join backslash continuations inside a script inline file."""
    out: list[tuple[int, str]] = []
    if entry.inline is None:
        return out
    buf = ""
    buf_line = 0
    for line in entry.inline:
        text = line.text
        if not buf:
            buf_line = line.lineno
        if text.rstrip().endswith("\\") and not text.rstrip().endswith("\\\\"):
            buf += text.rstrip()[:-1] + " "
            continue
        buf += text
        out.append((buf_line, buf))
        buf = ""
    if buf:
        out.append((buf_line, buf))
    return out


def _rule_script(buildfile: Buildfile) -> list[Finding]:
    out: list[Finding] = []
    for entry in buildfile.entries:
        if not entry.is_script or entry.sticky_only or entry.inline is None:
            continue
        for lineno, raw in _script_logical_lines(entry):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            # Optional leading [modifier] group.
            rest = line
            if rest.startswith("["):
                close = rest.find("]")
                if close == -1:
                    out.append(Finding(
                        "E012", "error", lineno,
                        "Unterminated script modifier bracket.",
                        "Close the modifier group on the same line.",
                    ))
                    continue
                group = rest[1:close]
                rest = rest[close + 1:].strip()
                for token in group.split():
                    if token.startswith("?"):
                        token = token[1:]
                    if token[:1] in "+-":
                        name = token[1:]
                        if name not in SCRIPT_MODIFIERS or SCRIPT_MODIFIERS[name][0] != "bool":
                            out.append(Finding(
                                "E012", "error", lineno,
                                f"Unknown script modifier '[{token}]'.",
                                "Known modifiers: argv0=, cpu=, +|-external, "
                                "pri=, sched_aps=, +|-session.",
                            ))
                    elif "=" in token:
                        name, value = token.split("=", 1)
                        if name not in SCRIPT_MODIFIERS or SCRIPT_MODIFIERS[name][0] != "value":
                            out.append(Finding(
                                "E012", "error", lineno,
                                f"Unknown script modifier '[{token}]'.",
                                "Known modifiers: argv0=, cpu=, +|-external, "
                                "pri=, sched_aps=, +|-session.",
                            ))
                        elif not SCRIPT_MODIFIERS[name][1](value):
                            out.append(Finding(
                                "E012", "error", lineno,
                                f"Invalid value in script modifier '[{token}]'.",
                                "pri= takes a number plus optional f/r/o "
                                "(e.g. pri=20f); cpu= takes a number or '*'.",
                            ))
                    else:
                        out.append(Finding(
                            "E012", "error", lineno,
                            f"Malformed script modifier '[{token}]'.",
                            "Use [+session], [pri=10o] or similar.",
                        ))
            if not rest:
                continue
            words = rest.split()
            if words and words[0] in _SHELL_WORDS:
                out.append(Finding(
                    "E012", "error", lineno,
                    f"Shell control word '{words[0]}' in a startup script.",
                    "procnto scripts do not support branching or loops; "
                    "run one command per line instead.",
                ))
                continue
            hit = _scan_unquoted(rest, _SHELL_OPS)
            if hit:
                out.append(Finding(
                    "E012", "error", lineno,
                    f"Unsupported shell operator '{hit}' in a startup script.",
                    "procnto scripts do not support redirection, pipes, "
                    "command substitution or ';' separators.",
                ))
                continue
            # Unquoted glob characters in arguments.
            if _scan_unquoted(rest, ["*", "?"]):
                out.append(Finding(
                    "E012", "error", lineno,
                    "Wildcard '*' or '?' in a startup script command.",
                    "procnto scripts do not expand wildcards; name the "
                    "file explicitly.",
                ))
                continue
            # A '&' anywhere but the last token is meaningless.
            if "&" in words[:-1]:
                out.append(Finding(
                    "E012", "error", lineno,
                    "'&' must be the last token to run a command in the "
                    "background.",
                    "Move '&' to the end of the line.",
                ))
                continue
            # waitfor / reopen arity and waitfor's numeric timeout.
            cmd = words[0]
            if cmd == "waitfor" and len(words) >= 3:
                if not re.match(r"^[0-9]+(\.[0-9])?$", words[2]):
                    out.append(Finding(
                        "E012", "error", lineno,
                        f"waitfor timeout '{words[2]}' is not a number.",
                        "Use e.g. 'waitfor /dev/ser1 4' (one decimal place "
                        "at most; default 5.0).",
                    ))
            if cmd == "reopen" and len(words) > 2:
                out.append(Finding(
                    "E012", "error", lineno,
                    "reopen takes at most one filename.",
                    "Use 'reopen /dev/console' or bare 'reopen'.",
                ))
    return out


# ---------------------------------------------------------------------------
# File-list checks
# ---------------------------------------------------------------------------

def _rule_duplicates(buildfile: Buildfile) -> list[Finding]:
    out: list[Finding] = []
    seen: dict[str, int] = {}
    for entry in buildfile.entries:
        if entry.sticky_only or entry.target is None:
            continue
        target = entry.effective_target()
        if target is None:
            continue
        if target in seen:
            out.append(Finding(
                "W013", "warning", entry.lineno,
                f"Duplicate target path '{target}' (first seen on line "
                f"{seen[target]}).",
                "mkifs behaviour for duplicate targets is UNVERIFIED "
                "against SDP docs — it may reject the build or silently "
                "keep one copy. Give each entry a unique target.",
            ))
        else:
            seen[target] = entry.lineno
    return out


def _rule_host_files(buildfile: Buildfile, ctx: CheckContext) -> list[Finding]:
    out: list[Finding] = []
    for entry in buildfile.entries:
        if entry.sticky_only or entry.host is None or entry.inline is not None:
            continue
        if entry.file_type in ("link", "dir"):
            continue
        path, complete = resolve_host(entry, buildfile, ctx)
        if path is None and complete and not entry.is_optional:
            out.append(Finding(
                "E014", "error", entry.lineno,
                f"Host file '{entry.host}' not found.",
                "Add the file, fix the path, use a [search=...] directory, "
                "pass --sysroot, or mark the entry [+optional] if it may "
                "be absent.",
            ))
    return out


def _perm_bits(value: str) -> int | None:
    """Octal permission bits, or None when the value is symbolic."""
    if re.match(r"^0?[0-7]{3,4}$", value):
        return int(value, 8)
    return None


def _rule_permissions(buildfile: Buildfile) -> list[Finding]:
    out: list[Finding] = []
    for entry in buildfile.entries:
        if entry.sticky_only:
            continue
        perms = entry.effective_attrs.get("perms")
        if perms is None or not perms.value:
            continue
        value = perms.value
        bits = _perm_bits(value)
        if bits is not None:
            if bits & 0o002:
                out.append(Finding(
                    "W014", "warning", entry.lineno,
                    f"World-writable permissions perms={value} on "
                    f"'{entry.target}'.",
                    "A world-writable file in a boot image is rarely "
                    "intended; use 0755/0644 unless the file must be "
                    "written by every user.",
                ))
            if bits & 0o6000:
                out.append(Finding(
                    "W015", "warning", entry.lineno,
                    f"setuid/setgid bits set (perms={value}) on "
                    f"'{entry.target}'.",
                    "Confirm the setuid/setgid bit is intentional; it "
                    "gives the file its owner's privileges at runtime.",
                ))
        else:
            # Symbolic: look for o+w / a+w / u+s / g+s.
            if re.search(r"(^|[,])[oa]*\+[^,]*w", value) or "a+w" in value:
                out.append(Finding(
                    "W014", "warning", entry.lineno,
                    f"World-writable permissions perms={value} on "
                    f"'{entry.target}'.",
                    "A world-writable file in a boot image is rarely "
                    "intended.",
                ))
            if "u+s" in value or "g+s" in value:
                out.append(Finding(
                    "W015", "warning", entry.lineno,
                    f"setuid/setgid bits set (perms={value}) on "
                    f"'{entry.target}'.",
                    "Confirm the setuid/setgid bit is intentional.",
                ))
    return out


def _rule_ldqnx_link(buildfile: Buildfile) -> list[Finding]:
    out: list[Finding] = []
    for entry in buildfile.entries:
        if entry.sticky_only or entry.file_type != "link":
            continue
        target = entry.target or ""
        if target.endswith("ldqnx.so.2"):
            out.append(Finding(
                "W016", "warning", entry.lineno,
                "[type=link] for ldqnx.so.2: a symlink in the IFS costs a "
                "full open on every resolution.",
                "QNX docs suggest procmgr_symlink in the startup script "
                "instead (resolved by procnto, no resource-manager query).",
            ))
    return out


def _rule_no_script(buildfile: Buildfile) -> list[Finding]:
    has_boot = any(e.is_bootstrap and not e.sticky_only for e in buildfile.entries)
    has_script = any(e.is_script and not e.sticky_only for e in buildfile.entries)
    if has_boot and not has_script:
        return [Finding(
            "W017", "warning", 1,
            "Bootstrap present but no [+script] section: procnto will "
            "start nothing.",
            "Add a [+script] section with the commands to run after the "
            "kernel starts (drivers, console, shell).",
        )]
    return []


def _rule_image_size(buildfile: Buildfile, ctx: CheckContext) -> list[Finding]:
    if ctx.max_image_size is None:
        return []
    total = 0
    walked = 0
    for entry in buildfile.entries:
        if entry.sticky_only:
            continue
        if entry.inline is not None:
            total += sum(len(line.text) + 1 for line in entry.inline)
            continue
        path, _complete = resolve_host(entry, buildfile, ctx)
        if path is None:
            continue
        if path.is_dir():
            for child in path.rglob("*"):
                if walked >= 10000:
                    break
                if child.is_file():
                    total += child.stat().st_size
                    walked += 1
        elif path.is_file():
            total += path.stat().st_size
    if total > ctx.max_image_size:
        return [Finding(
            "W018", "warning", 1,
            f"Estimated image size {total} bytes exceeds the budget "
            f"{ctx.max_image_size} bytes.",
            "Drop unneeded binaries/libs, use [+optional] for large "
            "debug files, or raise the budget.",
        )]
    return []


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def run_rules(buildfile: Buildfile, ctx: CheckContext) -> list[Finding]:
    """Run every rule; returns all findings sorted by (line, rule)."""
    findings: list[Finding] = list(buildfile.findings)
    findings += _rule_attributes(buildfile)
    findings += _rule_virtual(buildfile)
    findings += _rule_bootstrap(buildfile)
    findings += _rule_script(buildfile)
    findings += _rule_duplicates(buildfile)
    findings += _rule_host_files(buildfile, ctx)
    findings += _rule_permissions(buildfile)
    findings += _rule_ldqnx_link(buildfile)
    findings += _rule_no_script(buildfile)
    findings += _rule_image_size(buildfile, ctx)
    findings.sort(key=lambda f: (f.line, f.rule))
    return findings
