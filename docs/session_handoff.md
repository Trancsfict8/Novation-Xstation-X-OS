# Session Handoff — Novation X-Station X-OS `v1.7.2` (Pending Hardware Verification on `dev`)

**Date:** 2026-12-30 | **Active Branch:** `dev` (ahead of `main` @ `v1.7.1`)  
**Candidate Build (`dev`, unverified on hardware):** **`v1.7.2`** (`dist/xstation_xos_v1.7.2.syx`, Grand Checksum **`0x0399B5319`**, SysEx Tag **`00 0f 02 00 00`** → flash screen **`RCVE 1.7.02`**, Global **`XStation XOS` / `1.7.2`**, Boot Logo **`X-OS 1.7.2`**, `.syx` SHA-256 `8e7c5df97325767e2b4f2af4046fc0c9ce6e9115d779bf735594bc258a90da57`).  
**Last Hardware-Verified Release (`main` & `x-os`):** **`v1.7.1`** (`dist/xstation_xos_v1.7.1.syx`, Grand Checksum **`0x039A7E5AE`**, SHA-256 `d697391592d84d7e4b2ca04923cacccbd8b3b679c23710f944980dee26da80c7`).

---

## 1. Resource & Performance Snapshot (`v1.7.2`)
- **DSP56367 P-RAM:** **`3,627 / 3,660` P-words (`99.1%`, `33`w Main Tail free)** — `-32`w reclaimed vs `v1.7.1`; `0` undecoded Ghidra DSP words, `0` `lra` instructions. IVT1 = `60/60`w, IVT2 = `192/192`w.
- **DSP56300Emu 8-Voice Cycles (32-sample block, 48 kHz budget `72,534` cyc):**
  - `0-MM` + 24 dB Ladder (1× Saw): `9,237` ctrl + `43,450` render = `52,687` (**`72.64%`**)
  - `3-MM` + 24 dB Ladder (1× Saw): `9,677` ctrl + `43,450` render = `53,127` (**`73.24%`**)
  - `3-MM` + 4-Stage Phaser (1× Saw): `9,309` ctrl + `36,322` render = `45,631` (**`62.91%`**)
  - `0-MM` + 24 dB Ladder (1× `SSAW7` `G4`): `9,853` ctrl + `42,250` render = `52,103` (**`71.83%`**, `-3,840` cyc / `-5.30%` vs `v1.7.1` `77.13%`)
  - `3-MM` + 24 dB Ladder (1× `SSAW7` `G4`): `10,293` ctrl + `42,250` render = `52,543` (**`72.44%`**)
  - `0-MM` + 24 dB Ladder (2× `SSAW7` `G4`): `11,749` ctrl + `52,802` render = `64,551` (**`88.99%`**)
  - `3-MM` + 24 dB Ladder (2× `SSAW7` `G4`): `12,189` ctrl + `52,802` render = `64,991` (**`89.60%`**)
  - `3-MM` + 4-Stage Phaser (1× `SSAW7` `G4`): `9,925` ctrl + `35,122` render = `45,047` (**`62.10%`**)
- **H8S/2320 Caves & Custom SRAM:** 100% unchanged from hardware-verified `v1.7.1` (only 3 version bytes differ outside `0x0E00C..0x10AF6`: `0x001B9`, `0x03518`, `0x10C65`); **`377 B`** free cave reserve (`179 B < 0x10000` + `198 B >= 0x10000`), **`6 B`** internal RAM (`0xFFF408..0xFFF40D`), `CGRAM 0x07` free, `26` LCD overrides, Bootloader Guardrail (`0x00000..0x03FFF`) **PASS**.

---

## 2. Changes in `v1.7.2` (on `dev`, Pending Hardware Verification)
- **Root Cause Fixed:** `X_MIP_CLEAN` had its saw reset at `idx = 0` while raw signed naive phase `b1` wrapped at `idx = 128` — an exact **180° phase inversion** across the `$010000` (`187.5 Hz` @ 48 kHz / `172.3 Hz` @ 44.1 kHz, `F#3`/`G3`) crossover that caused chaotic BPSK odd-harmonic sideband explosion under pitch modulation (LFO / Entropy / Vibrato).
- **All-Naive `SSAW7` (`Wave 8`, `-32w` DSP, `-5.30%` 8-voice CPU):** Removed `osc_w8_supersaw`'s `$010000` branch & mipmap loop in `src/inc/osc_engine.inc`; all pitches route through `oss_naive_path` + $f_0$-tracking `oss_hpf` (authentic JP-8000 architecture, zero crossover seam).
- **Zero-Cycle Boot-Aligned `X_MIP_CLEAN` for `Fat Saw` (`Wave 9`, `+4w` DSP, `0` runtime cycles):** Negated odd-`k` harmonic weights in `boot_gen_saw_8bands` (`bgs_flat_top`), shifting `X_MIP_CLEAN` by 180° (reset @ `idx = 128`) to match `ow9_naive_loop` seamlessly.
- **4 Bit-Exact Main Tail Compactions (`-4w` DSP):** `X_P_FFFFFF` zero-page load (`voice_ctrl.inc`), redundant `tst b` / `tst a` removals (`voice_ctrl.inc`), and redundant `nop` removal before `do #$20` (`osc_engine.inc`).
- **Verification Gates (`ALL PASS`):** `test_asm56367.py`, `dsp_sim.py --check` (incl. live `DSP56300Emu` `F#3`/`G3` `41.5 Hz ±80c` pitch-mod crossover gates: `±2·f_mod` sidebands `-49.7` to `-54.3 dB`, `>35 dB` below fundamental), `build_and_pack.py --verify-ghidra` (`0` undecoded / `0` `lra` / bootloader PASS), `xos_patcher.py --self-test` (byte-identical `.syx`).

---

## 3. Pending Hardware Verification Checklist (`v1.7.2`)
1. Flash `dist/xstation_xos_v1.7.2.syx` (verify `RCVE 1.7.02`, boot `X-OS 1.7.2`, Global `1.7.2`).
2. Test **`SSAW7` (Wave 8)** and **`Fat Saw` (Wave 9)** across **`F#3` / `G3` / `G#3`** with heavy pitch LFO, Entropy, and pitch-bend sweeps across `172–196 Hz` — confirm zero chaotic buzz/crackling and smooth pitch glide.
3. Verify 8-voice `SSAW7` + 24 dB Ladder CPU bar improvement and dual `SSAW7` chords.
4. Once hardware-verified: update `CHANGELOG.md`, merge `dev` → `main`, tag `v1.7.2`, and publish to `x-os`.
