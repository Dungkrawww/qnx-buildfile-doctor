# Kickoff log — qnx-buildfile-doctor

## 2026-12-03 — Kickoff (GO "1" from user, 09:20 WIB)

Concept: `qnx-buildfile-doctor` (prep §3, concept 1, 18/20). Python CLI
linter/validator for mkifs buildfiles. Deadline submit: **16 Des 2026
02:00 WIB**. Category: Developer Tooling & Host Tools.

### 1. Environment verification (prep §2, re-checked 2026-12-03 ~09:25 WIB)

| Item | 27 Nov 2026 (prep) | 3 Dec 2026 (today) | Changed? |
|---|---|---|---|
| Host OS | Ubuntu 24.04.5 LTS x86_64 | Ubuntu 24.04.5 LTS x86_64 | No — still SDP-supported |
| User | root (uid 0) | root (uid 0) | No |
| Python / Node / git | 3.12.3 / v24.22.1 / 2.43.0 | 3.12.3 / v24.22.1 / 2.43.0 | No |
| Disk free (/home) | 87 GB | **76 GB** (`/dev/mapper/rv`, 150G btrfs) | Slightly less, still plenty for SDP ~6.4 GB. Note: plain `df /home` shows the 7.5G root overlay — misleading; the real /home mount has 76G free. |
| RAM free | ~1.4 GB of 7.7 GB | **~170 MB free / 881 MB available** of 7.7 GB | **Yes — much tighter.** The hatch daemon uses ~263 MB RSS. Still fine for a host-only Python CLI build (no QEMU), but do not run anything heavy alongside. |
| CPU | 4 vCPU | 4 vCPU | No |
| /dev/kvm | absent | absent | No — QEMU would be TCG-only (slow) |
| QEMU / Docker | not installed | not installed | No |
| SDP installed | no (`~/qnx800`, `~/.qnx` absent) | no | No |

Conclusion: the host-only concept-1 build is unaffected by the tighter
RAM. QEMU-based verification (prep decision gate, day 2) would be slow
and RAM-constrained — unchanged from the prep's assessment.

### 2. Grammar sources (fetched 2026-12-03, public docs)

* QNX 7.1 mkifs Utilities Reference (china.qnx.com mirror of qnx.com
  docs) — full attribute list, buildfile grammar, script-file rules,
  `type`/`virtual`/`uid` sections. This is the source of truth for the
  attribute catalog in `src/qnx_buildfile_doctor/attributes.py`.
* QNX 7.1 "Buildfile syntax" guide — attributes, modifiers, inline files.
* QNX 7.1 "Buildfile structure and contents" + sample buildfiles —
  three-section structure, `[image=...]`, `[compress=3]`,
  `[module=aps]`, `[+session]`, `waitfor`/`reopen`/`display_msg`.
* QNX "From The Board Up #2" (qnx.software, 2026) — a QNX 8.0-era
  minimal buildfile (`[virtual=x86_64,multiboot]`, `startup-x86`,
  `procnto-smp-instr`).
* QNX Everywhere page (qnx.software) — licence flow re-confirmed
  (see §4).

### 3. What was built this run

Local repo only: `~/workspace/hackathons/qnx-buildfile-doctor/`
(NOT published — `gh repo create` and Devpost submit need a separate GO).

* `src/qnx_buildfile_doctor/` — `parser.py` (mkifs grammar: comments,
  continuations, sticky attributes, inline files, quoted names),
  `attributes.py` (verified 7.1 catalog), `rules.py` (18 rules),
  `report.py` (text/JSON), `cli.py` (`qbdoctor check`, exit 0/1/2).
* `tests/` — 39 unittest tests (stdlib only), **all passing**.
* `fixtures/` — one good buildfile (clean under the linter) + 13 bad
  buildfiles, one per rule; mini sysroot mirroring the mkifs search paths.
* `docs/rules.md` — rule catalog with per-rule verification status.
* `README.md`, `LICENSE` (MIT), `pyproject.toml` (console script
  `qbdoctor`; verified installable in a venv: `qbdoctor 0.1.0`).
* System Python is PEP 668 externally-managed: `pip install -e .`
  fails without `--break-system-packages`; the venv route is the
  documented one.

Test results: `python3 -m unittest discover -s tests -v` → **39 tests OK**.
CLI smoke test: good fixture → `clean — no findings`, exit 0; bad
fixture → 6× E012, exit 1; JSON output parses.

### 4. SDP 8.0 install path assessment

* **Nothing SDP-related can be fetched without a myQNX account.**
  The QNX Everywhere page states: "To receive your license, you must
  have a myQNX account." Steps: (1) login to myQNX, (2) complete the
  QNX Everywhere licence form, (3) licence appears in the profile
  (up to 1 hour). The QNX Software Center installer is distributed
  through myQNX (login-gated); no direct public download URL was found
  in the fetched page, and none was guessed.
* **NOT downloaded:** QSC installer (~100 MB), SDP 8.0 (~6.4 GB),
  and especially NOT the 20 GB QSTI-for-QEMU package (explicit trap in
  the prep — a local ~170 MB image via `mkqnximage` is the plan instead).
