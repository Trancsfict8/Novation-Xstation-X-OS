# Novation X-Station X-OS — Technical Architecture

## 1. System Overview

**Novation X-Station X-OS** is a clean-room Motorola/Freescale **DSP56367** synthesis and effects engine that replaces the stock Stage 2 DSP image (`ROM 0x0E00C..0x10AF6`, max `3,660` 24-bit words) inside the Novation X-Station (`XS3003 OS`) while preserving the **zero-H8S-executable-code-patch** invariant.

```mermaid
flowchart LR
    H8S["Stock H8S/2320 Host\nKeys / Knobs / MIDI / LCD"] -->|"HI08 Polled Bridge\nX:$0000..$051D\nY:$0077..$011E"| CTRL["ctrl_update_block (fs/16)\nADSR, 32 LFOs, Glide, ZDF Coeffs\n+ Two-Tier CPU Guard"]
    CTRL --> VOICES["render_block_8_voices (DO #$10)\n8 Poly Voices × 3 Modern Oscs\n+ Sync / Ring / TZFM / Noise"]
    VOICES --> FILT["filter_zdf_block (DO #$10)\n24 dB Ladder / 12 dB SVF\n(Conditional Linear / NL)"]
    FILT --> BUS["Y_MIX_BUF_L/R[16]\nStereo Synth Bus"]
    BUS --> DIST["fx_dist_block (96 kHz 2× OS)\nHalfband FIR + Asymmetric Clip\n+ Comp / OutLvl + 15 Hz DC Block"]
    DIST --> EQ["fx_eq_block (DO #$10)\n3-Band Stereo TPT EQ\n(200 Hz / 2.0 kHz / 5.6 kHz)"]
    EQ --> OUT["audio_write_block\nSoft-Clip Limiter + Vol Ramps\n→ Ping-Pong ESAI TX0/1/2 + DAX"]
```

### Dual-CPU Hardware Split & HI08 Mailbox Contract
- **Host MCU (Renesas H8S/2320):** Runs the untouched factory OS (`XS3003 OS`), handling keyboard scanning, front-panel pots/buttons, MIDI/USB I/O, patch storage, voice allocation/stealing, and LCD rendering. Only display-only ASCII wave labels (`config/lcd_overrides.json`) and a display-only `'-Spread Mode-'` LCD string hook (residing in dead KS4/KS5 string pockets) touch H8S ROM data.
- **Audio DSP (DSP56367 @ 174 MHz, `PCTL = $0D001C`):** Runs 100% clean-room 24-bit fixed-point (Q23) assembly at **48 kHz** (`3,625` cycles/sample) or **44.1 kHz** (`3,945` cycles/sample), auto-detected from ESAI/Timer 1 (`M_TCR1`).
- **HI08 Bridge (`src/inc/hi08.inc`):** Uses the stock 16-bit HI08 address/data protocol (bit 15 = `0` → `X:` RAM, bit 15 = `1` → `Y:` RAM) polled continuously in `main_block_loop` and once per voice inside `render_block_8_voices` (guaranteeing a `>= 24 kHz` drain floor with zero HI08 overrun).
- **Mandatory H8S Readback Contract (`docs/voice_ram_contract.md`):** Preserves the 3 stock per-voice Y-RAM handshake words (`Y:$007E` gate/note-off, `Y:$0085` current portamento note, `Y:$0087` amp envelope level) so stock H8S voice stealing, note-off, and legato glide work seamlessly.

---

## 2. Memory Map & Resource Budget

### P-RAM Layout (`3,649 / 3,660` Words — `99.7%` Used, `85` Words Free)
The stock H8S bootloader loads up to `3,660` 24-bit words starting at `P:$0000`. Because `M_IPRP = $000001` and only the ESAI Transmit Last Slot interrupt (`P:$003E`, `TLIE`) is enabled, the unused flash-backed IVT pocket `P:$0040..$00FF` (192 words) cleanly hosts the Stereo TPT EQ module.

| Region / Module | P-Words | Address Range / Role |
|---|---:|---|
| Reset / ESAI Vectors & Free IVT Gaps | 88 | `P:$0000..$003F`, `P:$00E4..$00FF` (`74`w free in IVT pockets) |
| `src/inc/fx_eq.inc` | 164 | `P:$0040..$00E3` — Stock-layout 3-band Stereo TPT EQ + True Bypass |
| `src/main.asm` | 19 | `main_block_loop`, `Y_BLOCK_READY` sync, `M_TCR1` profiler |
| `src/inc/hw_init.inc` | 209 | PLL, AAR0/1, ping-pong DMA0..4, ESAI, CODEC SPI, boot Sine LUT |
| `src/inc/hi08.inc` | 49 | Boot handshake (`HF3`, `Y:$0FFF`, `Y:$002C`, `Y:$002B`), `hi08_poll` |
| `src/inc/audio_io.inc` | 243 | Minimal `audio_isr` (~2.1% est. silicon), soft-clip TX0/1/2, LEDs |
| `src/inc/voice_ctrl.inc` | 1,095 | `fs/16` control, ADSRs, 32 LFOs, Osc Start Phase, CPU Guard, Spread, ZDF ctrl |
| `src/inc/osc_engine.inc` | 1,045 | 17 `DO #$10` oscillator kernels, Flat-Top mipmaps, JP-8000 mix law |
| `src/inc/filter_zdf.inc` | 221 | 24 dB Roland/Prophet ZDF Ladder + 12 dB Cytomic TPT SVF |
| `src/inc/voice_audio.inc` | 290 | 8-voice `DO #$10` block render, ZDF hook, stereo L/R amp ramp |
| `src/inc/fx_dist.inc` | 226 | 2× OS (96 kHz) Stereo Distortion, Comp, Output Level, DC Blocker |
| **Total** | **3,649** | **`11`w tail + `74`w IVT pockets = `85`w remaining** |

