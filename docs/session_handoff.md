# Session Handoff — Novation X-Station X-OS v1.2.1 (Dev / Hardware-Test Gate)

**Date:** 2026-12-14  
**Branch:** `dev` (**PENDING HARDWARE VERIFICATION — do NOT merge/push to `x-os/main` until hardware-verified!**)  
**Previous Verified v1.0.0 Baseline:** `feat/cleanroom-engine` (`1f36c61`)  
**Current Flash Artifact:** `dist/xstation_xos_v1.2.1.syx` (Grand Checksum **`0x03932D990`**, SysEx Tag **`00 0a 01 00 00`** → hardware flash screen **`RCVE 1.2.01`**, Global screen **`XStation XOS` / `1.2.1`**)

---

## 0a. v1.2.1 Hotfix (v1.2.0 Boot Hang / Blank Screen Fixed!)
- **Root Cause (`src/inc/hw_init.inc` + `scripts/asm56367.py`):** In v1.2.0, `hw_init.inc` replaced 5 `movep #>$000000, x/y:<<addr` writes (`M_TX0` `$FFFFA0`, `M_TX1` `$FFFFA1`, `M_TX2` `$FFFFA2`, `M_PCRE` `$FFFF9F`, `M_PDRC` `$FFFFBD`) with `movep y0, x/y:<<addr`. Because DSP56367 has no 1-word register `movep` encoding for `X:$FFFFA0..$FFFFBF` or `Y:$FFFF80..$FFFFBF`, `asm56367.py` silently emitted `0x04C6A0..A2` (`movec y0,m0/m1/m2` — zeroing `M0..M2` to bit-reversed mode!), `0x04C61F` (`lra r6,n7` — skipping Port E CODEC SPI init!), and `0x04C6BD` (`movec y0,ssl` — corrupting hardware stack `SSL`!).
- **Fix:**
  1. Restored all 5 verbatim `movep #>$000000, x/y:<<...` writes in `src/inc/hw_init.inc` (verified 100% clean in Ghidra `helloworld_verified.asm`, `0` `lra` instructions, `0` undecoded words).
  2. Locked down `scripts/asm56367.py` to raise a hard `ValueError` if any register `movep` targets `X:$FFFFA0..$FFFFBF` or `Y:$FFFF80..$FFFFBF` so this class of bug can never happen again.
  3. Relocated `vc_mix_chk` (`6w`) into IVT Pocket 2 (`P:$00F6..$00FB`) alongside `vc_div_q23`, keeping P-RAM at **`3,654 / 3,660` P-words (`99.8%`, `6w` tail + `4w` IVT2 = `10w` free)**!

---

## 0. v1.2.0 Feature Release (Filter Air + Wide-Open Bypass, Smooth Random LFO, 4-Mode 2× OS Distortion)

1. **Filter Max Cutoff (~19.8 kHz) + Wide-Open LP Bypass (`src/inc/voice_ctrl.inc`, `src/inc/filter_zdf.inc`):**
   - Raised upper cutoff caps in `vc_calc_filter` (`$7B8000 → $7FC000`, `f ≤ $700000`, `g_q21 ≤ $720000` → `G ≤ 0.781`, **`fc ≈ 19.8 kHz @ 48 kHz`**) and fixed 12 dB SVF `g_q21 + R_q21` Q23 headroom (`asr b` + `$040000` → exact `1/(1 + g*(g + 2R))` to >20 kHz).
   - Strengthened HF resonance taper above ~12 kHz (`G > $440000`: `k_q21 *= (1 - (G - 0.531))`) so `fc = 0 → 127 → 0` @ `Res = 127` + `Overdrive = 127` stays **100% free of period-doubling limit cycles** on both 24 dB Ladder and 12 dB SVF (verified in `dsp_sim.py` & `DSP56300Emu`).
   - Added **Wide-Open LP Bypass** (`VS_FILT_MODE` bit 4): when `Type == LP`, effective `cutoff == 127` (`eff_cutoff >> 1 >= $40A000`), `resonance == 0` (`VX_FILT_RES >= $597000`, matching both real hardware `$59CB00` and sim `$7FFFFF`), and `overdrive == 0`, `filter_zdf_block` returns immediately (`9` cyc), passing full-bandwidth 24 kHz audio bit-exact and saving **`-29.21%` CPU** across 8 voices.
