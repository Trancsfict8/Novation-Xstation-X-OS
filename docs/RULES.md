# Novation X-Station X-OS — Project Rules & Release Workflow

This document defines the mandatory engineering invariants and release workflow for every change to **Novation X-Station X-OS**.

---

## 1. Core Architectural Invariants

1. **Zero-H8S-Executable-Code-Patch Invariant:**
   - Never shift H8S ROM offsets or modify stock H8S synthesis/MIDI/UI code paths (the only display-only H8S exception is the verified V12 `-Spread Mode-` LCD hook in dead KS4/KS5 string pockets).
   - All LCD text edits MUST be in-place, pure-ASCII, length-matched overrides in [`config/lcd_overrides.json`](../config/lcd_overrides.json), validated against stock text and `0x00` null terminators by [`scripts/build_and_pack.py`](../scripts/build_and_pack.py).
2. **P-RAM & Silicon Ceilings:**
   - DSP56367 Stage 2 payload MUST stay `<= 3,660` words (`0x0E4C`), respecting the IVT pocket boundaries (`P:$0040..$00FF` and `P:$0100..$0E4B`).
   - Internal X-RAM hard silicon ceiling is `X:$2BFF`; internal Y-RAM ceiling is `Y:$1BFF`.
3. **LCD Override Guardrails:**
   - **ONLY** override labels for active X-OS features (e.g., Waves 8..16, firmware identity/version) or **explicitly and permanently bypassed** blocks (Delay, Reverb, Chorus/Phaser, Compressor).
   - **DO NOT** override unhooked synth engine controls that simply have not been implemented yet.
   - **NEVER** touch Global menu strings other than the firmware identity/version strings (`0x03502`, `0x0350F`).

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
   - Create the matching **`v<VERSION>`** GitHub Release on `Trancsfict8/Novation-Xstation-X-OS` (`--target main --latest`) via `gh release create`, attaching **`X-Station-XOS-Patcher_v<VERSION>.exe`** alongside complete **version release notes** (highlights from `CHANGELOG.md`, P-word footprint / `RCVE` tag / Grand Checksum, patcher `.exe` SHA-256, preset compatibility warning, USB & 5-pin DIN recovery instructions, and the Novation/Focusrite non-affiliation & AS-IS disclaimer):
     ```powershell
     gh release create v<VERSION> patcher/dist/X-Station-XOS-Patcher_v<VERSION>.exe `
       --repo Trancsfict8/Novation-Xstation-X-OS --target main `
       --title "X-Station X-OS v<VERSION> (Hardware-Verified)" `
       --notes-file <release_notes.md> --latest
     ```
   - Never commit `.exe` binaries or `patcher/build/` artifacts to git.
