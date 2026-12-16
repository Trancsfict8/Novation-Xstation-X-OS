# Changelog

All hardware-verified releases of **Novation X-Station X-OS** are documented in this file.  
Per [`docs/RULES.md`](docs/RULES.md), `CHANGELOG.md` is updated **only on hardware-verified `main` merges** (never for intermediate `dev` test builds).

---

## [1.3.1] — 2026-12-16 (Hardware-Verified)

Upgrades the Supersaw oscillator to a full loop-inverted **7-saw JP-8000 Supersaw (`SSAW7`)** with an authentic concave JP-8000 detune curve, fixed equal high-mix law, and non-uniform stacked unison phases, and adds a **phase-aligned parallel Distortion Dry/Wet Mix** control (`Dist Mix    :`).  
**Build footprint:** `3,638 / 3,660` P-words (`99.4%`, `22`w tail free — **`+19w` gained over v1.2.2**, `0` undecoded Ghidra words), **41** safe in-place LCD overrides, SysEx flash tag `RCVE 1.3.01` (`00 0b 01 00 00`), Grand Checksum `0x0392F0143`.

### Added
- **Loop-Inverted 7-Saw JP-8000 Supersaw (`SSAW7`, `osc_engine.inc`, `voice_ctrl.inc`, `defs.inc`, `lcd_overrides.json`):**
  - Replaced unrolled 5-saw `SSAW5` (`147w`) with loop-inverted 7-saw **`SSAW7`** using nested hardware `DO #$07` over a pipelined 6-cycle `DO #$0F` mipmap inner loop and 4-cycle `DO #$10` `< 187.5 Hz` naive-saw bypass (`40.62 cyc/s` naive, `55.69 cyc/s` mipmap in `DSP56300Emu`), accumulating directly into destination `X:(r3)[16]`.
  - Restored all **7 asymmetric JP-8000 detune ratios** (`[0, -0.1100, -0.0629, -0.0195, +0.0199, +0.0622, +0.1075]`) and relocated per-voice 7-saw phases + HPF states into dedicated 0-wait internal X-RAM **`X_SS_PH_BASE = $2210`** (`X:$2210..$228F`, freeing `8w`/voice in `X_VSTATE` and packing Virus Fat Saw phases contiguously at `+$20..+$25`).
  - Added true `0.00%..100%` rescaling of `±0.90` `OSC_PW` with the **JP-8000 concave detune curve** (`det(u) = 0.20*u + 0.80*u^8`: locked `0.00%` unison at `PW=0`, subtle `±0.56%..±2.64%` across the bottom 75% of the knob, ramping smoothly to full `-11.00% / +10.74%` at `PW=127`).
  - Replaced PW-coupled mix fade with a **fixed equal JP-8000 high-mix law** (`0.28` mipmap / `0.14` naive across all 7 saws, 0-clip peak `<= 0.980`) and **non-uniform quadratic boot phase stagger** (`[0.00, 0.07, 0.46, 0.17, 0.20, 0.55, 0.22]` cyc), delivering `+1.34 dB` stacked unison boost at `0%` detune (matching measured JP-8000 hardware `+1.35 dB`), full sideband presence at subtle detune, and `-0.01 dB` F3/G3 crossover continuity.
  - Relabeled Wave 8 (`0x095E9`) from `SSAW5` → **`SSAW7`**.
- **Parallel Distortion Dry/Wet Mix (`fx_dist.inc`, `defs.inc`, `lcd_overrides.json`):**
  - Remapped always-live Part 1 Reverb Level **`X_DIST_MIX = X:$04FE`** (`0..127`) as a dedicated **Distortion Dry/Wet Mix** control (`0` = 100% Dry / True Bypass, `127` = 100% Wet), relabeled at `0x0A67A` → **`Dist Mix    :`** alongside `Dst Type:` and `Dst Level:` on the Reverb FX page.
  - Implemented an **exact 3.0-sample phase-aligned blend** (zero comb filtering, zero extra RAM) reusing `x[n-3]` from `Y_FX_DIST_*_UP` (`50/50 @ 8 kHz = -0.36 dB`).
  - Extended `fxd_chk_active` to trigger **True Bypass** (`4.4 cyc/s` bit-exact dry) whenever **either** `Distortion Level == 0` **or** `Dist Mix == 0`.

---

## [1.2.2] — 2026-12-14 (Hardware-Verified)

Consolidates all verified engine upgrades, modulation additions, gain-staging refinements, and FX expansions landed since `v1.0.0` (internal `dev` milestones `v1.1.0`–`v1.2.2`).  
**Build footprint:** `3,657 / 3,660` P-words (`99.9%`, `3`w tail free, `0` undecoded Ghidra words), **41** safe in-place LCD overrides, SysEx flash tag `RCVE 1.2.02` (`00 0a 02 00 00`).