2. **Smooth Random ("Perlin-Style") LFO Wave (`src/inc/voice_ctrl.inc`, `src/inc/defs.inc`, `config/lcd_overrides.json`):**
   - Replaced redundant LFO Shape 5 (`QUANT S/H`) on **both LFO 1 and LFO 2** with C1-continuous cubic smoothstep random (`s(u) = 3u² - 2u³`) interpolating `prev_rand → target_rand` at block rate (`fs/16`).
   - Stores `prev_rand` in unused DSP-private stock slots `VY_LFO1_PREV` (`+$09`) and `VY_LFO2_PREV` (`+$0C`), aligned to raw phase `y:(r2)` so cycle wraps always occur smoothly at `u = 0`.
   - Relabeled `0x09676` (`QUANT S/H` → **`SMTH RAND`**) in `config/lcd_overrides.json`.
3. **4-Mode 2× Oversampled Stereo Distortion + `Rev Type:` Enum Selector (`src/inc/fx_dist.inc`, `src/inc/defs.inc`, `config/lcd_overrides.json`):**
   - Expanded `fx_dist.inc` (reusing the 2× OS 96 kHz halfband FIR, Compensation, `-24..+12 dB` Output Level on `X_DIST_OUTLVL` `X:$04F1`, and 15 Hz DC blocker) to **4 selectable modes**:
     1. **Tube (`Tube`):** Existing asymmetric triode/diode soft-clipper (tail-calling shared `fz_sat`).
     2. **Hard Clip (`H-Clip`):** Tight symmetric diode/fuzz rail clamp (`±0.75 Q23`).
     3. **Rectifier (`Rectif`):** Virus-style full-wave rectification (`abs(x)` with `1×..16×` drive scaling so heavy drive stays punchy octave-fuzz without collapsing to DC + existing 15 Hz DC blocker).
     4. **Sample Rate Reducer (`SRR`):** Drive-scaled 96 kHz sample-and-hold decimator (`48 kHz → 375 Hz`, unity-level comp bypass, L/R state in `Y:$11B2..$11B5`).
   - **Control Mapping (Zero-H8S-Code-Patch Invariant Preserved):** Verified in `stock_rom.bin` that `X:$0007` (Input 2 Gain) is hard-zeroed by H8S `0x14DB0` in Synth Mode (`0x01D288 == 0x29`). Kept `X:$04F1` (`Output Level:`) as Distortion Output Level and repurposed bypassed Part 1 **`Rev Type:`** (`X_DIST_TYPE` = `X:$050C`, strictly monotonic across all 6 slots at both 44.1 kHz & 48 kHz, always live even when Reverb Level = `0`) as **`Dst Type:`** (`0x0A6AE`) with dedicated LCD mode names at `0x094FE..0x09527` (`Tube`, `H-Clip`, `Rectif`, `SRR`, `--`, `--` where slots 4–5 alias cleanly to Tube).
4. **P-Word Reclamations & IVT Pocket Placement (`-72w` reclaimed + `28w` relocated to IVT pockets):**
   - Relocated `fz_sat` (`10w` exact) → IVT Pocket 1 (`P:$0034..$003D`) and `vc_div_q23` (`18w`) → IVT Pocket 2 (`P:$00E4..$00F5`), leaving `10w` free in IVT2 (`P:$00F6..$00FF`) + `5w` free in Main Tail (`P:$0E47..$0E4B`).
   - Compacted boot-only `hw_init.inc` (`-13w`), boot-only `osc_engine.inc` (`vc_div_q23` mipmaps, `bio_clr_256`, shared noise epilogue, `-21w`), `voice_audio.inc` (`va_run_osc` tail-call `jmp (r1)`, `-10w`), `voice_ctrl.inc` (`vc_calc_ss_incs` hoist, LFO 1→2 pointer step, branchless clamps/LFSR, `-19w`), `fx_eq.inc` (`DO #$03` recalc loop, `-9w`), and `fx_dist.inc` (`mpy x0,x0,a`, `-3w`).
   - **P-RAM Footprint:** **`3,655 / 3,660` P-words (`99.9%`)** (`5`w tail + `10`w in `P:$00F6..$00FF` = **`15`w free**, **`0` undecoded Ghidra words**).

---

## 1. P-Word Breakdown (v1.1.0 → v1.2.0)

