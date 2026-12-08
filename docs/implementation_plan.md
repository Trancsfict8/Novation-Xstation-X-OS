# Novation X-Station Clean-Room DSP56367 Engine — Architecture & Implementation Plan

## Goal Description
Commit the verified clean-room "Hello World" framework (`Cleanroom/`) onto a new branch in the parent repository (`X-Station-Pro-Engine`), and architect a modular, from-scratch DSP56367 synthesis and effects engine that drops seamlessly into the stock H8S/2320 OS (`XS3003 OS.syx`) with zero H8S executable code modifications.

By discarding stock binary patching and owning every word of the 3,660-word Stage 2 DSP56367 image, we eliminate the address-collision and code-space ceiling hit after v14 while unlocking modern virtual-analog, supersaw, thru-zero FM/wavefolder, ZDF nonlinear filtering, and studio-grade external-SRAM stereo FX.

---

## Hardware Resource & Space Budget Analysis

### 1. Memory & Cycle Envelopes (Verified on Stock Hardware)
| Resource | Available | Clean-Room Strategy |
|---|---|---|
| **Stage 2 P-RAM Slot** (`0x0E00C..0x10AF6`) | **3,404 executable words** (`P:$0100..$0E4B`) | Modular `include` assembly, shared Osc/Env/LFO kernels, zero static data bloat |
| **DSP Clock / Cycle Budget** (`PCTL=$0D001C`) | **174 MHz** -> **3,625 cyc/sample** @ 48 kHz (**3,945** @ 44.1 kHz) | Hybrid **16-slot Control-Rate Scheduler** (`fs/16` ≈ 3.0 kHz @ 48 kHz / 2.76 kHz @ 44.1 kHz, exact stock H8S ADSR/LFO/Portamento timing) + full audio-rate voices + stereo FX |
| **Internal X-RAM** | **11,264 verified words** (`X:$0000..$2BFF`; `X:$2C00+` unmapped on silicon!) | H8S param mirror (`$0000..$051D`), 1K sine LUT (`$1000..$13FF`) + Stage 2 tables (`$1400..$1BFF`), per-voice hot state (`$2000..$2BFF`) |
| **Internal Y-RAM** | **7,168 words** (`Y:$0000..$1BFF`) | ESAI DMA (`$54..$5D`), H8S boot LUTs (`$0600..$09FF`: free `2^x` exp + `1/x` reciprocal!), voice readback (`$0077..$011E`), FX hot state |
| **External SRAM** (`AAR0=$040631`) | **262,144 words** (`X:$040000..$07FFFF`, ~5.4 s stereo @ 48 kHz) | Stereo Tape/Ping-Pong Delay lines, 4-ch Householder FDN / Modulated Reverb + Shimmer pitch buffer, Stereo BBD Chorus lines, optional wavetable banks |

> [!TIP]
> **Free Math Tables from Stock H8S Boot:** Before entering the main loop, the stock H8S automatically uploads a 512-word **exact `2^x` exponential LUT** (`Y:$0600..$07FF`), a 512-word **exact `1/x` reciprocal LUT** (`Y:$0800..$09FF`), and 9 wavetable blocks (`Y:$0C00..$0FFF`) over HI08. Using `Y:$0800..$09FF` gives us **single-cycle division** for ZDF `g/(1+g)` and PolyBLEP `1/dt` at **zero P-RAM cost**.

