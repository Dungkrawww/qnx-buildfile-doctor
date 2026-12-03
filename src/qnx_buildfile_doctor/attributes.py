"""mkifs attribute catalog for qnx-buildfile-doctor.

Source of truth: the public QNX Neutrino 7.1 "mkifs" Utilities Reference
(https://www.qnx.com/developers/docs/7.1/com.qnx.doc.neutrino.utilities/topic/m/mkifs.html
— fetched 2026-12-03) and the 7.1 "Buildfile syntax" guide.

VERIFICATION STATUS
-------------------
Every entry in KNOWN_ATTRIBUTES is VERIFIED against those public 7.1 docs.
Two caveats, stated honestly:

1. The catalog is the 7.1 list. QNX SDP 8.0 may add, rename or drop
   attributes; the 8.0 mkifs page could not be read from the public docs
   index during kickoff, and the SDP 8.0 docs ship inside the SDP itself
   (needs a myQNX account + licence). Any attribute that is valid in 8.0
   but absent from the 7.1 list will be reported as unknown (E003) until
   the catalog is re-verified against the installed SDP 8.0 docs.
   Known 6.x-only attribute deliberately NOT in the 7.1 list: ``data``
   (e.g. ``[data=copy]``) — it appears in 6.x-era examples but is absent
   from the 7.1 mkifs attribute list, so it is flagged unknown with a
   hint. If SDP 8.0 still accepts it, the catalog needs an update.

2. Value validators below encode only what the 7.1 docs state. Where the
   docs give examples but no formal grammar (e.g. ``image``/``ram``
   address-space specs, ``linker`` specs), the validator accepts the
   documented shape loosely and the rule is marked UNVERIFIED-precise
   in docs/rules.md.

Kinds: "bool"  -> [+name] / [-name]
        "value" -> [name=value]   (no spaces around "=")
A leading "?" makes an attribute conditional (?+name / ?name=value).
"""

from __future__ import annotations

import re

# ---------------------------------------------------------------------------
# Value validators. Each returns True when the value looks acceptable.
# ---------------------------------------------------------------------------

_HEX = re.compile(r"^(0x)?[0-9a-fA-F]+$")
_HEX64 = re.compile(r"^[0-9a-fA-F]{64}$")
_OCTAL = re.compile(r"^0?[0-7]{3,4}$")
# Symbolic mode strings, e.g. "a+xr", "u=rwx,go=rx", "a-x". The docs say
# multiple symbolic mode strings may be given, separated by commas.
_SYMBOLIC_PERM = re.compile(
    r"^[ugoa]*[+-=][rwxXstugo]*([,][ugoa]*[+-=][rwxXstugo]*)*$"
)
_NUMBER = re.compile(r"^[0-9]+$")
_ID_SPEC = re.compile(r"^(\*|[0-9]+)$")
# Address-space specs, e.g. "0x10800000". The docs show plain hex addresses;
# a range form is also seen in the wild, so accept "0xA-0xB" too (UNVERIFIED).
_ADDR_SPEC = re.compile(
    r"^(0x[0-9a-fA-F]+)(-(0x[0-9a-fA-F]+))?$"
)


def _is_perms(value: str) -> bool:
    return bool(_OCTAL.match(value) or _SYMBOLIC_PERM.match(value))


def _is_id(value: str) -> bool:
    return bool(_ID_SPEC.match(value))


def _is_type(value: str) -> bool:
    # VERIFIED (mkifs 7.1, "type attribute"): link, fifo, file, dir.
    return value in ("link", "fifo", "file", "dir")


def _is_virtual(value: str) -> bool:
    # virtual=[cpu_name,]bootfile_name [filter_args]
    # cpu_name is optional; bootfile_name is mandatory. A value containing
    # a space must be quoted in the buildfile (the parser strips quotes).
    parts = value.split(None, 1)
    head = parts[0]
    segments = head.split(",")
    if len(segments) == 1:
        cpu, boot = None, segments[0]
    elif len(segments) == 2:
        cpu, boot = segments
    else:
        return False
    if cpu is not None and cpu not in KNOWN_CPUS:
        return False
    # bootfile name may be given with or without the ".boot" suffix.
    boot = boot[:-5] if boot.endswith(".boot") else boot
    return boot in KNOWN_BOOTFILES


def _is_compress(value: str) -> bool:
    # Sample buildfiles show [compress=3]; the attribute list shows bare
    # "compress". Accept bare (handled by caller) or a level 0-9.
    return value == "" or bool(re.match(r"^[0-9]$", value))


def _is_sha256(value: str) -> bool:
    return bool(_HEX64.match(value))


def _is_cksum(value: str) -> bool:
    return bool(_NUMBER.match(value))


def _is_mtime(value: str) -> bool:
    # mtime accepts a date/time spec; accept anything non-empty here and
    # let the precise format stay UNVERIFIED (see docs/rules.md).
    return value != ""


def _is_any(value: str) -> bool:
    return value != ""