### Internal X-RAM (`X:$0000..$2BFF` — Silicon Ceiling `X:$2BFF`)
- `X:$0000..$051D`: Stock H8S parameter mirror (8 voices at `X:$002E + v*$64`, Part 1 Synth FX at `X:$04E2..$051D`).
- `X:$1000..$13FF`: Boot-generated 1,024-word Sine LUT (`±0.5` Q23).
- `X:$1400..$1BFF`: Boot-generated 8-band × 256-sample Flat-Top Clean Saw mipmap (`X_MIP_CLEAN`), shared by Supersaw and Virus Fat Saw.
- `X:$1C00..$1C3F`: 16-sample block scratch (`X_OSC_BUF`, `X_OSC2_BUF`, `X_SYNC_TM`, `X_PH_BUF`).
- `X:$2000..$21FF`: Per-voice hot audio state (`8 voices × $40` words: 3 unified 8-word osc blocks, amp/pan ramps, Supersaw/FatSaw phases, ZDF integrator states & hoisted coefficients, LFO S&H latches).
- `X:$2200..$2BFF`: **2,560 words free** 0-wait internal X-RAM.

### Internal Y-RAM (`Y:$0000..$1BFF`) & External SRAM (`X:$040000..$07FFFF`)
- `Y:$0010..$002A`: Zero-page single-cycle scratch (`Y_TMP0..Y_TMP9`, 7-word `audio_isr` save area `Y:$0022..$0028`, DMA/DAX/LED counters).
- `Y:$0062..$0068`: Smoothed physical pots & MIDI controllers (Main Vol, Phones Vol, Monitor Mix, Mod Wheel, Aftertouch, Breath).
- `Y:$0077..$011E`: Per-voice H8S readback & control state (`8 voices × $15` words).
- `Y:$0400..$0487`: Precomputed Supersaw detuned phase increments (`$0400..$047F`) & per-voice smoothed base cutoff (`$0480..$0487`).
- `Y:$0600..$09FF`: Free H8S boot-uploaded math tables — 512-word `2^x` exponential LUT (`Y:$0600`) and 512-word `0.25/x` reciprocal LUT (`Y:$0800`).
- `Y:$1000..$113F`: 16-sample ping-pong ESAI DMA buffers (`RX0/1`, `TX0/1/2` × 2 halves × 32 words).
- `Y:$1140..$117F`: 16-sample stereo synth bus (`Y_MIX_BUF_L/R`), per-voice mix (`Y_VOICE_MIX`), and Supersaw accumulator (`Y_SS_ACC`).
- `Y:$1180..$11A7`: Stage 4 FX state & block-rate cache (**40 words**, zero external SRAM required).
- `Y:$11A8..$1BFF`: **2,648 words free** 0-wait internal Y-RAM.
- `X:$040000..$0413FF` (External 256K SRAM): 5 morphing spectral wavetables (4 frames × 256 samples each), procedurally generated at boot.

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
- **JP-8000 5-Saw Supersaw (`8`, Osc 1 & 2):** Asymmetric detune ratios (`Y_SS_RATIOS`) with hoisted **JP-8000 mix law** (`center = 0.75 - 0.45*u`, `side = 0.06 + 0.23*u`) and 1-pole fundamental HPF.
- **Virus TI-Style Fat Saw (`9`):** Dual slowly-beating detuned saw oscillators (`0.15..0.48 Hz` across PW) with subtle DC-compensated parabolic ramp tilt.
- **Flat-Top (Top-20%) Mipmaps & `< 187.5 Hz` Naive Bypass:** Both Wave 8 and Wave 9 run naive sawtooth below `187.5 Hz` (`inc < $010000`) and switch seamlessly to `X_MIP_CLEAN` at/above `187.5 Hz` using tightened octave-switch thresholds `band = clamp(clb(1.5 * inc) + 6, 0, 7)` (6–20 kHz crossover delta `< 0.18 dB`, zero Gibbs overshoot).
- **Modern Synthesis (`10..16`):** West-Coast Wavefolder (`10`), 2-op Thru-Zero Linear FM (`11`), and 5 Morphing Spectral Wavetables (`12..16`: Glass, Vocal, Brass, Metal, Acid).
- **Cross-Oscillator Modulation (`src/inc/voice_audio.inc`):** Sub-sample Hard Sync (`Osc 2 → Osc 1`, stock polarity `$03` = ON / `$06` = OFF), Ring Mod (`Osc 1 × Osc 2`), Osc 2 → Osc 3 Thru-Zero Linear FM, and stock-matched Oscillator Start Phase reset.