### 2. Planned P-RAM Word Budget (Target <= 3,100 / 3,404 words, ~300 words headroom)
| Module (`src/*.inc`) | Est. P-Words | Responsibility |
|---|---:|---|
| `vectors_hw_init.inc` | 260 | Vectors (`P:$0000`, `P:$003E`), PLL/AAR/HI08/DMA/ESAI/CODEC SPI, boot LUT gen |
| `hi08_boot.inc` | 90 | Mandatory boot handshake (`HF3`, `Y:$0FFF`, `Y:$002C`, `Y:$002B`) + polled HI08 bridge |
| `audio_io.inc` | 220 | Timer 1 SR detect, DMA reload, ADC inputs (`Y:$54..$57`), preamp latch (`X:$020000`/`HDR`), monitor mix, DAX S/PDIF, Input LEDs |
| `voice_ctrl.inc` | 480 | 8-slot `fs/8` scheduler: H8S voice gate/retrigger (`X:$002E`/`Y:$007E`), portamento, 2x exp ADSRs, 2x LFOs, mod matrix, pitch/cutoff smoothing, H8S readback (`Y:$7E/$85/$87`) |
| `osc_engine.inc` | 680 | Shared 3-osc kernel: PolyBLEP/PolyBLAMP VA (Saw/Pulse/Tri/Sine), 5-osc Supersaw, Thru-Zero FM + Wavefolder, Wavetable morph, Hard Sync, Ring Mod, Colored Noise |
| `filter_zdf.inc` | 420 | True ZDF 4-pole nonlinear Ladder (24 dB LP/BP/HP) + ZDF 2-pole TPT SVF (12 dB LP/BP/HP) with per-stage rational soft-clip overdrive |
| `fx_bus.inc` | 820 | Pre-FX Drive + 3-band EQ, 3-tap BBD Stereo Chorus / 6-stage Phaser, Tempo Ping-Pong Tape Delay, 4-ch Modulated FDN Reverb (+ Shimmer mode), Master Soft-Clip Limiter |
| **Total** | **~2,970** | **~434 words (~13%) reserved headroom inside the 3,404-word slot** |

---

## System Architecture

```mermaid
flowchart LR
    H8S["Stock H8S/2320\nKnobs / Keys / MIDI / LCD"] -->|"HI08 Polled Bridge\nX:$0000..$051D"| CTRL["Control Scheduler\n(fs/8 ≈ 6 kHz)\n1 Voice/Sample"]
    CTRL -->|"Smoothed Pitch, Env,\nLFO, Filter g, Drive"| VOICES["8-Voice Poly Core\n(Audio Rate)\n3x Modern Osc + Mix"]
    VOICES --> FILT["ZDF Nonlinear Filter\n12dB SVF / 24dB Ladder\n+ Per-Stage Drive"]
    FILT --> BUS["Stereo Synth Bus\n+ Master Soft-Clip"]
    ADC["ESAI RX0/RX1\nAudio In 1/2 + USB"] --> IO["Audio I/O Matrix\nPreamp Latch + Mon Mix"]
    BUS --> FX["Stereo FX Rack\n(256K Ext SRAM)\nDrive/EQ -> Chor/Phas\n-> Tape Delay -> FDN Rev"]
    IO --> FX
    FX --> OUT["ESAI TX0/1/2 + DAX\nMain / Phones / USB / S/PDIF\n+ Port C Peak LEDs"]
```

---

## Approved Decisions (Locked for Execution)

1. **Git Branch & Tracking (`feat/cleanroom-engine`):**
   - Branch from `main` in parent repo (`X-Station-Pro-Engine`).
   - `Cleanroom/.gitignore` ignores `build/`, `dist/`, `XS3003 OS.syx`, and Python caches — tracking only `scripts/`, `src/`, `docs/`, `config/`, and `.gitignore`.
2. **8-Voice Polyphony & 17-Slot Modern Oscillator Map (`0..16`):**
   - Procedural boot-generated power-of-2 mipmaps in internal X-RAM (`X:$1000..$1BFF`) / external SRAM (zero Stage 2 P-RAM bloat) keep the Supersaw loop branchless.
   - `0`: Pure Sine | `1`: PolyBLAMP Triangle (PW -> tilt/fold) | `2`: Clean Digisaw (PolyBLEP Saw) | `3`: Square / Variable PWM (PolyBLEP Pulse) | `4..7`: White / HP / BP / HBP Noise
   - `8`: **JP-8000 7-Saw Supersaw** (enabled on **both Osc 1 and Osc 2**; shared base-pitch mipmap pointer across branchless `DO #7` loop with asymmetric detune ratios + 1-pole fundamental HPF; PW -> detune spread)
   - `9`: **Virus TI-style Fat Saw** (boot-generated mipmap with subtle slew/phase-dispersed harmonics)
   - `10`: **West-Coast Wavefolder** | `11`: **Thru-Zero Linear FM** | `12..16`: **Morphing Spectral Wavetables** (external SRAM, PW -> morph)
   - Keep **Hard Sync** (Osc 2 master -> Osc 1 slave with PolyBLEP step correction) and **Ring Mod**.
   - **Osc 3 Budget Optimization:** Off Supersaw; streamlined to basic VA/Sub waves (Sine, Tri, Saw, Pulse, Noise) to cap worst-case cycles and save per-voice X-RAM.
