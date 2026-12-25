# Novation X-Station X-OS — Project Rules & Release Workflow

This document defines the mandatory engineering invariants and release workflow for every change to **Novation X-Station X-OS**.

---

## 1. Core Architectural Invariants

1. **Permanent H8S/2320 Bootloader Sector Protection (Non-Negotiable):**
   - Verified from `build/stock_rom.bin` H8S/2320 disassembly (`0x00000..0x03FFF`; full byte map in [`docs/bootloader_map.md`](bootloader_map.md)):
     - Hardware Flash bootloader sector is **`0x800000..0x803FFF`** (`16 KB`, hard write-protected by `0x0104A: cmp.l #0x4000, er0`; SysEx `RCVE` flashes the `.syx` image to **`0x804000..0x81B67F`** via `0x003E6: mov.l #0x804000, er6`).
     - Inside `stock_rom.bin` (copied to External SRAM `0xA00000` and remapped to `0x000000` on normal boot), the embedded bootloader, exception vectors (`vec[0]` Reset = `0x00000292`), remap entry (`0x00180: jmp @0x00000310`), 40-byte boot magic (`0x00190..0x001B7`, verified byte-for-byte at `0x00324..0x00340` against Flash `0x804190`), `RCVE` SysEx/USB flasher, `0x0102C` flash page programmer, and core ISRs occupy **`0x00000..0x01BF9`** (ending immediately before Main OS entry `0x00001BFA`), and the bootloader also calls `0x0313C` inside the `16 KB` sector mirror (`0x00000..0x03FFF`).
   - **Invariant:** Every byte in **`0x00000..0x001B7`**, **`0x001BA..0x01BF9`**, **`0x01BFA..0x03501`**, `0x0350E`, and **`0x0351A..0x03FFF`** MUST remain **100% byte-for-byte identical** to `build/stock_rom.bin`. The ONLY authorized edits below `0x04000` are the 2-byte `VERSION` slot **`0x001B8..0x001B9`** (outside the 40-byte boot magic) and the Global OS Screen ASCII strings at `0x03502..0x0350D` and `0x0350F..0x03519`.
   - Enforced permanently by `verify_bootloader_protection()` in [`scripts/build_and_pack.py`](../scripts/build_and_pack.py), which aborts the build immediately on any single-byte mismatch before and after `.syx` repacking.
