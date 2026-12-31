# Session Handoff — Novation X-Station X-OS `v1.7.2` (Hardware-Verified & Released)

**Date:** 2026-12-30 | **Active Branch:** `dev` (in sync with `main` @ tag `v1.7.2` & `x-os` `main`)  
**Latest Hardware-Verified Release:** **`v1.7.2`** (`dist/xstation_xos_v1.7.2.syx`, Grand Checksum **`0x0399B5319`**, SysEx Tag **`00 0f 02 00 00`** → flash screen **`RCVE 1.7.02`**, Global **`XStation XOS` / `1.7.2`**, Boot Logo **`X-OS 1.7.2`**, `.syx` SHA-256 `8e7c5df97325767e2b4f2af4046fc0c9ce6e9115d779bf735594bc258a90da57`).

---

## 1. Resource & Performance Snapshot (`v1.7.2`)
- **DSP56367 P-RAM:** **`3,627 / 3,660` P-words (`99.1%`, `33`w Main Tail free)** — `+32`w reclaimed vs `v1.7.1`; `0` undecoded Ghidra DSP words, `0` `lra` instructions. IVT1 = `60/60`w, IVT2 = `192/192`w.
- **DSP56300Emu 8-Voice Cycles (32-sample block, 48 kHz budget `72,534` cyc):**
  - `0-MM` + 24 dB Ladder (1× Saw): `9,237` ctrl + `43,450` render = `52,687` (**`72.64%`**)
  - `3-MM` + 24 dB Ladder (1× Saw): `9,677` ctrl + `43,450` render = `53,127` (**`73.24%`**)
  - `3-MM` + 4-Stage Phaser (1× Saw): `9,309` ctrl + `36,322` render = `45,631` (**`62.91%`**)
  - `0-MM` + 24 dB Ladder (1× `SSAW7` `G4`): `9,853` ctrl + `42,250` render = `52,103` (**`71.83%`**, `-5.30%` vs `v1.7.1`)
  - `3-MM` + 24 dB Ladder (1× `SSAW7` `G4`): `10,293` ctrl + `42,250` render = `52,543` (**`72.44%`**)
  - `0-MM` + 24 dB Ladder (2× `SSAW7` `G4`): `11,749` ctrl + `52,802` render = `64,551` (**`88.99%`**)
  - `3-MM` + 24 dB Ladder (2× `SSAW7` `G4`): `12,189` ctrl + `52,802` render = `64,991` (**`89.60%`**)
  - `3-MM` + 4-Stage Phaser (1× `SSAW7` `G4`): `9,925` ctrl + `35,122` render = `45,047` (**`62.10%`**)
- **H8S/2320 Caves & Custom SRAM:** 100% unchanged from `v1.7.1` (`0` H8S code diffs); **`377 B`** verified free cave reserve (**`179 B < 0x10000`** + **`198 B >= 0x10000`**), **`6 B`** internal RAM (`0xFFF408..0xFFF40D`), `CGRAM 0x07` free, `26` safe in-place LCD overrides, permanent Bootloader Guardrail (`0x00000..0x03FFF`) **PASS**. Full registry in [`docs/CAVES.md`](CAVES.md).

---

## 2. Shipped Highlights in `v1.7.2`
- **All-Naive `SSAW7` (`Wave 8`, `-32`w DSP, `-5.30%` 8-Voice CPU):** Removed `osc_w8_supersaw`'s `$010000` crossover branch & mipmap loop; all pitches route cleanly through `oss_naive_path` + $f_0$-tracking `oss_hpf` (authentic JP-8000 upper-register shimmer, zero crossover seam across the keyboard).
- **Zero-Cycle Boot-Aligned `X_MIP_CLEAN` for `Fat Saw` (`Wave 9`, `+4`w DSP, `0` Runtime Cycles):** Negated odd-`k` harmonic weights in `boot_gen_saw_8bands` (reset @ `idx = 128` matching `ow9_naive_loop`), fixing the 180° `$010000` (`F#3`/`G3`) phase inversion and eliminating BPSK sideband buzzing (`~39–43 dB` rejection under pitch LFO/Entropy).
- **4 Bit-Exact Main Tail Compactions (`-4`w DSP):** Zero-page `X_P_FFFFFF` load (`voice_ctrl.inc`), redundant `tst b`/`tst a` removals (`voice_ctrl.inc`), and redundant `nop` removal (`osc_engine.inc`).

---

## 3. Clean Baseline for Next Session
- Working tree is clean on `dev`, aligned with `main` (`v1.7.2`) and public `x-os` (`main` + `v1.7.2` GitHub Release).
- Headroom for future `v1.7.3+` / `v1.8.0` work: **`33`w DSP P-RAM**, **`377 B` H8S ROM caves** (`179 B < 0x10000` + `198 B >= 0x10000`), **`CGRAM 0x07`**, and **2,416w X-RAM / 2,268w Y-RAM**.
