# Changelog

All hardware-verified releases of **Novation X-Station X-OS** are documented in this file.  
Per [`docs/RULES.md`](docs/RULES.md), `CHANGELOG.md` is updated **only on hardware-verified `main` merges** (never for intermediate `dev` test builds).

---

## [2.0.1] — 2026-12-31 (Hardware-Verified)

Architecture milestone breaking past the stock `3,660`-word Stage 2 P-RAM ceiling via the **Stage 3 DSP56367 Boot Overlay (Option A2 Single-Header Split-Feed, `+232`w → `3,892` P-word ceiling)**.  
**Build footprint:** `3,653 / 3,892` P-words (`93.9%`, **`239`w total free**: `221`w Stage 2 tail `P:$0D6F..$0E4B` + `13`w Stage 3 tail `P:$0F27..$0F33` + `3`w IVT1 + `2`w IVT2; span `3,879`w `P:$0000..$0F26`; `0` undecoded Ghidra DSP/H8S words, `0` `lra` instructions), **26** safe in-place LCD overrides, **`116 B`** remaining H8S cave reserve (`29 B < 0x10000` + `87 B >= 0x10000`, [`docs/CAVES.md`](docs/CAVES.md)), `CGRAM 0x07` free, permanent Bootloader Guardrail (`0x00000..0x03FFF`) **PASS**, SysEx flash tag `RCVE 2.0.01` (`00 10 01 00 00`), Global screen `XStation XOS` / `2.0.1`, Grand Checksum `0x0394B33B9`.

### Added
- **Stage 3 DSP56367 Boot Overlay — Option A2 Single-Header Split-Feed (`+232`w → `3,892` P-Word Ceiling, `scripts/asm56367.py`, `scripts/build_and_pack.py`, `patcher/xos_patcher.py`, `src/main.asm`):**
  - Expanded 0-wait internal DSP56367 P-RAM capacity from `3,660 → 3,892` words (`P:$0000..$0F33`, **`239`w** total free headroom) using a compact **`68 B`** (`>= 0x10000`) H8S single-header split-feed boot loader (`0x149B0` → `S3_Entry` @ `0x132A6` / `S3_Setup` @ `0x1307E` / `S3_Loop` @ `0x15892` / `S3_Tbl` @ `0x12726`) with **`0`w DSP overhead**.
  - Reclaimed 4 verified Tier 1 H8S Flash pockets (`698 B` = `+232`w): legacy A-Station (`0x40`) / K-Station (`0x41`) SysEx Importer (`0x15C5C..0x15E41`, `486 B` = `162`w), A/K-Station SysEx RX Dispatcher (`0x159DE..0x15A1D`, `64 B` = `21`w, cleanly stubbed at `0x1592E`/`0x15934` while `0x159DC` live `rts` stays untouched), K-Station Patch Template Table (`0x10D0A..0x10D66`, `93 B` = `31`w), and Dead Factory CPU RAM Test Strings (`0x0DD5E..0x0DD94`, `55 B` = `18`w, leaving `0x0DD95` `"SEND MIDI OS ?"` untouched).
  - Updated `scripts/asm56367.py`, `scripts/build_and_pack.py`, and `patcher/xos_patcher.py` to assemble contiguous `P:$0000..$0F33` images up to `3,892` words and transparently slice `[0:3660]` into Stage 2 (`0x0E00C..0x10AF6`) and `[3660:]` across the active Tier 1 Stage 3 pockets.

### Verified
- **Full Hardware & Bit-Exact Multi-Pocket Execution (`P:$0E4C..$0F26`, `219`w):**
  - Relocated `voice_audio.inc` (`206`w) + `main_block_loop` (`13`w) = `219`w to `P:$0E4C..$0F26`, spanning **all 4 Stage 3 Flash pockets** (`162 + 21 + 31 + 5`w) on every audio block, verified on physical X-Station hardware and in `DSP56300Emu` with **100% bit-exact** audio/LUT parity vs. `v2.0.0` and **`0` cycle delta**.
  - Native X-Station (`0x42`) SysEx (`0x15928 → 0x15A1E`), Stage 1 `OMR` (`0x0DFEE`, `MS=1, MSW[1:0]=10, CE=0`), Bootloader (`0x00000..0x03FFF`), and Tier 2 FX menus (`Delay_Level`, `Reverb_Level`, `Comp_Level`) remain **100% untouched**.

---

## [2.0.0] — 2026-12-31 (Hardware-Verified)

