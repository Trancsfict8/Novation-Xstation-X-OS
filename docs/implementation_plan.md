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

### Stage 2: Custom Modern Oscillator & Synthesis Engine — BUILT & GHIDRA-VERIFIED (READY FOR HARDWARE TEST)
- #### [DONE] `src/inc/osc_engine.inc`, `src/inc/defs.inc`, `src/inc/hi08.inc`, `src/inc/voice_ctrl.inc`, `src/inc/voice_audio.inc`, `src/main.asm`
  - **17-Slot O(1) Jump-Table Oscillator Kernel (`0..16`, all scaled to nominal `±0.5` Q23):**
    - `0`: Linear-interpolated Pure Sine (`X_SINE_LUT` 1024-word, hardware modulo `m2=$03FF`).
    - `1`: **PolyBLAMP Phase-Tilt Triangle** (PW -> strictly monotonic saw-tri phase tilt + 2-corner cubic PolyBLAMP rounding).
    - `2`: **PolyBLEP Clean Digisaw** (5-cycle hardware `Y:$0800` precomputed `1/inc` residual, discontinuity aligned at `phase=0`).
    - `3`: **PolyBLEP Variable-Width Pulse (PWM)** (5%–95% alias-free dual-edge PolyBLEP).
    - `4..7`: **24-bit Galois LFSR White / HP / BP / HBP Colored Noise** (maximal-period `$E10000` tap, PW sweeps filter color).
    - `8`: **JP-8000 7-Saw Supersaw** (enabled on Osc 1 & Osc 2; branchless `DO #7` kernel reading 0-wait internal Clean Saw mipmap `X:$1400..$1BFF` + control-rate precomputed asymmetric detuned increments `Y:$0400..$047F` + 2× center weight + 1-pole fundamental HPF; PW -> detune spread; Osc 3 maps cleanly to Wave 9 Fat Saw).
    - `9`: **Virus TI-Style Fat Saw** (0-wait internal 8-band all-pass phase-dispersed mipmap `X:$2200..$29FF` + linear interpolation + PW twin-tap thickness).
    - `10`: **West-Coast Wavefolder** (3-pass triangle fold driven up to 5× by PW + cubic Buchla warmth).
    - `11`: **Thru-Zero Linear FM (2-op TZFM)** (self-contained 2:1 harmonic modulator, PW -> bidirectional thru-zero index with 0 Hz drift).
    - `12..16`: **5 Morphing Spectral Wavetables** (Glass/EP, Vocal Formant, Organ/Brass, Clav/Metallic, Acid/Sub — 20 frames × 256 samples procedurally generated at boot into External SRAM `X:$040000..$0413FF`, PW -> continuous linear frame morph).
  - **Cross-Oscillator Synthesis (`voice_audio.inc`, render order Osc 2 -> Osc 1 -> Osc 3 -> Noise):**
    - **Hard Sync** (`VX_SYNC_MODE == $06`): Osc 2 master -> Osc 1 slave with 5-cycle sub-sample phase reset (`t_m * inc1`).
    - **Ring Modulator** (`VX_MIX_RING`): `(Osc 1 * Osc 2) << 1`.
    - **Thru-Zero Linear FM** (`VX_FM_BASE/ENV2/LFO2`): Osc 2 -> Osc 3 bidirectional phase modulation (`±4*pi` rad wrap, 0 Hz pitch drift).
    - **Dedicated LFSR Noise Mixer** (`VX_MIX_NOISE`).
