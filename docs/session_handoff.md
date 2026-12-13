# Session Handoff — Novation X-Station X-OS v1.1.2 (Dev / Hardware-Test Gate)

**Date:** 2026-12-13  
**Branch:** `dev` (**PENDING HARDWARE VERIFICATION — do NOT merge/push to `x-os/main` until hardware-verified!**)  
**Previous Verified v1.0.0 Baseline:** `feat/cleanroom-engine` (`1f36c61`)  
**Current Flash Artifact:** `dist/xstation_xos_v1.1.2.syx` (Grand Checksum **`0x039029686`**, SysEx Tag **`00 09 02 00 00`** → hardware flash screen **`RCVE 1.1.02`**, Global screen **`XStation XOS` / `1.1.2`**)

---

## 0. v1.1.2 Gain Staging Update (+12 dB Default Loudness)
- **Pre-FX `+12 dB` (`×4`) Synth Bus Make-Up (`synth_bus_boost`, `fx_eq.inc` IVT pocket):**
  - Boosts `Y_MIX_BUF_L/R[16]` by `+12 dB` (`asl #$02`) right at the top of `fx_process_block`, bringing nominal single-voice output from `-30 dBFS` → **`-18 dBFS`** (`4×` louder) and 4-voice chords to `-6 dBFS`, naturally level-matching dry synth with Distortion and improving EQ fixed-point SNR.
- **Matched Distortion Drive (`fx_dist.inc`):** Adjusted `fxd_clip` shift `asl #$0c` → `asl #$0a` (`1024×` on `+12 dB` bus = identical `+72 dB` total drive).
- **Raised Brickwall Limiter Ceiling (`awb_master_limiter`, `main.asm`):** Raised ceiling from `-6 dBFS` (`$400000`) to **`-3 dBFS` (`$5A8279` = `0.7071`)** for punchier overall output while preserving 3 dB of brickwall headroom before `fz_sat`.
- **P-RAM Footprint:** **`3,654 / 3,660` P-words (`99.8%`)** (`6`w tail + `20`w in `P:$00EC..$00FF` + `10`w in `P:$0034..$003D` = `36`w free, `0` undecoded Ghidra words).

## 0b. v1.1.1 Patch Fixes (from Hardware Test Feedback on v1.1.0)
1. **Pegged CPU LEDs Fixed (`src/inc/audio_io.inc`):**
   - Root cause: `movep x:<<M_PRRC,a` (`M_PRRC = $FFFFBE` in `$FFFF80..$FFFFBF`) assembled as `044EBE` (`movec la,a`) instead of reading/writing `M_PRRC`, so LED bits 0/1/2/5 were never cleared once lit.
   - Fix: Restored the 4 verified 1-word `bclr #$00/$01/$02/$05,x:<<M_PRRC` (`013E00..013E05`) instructions (Ghidra & `DSP56300Emu` verified: LEDs clear cleanly to `0x00` once hold expires).
2. **Master Output Brickwall Safety Limiter (`awb_master_limiter`, `P:$0004..$0033` IVT pocket):**
   - Added stereo-linked peak-tracking brickwall safety limiter at **`-6 dBFS` (`$400000`)** right before `fz_sat` in `audio_write_block`: 100% transparent (`0` audio-rate multiply cycles) below `-6 dBFS`, instant attack (`0` overshoot on sudden Distortion/chord bursts), smooth ~21 ms release (`>> 6`), followed by `fz_sat` soft-clip protection.
3. **Distortion Turn-On Jump Tamed (`src/inc/fx_dist.inc`):**
   - Rescaled Distortion Compensation floor (`0.5*X_DIST_COMP + 0.4375`, `-20 dB .. -47 dB` across Comp `0..127`) and slowed `Y_FX_DIST_CUR` engage slew (`>> 5`, ~11 ms) so jumping Distortion on from 0 stays level-matched and never blasts the output.
