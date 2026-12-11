# Session Handoff — Stage 3 ZDF Nonlinear Filter, Two-Tier CPU Guard, Factory LFOs & Spread Mode (Hardware Fix Pass Complete)

**Date:** 2026-12-10  
**Branch:** `feat/cleanroom-engine`  
**Target Flash Artifact:** `dist/xstation_stage3_filt.syx` (Grand Checksum **`0x0384F54E2`**, `test_asm56367.py` / `dsp_sim.py` / `DSP56300Emu` / H8S LCD hook emulator / Ghidra `DSP56300:LE:24:default` verified)

---

## 1. Current Baseline & Per-File P-Word Breakdown

- **Total P-RAM Footprint:** **`3,383 / 3,660` P-words (`92.4%`)** — **`277` P-words remaining at the end + `238` unused flash-backed IVT words (`P:$0010..$003D`, `P:$0040..$00FF`) = `515` P-words available** for Stage 4 Synth Stereo FX.
  - **0** undecoded executable words in `build/ghidra_out/helloworld_verified.asm` (`DSP56300:LE:24:default`).
  - **2,560 words** of 0-wait internal X-RAM free (`X:$2200..$2BFF`) + **2,688 words** of 0-wait internal Y-RAM free (`Y:$1180..$1BFF`).

| Module | P-Words | Responsibility |
|---|---:|---|
| IVT Padding (`P:$0000..$00FF`) | 252 | Reset + ESAI TLIE (`P:$003E`) vectors (`238`w reclaimable for Stage 4!) |
| `src/main.asm` | 18 | `main_block_loop` (`hi08_poll`, `Y_BLOCK_READY`, `M_TCR1` scope/profiler) |
| `src/inc/hw_init.inc` | 209 | PLL, AAR0/1, ping-pong DMA0..4, ESAI, CODEC SPI, 1K Sine LUT |
| `src/inc/hi08.inc` | 49 | Boot handshake, `Y_BOOT_READY`, polled HI08 bridge |
| `src/inc/audio_io.inc` | 243 | Minimal `audio_isr` (~2.1% est. sil), true stereo soft-clip TX0/1/2, LEDs |
| `src/inc/voice_ctrl.inc` | 1,042 | `fs/16` control, shared ADSR, Factory LFO shapes, Two-Tier CPU Guard, Part 1 Spread/Pan Mod, ZDF filter control (`+$1C0000` cutoff align, LFO clamp, HF res taming, hoisted `G`/`inv_den`/`a1..a3`) |
| `src/inc/osc_engine.inc` | 1,045 | 17 `DO #$10` block oscillator kernels + Flat-Top mipmaps + JP-8000 mix law |
| `src/inc/filter_zdf.inc` | 235 | 24 dB Roland/Prophet 4-Pole ZDF Ladder + 12 dB Cytomic TPT SVF (LP/BP/HP, linear vs. progressive `1x..10x` Overdrive + post-comp saturation) |
| `src/inc/voice_audio.inc` | 290 | 8-voice `DO #$10` render, ZDF filter hook, stereo L/R amp ramp mix |
| **Total** | **3,383** | **`277`w tail + `238`w IVT pocket = `515`w available for Stage 4** |

---

## 2. Stage 3 Hardware-Test Fixes Verified (`dist/xstation_stage3_filt.syx`)

1. **Filter Cutoff Mapping Fixed (`voice_ctrl.inc`):**
   - Root cause: Stock DSP `P:$0A50..$0A52` adds an octave offset (`Y:<0x02>`) to H8S `VX_FILT_CUTOFF` (`@0x17A88 = 0x590F` @ 48 kHz). Missing it shifted the entire cutoff knob down by 3.5 octaves (`127 -> ~5 kHz`, `< 60 -> silent`).
   - Fix: Added `+$1C0000` (+3.5 oct) in 56-bit accumulator `a` before clamping to `[$2C0000, $7B8000]`: **`c=0` → `19.5 Hz`, `c=64` → `788 Hz`, `c=127` → `17.5 kHz`**.
