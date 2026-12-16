# Session Handoff — Novation X-Station X-OS v1.3.1 (Stage-Verified on `dev`, Pending Hardware Test)

**Date:** 2026-12-15  
**Status:** **BUILT, GHIDRA-VERIFIED & EMU-BENCHMARKED ON `dev`** *(pending physical X-Station hardware verification before merging to `main` / pushing to `x-os`)*  
**Previous Hardware-Verified Release (`main`):** `v1.2.2` (commit `7291811`, Grand Checksum `0x0394849A6`)  
**Current Flash Test Artifact (`dev`):** `dist/xstation_xos_v1.3.1.syx` (Grand Checksum **`0x0392F0143`**, SysEx Tag **`00 0b 01 00 00`** → hardware flash screen **`RCVE 1.3.01`**, Global screen **`XStation XOS` / `1.3.1`**)

---

## 0. v1.3.1 Update (Authentic JP-8000 `SSAW7` Detune Curve, Fixed Equal High-Mix & Stacked Unison Phases)
- **Root Cause (Measured via Side-by-Side WAV Analysis vs. Real JP-8000 at C3 = 130.8 Hz):**
  - In `v1.3.0`, linearly coupling Mix to the PW/Detune knob (`side_gain = 0.03 + 0.27*u`) buried the 6 side saws at `-24 dB` during subtle detune (`~2%` spread) and caused a `-2.6 dB` mid-sweep RMS dip; the linear detune ramp squeezed all musical detuning into the bottom 20% of the knob; and `±0.90` `OSC_PW` pre-scaling floored `u` at `0.05` (preventing true `0.00%` unison).
- **Fixed Equal JP-8000 High-Mix Law (`src/inc/osc_engine.inc`, `-17w` net in `osc_engine.inc`):**
  - Replaced per-block PW-coupled Mix calculation with fixed equal JP-8000 high-mix gain across all 7 saws (**`0.28`** = `$23D70A` on `±0.5` mipmap / **`0.14`** = `$11EB85` on `±1.0` naive saw; worst-case coherent peak `7 × 0.5 × 0.28 = 0.980 < 1.0`, zero clipping, faster kernel: `40.62 cyc/s` naive / `55.69 cyc/s` mipmap in `DSP56300Emu`).
  - Kept `oss_hpf` unchanged (`base_inc >> 2`) per user preference (future candidate to raise toward `f0` if tighter JP-8000 sub-rolloff is desired).
- **True `0.00%..100%` JP-8000 Concave Detune Curve (`src/inc/voice_ctrl.inc`, `+18w`):**
  - Rescaled `±0.90` `OSC_PW` to true `u ∈ [0.00..1.00]` (`a = max(0, (pw >> 1) + 0.45)`, `u = sat(a + a/8)`) and applied the JP-8000 concave curve **`det(u) = 0.20*u + 0.80*u^8`**: exact **`0.00%`** locked unison at `PW=0`, **`±0.56%`** at `PW=32`, **`±1.15%`** at `PW=64`, **`±2.64%`** at `PW=96`, **`±5.29%`** at `PW=112`, and full **`-11.00% / +10.74%`** at `PW=127`.
