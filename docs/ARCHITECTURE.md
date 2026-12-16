# Novation X-Station X-OS — Technical Architecture

## 1. System Overview

**Novation X-Station X-OS** is a clean-room Motorola/Freescale **DSP56367** synthesis and effects engine that replaces the stock Stage 2 DSP image (`ROM 0x0E00C..0x10AF6`, max `3,660` 24-bit words) inside the Novation X-Station (`XS3003 OS`) while preserving the **zero-H8S-executable-code-patch** invariant.

```mermaid
flowchart LR
    H8S["Stock H8S/2320 Host\nKeys / Knobs / MIDI / LCD"] -->|"HI08 Polled Bridge\nX:$0000..$051D\nY:$0077..$011E"| CTRL["ctrl_update_block (fs/16)\nADSR, 32 LFOs (SMTH RAND, Delay/Mode)\nMixer Mods, Glide, ZDF Coeffs, CPU Guard"]
    CTRL --> VOICES["render_block_8_voices (DO #$10)\n8 Poly Voices × 3 Modern Oscs\n+ Sync / Ring / TZFM / Noise"]
    VOICES --> FILT["filter_zdf_block (DO #$10)\n24 dB Ladder / 12 dB SVF (~19.8 kHz)\n+ Wide-Open LP Bypass"]
    FILT --> BUS["Y_MIX_BUF_L/R[16]\n+12 dB Synth Bus Boost"]
    BUS --> DIST["fx_dist_block (96 kHz 2× OS)\n4-Mode (Tube / H-Clip / Rectif / SRR)\nDst Type + Last-Touched Dst Level + DC Block"]
    DIST --> EQ["fx_eq_block (DO #$10)\n3-Band Stereo TPT EQ\n(200 Hz / 2.0 kHz / 5.6 kHz)"]
    EQ --> OUT["audio_write_block\n-3 dBFS Brickwall Limiter + Vol Ramps\n→ Ping-Pong ESAI TX0/1/2 + DAX"]
```

### Dual-CPU Hardware Split & HI08 Mailbox Contract
- **Host MCU (Renesas H8S/2320):** Runs the untouched factory OS (`XS3003 OS`), handling keyboard scanning, front-panel pots/buttons, MIDI/USB I/O, patch storage, voice allocation/stealing, and LCD rendering. Only display-only ASCII labels (`41` in-place overrides in `config/lcd_overrides.json` plus single-source `VERSION` sync) and a display-only `'-Spread Mode-'` LCD string hook (residing in dead KS4/KS5 string pockets) touch H8S ROM data.
- **Audio DSP (DSP56367 @ 174 MHz, `PCTL = $0D001C`):** Runs 100% clean-room 24-bit fixed-point (Q23) assembly at **48 kHz** (`3,625` cycles/sample) or **44.1 kHz** (`3,945` cycles/sample), auto-detected from ESAI/Timer 1 (`M_TCR1`).
- **HI08 Bridge (`src/inc/hi08.inc`):** Uses the stock 16-bit HI08 address/data protocol (bit 15 = `0` → `X:` RAM, bit 15 = `1` → `Y:` RAM) polled continuously in `main_block_loop` and once per voice inside `render_block_8_voices` (guaranteeing a `>= 24 kHz` drain floor with zero HI08 overrun).
- **Mandatory H8S Readback Contract (`docs/voice_ram_contract.md`):** Preserves the 3 stock per-voice Y-RAM handshake words (`Y:$007E` gate/note-off, `Y:$0085` current portamento note, `Y:$0087` amp envelope level) so stock H8S voice stealing, note-off, and legato glide work seamlessly.

---

## 2. Memory Map & Resource Budget

### P-RAM Layout (`3,638 / 3,660` Words — `99.4%` Used, `22` Words Free — v1.3.1)
The stock H8S bootloader loads up to `3,660` 24-bit words starting at `P:$0000`. Because `M_IPRP = $000001` and only the ESAI Transmit Last Slot interrupt (`P:$003E`, `TLIE`) is enabled, both unused flash-backed IVT pockets (`P:$0004..$003D` = 58 words and `P:$0040..$00FF` = 192 words) are fully utilized with `0` undecoded Ghidra words.