# ---------------------------------------------------------------------------
# Catalogs verified against the 7.1 mkifs docs.
# ---------------------------------------------------------------------------

#: CPUs named in the 7.1 "virtual attribute" bootfile table.
KNOWN_CPUS = frozenset({"x86_64", "x86", "aarch64le", "armle-v7"})

#: Bootfiles named in the 7.1 "virtual attribute" table (without ".boot").
KNOWN_BOOTFILES = frozenset(
    {"binary", "bios", "elf", "kpi", "multiboot", "raw", "srec", "uefi"}
)

#: name -> (kind, validator, note). "bool" attributes take no value;
#: "value" attributes take one. The validator is only called for "value".
KNOWN_ATTRIBUTES = {
    # Boolean attributes (7.1 list).
    "autolink": ("bool", None, "Link the file automatically at boot."),
    "big_pages": ("bool", None, ""),
    "bigendian": ("bool", None, ""),
    "followlink": ("bool", None, ""),
    "include": ("bool", None, ""),
    "keeplinked": ("bool", None, "Keep a .sym file for the binary."),
    "optional": ("bool", None, "Skip silently if the host file is missing."),
    "page_align": ("bool", None, ""),
    "raw": ("bool", None, "Do not strip debug/usage info from the file."),
    "script": ("bool", None, "The file is a procnto startup script."),
    # Value attributes (7.1 list).
    "autoso": ("value", _is_any, ""),
    "cd": ("value", _is_any, "Change directory: cd=pathname."),
    "chain": ("value", _ADDR_SPEC.match, "chain=addr (hex address)."),
    "cksum": ("value", _is_cksum, "cksum=number."),
    "compress": ("value", _is_compress, "Bare or compress=0..9 (sample shows 3)."),
    "dperms": ("value", _is_perms, "Default perms for directories created."),
    "drop": ("value", _is_any, "drop=[pattern]."),
    "filter": ("value", _is_any, "filter=filter_spec."),
    "gid": ("value", _is_id, "Group id: number or *."),
    "image": ("value", _ADDR_SPEC.match, "image=addr (hex); exact range form UNVERIFIED."),
    "keepsection": ("value", _is_any, "keepsection=section_list."),
    "linker": ("value", _is_any, "linker= spec; precise grammar UNVERIFIED."),
    "module": ("value", _is_any, "module=module_name, e.g. module=aps."),
    "mount": ("value", _is_any, "mount=mountpoint."),
    "mtime": ("value", _is_mtime, "mtime=time_spec; precise format UNVERIFIED."),
    "pagesizes": ("value", _is_any, "pagesizes=size[,size]..."),
    "perms": ("value", _is_perms, "Octal (0666) or symbolic (a+xr), comma-separated."),
    "phys_align": ("value", _is_any, "phys_align=size."),
    "physical": ("value", _is_any, "physical=boot_spec; precise grammar UNVERIFIED."),
    "prefix": ("value", _is_any, "prefix=prefix_spec (target path prefix)."),
    "ram": ("value", _ADDR_SPEC.match, "ram=addr (hex); exact range form UNVERIFIED."),
    "search": ("value", _is_any, "search=path:path:... (host search dirs)."),
    "sha256": ("value", _is_sha256, "sha256=64 hex digits."),
    "type": ("value", _is_type, "link | fifo | file | dir."),
    "uid": ("value", _is_id, "User id: number or *."),
    "virtual": ("value", _is_virtual, "[cpu,]bootfile [filter args]."),
}

#: Attributes seen in 6.x-era examples that are NOT in the 7.1 list.
#: Flagged as unknown (E003) with a specific hint.
REMOVED_ATTRIBUTES = {
    "data": "was valid in QNX 6.x buildfiles ([data=copy]) but is absent "
    "from the 7.1 mkifs attribute list; if SDP 8.0 still accepts it, "
    "update the catalog.",
}

#: Script modifiers, VERIFIED from the 7.1 mkifs "Script files" section.
#: name -> (kind, validator). Boolean modifiers accept + / -.
SCRIPT_MODIFIERS = {
    "argv0": ("value", _is_any),
    "cpu": ("value", lambda v: v == "*" or bool(_NUMBER.match(v))),
    "external": ("bool", None),
    # pri=priority[sched]: f = FIFO, r = round-robin, o = other.
    "pri": ("value", lambda v: bool(re.match(r"^[0-9]+[fro]?$", v))),
    "sched_aps": ("value", _is_any),
    "session": ("bool", None),
}

#: Internal script commands recognised by procnto (7.1 mkifs docs).
SCRIPT_COMMANDS = frozenset(
    {"display_msg", "procmgr_symlink", "reopen", "waitfor"}
)

#: Default CPU when no virtual attribute and no PROCESSOR env var (7.1 docs).
DEFAULT_CPU = "x86_64"

#: Default target prefix for bare host paths (mkifs "prefix" attribute).
DEFAULT_PREFIX = "/proc/boot"