### Added
- **4-Mode 2× Oversampled (96 kHz) Stereo Distortion (`fx_dist.inc`):**
  - Expanded the 96 kHz halfband-FIR stereo distortion stage to 4 selectable modes:
    1. **`Tube`** — Asymmetric triode/diode soft-clipper.
    2. **`H-Clip`** — Tight symmetric diode/fuzz rail clamp (`±0.75 Q23`).
    3. **`Rectif`** — Virus-style full-wave rectification (`abs(x)`) with `1×..16×` drive scaling and 15 Hz DC blocking.
    4. **`SRR`** — Drive-scaled 96 kHz sample-and-hold Sample Rate Reducer (`48 kHz → 375 Hz`) with unity-level comp bypass.
  - **Reverb Menu Page 2 Controls (Zero-H8S-Code-Patch):**
    - Line 1 **`Dst Type:`** (repurposed `Rev Type:` on `X:$050C`) selects `Tube`, `H-Clip`, `Rectif`, `SRR` (slots 4–5 `--` alias to `Tube`).
    - Line 2 **`Dst Level:`** (repurposed `Rev Decay:` on `X:$0500`) mirrors Distortion Amount (`0..127` → `0.00..1.00`) using **last-touched handoff** with `Distort Level` (`X:$04EB`) so you can dial both type and amount on one LCD screen without paging down.
    - **`Output Level:`** (`X:$04F1`) remains dedicated to `-24..+12 dB` post-distortion level.
- **Wide-Open Low-Pass Filter Bypass (`voice_ctrl.inc`, `filter_zdf.inc`):**
  - When `Type == LP`, effective cutoff is at maximum (`127`), `Resonance == 0`, and `Overdrive == 0`, the ZDF filter loop is bypassed completely—passing full-bandwidth 24 kHz audio untouched and saving **`~29.2%` CPU** across 8 voices.
- **Smooth Random ("Perlin-Style") LFO Wave (`voice_ctrl.inc`):**
  - Replaced redundant LFO Shape 5 (`QUANT S/H`) on **both LFO 1 and LFO 2** with **`SMTH RAND`** — a C1-continuous cubic smoothstep (`3u² - 2u³`) random wave interpolating cleanly between cycle-wrapped random targets at block rate (`fs/16`).
- **LFO 1 & 2 Delay / Fade-In / Mode & Mixer Level Modulations (`voice_ctrl.inc`):**
  - Wired stock LFO 1 & 2 Delay/Fade-In/Gate-Delay timers and Bipolar/Unipolar mode switches.
  - Wired Mixer Level modulation depths (Osc 1/2/3, Noise, Ring Mod).
- **Pre-FX `+12 dB` Makeup Gain & `-3 dBFS` Master Brickwall Limiter (`fx_eq.inc`, `main.asm`):**
  - Added `+12 dB` (`×4`) pre-FX synth bus makeup boost (`synth_bus_boost`) for strong nominal patch level without driving Distortion.
  - Added a stereo-linked **`-3 dBFS` brickwall safety limiter** (`awb_master_limiter` in IVT Pocket 1 `P:$0004..$0033`) ahead of ESAI DAC output to eliminate digital wrap/clip on loud 8-voice chords and high-resonance sweeps.
- **Single-Source Versioning & Bypassed FX LCD Overrides (`VERSION`, `config/lcd_overrides.json`, `docs/RULES.md`):**
  - Added `VERSION` single-source-of-truth syncing Global screen (`XStation XOS` / `M.m.p`), ROM bootloader header, and SysEx flash tag (`RCVE M.m.pp`).
  - Added in-place LCD overrides labeling permanently bypassed FX pages (`Delay`, `Reverb Level`, `Chorus/Phaser`, `Compressor`) as `bypassed` / `no control`.

### Changed
- **Filter Max Cutoff Raised to `~19.8 kHz` (`voice_ctrl.inc`, `filter_zdf.inc`):**
  - Raised upper cutoff ceiling from `~15.8–17.5 kHz` to **`~19.8 kHz @ 48 kHz`** for full top-end air.
  - Fixed 12 dB Cytomic TPT SVF `g + 2R` Q23 headroom at high cutoffs and strengthened high-frequency resonance taper above `~12 kHz` so `fc = 0 → 127 → 0` at `Res = 127` + `Overdrive = 127` remains 100% free of period-doubling limit cycles.