- #### Stage 2 Build & Verification Telemetry (`dist/xstation_stage2_osc.syx`)
  - **Assembler & Ghidra Gate Passed:** `2,200 / 3,660` total P-words (**60.1%**; **1,460 P-words remaining** for Stages 3–4); **0** undecoded executable words in `DSP56300:LE:24:default` Ghidra round-trip disassembly.
    - `main.asm`: 172w | `hw_init.inc`: 206w | `hi08.inc`: 47w | `voice_ctrl.inc`: 474w | `osc_engine.inc`: 848w | `voice_audio.inc`: 201w (plus 252w IVT padding).
  - **Static ISR Cycle Audit:**
    - Typical 8-voice VA (PolyBLEP Saw + Pulse + Sine): **~2,056 cyc/sample** (**56.7%** @ 48 kHz / **52.1%** @ 44.1 kHz -> **~1,569 cycles remaining** @ 48 kHz).
    - Extreme 8-voice Dual-Supersaw Stress (all 8 voices × [2× 7-Saw Supersaw + Fat Saw + Sync + Ring + Noise + TZFM]): **~3,170 cyc/sample** (**87.4%** @ 48 kHz / **80.4%** @ 44.1 kHz).
  - **Key Fixes Discovered During Stage 2 Bring-Up:**
    1. **Exact H8S `Y:$0800` LUT Scaling:** Verified from `stock_rom.bin` (`0x14A27..0x14A47`) that H8S uploads `$400000 .. $200802` (`0.25 / x` for `x in [0.5, 1.0)`), matching stock `P:$0C58..$0C62` (`clb` + `normf` + `mpy` + `asl #2`). Updated `dsp_sim.py` to match hardware bit-for-bit.
    2. **`ACT3` Register Field in `asm56367.py`:** Fixed `normf` and variable `asl/asr` register encoding to match Ghidra `dsp56300.sinc` (`a1=2, b1=3, x0=4, y0=5, x1=6, y1=7`).
    3. **Zero-Page Y-RAM Scratch (`Y:$0010..$001E`) & Unified 8-Word Osc Struct:** Verified `Y:$0010..$002A` untouched in `stock_rom.bin`, saving ~225 P-words and ~600 cycles/sample across 8 voices.

---

### Stage 2.5: 16-Sample Ping-Pong DMA Block Refactor — COMPLETE & HARDWARE-VERIFIED
Hardware `M_TCR1` LED profiling during Stage 2 bring-up revealed that real DSP56367 silicon runs at **~1.36×** our sample-by-sample emulator cycle count (from 2-cycle indexed struct moves and `fs/16` control-slot spikes), pushing 8-voice multi-oscillator patches to 75–103% before Stage 3/4. Pivoted cleanly to a **16-sample ping-pong ESAI DMA block architecture (`0.33 ms` latency @ 48 kHz)** to reclaim ~40–50% CPU headroom structurally.

- #### [HARDWARE-VERIFIED] Stage 2.5 Ping-Pong DMA & Polyphony Stability (Commit `20ece01`)
  - **Passed on real X-Station hardware:** Zero voice corruption, smooth click-free voice stealing and envelope pickup on rapid staccato long-release Supersaw chords, zero 3 kHz spectral bands.
  - **Ping-Pong ESAI DMA & Minimal ISR (`audio_io.inc`, `main.asm`):** `audio_isr` saves only 7 zero-page registers (`Y:$0022..$0028`), feeds DAX S/PDIF, toggles `Y_DMA_HALF` every 16 frames, computes exact 1-sample `Y_TMR_PERIOD = (dt >> 4)` (`0x0714` @ 48 kHz), reloads DMA0..4, and raises `Y_BLOCK_READY = 1` (**`57.0` cyc/samp avg = `1.57%` emu / `~2.1%` est. silicon @ 48 kHz**).
  - **Block Control Rate (`voice_ctrl.inc`):** Single once-per-block (`fs/16` = 3 kHz) `ctrl_update_block` with pot smoothing + Main/Phones 16-sample ramp deltas, fast idle-voice early exit, click-free envelope pickup on retrigger/steal (preserving H8S `Y:$7E/$85/$87` readbacks), `VS_FLAGS` bitmask, and `vc_cpu_guard` hook.