2. **Controlled Surgical Display-Only H8S Hook Policy (No Stock Logic Shifts):**
   - Never shift H8S ROM offsets or modify stock H8S synthesis/MIDI/flash/bootloader code paths.
   - All static LCD text edits MUST be in-place, pure-ASCII, length-matched overrides in [`config/lcd_overrides.json`](../config/lcd_overrides.json), validated against stock text and `0x00` null terminators by [`scripts/build_and_pack.py`](../scripts/build_and_pack.py).
   - **Approved Controlled Exception:** Surgical, **display-only** H8S/2320 UI hooks placed inside verified unused/permanently-bypassed ROM caves (outside `0x00000..0x03FFF`) are permitted **ONLY** when:
     1. Protected on every build by the `verify_bootloader_protection()` byte-for-byte assertion (`0` bytes touched in the bootloader sector),
     2. Verified to have zero external callers into reclaimed cave bytes and strict stock-byte assertions before patching, and
     3. Verified via Ghidra H8S disassembly (`0` invalid/undecoded instructions, exact branch targets, balanced stack push/pop).
   - Current approved display-only H8S hooks:
     - **V12 `-Spread Mode-` LCD hook** (`0x04B6A` → dead KS4/KS5 string pockets `0x10C02`/`0x10C44`/`0x10C79`).
     - **`v1.4.4` Stage 2 Line 1 + Line 2 CGRAM UI Hooks** (strictly escape-safe CGRAM slots `0x02..0x04`, reserving `0x05..0x08` for Stage 4 Idle Telemetry; `0x00000..0x03FFF` bootloader and all active HI08 FX/Dist/EQ/Pan senders 100% preserved):
       - **Line 1 `"Osc 1/2/3 Character "` hook** (`0x049E6` → dead 0-XREF `C12` `0x14310..0x1436F` [`90/96 B`] + `"Osc  Character "` in freed `isqrt` `C11b` `0x1424C..0x14265` [`15/26 B`]).
       - **Line 2 Multi-Graphics & Smart Readouts hook** (`0x04B8E` → `C2+` `0x13F9E..0x141AF` [`530/530 B`], unlocked by compact bit-exact 2-word `X_DIST_DECAY`/`X_DIST_TYPE` sender `Rev2Dist` `0x13F42..0x13F9D` [`92/94 B`] + `24 B` compact Reverb table `0x0DEF6..0x0DF0D`):
         - Osc 1/2/3 All-17-Wave 10×8 packed glyphs (`C1` `0x13D8A..0x13F2B` [`414/414 B` incl. `14 B` suffixes], `C3` `0x13AE2..0x13C1B` [`300/310 B`], `C5` `0x11B4C..0x11BED` [`150/158 B`]).
         - Distortion 4 Transfer Curves (`Tube`/`H-Clip`/`Rectif`/`SRR`) + smart **`BYP`** (`C6` dead WT helper `0x11C1C..0x11C49` [`45/46 B`]).
         - Live Procedural 10×8 Filter Response (LP/BP/HP) + Wide-Open LP **`OPEN`** (`C13` dead 0-XREF fn `0x1389C..0x13947` [`168/172 B`]).
         - Live Procedural 15×8 Env 1/2 ADSR Contour (`C9+` freed Reverb/Delay tables `0x0DF0E..0x0DFA1` [`144/148 B`]).
         - Shared procedural helpers (`C4` bypassed EQ-MW `0x13C8E..0x13D0D` [`120/124 B` `draw_seg`/`plot_vline`], `C7` freed WT table `0x0DDFA..0x0DE41` [`66/72 B` `plot_px`/`shr5`/`shr4`]).
         - Untouched reserve retained for Stages 3–4: `C8` (`0x14EFA..0x14F2B`, `48 B` untouched) + `57 B` spare tails + additional verified dead ROM caves.
     - **`v1.4.5` Stage 3 True 2-Page Distortion FX Menu + Automatic Physical Menu LED** (`0x00000..0x03FFF` bootloader, `src/` DSP56367, and all Stage 2 hooks 100% untouched):
       - Dedicated `"Dst Type:\0"` + `"Dist Mix    :\0"` strings in orphaned dead Comp4 cave (`0x0AA70..0x0AA87`, `24 B`, `0` external XREFs), allowing Reverb (`0x0A67A`/`0x0A6AE`/`0x0A6B8`) to be cleanly relabeled `"no control"` / `"no ctrl"`.
       - Distortion Page 1 Quick-Edit (`0x0AAFE..0x0AB23`, Menu LED OFF) updated in-place to `Dst Type:` (`+0x0B`) / `Dist Mix    :` (`+0x0A`) with `next_page` (`0x0AB02`) linked to `0x0AB3C`.
       - Distortion Page 2 Menu (`0x0AB3C..0x0AB6F`, `52/62 B` in 0-XREF dead `NotAvail` cave, Menu LED ON via stock `@0x0000B28E`) hosting `Compensation:` (`+0x2B`) / `Output Level:` (`+0x2C`) with standard 14 B `on_enter` trampoline (`bsr 0x0000A3D8; mov.l #0x0000AB50, er6; bra 0x0000A5F2`).
     - **`v1.4.6` Stage 4 Live Idle-Screen Telemetry (CGRAM `0x06..0x08`) + Synth-Mode FX Channel Lock (Part 1)** (full cave, hook, CGRAM, and SRAM map tracked in [`docs/CAVES.md`](CAVES.md); `0x00000..0x03FFF` bootloader, `src/` DSP56367, and Stages 1–3 100% untouched):
       - **Task A (Live Telemetry @ `12.5 Hz`):** Hooks `16 ms` main-loop heartbeat (`0x17134` → `C8`) and 8-voice allocator steal funnel (`0x14748` → `NotAvail` tail) using boot-zeroed internal RAM `0xFFF408..0xFFF40A`, polling DSP `Y_CPU_LOAD_LAST` (`Y:$053C`) via `0x14BD2` strictly on the Synth idle/patch screen (`@0x1F293!=0`, `@0x190D8==0x4EC8`, `@0x19110==0`, `@0x1D2D5==0`), rendering a procedural 8-level Virus Battery (`0x06..0x07`) + pop-up 400 ms Lightning Bolt (`0x08`) at Line 1 Cols `9..11` (`"X-OS     [BB][!] 000"`).
       - **Task B (Synth-Mode FX Lock):** Defaults `@0x1B2B0 = 1` (Synth Part 1 + physical LED ON) in-place inside dead `0x0A414..0x0A427` and guards FX `1/2` (`0x0B406`) & `1+2` (`0x0B40C`) buttons to `rts` when `@0x1D288 == 0x29`, preserving full Input 1/2/1+2 functionality in Audio Interface / Controller templates (`!= 0x29`).
     - **`v1.4.7..v1.5.2` Stages 5, 6/6b & Cave Reclamation (EQ Page 2 `Pan Spread`, 1-Cell CPU Meter + Voice Stack Meter, Live 15×8 EQ Curve, 20×16 Boot Logo, Global LFO 3 + 3rd LED + `MenuBtn 3` Pages 14–15, Full Osc 1/2/3 HI08 Dedup, `Delay_P1`/`Reverb_P1` Unlink, `VX_ENV3_PEAK` Skip):** Complete hook sites, reclaimed caves (`1,422 B` remaining reserve: `366 B < 0x10000` + `1,056 B >= 0x10000`), CGRAM `0x00..0x08` map (`0x07` FREE), SRAM `0xFFF408..0xFFF40B`, and native Flash patch-byte registry/blacklist are maintained in [`docs/CAVES.md`](CAVES.md).