| Module | v1.1.0 | v1.2.0 | Net Delta |
|---|---:|---:|---:|
| `src/main.asm` (incl. `awb_master_limiter` + `fz_sat`) | 19 | 77 | +58 *(IVT1)* |
| `src/inc/fx_eq.inc` (incl. `synth_bus_boost` + `vc_div_q23`) | 162 | 182 | +20 *(IVT2)* |
| `src/inc/hw_init.inc` | 209 | 196 | -13 |
| `src/inc/hi08.inc` | 49 | 49 | 0 |
| `src/inc/audio_io.inc` | 223 | 224 | +1 |
| `src/inc/voice_ctrl.inc` | 1,120 | 1,122 | +2 |
| `src/inc/osc_engine.inc` | 1,033 | 1,021 | -12 |
| `src/inc/filter_zdf.inc` | 218 | 210 | -8 |
| `src/inc/voice_audio.inc` | 295 | 276 | -19 |
| `src/inc/fx_dist.inc` | 226 | 286 | +60 |
| **Total Span (incl. IVT)** | **3,644 / 3,660** | **3,655 / 3,660** | **+11 (`15w` free)** |

---

## 2. DSP56300Emu Apples-to-Apples Benchmarks (`×1.36` Est. Silicon @ 48 kHz = `3,625` cyc/sample)

| Scenario | v1.1.2 | v1.2.0 | Net Delta |
|---|---:|---:|---:|
| Idle (0v, FX off) | 114.7 cyc/s (4.30%) | **114.7 cyc/s (4.30%)** | **0.0 cyc/s (0.00%)** |
| 8v SSAW5 (mipmap) + 12 dB SVF Lin | 1444.2 cyc/s (54.18%) | **1452.8 cyc/s (54.50%)** | +8.5 cyc/s (+0.32%) |
| 8v SSAW5 (mipmap) + Wide-Open LP (`fc=127, res=0, drv=0`) | 1913.2 cyc/s (71.78%) | **1134.8 cyc/s (42.57%)** | **-778.5 cyc/s (-29.21%)** |
| 8v SSAW5 (mipmap) + 24 dB Lad NL + Dist + EQ | 2241.9 cyc/s (84.11%) | **2275.8 cyc/s (85.38%)** | +33.9 cyc/s (+1.27%) |
| FX Only: 2× OS Dist (Tube) | 183.2 cyc/s (6.87%) | **212.2 cyc/s (7.96%)** | +28.9 cyc/s (+1.09%) |
| FX Only: 2× OS Dist (H-Clip / Rectif / SRR) | — | **192.5 / 236.7 / 180.4 cyc/s** | **(7.22% / 8.88% / 6.77%)** |
| FX Only: 3-Band TPT EQ | 117.8 cyc/s (4.42%) | **117.8 cyc/s (4.42%)** | **0.0 cyc/s (0.00%)** |

---

## 3. Previous v1.1.1 / v1.1.2 Changes Included on `dev`
- **v1.1.2:** Pre-FX `+12 dB` (`×4`) synth bus make-up (`synth_bus_boost`), matched Distortion drive (`asl #$0a`), raised brickwall limiter ceiling to `-3 dBFS` (`$5A8279`).
- **v1.1.1:** Fixed pegged CPU LEDs (`bclr x:<<M_PRRC`), added stereo-linked brickwall safety limiter (`awb_master_limiter` in `P:$0004..$0033`), tamed Distortion turn-on jump.
- **v1.1.0:** `VERSION` single-source-of-truth, 23 bypassed FX LCD overrides, Phase A optimizations (`-70w`), LFO 1/2 Delay/Fade-In/Mode + Mixer Level Mod Depths.

---

## 4. Next Step — Hardware Verification Gate
- Flash **`dist/xstation_xos_v1.2.1.syx`** (Grand Checksum `0x03932D990`) onto physical X-Station hardware.
- Verify:
  1. SysEx flash screen shows **`RCVE 1.2.01`**; Global screen shows **`XStation XOS`** / **`1.2.1`**.
  2. **Filter Air & Wide-Open Bypass:** Sweep Cutoff `0 → 127` with `Res = 0`, `Overdrive = 0` (LP): crisp top-end air through 126 (~19.8 kHz) and seamless wide-open bypass at 127. Test `fc = 0 → 127 → 0` with `Res = 127` + `Overdrive = 127` (both 12 dB & 24 dB) for zero Nyquist limit-cycle squeal.
  3. **Smooth Random LFO:** Select **`SMTH RAND`** (Shape 5) on LFO 1 & LFO 2 and route to Filter Cutoff / Osc Pitch — verify organic Perlin-style drift with zero stair-stepping.
  4. **4-Mode Distortion:** Open Reverb FX menu → **`Dst Type:`** and cycle **`Tube`**, **`H-Clip`**, **`Rectif`**, **`SRR`** (and `--` → Tube) while adjusting Distortion Level, Compensation, and Output Level (`-12..+12 dB`).
  5. Verify CPU LEDs stay clear under 8-voice chords + FX.
- **Only after hardware sign-off:** merge `dev` and push the clean `Cleanroom/` split to `x-os` `main`.
