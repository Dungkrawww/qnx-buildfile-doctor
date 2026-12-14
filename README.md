# qnx-buildfile-doctor

A linter and validator for QNX **mkifs buildfiles** — catch buildfile
mistakes *before* you run `mkifs`, without needing a QNX licence, an
SDP install, or a target board.

Built for the **QNX Global Hackathon 2026** (category: **Developer
Tooling & Host Tools**). Every QNX developer writes buildfiles; a bad
one fails late, inside `mkifs`, with a cryptic error — or worse, builds
an image that boots into nothing. This tool checks the buildfile on the
host, in seconds, and explains each problem with a fix.

## What it checks

* **Grammar** — attribute syntax (`[uid=5 gid=5]`, not `[uid=5]
  [gid=5]`), no spaces around `=` in attributes, comments, inline
  files (`target = { ... }`), line continuations, quoted filenames.
* **Attributes** — every attribute name against the SDP 8.0 mkifs
  catalog (39 attributes; unknown names flagged; `data=` gets a
  specific hint — it was valid in QNX 6.x but is absent from the 8.0
  list), and value formats (`perms=*`, `uid`/`gid`, `type`, `sha256`,
  `sha512`, `ifs_csa`, `compress={1,2,3}`, `image`/`ram`
  addr-space specs, `mtime`…).
* **Bootstrap** — the `[virtual=...]` section must be the first file
  entry, start with a `startup-*` program and end with `procnto`;
  CPU/bootfile combinations are checked against the SDP 8.0 table
  (CPUs `x86_64`/`aarch64le`), `[+optional]` on the bootstrap is an
  error, and `[physical=...]` warns (not implemented in SDP 8.0).
* **Startup script** — procnto scripts do not support shell features
  (`>`, `|`, `&&`, `$(`, backticks, `;`, loops, wildcards); validates
  script modifiers (`pri=`, `cpu=`, `+session`, `sched_aps=`…) and
  `waitfor` timeouts.
* **File list** — duplicate target paths, missing host files (resolved
  through the sysroot search order), world-writable / setuid
  permissions, `[type=link]` for `ldqnx.so.2` (the docs prefer
  `procmgr_symlink`), and an optional image-size budget. Duplicate
  target paths are an error (mkifs exits) unless `[+dupignore]` is
  set; host files resolve through `--root` dirs (mkifs `-r`, searched
  before `${QNX_TARGET}`) and the sysroot search order.
* **CI mode** — text or JSON output, non-zero exit on errors,
  `--strict` turns warnings into errors.

Full rule catalog: [docs/rules.md](docs/rules.md).

## Install

```bash
python3 -m venv .venv
.venv/bin/pip install -e .
.venv/bin/qbdoctor --version   # qbdoctor 0.2.0
```

No third-party dependencies — Python 3.9+ standard library only.
(Or run without installing: `PYTHONPATH=src python3 -m qnx_buildfile_doctor`.)

## Usage

```bash
# Check a buildfile (no sysroot: host-file checks are skipped for
# relative paths, and the tool says so)
qbdoctor check myboard.build

# Check against a real SDP sysroot ($QNX_TARGET), with an extra
# mkifs -r rootdir searched before it
qbdoctor check myboard.build --sysroot ~/qnx800/target/qnx --root ./myroot

# JSON output for CI, plus an image-size budget of 16 MiB
qbdoctor check myboard.build --sysroot ~/qnx800/target/qnx \
    --format json --max-image-size 16777216

# Fail the build on warnings too
qbdoctor check myboard.build --strict
```

Exit codes: `0` = no errors (warnings allowed), `1` = errors (or
warnings with `--strict`), `2` = usage error / unreadable file.

Example output:

```
myboard.build:4: ERROR E011: Last bootstrap executable is 'startup-x86', not procnto.
    -> QNX docs: the last bootstrap executable must be procnto; set PATH/LD_LIBRARY_PATH on the procnto line itself.
myboard.build: 1 error(s), 0 warning(s)
```

## How the rules were verified (honesty note)

The mkifs grammar and attribute catalog are taken from the **QNX
Neutrino 8.0 documentation** (mkifs Utilities Reference, fetched
2026-12-03), cross-checked against the installed **SDP 8.0.0.00141**
target. Each rule in [docs/rules.md](docs/rules.md) states its
verification status.

Three things remain **not fully verified** and are marked as such
wherever they matter:

1. The exact `mkifs` behaviour for a `#` glued to a token (W001).
2. The `sched_aps` script modifier (kept because APS is a real 8.0
   concept; the 8.0 modifier list is non-exhaustive — confirmation
   against the APS docs is still pending).
3. `${VAR}` expansion in `search`/path values is not modelled, and
   neither are the `MKIFS_PATH` environment variable or the mkifs
   `-l` option.

## The QNX connection (for the submission)

This is not a generic linter with "QNX" in the README. It encodes
QNX-specific knowledge: the mkifs attribute catalog (`virtual`,
`physical`, `image`, `ram`, `module`, `keepsection`, `+keeplinked`…),
the bootstrap contract (first `startup-*`, last `procnto`), the
procnto script model (internal commands `display_msg` /
`procmgr_symlink` / `reopen` / `waitfor`, modifiers `pri` / `cpu` /
`sched_aps` / `session`), and the mkifs host search order
(`${PROCESSOR}/sbin`, `…/boot/sys`, `…/lib/dll`, …). The demo runs
entirely on the host against a fixture sysroot — no SDP install needed
to reproduce it.

## Development

```bash
python3 -m unittest discover -s tests -v   # 52 tests, stdlib only
```

Fixtures live in `fixtures/` (one good buildfile plus one bad buildfile
per rule); the mini sysroot under `fixtures/sysroot/` mirrors the
mkifs search paths.

## License

MIT — see [LICENSE](LICENSE).