- #### [HARDWARE-VERIFIED] Stage 2.5 Oscillator, Crossover & Shimmer Fixes (Commits `d0e5e03` / `7b13c37`, `dist/xstation_stage2_osc.syx` Checksum `0x03724DBC9`)
  - **Passed on real X-Station hardware:** Flat-top mipmap, seamless 187.5 Hz crossover, JP-8000 mix law, Virus Fat Saw movement, Detune + Hard Sync polarity, and `'SSAW5'` LCD label all verified cleanly on silicon.
  - **Fixed Inverted Hard Sync Polarity (`voice_ctrl.inc`, `defs.inc`, `voice_ram_contract.md`):** Verified from stock H8S `0x12228..0x12240` & stock DSP `P:$0C0E..$0C20` that `$000006` = Sync OFF and `$000003` = Sync ON. Fixed `cmp #$06, a` $\rightarrow$ `cmp #$03, a`, resolving the Detune knob waveform-spike / locked-pitch bug on Sine and all VA waves.
  - **Flat-Top (Top-20%) Mipmap Taper & Shared `X_MIP_CLEAN` (`osc_engine.inc`):** Removed the clipped, phase-flipping `X_MIP_FAT` table (reclaiming **2,048 words** of 0-wait internal X-RAM at `X:$2200..$29FF`!), aligned `X_MIP_CLEAN` to exact rising sawtooth polarity with `H1 = 1/π = 0.3183`, and replaced the earlier Welch taper with a **Flat-Top (Top-20%) taper** (`w = 1.0` completely flat for `k <= 0.80 * nh`, smooth C1 roll-off `w = 1 - (5*(u - 0.80))^2` on top 20% down to `0` at `nh`, peak `<= 0.583`, zero Gibbs overshoot).
  - **Tightened `VS_MIP_PTR` Octave-Switch Thresholds (`voice_ctrl.inc`):** Replaced `clb(inc) + 7` (which skipped Band 0 above 187.5 Hz and caused an audible crossover seam) with `band = clamp(clb(1.5 * inc) + 6, 0, 7)`. Band 0 (`127` harms) now stays active across `187.5..250 Hz` (`G3..B3` $\rightarrow$ flat to `20..24 kHz`), Band 1 (`64` harms) across `250..500 Hz` (`C4..B4`), Band 2 (`32` harms) across `500..1000 Hz`, eliminating the ~188 Hz seam (`F3` naive vs `G3` Band 0 `6–18 kHz` delta = **`-0.09 dB`**, `6–20 kHz` delta = **`-0.14 dB`**; `B3` $\rightarrow$ `C4` = **`-0.17 dB`**; `B4` $\rightarrow$ `C5` = **`+0.01 dB`**!).
  - **Low-Register Naive-Saw Bypass (`< 187.5 Hz`) + JP-8000 Mix Law (`osc_w8_supersaw`):** Both `osc_w8_supersaw` and `osc_w9_fatsaw` run all-saw naive below `inc < $010000` (`< 187.5 Hz` @ 48 kHz) and flat-top mipmaps at/above it at zero extra RAM cost. Added hoisted per-block **JP-8000 mix law** on `osc_w8_supersaw` (`center = 0.75 - 0.45*u` ducking `0.70 -> 0.525 -> 0.35`, `side = 0.06 + 0.23*u` rising `0.084 -> 0.175 -> 0.266` across PW, halved on naive path to match `±0.5` mipmaps identically).
  - **Always-On Moving Virus Fat Saw (`osc_w9_fatsaw`):** Reuses 2 Supersaw phase slots (`VS_SS1_PH0..1`, `VS_SS2_PH0..1`, plus dedicated `VS_FS3_PH0..1` at `+$26..$27` for Osc 3) with constant slow beat offset (`$000030 + (u >> 16)` $\rightarrow$ `0.15 / 0.32 / 0.48 Hz` across PW), rendered via low-register naive-saw bypass or linear-interpolated `X_MIP_CLEAN`, plus DC-compensated subtle parabolic ramp tilt (`y = x + 0.14*(x² - 1/24)`).
  - **LCD Label Override (`config/lcd_overrides.json`, `docs/h8s_strings.md`):** Renamed Wave 8 from `'SSAW7'` $\rightarrow$ `'SSAW5'`.
