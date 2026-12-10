# Session Handoff — Stage 2.5 Flat-Top Mipmap, Seam Fix & JP-8000 Mix Law Complete (Ready for Hardware Test -> Stage 3)

**Date:** 2026-12-10  
**Branch:** `feat/cleanroom-engine`  
**Code Checkpoint Commit:** `d0e5e03` (`Eliminate 188 Hz mipmap seam with flat-top taper, tightened bands, and JP-8000 mix law`)  
**Target Flash Artifact:** `dist/xstation_stage2_osc.syx` (Grand Checksum `0x03724DBC9`, `dsp_sim.py` / `test_asm56367.py` / Ghidra / `DSP56300Emu` verified)

---

## 1. Current Baseline & Per-File P-Word Breakdown

- **Total P-RAM Footprint:** **`2,683 / 3,660` P-words (`73.3%`)** — **`977` P-words remaining** for Stage 3 (ZDF Filter + Two-Tier CPU Guard + Spread Mode) and Stage 4 (Stereo FX + Audio I/O).
  - **0** undecoded executable words in `build/ghidra_out/helloworld_verified.asm` (`DSP56300:LE:24:default`).
  - **2,560 words** of 0-wait internal X-RAM free at `X:$2200..$2BFF` (Waves 8 & 9 share `X_MIP_CLEAN`).
  - **Reclaimable P-RAM Reserve:** ~120–150 P-words can be reclaimed cleanly before Stage 4 by deduplicating `vc_env1/2`, `LFO1/2` in `voice_ctrl.inc`, and the TX1/TX2 scaling loops in `audio_io.inc`.

| Module | P-Words | Responsibility |
|---|---:|---|
| IVT Padding (`P:$0000..$00FF`) | 252 | Reset + ESAI TLIE (`P:$003E`) vectors |
| `src/main.asm` | 18 | `main_block_loop` (continuous `hi08_poll`, `Y_BLOCK_READY`, `M_TCR1` scope/profiler) |
| `src/inc/hw_init.inc` | 209 | PLL, AAR0/1, ping-pong DMA0..4 (Half 0), ESAI, CODEC SPI, 1K Sine LUT |
| `src/inc/hi08.inc` | 49 | Boot handshake (main-loop `hi08_poll`), `Y_BOOT_READY`, polled HI08 bridge |
| `src/inc/audio_io.inc` | 249 | Minimal `audio_isr` (`~2.1%` est. sil), ping-pong swap, `audio_write_block`, LEDs |
| `src/inc/voice_ctrl.inc` | 583 | Block-rate (`fs/16`) `ctrl_update_block`, fixed Hard Sync polarity (`$03` ON / `$06` OFF), tightened mipmap selector `clamp(clb(1.5*inc)+6, 0, 7)`, envelope pickup, `vc_cpu_guard` |
| `src/inc/osc_engine.inc` | 1,045 | 17 `DO #$10` block kernels, Flat-Top (Top-20%) rising `X_MIP_CLEAN`, `< 187.5 Hz` naive-saw bypass (Waves 8 & 9), JP-8000 mix law (`osc_w8_supersaw`), always-on moving Virus Fat Saw |
| `src/inc/voice_audio.inc` | 278 | `render_block_8_voices`, `va_gen_phases`, dual-move `va_mix_osc_block`, Hard Sync/Ring/TZFM/Noise |
| **Total** | **2,683** | **977 P-words remaining** |

### Verified Spectral Continuity & JP-8000 Mix Law (`DSP56300Emu` on Assembled Binary)
- **Flat-Top (Top-20%) `X_MIP_CLEAN`:** Harmonics `k <= 0.80 * nh` are exact `1.000` flat (`1/k`, `H1 = 1/π = 0.3183`); top 20% roll off smoothly to `0` (`peak <= 0.5825`, zero DC, zero Gibbs overshoot).
- **Crossover Spectral Continuity (`SSAW5`, 4,096-pt FFT):**
  - `F3 (174.6 Hz, NAIVE)` $\rightarrow$ `G3 (196.0 Hz, Band 0)`: `6–18 kHz` **`-28.53 -> -28.62 dB` (`-0.09 dB`)**, `6–20 kHz` **`-28.24 -> -28.38 dB` (`-0.14 dB`)**
  - `B3 (246.9 Hz, Band 0)` $\rightarrow$ `C4 (261.6 Hz, Band 1)`: `6–18 kHz` **`-27.75 -> -27.92 dB` (`-0.17 dB`)**
  - `B4 (493.9 Hz, Band 1)` $\rightarrow$ `C5 (523.3 Hz, Band 2)`: `6–18 kHz` **`-24.93 -> -24.92 dB` (`+0.01 dB`)**
  - `VIRUS SAW` `F3 (NAIVE)` $\rightarrow$ `G3 (Band 0)`: `6–18 kHz` **`-1.08 dB`**, RMS `0.2034 -> 0.2022`.
