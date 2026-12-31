# Session Handoff — Novation X-Station X-OS `v2.0.0` (Staged on `dev`, Awaiting Hardware Verification)

**Date:** 2026-12-31 | **Active Branch:** `dev` (ahead of `main` @ `v1.7.3`)  
**Staged `dev` Build:** **`v2.0.0`** (`dist/xstation_xos_v2.0.0.syx`, Grand Checksum **`0x039A892F8`**, SysEx Tag **`00 10 00 00 00`** → flash screen **`RCVE 2.0.00`**, Global **`XStation XOS` / `2.0.0`**, Boot Logo **`X-OS 2.0.0`**, `.syx` SHA-256 `12ef3cd5023d75d7abe2147951b9f3cc1a905aad77ceb4d4b3286b5d58206513`).  
**Last Hardware-Verified `main` Release:** **`v1.7.3`** (`dist/xstation_xos_v1.7.3.syx`, Grand Checksum **`0x039BE6CAF`**, `RCVE 1.7.03`).  
*(Version note: Novation's H8S/2320 bootloader packs `minor` in 3 bits `0..7` of `(major<<3)|minor`, so `v2.0.0` is the next valid milestone version after `1.7.x`.)*

---

## 1. Resource & Performance Snapshot (`v2.0.0`)
- **DSP56367 P-RAM:** **`3,653 / 3,660` P-words (`99.8%`, `12`w total free: `7`w Main Tail + `3`w IVT1 + `2`w IVT2)** — `0` undecoded Ghidra DSP words, `0` `lra` instructions. IVT1 = `57/60`w, IVT2 = `190/192`w.
- **DSP56367 Internal RAM:** `1,648`w free X-RAM (`$2590..$2BFF` + `896`w `$1C80..$1FFF`), `2,255`w free Y-RAM (`$1331..$1BFF`; `Y_FX_PH_WAS` @ `$002F`, live `Y:$002E` untouched).
- **DSP56300Emu Full 32-Sample Block Cycles (`ctrl + rend + fx + awb`, 48 kHz budget `72,534` cyc, `1× SSAW7 + 24 dB Ladder`):**
  - `8v` (`0-MM`): Byp = `51,099` (`70.45%`) | **Active Stereo Phaser** = `55,421` (**`76.41%`**) | **Phaser + Tube Dist + 3-Band EQ** = `64,977` (**`89.58%`**)
  - `8v` (`3-MM`): Byp = `51,523` (`71.03%`) | **Active Stereo Phaser** = `55,845` (**`76.99%`**) | **Phaser + Tube Dist + 3-Band EQ** = `65,401` (**`90.17%`**)
  - `10v` (`0-MM`): Byp = `62,954` (`86.79%`) | **Active Stereo Phaser** = `67,276` (**`92.75%`**) | **Phaser + Tube Dist + 3-Band EQ** = `76,832` (`105.93%` uncapped — prevented on hw by `78%` ghost gate)
  - `10v` (`3-MM`): Byp = `63,484` (`87.52%`) | **Active Stereo Phaser** = `67,806` (**`93.48%`**) | **Phaser + Tube Dist + 3-Band EQ** = `77,362` (`106.66%` uncapped — prevented on hw by `78%` ghost gate)
  - **Stereo Phaser solo cost:** Bypass = **`12` cyc (`0.02%`)**, Active = **`4,556` cyc (`6.28%`)**, notches `-43.9 / -42.6 dB`, passband `-0.03 dB`.
- **H8S/2320 Caves & Custom SRAM:** **`184 B`** verified free cave reserve (**`29 B < 0x10000`** + **`155 B >= 0x10000`**), `6 B` internal RAM (`0xFFF408..0xFFF40D`), `CGRAM 0x07` free, `26` in-place LCD overrides, Bootloader Guardrail (`0x00000..0x03FFF`) **PASS**. Full registry in [`docs/CAVES.md`](CAVES.md).

---

## 2. Latest Stage (`v2.0.0` — Global Stereo 4-Stage FX Phaser, 12-Voice Ghost Release Intact)
- **Moved 4-Stage Phaser out of Filter Type 4 (`+64`w DSP, `+54 B` H8S) + Safe Zero-Feature-Cut Compaction (`+35`w DSP):**
  - Filter Type wraps cleanly `0..3` (`LP → BP → HP → 12 dB NOTCH`), keeping `Analog/Digital`, `Tube/Hard/Wrap OD`, `c=0.50` bass comp, and 12-voice Ghost Release (`N = 4`, `v = 0..7 + 8..11`) **100% intact**.
  - Compaction: shared `fz_fb_sat`, inlined `boot_init_zp_pool`, compacted `vc_ghost_handoff` (`best_r1`, `vgh_oldp_ptr`), `osc_engine.inc` parallel folds (incl. `-32 cyc/v` `oss_hpf`), `voice_ctrl.inc`/`fx_dist.inc`/`audio_io.inc`/`main.asm` folds.
- **Global Stereo 4-Stage All-Pass FX Phaser (`src/inc/fx_phaser.inc`, `97`w DSP, FX Block 2):**
  - Signal chain: `+12 dB Boost → 4-Mode Distortion → Global Stereo Phaser → 3-Band EQ → -3 dBFS Limiter`.
  - Direct-`r5` zero-copy `DO #$20 × DO #$04` TPT all-pass cascade on `Y_FX_PH_L/R` (`Y:$1326..$132F`), exponential triangle LFO (`vc_exp_lut`), `y = x + 0.5*mix*(ap4 - x)`, `±0.85` bipolar feedback (`fz_fb_sat`), `0°..180°` Stereo Spread, `±2 oct` Sweep Center, 12-cyc True Bypass.
- **H8S FX Block 2 Control Surface (`0x118C8` native Flash Save/Recall; Init Level = `0`, 100/100 `1.3.0.syx` bypassed):**
  - 3-way directional `fx_sel_hook` (`2 Phaser ↔ 4 Distortion ↔ 5 EQ`, lighting physical **Chorus/Phaser LED**; non-Synth templates remain 100% stock `0..5`).
  - `Chor_Level` (`0x0A73C`) relabeled `"Phaser Level:"` → **Page 1 (`PHASER_P1` @ `0x0A5B0`)**: `Phaser Rate :` (`FX+0x16`) / `Feedback:` (`FX+0x19`, signed `-64..+63`) → **Page 2 (`PHASER_P2` @ `0x087A2`, Menu LED ON)**: `Stereo Sprd :` (`FX+0x17`) / `Sweep Center:` (`FX+0x18`).
  - `phaser_hi08_send` (`0x121BC`, helpers @ `0x11E50`) chained from `s6_lfo3_from_fx` (`0x12DEA`) streaming live Part 1 FX (`0x1B300`) contiguously to `X:$04F5..$04F9`.

---

## 3. Hardware Verification Checklist (`dist/xstation_xos_v2.0.0.syx`) & Next Step
- [ ] Flash `dist/xstation_xos_v2.0.0.syx` → verify `RCVE 2.0.00`, Boot Logo `X-OS 2.0.0`, Global `XStation XOS / 2.0.0`.
- [ ] Press FX Select Up/Down in Synth Mode → verify clean directional cycle `Phaser (Chorus LED) ↔ Distortion (Dist LED) ↔ EQ (EQ LED)` and verify non-Synth template stays stock `0..5`.
- [ ] Verify existing Init & `1.3.0.syx` presets recall with `Phaser Level: 0` (exact dry bypass, 0 coloration).
- [ ] Sweep `Phaser Level` (`0..127`), Page 1 (`Phaser Rate`, signed `Feedback -64..+63`), and Page 2 (`Menu LED ON`: `Stereo Sprd 0..127`, `Sweep Center 0..127`); save & recall a patch to confirm Flash persistence.
- [ ] Verify Filter Type button cycles `LP → BP → HP → NOTCH → LP` cleanly and 12-Voice Ghost Release blooms cleanly with Active Stereo Phaser on `8v` chords + no overruns when engaging Dist + EQ simultaneously.
- **Next Step:** After hardware sign-off on `v2.0.0`, add consolidated `v2.0.0` entry to `CHANGELOG.md`, merge `dev → main`, push `Cleanroom/` subtree split to `x-os` `main`, build & self-test `X-Station-XOS-Patcher_v2.0.0.exe`, and publish GitHub Release `v2.0.0`.