3. **FX Bus Allocation:** Dedicate the full stereo FX rack (Drive/EQ -> 3-Tap BBD Chorus / 6-Stage Phaser -> Tempo Tape Ping-Pong Delay -> 4-Ch FDN/Shimmer Reverb -> Master Limiter) to **Part 0 (Synth + routed Audio Inputs)** first, keeping Audio Input 1/2 preamp/monitor/LEDs intact; add independent Part 1 Input FX only if cycle/P-word budget remains.
4. **24 dB ZDF Filter Character:** **Roland/Prophet-style resonance-compensated 4-pole ZDF** as default clean behavior, with **Overdrive > 0** engaging Moog-style ladder warmth and per-stage nonlinear saturation.

---

## Proposed Changes

### Stage 0: Git Branching & Clean-Room Toolchain Upgrade — COMPLETE
- Create branch `feat/cleanroom-engine` in parent repo and add `Cleanroom/.gitignore` + initial commit of the verified Hello World framework.
- #### [MODIFY] [asm56367.py](file:///E:/User/Documents/Ghidra%20Projects/Novation%20X%20station%20binary.rep/Firmware/X%20Station%20OS%203.0.03/X-Station-Pro-Engine/Cleanroom/scripts/asm56367.py)
  - Add `include "path"` directive for modular source organization.
  - Add parallel ALU + single/dual X:Y move encoding (crucial for hitting ~275 cyc/voice and ~1,100 cyc/FX on DSP56367!).
  - Add conditional ALU instructions (`ifcc`, `ifcs`, `ifeq`, `ifne`, `ifmi`, `ifpl`, `ifgt`, `ifle`) and `macr`/`mpyr`/`cmpm`/`max`/`min`.
  - Print a per-file/per-section P-word usage breakdown at assembly time.
- #### [NEW] `scripts/dsp_sim.py`
  - Python fixed-point Q23 reference models for the PolyBLEP/Supersaw/Wavefolder oscillators, ZDF filter, and FDN reverb that render `.wav` files and verify gain staging, DC offset, stability, and frequency response *before* flashing hardware.

---

### Stage 1: Polyphonic Synth Core (8 Voices + Full H8S Contract) — COMPLETE & HARDWARE-VERIFIED
- #### [DONE] `docs/voice_ram_contract.md`
  - Complete word-by-word map of all 100 per-voice X-RAM words (`X:$002E..$0091`) and 21 per-voice Y-RAM words (`Y:$0077..$008B`) extracted via Ghidra from H8S `0x1220C..0x133B0`.
- #### [DONE] `src/inc/defs.inc`, `src/inc/hw_init.inc`, `src/inc/hi08.inc`, `src/inc/voice_ctrl.inc`, `src/inc/voice_audio.inc`
  - Refactored verified hardware init and polled HI08 bridge into clean modular includes.
  - Implemented 16-slot `fs/16` control-rate scheduler (`slot = frame_cnt & 15`: Slots `0..7` = Voices `0..7`, Slot `8` = Global Pot/Mod Smoother, Slots `9..15` = reserved for Stage 4 FX/LEDs):
    - Edge-detects H8S voice gate/retrigger bits (`X:$002E` bit 7, `Y:$007E` note-off).
    - Computes Amp Env (Env 1) & Mod Env (Env 2) ADSRs and maintains H8S readback addresses (`Y:$007E` bit 0 attack flag, `Y:$0085` portamento cur, `Y:$0087` amp env level) for seamless H8S voice stealing and legato glide.
    - Computes LFO 1 & LFO 2 (free rate + MIDI tempo sync) + Pitch Bend / Mod Wheel / Aftertouch / Breath routing (`X:$0025..$0027` -> smoothed `Y:$0066..$0068`).
    - Computes exact stock portamento/glide and `< 0.1 cent` concert pitch (`A4 = 440 Hz`) via H8S `Y:$0600` exp LUT.
  - Implemented 8-voice × 3-oscillator audio core (Sine, Tri, Saw, Pulse/PWM), per-sample click-free amplitude ramping, cubic soft-clip master limiter (`1.5*x - 0.5*x^3`), and zipper-free Main/Phones/USB/S/PDIF outputs.

