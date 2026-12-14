# Rule catalog — qnx-buildfile-doctor 0.2.0

Every rule has a stable id. Severity: **error** (exit 1) or **warning**
(exit 0 unless `--strict`).

## Verification status

* **VERIFIED-8.0** — the behaviour is stated in the QNX Neutrino 8.0
  mkifs Utilities Reference
  (https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/m/mkifs.html),
  fetched 2026-12-03, cross-checked against the installed SDP
  8.0.0.00141 target (`~/qnx800/target/qnx`).
* **VERIFIED-SAMPLE** — shown in a sample buildfile in the QNX docs.
* **UNVERIFIED** — the rule encodes a judgement that still needs
  confirmation (see the per-rule note).

## Parser / grammar rules

| Rule | Sev | What it checks | Status |
|---|---|---|---|
| E001 | error | Unterminated inline file (`{` with no `}`), unterminated `[` bracket, malformed attribute token | VERIFIED-8.0 |
| E002 | error | Attributes split across two bracket groups on one line (`[uid=5] [gid=5]`) | VERIFIED-8.0 |
| E003 | error | Unknown attribute name (not in the 39-attribute mkifs 8.0 list); `data` gets a specific hint (valid in 6.x, absent in 8.0) | VERIFIED-8.0 |
| E004 | error | Invalid value for a known attribute: `perms`/`dperms` (octal, symbolic, or `*`), uid/gid, type, sha256 (64 hex), sha512 (128 hex), `ifs_csa={none\|crc32c}`, `autoso={n[one]\|l[ist]\|a[dd]}`, `compress={1,2,3}` or boolean, `image`/`ram` addr-space spec (`[start][-end][,maxsize][=totalsize][%align]`, k/m/g suffixes), `chain` single address, `mtime` (`*` or `YYYY-MM-DD-HH:MM:SS` UTC), `phys_align=size[,group]`, `pagesizes=size[,size]...` | VERIFIED-8.0 |
| E005 | error | Space around `=` inside an attribute (`[uid = 5]`) | VERIFIED-8.0 |
| W001 | warning | `#` glued to the preceding token (`libc.so# comment`); exact mkifs behaviour for a glued `#` is UNVERIFIED | VERIFIED-8.0 (space required) |
| W002 | warning | Content on the same line as an inline file's opening/closing brace | VERIFIED-8.0 |

## Structure rules

| Rule | Sev | What it checks | Status |
|---|---|---|---|
| W010 | warning | No bootstrap section (no `[virtual=...]` / `[physical=...]`) — image cannot boot | VERIFIED-8.0 (sections optional, but a bootable image needs one) |
| E011 | error | Bootstrap must be the first file entry (sticky attribute lines before it are fine); first bootstrap executable must be `startup-*`, last must be `procnto` | VERIFIED-8.0 |
| E012 | error | Startup script: unsupported shell features (`>`, `\|`, `&&`, `\|\|`, `$(`, backtick, `;`, control words, wildcards), unknown/bad script modifiers (`argv0`, `cpu`, `critical`, `external`, `pri`, `sched_aps`, `session`), bad `waitfor` timeout, `reopen [device [wait_time]]` arity/wait time, misplaced `&` | VERIFIED-8.0 (`sched_aps` confirmation against APS docs pending) |
| E013 | error | Duplicate target path in the image — mkifs reports an error and exits, unless `[+dupignore]` is set on either entry (mkqnximage enables it globally). Repeated `[+include]` is ignored by mkifs, not an error | VERIFIED-8.0 |
| E014 | error | Referenced host file not found (absolute paths always checked; relative paths only when `--sysroot` is given, otherwise the check is inconclusive and skipped). Search order: buildfile dir → `[search=...]` dirs → 9 default subdirs under each `--root` (mkifs `-r`, left to right) → same subdirs under the sysroot. `[+include]` entries are skipped (different search rules) | VERIFIED-8.0 (search order) |
| W014 | warning | World-writable permissions (`perms` with other-write) | Judgement call (not in the docs) |
| W015 | warning | setuid/setgid bits set | Judgement call (not in the docs) |
| W016 | warning | `[type=link]` for `ldqnx.so.2` — docs recommend `procmgr_symlink` in the script instead | VERIFIED-8.0 |
| E016 | error | Unknown CPU or bootfile in `[virtual=...]`, or bootfile not supported on that CPU. SDP 8.0 CPUs: `x86_64`, `aarch64le` (separator `,` or `/`). Bootfile→CPUs: binary/elf/srec = both; bios/kpi/multiboot/uefi = x86_64 only; raw = aarch64le only | VERIFIED-8.0 |
| E017 | error | `[+optional]` on a bootstrap entry — forbidden for bootstrap executables | VERIFIED-8.0 |
| W017 | warning | Bootstrap present but no `[+script]` section | Judgement call |
| W018 | warning | Estimated image size exceeds `--max-image-size` (opt-in) | Judgement call |
| W019 | warning | `[physical=...]` — not implemented in SDP 8.0; use `[virtual=...]` | VERIFIED-8.0 |
| W020 | warning | `compress=1` (ZLIB) — the resulting image is not bootable; use `compress=2` (LZO) or `compress=3` (UCL8) | VERIFIED-8.0 |

## Planned rules (not implemented in 0.2.0)

* **R-lib-deps** — for each host ELF binary, read `DT_NEEDED` (via
  `readelf` or an ELF parser) and check every needed `.so` is in the
  image or in a `lib/` entry. Needs a real sysroot with ELF files to
  test; placeholder sysroot files are empty.
* **R-script-cmd-exists** — every command run by the `[+script]`
  section should be in the image or on a filesystem started earlier.
  Currently skipped: too easy to false-positive (commands can come from
  a mounted filesystem).
* **R-image-ram-overlap** — `[image=...]` / `[ram=...]` ranges must not
  overlap. The `addr_space_spec` grammar is now VERIFIED-8.0; the
  overlap check itself is still planned.

## Known limitations (not rules)

* `${VAR}` in `search`/path values is not expanded.
* The `MKIFS_PATH` environment variable is not read.
* The mkifs `-l` option and positional `directory` argument are not
  modelled.
* mkifs' current working directory is approximated by the buildfile's
  directory.
