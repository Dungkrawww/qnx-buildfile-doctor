# Rule catalog — qnx-buildfile-doctor 0.1.0

Every rule has a stable id. Severity: **error** (exit 1) or **warning**
(exit 0 unless `--strict`).

## Verification status

* **VERIFIED-7.1** — the behaviour is stated in the public QNX Neutrino
  7.1 docs (mkifs Utilities Reference and/or the "Buildfile syntax"
  guide), fetched 2026-12-03.
* **VERIFIED-SAMPLE** — shown in a sample buildfile in the QNX docs.
* **UNVERIFIED-SDP8** — the rule encodes a judgement that still needs
  confirmation against the SDP 8.0 docs (which ship inside the SDP;
  see NOTES.md) or against a real `mkifs` run.

## Parser / grammar rules

| Rule | Sev | What it checks | Status |
|---|---|---|---|
| E001 | error | Unterminated inline file (`{` with no `}`), unterminated `[` bracket, malformed attribute token | VERIFIED-7.1 |
| E002 | error | Attributes split across two bracket groups on one line (`[uid=5] [gid=5]`) | VERIFIED-7.1 |
| E003 | error | Unknown attribute name (not in the mkifs 7.1 list); `data` gets a specific hint (valid in 6.x, absent in 7.1) | VERIFIED-7.1 |
| E004 | error | Invalid value for a known attribute (perms format, uid/gid, type, sha256, compress level, hex addresses…) | VERIFIED-7.1 (value formats); `image`/`ram` range form UNVERIFIED-SDP8 |
| E005 | error | Space around `=` inside an attribute (`[uid = 5]`) | VERIFIED-7.1 |
| W001 | warning | `#` glued to the preceding token (`libc.so# comment`); exact mkifs behaviour for a glued `#` is UNVERIFIED-SDP8 | VERIFIED-7.1 (space required) |
| W002 | warning | Content on the same line as an inline file's opening/closing brace | VERIFIED-7.1 |

## Structure rules

| Rule | Sev | What it checks | Status |
|---|---|---|---|
| W010 | warning | No bootstrap section (no `[virtual=...]` / `[physical=...]`) — image cannot boot | VERIFIED-7.1 (sections optional, but a bootable image needs one) |
| E011 | error | Bootstrap order: first executable must be `startup-*`, last must be `procnto` | VERIFIED-7.1 |
| E012 | error | Startup script: unsupported shell features (`>`, `\|`, `&&`, `\|\|`, `$(`, backtick, `;`, control words, wildcards), unknown/bad script modifiers (`argv0`, `cpu`, `external`, `pri`, `sched_aps`, `session`), bad `waitfor` timeout, `reopen` arity, misplaced `&` | VERIFIED-7.1 |
| W013 | warning | Duplicate target path in the image | UNVERIFIED-SDP8 (whether mkifs errors on duplicates) |
| E014 | error | Referenced host file not found (absolute paths always checked; relative paths only when `--sysroot` is given, otherwise the check is inconclusive and skipped) | VERIFIED-7.1 (search order) |
| W014 | warning | World-writable permissions (`perms` with other-write) | Judgement call (not in the docs) |
| W015 | warning | setuid/setgid bits set | Judgement call (not in the docs) |
| W016 | warning | `[type=link]` for `ldqnx.so.2` — docs recommend `procmgr_symlink` in the script instead | VERIFIED-7.1 |
| E016 | error | Unknown CPU or bootfile in `[virtual=...]` (CPUs: x86_64, x86, aarch64le, armle-v7; bootfiles: binary, bios, elf, kpi, multiboot, raw, srec, uefi) | VERIFIED-7.1 |
| W017 | warning | Bootstrap present but no `[+script]` section | Judgement call |
| W018 | warning | Estimated image size exceeds `--max-image-size` (opt-in) | Judgement call |

## Planned rules (not implemented in 0.1.0)

* **R-lib-deps** — for each host ELF binary, read `DT_NEEDED` (via
  `readelf` or an ELF parser) and check every needed `.so` is in the
  image or in a `lib/` entry. Needs a real sysroot with ELF files to
  test; placeholder sysroot files are empty.
* **R-script-cmd-exists** — every command run by the `[+script]`
  section should be in the image or on a filesystem started earlier.
  Currently skipped: too easy to false-positive (commands can come from
  a mounted filesystem).
* **R-image-ram-overlap** — `[image=...]` / `[ram=...]` ranges must not
  overlap. Needs the exact `addr_space_spec` grammar from the SDP 8.0
  docs (UNVERIFIED-SDP8).
* **R-compress-level** — confirm the accepted `compress` level range
  (currently 0–9, from the `[compress=3]` sample).