#### Stage 1 Hardware-Verified Telemetry & Lessons Learned
- **Hardware Acceptance Passed (`dist/xstation_stage1_poly8.syx`):** Clean boot with zero hangs/timeouts, complete silence and dark front-panel LEDs at idle, 8-voice polyphony at exact concert pitch (`A4 = 440 Hz`), all 3 oscillators (Sine/Tri/Saw/Pulse + PW), Osc 1/2/3 mixer levels, Octave/Semitone/Detune, Amp Env (ADSR), Mod Env → Pitch & PW, LFO 1 → Pitch, LFO 2 → PW & LFO 2 Rate, Pitch Bend, Mod Wheel, Portamento glide, voice stealing, and zipper-free Main/Phones Volume pots.
- **Exact P-Word Usage (Executable Slot `P:$0100..$0E4B` = 3,404 words; Full Image `P:$0000..$0E4B` = 3,660 words):**
  | Module | P-Words | Notes |
  |---|---:|---|
  | `src/main.asm` | 191 | Reset/ESAI vectors (`P:$0000..$003F`, 4 words) + `audio_isr` (`P:$042F..$04E9`, 187 words) |
  | `src/inc/hw_init.inc` | 206 | PLL, AAR0/1, DMA0..5, ESAI, CODEC SPI, boot 1K Sine LUT gen |
  | `src/inc/hi08.inc` | 53 | Boot handshake (`Y:$0FFF`, `Y:$002C`, `Y:$002B`) + stock-identical `hi08_poll` |
  | `src/inc/voice_ctrl.inc` | 390 | `fs/16` scheduler, pot smoother, portamento, Env1/2, LFO1/2, 3-osc pitch/PW/wave |
  | `src/inc/voice_audio.inc` | 166 | 8-voice × 3-osc render loop, amp ramp, cubic limiter, ESAI TX0/1/2 routing |
  | **Executable Code Total (`P:$0100..$04E9`)** | **1,002 / 3,404 (29.4%)** | **2,402 executable P-words remaining** for Stages 2–4 |
  | **Full Image Footprint (`P:$0000..$04E9`)** | **1,258 / 3,660 (34.4%)** | Includes 256-word IVT (`P:$0000..$00FF`); **2,402 words remaining** |
- **Worst-Case ISR Cycle Count (`PDRC` bit 8):**
  - `M_PDRC` (`X:$FFFFBD`) bit 8 is raised on ISR entry and cleared on ISR exit for scope profiling (**not yet scope-measured on hardware**).
  - **Static worst-case estimate** (all 8 voices × 3 oscillators active + Voice Control slot with trigger + HI08 poll + DAX + LEDs): **~1,297 cycles/sample** (**35.8% CPU** / **~2,328 cycles remaining** @ 48 kHz out of 3,625; **32.9% CPU** / **~2,648 cycles remaining** @ 44.1 kHz out of 3,945).
