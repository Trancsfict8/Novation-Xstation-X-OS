# Session Handoff — Novation X-Station X-OS v1.0 Baseline (Stage 4 Complete)

**Date:** 2026-12-12  
**Branch:** `feat/cleanroom-engine` (public split branch: `x-os-public` → `x-os/main`)  
**Previous Verified Stage 3 Commit:** `4364cd5`  
**Current Flash Artifact:** `dist/xstation_stage4_fx.syx` (Grand Checksum **`0x038DD841A`**, `test_asm56367.py` / `dsp_sim.py` / `DSP56300Emu` / Ghidra `DSP56300:LE:24:default` verified)

---

## 1. v1.0 Memory & P-Word Breakdown

- **Total P-RAM Footprint:** **`3,649 / 3,660` P-words (`99.7%`)** — **`11`w tail + `28`w in `P:$00E4..$00FF` + `46`w in `P:$0010..$003D` = `85` P-words still free**.
  - **0** undecoded executable words in `build/ghidra_out/helloworld_verified.asm` (`DSP56300:LE:24:default`).
  - **Internal X-RAM:** `2,560` words free (`X:$2200..$2BFF`; hard silicon ceiling `X:$2BFF`).
  - **Internal Y-RAM:** `2,648` words free (`Y:$11A8..$1BFF`; Stage 4 FX uses only 40 words `Y:$1180..$11A7`).
  - **External SRAM:** `X:$040000..$0413FF` used by 5 morphing spectral wavetables; `257,024` words free (`X:$041400..$07FFFF`).
  - **Zero H8S executable code patches** (stock H8S Part 1 writers + display-only V12 Spread Mode LCD hook & ASCII wave labels).

| Module | P-Words | Responsibility |
|---|---:|---|
| IVT Gaps (`P:$0004..$003D`, `P:$00E4..$00FF`) | 88 | Reset + ESAI TLIE (`P:$003E`) + `74`w still free |
| `src/inc/fx_eq.inc` (`P:$0040..$00E3`) | 164 | Stock-layout 3-band Stereo TPT EQ (`200 Hz` Low Shelf, `2.0 kHz` Mid Bell, `5.6 kHz` High Shelf, dirty-checked, True Bypass) |
| `src/main.asm` | 19 | `main_block_loop` (`hi08_poll`, `Y_BLOCK_READY`, `fx_process_block`, `M_TCR1` profiler) |
| `src/inc/hw_init.inc` | 209 | PLL, AAR0/1, ping-pong DMA0..4, ESAI, CODEC SPI, 1K Sine LUT |
| `src/inc/hi08.inc` | 49 | Boot handshake, `Y_BOOT_READY`, polled HI08 bridge |
| `src/inc/audio_io.inc` | 243 | Minimal `audio_isr` (~2.1% est. sil), stereo soft-clip TX0/1/2, LEDs |
| `src/inc/voice_ctrl.inc` | 1,095 | `fs/16` control, ADSRs, 32 Factory LFOs, Osc Start Phase, Two-Tier CPU Guard (78%/87%), Part 1 Spread/Pan Mod, ZDF filter control |
| `src/inc/osc_engine.inc` | 1,045 | 17 `DO #$10` block oscillator kernels + Flat-Top mipmaps + JP-8000 mix law |
| `src/inc/filter_zdf.inc` | 221 | 24 dB Roland/Prophet 4-Pole ZDF Ladder + 12 dB Cytomic TPT SVF |
| `src/inc/voice_audio.inc` | 290 | 8-voice `DO #$10` render, ZDF filter hook, stereo L/R amp ramp mix |
| `src/inc/fx_dist.inc` | 226 | 2× Oversampled (96 kHz) Stereo Distortion (`+4096× / -2048×` extreme triode/diode soft-clip, squared 36 dB `X_DIST_COMP`, `-24..+12 dB` `X_DIST_OUTLVL`, 15 Hz DC blocker, True Bypass) |
| **Total** | **3,649** | **`11`w tail + `74`w IVT pockets = `85`w remaining** |

---

## 2. Verified CPU Benchmarks (`DSP56300Emu` × `1.36` Est. Silicon @ 48 kHz = `3,625` cyc/sample)

### Synth Core (Stage 3 Hardware-Verified)
- `audio_isr` overhead: **`2.1%`** | True Idle (0 voices): **`5.1%`**
- `8v O1=SSAW5 + 12 dB SVF Lin`: **`55.7%`** | `8v O1=SSAW5 + 24 dB NL Drive`: **`73.7%`**
- `8v O1+O2=SSAW5 + 24 dB NL Drv`: **`93.1%`** (bounded cleanly by Two-Tier CPU Guard @ 78% / 87%)

### Stage 4 Stereo FX (`Distortion → EQ` on `Y_MIX_BUF_L/R[16]`)
- **True Bypass (`Dist=0, OutLvl=0 dB, EQ=0`):** `3.5` emu cyc/s (**`0.13%`** est. silicon) — bit-exact untouched
- **Bypassed + Output Level Trim (`Dist=0, OutLvl!=0 dB`):** `11.9` emu cyc/s (**`0.45%`** est. silicon)
- **2× OS Stereo Distortion Active (`1×..4,096×`, 96 kHz):** `207.6` emu cyc/s (**`7.79%`** est. silicon)
- **3-Band Stereo TPT EQ Active:** `128.2` emu cyc/s (**`4.81%`** est. silicon)
- **Distortion + EQ Both Active:** **`~12.6%`** est. silicon (`8v SSAW5 + 12 dB SVF + Dist + EQ` ≈ **`68.3%`**; `8v SSAW5 + 24 dB NL + Dist + EQ` ≈ **`86.3%`**)

---

## 3. Open Areas & Ideas for Future Edits (Post-v1.0)

1. **Distortion Character Tuning (if desired after further hardware testing):**
   - Current `+4096× / -2048×` asymmetric soft-clipper (`fx_dist.inc`) has `11`w tail + `74`w IVT pockets free; if a second wavefolding/fuzz character or pre-EQ tilt is ever wanted, ~120–150 P-words can also be reclaimed by deduplicating `voice_ctrl.inc` Env/LFO loops and `audio_io.inc` TX scaling.
2. **Audio In 1/2 Hardware Monitor & Preamp Latch:**
   - Audio Input FX (Part 0 `X:$04A6..$04E1`) remains intentionally excluded, but dry Audio In 1/2 monitor mix + preamp relay/PGA latch (`Y:$0045..$0047` → `X:$020000` + `HDR`) could be wired into `audio_io.inc` if external audio passthrough is needed later.
3. **P-RAM Pocket Hygiene:**
   - Remember that `fx_eq.inc` lives in `P:$0040..$00E3` (`28` words free before `P:$0100`) and `fx_dist.inc` sits at the end of `P:$0100..$0E4B` (`11` words free before `P:$0E4C`). Always watch `build_and_pack.py` P-budget output when editing either file.
