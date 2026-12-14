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
  E011  bootstrap must be the first file entry; first bootstrap
        executable startup-*, last procnto
  E012  startup script uses unsupported shell features / bad modifiers
        (incl. +|-critical; reopen takes 0-2 arguments)
  E013  duplicate target path in the image (mkifs errors and exits
        unless [+dupignore] is set)
  E014  referenced host file not found
  W014  world-writable permissions (perms with other-write)
  W015  setuid/setgid bits set
  W016  [type=link] for ldqnx.so.2 (docs prefer procmgr_symlink)
  E016  unknown CPU/bootfile in [virtual=...], or bootfile not
        supported on that CPU (SDP 8.0 CPUs: x86_64, aarch64le)
  E017  [+optional] on a bootstrap entry (forbidden by the docs)
  W017  bootstrap present but no [+script] section
  W018  estimated image size exceeds --max-image-size
  W019  [physical=...] is not implemented in SDP 8.0; use [virtual=...]
  W020  compress=1 (ZLIB): the image will not be bootable

E001/E002/E005/W001/W002 are emitted by the parser; this module adds the
rest. Rules are verified against the QNX 8.0 mkifs docs (see
docs/rules.md for the per-rule verification status).
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from .attributes import (
    BOOTFILE_CPUS,
    DEFAULT_CPU,
    KNOWN_ATTRIBUTES,
    KNOWN_BOOTFILES,
    KNOWN_CPUS,
    REMOVED_ATTRIBUTES,
    SCRIPT_MODIFIERS,
)
from .parser import Buildfile, Entry, Finding

__all__ = ["CheckContext", "run_rules", "SEARCH_SUBDIRS"]

#: mkifs host search paths (8.0 mkifs "-r" docs), relative to a rootdir
#: or the sysroot.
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
    #: mkifs -r rootdirs, evaluated left to right before the sysroot.
    rootdirs: list[Path] = field(default_factory=list)


def processor_base(processor: str) -> str:
    """PROCESSOR_BASE for a PROCESSOR (8.0 mkifs docs).

    Strip everything from the first dash, then strip a trailing
    "le"/"be": aarch64le -> aarch64, armle-v7 -> arm, x86_64 -> x86_64.
    """
    base = processor.split("-", 1)[0]
    if base.endswith(("le", "be")):
        base = base[:-2]
    return base


# ---------------------------------------------------------------------------
# Host-file resolution (E014)
# ---------------------------------------------------------------------------

def _search_dirs(entry: Entry, buildfile: Buildfile, ctx: CheckContext) -> list[Path]:
    """Host search order: buildfile dir, [search=...] dirs, the 9
    default subdirs under each -r rootdir (left to right), then the
    same subdirs under the sysroot (${QNX_TARGET})."""
    dirs: list[Path] = [ctx.buildfile_dir]
    search = entry.effective_attrs.get("search")
    if search and search.value:
        for part in search.value.split(":"):
            p = Path(part)
            dirs.append(p if p.is_absolute() else ctx.buildfile_dir / p)
    proc = buildfile.processor
    base = processor_base(proc)
    for root in ctx.rootdirs:
        for sub in SEARCH_SUBDIRS:
            dirs.append(root / sub.format(proc=proc, base=base))
    if ctx.sysroot is not None:
        for sub in SEARCH_SUBDIRS:
            dirs.append(ctx.sysroot / sub.format(proc=proc, base=base))
    return dirs


