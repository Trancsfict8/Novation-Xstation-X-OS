# Session Handoff — Novation X-Station X-OS `v1.6.3` (`v1.6.0b` Final Polish on `dev`)

**Date:** 2026-12-27 | **Current Branch:** `dev` (`v1.6.3`: Split Exponential `AMPR`/`AMPD` Mod Matrix, pre-hardware test)  
**Last Hardware-Verified Release (`main` & `x-os`):** **`v1.5.2`** (`dist/xstation_xos_v1.5.2.syx`, Grand Checksum `0x039179519`, `RCVE 1.5.02`).  
**Last Hardware-Verified `dev` Baseline:** **`v1.6.0a`** + **`v1.6.1`** (`e80aace`) + **`v1.6.2`** (`232c600`).  
**Current `dev` Candidate Build:** **`v1.6.3`** (`dist/xstation_xos_v1.6.3.syx`, Grand Checksum **`0x039968EE3`**, SysEx Tag **`00 0e 03 00 00`** → flash screen **`RCVE 1.6.03`**, Global **`XStation XOS` / `1.6.3`**, Boot Logo **`X-OS 1.6.3`**, `patcher/xos_patcher.py` byte-identical SHA-256 `d313248690332ae3a70a99ad1659d582d7633d6cf72eb8c068e1638a4044c6ff`).

---

## 1. Resource & Guardrail Snapshot (`v1.6.3`)
- **DSP56367 P-RAM:** **`3,659 / 3,660` P-words (`100.0%`, `1`w Main Tail free)** — `0` undecoded Ghidra DSP words, `0` `lra` instructions. IVT1 = `60/60`w, IVT2 = `192/192`w.
- **DSP56300Emu 8-Voice Cycles (48 kHz budget `~36,267` cyc):** 0 active slots (`X_MM_ANY=0`) = `8,847` ctrl + `21,948` render (`30,795` tot, `84.9%`); 3 active slots (`AMPD`/`AMPR`/`L1RT`) = `9,567` ctrl + `21,948` render (`31,515` tot, `86.9%`; **`+720` ctrl cyc across all 8 voices**).
- **H8S/2320 Caves & Custom SRAM:** **`142 B`** remaining verified free cave reserve (**`44 B < 0x10000`** + **`98 B >= 0x10000`**, `0 B` delta); `0` undecoded Ghidra H8S instructions; **`6 B`** boot-zeroed internal RAM (`0xFFF408..0xFFF40D`). Full map in [`docs/CAVES.md`](CAVES.md).
- **Bootloader Guardrail (`0x00000..0x03FFF`):** **`PASS`** before & after `.syx` round-trip.
- **CGRAM Slots (`0x00..0x08`):** `0x02..0x04` (live Osc/Dist/Filter+Notch/ADSR/EQ graphics), `0x05` (Voice Stack), `0x06` (CPU Meter), **`0x07` FREE**, `0x08` (Lightning Bolt).

---

## 2. Implemented in `v1.6.3` (Emulation + Ghidra Verified, Pending Hardware Test)
1. **Replace `6:DETU` with `6:AMPR` (Amp Release) & Split `10:AMPD` (Amp Decay Only):**
   - **H8S (`scripts/build_and_pack.py`):** In-place 4-char swap `"DETU"` → `"AMPR"` at index `6` in `MM_DST_NAMES` (`0x0A5B0`, `0 B` extra): `0:OFF, 1:CUT, 2:RES, 3:DRV, 4:CHAR, 5:PITC, 6:AMPR, 7:L1RT, 8:L2RT, 9:LFAM, 10:AMPD`.
   - **DSP (`src/inc/defs.inc`, `src/inc/voice_ctrl.inc`):** Removed `Y_MM_DETUNE` from `vc_calc_osc` (`-4w`, keeping Stage 6 LFO 3 `Y_L3_DETUNE` Entropy drift intact), repurposed `Y:$0006` as `Y_MM_AMPR`, and expanded per-voice contiguous commit `Y:$0006..$000A` → `X_VSTATE+$26..$2A` (`VS_MM_REL`, `VS_MM_LFO1R`, `VS_MM_LFO2R`, `VS_MM_LFOA`, `VS_MM_DEC`; `3w`/voice free at `+$2B..+$2D`).
2. **Full-Range Exponential Scaling for `AMPD` & `AMPR` (`src/inc/voice_ctrl.inc`):**
   - Inlined `vc_remap_rate` (`-2w`) into `vc_env_step` and routed `VS_MM_DEC` exclusively on Env 1 **Decay** and `VS_MM_REL` exclusively on Env 1 **Release** (Env 2 and Env 1 Attack are 100% bit-exact untouched).
   - Subtracts `1.5 × mod` in 56-bit `log2` space (`±11.8` octaves @ bipolar LFO `±0.492`, spanning the full `10.37`-octave `0..127` slider curve) with clean `[$140000, $670000]` clamping (`~8.84 s` max without stalling, `~6.32 ms` min without overflow; reuses `y1 == $670000` to save `1w`).
- *Earlier unmerged `dev` stages:* **`v1.6.2`** (`232c600`, LFO 3 `Dest 7: OFF`, split exp `L1RT`/`L2RT`), **`v1.6.1`** (`e80aace`, 3-Slot Mod Matrix UI/HI08/6 patch bytes `0x7C/0x8B`, `0xD0/0x47`, `0x5F/0x60`, `VX_ENV1_PEAK` Amp Env Velocity fix + `VX_VEL`), **`v1.6.0a`** (Noise LFO, Colored Noise Env 2, `MenuBtn 2` Filter Model/OD + `12 dB Notch`, intense `Waves 12..16`).

---

## 3. Hardware Verification Checklist (`dist/xstation_xos_v1.6.3.syx`) & Next Step
- Flash **`dist/xstation_xos_v1.6.3.syx`** (`RCVE 1.6.03`), then confirm on physical X-Station:
  1. **`AMPD` Full-Range Sweep:** Route `LFO1 -> AMPD` (`10`) at `+63` with Amp Decay = `0` (sweeps cleanly from snappy ~6 ms up to long ~8.8 s decay without hanging, while Release and Env 2 stay unchanged) and at `-64` with Amp Decay = `127` (sweeps down to snappy ~6 ms).
  2. **`AMPR` Full-Range Sweep:** Confirm Mod Matrix DST `6` displays `"AMPR"`, route `LFO1 -> AMPR` at `+63` (Release = `0`) and `-64` (Release = `127`), verifying full `0..127` independent Release modulation without affecting Decay or Env 2.
  3. **Entropy Sanity Check:** Confirm LFO 3 `Dest = Entropy` still applies opposing Osc 1/2 drift cleanly.
- **After hardware sign-off:** Consolidate `v1.6.0a..v1.6.3` into `CHANGELOG.md`, merge `dev → main`, push `Cleanroom/` subtree split to `x-os`, build `X-Station-XOS-Patcher_v1.6.3.exe`, and publish GitHub Release per [`docs/RULES.md`](RULES.md).