| Region / Module | P-Words | Address Range / Role |
|---|---:|---|
| `src/main.asm` (incl. IVT Pocket 1 & `P:$0000..$003F`) | 77 | Reset (`$0000`), `awb_master_limiter` (`$0004..$0033`), `fz_sat` (`$0034..$003D`), `audio_isr` vector (`$003E`), `main_block_loop` |
| `src/inc/fx_eq.inc` (IVT Pocket 2 `P:$0040..$00FF`) | 192 | 3-Band Stereo TPT EQ, `synth_bus_boost` (`+12 dB`), relocated helpers (`vc_div_q23`, `vc_mix_chk`, `vc_exp_lut`, `va_run_osc`, `ow_noise_pre`) |
| `src/inc/hw_init.inc` | 201 | PLL, AAR0/1, ping-pong DMA0..4, ESAI, CODEC SPI, boot Sine LUT & EQ consts |
| `src/inc/hi08.inc` | 49 | Boot handshake (`HF3`, `Y:$0FFF`, `Y:$002C`, `Y:$002B`), `hi08_poll` |
| `src/inc/audio_io.inc` | 224 | Minimal `audio_isr` (~2.1% est. silicon), ESAI TX0/1/2 + DAX, LEDs (`bclr x:<<M_PRRC`) |
| `src/inc/voice_ctrl.inc` | 1,119 | `fs/16` control, ADSRs, 32 LFOs (`SMTH RAND`, Delay/Fade/Mode), Mixer Mods, CPU Guard, Spread, ZDF ctrl, JP-8000 concave `SSAW7` curve |
| `src/inc/osc_engine.inc` | 947 | 17 `DO #$10` oscillator kernels, loop-inverted 7-saw `SSAW7`, Flat-Top mipmaps |
| `src/inc/filter_zdf.inc` | 210 | 24 dB Roland/Prophet ZDF Ladder + 12 dB Cytomic TPT SVF + Wide-Open LP Bypass |
| `src/inc/voice_audio.inc` | 267 | 8-voice `DO #$10` block render, ZDF hook, stereo L/R amp ramp |
| `src/inc/fx_dist.inc` | 350 | 4-Mode 2× OS (96 kHz) Stereo Distortion (`Tube`/`H-Clip`/`Rectif`/`SRR`), 3.0-smp phase-aligned `Dist Mix`, `Dst Type:`, last-touched `Dst Level:`, DC Blocker |
| **Total Span (incl. `2`w reset gap `$0002..$0003`)** | **3,638** | **`22`w free in Main Tail (`P:$0E36..$0E4B`), `0` undecoded Ghidra words** |

### Internal X-RAM (`X:$0000..$2BFF` — Silicon Ceiling `X:$2BFF`)
- `X:$0000..$051D`: Stock H8S parameter mirror (8 voices at `X:$002E + v*$64`, Part 1 Synth FX at `X:$04E2..$051D`).
- `X:$1000..$13FF`: Boot-generated 1,024-word Sine LUT (`±0.5` Q23).
- `X:$1400..$1BFF`: Boot-generated 8-band × 256-sample Flat-Top Clean Saw mipmap (`X_MIP_CLEAN`), shared by Supersaw and Virus Fat Saw.
- `X:$1C00..$1C3F`: 16-sample block scratch (`X_OSC_BUF`, `X_OSC2_BUF`, `X_SYNC_TM`, `X_PH_BUF`).
- `X:$2000..$21FF`: Per-voice hot audio state (`8 voices × $40` words: 3 unified 8-word osc blocks, amp/pan ramps, contiguous Virus FatSaw phases `+$20..+$25`, `8w`/voice free `+$26..+$2D`, ZDF integrator states & hoisted coefficients, LFO S&H latches).
- `X:$2200..$2204`: Boot-initialized 3-Band TPT EQ constants (`X_EQ_CONSTS`, 5 words).
- `X:$2210..$228F`: Dedicated 7-Saw Supersaw phase + HPF state (`X_SS_PH_BASE`, `8 voices × $10` words: Osc 1 `PH0..6`+`HPF`, Osc 2 `PH0..6`+`HPF`).
- `X:$2290..$2BFF`: **2,416 words free** 0-wait internal X-RAM (`+ 11w` at `$2205..$220F`).