Major FX rack upgrade moving the 4-stage all-pass phaser out of Filter Type 4 into **FX Block 2 (Global Stereo 4-Stage FX Phaser — Full 2-Page Menu)** while keeping **12-Voice Ghost Release (`N = 4`) 100% intact**.  
**Build footprint:** `3,658 / 3,660` P-words (`99.9%`, **`7`w total free**: `2`w Main Tail + `3`w IVT1 + `2`w IVT2; `0` undecoded Ghidra DSP words, `0` `lra` instructions), **26** safe in-place LCD overrides, **`184 B`** remaining H8S cave reserve (`29 B < 0x10000` + `155 B >= 0x10000`, [`docs/CAVES.md`](docs/CAVES.md)), `CGRAM 0x07` free, permanent Bootloader Guardrail (`0x00000..0x03FFF`) **PASS**, SysEx flash tag `RCVE 2.0.00` (`00 10 00 00 00`), Global screen `XStation XOS` / `2.0.0`, Grand Checksum `0x039A6536E`.  
*(Version note: Novation's H8S/2320 bootloader encodes `minor` in 3 bits `0..7` of `(major<<3)|minor`, making `v2.0.0` the next valid milestone version after `v1.7.x`.)*

### Added
- **Global Stereo 4-Stage All-Pass FX Phaser (FX Block 2 — Full 2-Page Menu, `src/inc/fx_phaser.inc`, `src/inc/defs.inc`, `scripts/build_and_pack.py`, `config/lcd_overrides.json`):**
  - Relocated the 4-stage phaser out of per-voice Filter Type 4 into the global stereo FX pipeline (`+12 dB Boost → 4-Mode Distortion → Global Stereo Phaser → 3-Band EQ → -3 dBFS Limiter`), allowing **24 dB Ladder**, **12 dB SVF**, and **12 dB Notch** filters to feed directly into a true stereo phaser.
  - **DSP Engine (`101`w, `4,687` cyc / `6.46%` active):** Direct-`r5` zero-copy `DO #$20 × DO #$04` 1st-order TPT all-pass cascade operating on `Y_FX_PH_L/R` (`Y:$1326..$132F`), exponential stereo triangle LFO via IVT2 `vc_exp_lut` (`4.75` oct sweep, capped `<= $740000`), and contiguous Part 1 Chorus X-RAM streaming (`X:$04F5..$04F9`).
  - **Loudness-Compensated `Phaser Level` (`X:$04F6`):** Uses `y = (1 - (1/3)*mix)*x_in + ((2/3)*mix)*ap4` (`X_P_555555` / `X_P_ONE`), delivering exact equal `2/3` dry+wet **infinite-null notches (`-41.5 / -40.2 dB` absolute, `-44.0 / -42.7 dB` relative)** with **`+2.47 dB` passband presence** at `127`, and **bit-exact 12-cycle (`0.02%`) True Bypass** with one-shot 10-word state clear at `0` (preserving 100% dry recall on Init & legacy presets).
  - **Full 2-Page FX Block 2 Control Surface & 3-Way Directional FX Select:** Re-enabled FX Block 2 in `fx_sel_hook` (`2 Phaser ↔ 4 Distortion ↔ 5 EQ` in Synth Mode, lighting the physical **Chorus/Phaser LED** while keeping non-Synth templates 100% stock `0..5`), relabeled `Chor_Level` (`0x0A73C`) to `"Phaser Level:"`, and added **Page 1 (`PHASER_P1` @ `0x0A5B0`)** (`Phaser Rate :` + signed `Feedback:` `-64..+63` → `±0.85` clamped via `fz_fb_sat`) and **Page 2 (`PHASER_P2` @ `0x087A2`, Menu LED ON)** (`Stereo Sprd :` `0°..180°` + `Sweep Center:` `±2.0 oct`), streamed via `phaser_hi08_send` (`0x121BC`) with full native Flash save/recall (`0x118C8`).

### Changed
- **Filter Type Cleanup & Shared `fz_fb_sat` Hardening (`src/inc/filter_zdf.inc`, `src/inc/voice_ctrl.inc`, `scripts/build_and_pack.py`):**
  - Removed per-voice Filter Type 4 Phaser (`+64`w DSP, `+54 B` H8S) so the Filter Type button wraps cleanly **`0..3` (`LP → BP → HP → 12 dB NOTCH → LP`)**.
  - Added a 1-word Q23 saturation guard (`tfr x0,a`) inside shared `fz_fb_sat`, hardening 24 dB Ladder, 12 dB SVF, and Global FX Phaser against 56-bit overdrive folding (`a - 0.25*a^3` strictly bounded in `[-0.75, +0.75]`).
- **12-Voice Ghost Release (`N = 4`) 100% Intact + Zero-Feature-Cut Compaction (`+35`w DSP, `src/`):**
  - Reclaimed `+35` P-words with zero feature cuts via shared `fz_fb_sat`, inlined `boot_init_zp_pool`, compacted `vc_ghost_handoff` (`best_r1`, `vgh_oldp_ptr`), `osc_engine.inc` parallel folds (incl. `-32 cyc/v` `oss_hpf` fold), and `voice_ctrl.inc`/`fx_dist.inc`/`audio_io.inc`/`main.asm` folds—retaining full 12-voice Ghost Release polyphony (`~78%` ghost-only CPU guard) alongside all 3 simultaneous stereo FX blocks (`8v 1× SSAW7 + 24 dB Ladder + Active Phaser + Tube Dist + 3-Band EQ` at **`89.57%`** CPU with zero overruns).

---

## [1.7.3] — 2026-12-31 (Hardware-Verified)

12-voice DSP-side Ghost Release polyphony expansion (`8` H8S + `4` DSP ghost release slots, `0 B` H8S ROM) funded by a zero-feature-cut DSP56367 compaction & CPU speedup pass.  
**Build footprint:** `3,653 / 3,660` P-words (`99.8%`, **`11`w total free**: `7`w Main Tail + `2`w IVT2 + `2`w IVT1; `0` undecoded Ghidra DSP words, `0` `lra` instructions), **26** safe in-place LCD overrides, **`377 B`** remaining H8S cave reserve (`179 B < 0x10000` + `198 B >= 0x10000`, `0` H8S code diffs vs `v1.7.2`, [`docs/CAVES.md`](docs/CAVES.md)), `CGRAM 0x07` free, permanent Bootloader Guardrail (`0x00000..0x03FFF`) **PASS**, SysEx flash tag `RCVE 1.7.03` (`00 0f 03 00 00`), Global screen `XStation XOS` / `1.7.3`, Grand Checksum `0x039BE6CAF`.

### Added
- **12-Voice DSP-Side Ghost Release Polyphony (`8 + 4` Voices, `0 B` H8S ROM, `src/inc/voice_ctrl.inc`, `src/inc/voice_audio.inc`, `src/inc/fx_eq.inc`, `src/inc/osc_engine.inc`, `src/inc/defs.inc`):**
  - Transparently intercepts polyphonic voice steals (`v = 0..7`) when `VX_FLAGS` bit 7 (`TRIG`) fires while `VY_ENV1_LVL >= $010000` (-42 dBFS) and hands off the stolen note's live state into a free (or quietest) DSP-only release slot (`g = 8..11`) without touching the H8S 8-voice allocator or HI08 readback map (`Y:$0077..$011E`).
  - **Exact Pitch, Phase & Filter Continuity + Clickless Block-0 Reset:** Maintains a 24-word per-voice `X_OLD_PITCH[8×3]` shadow (compensating for H8S overwriting `VX_*` before setting `TRIG`), copies `VX_*` (`$64`w into `X_GHOST_VX` @ `X:$2400..$258F`), `X_VSTATE` (`$40`w), `X_SS_PH_BASE` (`$10`w), `Y_VSTATE` (`$15`w into contiguous `Y:$011F..$0172` with `VY_GATE_FLAGS = 0` permanently in Release), and `Y_FILT_BASE_SM` via shared IVT2 helpers (`vgh_copy_x`/`vgh_copy_y`), patches the 6 note-specific `VX_*` fields (`VX_FLAGS=0`, `O1..3_PITCH`, `FILT_CUTOFF`, `PORTA_TGT`), and zero-resets voice `v` (`VY_ENV1/2_LVL`, `VS_AMP_CUR/R_CUR`, `VS_FILT_S1..S4/DEN`) so the ghost tail and newly triggered note never double-sum amplitude on block 0.
  - **Clean Mode Guards & Unison-4 Support:** Filters out 100% of **Mono Legato** slides (`ATK1 = 0`), suppresses ghost spawning in 1-voice **Mono Retrig** (`v == 0` while `v = 1..7` idle), guards `Y_GLFO_VBASE` to `v < 8` so `Common = ON` LFO 1/2 track live patch rates, and captures all 4 detuned voices on **Unison-4** chord steals.
  - **`~78%` (`$5800`) Spawn Gate & Ghost-First `vc_cpu_guard`:** Suppresses new ghost spawning at `>= 78%` load and sheds the quietest active **ghost** slot (`v = 8..11`) first (`-50%/blk`) before `vc_cpu_guard` ever touches H8S-owned voices (`0..7`) above Tier 1 (`81%`) / Tier 2 (`89%`). Full 12-voice bloom runs at `73.29%` (`1× Saw + 12 dB SVF`) and `90.53%` (`1× SSAW7 + 4-Stage Phaser`), while heavy `SSAW7 + 24 dB Ladder` smoothly expands to 9–10 voices (`84.70%` at 10v) with zero overruns.

### Changed
- **Zero-Feature-Cut DSP56367 Compaction & CPU Speedup (`+161`w Reclaimed, `-4.9%` to `-6.6%` CPU Faster, 100% Bit-Exact Parity, all `src/` modules):**
  - Applied 132 strictly legal non-overlapping parallel ALU+Move folds across `voice_ctrl.inc`, `osc_engine.inc`, `filter_zdf.inc` (`-2,816` cyc/block on 24 dB Ladder, `-1,024` cyc on 4-Stage Phaser), `fx_eq.inc` (`-576` cyc on active EQ, freeing 12w in IVT2), `fx_dist.inc`, `audio_io.inc`, `voice_audio.inc`, `main.asm`, and `hw_init.inc`.
  - Removed 18 redundant `nop`/`tst` instructions (zero-stall `normf`, `do`/`jsr`-hidden AGU latencies, reordered AGU loads, 3rd `hi08_read` `nop`, and redundant `tst a` after `lsr #n,a`), aligned L/R distortion modulo rings contiguously (`$1300..$131D`, `r5`-derived pointers), compacted `X_DIST_TYPE` to short-immediate compares, and promoted DSP-internal `Y_TMR_PREV` to free zero-page `Y:$002D`.
  - Cut 8-voice `1× SSAW7 + 24 dB Ladder` core load from **`72.89%` → `67.95%`** (`49,286 / 72,534` cyc), `1× Saw + 24 dB Ladder` from **`73.81%` → `67.86%`**, and `2× SSAW7 + 24 dB Ladder` from **`90.03%` → `84.92%`**, verified 100% bit-exact across 36/36 `DSP56300Emu` audio/FX/TX1 hashes and 5/5 boot LUTs.

---

## [1.7.2] — 2026-12-30 (Hardware-Verified)

Oscillator crossover phase-alignment bugfix, All-Naive `SSAW7` architecture upgrade, and bit-exact DSP P-RAM compaction release.  
**Build footprint:** `3,627 / 3,660` P-words (`99.1%`, **`33`w Main Tail free** — **`+32`w reclaimed** vs `v1.7.1`, `0` undecoded Ghidra DSP words, `0` `lra` instructions), **26** safe in-place LCD overrides, **`377 B`** remaining H8S cave reserve (`179 B < 0x10000` + `198 B >= 0x10000`, `0` H8S code diffs vs `v1.7.1`, [`docs/CAVES.md`](docs/CAVES.md)), `CGRAM 0x07` free, permanent Bootloader Guardrail (`0x00000..0x03FFF`) **PASS**, SysEx flash tag `RCVE 1.7.02` (`00 0f 02 00 00`), Global screen `XStation XOS` / `1.7.2`, Grand Checksum `0x0399B5319`.

### Fixed
- **Zero-Cycle Boot-Aligned `X_MIP_CLEAN` for `Fat Saw` (Wave 9 — `+4`w DSP, `0` Runtime Cycles, `src/inc/osc_engine.inc`):**
  - Fixed a deterministic 180° phase inversion across the `$010000` (`187.5 Hz` @ 48 kHz / `172.3 Hz` @ 44.1 kHz, `F#3`/`G3`) naive-to-mipmap crossover between `X_MIP_CLEAN` (saw reset at `idx = 0`) and `ow9_naive_loop` raw signed phase `b1` (wrap at `idx = 128`) that caused chaotic BPSK odd-harmonic sideband buzzing under pitch LFO, LFO 3 `Entropy`, or pitch-bend modulation.
  - Negated odd-`k` harmonic weights at boot inside `boot_gen_saw_8bands` (`bgs_flat_top`), shifting all 8 Flat-Top mipmap bands by 180° (reset @ `idx = 128`) at zero runtime cost and suppressing spurious `±2·f_mod` crossover sidebands by **`~39–43 dB`** below the fundamental (`DSP56300Emu` verified across `41.5 Hz ±80c` modulation on `F#3`/`G3`).

### Changed
- **All-Naive `SSAW7` (Wave 8 — `-32`w DSP, `-5.30%` 8-Voice CPU, `src/inc/osc_engine.inc`):**
  - Removed `osc_w8_supersaw`'s `$010000` naive-to-mipmap branch and mipmap inner loop, routing all pitches cleanly through the 4-cycle `oss_naive_path` + $f_0$-tracking `oss_hpf` for authentic JP-8000 upper-register shimmer and zero crossover seam across the entire keyboard.
  - Reduced 8-voice `1× SSAW7` (`G4`) + 24 dB Ladder CPU from **`77.13%` → `71.83%`** (`52,103 / 72,534` cyc, `-3,840` cyc / `-5.30%`), bringing 8-voice `2× SSAW7` + 24 dB Ladder to **`88.99%`** (`89.60%` with 3-slot Mod Matrix) and `1× SSAW7` + 4-Stage Phaser + 3-MM to **`62.10%`**.
- **4 Bit-Exact Main Tail Compactions (`-4`w DSP, `src/inc/voice_ctrl.inc`, `src/inc/osc_engine.inc`):**
  - Reclaimed 4 additional P-words via zero-page `X_P_FFFFFF` load (`voice_ctrl.inc`), removal of redundant `tst b` / `tst a` flag checks (`voice_ctrl.inc`), and removal of a redundant `nop` ahead of `do #$20` (`osc_engine.inc`), restoring total DSP P-RAM headroom to **`33`w free** (`3,627 / 3,660`w).

---

## [1.7.1] — 2026-12-29 (Hardware-Verified)

Major engine architecture, filter, modulation, and workflow milestone consolidating all hardware-verified upgrades since `v1.6.3` (internal `dev` stages `v1.7.0`–`v1.7.1`): **32-Sample DMA Block Lift & Zero-Feature-Cut DSP Compaction**, **Analog 24 dB Resonance Bass Compensation (`c = 0.50`)**, **Per-Voice 4-Stage Phaser (`Type 4`)**, **Mod Matrix Destinations `11..14` + Cross-Mod + `>` 5-Char Layout**, **Arp Time Division (`MenuBtn 4` P7)**, **Osc 1/2/3 Semitone `-24..+24`**, **True Free-Running `Common = ON` LFO 1/2**, **Instant Block-0 `Delay = 0` LFO Output**, **Wide-Open LP Bypass Cutoff Tracking**, and **LFO 3 Delay (`MenuBtn 3` P16)**.  
**Build footprint:** `3,659 / 3,660` P-words (`100.0%`, `1`w Main Tail free, `0` undecoded Ghidra DSP words, `0` `lra` instructions), **26** safe in-place LCD overrides, **`377 B`** remaining H8S cave reserve (**`+235 B`** net gained vs `v1.6.3`: `179 B < 0x10000` + `198 B >= 0x10000`, `0` undecoded Ghidra H8S instructions, [`docs/CAVES.md`](docs/CAVES.md)), `CGRAM 0x07` free, permanent Bootloader Guardrail (`0x00000..0x03FFF`) **PASS**, SysEx flash tag `RCVE 1.7.01` (`00 0f 01 00 00`), Global screen `XStation XOS` / `1.7.1`, Grand Checksum `0x039A7E5AE`.

### Added
- **Per-Voice 4-Stage All-Pass Phaser (`Type 4`, `"PHASER   "`, `filter_zdf.inc`, `voice_ctrl.inc`, `build_and_pack.py`):**
  - Extended the Synth-Mode Filter Type button (`0x073B2`) to `0..4` (`LP → BP → HP → NOTCH → PHASER → LP`), adding a per-voice 4-stage all-pass phaser reusing `VS_FILT_S1..S4` and `VS_FILT_DEN` (`ap4_prev`).
  - Delivers two deep phase-cancellation notches (`-43 dB` at `Res = 0`) with `0..0.85` resonant feedback controlled by the Resonance knob (`63.3%` 8-voice CPU @ 48 kHz), tracked by Cutoff, Env 2, LFO 2, Keytrack, LFO 3, and the Mod Matrix, paired with a live procedural **2-notch 10×8 LCD glyph**.
- **Mod Matrix Destinations `11..14` (Filter Env + Sequential Cross-Mod) & `>` 5-Char Layout (`voice_ctrl.inc`, `defs.inc`, `build_and_pack.py`):**
  - Expanded the 3-Slot Modulation Matrix from 11 → **15 Destinations** (`0..14`) by adding `11:FLTDC` (Filter Env 2 Decay, full-range exponential), `12:FLTSU` (Filter Env 2 Sustain), and sequential Cross-Mod destinations `13:M2AMT` (Slot 2 Depth) and `14:M3AMT` (Slot 3 Depth), enabling `M1 → M2AM → M2 → M3AM → M3` chained modulation.
  - Replaced `->` with `>` on Line 1 (`M1:*ENV2 > CUTOF`) for clean, unambiguous 5-character destination labels across all 15 destinations (`OFF  `, `CUTOF`, `RESON`, `DRIVE`, `CHAR `, `PITCH`, `AMPRL`, `LFO1R`, `LFO2R`, `LFAMT`, `AMPDC`, `FLTDC`, `FLTSU`, `M2AMT`, `M3AMT`).
- **Arp Time Division (`MenuBtn 4` Page 7, `build_and_pack.py`):**
  - Extended `MenuBtn 4` (`0x0D860`: `7 → 8` pages with `0 ↔ 7` wrap-around) to expose all **16 stock Arp Clock Divisions** (`32nd T` .. `1 bar`) in native `patch[0x55]` (`0..15`), with live `0x15F1A` clock-divider sync (`@0x1EF37` mirror) and full native Flash save/recall.
- **Oscillator 1/2/3 Semitone `-24..+24` Range (`build_and_pack.py`):**
  - Widened Synth-Mode Osc 1/2/3 Semitone (`CC 40/48/56`) from `-12..+12` (`[52, 76]`) to **`-24..+24`** (`[40, 88]`) on both front-panel Pot (`0x08AB8`) and Encoder (`0x07F38`) while keeping `64 = 0` legacy center compatibility (non-Synth templates stay 100% stock).
- **LFO 3 Delay (`MenuBtn 3` Page 16, `0..127`, Every Note-On Reset, `voice_ctrl.inc`, `defs.inc`, `build_and_pack.py`):**
  - Appended Virtual Page 16 (**`"LFO 3 Delay"`**, `0..127`) to `MenuBtn 3` (`0x0D85F`: `0x10 → 0x11` with 1-click `0 ↔ 16` wrap-back), stored in verified-clean `0x00`-default `patch[0x59]` (`0x185CF`, zero collisions on ROM Init and 100/100 factory presets) and streamed to `X_LFO3_DELAY` (`X:$0505`) using the exact stock exponential delay curve (`@0x17A90`).
  - Scans 8-voice `VX_FLAGS` bit 7 fresh Note-On triggers ahead of LFO 3 in `ctrl_update_block` to reset `Y_LFO3_DLY = 0` on every Note-On for zero Block-0 spikes and smooth fade-in (driving both panel destinations and Mod Matrix `LFO3`), while `Delay = 0` stays at instant 100% for 100% legacy patch compatibility.

### Changed
- **Zero-Feature-Cut DSP56367 Compaction & 32-Sample Block Lift (`main.asm`, `hw_init.inc`, `audio_io.inc`, `voice_ctrl.inc`, `voice_audio.inc`, `osc_engine.inc`, `fx_dist.inc`, `fx_eq.inc`, `defs.inc`):**
  - Reclaimed P-RAM via a 25-word zero-page `X:$08..$20` constant/pointer pool + promoted audio scalars, `DO → REP`, `hw_init` cleanup, cold-path factoring, and Path A Dist/EQ cleanup—keeping PolyBLEP/PolyBLAMP, 7-saw `SSAW7`, and 96 kHz 2× OS Distortion 100% intact.
  - Lifted audio block size from **16 → 32 samples** (`0.67 ms` latency @ 48 kHz), cutting worst-case 8-voice 3-MM + 24 dB Ladder CPU from **`86.9%` → `73.7%`** (`53,438 / 72,534` cyc), while keeping `Y_CPU_LOAD_LAST` normalized (`lsr a`) to the exact 48 kHz telemetry scale and preserving a `>= 24 kHz` `hi08_poll()` drain floor (entry + mid-voice + pre-FX).
  - Raised Two-Tier CPU Guard thresholds (`BLK_GUARD_T1` `$5C00` ~81% / `BLK_GUARD_T2` `$6500` ~89%) with synced H8S Lightning Bolt HUD threshold.
  - Expanded H8S ROM cave reserve (`142 B → 377 B` free after all `v1.7.1` features) via `Osc 1/2/3 Pitch` & `PitchMod` deduplication and `< 0x10000` helper relocation.
- **Analog 24 dB Resonance Bass Compensation (`c = 0.50`, `filter_zdf.inc`):**
  - Replaced the old `0.35*k` pre-gain hack with exact ZDF feedback compensation (`u = x_in - k*(y4 - 0.5*x_in)`), retaining **`+8.56 dB`** of passband low-end at high resonance in Analog 24 dB mode.

### Fixed
- **True Free-Running Global LFO 1 & 2 (`Common = ON`, `voice_ctrl.inc`, `defs.inc`):**
  - Added DSP-private `Y_GLFO1_PH`/`Y_GLFO2_PH` (`Y:$0538..$0539`) and `Y_GLFO_VBASE` (`Y:$000F`) advancing once per 32-sample block at `cub_done`, eliminating idle-voice phase freeze on round-robin staccato notes and bypassing stock H8S `0x14512` `FIRST NOTE` phase overwrites when `Common = ON` (while keeping `Common = OFF` 100% per-voice polyphonic KeySync).
- **Instant 100% Block-0 LFO Output at `Delay = 0` (`voice_ctrl.inc`):**
  - Forced `VY_LFOx_DLY = $7FFFFF` whenever `VX_LFOx_DELAY >= $100000` (and uninitialized LFO 3 `DELAY|DSYNC == 0`) before Gate-Delay hold, eliminating the `3.33–4.00 ms` Note-On cutoff catch-up slew and `2.67 ms` One-Shot/Gate-Delay mute at `Delay = 0` while keeping `Delay >= 1` fade-in intact at both 44.1 kHz and 48 kHz.
- **Wide-Open LP Bypass Cutoff Tracking (`voice_ctrl.inc`):**
  - Added `jset #$04,y:<Y_TMP3,vcf_sm_snap` at `vcf_sm_go` so `VS_FILT_CUR` continuously tracks the modulated target during Wide-Open LP Bypass, preventing stale-cutoff glitches when exiting bypass (`OPEN → active`).

---

## [1.6.3] — 2026-12-27 (Hardware-Verified)

Major synthesis, modulation, and front-panel workflow milestone consolidating all hardware-verified upgrades since `v1.5.2` (internal `dev` stages `v1.6.0a`–`v1.6.3`): **3-Slot Modulation Matrix**, **Filter Model / Overdrive / 12 dB Notch**, **Noise LFO & Noise Env 2**, **redesigned intense Wavetables**, **LFO 3 `OFF` panel override**, and **Amp Env Velocity fix**.  
**Build footprint:** `3,659 / 3,660` P-words (`100.0%`, `1`w Main Tail free, `0` undecoded Ghidra DSP words, `0` `lra` instructions), **26** safe in-place LCD overrides, **`142 B`** remaining H8S cave reserve (`44 B < 0x10000` + `98 B >= 0x10000`, `0` undecoded Ghidra H8S instructions, [`docs/CAVES.md`](docs/CAVES.md)), `CGRAM 0x07` free, permanent Bootloader Guardrail (`0x00000..0x03FFF`) **PASS**, SysEx flash tag `RCVE 1.6.03` (`00 0e 03 00 00`), Global screen `XStation XOS` / `1.6.3`, Grand Checksum `0x039968EE3`.

### Added
- **3-Slot Modulation Matrix (`fs/16` Control Rate, `voice_ctrl.inc`, `defs.inc`, `build_and_pack.py`):**
  - **8 Sources:** `LFO1`, `LFO2`, raw pre-depth `LFO3` (outputs full scale even when LFO 3 panel Depth is `0` or Dest is `OFF`), `ENV1`, `ENV2`, raw Note-On `VELO` (`VX_VEL` @ `X:$006E + v*$64`), `AFTT` (Aftertouch), and `MODW` (Mod Wheel).
  - **11 Destinations:** `0:OFF`, `1:CUT` (Filter Cutoff), `2:RES` (Filter Resonance), `3:DRV` (Filter Overdrive), `4:CHAR` (Osc Character across Osc 1–3), `5:PITC` (All-Osc Pitch), `6:AMPR` (Amp Env 1 Release), `7:L1RT` (LFO 1 Rate), `8:L2RT` (LFO 2 Rate), `9:LFAM` (LFO 1+2 Amount), and `10:AMPD` (Amp Env 1 Decay).
  - **Full-Range Exponential Scaling:** Independent `L1RT`/`L2RT` exponential rate modulation (`2^(11*mod)`, `±5.4` oct @ bipolar LFO `±0.5`, sweeping knob `64 → 127` max without stalling at `0 Hz`) and independent `AMPD`/`AMPR` exponential time modulation (`-1.5*mod` in 56-bit `log2` space, spanning the full `10.37`-octave `0..127` slider curve cleanly clamped `[$140000, $670000]` while leaving Env 1 Attack and Env 2 untouched).
  - **Synth-Mode Lower-Right Front-Panel UI (100% stock pass-through when `@0x1D288 != 0x29`):**
    - **`Select` button:** Enters Mod Matrix + blinks Play/Synth LED (press `Play/Synth` to exit cleanly); while inside Matrix, cycles **`M1 → M2 → M3 → M1`**.
    - **`Bank/Page Up & Down`:** Moves the `*` cursor across **`*SRC` ↔ `*DST` ↔ `*Depth`**.
    - **`Data/Value` knob:** Edits the active field (bipolar Depth `-64..+63`, displaying **`Depth: OFF`** at `0`).
    - **`Control` knob (Always-Active Live Quick-Depth):** Adjusts bipolar Depth of the active slot both inside the Matrix (without moving the `*` cursor) and live from Idle as a clean temporary popup (`LCD_CLR_L2` zero bleed, `[C][V]` telemetry cache invalidation, clean auto-return without latching the Play/Synth menu LED); normal Synth knob turns while inside Matrix show their live CGRAM popup and auto-return cleanly to the Matrix (`mm_popup_ret`).
  - **Native Flash Save/Recall & HI08 Fast-Skip:** Persisted in 6 verified-clean 7-bit SysEx-safe patch bytes (`0x7C/0x8B`, `0xD0/0x47`, `0x5F/0x60`, defaulting to `0x00` = `OFF` on all legacy presets), streamed to bypassed Part 1 Reverb X-RAM (`X_MM_ANY` @ `X:$050D`, `X_MM_SLOTS` @ `X:$050E..$0516`) with `X_MM_ANY == 0` fast-skip.
- **LFO 3 Panel Destination Override (`Dest = 7: OFF`, `voice_ctrl.inc`, `build_and_pack.py`):**
  - Added `Dest = 7` (**`OFF`**) to the LFO 3 Dest button cycle (`0..7 → 0`, saved in `patch[0xB4]`), silencing all 7 front-panel LFO 3 destinations even when `X_LFO3_DEPTH = 127` while `LFO3` continues driving the Mod Matrix at full scale.
- **Synth Core Polish (`v1.6.0a`, `osc_engine.inc`, `filter_zdf.inc`, `voice_ctrl.inc`, `build_and_pack.py`, `lcd_overrides.json`):**
  - **Noise LFO Waveform (Shape 31 `NOISE`):** Upgraded LFO Shape 31 (`PATTERN9` → **`NOISE`**) to a true per-block (`fs/16`) 24-bit LFSR random source across LFO 1, LFO 2, and LFO 3.
  - **Colored Noise Oscillator Env 2 Modulation & Wider Sweep (`Waves 5..7`):** Wired front-panel Osc Mod Env Depth (`VX_Ox_P_ENV2`) to modulate Colored Noise cutoff and expanded the cutoff sweep to **~5.5 octaves**.
  - **Filter Menu Virtual Pages 3 & 4 (`MenuBtn 2`) + `12 dB Notch` (`Type 3`):** Extended `MenuBtn 2` (`0x0D85E`: `2 → 4` pages with `3 ↔ 0` wrap-around) with Page 3 **`Filter Model`** (`Analog` / `Digital`) and Page 4 **`Overdrive Type`** (`Tube` / `Hard` / `Digital` wrap), stored in `patch[0xB2]` → `X_FILT_CHAR` (`X:$0509`). Extended Synth-Mode Filter Type button (`0x073B2`) to `0..3` adding **`12 dB Notch`** (`"NOTCH    "`) with a live procedural **10×8 V-dip** CGRAM glyph narrowing with resonance.
  - **Redesigned Intense Wavetables (`Waves 12..16`) + Auto-Generated 10×8 CGRAM Glyphs:** Re-authored the 5 external-SRAM morphing spectral wavetables (`WT:SYNC`, `WT:GROWL`, `WT:METAL`, `WT:MONST`, `WT:ACID`) with an intense harmonic post-pass and matching auto-generated 10×8 Osc Character CGRAM glyphs.

### Fixed
- **Amp Env Velocity (`VX_ENV1_PEAK`) Regression (`scripts/build_and_pack.py`, `src/inc/defs.inc`):**
  - Restored stock `0x134B4..0x134EF` (`VX_ENV1_PEAK` velocity scaling, which had been skipped in `v1.5.2`) and placed compact `s6_vel_send` at `0x13478..0x1348F` to stream raw Note-On velocity to `VX_VEL` (`X:$006E + v*$64`) while preserving 100% stock Amp Env Velocity sensitivity.

---

## [1.5.2] — 2026-12-26 (Hardware-Verified)

Major DSP56367 P-RAM compaction, cycle-budget optimization, H8S/2320 ROM cave reclamation, audio edge-case fixes, and unified ROM builder release.  
**Build footprint:** `3,478 / 3,660` P-words (`95.0%`, **`182`w Main Tail free** — **`+178`w reclaimed** vs `v1.5.1`, `0` undecoded Ghidra words, `0` `lra` instructions), **25** safe in-place LCD overrides, **`1,422 B`** remaining H8S cave reserve (**`+1,186 B`** reclaimed: `366 B < 0x10000` + `1,056 B >= 0x10000`, [`docs/CAVES.md`](docs/CAVES.md)), `CGRAM 0x07` free, permanent Bootloader Guardrail (`0x00000..0x03FFF`) **PASS**, SysEx flash tag `RCVE 1.5.02` (`00 0d 02 00 00`), Global screen `XStation XOS` / `1.5.2`, Grand Checksum `0x039179519`.

### Changed
- **DSP56367 P-RAM Compaction & Cycle Reduction (`+178`w reclaimed → `182`w free, `-253` to `-742` cyc/block, 100% bit-exact audio & boot LUTs):**
  - Compacted IVT1 (`P:$0002..$003D`) & IVT2 (`P:$0040..$00FF`) to relocate `bio_clr_256` (`6w`) and `owf_fold_1` (`12w`) out of `P:$0100+`, and loop-rolled `DMA1..3` TX boot init (`do #$03`) alongside boot-only compaction in `hw_init.inc`, `hi08.inc`, and `osc_engine.inc`.
  - Promoted frequently accessed audio scalars (`Y_VOL_MAIN_CUR/STEP`, `Y_VOL_PH_CUR`, `Y_PAN_VAL`, `Y_FX_DIST_CUR`) to zero-page (`Y:$003B..$003F`), applied atomic `bclr`/`bset` on `Y_BLOCK_READY`, 1-word `movep` on DAX registers, and short `#<imm8` / `x:<X_TEMPO_RATE` encodings across `fx_dist.inc`, `filter_zdf.inc`, and `osc_engine.inc`, and removed 6 dead `Y_FX_EQ_*` equates.
  - Hoisted `inc2` and replaced Hard Sync phase-wrap detection in `voice_audio.inc` with an `a2` wrap-bit check (**`-742` cyc/block**), converted `osc_w9_fatsaw` to nested hardware `do #$02`, and MSB-aligned DSP-private `VS_FLAGS` (`b0..6` → `b16..22`, **`-48` cyc/block**).
- **H8S/2320 ROM Cave Expansion (`+1,186 B` net reclaimed → `1,422 B` free, `docs/CAVES.md`):**
  - Deduplicated the 630-byte Osc 1/2/3 HI08 body (`0x12244..0x124B9`) via shared `S6_OscDedup_Drv` (`0x124C2`, `64 B`) and `osc_lin_rd`, relocating `S6b_Osc2Cave_Send` & `S6b_Osc3Cave_Menu3` to open **`397 B`** + **`448 B`** contiguous `>= 0x10000` mega-caves (`+816 B` net, verified `60/60` Note-On & Dirty-Bit bit-for-bit HI08 parity vs `stock_rom.bin`).
  - Unlinked bypassed `Delay_P1`/`Reverb_P1` (`+152 B < 0x10000`; pruned 4 unlinked entries from `config/lcd_overrides.json` → `25`), skipped bypassed Note-On `VX_ENV3_PEAK` writer (`0x134AC`, `+56 B >= 0x10000`), and registered verified 0-XREF dead caves (`+100 B < 0x10000`, `+62 B >= 0x10000`).
- **Unified ROM Builder (`scripts/build_and_pack.py`, `patcher/xos_patcher.py`):**
  - Extracted shared `build_patched_rom()` in `scripts/build_and_pack.py` and wired `patcher/xos_patcher.py` directly to it so CLI and GUI patchers share a single ROM-patching pipeline (verified 100% byte-identical `.syx`).

### Fixed
- **Distortion Drive-Smoother Saturation (`src/inc/fx_dist.inc`):**
  - Added `move x0,a` after clamping combined `Dist Level + LFO 3 Dist Drv` so drive modulation above `1.0` saturates cleanly without overshooting or wrapping the drive smoother.
- **3-Band EQ Bypass State Clear (`src/inc/fx_eq.inc`):**
  - Added `rep #$08` clear of `Y_FX_EQ_L/R` integrator state on 0 dB True Bypass so re-engaging EQ after bypass produces zero stale-state transient.

---

## [1.5.1] — 2026-12-24 (Hardware-Verified)

DSP stability/audio-cleanliness maintenance release + H8S idle-telemetry and boot-emblem polish.  
**Build footprint:** `3,656 / 3,660` P-words (`99.9%`, `4`w Main Tail free, `0` undecoded Ghidra words, `0` `lra` instructions), **29** safe in-place LCD overrides, **`236 B`** remaining H8S cave reserve (`+44 B` reclaimed `< 0x10000`, [`docs/CAVES.md`](docs/CAVES.md)), **`CGRAM 0x07` freed**, permanent Bootloader Guardrail (`0x00000..0x03FFF`) **PASS**, SysEx flash tag `RCVE 1.5.01` (`00 0d 01 00 00`), Global screen `XStation XOS` / `1.5.1`, Grand Checksum `0x039705E8B`.

### Fixed
- **Low-Register Chord-Mash CPU Overruns (`defs.inc`, `voice_ctrl.inc`):**
  - Tightened Two-Tier CPU Guard thresholds `BLK_GUARD_T1` / `BLK_GUARD_T2` (`$5800/$6300` → **`$5200/$5B00`**, ~`72% / 80%`) and accelerated `vcg_fade` (`asr b` `-50%`/block + `$004000` cut floor), speeding dynamic voice shedding by **7×** (`63` blocks / `21.0 ms` → **`9` blocks / `3.00 ms`**) to eliminate red-LED crackles when mashing low-register chords where filter keytrack drops out of Wide-Open LP Bypass.
- **Shared Note-On & Wide-Open LP Bypass Pops (`filter_zdf.inc`, `voice_ctrl.inc`):**
  - Added branchless `fz_byp_seed` (`P:$0BFF..$0C0A`) in `filter_zdf.inc` to continuously seed filter states (`s2..s4 = Y_VOICE_MIX[15]`, `s1 = 0` for 12 dB / `Y_VOICE_MIX[15]` for 24 dB) while in Wide-Open LP Bypass, and fixed the hardware `Res = 0` offset (`$59CB00` + `1.425×` Q rescale) — eliminating `BYP 1↔0` step pops on both VA and Wavetable oscillators (`MAX |dx|` Saw `0.4287 → 0.0019`, WT `0.4130 → 0.0204`).
  - Removed redundant `VS_FILT_S1..S4` zeroing in `vc_chk_phrst` so Osc Start Phase resets no longer inject a filter-state step discontinuity on voice retrigger/steal (`MAX |dx|` Saw `0.2905 → 0.0116`, WT `0.1010 → 0.0061`).
  - Removed the `jset #$16` fast-attack bypass in `vc_env_step` so `Atk = 0` uses a click-free **`1.33 ms`** RC attack ramp instead of an instantaneous single-block jump.

### Changed
- **1-Cell Vertical CPU Meter & Left-Shifted Idle Telemetry (`scripts/build_and_pack.py`, `docs/CAVES.md`):**
  - Replaced the 2-cell horizontal battery (`CGRAM 0x06..0x07`) with a matched 5-px **1-cell vertical CPU bar meter** (`CGRAM 0x06`, freeing **`CGRAM 0x07`** and reclaiming **`+44 B`** of `< 0x10000` H8S ROM cave space): fills bottom-to-top (`row 7 → row 1`) as CPU load rises and lights alternating pixels (`#.#.#`, `0x15`) on `row 0` in the top ~10% (`>= $6800`).
  - Synced the Voice-Steal / Guard Lightning Bolt latch to `> $5200` (`BLK_GUARD_T1`) and shifted Line 1 telemetry left to Cols `6..8` (`X-OS  [C][V][!]    000`: CPU bar, Voice bar, Bolt).
- **Wave 9 Label Renamed (`config/lcd_overrides.json`):**
  - Updated Wave 9 static label (`0x095EF`) from `"VIRUS SAW"` → **`"Fat Saw"`**.
- **Balanced 20×16 `X-OS` Boot Splash Emblem (`0x088FC`, `scripts/build_and_pack.py`):**
  - Redesigned the 8 packed 5×8 boot-logo CGRAM tiles (`6 px X + 1 px gap + 6 px O + 1 px gap + 6 px S`), vertically centered (`y = 2..13`) with clean top/bottom margins and no solid bottom underline bar.

---

## [1.5.0] — 2026-12-24 (Hardware-Verified)

Major synthesis, modulation, UI graphics, FX workflow, and telemetry milestone consolidating all hardware-verified upgrades since `v1.3.1` (internal `dev` stages `v1.4.0`–`v1.4.9`).  
**Build footprint:** `3,656 / 3,660` P-words (`99.9%`, `4`w Main Tail free, `0` undecoded Ghidra words, `0` `lra` instructions), **29** safe in-place LCD overrides, `192 B` remaining H8S cave reserve ([`docs/CAVES.md`](docs/CAVES.md)), permanent Bootloader Guardrail (`0x00000..0x03FFF`) **PASS**, SysEx flash tag `RCVE 1.5.00` (`00 0d 00 00 00`), Global screen `XStation XOS` / `1.5.0`, Grand Checksum `0x03965D1E2`.

### Added
- **Global LFO 3 + `Entropy` Analog Instability Macro + LFO Edit Submenu (`voice_ctrl.inc`, `osc_engine.inc`, `fx_dist.inc`, `defs.inc`, `build_and_pack.py`):**
  - **Front-Panel 3-Way LFO Select & Wired 3rd LED:** Pressing `LFO Select` cycles `LFO 1 → LFO 2 → LFO 3`, lighting the factory-wired 3rd LFO panel LED (`0x17A4D` bit 2) in Synth Mode while passing non-Synth templates (`!= 0x29`) straight through to stock OS.
  - **`Waveform ▲` Wrap-Around / `Dest ▼` Button Split & Bank 2 Knobs:** Top LFO button steps through all 32 LFO waveforms with wrap-around; bottom LFO button steps through LFO 3's **7 locked modulation destinations** (`Flt Cut`, `Flt Res`, `Flt Env`, `Dist Drv`, `Entropy`, `Amp Trem`, `LFO1+2FM`). Bank 2 `LFO Speed` and `LFO Delay` knobs control LFO 3 Rate (`X:$0502`) and Depth (`X:$0507`) with clean Line 2 LCD clear (`0x06E4C`).
  - **`Entropy` 4-Target Analog Instability Macro & Symmetric `Amp Trem`:** Single-knob organic drift/instability macro modulating 4 coupled synthesis targets simultaneously, plus symmetric unclipped `Amp Trem` and `LFO1+2FM` cross-modulation.
  - **LFO Edit Submenu (`MenuBtn 3`) Virtual Pages 14 & 15 (`LFO 3 Unipolar` & `LFO 3 Init Phase`):** Extended `MenuBtn 3` (`0x0D85F`: `14 → 16` pages) with wrap-around (`15 ↔ 0`, 1-click wrap-back from Page 0 to Page 15) hosting Page 14 **`LFO 3 Unipolar`** (`OFF` Bipolar / `ON ` Unipolar → `X:$0504`) and Page 15 **`LFO 3 Init Phase`** (`0..127` → `X:$0501`).
  - **Native Flash Save/Recall:** Persisted cleanly inside unused native patch bytes `patch[0xAD]` (Rate), `patch[0xAE]` (Wave), `patch[0xAF]` (Depth), `patch[0xB4]` (Dest), `patch[0xB5]` bit 0 (Unipolar), and `patch[0xBC]` (Init Phase — verified free across ROM Init and 100/100 user presets; `patch[0xB6]` blacklisted as Part 0 Keyzone Low).
- **Oscillator Character Morphs & Analog RC Envelopes (`osc_engine.inc`, `voice_ctrl.inc`):**
  - **Osc Character (`PW` Knob Morphs):** Added live harmonic shaping on basic VA waveforms while keeping `PW = 0` bit-exact: **Sine wavefold** (`H3-H1 = +7.0 dB` @ `PW=63`), **Triangle phase-tilt**, and **Saw parabolic bend** (`H1` warmth boost `+1.19 dB`, zero clipping).
  - **Redesigned Analog RC-Charge / Exponential Envelopes (Env 1 & Env 2):** Authentic analog RC-curve Attack (`0.7 ms` instant attack, `227 ms` @ 12 o'clock, `8.06 s` max) and musical power-law exponential Decay/Release (`6.3 ms` min, `251 ms` @ 12 o'clock, `8.84 s` max) with zero-stall anti-stall floor on Sustain-Up and exact Release-to-zero termination.
- **Live CGRAM Parameter Graphics & Smart Readouts (`build_and_pack.py`, CGRAM `0x02..0x04`):**
  - **All-17-Waveform Live 10×8 Wave-Shape Glyphs:** 5-bit lossless packed glyphs across all 17 waveforms (incl. `SSAW7` detune bars, `VIRUS SAW`, `WAVEFOLD`, `THRU-Z FM`, and `WT:GLASS..ACID` wavetables) paired with dynamic Line 1 **`Osc 1/2/3 Character`** readout.
  - **Live Procedural Graphics & Smart Status Readouts:** Procedural **10×8 Filter Response** (LP/BP/HP) + Wide-Open LP **`OPEN`** indicator, procedural **15×8 Env 1/2 ADSR Contour**, procedural **15×8 3-Band EQ Curve** + signed Mid Range (`-64..+63`), and **4 Distortion Transfer Curves** (`Tube`/`H-Clip`/`Rectif`/`SRR`) + smart **`BYP`** indicator.
- **True 2-Page Distortion & EQ Menus + Synth FX Workflow (`build_and_pack.py`, `fx_dist.inc`, `voice_ctrl.inc`, `lcd_overrides.json`):**
  - **True 2-Page Distortion Menu + Automatic Physical Menu LED:** Distortion Page 1 (`Dst Type:` / `Dist Mix    :`, Menu LED OFF) links directly to Distortion Page 2 (`Compensation:` / `Output Level:`, Menu LED ON via stock `@0x0000B28E`), allowing bypassed Reverb pages to be cleanly labeled `no control` / `no ctrl`.
  - **True 2-Page EQ Menu & Simultaneous Pan Spread + Pan Mod LFO:** EQ Page 1 (`Treble:` / `Bass  :` + live 15×8 EQ curve) links to EQ Page 2 hosting dedicated **`Pan Spread  :`** (`FX+0x20` / `patch[0xD8]` → `X:$0519`, Init `0`) and **`Output Level:`** mirror; restored stock Pan Mod LFO running simultaneously and independently of Pan Spread.
  - **Synth-Mode FX Workflow Lock:** Boots Synth Mode directly into **Part 1 (Synth FX) + Distortion (`4`)** with FX `1/2` & `1+2` buttons locked (preserving full Input 1/2/1+2 routing in Audio Interface / Controller templates `!= 0x29`), and streamlined FX Select Up/Down to skip bypassed slots (`Distortion ↔ EQ`).
- **Live Idle-Screen Telemetry & Custom 20×16 `X-OS` Pixel Boot Logo (`build_and_pack.py`, `audio_io.inc`, CGRAM `0x00..0x08`):**
  - **`12.5 Hz` Idle Telemetry (`X-OS    [V][BB][!] 000`):** Polls DSP `Y_CPU_LOAD_LAST` (`Y:$053C`) strictly on the Synth idle screen to display a live **`0..8` Active Voice Stack Meter** (`CGRAM 0x05`), procedural **8-level Virus-style Battery CPU bar** (`CGRAM 0x06..0x07`), and **400 ms sticky Lightning Bolt** (`CGRAM 0x08`) triggered by H8S voice stealing or DSP `vc_cpu_guard`.
  - **Custom 20×16 `X-OS` Pixel Boot Logo:** 8 lossless 5-bit packed CGRAM tiles (`0x00..0x07`) hooked strictly `>= 0x04000` (`0x088FC`) displaying a bold `X-OS` emblem alongside live `VERSION` splash (`X-STATION / X-OS 1.5.0`).
- **Permanent H8S/2320 Bootloader Protection Guardrail & Resource Registry (`build_and_pack.py`, `docs/bootloader_map.md`, `docs/CAVES.md`):**
  - Enforces byte-for-byte immutability of the entire `0x00000..0x03FFF` H8S bootloader sector (excluding only the authorized 2-byte `VERSION` slot `0x001B8..0x001B9` and Global LCD strings `0x03502`/`0x0350F`) before and after `.syx` round-trip in both CLI (`build_and_pack.py`) and GUI (`patcher/xos_patcher.py`) builders.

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