- **Non-Uniform Quadratic Boot Phase Stagger (`src/inc/osc_engine.inc`, `boot_init_osc_tables`):**
  - Replaced uniform `1/7`-cycle stagger (`$249249`, which cancels `H1..H6` by `-63 dB` when all 7 saws have equal gain at true `0.00%` detune) with non-uniform quadratic stagger (`step_0 = $11EB85`, `delta = $51EB85` → phases `[0.00, 0.07, 0.46, 0.17, 0.20, 0.55, 0.22]` cyc), delivering **`+1.34 dB` (C3 naive) / `+1.52 dB` (A4 mipmap)** stacked unison boost at `0%` detune (matching the real JP-8000's measured `+1.35 dB`!) and `-0.01 dB` F3/G3 crossover continuity in `dsp_sim.py`.
- **P-RAM Footprint:** **`3,638 / 3,660` P-words (`99.4%`, `22`w Main Tail free — `+1w` net vs v1.3.0)**, **`0` undecoded Ghidra words**, **`0` `lra` instructions**, `PASS` on `test_asm56367.py`, `dsp_sim.py --check`, `DSP56300Emu` functional/cycle checks, and `.syx` round-trip verification.

## 0b. v1.3.0 Update (Loop-Inverted 7-Saw `SSAW7` & Parallel Distortion Dry/Wet Mix)
- **7-Saw Supersaw (`SSAW7`, `src/inc/osc_engine.inc`, `src/inc/voice_ctrl.inc`, `src/inc/defs.inc`, `config/lcd_overrides.json`):**
  - Replaced unrolled 5-saw `SSAW5` (`147w`) with loop-inverted 7-saw **`SSAW7`** (`102w`, **`-45w`** in kernel / **`-42w`** net across all files): nested hardware `DO #$07` outer saw loop around a pipelined **`6`-cycle** `DO #$0F` mipmap inner loop (`add y0,b  a,x:(r1)+`) and **`4`-cycle** `DO #$10` `< 187.5 Hz` naive-saw bypass (`add y0,b  x:(r1),a`), accumulating directly into destination `X:(r3)[16]` (`X_OSC_BUF` / `X_OSC2_BUF`) with branchless `center_gain → side_gain` handoff and in-place 1-pole sub-fundamental HPF.
  - Restored all **7 asymmetric JP-8000 detune ratios** (`[0, -0.1100, -0.0629, -0.0195, +0.0199, +0.0622, +0.1075]`) with `1/7`-cycle boot stagger (`$249249`).
  - Rebalanced the **JP-8000 Mix Law** to the **0-clip Balanced curve**: `center_gain = 0.80 - 0.58*u` (`0.77 → 0.51 → 0.25`) and `side_gain = 0.03 + 0.27*u` (`0.044 → 0.165 → 0.286`), delivering **`88.8%` (`+9.0 dB`) sideband power share** at max Mix with worst-case coherent peak `0.984 < 1.0` (`+0.10 dB` F3/G3 crossover continuity in `dsp_sim.py`).
  - Relocated per-voice 7-saw phases + HPF states out of full 64-word `X_VSTATE` into dedicated 0-wait internal X-RAM **`X_SS_PH_BASE = $2210`** (`X:$2210..$228F`, stride `$10`: Osc 1 `PH0..6`+`HPF`, Osc 2 `PH0..6`+`HPF`; `2,416w` still free below `X:$2BFF`), packed Virus Fat Saw phases contiguously (`VS_FS1..3` at `+$20..+$25`, freeing `8w`/voice in `X_VSTATE` `+$26..+$2D` and saving `-5w` in `osc_w9_fatsaw`), and updated `vc_chk_phrst` & `vc_calc_ss_incs` (`DO #$07`).
  - Relabeled Wave 8 (`0x095E9`) from `SSAW5` → **`SSAW7`**.
- **Parallel Distortion Dry/Wet Mix (`src/inc/fx_dist.inc`, `src/inc/defs.inc`, `config/lcd_overrides.json`, `+22w`):**
  - Remapped always-live Part 1 Reverb Level **`X_DIST_MIX = X:$04FE`** (`$000000..$7F0000` = `0..127 << 16`) as a dedicated **Distortion Dry/Wet Mix** control (`0` = 100% Dry / True Bypass, `127` = 100% Wet via `sat(mix + (mix >> 6))` → exact `$7FFFFF` with `dry_gain == 0`), relabeled at `0x0A67A` → **`Dist Mix    :`** alongside `Dst Type:` and `Dst Level:` on the Reverb FX page.
  - **Exact 3.0-sample phase-aligned blend (zero comb filtering, zero extra RAM):** Captures `x[n-3]` already read from `Y_FX_DIST_*_UP` (`Y_TMP6`) and blends `Y_TMP6 * ((1 - wet) * outlvl / 4)` (`Y_TMP7`) into the Q21 post-DC-blocker accumulator right before `asl #$02` (`50/50 @ 8 kHz = -0.36 dB`, zero notch).
  - Updated `fxd_chk_active` to trigger **True Bypass** whenever **either** `Distortion Level == 0` **or** `Dist Mix == 0` (`4.4 cyc/s` bit-exact dry pass-through). *(UX note: Init patches default `Reverb Level` = `0`, so raise `Dist Mix:` > 0 to engage Distortion.)*
- **P-RAM Footprint:** **`3,637 / 3,660` P-words (`99.4%`, `23`w Main Tail free — gained `+20w` over v1.2.2!)**, **`0` undecoded Ghidra words**, **`0` `lra` instructions**, `PASS` on `test_asm56367.py`, `dsp_sim.py --check`, `DSP56300Emu` functional checks, and `.syx` round-trip verification.

---

## 0a. v1.2.2 Baseline (Hardware-Verified on `main`)
- **Hardware Verified on v1.2.1:**
  - Clean boot (`RCVE 1.2.01`, `XStation XOS` / `1.2.1`).
  - **Filter (~19.8 kHz max cutoff + Wide-Open LP Bypass + HF resonance stability): HARDWARE VERIFIED!**
  - **Smooth Random LFO (`SMTH RAND`, Shape 5): HARDWARE VERIFIED!**
- **Distortion Type Selector Fix (`src/inc/fx_dist.inc`):**
  - Root cause: H8S `0x14B6C..0x14B86` transmits `er1 >> 8` over HI08, so `Rev Type` (`X:$050C`, `ws[7]`) receives exact integer delay counts **`$0002A0..$000E4E`** (shifted 8 bits lower than `$02A000..$0E4E00`). Fixed thresholds to **`$000340` / `$0004A0` / `$000620` / `$000820`** (cleanly bisecting all 6 slots at both 44.1 kHz & 48.0 kHz).
- **Duplicate Distortion Amount on Reverb Menu Line 2 (`src/inc/fx_dist.inc`, `src/inc/defs.inc`, `config/lcd_overrides.json`):**
  - Relabeled `0x0A6B8` (`Rev Decay:`, 10 chars) → **`Dst Level:`** directly underneath **`Dst Type:`** (`0x0A6AE`) on the Reverb FX page so you can adjust Distortion Type & Distortion Amount on the same screen without paging down to Distortion!
  - Uses **last-touched source logic** (`X_DIST_LVL` `X:$04EB` vs normalized `X_DIST_DECAY` `X:$0500`, `0..127` → `0.00..1.00`): defaults to `X_DIST_LVL` on boot/patch load (zero unwanted distortion on stock patches), switches smoothly to `Dst Level:` as soon as you turn Reverb page Line 2, preserves `Dst Level:` while auditioning `Dst Type:`, and hands control straight back to `Distort Level` whenever you turn the Distortion knob.
- **P-RAM Footprint:** **`3,657 / 3,660` P-words (`99.9%`)** (`3`w Main Tail free, IVT1 & IVT2 100% packed cleanly to `P:$003D` / `P:$00FF`, **`0` undecoded Ghidra words**, `0` `lra` instructions). Removed redundant EQ dirty-check (`-33w` in IVT2) and relocated `vc_exp_lut`, `va_run_osc`, and `ow_noise_pre` into IVT2.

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

## 1. P-Word Breakdown (v1.2.2 → v1.3.0)

| Module | v1.2.2 | v1.3.0 | Net Delta |
|---|---:|---:|---:|
| `src/main.asm` (incl. `awb_master_limiter` + `fz_sat`) | 77 | 77 | 0 *(IVT1)* |
| `src/inc/fx_eq.inc` (incl. `synth_bus_boost` + IVT2 helpers) | 192 | 192 | 0 *(IVT2)* |
| `src/inc/hw_init.inc` | 201 | 201 | 0 |
| `src/inc/hi08.inc` | 49 | 49 | 0 |
| `src/inc/audio_io.inc` | 224 | 224 | 0 |
| `src/inc/voice_ctrl.inc` | 1,092 | 1,119 | +27 *(+18 vs 1.3.0)* |
| `src/inc/osc_engine.inc` | 1,015 | 947 | -68 *(-17 vs 1.3.0)* |
| `src/inc/filter_zdf.inc` | 210 | 210 | 0 |
| `src/inc/voice_audio.inc` | 267 | 267 | 0 |
| `src/inc/fx_dist.inc` | 328 | 350 | +22 |
| **Total Span (incl. IVT & `2`w reset gap)** | **3,657 / 3,660** | **3,638 / 3,660** | **-19 (`22w` free)** |

---

## 2. DSP56300Emu Apples-to-Apples Benchmarks (`×1.36` Est. Silicon @ 48 kHz = `3,625` cyc/sample)

*(Main-loop block cycles/sample excluding `audio_isr` `57.2 cyc/s` / `2.15%`, matching v1.2.0 baseline methodology; total incl. ISR shown in parentheses for key v1.3.0 rows.)*

| Scenario | v1.2.0 (`SSAW5`) | v1.3.0 (`SSAW7` + Mix) | Net Delta |
|---|---:|---:|---:|
| Idle (0v, FX off) | 114.7 cyc/s (4.30%) | **117.2 cyc/s (4.40%)** *(incl. ISR: 174.4 / 6.54%)* | +2.5 cyc/s (+0.10%) |
| 8v Single SSAW (mip) + Wide-Open LP Bypass | 1134.8 cyc/s (42.57%) | **1222.6 cyc/s (45.87%)** *(incl. ISR: 1279.8 / 48.01%)* | +87.8 cyc/s (+3.30%) |
| 8v Single SSAW (mip) + 12 dB SVF Lin | 1452.8 cyc/s (54.50%) | **1539.1 cyc/s (57.74%)** *(incl. ISR: 1596.3 / 59.89%)* | +86.3 cyc/s (+3.24%) |
| 8v Single SSAW (naive `<188 Hz`) + 24 dB NL + Dist(Tube)+Mix+EQ | — | **2251.2 cyc/s (84.46%)** *(incl. ISR: 2308.4 / 86.61%)* | — |
| 8v Single SSAW (mip) + 24 dB NL + Dist(Tube)+Mix+EQ | 2275.8 cyc/s (85.38%) | **2376.5 cyc/s (89.16%)** *(incl. ISR: 2433.7 / 91.31%)* | +100.7 cyc/s (+3.78%) |
| 8v Single SSAW (mip) + 24 dB NL + Dist(Rectif)+Mix+EQ | — | **2401.0 cyc/s (90.08%)** *(incl. ISR: 2458.2 / 92.23%)* | — |
| 8v Dual SSAW7 (mip) + Wide-Open LP Bypass | — | **1828.9 cyc/s (68.62%)** *(incl. ISR: 1886.1 / 70.76%)* | — |
| 8v Dual SSAW7 (mip) + 12 dB SVF Lin + Dist(Tube)+Mix+EQ | — | **2474.2 cyc/s (92.83%)** *(incl. ISR: 2531.4 / 94.97%)* | — |
| 6v Dual SSAW7 (mip) + 24 dB NL + Dist(Tube)+Mix+EQ *(guarded)* | — | **2349.6 cyc/s (88.15%)** *(incl. ISR: 2406.8 / 90.30%)* | `vc_cpu_guard` 78%/87% |
| 8v Dual SSAW7 (mip) + 24 dB NL + Dist(Tube)+Mix+EQ *(unguarded)* | — | **2979.0 cyc/s (111.76%)** *(incl. ISR: 3036.2 / 113.91%)* | Guard trims → 6v |
| FX Only: 2× OS Dist + Mix (`Tube` / `H-Clip` / `Rectif` / `SRR`) | 212.2 / 192.5 / 236.7 / 180.4 | **222.4 / 202.7 / 246.9 / 194.8 cyc/s** | **(8.34% / 7.60% / 9.26% / 7.31%)** |
| FX Only: Dist Mix == 0 True Bypass | — | **4.4 cyc/s (0.17%)** | Bit-exact dry |
| FX Only: 3-Band TPT EQ | 117.8 cyc/s (4.42%) | **119.4 cyc/s (4.48%)** | +1.6 cyc/s (+0.06%) |

---

## 3. Previous v1.1.1 / v1.1.2 Changes Included on `dev`
- **v1.1.2:** Pre-FX `+12 dB` (`×4`) synth bus make-up (`synth_bus_boost`), matched Distortion drive (`asl #$0a`), raised brickwall limiter ceiling to `-3 dBFS` (`$5A8279`).
- **v1.1.1:** Fixed pegged CPU LEDs (`bclr x:<<M_PRRC`), added stereo-linked brickwall safety limiter (`awb_master_limiter` in `P:$0004..$0033`), tamed Distortion turn-on jump.
- **v1.1.0:** `VERSION` single-source-of-truth, 23 bypassed FX LCD overrides, Phase A optimizations (`-70w`), LFO 1/2 Delay/Fade-In/Mode + Mixer Level Mod Depths.

---

## 4. Hardware Verification Gate (`v1.3.1` — Pending Physical Hardware Test)
- **Flash Test Artifact:** **`dist/xstation_xos_v1.3.1.syx`** (Grand Checksum `0x0392F0143`, SysEx tag `00 0b 01 00 00` → `RCVE 1.3.01`, Global `XStation XOS` / `1.3.1`):
  1. Clean boot (`RCVE 1.3.01`, Global `XStation XOS` / `1.3.1`) and zero overruns.
  2. Wave 8 **`SSAW7`**: thick, stacked 7-saw unison at `PW = 0` (`+1.3 dB` boost, zero beating), immediate full-strength side saws on subtle detune across the bottom 70% of the PW knob (`0.20*u + 0.80*u^8` JP-8000 concave curve), full `±11%` rave spread at `PW = 127`, seamless ~188 Hz naive/mipmap crossover, and intact `VIRUS SAW` (Wave 9) across Osc 1/2/3.
  3. Reverb FX page displays **`Dist Mix    :`** (`0..127`), **`Dst Type:`**, and **`Dst Level:`** together; `Dist Mix = 0` cleanly True-Bypasses Distortion, `50%` blends dry+wet with zero comb filtering, and `127` outputs 100% wet across all 4 modes (`Tube` / `H-Clip` / `Rectif` / `SRR`).
  4. Verify 8-voice Single `SSAW7` + 24 dB NL + Dist + Mix + EQ and Dual `SSAW7` chords (`vc_cpu_guard` 78%/87%) on physical silicon for zero crackles/overruns.
- **Next Steps After Hardware Sign-Off:** Update `CHANGELOG.md`, `README.md`, `docs/ARCHITECTURE.md`, merge `dev` → `main`, and push the clean `Cleanroom/` subtree split to `x-os` `main`.