### Internal Y-RAM (`Y:$0000..$1BFF`) & External SRAM (`X:$040000..$07FFFF`)
- `Y:$0010..$002A`: Zero-page single-cycle scratch (`Y_TMP0..Y_TMP9`, 7-word `audio_isr` save area `Y:$0022..$0028`, DMA/DAX/LED counters).
- `Y:$0062..$0068`: Smoothed physical pots & MIDI controllers (Main Vol, Phones Vol, Monitor Mix, Mod Wheel, Aftertouch, Breath).
- `Y:$0077..$011E`: Per-voice H8S readback & control state (`8 voices × $15` words, including `VY_LFO1_PREV`/`VY_LFO2_PREV` and `VY_LFO1_DLY`/`VY_LFO2_DLY`).
- `Y:$0400..$0487`: Precomputed Supersaw detuned phase increments (`$0400..$047F`) & per-voice smoothed base cutoff (`$0480..$0487`).
- `Y:$0600..$09FF`: Free H8S boot-uploaded math tables — 512-word `2^x` exponential LUT (`Y:$0600`) and 512-word `0.25/x` reciprocal LUT (`Y:$0800`).
- `Y:$1000..$113F`: 16-sample ping-pong ESAI DMA buffers (`RX0/1`, `TX0/1/2` × 2 halves × 32 words).
- `Y:$1140..$117F`: 16-sample stereo synth bus (`Y_MIX_BUF_L/R`), per-voice mix (`Y_VOICE_MIX`), and Supersaw accumulator (`Y_SS_ACC`).
- `Y:$1180..$11B9`: Stage 4 FX & output state (**58 words**, zero external SRAM required): 4-aligned modulo FIR ring buffers (`$1190..$11A7`), EQ states (`$11A8..$11AF`), `Y_LIM_GAIN` (`$11B0`), L/R SRR state (`$11B2..$11B5`), and last-touched Distortion Level cache (`$11B6..$11B9`).
- `Y:$11BA..$1BFF`: **2,630 words free** 0-wait internal Y-RAM.
- `X:$040000..$0413FF` (External 256K SRAM): 5 morphing spectral wavetables (4 frames × 256 samples each), procedurally generated at boot.

### `DSP56300Emu` CPU Baseline (`×1.36` Est. Silicon @ 48 kHz = `3,625` cyc/sample)
| Scenario | Est. Cycles / Sample | CPU Load @ 48 kHz |
|---|---:|---:|
| Idle (0v, FX off) | `117.2` | `4.40%` |
| 8v Single `SSAW7` (mip) + Wide-Open LP Bypass (`fc=127, res=0, drv=0`) | `1,222.6` | `45.87%` |
| 8v Single `SSAW7` (mip) + 12 dB SVF Lin | `1,539.1` | `57.74%` |
| 8v Single `SSAW7` (mip) + 24 dB Lad NL + Dist(Tube)+Mix+EQ | `2,376.5` | `89.16%` |
| 8v Dual `SSAW7` (mip) + Wide-Open LP Bypass | `1,828.9` | `68.62%` |
| FX Only: 2× OS Distortion + Mix (`Tube` / `H-Clip` / `Rectif` / `SRR`) | `222.4 / 202.7 / 246.9 / 194.8` | `8.34% / 7.60% / 9.26% / 7.31%` |
| FX Only: Dist Mix == 0 True Bypass | `4.4` | `0.17%` |
| FX Only: 3-Band TPT EQ | `119.4` | `4.48%` |

---

## 3. 16-Sample Ping-Pong DMA Block Engine

