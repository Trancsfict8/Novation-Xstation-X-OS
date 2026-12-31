# Novation X-Station X-OS — Technical Architecture

## 1. System Overview

**Novation X-Station X-OS** is a clean-room Motorola/Freescale **DSP56367** synthesis and effects engine (Stage 2 `ROM 0x0E00C..0x10AF6` [`3,660`w] + Option A2 Stage 3 Boot Overlay [`+232`w across 4 Tier 1 Flash pockets] = **`3,892` 24-bit words**, `P:$0000..$0F33`) paired with surgical, bootloader-safe **H8S/2320** UI/graphics/FX/LFO 3/boot-loader hooks (`>= 0x04000`, tracked in [`docs/CAVES.md`](CAVES.md)) for the Novation X-Station (`XS3003 OS`).

```mermaid
flowchart LR
    H8S["H8S/2320 Host OS + Verified >=0x04000 UI/LFO3/Arp/FX Hooks\nKeys / Knobs / MIDI / Live CGRAM / Telemetry / MenuBtn 2,3,4"] -->|"HI08 Polled Bridge\nX:$0000..$051D\nY:$0077..$011E"| CTRL["ctrl_update_block (fs/32)\n12-Voice (8 H8S + 4 Ghost Release), Analog RC ADSRs, 32 LFOs + Global LFO 3 + 15-Dst Mod Matrix\nMixer Mods, Glide, Pan Spread + Pan LFO, ZDF Ctrl, Ghost-First CPU Guard"]
    CTRL --> VOICES["render_block_8_voices (DO #$20)\n12 Effective Voices (8 H8S + 4 Ghost Release) × 3 Modern Oscs (Character Morphs)\n+ Sync / Ring / TZFM / Noise"]
    VOICES --> FILT["filter_zdf_block (DO #$20)\n24 dB Ladder (c=0.50 Comp) / 12 dB SVF (LP/BP/HP/Notch)\n+ Wide-Open LP Bypass"]
    FILT --> BUS["Y_MIX_BUF_L/R[32]\n+12 dB Synth Bus Boost"]
    BUS --> DIST["fx_dist_block (96 kHz 2× OS)\n4-Mode (Tube / H-Clip / Rectif / SRR)\n2-Page Dist Menu + Phase-Aligned Mix + DC Block"]
    DIST --> PHAS["fx_phaser_block (DO #$20)\nGlobal Stereo 4-Stage All-Pass Phaser\n2-Page FX Block 2 Menu + Bipolar FB + 0..180° Spread + Center"]
    PHAS --> EQ["fx_eq_block (DO #$20)\n3-Band Stereo TPT EQ\n(200 Hz / 2.0 kHz / 5.6 kHz)"]
    EQ --> OUT["audio_write_block\n-3 dBFS Brickwall Limiter + Vol Ramps\n→ Ping-Pong ESAI TX0/1/2 + DAX"]
```

