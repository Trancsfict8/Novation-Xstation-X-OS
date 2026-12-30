# Session Handoff — Novation X-Station X-OS `v1.7.1` (Hardware-Verified & Released)

**Date:** 2026-12-29 | **Active Branch:** `dev` (in sync with `main` @ tag `v1.7.1` & `x-os` `main`)  
**Latest Hardware-Verified Release:** **`v1.7.1`** (`dist/xstation_xos_v1.7.1.syx`, Grand Checksum **`0x039A7E5AE`**, SysEx Tag **`00 0f 01 00 00`** → flash screen **`RCVE 1.7.01`**, Global **`XStation XOS` / `1.7.1`**, Boot Logo **`X-OS 1.7.1`**, `.syx` SHA-256 `d697391592d84d7e4b2ca04923cacccbd8b3b679c23710f944980dee26da80c7`).

---

## 1. Resource & Performance Snapshot (`v1.7.1`)
- **DSP56367 P-RAM:** **`3,659 / 3,660` P-words (`100.0%`, `1`w Main Tail free)** — `0` undecoded Ghidra DSP instructions, `0` `lra` instructions. IVT1 = `60/60`w, IVT2 = `192/192`w.
- **DSP56300Emu 8-Voice Cycles (32-sample block, 48 kHz budget `72,534` cyc):**
  - `0` active Mod Matrix + 24 dB Ladder: `9,580` ctrl + `43,434` render = `53,014` (**`73.1%`**)
  - `3` active Mod Matrix + 24 dB Ladder: `10,004` ctrl + `43,434` render = `53,438` (**`73.7%`**)
  - `3` active Mod Matrix + 4-Stage Phaser: `9,636` ctrl + `36,306` render = `45,942` (**`63.3%`**)
- **H8S/2320 Caves & Custom SRAM:** **`377 B`** verified free cave reserve (**`179 B < 0x10000`** + **`198 B >= 0x10000`**), **`6 B`** internal RAM (`0xFFF408..0xFFF40D`), `CGRAM 0x07` free, `26` safe in-place LCD overrides, permanent Bootloader Guardrail (`0x00000..0x03FFF`) **PASS**. Full registry in [`docs/CAVES.md`](CAVES.md).

---

## 2. Shipped Highlights in `v1.7.1`
- **32-Sample Block Engine & Zero-Feature-Cut Compaction:** 25-word zero-page `X:$08..$20` pool, 16 → 32 sample block lift (`0.67 ms` @ 48 kHz, cutting 8-voice 3-MM + 24 dB Ladder CPU `86.9% → 73.7%`), raised `vc_cpu_guard` (`$5C00` ~81% / `$6500` ~89%) + synced H8S Lightning Bolt, H8S `Osc 1/2/3 Pitch`/`PitchMod` dedup (`+235 B` net H8S reserve gain vs `v1.6.3`).
- **Analog 24 dB Resonance Bass Comp (`c = 0.50`) & Bypass Cutoff Tracking:** Exact `u = x_in - k*(y4 - 0.5*x_in)` feedback comp (`+8.56 dB` low-end retained) + continuous `VS_FILT_CUR` tracking during Wide-Open LP Bypass (`OPEN`).
- **Per-Voice 4-Stage Phaser (`Type 4`, `"PHASER   "`):** Dual-notch per-voice phaser (`-43 dB` notches, `0..0.85` feedback, `63.3%` 8-voice CPU) + procedural 2-notch 10×8 LCD glyph.
- **Mod Matrix Destinations `11..14` + `>` 5-Char Layout:** `FLTDC`, `FLTSU`, and sequential Cross-Mod `M2AMT`/`M3AMT` (`M1 → M2AM → M2 → M3AM → M3`).
- **Arp Time Division (`MenuBtn 4` P7) & Osc Semitone `-24..+24`:** All 16 stock Arp Clock Divisions (`patch[0x55]`) + widened Osc 1/2/3 Semitone (`CC 40/48/56`, `64 = 0` legacy center, Pot & Encoder).
- **LFO Engine Upgrades & LFO 3 Delay (`MenuBtn 3` P16):** True free-running global `Common = ON` LFO 1/2 (`Y:$0538..$0539`), instant Block-0 output at `Delay = 0`, and **LFO 3 Delay** (`0..127`, every Note-On reset, `patch[0x59]`, stock exp curve).

---

## 3. Clean Baseline for Next Session
- Working tree is clean on `dev`, aligned with `main` (`v1.7.1`) and public `x-os` (`main` + `v1.7.1` GitHub Release).
- Headroom for future `v1.7.2+` / `v1.8.0` work: **`1`w DSP P-RAM** (requires DSP compaction before adding new DSP features), **`377 B` H8S ROM caves** (`179 B < 0x10000` + `198 B >= 0x10000`), **`CGRAM 0x07`**, and **2,416w X-RAM / 2,268w Y-RAM**.