- **P-RAM Footprint:** **`3,653 / 3,660` P-words (`99.8%`)** (`7`w tail + `30`w in `P:$00E2..$00FF` + `10`w in `P:$0034..$003D` = `47`w free, `0` undecoded Ghidra words).

---

## 1. What Changed in v1.1.0 (on `dev`)

1. **Single-Source-of-Truth Versioning & Workflow Rules (`VERSION`, `docs/RULES.md`, `scripts/build_and_pack.py`):**
   - `VERSION` (`1.1.0`) automatically updates the Global OS screen (`0x03502` `'XStation XOS'`, `0x0350F` `'     1.1.0 '`), ROM bootloader header (`0x001B8..0x001B9` = `09 00`), and `.syx` 5-byte `tag` (`00 09 00 00 00` → `RCVE 1.1.00`).
   - Added 23 safe in-place LCD overrides in `config/lcd_overrides.json` for permanently bypassed FX blocks (Delay, Reverb, Chorus/Phaser, Compressor → `'no control'` / `'bypassed'`).
2. **Phase A — Cycle & P-RAM Optimizations (P1–P8 partial, `-70` P-words):**
   - **P1/P2 (`filter_zdf.inc`):** Eliminated `x:(r0+$00..$02)` spills in 12 dB SVF; parallelized 24 dB Ladder `s1..s4` MACs & 1-cycle pointer rewinds (`n0`/`n2`).
   - **P3 (`voice_ctrl.inc`):** Replaced per-voice `mpy` pointer math with `r0/r3/r4/r5` stride stepping; shared `vc_mix_chk` helper; removed zero-stall `nop`s.
   - **P4 (`fx_dist.inc` + `defs.inc`):** Replaced manual 8-word FIR copies with 4-aligned hardware modulo ring buffers (`m5=3`, `m1=3` at `Y:$1190/$1194/$119C/$11A0`); removed 4 dead `Y_FX_DIST_*` equates.
   - **P5/P8 (`voice_audio.inc`, `audio_io.inc`):** Fused L/R amp ramp loop; pipelined `awb_scale_stereo`; branchless DMA half reload & single-mask `M_PRRC` LED clear (lazy DAX Port D init left untouched).
   - **P6 (`fx_eq.inc`):** Moved 5 EQ constants into `X_EQ_CONSTS` (`X:$2200..$2204`) for 0-cycle parallel X-loads.
   - **P7 (`osc_engine.inc`):** Hoisted `inc` in `ow9_mip_loop`, reused `fz_sat` in `osc_w10_wavefold`, shared colored noise preamble, removed zero-stall `nop`s.
3. **Phase B — Newly Wired Synth Parameters (`+65` P-words):**
   - **LFO 1 & 2 Delay / Fade-In + Mode:** Wired `VX_LFO1/2_MODE` (`+$54/+$5C`, bipolar/unipolar DC offset), `VX_LFO1/2_DELAY` (`+$55/+$5D`), and `VX_LFO1/2_DSYNC` (`+$56/+$5E`) using stock per-voice `VY_LFO1_DLY` (`+$0A`) & `VY_LFO2_DLY` (`+$0D`) with Fade-In (`bit 22/23`) and Gate Delay (`bit 16/19`) resets on Note-On.
   - **Mixer Level Mod Depths:** Wired `VX_MIX_O1_M1` (`+$2B`, LFO 1), `VX_MIX_O1_M2` (`+$2C`, LFO 2), `VX_MIX_O2_MOD` (`+$29`, LFO 2), `VX_MIX_O3_MOD` (`+$27`, Env 2), `VX_MIX_N_MOD` (`+$2E`, LFO 1), and `VX_MIX_R_MOD` (`+$30`, LFO 1).
   - **Part 1 Controllers Verified:** Confirmed from stock `dsp_stage2.asm` (`P:$0444`) that stock DSP smooths only `X:$0021..$0027` (`Y:$0062..$0068`) — existing Part 0 MW/AT/Breath smoother is 100% stock-exact.