- **Hardware Quirks, Register Constraints & Memory Layout Discovered:**
  1. **`fs/16` Control Rate Required for Stock H8S Timing:** Running the scheduler at `fs/16` (16 slots) instead of `fs/8` matches exact stock H8S ADSR times, LFO BPM sync multipliers, and portamento speeds with zero coefficient rescaling.
  2. **Stale CCR `N` Flag Before `clr a ifmi`:** `move x:(r0+...), a` does not update CCR `N`, and `cmp y0, a; jmi` during Attack leaves `N=1` entering the store path. Always precede `clr a ifmi` with `tst a` unless the immediately preceding ALU instruction sets `N` from `a`.
  3. **Reversed H8S Mixer Offsets & Pre-Scaling:** H8S `0x129BE..0x12B20` writes voice mixer levels as `+$24=Ext`, `+$26=Osc3`, `+$28=Osc2`, `+$2A=Osc1`, `+$2D=Ring`, `+$2F=Noise`, pre-scaled to `0..$1FC000` (`0..0.25` Q23).
  4. **PW Modulation Slot Order & Scaling:** Verified against stock DSP `P:$09D6..P:$09DE` and H8S `0x12278`/`0x12294`: `+$05`/`+$10`/`+$1B` = **Mod Env (Env 2)** (`VY_ENV2_LVL`, `Y:$0088`) and `+$06`/`+$11`/`+$1C` = **LFO 2** (`VY_LFO2_OUT`, `Y:$008A`). Applying `asl a` + hardware saturation + `0.90` (`$733333`) scaling matches stock 5%–95% PWM without collapsing to DC.
  5. **Port C Open-Drain LEDs:** Initialize `M_PRRC = $000FD8` so bits `0, 1, 2, 5` stay off at idle; `docs/hi08_protocol.md` documents the 4-LED real-time logic analyzer debug pattern.
  6. **Confirmed Stage 1 Internal X/Y-RAM Map:**
     - `X:$0000..$051D`: Stock H8S parameter mirror (voice base `X:$002E`, stride `$64`).
     - `X:$1000..$13FF`: Boot-generated 1,024-word Sine LUT (`±0.5` Q23 = `±$400000`).
     - `X:$2000..$20FF`: Per-voice hot audio state (8 voices × `$20` words). Keep all private X-RAM strictly `< X:$2C00` (hardware ceiling `X:$2BFF`).
     - `Y:$0000..$011E`: ESAI DMA (`$54..$5D`), smoothed pots/mods (`$62..$68`), H8S voice state/readbacks (`$0077 + v*$15`, including `Y:$007E`, `Y:$0085`, `Y:$0087`).
     - `Y:$0500..$0588`: Private scratch (`$0500..$0525`) + full 25-word ISR context save (`$0570..$0588`).
     - `Y:$0600..$09FF`: H8S boot-uploaded `2^x` (`$0600`) and `1/x` (`$0800`) LUTs.
     - `X:$040000..$07FFFF`: External 256K × 16-bit SRAM (reserved for Stage 2 wavetables and Stage 4 stereo FX lines).

---

### Stage 2: Custom Modern Oscillator & Synthesis Engine
- #### [NEW] `src/inc/osc_engine.inc`
  - Shared single-kernel 3-oscillator architecture (Osc 1, Osc 2, Osc 3 per voice) dispatching on the H8S waveform index (`0..16`):
    - **PolyBLEP Saw & Variable-Width Pulse (PWM)** with sub-sample discontinuity correction using `Y:$0800` `1/dt` LUT.
    - **PolyBLAMP Triangle** with waveshaper tilt via PW/Shape knob.
    - **5-Oscillator Supersaw Swarm** (detuned phase accumulators with stereo spread / detune control via PW/Shape knob).
    - **West-Coast Wavefolder** (multi-fold sine/tri with smooth saturation driven by PW/Shape knob).
    - **Thru-Zero Linear Phase Modulation (TZFM)** (Osc 2 -> Osc 1 and Osc 3 -> Osc 2 using the stock FM knob, preserving pitch stability at deep modulation).
    - **Hard Sync** (Osc 2 master -> Osc 1 slave with PolyBLEP step correction).
    - **Morphing Wavetable** (reading harmonic frames in external SRAM `X:$040000+` populated from H8S wavetables or procedural boot generator).
    - **Ring Modulator (Osc 1 x Osc 2)** + **LFSR White / HP / BP / HBP Noise** + **3-Osc Mixer**.

---

### Stage 3: Modern Zero-Delay Feedback (ZDF) Nonlinear Filter
- #### [NEW] `src/inc/filter_zdf.inc`
  - **24 dB Mode:** 4-pole ZDF Transistor Ladder with rational soft-clip saturation `x / (1 + |x|)` (or cubic `x - x^3/3`) on input drive and feedback loop, solved directly per sample using the `Y:$0800` reciprocal LUT (`g` pre-warped at `fs/8` control rate).
  - **12 dB Mode:** Cytomic / TPT ZDF State-Variable Filter with simultaneous LP / BP / HP outputs and smooth resonance limiting (clean self-oscillation across the keyboard without blow-up).
  - Wired directly to H8S Filter Cutoff (`X:$006B`), Resonance (`X:$006C`), Overdrive, Filter Type (LP/BP/HP), Slope (12/24 dB), Filter Env depth, LFO mod, and Keytrack.

