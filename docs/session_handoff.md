# Session Handoff — Novation X-Station X-OS `v2.0.0` (Hardware-Verified `main` Release)

**Date:** 2026-12-31 | **Active Branch:** `dev` (in sync with `main` @ `v2.0.0`)  
**Hardware-Verified `main` Release:** **`v2.0.0`** (`dist/xstation_xos_v2.0.0.syx`, Grand Checksum **`0x039A6536E`**, SysEx Tag **`00 10 00 00 00`** → flash screen **`RCVE 2.0.00`**, Global **`XStation XOS` / `2.0.0`**, Boot Logo **`X-OS 2.0.0`**, `.syx` SHA-256 `0e88d600a7b9721541c0192766326b4a226d15fead6d19c614e2e0263c0ac7d9`).

---

## 1. Resource & Performance Snapshot (`v2.0.0`)
- **DSP56367 P-RAM:** **`3,658 / 3,660` P-words (`99.9%`, `7`w total free: `2`w Main Tail `P:$0E4A..$0E4B` + `3`w IVT1 + `2`w IVT2)** — `0` undecoded Ghidra DSP words, `0` `lra` instructions. IVT1 = `57/60`w, IVT2 = `190/192`w.
- **DSP56367 Internal RAM:** `1,648`w free X-RAM (`$2590..$2BFF` + `896`w `$1C80..$1FFF`), `2,255`w free Y-RAM (`$1331..$1BFF`; `Y_FX_PH_WAS` @ `$002F`, live `Y:$002E` untouched).
- **DSP56300Emu Full 32-Sample Block Cycles (`ctrl + rend + fx + awb`, 48 kHz budget `72,534` cyc, `1× SSAW7 + 24 dB Ladder`):**
  - `8v` (`0-MM`): Byp = `50,734` (`69.95%`) | **Active Stereo Phaser** ≈ `55,182` (**`76.08%`**) | **Phaser + Tube Dist + 3-Band EQ** ≈ `64,966` (**`89.57%`**)
  - `10v` (`0-MM`): Byp = `62,645` (`86.37%`) | **Active Stereo Phaser** ≈ `67,093` (**`92.50%`**) | **Phaser + Tube Dist + 3-Band EQ** ≈ `76,877` (`105.99%` uncapped — prevented on hw by `78%` ghost gate)
  - **Stereo Phaser solo cost:** Bypass = **`12` cyc (`0.02%`)**, Active = **`4,687` cyc (`6.46%`)**, notches **`-41.5 / -40.2 dB`** (`-44.0 / -42.7 dB` relative), passband **`+2.47 dB`**.
- **H8S/2320 Caves & Custom SRAM:** **`184 B`** verified free cave reserve (**`29 B < 0x10000`** + **`155 B >= 0x10000`**), `6 B` internal RAM (`0xFFF408..0xFFF40D`), `CGRAM 0x07` free, `26` in-place LCD overrides, Bootloader Guardrail (`0x00000..0x03FFF`) **PASS**. Full registry in [`docs/CAVES.md`](CAVES.md).

---

## 2. Latest Hardware-Verified Release (`v2.0.0` — Global Stereo 4-Stage FX Phaser, 12-Voice Ghost Release Intact)
- **Global Stereo 4-Stage All-Pass FX Phaser (`src/inc/fx_phaser.inc`, `101`w DSP, FX Block 2):**
  - Moved out of per-voice Filter Type 4 (`+64`w DSP, `+54 B` H8S) into post-distortion, pre-EQ FX Block 2 (`+12 dB Boost → 4-Mode Distortion → Global Stereo Phaser → 3-Band EQ → -3 dBFS Limiter`), funded by `+35`w zero-feature-cut compaction while keeping 12-voice Ghost Release (`N = 4`) 100% intact.
  - Direct-`r5` zero-copy `DO #$20 × DO #$04` TPT all-pass cascade on `Y_FX_PH_L/R` (`Y:$1326..$132F`), exponential triangle LFO (`vc_exp_lut`), loudness-compensated 50/50 mix `y = (1 - (1/3)*mix)*x + ((2/3)*mix)*ap4` (`+2.47 dB` passband / `-41.5 / -40.2 dB` notches @ `127`, 12-cyc True Bypass @ `0`), `±0.85` bipolar feedback via Q23-clamped `fz_fb_sat` (`tfr x0,a` hardened for Ladder/SVF/Phaser), `0°..180°` Stereo Spread, and `±2 oct` Sweep Center.
  - H8S FX Block 2: 3-way directional `fx_sel_hook` (`2 Phaser ↔ 4 Distortion ↔ 5 EQ`, physical Chorus/Phaser LED; non-Synth templates 100% stock), `"Phaser Level:"` (`0x0A73C`) → P1 (`PHASER_P1` @ `0x0A5B0`: `Phaser Rate :`/`Feedback:`) → P2 (`PHASER_P2` @ `0x087A2`, Menu LED ON: `Stereo Sprd :`/`Sweep Center:`), streamed via `phaser_hi08_send` (`0x121BC`) to `X:$04F5..$04F9` with native Flash save/recall (`0x118C8`).
- **Filter Type Cleanup:** Filter Type wraps cleanly `0..3` (`LP → BP → HP → 12 dB NOTCH → LP`).

---

## 3. Next Step
- `dev` and `main` are cleanly synced at hardware-verified **`v2.0.0`** (with `x-os` `main` pushed and `X-Station-XOS-Patcher_v2.0.0.exe` published on GitHub Releases). Start next development work on `dev` (`v2.0.1` / `v2.1.0`).