To eliminate per-sample ISR/context-save overhead and unlock 8-voice polyphony with modern oscillators, ZDF filtering, and 96 kHz oversampled FX, audio is processed in **16-sample ping-pong blocks (`0.33 ms` latency @ 48 kHz)**:

1. **Minimal `audio_isr` (`src/inc/audio_io.inc`):** Saves only 7 zero-page registers, feeds DAX S/PDIF from the active TX1 half, and on every 16th frame (`Y_DMA_FRAME_CNT == 0`) measures exact 1-sample `M_TCR1` period (`dt >> 4`), toggles `Y_DMA_HALF`, reloads ESAI DMA0..4 to the new half, and raises `Y_BLOCK_READY = 1` (**~57 cyc/sample avg = ~2.1% est. silicon @ 48 kHz**).
2. **Block Control Rate (`ctrl_update_block`, `fs/16 ≈ 3.0 kHz`):** Runs once per 16-sample block, matching exact stock H8S ADSR, LFO BPM-sync, and portamento timing with zero coefficient rescaling. Computes linear 16-sample ramps for voice L/R amplitudes, filter cutoff `G`, and Main/Phones volume pots.
3. **Two-Tier Dynamic CPU Protection (`vc_cpu_guard`):** Measures exact wall-clock 16-sample block ticks via `M_TCR1` (`Y_CPU_LOAD_LAST`, 48 kHz budget = `16 × $0714 = $7140`):
   - **Tier 1 (`> 78%`, `$5900`):** Fast-fades the quietest releasing voice.
   - **Tier 2 (`> 87%`, `$6300`):** Emergency fast-fade of the quietest held voice so worst-case 8-voice dual-Supersaw + 24 dB NL + FX chords never crackle or overrun.

---

## 4. Oscillator Engine (`src/inc/osc_engine.inc`)

All 17 waveforms (`0..16`) execute as branchless `DO #$10` block kernels via an O(1) jump table, scaled to nominal `±0.5` Q23:

- **VA Core (`0..3`):** Linear-interpolated Sine (`X_SINE_LUT`), PolyBLAMP Phase-Tilt Triangle, PolyBLEP Clean Digisaw (5-cycle `1/inc` via `Y:$0800`), and dual-edge PolyBLEP Variable PWM (5%–95%).
- **Colored Noise (`4..7`):** 24-bit Galois LFSR (`$E10000`) with White / HP / BP / HBP modes.
- **JP-8000 7-Saw Supersaw (`8`, `SSAW7`, Osc 1 & 2):** Loop-inverted nested `DO #$07` over a pipelined 6-cycle `DO #$0F` mipmap inner loop and 4-cycle `DO #$10` `< 187.5 Hz` naive-saw bypass (`X_SS_PH_BASE = $2210..$228F`), restoring all 7 asymmetric JP-8000 detune ratios (`Y_SS_RATIOS`), true `0.00%..100%` concave detune curve (`det(u) = 0.20*u + 0.80*u^8`), fixed equal JP-8000 high-mix law (`0.28` mipmap / `0.14` naive, 0-clip peak `<= 0.980`), non-uniform quadratic phase stagger (`[0.00, 0.07, 0.46, 0.17, 0.20, 0.55, 0.22]` cyc for `+1.34 dB` stacked unison), and in-place 1-pole fundamental HPF.
- **Virus TI-Style Fat Saw (`9`):** Dual slowly-beating detuned saw oscillators (`0.15..0.48 Hz` across PW) with subtle DC-compensated parabolic ramp tilt.
- **Flat-Top (Top-20%) Mipmaps & `< 187.5 Hz` Naive Bypass:** Both Wave 8 and Wave 9 run naive sawtooth below `187.5 Hz` (`inc < $010000`) and switch seamlessly to `X_MIP_CLEAN` at/above `187.5 Hz` using tightened octave-switch thresholds `band = clamp(clb(1.5 * inc) + 6, 0, 7)` (6–20 kHz crossover delta `< 0.18 dB`, zero Gibbs overshoot).
- **Modern Synthesis (`10..16`):** West-Coast Wavefolder (`10`), 2-op Thru-Zero Linear FM (`11`), and 5 Morphing Spectral Wavetables (`12..16`: Glass, Vocal, Brass, Metal, Acid).
- **Cross-Oscillator Modulation (`src/inc/voice_audio.inc`):** Sub-sample Hard Sync (`Osc 2 → Osc 1`, stock polarity `$03` = ON / `$06` = OFF), Ring Mod (`Osc 1 × Osc 2`), Osc 2 → Osc 3 Thru-Zero Linear FM, and stock-matched Oscillator Start Phase reset.