---

### Stage 4: Audio I/O Matrix & Modern Stereo FX Bus
- #### [NEW] `src/inc/audio_io.inc`
  - Full stereo ADC capture (`Y:$0054..$0057`), digital input gain (`X:$0006/$0007`), preamp relay/PGA latch mirror (`Y:$0046/$0047` -> `X:$020000` + `HDR` bits 14–15), routing switches (`Y:$0045`), Direct Monitor / USB crossfade (`X:$0023/$0024`), Main/Phones Volume (`X:$0021/$0022`) with zipper-free smoothing, DAX S/PDIF, and Port C open-drain Input Signal/Clip LEDs (`PRRC` bits `0,1,2,5`).
- #### [NEW] `src/inc/fx_bus.inc`
  - Stereo FX chain mapped directly to stock H8S FX RAM (`X:$04A6..$04E1`) and backed by 256K external SRAM (`X:$040000..$07FFFF`):
    1. **Analog Saturation / Tube Overdrive + 3-Band EQ** (`X:$04AF`, `X:$04B6..$04B8`)
    2. **3-Tap Stereo BBD Chorus/Ensemble & 6-Stage Stereo Phaser** (`X:$04B9..$04BF`)
    3. **Tempo-Synced Stereo Ping-Pong Tape Delay** with feedback LP damping & L/R ratio (`X:$04D6..$04DD`)
    4. **4-Channel Modulated Householder FDN Reverb** with 6 modes mapped to `Rev Type` (Room / Plate / Mod Hall / Cathedral / **+12st Shimmer** / **Freeze Pad**) (`X:$04C2..$04D5`)
    5. **Master Bus Soft-Clip Peak Limiter** preventing DAC digital clipping.

---

## Verification Plan

### Automated Tests
1. **Assembler Bit-Exact & Ghidra Gate (every milestone):**
   ```powershell
   python scripts/build_and_pack.py --verify-ghidra
   ```
   - Verifies `word_count <= 3660`, zero H8S bytes touched outside `0x0E00C..0x10AF6`, valid `.syx` checksums, and 100% clean Ghidra `DSP56300:LE:24:default` round-trip disassembly.
2. **Offline Fixed-Point DSP Simulation (`scripts/dsp_sim.py`):**
   - Renders test `.wav` sweeps (PolyBLEP aliasing spectrum, Supersaw detune, ZDF self-oscillation & sweep stability, FDN reverb RT60 decay) and checks peak headroom / zero NaN / zero DC runaway before flashing.
3. **ISR Cycle Budget Measurement:**
   - Measure worst-case cycle count statically from instruction count + empirically via Port C bit 8 (`PDRC` bit 8, raised on ISR entry, cleared on ISR exit) to guarantee `< 85%` CPU load at 48 kHz (`< 3,080` cycles/sample).

### Manual Verification (Hardware Test per Stage)
- **Stage 1:** Flash -> play 8-note chords via keyboard & external MIDI -> confirm clean polyphony, voice stealing, ADSR envelopes, LFO vibrato, pitch bend, and zero hangs.
- **Stage 2:** Sweep Oscillator Waveform `0..16` and PW/Shape/FM/Sync/Mixer knobs -> confirm alias-free VA waves, Supersaw spread, Wavefolder harmonics, TZFM, and Wavetable morphing.
- **Stage 3:** Sweep Filter Cutoff, Resonance (to self-oscillation), Overdrive, LP/BP/HP, and 12/24 dB slope -> confirm smooth, musical ZDF response with zero zipper noise or instability.
- **Stage 4:** Test Audio Inputs 1/2 (preamp switches, LEDs, direct monitor), Main/Phones knobs, and every FX knob (Distortion, EQ, Chorus/Phaser, Tempo Delay, FDN/Shimmer Reverb).