2. **Progressive Filter Overdrive + Post-Compensation (`filter_zdf.inc`):**
   - Root cause: Single-osc voice input peak into `Y_VOICE_MIX` is `~0.125`, so the earlier `1x..3x` drive stayed in the linear region of `fz_sat`.
   - Fix: Scaled progressive pre-drive to **`1x..10x`** (`in * (1 + 9 * drive)`) into `fz_sat`, with proportional post-saturation level compensation `*(1 - 0.78 * drive)` (`drv=0: 0.00% THD`, `drv=0.5: 4.47% THD`, `drv=1.0: 17.80% THD`, `+6.5 dB` max).
3. **Filter LFO `±63` Clipping & High-End Aliasing Fixed (`voice_ctrl.inc`):**
   - Strict 56-bit clamp `[$2C0000, $7B8000]` before `vc_exp_lut` + hard cap `f <= $5E0000` (`~17.6 kHz`) & `g_q21 <= $500000` eliminates LFO `±63` wrap/clipping.
   - Smooth high-frequency resonance taming above `~11 kHz` (`G > $400000` for 24 dB, `g_q21 > $280000` for 12 dB) eliminates 1×-rate Nyquist foldback aliasing during resonant sweeps.
4. **Spread Mode Address Fixed (`defs.inc`):**
   - Root cause: Stock **Synth Engine FX** lives in **Part 1 (`X:$04E2..$051D`)**, not Part 0 (`X:$04A6..$04E1`, which is Audio Input FX).
   - Fix: Remapped `X_PAN_RATE..X_PAN_BAL` to **`X:$051A..$051D`**. Verified continuous stereo panning (`Depth=0` center → `Depth=64` half → `Depth=127` hard L/R alternating on even/odd voices).
   - **LCD Label:** Ported V12's hardware-verified, display-only H8S LCD hook (`0x04B6A -> 0x10C02/10C44/10C79` in `scripts/build_and_pack.py`), verified via H8S instruction emulator to display **`'  0-Spread Mode-'`** iff Synth Mode + CC 12 (`PAN Mod Rate`) + `Rate == 0` + `SYNC Pan Rate == Off`.

### Verified Block CPU Benchmarks (`DSP56300Emu` × `1.36` est. silicon @ 48 kHz)
- `8v O1=SSAW5 + 12dB SVF Lin`: **`56.6%`** | `8v O1=SSAW5 + 24dB Lin`: **`72.1%`** | `8v O1=SSAW5 + 24dB NL Drive`: **`86.8%`**
- `8v O1+O2=SSAW5 + 12dB SVF`: **`76.0%`** | `8v O1+O2=SSAW5 + 24dB Lin`: **`91.5%`** (protected by Two-Tier CPU Guard)

---

## 3. Next Thread Starting Point -> Stage 4 (Synth Stereo FX + Audio I/O)
Once `dist/xstation_stage3_filt.syx` (`0x0384F54E2`) passes hardware verification, proceed into **Stage 4** using Part 1 Synth FX (`X:$04E2..$051D`) and the `515` available P-words (reclaiming `P:$0010..$00FF` IVT pocket as needed):
1. Pre-FX Drive + 3-Band EQ (mono-summed where appropriate, skip when bypassed).
2. Half-rate (`fs/2` = 24 kHz, `DO #$08`) 4-ch Householder FDN Reverb (+ Shimmer/Freeze) and optional half-rate 3-tap Stereo Chorus / 6-stage Phaser.
3. Tempo-synced Stereo Ping-Pong Tape Delay (external SRAM `X:$041400..$07FFFF` for delay lines only, all pointers/coeffs in internal Y-RAM).
4. Audio In 1/2 monitor mix + preamp latch (`Y:$0045..$0047`), ignoring Audio Input FX (`X:$04A6..$04E1`) completely.
