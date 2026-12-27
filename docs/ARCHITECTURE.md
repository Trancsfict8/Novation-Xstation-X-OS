# Novation X-Station X-OS — Technical Architecture

## 1. System Overview

**Novation X-Station X-OS** is a clean-room Motorola/Freescale **DSP56367** synthesis and effects engine (`ROM 0x0E00C..0x10AF6`, max `3,660` 24-bit words) paired with surgical, bootloader-safe **H8S/2320** UI/graphics/FX/LFO 3 hooks (`>= 0x04000`, tracked in [`docs/CAVES.md`](CAVES.md)) for the Novation X-Station (`XS3003 OS`).

```mermaid
flowchart LR
    H8S["H8S/2320 Host OS + Verified >=0x04000 UI/LFO3 Hooks\nKeys / Knobs / MIDI / Live CGRAM / Telemetry / MenuBtn3"] -->|"HI08 Polled Bridge\nX:$0000..$051D\nY:$0077..$011E"| CTRL["ctrl_update_block (fs/16)\nAnalog RC ADSRs, 32 LFOs + Global LFO 3 (Entropy)\nMixer Mods, Glide, Pan Spread + Pan LFO, ZDF, CPU Guard"]
    CTRL --> VOICES["render_block_8_voices (DO #$10)\n8 Poly Voices × 3 Modern Oscs (Character Morphs)\n+ Sync / Ring / TZFM / Noise"]
    VOICES --> FILT["filter_zdf_block (DO #$10)\n24 dB Ladder / 12 dB SVF (~19.8 kHz)\n+ Wide-Open LP Bypass"]
    FILT --> BUS["Y_MIX_BUF_L/R[16]\n+12 dB Synth Bus Boost"]
    BUS --> DIST["fx_dist_block (96 kHz 2× OS)\n4-Mode (Tube / H-Clip / Rectif / SRR)\n2-Page Dist Menu + Phase-Aligned Mix + DC Block"]
    DIST --> EQ["fx_eq_block (DO #$10)\n3-Band Stereo TPT EQ\n(200 Hz / 2.0 kHz / 5.6 kHz)"]
    EQ --> OUT["audio_write_block\n-3 dBFS Brickwall Limiter + Vol Ramps\n→ Ping-Pong ESAI TX0/1/2 + DAX"]
```