---

## 2. P-Word Breakdown (v1.0.0 → Phase A → v1.1.0 Phase B)

- **Total P-RAM Footprint:** **`3,644 / 3,660` P-words (`99.6%`)** — **`16`w tail + `30`w in `P:$00E2..$00FF` + `46`w in `P:$0010..$003D` = `92` P-words free** (`0` undecoded words in Ghidra `helloworld_verified.asm`).

| Module | v1.0.0 | Phase A | v1.1.0 (Phase B) | Net Delta |
|---|---:|---:|---:|---:|
| `src/main.asm` | 19 | 19 | 19 | 0 |
| `src/inc/fx_eq.inc` (`P:$0040..$00E1`) | 164 | 162 | 162 | -2 |
| `src/inc/hw_init.inc` | 209 | 209 | 209 | 0 |
| `src/inc/hi08.inc` | 49 | 49 | 49 | 0 |
| `src/inc/audio_io.inc` | 243 | 223 | 223 | -20 |
| `src/inc/voice_ctrl.inc` | 1,095 | 1,064 | 1,120 | +25 |
| `src/inc/osc_engine.inc` | 1,045 | 1,024 | 1,033 | -12 |
| `src/inc/filter_zdf.inc` | 221 | 218 | 218 | -3 |
| `src/inc/voice_audio.inc` | 290 | 295 | 295 | +5 |
| `src/inc/fx_dist.inc` | 226 | 226 | 226 | 0 |
| **Total (incl. IVT)** | **3,649** | **3,579** | **3,644** | **-5** |

---

## 3. DSP56300Emu Benchmarks (`×1.36` Est. Silicon @ 48 kHz = `3,625` cyc/sample)

| Scenario | v1.0.0 | Phase A | v1.1.0 (Phase B) | Net Delta |
|---|---:|---:|---:|---:|
| Idle (0v, FX off) | 116.2 cyc/s (4.36%) | 99.8 cyc/s (3.74%) | **99.8 cyc/s (3.74%)** | **-16.4 cyc/s (-0.62%)** |
| 8v SSAW5 + 12 dB SVF Lin | 1052.5 cyc/s (39.49%) | 1021.6 cyc/s (38.33%) | **1054.1 cyc/s (39.55%)** | +1.6 cyc/s (+0.06%) |
| 8v SSAW5 + 24 dB Lad NL + Dist + EQ | 1862.9 cyc/s (69.89%) | 1818.5 cyc/s (68.23%) | **1851.0 cyc/s (69.44%)** | **-11.9 cyc/s (-0.45%)** |
| FX Only: 2× OS Distortion | 207.8 cyc/s (7.80%) | 184.3 cyc/s (6.91%) | **184.3 cyc/s (6.91%)** | **-23.5 cyc/s (-0.89%)** |
| FX Only: 3-Band TPT EQ | 128.6 cyc/s (4.83%) | 120.6 cyc/s (4.53%) | **120.6 cyc/s (4.53%)** | **-8.0 cyc/s (-0.30%)** |

---

## 4. Next Step — Hardware Verification Gate
- Flash **`dist/xstation_xos_v1.1.0.syx`** (Grand Checksum `0x038F2C3A4`) onto physical X-Station hardware.
- Verify:
  1. SysEx flash screen shows **`RCVE 1.1.00`**.
  2. Global screen shows **`XStation XOS`** / **`1.1.0`**.
  3. Bypassed FX menus (Delay/Reverb/Chorus/Compressor) show **`no control`** / **`bypassed`**; Distortion & EQ remain active and clean.
  4. LFO 1/2 Delay (Fade-In & Gate Delay), LFO Unipolar Mode, and Mixer Level Mods respond cleanly with zero glitches or overruns.
- **Only after hardware sign-off:** merge `dev` and push the clean `Cleanroom/` split to `x-os` `main`.