---

## 5. ZDF Nonlinear Filter & Modulation (`src/inc/filter_zdf.inc`, `src/inc/voice_ctrl.inc`)

- **24 dB Roland/Prophet 4-Pole ZDF Ladder (LP/BP/HP):**
  - Solves exact trapezoidal TPT feedback `S_exact = (1 - G) * (G^3*s1 + G^2*s2 + G*s3 + s4)` with 2-bit Q21 pre-division headroom `4 * (0.25*x_in - (k/4)*S_exact) * inv_den`, eliminating high-frequency (`> 12 kHz`) period-doubling limit cycles.
  - Block-hoisted `inv_den = 1 / (1 + k * G^4)` computed via `Y:$0800` reciprocal LUT; per-sample `G` linear ramp (`VS_FILT_CUR/STEP`).
  - Conditional dispatch: fast linear path when `Overdrive == 0` and `Resonance < 0.78`; single-point unity-gain cubic soft-clip (`fz_sat`, `u - 0.25*u^3` in IVT Pocket 1) on the feedback node when driven.
- **12 dB Cytomic TPT SVF (LP/BP/HP):** Pure Q23 block-hoisted `a1, a2, a3` with shifted `g + 2R` Q23 headroom (`asr b` + `$040000`) and smooth high-frequency resonance taming above `~12 kHz` (`G > $440000`) to prevent Nyquist foldback and limit cycles up to `~19.8 kHz`.
- **Cutoff Mapping, Smoothing & Wide-Open LP Bypass:** Extended upper cap (`g_q21 ≤ $720000`, `G ≤ 0.781` → **`19.5 Hz .. ~19.8 kHz @ 48 kHz`**) with a 10.7 ms (`>> 9`) base-cutoff smoother and instant Note-On keytrack snap. When `Type == LP`, effective cutoff is at max (`127`), `Res == 0` (`VX_FILT_RES >= $597000`), and `Overdrive == 0`, `VS_FILT_MODE` bit 4 triggers **Wide-Open LP Bypass** (immediate `rts` in `filter_zdf_block`, passing full 24 kHz audio bit-exact and saving `-29.2%` CPU across 8 voices).
- **Modulation, LFOs & Spread Mode:** All 32 Factory LFO shapes (free + MIDI clock sync + S&H) with **LFO Shape 5 (`SMTH RAND`, `0x09676`)** running a C1 cubic smoothstep (`3u² - 2u³`) random wave on both LFO 1 & 2 (`VY_LFO1_PREV`/`VY_LFO2_PREV`), full **LFO 1/2 Delay / Fade-In / Gate Delay / Mode** (`VY_LFO1_DLY`/`VY_LFO2_DLY`), **Mixer Level Modulations** (Osc 1/2/3, Noise, Ring), click-free ADSR retrigger pickup, and **Spread Mode** mapped to Part 1 `X:$051A..$051D`.

---

## 6. Stereo FX & Output Pipeline — Synth Part 1 (`src/inc/fx_dist.inc`, `src/inc/fx_eq.inc`, `src/main.asm`)

Runs in-place on `Y_MIX_BUF_L/R[16]` in **`+12 dB Boost → 4-Mode Distortion → 3-Band EQ → -3 dBFS Brickwall Limiter`** order so the EQ can sculpt tone post-waveshaping and the limiter prevents DAC wrap/clip. All FX parameters read **Part 1 (`X:$04E2..$051D`)**; Audio Input 2 (Part 0 `X:$04A6..$04E1`) and Delay/Chorus/Reverb are intentionally excluded (with in-place `bypassed` / `no control` LCD labels) to reserve P-RAM and CPU cycles for 8-voice polyphony and 96 kHz oversampled distortion.

