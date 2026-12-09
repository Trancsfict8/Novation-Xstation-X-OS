# Session Handoff — Stage 2.5 Block Refactor Complete (Ready for Hardware Test -> Stage 3)

**Date:** 2026-12-08  
**Branch:** `feat/cleanroom-engine`  
**Stage 2.5 Checkpoint Commit:** `20ece01` (`Stage 2.5 checkpoint: 16-sample ping-pong DMA block oscillator engine`)  
**Target Flash Artifact:** `dist/xstation_stage2_osc.syx` (Grand Checksum `0x0370DAFF6`, Ghidra & `DSP56300Emu` verified)

---

## 1. Current Baseline & Per-File P-Word Breakdown

- **Total P-RAM Footprint:** **`2,625 / 3,660` P-words (`71.7%`)** — **`1,035` P-words remaining** for Stage 3 (ZDF Filter) and Stage 4 (Stereo FX + Audio I/O).
  - **0** undecoded executable words in `build/ghidra_out/helloworld_verified.asm` (`DSP56300:LE:24:default`).
  - **Reclaimable P-RAM Reserve:** ~120–150 P-words can be reclaimed cleanly before Stage 4 by deduplicating `vc_env1/2`, `LFO1/2` in `voice_ctrl.inc`, and the TX1/TX2 scaling loops in `audio_io.inc`.

| Module | P-Words | Responsibility |
|---|---:|---|
| IVT Padding (`P:$0000..$00FF`) | 252 | Reset + ESAI TLIE (`P:$003E`) vectors |
| `src/main.asm` | 18 | `main_block_loop` (continuous `hi08_poll`, `Y_BLOCK_READY`, `M_TCR1` scope/profiler) |
| `src/inc/hw_init.inc` | 209 | PLL, AAR0/1, ping-pong DMA0..4 (Half 0), ESAI, CODEC SPI, 1K Sine LUT |
| `src/inc/hi08.inc` | 49 | Boot handshake (main-loop `hi08_poll`), `Y_BOOT_READY`, polled HI08 bridge |
| `src/inc/audio_io.inc` | 249 | Minimal `audio_isr` (`~1.57%` emu / `~2.1%` est. sil), ping-pong swap, `audio_write_block`, LEDs |
| `src/inc/voice_ctrl.inc` | 581 | Block-rate (`fs/16`) `ctrl_update_block`, pot ramps, idle early-exit, envelope pickup, `vc_cpu_guard` |
| `src/inc/osc_engine.inc` | 989 | 17 `DO #$10` block waveform kernels, inverted 5-saw Supersaw, boot mipmap/WT generators |
| `src/inc/voice_audio.inc` | 278 | `render_block_8_voices`, `va_gen_phases`, dual-move `va_mix_osc_block`, Hard Sync/Ring/TZFM/Noise |
| **Total** | **2,625** | **1,035 P-words remaining** |

### Key Verified Metrics (`×1.36` Real-Silicon Calibration @ 48 kHz = `3,625` cyc/sample)
- `audio_isr`: `57.0` cyc/s (`2.1%` est. silicon) | True Idle (0 voices): `135.8` cyc/s (`5.1%`)
- Case 1 (`8v O1=SSAW5`): `30.9%` | Case 2 (`O1=SSAW5 + O2=SINE`): `41.6%` | **Case 3 (`O1+O2=SSAW5`): `49.8%`**
- Case 4 (`O1=SSAW5 + O2=VIRUS`): `48.4%` | Case 5 (`O1+O2=VIRUS`): `47.0%` | **Case 6 (`O1+O2=VIRUS + O3=SAW`): `62.1%`**
- Case 7 (All maxed: `Dual-SSAW5 + O3 + Sync + Ring + Noise + TZFM`): **`79.3%`**

---

## 2. Pending Hardware Test Checklist (`dist/xstation_stage2_osc.syx`)

Flash `dist/xstation_stage2_osc.syx` and verify on real X-Station silicon before starting Stage 3:

1. **Boot & Idle:**
   - Clean, fast boot (main-loop `hi08_poll` accelerates LUT upload); silent audio and all 4 front-panel LEDs dark at idle; all 9 LCD overrides (`SSAW7`, `VIRUS SAW`, `WAVEFOLD`, `THRU-Z FM`, `WT:*`) display cleanly; knobs & MIDI responsive.
2. **Cases (1)–(7) `M_TCR1` Block CPU LED Check (`PRRC` bits 0, 1, 2, 5):**
   - `In1 Sig` (bit 0) = synth audio active | `In1 Clip` (bit 1) = `> 80%` block CPU | `In2 Sig` (bit 2) = `> 95%` / overrun | `In2 Clip` (bit 5) = bus hot.
   - Verify **Cases (1)–(6)** keep **both `In1 Clip` and `In2 Sig` LEDs dark** across full 8-note chords (and check Case 7 all-maxed load).
3. **Staccato & Long-Release Supersaw Chords:**
   - Play rapid staccato notes and sustained 8-note chords on **Case 3 (`O1+O2=SSAW5`)** and **Case 4 (`O1=SSAW5, O2=VIRUS`)** with long release — verify **zero pitch warbling, zero broadband noise, and zero 3 kHz spectral bands**.
4. **Click-Free Voice Stealing & Envelope Pickup:**
   - Play > 8 overlapping notes with slow/medium attack and long release — verify smooth envelope pickup with **no clicks or snaps to zero** on stolen slots, and confirm H8S voice stealing/portamento (`Y:$7E/$85/$87`) behaves cleanly.
5. **Optional `vc_cpu_guard` Verification:**
   - Under extreme all-maxed load (Case 7, if `> 88%` is ever crossed on silicon), confirm releasing voices fade out smoothly without audible glitches or hard cuts.
6. **Full Stage 2 Sanity:**
   - Sweep all 17 waveforms (`0..16`), PW/Shape modulation, Hard Sync (`Osc 2 -> 1`), Ring Mod, Osc 2→3 TZFM, Dedicated Noise, and Main/Phones Volume pots (zipper-free 16-sample ramps).

---

## 3. Next Session Starting Point

1. **First:** Review the hardware test results from the checklist above (confirming real-silicon CPU LED headroom and zero audio artifacts across Cases 1–7).
2. **Next:** Begin **Stage 3: Block-Based ZDF Nonlinear Filter (`src/inc/filter_zdf.inc`)**:
   - Insert as an in-place **`DO #$10` block pass on `Y_VOICE_MIX[16]`** inside `render_block_8_voices` (right before `rb_voice_amp`), interpolating pre-warped cutoff `g` via **`VS_FILT_CUR` (`+$31`) / `VS_FILT_STEP` (`+$32`)**.
   - **Watch the `1,035`-word P-RAM budget tightly:** keep Stage 3 ZDF (12 dB Cytomic SVF + 24 dB nonlinear Ladder) compact (~350–420 words), keeping the ~120–150 word deduplication reserve in mind for Stage 4 Stereo FX.
