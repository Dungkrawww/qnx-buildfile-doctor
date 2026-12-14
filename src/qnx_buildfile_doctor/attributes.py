"""mkifs attribute catalog for qnx-buildfile-doctor.

Source of truth: the QNX Neutrino 8.0 "mkifs" Utilities Reference
(https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/m/mkifs.html
— fetched 2026-12-03) plus the SDP 8.0.0.00141 target installed at
``~/qnx800`` (used to cross-check the CPU/bootfile table and the host
search paths).

VERIFICATION STATUS
-------------------
Every entry in KNOWN_ATTRIBUTES (39 attributes) is VERIFIED against the
8.0 mkifs docs. Known 6.x-only attribute deliberately NOT in the 8.0
list: ``data`` (e.g. ``[data=copy]``) — it appears in 6.x-era examples
but is absent from the 8.0 mkifs attribute list, so it is flagged
unknown with a hint. ``data`` remains absent in 8.0.

Value validators encode the grammars the 8.0 docs state (including the
``addr_space_spec`` grammar for ``image``/``ram`` and the exact
``mtime`` format). Where the docs give no formal grammar (e.g.
``linker`` specs), the validator accepts any non-empty value.

Kinds: "bool"          -> [+name] / [-name]
        "value"         -> [name=value]   (no spaces around "=")
        "bool-or-value" -> [+name] / [-name] / [name=value]  (compress)
A leading "?" makes an attribute conditional (?+name / ?name=value).
"""

from __future__ import annotations

import re

# ---------------------------------------------------------------------------
# Value validators. Each returns True when the value looks acceptable.
# ---------------------------------------------------------------------------

_HEX = re.compile(r"^(0x)?[0-9a-fA-F]+$")
_HEX64 = re.compile(r"^[0-9a-fA-F]{64}$")
_HEX128 = re.compile(r"^[0-9a-fA-F]{128}$")
_OCTAL = re.compile(r"^0?[0-7]{3,4}$")
# Symbolic mode strings, e.g. "a+xr", "u=rwx,go=rx", "a-x". The docs say
# multiple symbolic mode strings may be given, separated by commas.
_SYMBOLIC_PERM = re.compile(
    r"^[ugoa]*[+-=][rwxXstugo]*([,][ugoa]*[+-=][rwxXstugo]*)*$"
)
_NUMBER = re.compile(r"^[0-9]+$")
_ID_SPEC = re.compile(r"^(\*|[0-9]+)$")
# A number in an addr_space_spec: hex or decimal, optional k/m/g suffix.
_NUM = r"(?:0x[0-9a-fA-F]+|[0-9]+)[kKmMgG]?"
# addr_space_spec (8.0 docs): [start][-end][,maxsize][=totalsize][%align]
_ADDR_SPACE = re.compile(
    rf"^({_NUM})?(-{_NUM})?(,{_NUM})?(={_NUM})?(%{_NUM})?$"
)
_CHAIN = re.compile(rf"^{_NUM}$")
_SIZE = r"[0-9]+[kKmMgG]?"
_PHYS_ALIGN = re.compile(rf"^{_SIZE}(,[^,]+)?$")
_PAGESIZES = re.compile(rf"^{_SIZE}(,{_SIZE})*$")
_MTIME = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})-(\d{2}):(\d{2}):(\d{2})$"
)


def _is_perms(value: str) -> bool:
    # "*" is the documented default (take the mode from the host file).
    return value == "*" or bool(
        _OCTAL.match(value) or _SYMBOLIC_PERM.match(value)
    )


def _is_id(value: str) -> bool:
    return bool(_ID_SPEC.match(value))


def _is_type(value: str) -> bool:
    # VERIFIED (mkifs 8.0, "type attribute"): link, fifo, file, dir.
    return value in ("link", "fifo", "file", "dir")


def _is_virtual(value: str) -> bool:
    # virtual=[cpu_name{,|/}]bootfile_name [filter_args]
    # cpu_name is optional; bootfile_name is mandatory. The separator
    # between CPU and bootfile may be a comma or a slash. A value
    # containing a space must be quoted in the buildfile (the parser
    # strips quotes).
    parts = value.split(None, 1)
    head = parts[0]
    segments = re.split(r"[,/]", head)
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
    if boot not in KNOWN_BOOTFILES:
        return False
    # Each bootfile only supports certain CPUs (8.0 table). When no CPU
    # is named, mkifs uses the default CPU (x86_64).
    effective_cpu = cpu if cpu is not None else DEFAULT_CPU
    return effective_cpu in BOOTFILE_CPUS[boot]