### Dual-CPU Hardware Split & Bootloader Invariant
- **Host MCU (Renesas H8S/2320):** Runs the factory OS (`XS3003 OS`) with **permanent byte-for-byte protection of the entire `0x00000..0x03FFF` bootloader sector** (enforced by `verify_bootloader_protection()` before & after `.syx` round-trip; full byte map in [`docs/bootloader_map.md`](bootloader_map.md)). Only `26` length-checked in-place ASCII overrides (`config/lcd_overrides.json`), single-source `VERSION` sync, and verified `>= 0x04000` H8S hooks placed inside 0-XREF dead/bypassed/deduped caves (`116 B` reserve remaining in [`docs/CAVES.md`](CAVES.md)) extend the UI/workflow and Stage 3 DSP boot loader:
  - **Live CGRAM Parameter Graphics (`0x02..0x04`):** All-17-wave 10×8 Osc Character glyphs (auto-generated for intense `Waves 12..16`) + Line 1 `"Osc 1/2/3 Character"`, 4 Distortion curves + `BYP`, live 10×8 Filter response (LP/BP/HP/**Notch V-dip**) + `OPEN`, live 15×8 Env 1/2 ADSR contour, live 15×8 3-Band EQ curve + signed Mid (`-64..+63`).
  - **2-Page Phaser, Distortion & EQ Menus + Synth FX Lock:** **FX Block 2 Stereo Phaser** (`Phaser Level:` → P1 `Phaser Rate:`/`Feedback:` → P2 `Stereo Sprd:`/`Sweep Center:`, physical Chorus/Phaser LED + Menu LED), Distortion P1 (`Dst Type:`/`Dist Mix:`) → P2 (`Compensation:`/`Output Level:`), EQ P1 → P2 (`Pan Spread:`/`Output Level:`), Synth Part 1 + Distortion boot-default, FX `1/2` & `1+2` lock, and 3-way directional FX Select (`2 Phaser ↔ 4 Distortion ↔ 5 EQ`; all non-Synth templates `!= 0x29` pass straight through to stock).
  - **Live Idle Telemetry (`12.5 Hz`) & 20×16 Pixel Boot Logo (`0x00..0x08`):** `0..8` Active Voice Stack Meter (`0x05`, Col 7), 1-cell vertical CPU bar meter (`0x06`, Col 6, polling DSP `Y_CPU_LOAD_LAST` @ `Y:$053C`, `#.#.#` top-10% cap; **`CGRAM 0x07` FREE**), 400 ms sticky Lightning Bolt (`0x08`, Col 8) on voice steal / DSP `vc_cpu_guard`, and boot-once `X-OS` pixel emblem (`0x088FC`).
  - **Filter Menu (`MenuBtn 2` P3/P4), Global LFO 3 (`MenuBtn 3` P14–P16), Arp Time Division (`MenuBtn 4` P7), Osc Semitone `±24` & 3-Slot Mod Matrix (`Select`/`Control`):** Filter `Analog/Digital` Model + `Tube/Hard/Digital` Overdrive Type (`patch[0xB2]` → `X:$0509`) + `12 dB Notch` (`Type 3`); 3-way LFO Select lighting the wired 3rd LFO LED (`0x17A4D` bit 2), `Waveform ▲` wrap-around / `Dest ▼` button split, Bank 2 Rate/Depth knobs, and `MenuBtn 3` virtual Pages 14–16 (`LFO 3 Unipolar`, `LFO 3 Init Phase`, **`LFO 3 Delay`** in `patch[0x59]` → `X:$0505`; `patch[0x59, 0xAD..0xAF, 0xB4, 0xB5 b0, 0xBC]`); **`MenuBtn 4` Page 7 `"Arp Time Div"`** exposing all 16 stock Arp Clock Divisions (`patch[0x55]`, live `0x15F1A` sync + `@0x1EF37` mirror); **Osc 1/2/3 Semitone `-24..+24`** (`CC 40/48/56` widened `[40, 88]` on pot `0x08AB8` & encoder `0x07F38`, `64 = 0` legacy center preserved); **3-Slot Mod Matrix** (`M1:*ENV2 > CUTOF` 5-char destination layout, 8 Sources × 15 Destinations incl. `FLTDC`/`FLTSU` and Cross-Mod `M2AMT`/`M3AMT`) via `Select`, `Bank/Page`, `Data/Value`, and live `Control` Quick-Depth (`patch[0x7C/8B, D0/47, 5F/60]` → `X:$050D..$0516`).
- **Audio DSP (DSP56367 @ 174 MHz, `PCTL = $0D001C`):** Runs 100% clean-room 24-bit fixed-point (Q23) assembly at **48 kHz** (`3,625` cycles/sample) or **44.1 kHz** (`3,945` cycles/sample), auto-detected from ESAI/Timer 1 (`M_TCR1`).
- **HI08 Bridge (`src/inc/hi08.inc`) & Mandatory H8S Readback (`docs/voice_ram_contract.md`):** Polled continuously in `main_block_loop`, twice per voice inside `render_block_8_voices` (entry + mid-voice `rb_voice_amp`), and pre-FX (`>= 24 kHz` drain floor at 32-sample block size); preserves the 3 stock per-voice Y-RAM handshake words (`Y:$007E`, `Y:$0085`, `Y:$0087`) for seamless H8S voice stealing, note-off, and legato glide.

---

## 2. Memory Map & Resource Budget

### P-RAM Layout (`3,653 / 3,892` Used Words — `93.9%` Used, `239`w Total Free [`221`w Stage 2 Tail + `13`w Stage 3 Tail + `3`w IVT1 + `2`w IVT2] — `v2.0.1`)
Stock Stage 1 (`0x0DFEE`, untouched) configures DSP56367 `OMR` (`MS=1, MSW[1:0]=10, CE=0`), mapping `4,096` contiguous 0-wait internal P-words at `P:$0000..$0FFF` (+ `1,024`w at `P:$2400..$27FF`) with zero X/Y-RAM collisions. In `v2.0.1`, the **`68 B` Option A2 Single-Header Split-Feed H8S Boot Loader** (`0x149B0 -> S3_Entry/S3_Setup/S3_Loop/S3_Tbl`) writes one HI08 header `(total_words, P:$0000)` and streams Stage 2 (`3,660`w @ `0x0E012`) plus up to **`+232`w** of Stage 3 payload across 4 reclaimed Tier 1 Flash pockets (`T1_P1_KStatMain` `162`w, `T1_P2_KStatDisp` `21`w, `T1_P3_KStatTbl` `31`w, `T1_P4_RamTest` `18`w) through stock TXDE loop `0x14A58` into `P:$0E4C..$0F33` (`0`w DSP overhead; all reachable via 1-word `jsr`/`jmp <label`). Because `M_IPRP = $000001` and only ESAI `TLIE` (`P:$003E`) is enabled, both IVT pockets (`P:$0002..$003D` and `P:$0040..$00FF`) are also populated with `0` undecoded Ghidra words and `0` `lra` instructions.

| Region / Module | P-Words | Address Range / Role |
|---|---:|---|
| `src/main.asm` (incl. IVT Pocket 1 & Stage 3 `main_block_loop`) | 74 | Reset (`$0000`), `awb_master_limiter` + `fz_sat` + `bio_clr_256` + `p_ss_ratios` (`$0002..$003A`, `3`w free), `audio_isr` vector (`$003E`), Stage 3 `main_block_loop` (`$0F1A..$0F26`) |
| `src/inc/fx_eq.inc` (IVT Pocket 2 `P:$0040..$00FF`) | 190 | 3-Band Stereo TPT EQ (w/ 0 dB bypass state clear), `synth_bus_boost`, relocated helpers (`vc_inv_lut`, `vc_div_q23`, `vc_mix_chk`, `vc_exp_lut`, `va_run_osc`, `va_mix_osc_block`, `ow_noise_pre`, `owf_fold_1`, `vgh_copy_x`/`vgh_copy_y`; `2`w free) |
| `src/inc/hw_init.inc` | 191 | PLL, AAR0/1, ping-pong DMA0..4 (inline DE bit), ESAI, CODEC SPI, boot Sine LUT, & inlined `21w` zero-page constant/pointer pool (`p_zp_pool`) |
| `src/inc/hi08.inc` | 45 | Boot handshake (`HF3`, `Y:$0FFF`, `Y:$002C`, `Y:$002B`), `hi08_poll` |
| `src/inc/audio_io.inc` | 179 | Minimal `audio_isr` (32-sample half toggle, ~1.5% est. silicon), ESAI TX0/1/2 + DAX, LEDs (`bclr x:<<M_PRRC`) |
| `src/inc/voice_ctrl.inc` | 1,396 | `fs/32` control across **12 voices (`8` H8S + `4` DSP Ghost Release)**, compacted `vc_ghost_handoff` (`best_r1`, `vgh_oldp_ptr`, `X_OLD_PITCH` shadow, Legato/Mono-Retrig/`78%` guards, zero-click reset), Analog RC ADSRs, 32 LFOs, Global LFO 3, 3-Slot Mod Matrix, Pan Spread + Pan LFO, Ghost-First (`>= 78%`) CPU Guard, ZDF ctrl |
| `src/inc/osc_engine.inc` | 796 | 17 `DO #$20` oscillator kernels, Osc Character morphs, intense `Waves 12..16` post-pass, All-Naive 7-saw `SSAW7` + folded $f_0$-tracking HPF (`-32 cyc/v`), `DO #$02` Fat Saw, 180°-boot-aligned Flat-Top mipmaps (12-voice boot init) |
| `src/inc/filter_zdf.inc` | 231 | 24 dB Roland/Prophet ZDF Ladder (`c=0.50` comp) + 12 dB Cytomic TPT SVF (LP/BP/HP/Notch), shared Q23-clamped `fz_fb_sat`, Analog/Digital Model, Tube/Hard/Wrap OD, Wide-Open LP Bypass |
| `src/inc/fx_dist.inc` | 244 | `fx_process_block` dispatcher + 4-Mode 2× OS (96 kHz) Stereo Distortion (`Tube`/`H-Clip`/`Rectif`/`SRR`), contiguous 4-aligned L/R rings, 3.0-smp phase-aligned `Dist Mix`, LFO 3 `Dist Drv` mod, DC Blocker |
| `src/inc/fx_phaser.inc` | 101 | **Global Stereo 4-Stage TPT All-Pass FX Phaser** (`Y_FX_PH_L/R` direct zero-copy), exponential stereo triangle LFO (`vc_exp_lut`), `0°..180°` Stereo Spread, `±2 oct` Sweep Center, `±0.85` bipolar feedback (Q23-clamped `fz_fb_sat`), loudness-compensated `+2.5 dB` 50/50 mix, 12-cyc True Bypass |
| `src/inc/voice_audio.inc` *(Stage 3 `P:$0E4C..$0F19`)* | 206 | **12-voice (`8` H8S + `4` Ghost Release)** `DO #$20` block render, mid-voice `hi08_poll`, MSB-aligned `VS_FLAGS`, fast `a2` Hard Sync, ZDF hook, stereo L/R amp ramp *(spans Pockets 1–3; `main_block_loop` spans Pockets 3–4)* |
| **Total Used (`P:$0000..$0F26`, span `3,879`w)** | **3,653** | **`221`w Stage 2 free (`P:$0D6F..$0E4B`) + `13`w Stage 3 free (`P:$0F27..$0F33`) + `5`w IVT1/2 = `239`w free (`3,892`w cap); `0` undecoded Ghidra words, `0` `lra`** |

### Internal X-RAM (`X:$0000..$2BFF` — Silicon Ceiling `X:$2BFF`)
- `X:$0008..$0020`: Zero-page constant/pointer pool (`X_P_ONE..X_P_MIPCLN`, 21 words initialized by `boot_init_zp_pool`) + 4 promoted single-word private audio scalars (`X_LIM_GAIN`, `X_FX_DIST_WAS`, `X_VOL_PH_STEP`, `X_PAN_LFO_PH`; 0 stock H8S hits).
- `X:$0025..$051D`: Stock H8S parameter mirror (8 voices at `X:$002E + v*$64`, incl. `VX_VEL = +$40` raw Note-On velocity; Part 1 Synth FX `X:$04E2..$051D` incl. **Global Stereo Phaser `X:$04F5..$04F9`**, `X_DIST_MIX = $04FE`, Global LFO 3 `X:$0500..$0508`, `X_FILT_CHAR = $0509`, `X_DIST_TYPE = $050C`, 3-Slot Mod Matrix `X_MM_ANY = $050D` + `X_MM_SLOTS = $050E..$0516`, `X_PAN_SPREAD = $0519`, and Pan Mod LFO `X:$051A..$051D`).
- `X:$1000..$13FF`: Boot-generated 1,024-word Sine LUT (`±0.5` Q23).
- `X:$1400..$1BFF`: Boot-generated 8-band × 256-sample 180°-phase-aligned Flat-Top Clean Saw mipmap (`X_MIP_CLEAN`, reset @ `idx = 128` matching naive signed phase `b1`), used by Virus Fat Saw.
- `X:$1C00..$1C7F`: 32-sample block scratch (`X_OSC_BUF`, `X_OSC2_BUF`, `X_SYNC_TM`, `X_PH_BUF`).
- `X:$2000..$22FF`: Per-voice hot audio state (**12 voices × `$40` = 768w** contiguous: `v = 0..7` H8S `$2000..$21FF`, **`v = 8..11` DSP Ghost Release `$2200..$22FF`**).
- `X:$2300..$2307`: Boot-initialized 3-Band TPT EQ constants (`$2300..$2304`), `X_LFO3_SH` (`$2305`), and permanently-zero `X_MM_ZERO` anchor (`$2306..$2307`).
- `X:$2310..$23CF`: Dedicated 7-Saw Supersaw phase + HPF state (`X_SS_PH_BASE`, **12 voices × `$10` = 192w** contiguous).
- `X:$23D0..$23E7`: **`X_OLD_PITCH`** (`8 × 3` = 24w) per-H8S-voice saved `O1/O2/O3_PITCH` shadow for click-free Ghost Release hand-off.
- `X:$2400..$258F`: **`X_GHOST_VX`** (`4 × $64` = 400w) Ghost Release parameter snapshots (isolated from Part 0 FX at `X:$04A6`).
- `X:$2590..$2BFF`: **1,648 words free** 0-wait internal X-RAM (`+ 896w` at `$1C80..$1FFF`).

### Internal Y-RAM (`Y:$0000..$1BFF`) & External SRAM (`X:$040000..$07FFFF`)
- `Y:$0000..$000F`: Zero-page 15-word Mod Matrix Destination Bus (`Y_MM_DST..Y_MM_M3AM`) + `Y_GLFO_VBASE` (`Y:$000F`, last active H8S voice `v < 8` `&VX_LFO1_WAVE` ptr for free-running `Common=ON` LFO 1/2).
- `Y:$0010..$003F`: Zero-page single-cycle scratch (`Y_TMP0..Y_TMP9`, 7-word `audio_isr` save area `Y:$0022..$0028`, DMA/DAX/LED counters, `Y_TMR_PREV` at `$002D`, **`Y_FX_PH_WAS` at `$002F`** [`$002E` untouched live H8S traffic], LFO 3 outputs `Y:$0034..$003A`, and promoted zero-page audio scalars `Y_VOL_MAIN_CUR/STEP`, `Y_VOL_PH_CUR`, `Y_PAN_VAL`, `Y_FX_DIST_CUR` at `Y:$003B..$003F`).
- `Y:$0062..$006E`: Smoothed physical pots & MIDI controllers (`$62..$68`) extended into zero-copy Mod Matrix Source Bus `Y_MM_SRCS` (`$66..$6E`).
- `Y:$0077..$0172`: Per-voice control state (**12 voices × `$15` = 252w** contiguous: `v = 0..7` H8S readback `Y:$0077..$011E`, **`v = 8..11` DSP Ghost Release `Y:$011F..$0172`**, strictly `< Y:$0177` with 0 H8S collisions).
- `Y:$0400..$04CB`: Precomputed Supersaw detuned phase increments (`12 × $10`, `$0400..$04BF`) & per-voice smoothed base cutoff (`Y_FILT_BASE_SM`, `12`w, `$04C0..$04CB`).
- `Y:$0530..$053C`: `Y_SS_RATIOS` (`$0530..$0536`), `Y_GLFO1_PH`/`Y_GLFO2_PH` (`$0538..$0539`), and `Y_CPU_LOAD_LAST` (`$053C`, 32-sample `M_TCR1` block ticks normalized via `lsr a` to 16-sample scale `$7140` = 100% @ 48 kHz).
- `Y:$0600..$09FF`: Free H8S boot-uploaded math tables — 512-word `2^x` exponential LUT (`Y:$0600`) and 512-word `0.25/x` reciprocal LUT (`Y:$0800`).
- `Y:$1000..$127F`: 32-sample ping-pong ESAI DMA buffers (`RX0/1`, `TX0/1/2` × 2 halves × 64 words).
- `Y:$1280..$12FF`: 32-sample stereo synth bus (`Y_MIX_BUF_L/R`), per-voice mix (`Y_VOICE_MIX`), and Virus FatSaw accumulator (`Y_SS_ACC`).
- `Y:$1300..$1330`: Contiguous 4-aligned FX Distortion L/R rings + SRR (`$1300..$131D`, cleared via `rep #$1e`), 3-Band TPT EQ state (`Y_FX_EQ_L/R` `$131E..$1325`), and **Global Stereo FX Phaser state (`Y_FX_PH_L/R` `$1326..$132F` + `Y_FX_PH_LFO` `$1330`; 2,255 words free** Y-RAM `Y:$1331..$1BFF`).
- `X:$040000..$0413FF` (External 256K SRAM): 5 morphing spectral wavetables (4 frames × 256 samples each), procedurally generated at boot.

### H8S/2320 ROM Caves & Custom SRAM Summary (Full Map in [`docs/CAVES.md`](CAVES.md))
- **Bootloader (`0x00000..0x03FFF`):** `0` unauthorized bytes modified (`PASS` before & after `.syx` round-trip).
- **Remaining Verified Cave Reserve:** **`116 B`** total (**`29 B` `< 0x10000`** untouched + **`87 B` `>= 0x10000`**).
- **Custom H8S SRAM:** `6 B` boot-zeroed internal RAM (`0xFFF408..0xFFF40D`: `telem_div`, `steal_hold`, `telem_cache`, `voice_cache`, `mm_slot`, `mm_field`; `~498 B` internal RAM free + `136 B` ext SRAM `0x17C06..0x17C8D`).

---

## 3. 32-Sample Ping-Pong DMA Block Engine & CPU Telemetry

Audio is processed in **32-sample ping-pong blocks (`0.67 ms` latency @ 48 kHz)**:

1. **Minimal `audio_isr` (`src/inc/audio_io.inc`):** Saves only 7 zero-page registers, feeds DAX S/PDIF from the active TX1 half, and on every 32nd frame measures exact 1-sample `M_TCR1` period (`dt >> 5`), toggles `Y_DMA_HALF`, reloads ESAI DMA0..4 (`$40`-word halves, `$80`-word channel stride), and raises `Y_BLOCK_READY = 1`.
2. **Block Control Rate (`ctrl_update_block`, `fs/32 = 1.5 kHz`):** Runs once per 32-sample block (halving per-voice control overhead from ~14.7% → ~12.5% of total 8-voice CPU). All envelopes (biases `$6F`/`$76`, floor `$1C`), LFO rates/delays, portamento, and pot/MIDI smoothers are rescaled 1:1 to `fs/32`, with 32-sample linear ramps (`>> 5`) for voice L/R amplitudes, filter cutoff `G`, and Main/Phones volumes.
3. **Ghost-First (`>= 78%`) & Two-Tier H8S Dynamic CPU Protection (`vc_cpu_guard`) & Idle Telemetry:** Measures exact wall-clock 32-sample `M_TCR1` ticks and applies `lsr a` before storing `Y_CPU_LOAD_LAST` (`Y:$053C`), preserving the exact 48 kHz telemetry scale (`$7140` = 100%) and H8S idle bar calibration:
   - **Ghost Release (`v = 8..11`, 0 B H8S):** On polyphonic voice steal (`VX_FLAGS` bit 7 + `ATK1 = 1` + `VY_ENV1_LVL >= $010000` + Mono-Retrig guard + `< 78%` spawn gate), hands off live voice state (`VX_*` patched from `X_OLD_PITCH[8×3]` / `Y_FILT_BASE_SM` / `VY_PORTA_CUR`, `X_VSTATE`, `X_SS_PH_BASE`, `Y_VSTATE` forced to `gate = 0`) into a free/quietest ghost slot and zero-resets voice `v` for clickless 12-voice release bloom.
   - **Ghost Shed (`>= 78%`, `$5800`):** Fast-fades (`-50%`/blk) the quietest active **ghost** slot (`v = 8..11`) FIRST without touching any H8S-owned voice (`0..7`).
   - **Tier 1 (`> 81%`, `$5C00`):** Only when no ghosts remain, fast-fades (`-50%`/blk) the quietest releasing H8S voice and triggers the H8S idle-screen **400 ms Lightning Bolt**.
   - **Tier 2 (`> 89%`, `$6500`):** Emergency fast-fade of the quietest held H8S voice so worst-case chords never crackle or overrun.

---

## 4. Oscillator Engine & Osc Character Morphs (`src/inc/osc_engine.inc`)

All 17 waveforms (`0..16`) execute as branchless `DO #$20` block kernels via an O(1) jump table, scaled to nominal `±0.5` Q23:

- **VA Core + Osc Character (`0..3`):**
  - `0` **Sine:** Linear-interpolated `X_SINE_LUT` with live **Wavefold** morph via `PW`/Character (`PW=0` bit-exact; `PW=63` `H3-H1 = +7.0 dB`).
  - `1` **Triangle:** PolyBLAMP **Phase-Tilt** Triangle morphing toward asymmetric saw-like slope (`PW=63` `H2-H1 = -12.6 dB`).
  - `2` **Saw:** PolyBLEP Clean Digisaw (5-cycle `1/inc` via `Y:$0800`) with **Parabolic Bend** morph (`H1` boost `+1.19 dB`, zero clipping).
  - `3` **PWM:** Dual-edge PolyBLEP Variable Pulse Width (`5%..95%`).
- **Colored Noise (`4..7`):** 24-bit Galois LFSR (`$E10000`) with White / HP / BP / HBP modes, expanded ~5.5-octave cutoff sweep, and front-panel Osc Mod Env Depth (`VX_Ox_P_ENV2`) cutoff modulation (`Waves 5..7`).
- **JP-8000 7-Saw Supersaw (`8`, `SSAW7`, Osc 1 & 2):** All-naive loop-inverted nested `DO #$07` over 4-cycle `DO #$20` raw-phase saws (`X_SS_PH_BASE = $2210..$228F`) + in-place $f_0$-tracking fundamental HPF — authentic JP-8000 architecture with zero crossover seam across the entire keyboard, restoring all 7 asymmetric detune ratios, concave detune curve (`0.20*u + 0.80*u^8`), fixed equal high-mix law, and non-uniform quadratic phase stagger (`+1.34 dB` stacked unison).
- **Virus TI-Style Fat Saw (`9`), West-Coast Wavefolder (`10`), Thru-Zero Linear FM (`11`), & 5 Intense Morphing Spectral Wavetables (`12..16`: `WT:SYNC`, `WT:GROWL`, `WT:METAL`, `WT:MONST`, `WT:ACID`):** 180°-boot-aligned Flat-Top (Top-20%) 8-band mipmaps (odd-`k` harmonic negation in `boot_gen_saw_8bands`, reset @ `idx = 128` matching raw signed `b1` across `$010000` with 0 runtime cycles and zero BPSK phase inversion under pitch modulation) + `< 187.5 Hz` naive bypass + harmonic post-pass, sub-sample Hard Sync (`Osc 2 → Osc 1`), Ring Mod (`Osc 1 × Osc 2`), `Osc 2 → Osc 3` TZFM, and stock-matched Start Phase reset.

---

## 5. Analog RC Envelopes, ZDF Filter, Global LFO 3 & 3-Slot Mod Matrix (`src/inc/voice_ctrl.inc`, `src/inc/filter_zdf.inc`)

- **Analog RC-Charge / Exponential Envelopes (Env 1 & Env 2):**
  - **Attack:** Authentic RC charging curve targeting an overshoot rail (`1.33 ms` click-free instant minimum, `227 ms` @ 12 o'clock, `8.06 s` max, full Amp Env Velocity via `VX_ENV1_PEAK`) with click-free retrigger/voice-steal pickup.
  - **Decay & Release:** Musical power-law exponential curves (`6.3 ms` min, `251 ms` @ 12 o'clock, `8.84 s` max) with anti-stall minimum step floor for clean Sustain-Up tracking, exact zero-reaching Release, and independent Mod Matrix exponential modulation (`AMPD` / `AMPR`, full `0..127` sweep clamped `[$140000, $670000]`).
- **ZDF Nonlinear Filter (`filter_zdf.inc`):**
  - **24 dB Roland/Prophet 4-Pole ZDF Ladder (LP/BP/HP)** & **12 dB Cytomic TPT SVF (LP/BP/HP/Notch):** Exact `(1 - G) * S` TPT feedback with Q21 headroom, **`c = 0.50` exact Analog resonance bass compensation** (`u = x_in - k*(y4 - 0.5*x_in)` restoring `+8.56 dB` low-end passband volume at high resonance in Analog mode), shared `fz_fb_sat` cubic feedback limiter, block-hoisted `inv_den` via `Y:$0800`, selectable **`Analog`/`Digital` Filter Model** & **`Tube`/`Hard`/`Digital` wrap Overdrive** (`X_FILT_CHAR` @ `X:$0509`, `MenuBtn 2` P3/P4), HF resonance taming up to **`~19.8 kHz`** with zero limit cycles, and **Wide-Open LP Bypass** (`OPEN`, `-29.2%` CPU).
- **LFO 1, LFO 2, Global LFO 3 (`X:$0500..$0508`), 3-Slot Mod Matrix (`X:$050D..$0516`) & Pan Spread (`X:$0519`):**
  - LFO 1 & 2 support all 32 shapes (Shape 5 = C1 smoothstep **`SMTH RAND`**, Shape 31 = `fs/32` **`NOISE`**), true free-running global `Common = ON` phases (`Y:$0538..$0539`) immune to idle-voice freeze & H8S `0x14512` staccato resets, instant Block-0 full output at `Delay = 0` (`>= $100000` @ 44.1k/48k) with stock Fade-In/Gate-Delay for `Delay >= 1`, and Mixer Level Mods.
  - **Global LFO 3** reuses `vc_lfo_step` in bypassed Part 1 Reverb X-RAM (`X:$0500..$0508`), driving 7 destinations (`Flt Cut`, `Flt Res`, `Flt Env`, `Dist Drv`, `Entropy`, `Amp Trem`, `LFO1+2FM`) plus **`Dest 7 = OFF`** (silences panel routing while keeping raw `Y_MM_LFO3` active for the Mod Matrix), with **Every-Note-On `LFO 3 Delay` (`0..127`, `patch[0x59]` → `X:$0505`)** scanned pre-LFO-3 for zero Block-0 spikes.
  - **3-Slot Modulation Matrix (`fs/32`):** 8 Sources (`LFO1`, `LFO2`, raw `LFO3`, `ENV1`, `ENV2`, `VELO`, `AFTT`, `MODW`) → **15 Destinations** (`OFF  `, `CUTOF`, `RESON`, `DRIVE`, `CHAR `, `PITCH`, `AMPRL`, `LFO1R`, `LFO2R`, `LFAMT`, `AMPDC`, **`FLTDC`**, **`FLTSU`**, **`M2AMT`**, **`M3AMT`**) via zero-page destination bus `Y:$0000..$000E` and `X_VSTATE+$26..$2C`, with `X_MM_ANY == 0` fast-skip, sequential Cross-Mod (`M1 → M2AM → M2 → M3AM → M3`), and full-range exponential scaling on `LFO1R`/`LFO2R`/`AMPRL`/`AMPDC`/`FLTDC`.
  - **Simultaneous Pan Spread & Stock Pan Mod LFO:** Dedicated `X_PAN_SPREAD` (`X:$0519`, EQ Page 2, Init `0`) spreads alternating voices L/R continuously while stock Pan Mod LFO (`X:$051A..$051D`) runs simultaneously on top of it.

---

## 6. Stereo FX & Output Pipeline — Synth Part 1 (`src/inc/fx_dist.inc`, `src/inc/fx_phaser.inc`, `src/inc/fx_eq.inc`, `src/main.asm`)

Runs in-place on `Y_MIX_BUF_L/R[32]` in **`+12 dB Boost → 4-Mode Distortion → Global Stereo 4-Stage Phaser → 3-Band EQ → -3 dBFS Brickwall Limiter`** order. All FX parameters read **Part 1 (`X:$04E2..$051D`)**; Audio Input 2 (Part 0) and Delay/Reverb/Compressor are bypassed (`no control` LCD labels) while FX Select cycles **`2 (Phaser) ↔ 4 (Distortion) ↔ 5 (EQ)`** in Synth Mode.

1. **Pre-FX `+12 dB` Synth Bus Boost (`synth_bus_boost` in `fx_eq.inc`):** Clean `×4` saturating makeup gain ahead of FX.
2. **4-Mode 2× Oversampled (96 kHz) Stereo Distortion + Parallel Dry/Wet Mix (`fx_dist.inc`):**
   - **2-Page Distortion Menu:** Page 1 controls **`Dst Type:`** (`X:$050C`: `Tube` / `H-Clip` / `Rectif` / `SRR`) and **`Dist Mix    :`** (`X:$04FE`, exact 3.0-sample phase-aligned Dry/Wet blend); Page 2 controls **`Compensation:`** (`X:$04ED`) and **`Output Level:`** (`X:$04F1`, `-24..+12 dB`). Also accepts `Distort Level` (`X:$04EB`), Mod Wheel (`X:$04EC`), and LFO 3 `Dist Drv` modulation.
   - **True Bypass:** `47 cyc/blk` bit-exact dry when `(Dist Level == 0 || Dist Mix == 0)` & `Output Level == 0 dB` (shows **`BYP`** on LCD).
3. **Global Stereo 4-Stage TPT All-Pass FX Phaser (`fx_phaser.inc`, FX Block 2 — Chorus/Phaser LED):**
   - **2-Page Phaser Menu (native `0x118C8` Flash Save/Recall via `FX+0x14/16/17/18/19`, Init Level = `0`):** FX Level knob controls **`Phaser Level:`** (`X:$04F6`, `0 = 12-cyc True Bypass`, loudness-compensated `y = (1 - (1/3)*mix)*x + ((2/3)*mix)*ap4` giving exact equal `2/3` dry+wet infinite-null notches `<= -40 dB` with `+2.5 dB` passband presence @ `127`); Page 1 Quick-Edit controls **`Phaser Rate :`** (`X:$04F5`, exponential `~0.02..15 Hz` via H8S `lfo_calc_rate >> 2`) and **`Feedback:`** (`X:$04F8`, signed `-64..+63` → `±0.85` bipolar feedback clamped by shared Q23-clamped `fz_fb_sat`); Page 2 Menu (Menu LED ON) controls **`Stereo Sprd :`** (`X:$04F7`, `0..127` → `0°..180°` L/R LFO offset, Init `64 = 90°`) and **`Sweep Center:`** (`X:$04F9`, `0..127` → `±2.0 oct` shift around `120 Hz..4.0 kHz`, capped `<= $740000`).
4. **Stock-Layout 3-Band Stereo TPT EQ (`fx_eq.inc`, `P:$0040..$00FF`):**
   - **2-Page EQ Menu:** Page 1 controls Bass (`X:$04F2`, 200 Hz Low Shelf), Treble (`X:$04F3`, 5.6 kHz High Shelf), and signed Mid (`X:$04F4`, 2.0 kHz `Q=1.0` Bell, `-64..+63`) with live 15×8 EQ curve and True Bypass at `0 dB`; Page 2 controls **`Pan Spread  :`** (`X:$0519`) and **`Output Level:`** mirror.
5. **Stereo-Linked `-3 dBFS` Brickwall Safety Limiter (`awb_master_limiter`, `P:$0002..$003D`):** Instant-attack / smooth-release peak limiter (`X_LIM_GAIN` at `X:$001D`, ceiling `$5A8279`) ahead of ESAI TX0/1/2 + DAX.