3. **P-RAM & Silicon Ceilings:**
   - DSP56367 Stage 2 payload MUST stay `<= 3,660` words (`0x0E4C`), respecting the IVT pocket boundaries (`P:$0040..$00FF` and `P:$0100..$0E4B`).
   - Internal X-RAM hard silicon ceiling is `X:$2BFF`; internal Y-RAM ceiling is `Y:$1BFF`.
4. **LCD Override Guardrails:**
   - **ONLY** override labels for active X-OS features (e.g., Waves 8..16, firmware identity/version) or **explicitly and permanently bypassed** blocks (Delay, Reverb, Chorus/Phaser, Compressor).
   - **DO NOT** override unhooked synth engine controls that simply have not been implemented yet.
   - **NEVER** touch Global menu strings other than the firmware identity/version strings (`0x03502`, `0x0350F`).
5. **Session Handoff & Cave Registry Hygiene:**
   - [`docs/session_handoff.md`](session_handoff.md) is a **rolling current-state snapshot** (target `<= 80` lines), **NOT** a changelog. Overwrite/replace stale sections on every update — never prepend new `0.` / `0a.` release blocks on top of old ones. Keep only: (a) current branch/build/checksum & last hardware-verified `dev`/`main` baselines, (b) current DSP P-RAM, CGRAM, and H8S cave summary (pointing to [`docs/CAVES.md`](CAVES.md)), (c) full summary of the **latest** stage + 1-line bullets for earlier unmerged `dev` stages, and (d) active hardware verification checklist + next step. Prune anything already merged to `main`.
   - Whenever any H8S cave, hook site, CGRAM slot, or custom SRAM address is added or modified, update [`docs/CAVES.md`](CAVES.md) in the **same commit**.

---

## 2. Single-Source-of-Truth Firmware Versioning (`VERSION`)

The [`VERSION`](../VERSION) file at the root of `Cleanroom/` holds the current semantic version (`MAJOR.MINOR.PATCH`, starting at `1.0.0`).

- **Hardware encoding limits** (Novation H8S/2320 bootloader format):
  - `MAJOR`: `0..15` (upper 4 bits of byte 1: `(major << 3) | minor`, 7-bit MIDI-safe)
  - `MINOR`: `0..7` (lower 3 bits of byte 1)
  - `PATCH`: `0..99` (byte 2, 7-bit MIDI-safe, displayed as 2 digits on the SysEx flash screen)
- On every run, `scripts/build_and_pack.py` reads `VERSION` and automatically updates all 3 hardware-visible version locations in sync:
  1. **Global OS Screen (`0x03502` & `0x0350F`):** Displays `XStation XOS` (12-char exact fit) and the centered version string (e.g., `     1.0.0 `).
  2. **ROM Bootloader Header (`0x001B8..0x001B9`):** Updates `(major << 3) | minor, patch` so the power-on boot splash (`version M.m`) and MIDI Identity Reply match `VERSION`.
  3. **SysEx Firmware Receive / Flash Screen (`.syx` 5-byte `tag`):** Encodes `00 [(major<<3)|minor] [patch] 00 00` into every Start/Data/End packet so the hardware always displays **`RCVE M.m.pp`** (e.g., `RCVE 1.0.00`) while flashing every test build.

---

## 3. Mandatory Branching, Hardware-Gate & Release Workflow

### Branching & Regression Safety
1. **Active Development on `dev`:** Do all active development, tuning, and incremental commits on the `dev` branch.
2. **No Premature Merges to `main`:** **Never** merge into `main` (or push the `Cleanroom/` split to `x-os` `main`) until the build is **both stage-verified (tests/emulator/Ghidra) AND hardware-verified on a physical X-Station**.
3. **Versioned Hardware-Test Gate:** After changes, bump `VERSION` and pack a flashable, versioned `.syx` artifact (e.g., `dist/xstation_xos_v1.1.0.syx`) for hardware testing **before** marking any feature or stage complete.