def _is_compress(value: str) -> bool:
    # Two forms (8.0 docs): boolean [+|-compress] and compress={1,2,3}
    # (1=ZLIB, image not bootable; 2=LZO; 3=UCL8). The boolean form is
    # handled by the caller; here only the value form is validated.
    return value in ("1", "2", "3")


def _is_sha256(value: str) -> bool:
    return bool(_HEX64.match(value))


def _is_sha512(value: str) -> bool:
    return bool(_HEX128.match(value))


def _is_ifs_csa(value: str) -> bool:
    return value in ("none", "crc32c")


def _is_autoso(value: str) -> bool:
    # autoso={n[one]|l[ist]|a[dd]} — abbreviations are allowed.
    return value in ("n", "none", "l", "list", "a", "add")


def _is_addr_space(value: str) -> bool:
    # [start][-end][,maxsize][=totalsize][%align]; at least one
    # component is required and the value must be non-empty.
    if not value:
        return False
    match = _ADDR_SPACE.match(value)
    return bool(match) and any(match.groups())


def _is_chain(value: str) -> bool:
    # chain takes a single address only (no range, no extra components).
    return bool(_CHAIN.match(value))


def _is_cksum(value: str) -> bool:
    return bool(_NUMBER.match(value))


def _is_mtime(value: str) -> bool:
    # mtime is "*" (host file time) or YYYY-MM-DD-HH:MM:SS in UTC,
    # all six elements required (8.0 docs).
    if value == "*":
        return True
    match = _MTIME.match(value)
    if not match:
        return False
    _year, month, day, hour, minute, second = (
        int(part) for part in match.groups()
    )
    return (
        1 <= month <= 12
        and 1 <= day <= 31
        and 0 <= hour <= 23
        and 0 <= minute <= 59
        and 0 <= second <= 59
    )


def _is_phys_align(value: str) -> bool:
    # phys_align=size[,group]; size is an integer with optional
    # k/m/g suffix.
    return bool(_PHYS_ALIGN.match(value))


def _is_pagesizes(value: str) -> bool:
    # pagesizes=size[,size]...; each size an integer with optional
    # k/m/g suffix.
    return bool(_PAGESIZES.match(value))


def _is_any(value: str) -> bool:
    return value != ""


# ---------------------------------------------------------------------------
# Catalogs verified against the 8.0 mkifs docs.
# ---------------------------------------------------------------------------

#: CPUs in SDP 8.0. (x86 and armle-v7 existed in 7.1, not in 8.0.)
KNOWN_CPUS = frozenset({"x86_64", "aarch64le"})

#: Bootfiles named in the 8.0 "virtual attribute" table (without ".boot").
KNOWN_BOOTFILES = frozenset(
    {"binary", "bios", "elf", "kpi", "multiboot", "raw", "srec", "uefi"}
)

#: CPUs each bootfile supports (8.0 "virtual attribute" table).
BOOTFILE_CPUS = {
    "binary": frozenset({"aarch64le", "x86_64"}),
    "bios": frozenset({"x86_64"}),
    "elf": frozenset({"aarch64le", "x86_64"}),
    "kpi": frozenset({"x86_64"}),
    "multiboot": frozenset({"x86_64"}),
    "raw": frozenset({"aarch64le"}),
    "srec": frozenset({"aarch64le", "x86_64"}),
    "uefi": frozenset({"x86_64"}),
}