- #### Stage 2.5 Updated Verified Telemetry (`dist/xstation_stage2_osc.syx`, Commit `d0e5e03`)
  - **P-RAM Footprint:** **`2,683 / 3,660` P-words (`73.3%`; `977` P-words remaining)**, `.syx` grand checksum **`0x03724DBC9`**, **0 undecoded executable words** in Ghidra `DSP56300:LE:24:default`.
    - `main.asm`: 18w | `hw_init.inc`: 209w | `hi08.inc`: 49w | `audio_io.inc`: 249w | `voice_ctrl.inc`: 583w | `osc_engine.inc`: 1,045w | `voice_audio.inc`: 278w (+ 252w IVT padding).
    - **Reclaimable P-RAM Note:** ~120–150 P-words can be reclaimed via deduplicating `vc_env1/2`, `LFO1/2`, and `audio_write_block` TX1/TX2 scaling loops before Stage 4.
  - **Confirmed Block Memory Layout (0-Wait Internal RAM):**
    - **Ping-Pong ESAI DMA (Y-RAM):** `Y:$1000..$113F` (`RX0/1`, `TX0/1/2` × 2 halves × 32 words; 0 H8S collisions).
    - **0-Wait Block Scratch Buffers:** `Y:$1140..$117F` (`Y_MIX_BUF_L/R`, `Y_VOICE_MIX`, `Y_SS_ACC`), `X:$1C00..$1C3F` (`X_OSC_BUF`, `X_OSC2_BUF`, `X_SYNC_TM`, `X_PH_BUF`).
    - **Free Internal X-RAM Reclaimed:** `X:$2200..$2BFF` (**2,560 words** free after removing `X_MIP_FAT`!).
    - **Zero-Page ISR Context:** 7-word save area at `Y:$0022..$0028` (`x0, y0, a0..a2, r0, m0`).
    - **Stage 3 Filter Placeholders:** `VS_FILT_CUR` (`+$31`), `VS_FILT_STEP` (`+$32`), and `+$33..+$3F` (13 words/voice) reserved in `X_VSTATE`.
  - **Block CPU Benchmarks (`DSP56300Emu` × `1.36` est. real silicon @ 48 kHz = `3,625` cyc/sample):**
    - `audio_isr` overhead: **`57.0` cyc/s (`2.1%` est. silicon)** | True Idle (0 voices): **`135.9` cyc/s (`5.1%`)**
    - Case 1 (`8v O1=SSAW5`): **`835.6` cyc/s (`31.3%`)** @ C4 mip | **`748.6` cyc/s (`28.1%`)** @ C2 naive
    - Case 2 (`8v O1=SSAW5 + O2=SINE`): **`1,121.0` cyc/s (`42.1%`)**
    - Case 3 (`8v O1+O2=SSAW5`): **`1,348.6` cyc/s (`50.6%`)**
    - Case 4 (`8v O1=SSAW5 + O2=VIRUS`): **`1,414.0` cyc/s (`53.1%`)**
    - Case 5 (`8v O1+O2=VIRUS`): **`1,479.5` cyc/s (`55.5%`)** @ C4 mip | **`964.5` cyc/s (`36.2%`)** @ C2 naive
    - Case 6 (`8v O1+O2=VIRUS + O3=SAW`): **`1,883.6` cyc/s (`70.7%`)**
    - Case 7 (All maxed: `Dual-SSAW5 + O3 + Sync + Ring + Noise + TZFM`): **`2,115.8` cyc/s (`79.4%`)**

---

