# Session Handoff — Novation X-Station X-OS `v1.5.0` (`main` / `x-os` Released)

**Date:** 2026-12-24 | **Current Branch:** `dev` (synced with hardware-verified `main` / `x-os` **`v1.5.0`**)  
**Latest Released Build:** **`v1.5.0`** (`dist/xstation_xos_v1.5.0.syx`, Grand Checksum **`0x03965D1E2`**, SysEx Tag **`00 0d 00 00 00`** → flash screen **`RCVE 1.5.00`**, Global **`XStation XOS` / `1.5.0`**, Boot Logo **`X-OS 1.5.0`**)  
**Hardware-Verified Parity:** `v1.5.0` is byte-for-byte identical to hardware-verified `v1.4.9` (`bf35ccd`) across all DSP56367 words and H8S executable code, differing strictly at the 3 `VERSION` header/LCD sites (`6 B` total: `0x001B8..0x001B9`, `0x03516/18`, `0x10C63/65`).

---

## 1. Resource & Guardrail Snapshot (`v1.5.0`)
- **DSP56367 P-RAM:** **`3,656 / 3,660` P-words (`99.9%`, `4`w Main Tail free)** — `0` undecoded Ghidra words, `0` `lra` instructions.
- **Bootloader Guardrail (`0x00000..0x03FFF`):** **`PASS`** before & after `.syx` round-trip in both CLI (`scripts/build_and_pack.py`) and GUI (`patcher/xos_patcher.py`) builders (`0` unauthorized bytes modified).
- **LCD Overrides:** `29` safe in-place ASCII overrides (`config/lcd_overrides.json`).
- **CGRAM Slots (`0x00..0x08`):** `0x02..0x04` (Osc/Dist/Filter/ADSR/EQ live graphics), `0x05` (`0..8` Voice Stack Meter), `0x06..0x07` (Virus Battery CPU bar), `0x08` (400 ms steal/guard Lightning Bolt); `0x00..0x07` temporarily hosts 20×16 Boot Logo.
- **H8S Caves & Custom SRAM:** **`192 B`** remaining verified free cave reserve (`70 B < 0x10000` incl. untouched `54 B` `Dead09EC2` @ `0x09EC2..0x09EF7` + `122 B >= 0x10000`); **`4 B`** boot-zeroed internal RAM used (`0xFFF408..0xFFF40B`, `~500 B` free + `136 B` ext SRAM `0x17C06..0x17C8D`). Full registry in [`docs/CAVES.md`](CAVES.md).

---

## 2. Released `v1.5.0` Feature Summary (Merged to `main` & `x-os`)
- **Oscillator Character & Analog Envelopes:** Sine wavefold, Tri phase-tilt, Saw parabolic bend; redesigned analog RC-charge / exponential Env 1 & Env 2 (`0.7 ms` instant attack, `251 ms` @ 12 o'clock decay/release, anti-stall floor).
- **Live CGRAM Parameter Graphics & Smart Readouts:** All-17-wave 10×8 glyphs + Line 1 `"Osc 1/2/3 Character"`, 4 Distortion curves + `BYP`, live 10×8 Filter response + `OPEN`, live 15×8 ADSR contour, live 15×8 3-Band EQ curve + signed Mid (`-64..+63`).
- **2-Page Distortion & EQ Menus + FX Workflow:** Distortion P1 (`Dst Type:`/`Dist Mix:`) → P2 (`Compensation:`/`Output Level:`), EQ P1 → P2 (`Pan Spread:`/`Output Level:`) with automatic Menu LED, simultaneous Stock Pan Mod LFO + Pan Spread, Synth Part 1 + Distortion boot-default, FX `1/2` & `1+2` lock, FX Select `Distortion ↔ EQ`.
- **Live Idle Telemetry & Boot Logo:** `12.5 Hz` idle telemetry (`X-OS    [V][BB][!] 000`) with `0..8` Voice Stack, 8-level Virus Battery CPU bar (`Y:$053C`), 400 ms Lightning Bolt, and custom 20×16 `X-OS` pixel boot logo (`0x088FC`).
- **Global LFO 3 + `Entropy` Macro + `MenuBtn 3` Submenu:** 3-way LFO Select + wired 3rd LED, `Waveform ▲` wrap-around / `Dest ▼` split, Bank 2 Rate/Depth knobs, 7 locked destinations (`Flt Cut/Res/Env`, `Dist Drv`, `Entropy`, `Amp Trem`, `LFO1+2FM`), and `MenuBtn 3` Pages 14 & 15 (`LFO 3 Unipolar` & `LFO 3 Init Phase`, wrap `15 ↔ 0`) with native Flash persistence (`patch[0xAD..0xAF, 0xB4, 0xB5 b0, 0xBC]`; `patch[0xB6]` blacklisted).
- **Standalone Patcher Sync:** `patcher/xos_patcher.py` updated to match `build_and_pack.py` bit-for-bit (incl. all Stages 2–6b hooks & bootloader guardrail) and published as `X-Station-XOS-Patcher_v1.5.0.exe` on GitHub Releases (`v1.5.0`).

---

## 3. Verification & Next Step
- **Automated Verification (`v1.5.0`):** `test_asm56367.py` **PASS**, `dsp_sim.py --check` **PASS**, Ghidra DSP (`3,656`w, `0` undecoded, `0` `lra`) **PASS**, Ghidra H8S (35 custom code ranges, `0` refs to `0x1862C`, `4` refs to `0x18632`) **PASS**, `xos_patcher.py --self-test` & standalone `.exe --self-test` byte-identical to `dist/xstation_xos_v1.5.0.syx` **PASS**.
- **Next Step:** `v1.5.0` is cleanly released on `main` and `x-os`; begin any future `v1.5.1+` / `v1.6.0` work on `dev` using the `192 B` H8S cave reserve in [`docs/CAVES.md`](CAVES.md) and `4`w DSP Main Tail (or reclaim P-RAM first if adding DSP features).
