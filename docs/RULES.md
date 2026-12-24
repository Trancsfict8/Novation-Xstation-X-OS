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
     - **`v1.4.3` All-17-Wave Osc Character 10×8 CGRAM wave-shape glyph hook** (`0x04B8E` → lossless 5-bit packed `10 B/frame` across 4 verified bypassed caves: Cave 1 Chorus/Phaser `0x13D8A..0x13F2B` for Waves `0..7` [`400/414 B`], Cave 3 Compressor `0x13AE2..0x13C1B` for Waves `8..13` [`300/310 B`], Cave 5 Stock 9-Block WT Boot Uploader `0x11B4C..0x11BED` for Waves `14..16` [`150/158 B`], and Cave 2 merged ReverbOut+Delay `0x1405C..0x141AF` for the `278/336 B` H8/300H unpacker trampoline; active Reverb/Dist/EQ/Pan Mod senders and `0x00000..0x03FFF` bootloader 100% untouched).
3. **P-RAM & Silicon Ceilings:**
   - DSP56367 Stage 2 payload MUST stay `<= 3,660` words (`0x0E4C`), respecting the IVT pocket boundaries (`P:$0040..$00FF` and `P:$0100..$0E4B`).
   - Internal X-RAM hard silicon ceiling is `X:$2BFF`; internal Y-RAM ceiling is `Y:$1BFF`.
4. **LCD Override Guardrails:**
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