### Stage 3: Modern Zero-Delay Feedback (ZDF) Nonlinear Filter, Factory LFOs & Spread Mode — COMPLETE & HARDWARE-VERIFIED
- #### [HARDWARE-VERIFIED] `src/inc/filter_zdf.inc`, `src/inc/voice_ctrl.inc`, `src/inc/voice_audio.inc` (`dist/xstation_stage3_filt.syx`, Checksum `0x03840816C`)
  - **Passed on real X-Station hardware:** Exact cutoff mapping (`19.5 Hz .. 17.5 kHz`), exact 4-pole TPT feedback `S_exact = (1 - G) * S` + Q21 pre-div headroom (zero limit cycles up to 17.5 kHz @ max Q), smooth resonance rescaling + HF aliasing taming, single-point unity-gain soft-clip overdrive, 10.7 ms cutoff smoother, Two-Tier CPU Guard (`78% / 87%`), all 32 Factory LFO shapes, and Part 1 Spread Mode (`X:$051A..$051D` + `'  0-Spread Mode-'` LCD hook).
  - **24 dB Mode:** 4-pole ZDF Roland/Prophet Ladder (LP/BP/HP) with per-sample `G` ramp (`VS_FILT_CUR/STEP`), block-hoisted `inv_den`, and unity-gain soft-clip feedback warmth when Overdrive > 0 or high Q.
  - **12 dB Mode:** Cytomic / TPT ZDF State-Variable Filter (LP/BP/HP) with pure Q23 hoisted `a1/a2/a3` and clean self-oscillation.
  - **Baseline P-RAM Footprint:** `3,422 / 3,660` P-words (`93.5%`; `238w` tail + `238w` IVT pocket = `476w` available for Stage 4).

---

### Stage 4: Upgraded 2× Oversampled Stereo Distortion + Stock-Layout Stereo EQ — BUILT & GHIDRA-VERIFIED (READY FOR HARDWARE TEST)
- #### Stage 4 Scoped Guardrails (Locked)
  - **Distortion + EQ Only (Synth Engine Part 1 `X:$04E2..$051D`):** Intentionally implements **2× Oversampled Stereo Distortion + Stock-Layout 3-Band Stereo EQ only**. Delay, Chorus, Reverb, and Audio Input 2 (Part 0 `X:$04A6..$04E1`) FX are deliberately omitted to preserve 8-voice polyphony CPU headroom and P-RAM for higher distortion fidelity.
  - **Zero H8S Code Patches:** Uses only the existing stock H8S Part 1 parameter writers (`0x13C2E..0x13D82`) and preserves the zero-H8S-code-patch invariant.
  - **Zero External SRAM:** All FX states and block-rate coefficients live in 0-wait internal Y-RAM (`Y:$1180..$11A7`, 40 words).
  - **True Bypass:** Both Distortion and EQ skip completely (0 audio-rate cycles) when bypassed (`Distortion Level == 0`, or all 3 EQ bands == `0 dB`).
- #### [NEW] `src/inc/fx_dist.inc` (Tail P-RAM, `180`w) & `src/inc/fx_eq.inc` (IVT Pocket `P:$0040..$00E3`, `164`w)
  - Signal flow on `Y_MIX_BUF_L/R[16]` (between `render_block_8_voices` and `audio_write_block`): **Distortion → EQ**.
  - **Upgraded 2× Oversampled Stereo Distortion (96 kHz):**
    - Wired to Part 1 `X:$04EB` (Distortion Level), `X:$04EC` (Mod Wheel depth), and `X:$04ED` (Comp).
    - Exact linear-phase 4-tap symmetric halfband FIR upsampler (48 kHz → 96 kHz, `9/16, -1/16`) and phase-aligned 4-tap halfband downsampler (96 kHz → 48 kHz, `1/2, 9/32, -1/32`).
    - Asymmetric cubic soft-clipper (`G_in = 1..8×`, drive-proportional tube bias `0.28 * d` for warm 2nd-order even harmonics, static `bias_dc` zero-step cancellation), proportional makeup gain (`0.6667 - 0.34 * d`), and 1-pole ~15 Hz DC blocker (`R = $7FC000`).
  - **Stock-Layout 3-Band Stereo TPT EQ:**
    - Wired to Part 1 `X:$04F2` (Bass 200 Hz Low Shelf), `X:$04F3` (Treble 5.6 kHz High Shelf), and `X:$04F4` (Mid 2.0 kHz `Q=1.0` Cytomic TPT SVF Bell).
    - Block-rate (`fs/16`) dirty-checked gain scaling (`-12 dB` cut / `+9.5 dB` boost), full 56-bit accumulator combine, and unconditional TPT stability.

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