- **Phase A & v1.2 P-RAM / Cycle Optimizations (P1–P8 + IVT Pocket Packing):**
  - Reclaimed P-RAM and cycles across `voice_ctrl.inc`, `osc_engine.inc`, `voice_audio.inc`, `fx_dist.inc`, and `fx_eq.inc` (direct block-rate EQ recalc, shared helpers `fz_sat`, `vc_div_q23`, `vc_mix_chk`, `vc_exp_lut`, `va_run_osc`, `ow_noise_pre` packed cleanly in IVT Pockets 1 & 2).
- **Distortion Gain Staging & Turn-On Slew:**
  - Re-calibrated Distortion drive scaling (`1×..1,024×`) to match the `+12 dB` synth bus and tamed the initial low-level turn-on jump.

### Fixed
- **Pegged CPU/Clip LEDs:** Fixed `M_PRRC` clear instruction (`bclr x:<<M_PRRC`) in `audio_io.inc` so panel status LEDs no longer peg on.
- **`asm56367.py` Hardware Guardrail:** Added a hard `ValueError` blocking invalid 1-word register `movep` encodings targeting `X:$FFFFA0..$FFFFBF` or `Y:$FFFF80..$FFFFBF` (caught and fixed after a `v1.2.0` `hw_init.inc` boot hang).
- **HI08 8-Bit Shift on `Rev Type` (`X:$050C`):** Corrected `fx_dist.inc` mode selector thresholds to match exact HI08 `er1 >> 8` integer values (`$000340 / $0004A0 / $000620 / $000820`) at both 44.1 kHz and 48 kHz.

---

## [1.0.0] — 2026-12-12 (Initial Clean-Room Public Release)

First hardware-verified clean-room replacement of the Novation X-Station (`XS3003 OS`) 3,660-word Motorola DSP56367 Stage 2 audio engine, preserving the zero-H8S-executable-code-patch invariant.

### Highlights
- **16-Sample Ping-Pong ESAI DMA Block Engine (`0.33 ms` latency @ 48 kHz):** Minimal `audio_isr` (~2.1% est. silicon), `fs/16` control rate matching stock H8S timing, polled HI08 bridge, and Two-Tier Dynamic CPU Guard (`78% / 87%` via `M_TCR1`).
- **17-Slot 8-Voice Oscillator Engine (`osc_engine.inc`, `voice_audio.inc`):**
  - PolyBLEP Saw & Variable PWM (5–95%), PolyBLAMP Phase-Tilt Triangle, Sine LUT, 4 Galois LFSR Noise colors.
  - **JP-8000 5-Saw Supersaw (`SSAW5`)** with JP-8000 mix law and fundamental HPF, **Virus TI-style Fat Saw (`VIRUS SAW`)**, **Flat-Top 8-band mipmaps** with `< 187.5 Hz` naive-saw bypass.
  - West-Coast **Wavefolder (`WAVEFOLD`)**, 2-op **Thru-Zero Linear FM (`THRU-Z FM`)**, 5 boot-generated **Morphing Spectral Wavetables** (`WT:GLASS`, `WT:VOCAL`, `WT:BRASS`, `WT:METAL`, `WT:ACID`) in external SRAM.
  - Sub-sample Hard Sync (`Osc 2 → Osc 1`), Ring Mod (`Osc 1 × Osc 2`), `Osc 2 → Osc 3` TZFM, and stock-matched Oscillator Start Phase reset.
- **Zero-Delay Feedback (ZDF) Nonlinear Filter (`filter_zdf.inc`):**
  - 24 dB Roland/Prophet 4-pole ZDF Ladder (LP/BP/HP) + 12 dB Cytomic TPT SVF (LP/BP/HP) with conditional linear/nonlinear overdrive and exact H8S ADSR/LFO/portamento readback compatibility.
- **Spread Mode (`voice_ctrl.inc`):** Part 1 Pan Mod (`Rate == 0`, `Sync == Off`) continuously widens alternating voices L/R with live `'-Spread Mode-'` LCD display.
- **Synth Part 1 Stereo FX (`fx_dist.inc`, `fx_eq.inc`):**
  - 2× Oversampled (96 kHz) Asymmetric Stereo Distortion (4-tap halfband FIR, Comp, Output Level, 15 Hz DC blocker, True Bypass).
  - Stock-layout 3-Band Stereo TPT EQ (200 Hz Low Shelf, 2.0 kHz `Q=1.0` Bell, 5.6 kHz High Shelf, True Bypass).
- **Clean-Room Tooling & Verification:** Custom Python `asm56367.py` assembler, `dsp_sim.py` fixed-point verifier, `build_and_pack.py` SysEx packer with Ghidra headless round-trip verification (`--verify-ghidra`).