### Dual-CPU Hardware Split & Bootloader Invariant
- **Host MCU (Renesas H8S/2320):** Runs the factory OS (`XS3003 OS`) with **permanent byte-for-byte protection of the entire `0x00000..0x03FFF` bootloader sector** (enforced by `verify_bootloader_protection()` before & after `.syx` round-trip; full byte map in [`docs/bootloader_map.md`](bootloader_map.md)). Only `26` length-checked in-place ASCII overrides (`config/lcd_overrides.json`), single-source `VERSION` sync, and verified `>= 0x04000` H8S hooks placed inside 0-XREF dead/bypassed caves (`142 B` reserve remaining in [`docs/CAVES.md`](CAVES.md)) extend the UI/workflow:
  - **Live CGRAM Parameter Graphics (`0x02..0x04`):** All-17-wave 10×8 Osc Character glyphs (auto-generated for intense `Waves 12..16`) + Line 1 `"Osc 1/2/3 Character"`, 4 Distortion curves + `BYP`, live 10×8 Filter response (LP/BP/HP/**Notch V-dip**) + `OPEN`, live 15×8 Env 1/2 ADSR contour, live 15×8 3-Band EQ curve + signed Mid (`-64..+63`).
  - **2-Page Distortion & EQ Menus + Synth FX Lock:** Distortion P1 (`Dst Type:`/`Dist Mix:`) → P2 (`Compensation:`/`Output Level:`), EQ P1 → P2 (`Pan Spread:`/`Output Level:`) with automatic Menu LED, Synth Part 1 + Distortion boot-default, FX `1/2` & `1+2` lock, and FX Select `Distortion ↔ EQ` skip (all non-Synth templates `!= 0x29` pass straight through to stock).
  - **Live Idle Telemetry (`12.5 Hz`) & 20×16 Pixel Boot Logo (`0x00..0x08`):** `0..8` Active Voice Stack Meter (`0x05`, Col 7), 1-cell vertical CPU bar meter (`0x06`, Col 6, polling DSP `Y_CPU_LOAD_LAST` @ `Y:$053C`, `#.#.#` top-10% cap; **`CGRAM 0x07` FREE**), 400 ms sticky Lightning Bolt (`0x08`, Col 8) on voice steal / DSP `vc_cpu_guard`, and boot-once `X-OS` pixel emblem (`0x088FC`).
  - **Filter Menu (`MenuBtn 2` P3/P4), Global LFO 3 (`MenuBtn 3` P14/P15) & 3-Slot Mod Matrix (`Select`/`Control`):** Filter `Analog/Digital` Model + `Tube/Hard/Digital` Overdrive Type (`patch[0xB2]` → `X:$0509`) + `12 dB Notch` (`Type 3`); 3-way LFO Select lighting the wired 3rd LFO LED (`0x17A4D` bit 2), `Waveform ▲` wrap-around / `Dest ▼` button split, Bank 2 Rate/Depth knobs, and `MenuBtn 3` virtual Pages 14 & 15 (`patch[0xAD..0xAF, 0xB4, 0xB5 b0, 0xBC]`); **3-Slot Mod Matrix** via lower-right `Select` (enter + Play/Synth LED blink / cycle `M1→M2→M3→M1`), `Bank/Page` (`*SRC↔*DST↔*Depth`), `Data/Value` edit, and live always-active `Control` knob Quick-Depth (`-64..+63`, `0=OFF`), stored in 6 verified-clean 7-bit SysEx-safe patch bytes (`0x7C/0x8B`, `0xD0/0x47`, `0x5F/0x60` → `X:$050D..$0516`).
- **Audio DSP (DSP56367 @ 174 MHz, `PCTL = $0D001C`):** Runs 100% clean-room 24-bit fixed-point (Q23) assembly at **48 kHz** (`3,625` cycles/sample) or **44.1 kHz** (`3,945` cycles/sample), auto-detected from ESAI/Timer 1 (`M_TCR1`).
- **HI08 Bridge (`src/inc/hi08.inc`) & Mandatory H8S Readback (`docs/voice_ram_contract.md`):** Polled continuously in `main_block_loop` and once per voice inside `render_block_8_voices` (`>= 24 kHz` drain floor); preserves the 3 stock per-voice Y-RAM handshake words (`Y:$007E`, `Y:$0085`, `Y:$0087`) for seamless H8S voice stealing, note-off, and legato glide.

---

## 2. Memory Map & Resource Budget

### P-RAM Layout (`3,659 / 3,660` Words — `100.0%` Used, `1` Word Free — `v1.6.3`)
The stock H8S bootloader loads up to `3,660` 24-bit words starting at `P:$0000`. Because `M_IPRP = $000001` and only the ESAI Transmit Last Slot interrupt (`P:$003E`, `TLIE`) is enabled, both unused flash-backed IVT pockets (`P:$0002..$003D` = 60 words and `P:$0040..$00FF` = 192 words) are 100% utilized with `0` undecoded Ghidra words and `0` `lra` instructions.

| Region / Module | P-Words | Address Range / Role |
|---|---:|---|
| `src/main.asm` (incl. IVT Pocket 1 & `P:$0000..$003F`) | 76 | Reset (`$0000`), `awb_master_limiter` + `fz_sat` + `bio_clr_256` (`$0002..$003D`), `audio_isr` vector (`$003E`), `main_block_loop` |
| `src/inc/fx_eq.inc` (IVT Pocket 2 `P:$0040..$00FF`) | 192 | 3-Band Stereo TPT EQ (w/ 0 dB bypass state clear), `synth_bus_boost`, relocated helpers (`vc_div_q23`, `vc_mix_chk`, `vc_exp_lut`, `va_run_osc`, `ow_noise_pre`, `owf_fold_1`) |
| `src/inc/hw_init.inc` | 176 | PLL, AAR0/1, ping-pong DMA0..4 (loop-rolled TX DMA1..3), ESAI, CODEC SPI, boot Sine LUT & EQ consts |
| `src/inc/hi08.inc` | 46 | Boot handshake (`HF3`, `Y:$0FFF`, `Y:$002C`, `Y:$002B`), `hi08_poll` |
| `src/inc/audio_io.inc` | 198 | Minimal `audio_isr` (~2.0% est. silicon), ESAI TX0/1/2 + DAX, LEDs (`bclr x:<<M_PRRC`) |
| `src/inc/voice_ctrl.inc` | 1,283 | `fs/16` control, Analog RC ADSRs (exp Mod Matrix `AMPD`/`AMPR`), 32 LFOs (`SMTH RAND`/`NOISE`), **Global LFO 3 (7 Dests + `OFF`)**, **3-Slot Mod Matrix (8 Src → 11 Dst incl. exp `L1RT`/`L2RT`/`AMPR`/`AMPD`)**, Noise Env 2, Pan Spread + Pan LFO, Mixer Mods, CPU Guard, ZDF ctrl |
| `src/inc/osc_engine.inc` | 907 | 17 `DO #$10` oscillator kernels, **Osc Character morphs**, intense `Waves 12..16` post-pass, loop-inverted 7-saw `SSAW7`, `DO #$02` Fat Saw, Flat-Top mipmaps |
| `src/inc/filter_zdf.inc` | 247 | 24 dB Roland/Prophet ZDF Ladder + 12 dB Cytomic TPT SVF (incl. **Notch**), **Analog/Digital Model**, **Tube/Hard/Wrap OD**, Wide-Open LP Bypass |
| `src/inc/voice_audio.inc` | 248 | 8-voice `DO #$10` block render, MSB-aligned `VS_FLAGS`, fast `a2` Hard Sync, ZDF hook, stereo L/R amp ramp |
| `src/inc/fx_dist.inc` | 286 | 4-Mode 2× OS (96 kHz) Stereo Distortion (`Tube`/`H-Clip`/`Rectif`/`SRR`), 3.0-smp phase-aligned `Dist Mix`, LFO 3 `Dist Drv` mod (clamped), DC Blocker |
| **Total Span (`P:$0000..$0E4A`)** | **3,659** | **`1`w free in Main Tail (`P:$0E4B`), `0` undecoded Ghidra words, `0` `lra`** |

### Internal X-RAM (`X:$0000..$2BFF` — Silicon Ceiling `X:$2BFF`)
- `X:$0000..$051D`: Stock H8S parameter mirror (8 voices at `X:$002E + v*$64`, incl. `VX_VEL = +$40` raw Note-On velocity; Part 1 Synth FX `X:$04E2..$051D` incl. `X_DIST_MIX = $04FE`, Global LFO 3 `X:$0500..$0508`, `X_FILT_CHAR = $0509`, `X_DIST_TYPE = $050C`, **3-Slot Mod Matrix `X_MM_ANY = $050D` + `X_MM_SLOTS = $050E..$0516`**, `X_PAN_SPREAD = $0519`, and Pan Mod LFO `X:$051A..$051D`).
- `X:$1000..$13FF`: Boot-generated 1,024-word Sine LUT (`±0.5` Q23).
- `X:$1400..$1BFF`: Boot-generated 8-band × 256-sample Flat-Top Clean Saw mipmap (`X_MIP_CLEAN`), shared by Supersaw and Virus Fat Saw.
- `X:$1C00..$1C3F`: 16-sample block scratch (`X_OSC_BUF`, `X_OSC2_BUF`, `X_SYNC_TM`, `X_PH_BUF`).
- `X:$2000..$21FF`: Per-voice hot audio state (`8 voices × $40` words: 3 unified 8-word osc blocks, amp/pan ramps, Virus FatSaw phases `+$20..+$25`, Mod Matrix persistent slots `VS_MM_REL/LFO1R/LFO2R/LFOA/DEC` `+$26..+$2A`, `3w`/voice free `+$2B..+$2D`, ZDF states & hoisted coeffs, LFO S&H latches).
- `X:$2200..$2207`: Boot-initialized 3-Band TPT EQ constants (`$2200..$2204`), `X_LFO3_SH` (`$2205`), and permanently-zero `X_MM_ZERO` anchor (`$2206..$2207`).
- `X:$2210..$228F`: Dedicated 7-Saw Supersaw phase + HPF state (`X_SS_PH_BASE`, `8 voices × $10` words).
- `X:$2290..$2BFF`: **2,416 words free** 0-wait internal X-RAM (`+ 8w` at `$2208..$220F`).

### Internal Y-RAM (`Y:$0000..$1BFF`) & External SRAM (`X:$040000..$07FFFF`)
- `Y:$0000..$000A`: Zero-page 11-word Mod Matrix Destination Bus (`Y_MM_DST..Y_MM_DEC`, incl. `Y:$0006 = Y_MM_AMPR`, 1-word short-address taps).
- `Y:$0010..$003F`: Zero-page single-cycle scratch (`Y_TMP0..Y_TMP9`, 7-word `audio_isr` save area `Y:$0022..$0028`, DMA/DAX/LED counters, LFO 3 outputs `Y:$0034..$003A`, and promoted zero-page audio scalars `Y_VOL_MAIN_CUR/STEP`, `Y_VOL_PH_CUR`, `Y_PAN_VAL`, `Y_FX_DIST_CUR` at `Y:$003B..$003F`).
- `Y:$0062..$006E`: Smoothed physical pots & MIDI controllers (`$62..$68`) extended into zero-copy Mod Matrix Source Bus `Y_MM_SRCS` (`$66..$6E`: MW, AT, [Breath], raw LFO3, Env1, Env2, LFO1, LFO2, Vel).
- `Y:$0077..$011E`: Per-voice H8S readback & control state (`8 voices × $15` words, including `VY_LFO1_PREV`/`VY_LFO2_PREV` and `VY_LFO1_DLY`/`VY_LFO2_DLY`).
- `Y:$0400..$0487`: Precomputed Supersaw detuned phase increments (`$0400..$047F`) & per-voice smoothed base cutoff (`$0480..$0487`).
- `Y:$053C`: `Y_CPU_LOAD_LAST` — live 16-sample `M_TCR1` block tick telemetry polled by H8S idle screen at `12.5 Hz`.
- `Y:$0600..$09FF`: Free H8S boot-uploaded math tables — 512-word `2^x` exponential LUT (`Y:$0600`) and 512-word `0.25/x` reciprocal LUT (`Y:$0800`).
- `Y:$1000..$113F`: 16-sample ping-pong ESAI DMA buffers (`RX0/1`, `TX0/1/2` × 2 halves × 32 words).
- `Y:$1140..$117F`: 16-sample stereo synth bus (`Y_MIX_BUF_L/R`), per-voice mix (`Y_VOICE_MIX`), and Virus FatSaw accumulator (`Y_SS_ACC`).
- `Y:$1180..$11C5`: FX, Limiter, SRR, Pan LFO, and Global LFO 3 runtime state (zero external SRAM required).
- `X:$040000..$0413FF` (External 256K SRAM): 5 morphing spectral wavetables (4 frames × 256 samples each), procedurally generated at boot.

### H8S/2320 ROM Caves & Custom SRAM Summary (Full Map in [`docs/CAVES.md`](CAVES.md))
- **Bootloader (`0x00000..0x03FFF`):** `0` unauthorized bytes modified (`PASS` before & after `.syx` round-trip).
- **Remaining Verified Cave Reserve:** **`142 B`** total (`44 B` `< 0x10000` + `98 B` `>= 0x10000`).
- **Custom H8S SRAM:** `6 B` boot-zeroed internal RAM (`0xFFF408..0xFFF40D`: `telem_div`, `steal_hold`, `telem_cache`, `voice_cache`, `mm_slot`, `mm_field`; `~498 B` internal RAM free + `136 B` ext SRAM `0x17C06..0x17C8D`).

---

## 3. 16-Sample Ping-Pong DMA Block Engine & CPU Telemetry

Audio is processed in **16-sample ping-pong blocks (`0.33 ms` latency @ 48 kHz)**:

1. **Minimal `audio_isr` (`src/inc/audio_io.inc`):** Saves only 7 zero-page registers, feeds DAX S/PDIF from the active TX1 half, and on every 16th frame measures exact 1-sample `M_TCR1` period (`dt >> 4`), toggles `Y_DMA_HALF`, reloads ESAI DMA0..4 to the new half, and raises `Y_BLOCK_READY = 1` (**~55 cyc/sample avg = ~2.0% est. silicon @ 48 kHz**).
2. **Block Control Rate (`ctrl_update_block`, `fs/16 ≈ 3.0 kHz`):** Runs once per 16-sample block, matching stock H8S timing. Computes linear 16-sample ramps for voice L/R amplitudes, filter cutoff `G`, and Main/Phones volume pots.
3. **Two-Tier Dynamic CPU Protection (`vc_cpu_guard`) & Idle Telemetry:** Measures exact wall-clock 16-sample block ticks via `M_TCR1` into `Y_CPU_LOAD_LAST` (`Y:$053C`, 48 kHz budget = `16 × $0714 = $7140`):
   - **Tier 1 (`> 72%`, `$5200`):** Fast-fades (`-50%`/blk, `3.0 ms`) the quietest releasing voice and triggers the H8S idle-screen **400 ms Lightning Bolt**.
   - **Tier 2 (`> 80%`, `$5B00`):** Emergency fast-fade of the quietest held voice so worst-case 8-voice dual-Supersaw + 24 dB NL + FX chords never crackle or overrun.

---

## 4. Oscillator Engine & Osc Character Morphs (`src/inc/osc_engine.inc`)

All 17 waveforms (`0..16`) execute as branchless `DO #$10` block kernels via an O(1) jump table, scaled to nominal `±0.5` Q23:

- **VA Core + Osc Character (`0..3`):**
  - `0` **Sine:** Linear-interpolated `X_SINE_LUT` with live **Wavefold** morph via `PW`/Character (`PW=0` bit-exact; `PW=63` `H3-H1 = +7.0 dB`).
  - `1` **Triangle:** PolyBLAMP **Phase-Tilt** Triangle morphing toward asymmetric saw-like slope (`PW=63` `H2-H1 = -12.6 dB`).
  - `2` **Saw:** PolyBLEP Clean Digisaw (5-cycle `1/inc` via `Y:$0800`) with **Parabolic Bend** morph (`H1` boost `+1.19 dB`, zero clipping).
  - `3` **PWM:** Dual-edge PolyBLEP Variable Pulse Width (`5%..95%`).
- **Colored Noise (`4..7`):** 24-bit Galois LFSR (`$E10000`) with White / HP / BP / HBP modes, expanded ~5.5-octave cutoff sweep, and front-panel Osc Mod Env Depth (`VX_Ox_P_ENV2`) cutoff modulation (`Waves 5..7`).
- **JP-8000 7-Saw Supersaw (`8`, `SSAW7`, Osc 1 & 2):** Loop-inverted nested `DO #$07` over pipelined 6-cycle `DO #$0F` mipmap inner loop and 4-cycle `DO #$10` `< 187.5 Hz` naive-saw bypass (`X_SS_PH_BASE = $2210..$228F`), restoring all 7 asymmetric JP-8000 detune ratios, concave detune curve (`0.20*u + 0.80*u^8`), fixed equal high-mix law, non-uniform quadratic phase stagger (`+1.34 dB` stacked unison), and in-place fundamental HPF.
- **Virus TI-Style Fat Saw (`9`), West-Coast Wavefolder (`10`), Thru-Zero Linear FM (`11`), & 5 Intense Morphing Spectral Wavetables (`12..16`: `WT:SYNC`, `WT:GROWL`, `WT:METAL`, `WT:MONST`, `WT:ACID`):** Flat-Top (Top-20%) 8-band mipmaps with `< 187.5 Hz` naive bypass (`< 0.18 dB` crossover seam) + harmonic post-pass, sub-sample Hard Sync (`Osc 2 → Osc 1`), Ring Mod (`Osc 1 × Osc 2`), `Osc 2 → Osc 3` TZFM, and stock-matched Start Phase reset.

---

## 5. Analog RC Envelopes, ZDF Filter, Global LFO 3 & 3-Slot Mod Matrix (`src/inc/voice_ctrl.inc`, `src/inc/filter_zdf.inc`)

- **Analog RC-Charge / Exponential Envelopes (Env 1 & Env 2):**
  - **Attack:** Authentic RC charging curve targeting an overshoot rail (`1.33 ms` click-free instant minimum, `227 ms` @ 12 o'clock, `8.06 s` max, full Amp Env Velocity via `VX_ENV1_PEAK`) with click-free retrigger/voice-steal pickup.
  - **Decay & Release:** Musical power-law exponential curves (`6.3 ms` min, `251 ms` @ 12 o'clock, `8.84 s` max) with anti-stall minimum step floor for clean Sustain-Up tracking, exact zero-reaching Release, and independent Mod Matrix exponential modulation (`AMPD` / `AMPR`, full `0..127` sweep clamped `[$140000, $670000]`).
- **ZDF Nonlinear Filter (`filter_zdf.inc`):**
  - **24 dB Roland/Prophet 4-Pole ZDF Ladder (LP/BP/HP)** & **12 dB Cytomic TPT SVF (LP/BP/HP/Notch):** Exact `(1 - G) * S` TPT feedback with Q21 headroom, block-hoisted `inv_den` via `Y:$0800`, selectable **`Analog`/`Digital` Filter Model** & **`Tube`/`Hard`/`Digital` wrap Overdrive** (`X_FILT_CHAR` @ `X:$0509`, `MenuBtn 2` P3/P4), HF resonance taming up to **`~19.8 kHz`** with zero limit cycles, and **Wide-Open LP Bypass** (`OPEN`, `-29.2%` CPU).
- **LFO 1, LFO 2, Global LFO 3 (`X:$0500..$0508`), 3-Slot Mod Matrix (`X:$050D..$0516`) & Pan Spread (`X:$0519`):**
  - LFO 1 & 2 support all 32 shapes (Shape 5 = C1 smoothstep **`SMTH RAND`**, Shape 31 = `fs/16` **`NOISE`**), Delay/Fade-In/Gate-Delay/Mode, and Mixer Level Mods.
  - **Global LFO 3** reuses `vc_lfo_step` in bypassed Part 1 Reverb X-RAM (`X:$0500..$0508`), driving 7 destinations (`Flt Cut`, `Flt Res`, `Flt Env`, `Dist Drv`, `Entropy`, `Amp Trem`, `LFO1+2FM`) plus **`Dest 7 = OFF`** (silences panel routing while keeping raw `Y_MM_LFO3` active for the Mod Matrix).
  - **3-Slot Modulation Matrix (`fs/16`):** 8 Sources (`LFO1`, `LFO2`, raw `LFO3`, `ENV1`, `ENV2`, `VELO`, `AFTT`, `MODW`) → 11 Destinations (`OFF`, `CUT`, `RES`, `DRV`, `CHAR`, `PITC`, `AMPR`, `L1RT`, `L2RT`, `LFAM`, `AMPD`) via zero-page destination bus `Y:$0000..$000A` and `X_VSTATE+$26..$2A`, with `X_MM_ANY == 0` fast-skip and full-range exponential scaling on `L1RT`/`L2RT`/`AMPR`/`AMPD`.
  - **Simultaneous Pan Spread & Stock Pan Mod LFO:** Dedicated `X_PAN_SPREAD` (`X:$0519`, EQ Page 2, Init `0`) spreads alternating voices L/R continuously while stock Pan Mod LFO (`X:$051A..$051D`) runs simultaneously on top of it.

---

## 6. Stereo FX & Output Pipeline — Synth Part 1 (`src/inc/fx_dist.inc`, `src/inc/fx_eq.inc`, `src/main.asm`)

Runs in-place on `Y_MIX_BUF_L/R[16]` in **`+12 dB Boost → 4-Mode Distortion → 3-Band EQ → -3 dBFS Brickwall Limiter`** order. All FX parameters read **Part 1 (`X:$04E2..$051D`)**; Audio Input 2 (Part 0) and Delay/Chorus/Reverb/Compressor are bypassed (`no control` LCD labels) to dedicate P-RAM and cycles to 8-voice synthesis and 96 kHz oversampled distortion.

1. **Pre-FX `+12 dB` Synth Bus Boost (`synth_bus_boost` in `fx_eq.inc`):** Clean `×4` saturating makeup gain ahead of FX.
2. **4-Mode 2× Oversampled (96 kHz) Stereo Distortion + Parallel Dry/Wet Mix (`fx_dist.inc`):**
   - **2-Page Distortion Menu:** Page 1 controls **`Dst Type:`** (`X:$050C`: `Tube` / `H-Clip` / `Rectif` / `SRR`) and **`Dist Mix    :`** (`X:$04FE`, exact 3.0-sample phase-aligned Dry/Wet blend); Page 2 controls **`Compensation:`** (`X:$04ED`) and **`Output Level:`** (`X:$04F1`, `-24..+12 dB`). Also accepts `Distort Level` (`X:$04EB`), Mod Wheel (`X:$04EC`), and LFO 3 `Dist Drv` modulation.
   - **True Bypass:** `4.4 cyc/s` bit-exact dry when `(Dist Level == 0 || Dist Mix == 0)` & `Output Level == 0 dB` (shows **`BYP`** on LCD).
3. **Stock-Layout 3-Band Stereo TPT EQ (`fx_eq.inc`, `P:$0040..$00FF`):**
   - **2-Page EQ Menu:** Page 1 controls Bass (`X:$04F2`, 200 Hz Low Shelf), Treble (`X:$04F3`, 5.6 kHz High Shelf), and signed Mid (`X:$04F4`, 2.0 kHz `Q=1.0` Bell, `-64..+63`) with live 15×8 EQ curve and True Bypass at `0 dB`; Page 2 controls **`Pan Spread  :`** (`X:$0519`) and **`Output Level:`** mirror.
4. **Stereo-Linked `-3 dBFS` Brickwall Safety Limiter (`awb_master_limiter`, `P:$0004..$0033`):** Instant-attack / smooth-release peak limiter (`Y_LIM_GAIN` at `Y:$11B0`, ceiling `$5A8279`) ahead of ESAI TX0/1/2 + DAX.