def resolve_host(entry: Entry, buildfile: Buildfile, ctx: CheckContext):
    """Resolve an entry's host file.

    Returns (path, complete) where path is the found Path or None, and
    complete is True when the check is conclusive (absolute host path, or
    a sysroot was given so all search locations were tried). When the
    check is incomplete (relative path, no sysroot) a missing file is NOT
    reported — the linter cannot know where mkifs would find it. (-r
    rootdirs are searched before the sysroot but do not by themselves
    make the check conclusive.)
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
    """E003 unknown attribute, E004 invalid value (except virtual),
    W020 compress=1 (ZLIB, image not bootable)."""
    out: list[Finding] = []
    for entry in buildfile.entries:
        for attr in entry.attrs:
            if attr.name not in KNOWN_ATTRIBUTES:
                if attr.name in REMOVED_ATTRIBUTES:
                    out.append(Finding(
                        "E003", "error", attr.line,
                        f"Unknown attribute '[{attr.raw}]': {REMOVED_ATTRIBUTES[attr.name]}",
                        "Remove it; the 8.0 mkifs attribute list has "
                        "no 'data' attribute.",
                    ))
                else:
                    out.append(Finding(
                        "E003", "error", attr.line,
                        f"Unknown attribute '[{attr.raw}]' (not in the "
                        f"mkifs 8.0 attribute list).",
                        "Check the spelling against the SDP 8.0 mkifs "
                        "docs.",
                    ))
                continue
            kind, validator, _note = KNOWN_ATTRIBUTES[attr.name]
            if kind == "bool" and attr.value is not None:
                out.append(Finding(
                    "E004", "error", attr.line,
                    f"Boolean attribute '[{attr.raw}]' must not take a value.",
                    f"Write [+{attr.name}] or [-{attr.name}].",
                ))
            elif kind == "bool-or-value":
                # [+compress]/[-compress]/[compress] carry no value and
                # are fine; [compress=N] must validate (N in 1,2,3).
                if attr.value:
                    if not validator(attr.value):
                        out.append(Finding(
                            "E004", "error", attr.line,
                            f"Invalid value for '[{attr.raw}]'.",
                            _value_hint(attr.name),
                        ))
                    elif attr.name == "compress" and attr.value == "1":
                        out.append(Finding(
                            "W020", "warning", attr.line,
                            "compress=1 selects ZLIB compression; the "
                            "resulting image is not bootable.",
                            "Use compress=2 (LZO) or compress=3 (UCL8) "
                            "for a bootable image.",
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
        "perms": "Use an octal mode (e.g. 0755), a symbolic mode "
                 "(e.g. a+xr), or '*' (host file mode).",
        "dperms": "Use an octal mode (e.g. 0755), a symbolic mode, "
                  "or '*' (host file mode).",
        "uid": "Use a number or '*' (take the uid from the host file).",
        "gid": "Use a number or '*' (take the gid from the host file).",
        "type": "Allowed types: link, fifo, file, dir.",
        "sha256": "Use exactly 64 hexadecimal digits.",
        "sha512": "Use exactly 128 hexadecimal digits.",
        "ifs_csa": "Use ifs_csa=none or ifs_csa=crc32c.",
        "autoso": "Use autoso=none, autoso=list or autoso=add "
                  "(n/l/a abbreviations allowed).",
        "mtime": "Use mtime=* or mtime=YYYY-MM-DD-HH:MM:SS (UTC).",
        "cksum": "Use a plain number.",
        "compress": "Use [+compress]/[-compress] or compress=1, 2 or 3 "
                    "(1=ZLIB not bootable, 2=LZO, 3=UCL8).",
        "image": "Use an addr_space_spec: [start][-end][,maxsize]"
                 "[=totalsize][%align], e.g. image=0x1400000,16m or "
                 "image=0x10800000%4096.",
        "ram": "Use an addr_space_spec: [start][-end][,maxsize]"
               "[=totalsize][%align], e.g. ram=0x10000000,64m.",
        "chain": "Use a single address, e.g. chain=0x10000000.",
        "phys_align": "Use phys_align=size[,group], e.g. phys_align=4k.",
        "pagesizes": "Use pagesizes=size[,size]..., e.g. pagesizes=4k,2m.",
    }
    return hints.get(name, "Check the mkifs docs for this attribute.")


def _rule_virtual(buildfile: Buildfile) -> list[Finding]:
    """E016 unknown CPU/bootfile in [virtual=...], or a bootfile that
    does not support the named CPU (8.0 table)."""
    out: list[Finding] = []
    for entry in buildfile.entries:
        for attr in entry.attrs:
            if attr.name != "virtual" or not attr.value:
                continue
            head = attr.value.split(None, 1)[0]
            # CPU and bootfile may be separated by "," or "/".
            parts = re.split(r"[,/]", head)
            if len(parts) == 1:
                cpu, boot = None, parts[0]
            elif len(parts) == 2:
                cpu, boot = parts
            else:
                out.append(Finding(
                    "E016", "error", attr.line,
                    f"Malformed [virtual={attr.value}]: expected "
                    f"[cpu{{,|/}}]bootfile.",
                    "Example: [virtual=x86_64,multiboot] or "
                    "[virtual=aarch64le/elf].",
                ))
                continue
            cpu_known = cpu is None or cpu in KNOWN_CPUS
            if not cpu_known:
                out.append(Finding(
                    "E016", "error", attr.line,
                    f"Unknown CPU '{cpu}' in [virtual={attr.value}].",
                    f"CPUs in SDP 8.0: {', '.join(sorted(KNOWN_CPUS))}.",
                ))
            boot = boot[:-5] if boot.endswith(".boot") else boot
            boot_known = boot in KNOWN_BOOTFILES
            if not boot_known:
                out.append(Finding(
                    "E016", "error", attr.line,
                    f"Unknown bootfile '{boot}' in [virtual={attr.value}].",
                    f"Bootfiles in the 8.0 docs: "
                    f"{', '.join(sorted(KNOWN_BOOTFILES))}.",
                ))
            if cpu_known and boot_known:
                # No CPU named -> mkifs uses the default CPU.
                effective_cpu = cpu if cpu is not None else DEFAULT_CPU
                if effective_cpu not in BOOTFILE_CPUS[boot]:
                    out.append(Finding(
                        "E016", "error", attr.line,
                        f"Bootfile '{boot}' does not support CPU "
                        f"'{effective_cpu}' in [virtual={attr.value}].",
                        f"'{boot}' supports: "
                        f"{', '.join(sorted(BOOTFILE_CPUS[boot]))} "
                        f"(SDP 8.0 bootfile table).",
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
    """W010 no bootstrap; E011 bootstrap position and order."""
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
    # The bootfile must be the first file specification (sticky-only
    # attribute lines before it, e.g. [image=...], are fine).
    file_entries = [e for e in buildfile.entries if not e.sticky_only]
    for entry in bootstraps:
        if file_entries and entry is not file_entries[0]:
            out.append(Finding(
                "E011", "error", entry.lineno,
                "Bootstrap section is not the first file entry.",
                "QNX docs: the bootfile must be the first file "
                "specification in the buildfile; move the "
                "[virtual=...] entry above the other file entries.",
            ))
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
                                "Known modifiers: argv0=, cpu=, +|-critical, "
                                "+|-external, pri=, sched_aps=, "
                                "+|-session.",
                            ))
                    elif "=" in token:
                        name, value = token.split("=", 1)
                        if name not in SCRIPT_MODIFIERS or SCRIPT_MODIFIERS[name][0] != "value":
                            out.append(Finding(
                                "E012", "error", lineno,
                                f"Unknown script modifier '[{token}]'.",
                                "Known modifiers: argv0=, cpu=, +|-critical, "
                                "+|-external, pri=, sched_aps=, "
                                "+|-session.",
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
            # waitfor / reopen arity and their numeric timeouts.
            # waitfor file [timeout]; reopen [device [wait_time]].
            cmd = words[0]
            if cmd == "waitfor":
                if len(words) > 3:
                    out.append(Finding(
                        "E012", "error", lineno,
                        "waitfor takes a file and an optional timeout.",
                        "Use e.g. 'waitfor /dev/ser1 4'.",
                    ))
                elif len(words) == 3 and not re.match(
                    r"^[0-9]+(\.[0-9])?$", words[2]
                ):
                    out.append(Finding(
                        "E012", "error", lineno,
                        f"waitfor timeout '{words[2]}' is not a number.",
                        "Use e.g. 'waitfor /dev/ser1 4' (one decimal place "
                        "at most; default 5.0).",
                    ))
            if cmd == "reopen":
                if len(words) > 3:
                    out.append(Finding(
                        "E012", "error", lineno,
                        "reopen takes at most a device and a wait time.",
                        "Use 'reopen', 'reopen /dev/console' or "
                        "'reopen /dev/console 5.0'.",
                    ))
                elif len(words) == 3 and not re.match(
                    r"^[0-9]+(\.[0-9])?$", words[2]
                ):
                    out.append(Finding(
                        "E012", "error", lineno,
                        f"reopen wait time '{words[2]}' is not a number.",
                        "Use e.g. 'reopen /dev/console 5.0' (one decimal "
                        "place at most).",
                    ))
    return out


# ---------------------------------------------------------------------------
# File-list checks
# ---------------------------------------------------------------------------

def _has_dupignore(entry: Entry) -> bool:
    attr = entry.effective_attrs.get("dupignore")
    return attr is not None and attr.sign != "-"


def _rule_duplicates(buildfile: Buildfile) -> list[Finding]:
    """E013 duplicate target path. mkifs reports an error and exits on
    a duplicate unless [+dupignore] is set (mkqnximage enables it
    globally at the top of its buildfiles). Repeated [+include] of the
    same file is ignored by mkifs, not an error."""
    out: list[Finding] = []
    seen: dict[str, Entry] = {}
    for entry in buildfile.entries:
        if entry.sticky_only or entry.target is None or entry.is_include:
            continue
        target = entry.effective_target()
        if target is None:
            continue
        first = seen.get(target)
        if first is not None:
            if not (_has_dupignore(first) or _has_dupignore(entry)):
                out.append(Finding(
                    "E013", "error", entry.lineno,
                    f"Duplicate target path '{target}' (first seen on "
                    f"line {first.lineno}).",
                    "mkifs reports an error and exits on duplicate "
                    "targets. Give each entry a unique target, or set "
                    "[+dupignore] if the duplicate is intentional.",
                ))
        else:
            seen[target] = entry
    return out


def _rule_host_files(buildfile: Buildfile, ctx: CheckContext) -> list[Finding]:
    out: list[Finding] = []
    for entry in buildfile.entries:
        if entry.sticky_only or entry.host is None or entry.inline is not None:
            continue
        if entry.is_include:
            # [+include] files are searched relative to the CWD, the
            # search attributes and boot/build dirs — not the sysroot
            # binary paths — so E014 would false-positive here.
            continue
        if entry.file_type in ("link", "dir"):
            continue
        path, complete = resolve_host(entry, buildfile, ctx)
        if path is None and complete and not entry.is_optional:
            out.append(Finding(
                "E014", "error", entry.lineno,
                f"Host file '{entry.host}' not found.",
                "Add the file, fix the path, use a [search=...] directory, "
                "pass --root/--sysroot, or mark the entry [+optional] if "
                "it may be absent.",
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


def _rule_physical(buildfile: Buildfile) -> list[Finding]:
    """W019 [physical=...] is not implemented in SDP 8.0."""
    out: list[Finding] = []
    for entry in buildfile.entries:
        for attr in entry.attrs:
            if attr.name == "physical":
                out.append(Finding(
                    "W019", "warning", attr.line,
                    "[physical=...] is not implemented in SDP 8.0.",
                    "The 8.0 mkifs docs say to use [virtual=...] "
                    "instead.",
                ))
    return out


def _rule_optional_bootstrap(buildfile: Buildfile) -> list[Finding]:
    """E017 [+optional] is forbidden for bootstrap executables."""
    out: list[Finding] = []
    for entry in buildfile.entries:
        if entry.sticky_only:
            continue
        own_names = {attr.name for attr in entry.attrs}
        if own_names & {"virtual", "physical"} and entry.is_optional:
            out.append(Finding(
                "E017", "error", entry.lineno,
                "[+optional] is not allowed for bootstrap executables.",
                "Remove [+optional] from the bootstrap entry; the "
                "bootstrap must always be present.",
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
    findings += _rule_physical(buildfile)
    findings += _rule_optional_bootstrap(buildfile)
    findings += _rule_no_script(buildfile)
    findings += _rule_image_size(buildfile, ctx)
    findings.sort(key=lambda f: (f.line, f.rule))
    return findings