* **NOT done:** no account created, no credentials entered, no money spent.
* **User step needed (exact):** from a browser, create/log in to a
  myQNX account → open QNX Everywhere → submit the licence form →
  wait up to 1 hour → tell Brando the licence is visible. After that,
  the agent can install QSC + SDP 8.0 (~6.4 GB; disk has 76 GB free)
  and re-verify the attribute catalog + the UNVERIFIED items against
  the real SDP 8.0 docs.
* **Not blocked on SDP:** the linter itself is complete and testable
  without SDP (fixture sysroot). SDP is only needed for (a) re-verifying
  the catalog against 8.0 docs, (b) the day-2 decision gate
  (`mkqnximage --run` boot test → stay on concept 1 or switch to
  concept 2), and (c) a real-mkifs cross-check of the linter's verdicts.

### 5. UNVERIFIED items (carried forward)

* mkifs attribute catalog is the **7.1** list; SDP 8.0 differences unknown.
* Exact `image`/`ram`/`chain` address-space grammar (range form?).
* Exact `linker` / `physical` / `mtime` value grammars.
* Whether mkifs errors on duplicate target paths (W013).
* Exact mkifs behaviour for a `#` glued to a token (W001).
* `PROCESSOR_BASE` mapping for CPUs other than armle-v7.
* `compress` level range (currently 0–9, from the `[compress=3]` sample).
* All "planned rules" in `docs/rules.md` (DT_NEEDED lib check, script
  command existence, image/ram overlap).

### 6. Next steps

1. **User:** myQNX account + QNX Everywhere licence form (see §4).
2. Agent: install QSC + SDP 8.0 once the licence is visible; re-verify
   catalog + UNVERIFIED items against SDP 8.0 docs.
3. Day-2 decision gate: `mkqnximage --run` with a 1 GB guest (TCG will
   be slow; RAM is tight) → stay on concept 1, or switch to concept 2
   (`qnx-slog-lens`) if the boot + `traceprinter` format check out fast.
4. Remaining build (prep plan): JSON/text reporting is done; add the
   planned rules (lib-deps first), more fixtures from real BSP
   buildfiles, README polish, demo video (<3 min, screen recording),
   then publish repo + Devpost submit (separate GO).

## 7. 2026-12-03 — re-verifikasi SDP 8.0 (dikerjakan 14 Des 2026)

Sumber kebenaran baru: docs mkifs 8.0
(https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/m/mkifs.html,
dibaca penuh 3 Des 2026) + SDP 8.0.0.00141 terpasang di `~/qnx800`.
Rencana perbaikan: `~/workspace/hackathons/qnx-sdp80-fix-plan.md`
(termasuk koreksi parent: file `libc.so`/`libm.so` telanjang ADA di
target SDP, jadi TIDAK ada fallback SONAME).

Ketidaksesuaian katalog 7.1 yang diperbaiki di 0.2.0:

* Atribut baru: `dupignore` (bool), `ifs_csa={none|crc32c}`,
  `sha512` (128 hex) — katalog kini 39 atribut.
* `compress` dua bentuk: boolean `[+|-compress]` dan
  `compress={1,2,3}` (1=ZLIB tidak bootable → W020; 2=LZO; 3=UCL8).
* `image`/`ram` grammar `addr_space_spec` penuh
  (`[start][-end][,maxsize][=totalsize][%align]`, suffix k/m/g);
  `chain` satu alamat saja.
* `perms`/`dperms` terima `*`; `autoso` terima singkatan n/l/a;
  `mtime` format pasti (`*` atau `YYYY-MM-DD-HH:MM:SS` UTC);
  `phys_align=size[,group]`; `pagesizes` size bersuffix.
* CPU 8.0 hanya `x86_64` + `aarch64le`; pemisah virtual koma ATAU
  slash; tabel bootfile→CPU dicek (bios/kpi/multiboot/uefi x86_64
  saja, raw aarch64le saja) → E016.
* Modifier script `critical` ditambah (`sched_aps` dipertahankan);
  `reopen [device [wait_time]]` 0–2 argumen; `waitfor` arity dicek.
* `processor_base` sesuai algoritma docs (aarch64le→aarch64).
* Aturan baru: W019 `physical` tidak diimplementasikan di 8.0;
  E017 `[+optional]` dilarang di bootstrap; E011 diperluas (bootfile
  harus file entry pertama); W013→E013 (duplikat tanpa `+dupignore`
  = mkifs error + exit; inklusi berulang diabaikan); `[+include]`
  dilewati E014/duplikat.
* CLI `--root` (mkifs `-r`, repeatable, dicari sebelum sysroot).

Hasil uji (14 Des 2026): `python3 -m unittest discover -s tests -v`
→ **52 tests OK** (dari 39). E2E: good fixture + fixture sysroot →
exit 0 clean; bad-bootstrap → exit 1, 2× E011; good fixture +
`--sysroot ~/qnx800/target/qnx` (SDP asli) → exit 0 clean
(`libc.so` telanjang resolve langsung).

Sisa UNVERIFIED: perilaku persis mkifs untuk `#` menempel (W001);
konfirmasi `sched_aps` ke docs APS; ekspansi `${VAR}` di
search/path tidak dimodelkan; `MKIFS_PATH` tidak dibaca; opsi `-l`
dan argumen positional `directory` tidak dimodelkan; CWD mkifs
diaproksimasi direktori buildfile.
