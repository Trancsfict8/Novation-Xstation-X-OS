# Session Handoff — Stage 2.5 Oscillator & Sync Fixes Complete (Ready for Hardware Test -> Stage 3)

**Date:** 2026-12-09  
**Branch:** `feat/cleanroom-engine`  
**Code Checkpoint Commit:** `bc40015` (`Fix Hard Sync polarity, Welch mipmaps, low-reg naive bypass, moving Virus Fat Saw, and SSAW5 label`)  
**Target Flash Artifact:** `dist/xstation_stage2_osc.syx` (Grand Checksum `0x0372021D4`, `dsp_sim.py` / `test_asm56367.py` / Ghidra / `DSP56300Emu` verified)

---

## 1. Current Baseline & Per-File P-Word Breakdown

- **Total P-RAM Footprint:** **`2,653 / 3,660` P-words (`72.5%`)** — **`1,007` P-words remaining** for Stage 3 (ZDF Filter + Two-Tier CPU Guard + Spread Mode) and Stage 4 (Stereo FX + Audio I/O).
  - **0** undecoded executable words in `build/ghidra_out/helloworld_verified.asm` (`DSP56300:LE:24:default`).
  - **2,560 words** of 0-wait internal X-RAM now free at `X:$2200..$2BFF` (after unifying Waves 8 & 9 on `X_MIP_CLEAN`).
  - **Reclaimable P-RAM Reserve:** ~120–150 P-words can be reclaimed cleanly before Stage 4 by deduplicating `vc_env1/2`, `LFO1/2` in `voice_ctrl.inc`, and the TX1/TX2 scaling loops in `audio_io.inc`.

| Module | P-Words | Responsibility |
|---|---:|---|
| IVT Padding (`P:$0000..$00FF`) | 252 | Reset + ESAI TLIE (`P:$003E`) vectors |
| `src/main.asm` | 18 | `main_block_loop` (continuous `hi08_poll`, `Y_BLOCK_READY`, `M_TCR1` scope/profiler) |
| `src/inc/hw_init.inc` | 209 | PLL, AAR0/1, ping-pong DMA0..4 (Half 0), ESAI, CODEC SPI, 1K Sine LUT |
| `src/inc/hi08.inc` | 49 | Boot handshake (main-loop `hi08_poll`), `Y_BOOT_READY`, polled HI08 bridge |
| `src/inc/audio_io.inc` | 249 | Minimal `audio_isr` (`~2.1%` est. sil), ping-pong swap, `audio_write_block`, LEDs |
| `src/inc/voice_ctrl.inc` | 575 | Block-rate (`fs/16`) `ctrl_update_block`, fixed Hard Sync polarity (`$03` ON / `$06` OFF), clamped `X_MIP_CLEAN` selector, envelope pickup, `vc_cpu_guard` |
| `src/inc/osc_engine.inc` | 1,023 | 17 `DO #$10` block kernels, Welch rising `X_MIP_CLEAN`, `< 187.5 Hz` naive-saw bypass (Waves 8 & 9), always-on moving Virus Fat Saw + parabolic warmth |
| `src/inc/voice_audio.inc` | 278 | `render_block_8_voices`, `va_gen_phases`, dual-move `va_mix_osc_block`, Hard Sync/Ring/TZFM/Noise |
| **Total** | **2,653** | **1,007 P-words remaining** |

### Verified Block CPU Benchmarks (`DSP56300Emu` × `1.36` est. silicon @ 48 kHz = `3,625` cyc/sample)
- `audio_isr`: `57.0` cyc/s (`2.1%`) | True Idle (0 voices): `135.9` cyc/s (`5.1%`)
- Case 1 (`8v O1=SSAW5`): `31.0%` @ C4 mip / **`27.6%`** @ C2 naive | Case 2 (`O1=SSAW5 + O2=SINE`): `41.5%`
- Case 3 (`O1+O2=SSAW5`): **`49.8%`** | Case 4 (`O1=SSAW5 + O2=VIRUS`): `52.5%`
- Case 5 (`O1+O2=VIRUS`): `55.2%` @ C4 mip / **`35.9%`** @ C2 naive | Case 6 (`O1+O2=VIRUS + O3=SAW`): `70.2%`
- Case 7 (All maxed: `Dual-SSAW5 + O3 + Sync + Ring + Noise + TZFM`): **`78.5%`**