### Release Steps (Every Completed Feature / Fix)
1. **Bump `VERSION` (SemVer):**
   - Bug fix / tuning / optimization / cleanup: increment **PATCH** (`1.0.0` -> `1.0.1`).
   - New synth feature / parameter hookup / FX mode: increment **MINOR** (`1.0.x` -> `1.1.0`).
   - Breaking architecture / major milestone: increment **MAJOR** (`1.x.y` -> `2.0.0`).
2. **Rebuild & Stage-Verify (on `dev`):**
   - Run `python scripts/build_and_pack.py --verify-ghidra -o dist/xstation_xos_v<VERSION>.syx` along with `test_asm56367.py`, `dsp_sim.py --check`, and `DSP56300Emu` benchmarks whenever DSP assembly changes.
   - Confirm the build log shows the updated `VERSION`, matching SysEx `tag`, `<= 3,660` P-words, `0` undecoded Ghidra words, and `PASS` on round-trip `.syx` checksum verification.
3. **Commit Incrementally on `dev`:**
   - Stage and commit verified changes on `dev` with a clear message referencing the version/phase (e.g., `v1.1.0: Phase A cycle/P-RAM optimizations`).
4. **Hardware Verification Gate:**
   - Flash `dist/xstation_xos_v<VERSION>.syx` onto physical X-Station hardware, verify the flash screen (`RCVE M.m.pp`), Global screen (`XStation XOS` / `M.m.p`), audio/FX behavior, and zero overruns.
5. **Update `CHANGELOG.md` ONLY on Hardware-Verified `main` Merges:**
   - **Never** update [`CHANGELOG.md`](../CHANGELOG.md) for intermediate `dev` test builds.
   - Only after physical hardware sign-off, add a consolidated release entry to `CHANGELOG.md` (and refresh `README.md` / `docs/ARCHITECTURE.md` / `docs/session_handoff.md` as needed) right before merging `dev` into `main`.
6. **Merge & Push Clean `Cleanroom/` Split to `x-os` (`main`) ONLY After Hardware Sign-Off:**
   - Once hardware-verified, merge `dev` into `main` and push the clean subtree split from the repository root (parent of `Cleanroom/`) to `x-os` `main` (`https://github.com/Trancsfict8/Novation-Xstation-X-OS.git`), verifying that zero proprietary files (`XS3003 OS.syx`, `Microsoft/`, `dist/*.syx`, `build/*`, `patcher/dist/*.exe`) exist in the split history:
     ```powershell
     git subtree split --prefix=Cleanroom -b x-os-public
     git push x-os x-os-public:main
     ```
7. **Build & Publish Matching Standalone Patcher `.exe` + GitHub Release Notes for Every `main` Release:**
   - Because the standalone `--onefile` patcher bundles `VERSION`, `config/lcd_overrides.json`, and `src/`, **every new hardware-verified `main` version MUST also build and publish a matching versioned patcher executable and GitHub Release**:
     ```powershell
     python patcher/build_exe.py
     # -> patcher/dist/X-Station-XOS-Patcher_v<VERSION>.exe
     ```
   - Verify the standalone `.exe` in an isolated folder (`--self-test` produces a byte-identical `.syx` to `dist/xstation_xos_v<VERSION>.syx`) and compute its SHA-256 hash.
   - Create the matching **`v<VERSION>`** GitHub Release on `Trancsfict8/Novation-Xstation-X-OS` (`--target main --latest`) via `gh release create`, attaching **`X-Station-XOS-Patcher_v<VERSION>.exe`** alongside complete **version release notes** (highlights from `CHANGELOG.md`, P-word footprint / `RCVE` tag / Grand Checksum, patcher `.exe` SHA-256, a **brief overview of how to use the patcher and the step-by-step instructions to patch & flash the firmware file**, preset compatibility warning, USB & 5-pin DIN recovery instructions, and the Novation/Focusrite non-affiliation & AS-IS disclaimer):
     ```powershell
     gh release create v<VERSION> patcher/dist/X-Station-XOS-Patcher_v<VERSION>.exe `
       --repo Trancsfict8/Novation-Xstation-X-OS --target main `
       --title "X-Station X-OS v<VERSION> (Hardware-Verified)" `
       --notes-file <release_notes.md> --latest
     ```
   - Never commit `.exe` binaries or `patcher/build/` artifacts to git.