- **JP-8000 Mix Law (`osc_w8_supersaw`, hoisted once per 16-sample block):**
  - `PW min (-0.9)`: `center = 0.702`, `side = 0.084` (`4*side = 0.338`) | `PW ctr (0.0)`: `center = 0.525`, `side = 0.175` (`4*side = 0.700`) | `PW max (+0.9)`: `center = 0.348`, `side = 0.266` (`4*side = 1.062`), identically scaled (`>> 1`) on naive path.

### Verified Block CPU Benchmarks (`DSP56300Emu` × `1.36` est. silicon @ 48 kHz = `3,625` cyc/sample)
- `audio_isr`: `57.0` cyc/s (`2.1%`) | True Idle (0 voices): `135.9` cyc/s (`5.1%`)
- Case 1 (`8v O1=SSAW5`): `31.3%` @ C4 mip / **`28.1%`** @ C2 naive | Case 2 (`O1=SSAW5 + O2=SINE`): `42.1%`
- Case 3 (`O1+O2=SSAW5`): **`50.6%`** | Case 4 (`O1=SSAW5 + O2=VIRUS`): `53.1%`
- Case 5 (`O1+O2=VIRUS`): `55.5%` @ C4 mip / **`36.2%`** @ C2 naive | Case 6 (`O1+O2=VIRUS + O3=SAW`): `70.7%`
- Case 7 (All maxed: `Dual-SSAW5 + O3 + Sync + Ring + Noise + TZFM`): **`79.4%`**

---

## 2. Hardware Verification Checklist (`dist/xstation_stage2_osc.syx`, Checksum `0x03724DBC9`)

Flash `dist/xstation_stage2_osc.syx` and verify on real X-Station silicon:

1. **~188 Hz Crossover Seam (`F3` $\leftrightarrow$ `F#3` $\leftrightarrow$ `G3` $\leftrightarrow$ `C4`):**
   - Play chromatic steps across **F3 (174.6 Hz) $\rightarrow$ F#3 (185.0 Hz) $\rightarrow$ G3 (196.0 Hz) $\rightarrow$ B3 (246.9 Hz) $\rightarrow$ C4 (261.6 Hz)** on both **`SSAW5`** and **`VIRUS SAW`**.
   - Confirm the ~188 Hz naive-to-mipmap transition is **completely seamless** (no brightness drop, no level jump, flat 6–20 kHz continuity on the spectrogram) and C1–F#3 retain full low-register punch.
2. **Upper-Register JP-8000 Shimmer & Mix Law Sweep (`SSAW5`):**
   - Hold chords across **C4–C6** on **`SSAW5`** and sweep **PW / Shape (Detune/Mix)** from min to max.
   - Confirm bright, airy 6–20 kHz JP-8000 upper-register shimmer (no dull roll-off), with the center saw smoothly receding as the 4 detuned side saws swell evenly with constant perceived loudness.
3. **Detune Knob & Hard Sync Polarity (`Wave 0 Sine` + VA Waves):**
   - Verify **Sync OFF** + **Detune** knob full sweep produces pure pitch detuning on Sine with zero waveform spikes, and **Sync ON** cleanly engages Hard Sync.
4. **Virus Fat Saw Movement & Clean Waveform (`VIRUS SAW`):**
   - Confirm zero Gibbs ripples, smooth ~0.15–0.48 Hz always-on slow beat movement across PW, and clean playback on Osc 3.
5. **LCD Label & Polyphony Sanity Check:**
   - Confirm Wave 8 displays **`SSAW5`** and 8-voice long-release Supersaw chords remain click-free and stable.

---

## 3. Next Thread Starting Point -> Stage 3

Once hardware test results for `dist/xstation_stage2_osc.syx` (`d0e5e03`) are confirmed in the next fresh thread, proceed directly into **Stage 3**:
1. **Block-Based ZDF Nonlinear Filter (`src/inc/filter_zdf.inc`):**
   - Insert as an in-place `DO #$10` pass on `Y_VOICE_MIX[16]` inside `render_block_8_voices` (right before `rb_voice_amp`), interpolating pre-warped cutoff `g` via `VS_FILT_CUR` (`+$31`) / `VS_FILT_STEP` (`+$32`) and using the 13 reserved filter state words (`+$33..+$3F`) in `X_VSTATE`.
   - Implement both **12 dB Cytomic TPT SVF** (LP/BP/HP) and **24 dB Roland/Prophet resonance-compensated 4-pole ZDF Ladder** (with Overdrive engaging Moog-style per-stage soft-clip warmth).
2. **Two-Tier CPU Guard (`voice_ctrl.inc`):**
   - Refine `vc_cpu_guard` into a smooth two-tier safeguard so even worst-case 8-voice filtered Dual-Supersaw chords never overrun `BLK_CPU95_THR`.
3. **Spread Mode (Per-Voice Stereo Panning):**
   - Route per-voice output into both `Y_MIX_BUF_L[16]` and `Y_MIX_BUF_R[16]` with stereo Spread Mode panning ready for Stage 4 Stereo FX.
4. **P-RAM Budget Watch:** Currently **`977` P-words remaining** (plus ~120–150 reclaimable P-words from `voice_ctrl.inc`/`audio_io.inc` deduplication and **2,560 free internal X-RAM words** at `X:$2200..$2BFF`).