1. **Pre-FX `+12 dB` Synth Bus Boost (`synth_bus_boost` in `fx_eq.inc`):**
   - Applies clean `×4` (`+12 dB`) saturating makeup gain to the summed polyphonic stereo bus prior to FX so dry/un-distorted patches sit at strong nominal output level.
2. **4-Mode 2× Oversampled (96 kHz) Stereo Distortion + Parallel Dry/Wet Mix (`fx_dist.inc`):**
   - **Parameters:** `X:$04EB` (`Distort Level`), `X:$04FE` (Reverb Page 1 **`Dist Mix    :`** `0..127` Dry/Wet blend), `X:$0500` (Reverb Page 2 Line 2 **`Dst Level:`** duplicate amount with **last-touched handoff** in `Y:$11B6..$11B9`), `X:$050C` (Reverb Page 2 Line 1 **`Dst Type:`** 4-mode selector, HI08 `er1 >> 8` thresholds `$000340 / $0004A0 / $000620 / $000820`), `X:$04EC` (Mod Wheel depth), `X:$04ED` (Compensation), `X:$04F1` (Output Level `-24..+12 dB`).
   - **Oversampling & Phase-Aligned Blend:** Exact linear-phase 4-tap symmetric halfband FIR upsampler (`9/16, -1/16`) and phase-aligned downsampler (`1/2, 9/32, -1/32`, centered on `we2` at `t = n - 3.0`), suppressing 7 kHz → 13 kHz foldback aliasing by **15.9 dB** vs 1×. Captures `x[n-3]` directly from the upsample ring (`Y_TMP6`) for an exact 3.0-sample phase-aligned Dry/Wet mix (zero comb filtering, zero extra RAM).
   - **4 Modes:**
     - **`Tube` (Slot 0; Slots 4–5 `--` aliased):** Asymmetric triode/diode soft-clipper (`1×..1,024×` drive, tail-calling shared `fz_sat`).
     - **`H-Clip` (Slot 1):** Tight symmetric diode/fuzz rail clamp (`±0.75 Q23`).
     - **`Rectif` (Slot 2):** Virus-style full-wave rectifier (`abs(x)` with `1×..16×` scaled drive + 15 Hz DC blocker).
     - **`SRR` (Slot 3):** Drive-scaled 96 kHz sample-and-hold decimator (`48 kHz → 375 Hz`, L/R state in `Y:$11B2..$11B5`, unity-level comp bypass).
   - **True Bypass:** `0` audio-rate cycles (`4.4 cyc/s` check) when `(Dist Level == 0 || Dist Mix == 0)` & `Output Level == 0 dB`.
3. **Stock-Layout 3-Band Stereo TPT EQ (`fx_eq.inc`, `P:$0040..$00FF`):**
   - **Parameters:** `X:$04F2` (**Bass**, 200 Hz 1-pole TPT Low Shelf), `X:$04F3` (**Treble**, 5.6 kHz 1-pole TPT High Shelf), `X:$04F4` (**Mid**, 2.0 kHz `Q=1.0` Cytomic TPT SVF Bell).
   - **Design:** Compact block-rate (`fs/16`) gain calculation (`-12 dB` cut / `+9.5 dB` boost) using boot-initialized `X_EQ_CONSTS`, full 56-bit accumulator combine, unconditional TPT stability, and **True Bypass** (`0` cycles) when all 3 bands are centered (`0 dB`).
4. **Stereo-Linked `-3 dBFS` Brickwall Safety Limiter (`awb_master_limiter`, `P:$0004..$0033`):**
   - Instant-attack / smooth-release stereo-linked peak limiter (`Y_LIM_GAIN` at `Y:$11B0`, ceiling `$5A8279` = `-3 dBFS`) guarding ESAI TX0/1/2 + DAX against clipping on dense polyphonic chords or extreme resonance sweeps.