#: name -> (kind, validator, note). "bool" attributes take no value;
#: "value" attributes take one; "bool-or-value" takes either form.
#: The validator is only called when a value is present.
KNOWN_ATTRIBUTES = {
    # Boolean attributes (8.0 list).
    "autolink": ("bool", None, "Link the file automatically at boot."),
    "big_pages": ("bool", None, ""),
    "bigendian": ("bool", None, ""),
    "dupignore": ("bool", None, "Ignore duplicate target paths "
                  "(without it, mkifs errors and exits)."),
    "followlink": ("bool", None, ""),
    "include": ("bool", None, "Include another buildfile in place."),
    "keeplinked": ("bool", None, "Keep a .sym file for the binary."),
    "optional": ("bool", None, "Skip silently if the host file is missing. "
                 "Not allowed for bootstrap executables."),
    "page_align": ("bool", None, ""),
    "raw": ("bool", None, "Do not strip debug/usage info from the file."),
    "script": ("bool", None, "The file is a procnto startup script."),
    # Value attributes (8.0 list).
    "autoso": ("value", _is_autoso, "autoso={n[one]|l[ist]|a[dd]}."),
    "cd": ("value", _is_any, "Change directory: cd=pathname."),
    "chain": ("value", _is_chain, "chain=addr (single address)."),
    "cksum": ("value", _is_cksum, "cksum=number."),
    "compress": ("bool-or-value", _is_compress,
                 "[+|-compress] or compress={1,2,3} "
                 "(1=ZLIB not bootable, 2=LZO, 3=UCL8)."),
    "dperms": ("value", _is_perms, "Default perms for directories created "
               "(octal, symbolic, or *)."),
    "drop": ("value", _is_any, "drop=[pattern]."),
    "filter": ("value", _is_any, "filter=filter_spec."),
    "gid": ("value", _is_id, "Group id: number or *."),
    "ifs_csa": ("value", _is_ifs_csa, "ifs_csa={none|crc32c}."),
    "image": ("value", _is_addr_space,
              "image=addr_space_spec: [start][-end][,maxsize]"
              "[=totalsize][%align], k/m/g suffixes allowed."),
    "keepsection": ("value", _is_any, "keepsection=section_list."),
    "linker": ("value", _is_any, "linker= spec; precise grammar UNVERIFIED."),
    "module": ("value", _is_any, "module=module_name, e.g. module=aps."),
    "mount": ("value", _is_any, "mount=mountpoint."),
    "mtime": ("value", _is_mtime,
              "mtime=* or YYYY-MM-DD-HH:MM:SS (UTC)."),
    "pagesizes": ("value", _is_pagesizes, "pagesizes=size[,size]... "
                  "(k/m/g suffixes allowed)."),
    "perms": ("value", _is_perms, "Octal (0666), symbolic (a+xr), or *."),
    "phys_align": ("value", _is_phys_align, "phys_align=size[,group]."),
    "physical": ("value", _is_any, "physical=boot_spec; not implemented "
                 "in SDP 8.0; use virtual."),
    "prefix": ("value", _is_any, "prefix=prefix_spec (target path prefix)."),
    "ram": ("value", _is_addr_space,
            "ram=addr_space_spec: [start][-end][,maxsize]"
            "[=totalsize][%align], k/m/g suffixes allowed."),
    "search": ("value", _is_any, "search=path:path:... (host search dirs)."),
    "sha256": ("value", _is_sha256, "sha256=64 hex digits."),
    "sha512": ("value", _is_sha512, "sha512=128 hex digits."),
    "type": ("value", _is_type, "link | fifo | file | dir."),
    "uid": ("value", _is_id, "User id: number or *."),
    "virtual": ("value", _is_virtual, "[cpu{,|/}]bootfile [filter args]."),
}

#: Attributes seen in 6.x-era examples that are NOT in the 8.0 list.
#: Flagged as unknown (E003) with a specific hint.
REMOVED_ATTRIBUTES = {
    "data": "was valid in QNX 6.x buildfiles ([data=copy]) but is absent "
    "from the 8.0 mkifs attribute list.",
}

#: Script modifiers, VERIFIED from the 8.0 mkifs "Script files" section.
#: name -> (kind, validator). Boolean modifiers accept + / -.
#: The 8.0 modifier list is non-exhaustive (it starts with "include");
#: sched_aps is kept because APS is a real 8.0 concept, pending
#: confirmation against the APS docs.
SCRIPT_MODIFIERS = {
    "argv0": ("value", _is_any),
    "cpu": ("value", lambda v: v == "*" or bool(_NUMBER.match(v))),
    "critical": ("bool", None),
    "external": ("bool", None),
    # pri=priority[sched]: f = FIFO, r = round-robin, o = other.
    "pri": ("value", lambda v: bool(re.match(r"^[0-9]+[fro]?$", v))),
    "sched_aps": ("value", _is_any),
    "session": ("bool", None),
}

#: Internal script commands recognised by procnto (8.0 mkifs docs).
SCRIPT_COMMANDS = frozenset(
    {"display_msg", "procmgr_symlink", "reopen", "waitfor"}
)

#: Default CPU when no virtual attribute and no PROCESSOR env var (8.0 docs).
DEFAULT_CPU = "x86_64"

#: Default target prefix for bare host paths (mkifs "prefix" attribute).
#: The docs state the default prefix as "proc/boot"; the absolute form
#: is used here because it is the path inside the image, consistent
#: with Entry.effective_target().
DEFAULT_PREFIX = "/proc/boot"