---

## 2. Hardware Verification Checklist (`dist/xstation_stage2_osc.syx`, Checksum `0x0372021D4`)

Flash `dist/xstation_stage2_osc.syx` and verify on real X-Station silicon:

1. **LCD Label Check:**
   - Select Oscillator Waveform 8 and confirm the LCD displays **`SSAW5`** (not `SSAW7`).
2. **Detune Knob & Hard Sync Polarity (Pure Sine + VA Waves):**
   - Select **Wave 0 (Sine)** with **Sync OFF**, hold a note, and sweep the **Detune** knob full range (`-50c..+50c`): confirm smooth pitch detuning with **zero spike/kink** on the scope.
   - Toggle **Hard Sync ON** (`$03`) and sweep pitch/detune: confirm classic hard-sync timbre activates cleanly only when Sync is ON.
3. **PolyBLEP Saw, Square & Sine Scope Shapes:**
   - Check **Wave 0 (Sine)**, **Wave 2 (PolyBLEP Saw)**, and **Wave 3 (PolyBLEP Square)** at C2–C4 on the scope.
   - *(Note: `DSP56300Emu` verified zero HPF/differentiation inside the DSP binary—if Saw still shows exponential decay on the scope, inspect Wave 3 Square for flat-top droop to confirm whether the scope/audio-interface input path is AC-coupled.)*
4. **Supersaw5 (`SSAW5`) & Virus Fat Saw (`VIRUS SAW`) Low-Register Bite (C1/C2/C3/C4):**
   - Sweep C1 $\rightarrow$ C2 $\rightarrow$ C3 $\rightarrow$ C4 on both `SSAW5` and `VIRUS SAW` on the spectrogram: verify full high-frequency bite on **C1 & C2** (`< 187.5 Hz` naive-saw bypass, no 4 kHz/8 kHz brick-wall cutoff) and a smooth, seamless transition across F#3/G3 into the Welch-windowed `X_MIP_CLEAN` mipmap (unified rising polarity, zero level jump).
5. **Virus Fat Saw Always-On Slow Beat Movement & Clean Waveform:**
   - Hold a single note on **Wave 9 (`VIRUS SAW`)** with PW centered: verify **zero jagged Gibbs ripples** and an audible, alive **~0.32 Hz slow phasing/beat movement** (sweeping smoothly from ~0.15 Hz at PW min to ~0.48 Hz at PW max), plus confirm Osc 3 plays `VIRUS SAW` cleanly.

---

## 3. Next Thread Starting Point -> Stage 3

Once hardware test results for `dist/xstation_stage2_osc.syx` (`bc40015`) are reported in the next fresh thread, proceed directly into **Stage 3**:
1. **Block-Based ZDF Nonlinear Filter (`src/inc/filter_zdf.inc`):**
   - Insert as an in-place `DO #$10` pass on `Y_VOICE_MIX[16]` inside `render_block_8_voices` (right before `rb_voice_amp`), interpolating pre-warped cutoff `g` via `VS_FILT_CUR` (`+$31`) / `VS_FILT_STEP` (`+$32`) and using the 13 reserved filter state words (`+$33..+$3F`) in `X_VSTATE`.
   - Implement both **12 dB Cytomic TPT SVF** (LP/BP/HP) and **24 dB Roland/Prophet resonance-compensated 4-pole ZDF Ladder** (with Overdrive engaging Moog-style per-stage soft-clip warmth).
2. **Two-Tier CPU Guard (`voice_ctrl.inc`):**
   - Refine `vc_cpu_guard` into a smooth two-tier safeguard so even worst-case 8-voice filtered Dual-Supersaw chords never overrun `BLK_CPU95_THR`.
3. **Spread Mode (Per-Voice Stereo Panning):**
   - Route per-voice output into both `Y_MIX_BUF_L[16]` and `Y_MIX_BUF_R[16]` with stereo Spread Mode panning ready for Stage 4 Stereo FX.
4. **P-RAM Budget Watch:** Currently **`1,007` P-words remaining** (plus ~120–150 reclaimable P-words from `voice_ctrl.inc`/`audio_io.inc` deduplication and **2,560 free internal X-RAM words** at `X:$2200..$2BFF`).