---

## 5. ZDF Nonlinear Filter & Modulation (`src/inc/filter_zdf.inc`, `src/inc/voice_ctrl.inc`)

- **24 dB Roland/Prophet 4-Pole ZDF Ladder (LP/BP/HP):**
  - Solves exact trapezoidal TPT feedback `S_exact = (1 - G) * (G^3*s1 + G^2*s2 + G*s3 + s4)` with 2-bit Q21 pre-division headroom `4 * (0.25*x_in - (k/4)*S_exact) * inv_den`, eliminating high-frequency (`> 12 kHz`) period-doubling limit cycles.
  - Block-hoisted `inv_den = 1 / (1 + k * G^4)` computed via `Y:$0800` reciprocal LUT; per-sample `G` linear ramp (`VS_FILT_CUR/STEP`).
  - Conditional dispatch: fast linear path when `Overdrive == 0` and `Resonance < 0.78`; single-point unity-gain cubic soft-clip (`u - 0.25*u^3`) on the feedback node when driven.
- **12 dB Cytomic TPT SVF (LP/BP/HP):** Pure Q23 block-hoisted `a1, a2, a3` with smooth high-frequency resonance taming above `~11 kHz` to prevent 1×-rate Nyquist foldback.
- **Cutoff Mapping & Smoothing:** Matches stock H8S `+3.5` octave offset (`+$1C0000` → `19.5 Hz .. 17.5 kHz`), with a 10.7 ms (`>> 9`) smoother isolated to the base cutoff knob while keytracking snaps instantaneously on Note-On.
- **Modulation & Spread Mode:** All 32 Factory LFO shapes (free + MIDI clock sync + S&H), shared ADSRs with click-free retrigger pickup, and **Spread Mode** mapped to Part 1 `X:$051A..$051D` (when `Pan Mod Rate == 0` & `Sync == Off`, continuously pans alternating voices L/R by `Pan Depth`).

---

## 6. Stereo FX Pipeline — Synth Part 1 (`src/inc/fx_dist.inc`, `src/inc/fx_eq.inc`)

Runs in-place on `Y_MIX_BUF_L/R[16]` in **Distortion → EQ** order so the EQ can sculpt tone and tame top-end post-waveshaping. All FX parameters read **Part 1 (`X:$04E2..$051D`)**; Audio Input 2 (Part 0 `X:$04A6..$04E1`) and Delay/Chorus/Reverb are intentionally excluded to reserve P-RAM and CPU cycles for 8-voice polyphony and 96 kHz oversampled distortion.

1. **2× Oversampled (96 kHz) Stereo Distortion (`fx_dist.inc`):**
   - **Parameters:** `X:$04EB` (Level), `X:$04EC` (Mod Wheel depth), `X:$04ED` (Compensation), `X:$04F1` (Output Level).
   - **Oversampling:** Exact linear-phase 4-tap symmetric halfband FIR upsampler (`9/16, -1/16`) and phase-aligned downsampler (`1/2, 9/32, -1/32`, centered on `we2` at `t = n - 3.0`), suppressing 7 kHz → 13 kHz foldback aliasing by **15.9 dB** vs 1×.
   - **Waveshaper & Level Control:** `1×..4,096×` (`+72 dB`, `0.15*d + 0.85*d^2`) calibrated for the `-36..-46 dBFS` polyphonic synth bus, asymmetric triode/diode knee (`+4096× / -2048×`) into `1.5*s - 0.5*s^3`, squared 36 dB Compensation (`-12..-48 dB`), 36 dB Output Level (`-24..+12 dB`), and a 1-pole ~15 Hz DC blocker (`R = $7FC000`) placed before the final `×4` gain for guaranteed headroom (`DC < -85 dB`).
   - **True Bypass:** `0` audio-rate cycles when `Distortion Level == 0` & `Output Level == 0 dB` (`0.13%` CPU).
2. **Stock-Layout 3-Band Stereo TPT EQ (`fx_eq.inc`, `P:$0040..$00E3`):**
   - **Parameters:** `X:$04F2` (**Bass**, 200 Hz 1-pole TPT Low Shelf), `X:$04F3` (**Treble**, 5.6 kHz 1-pole TPT High Shelf), `X:$04F4` (**Mid**, 2.0 kHz `Q=1.0` Cytomic TPT SVF Bell).
   - **Design:** Block-rate (`fs/16`) dirty-checked gain scaling (`-12 dB` cut / `+9.5 dB` boost), full 56-bit accumulator combine, unconditional TPT stability, and **True Bypass** (`0` cycles) when all 3 bands are centered (`0 dB`).
