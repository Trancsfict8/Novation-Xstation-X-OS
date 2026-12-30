# Session Handoff — Novation X-Station X-OS `v1.7.0` (`dev` — Awaiting Hardware Verification)

**Date:** 2026-12-29 | **Current Branch:** `dev` (`v1.7.0` built & verified in emulators; do NOT merge/push to `main` or `x-os` until hardware-verified)  
**Latest `dev` Build:** **`v1.7.0`** (`dist/xstation_xos_v1.7.0.syx`, Grand Checksum **`0x0399DE8B1`**, SysEx Tag **`00 0f 00 00 00`** → flash screen **`RCVE 1.7.00`**, Global **`XStation XOS` / `1.7.0`**, Boot Logo **`X-OS 1.7.0`**, `.syx` SHA-256 `4ef7a2bf2a2ac110e804591332929308a9834455adfb728c304d55fb6eaef483`).  
**Latest Hardware-Verified Release (`main` & `x-os`):** **`v1.6.3`** (`0x039968EE3`).

---

## 1. Resource & Verification Snapshot (`v1.7.0`)
- **DSP56367 P-RAM:** **`3,619 / 3,660` P-words (`98.9%`, `41`w Main Tail free)** — `0` undecoded Ghidra DSP instructions, `0` `lra` instructions. IVT1 = `60/60`w, IVT2 = `192/192`w. PolyBLEP/PolyBLAMP, `SSAW7`, and 96 kHz 2× OS Distortion preserved 100% intact.
- **DSP56300Emu 8-Voice Cycles (32-sample block, 48 kHz budget `72,534` cyc):**
  - `0` active Mod Matrix + 24 dB Ladder: `9,089` ctrl + `43,434` render = `52,523` (**`72.4%`**, down from `84.9%` in `v1.6.3`)
  - `3` active Mod Matrix + 24 dB Ladder: `9,513` ctrl + `43,434` render = `52,947` (**`73.0%`**, down from `86.9%` in `v1.6.3`)
  - `3` active Mod Matrix + 4-Stage Phaser: `9,145` ctrl + `36,306` render = `45,451` (**`62.7%`**)
- **H8S/2320 Caves & Custom SRAM:** **`479 B`** verified free cave reserve (**`267 B < 0x10000`** + **`212 B >= 0x10000`**, up from `142 B` in `v1.6.3`); **`6 B`** internal RAM (`0xFFF408..0xFFF40D`). Full map in [`docs/CAVES.md`](CAVES.md).
- **All Automated Gates PASS:** `test_asm56367.py`, `dsp_sim.py --check` (incl. live `DSP56300Emu` Analog `c=0.50`, Cross-Mod `M1→M2AM→M2→M3AM→M3→FLTS`, and 4-Stage Phaser gates), `build_and_pack.py --verify-ghidra`, live-ROM H8/300H regression suite (bit-exact `0x08A7E` ADC `0..127` parity on all Filter knobs + Osc Semitone `40..88`, physical Arp Menu `0x0B4D6 → 0x0B710 → MenuBtn 4 P7`, Osc Pitch/PitchMod dedup, 15×5 `>` Mod Matrix, Type 4 Phaser + 2-notch glyph), bootloader guardrail `PASS`, and `xos_patcher.py --self-test` byte-identical parity.

---

## 2. Highlights Built in `v1.7.0` (`dev`)
- **Core Performance & Compaction:** Zero-feature-cut DSP compaction (25-word zero-page `X:$08..$20` constant/pointer pool + scalar promotion, `DO→REP`, cold-path factoring, Path A Dist/EQ cleanup) + **Audio Block Size lifted `16 → 32` samples** (`0.67 ms` @ 48 kHz, `fs/32` rescaled Envs/LFOs/smoothers, `lsr a` normalized `Y_CPU_LOAD_LAST`, raised `vc_cpu_guard` `$5C00` ~81% / `$6500` ~89% + synced H8S Bolt, mid-voice + pre-FX `hi08_poll()`).
- **Analog 24 dB Resonance Bass Compensation (`c = 0.50`):** Exact `u = x_in - k*(y4 - 0.5*x_in)` ZDF feedback comp in Analog mode (`+8.56 dB` low-end restored at high Q), removing the old `0.35*k` pre-gain hack.
- **Per-Voice 4-Stage Phaser (`Type 4`, `"PHASER   "`):** Reuses `VS_FILT_S1..S4` + `VS_FILT_DEN`, `-43 dB` dual notches, `0..0.85` resonant feedback, full Cutoff/Env2/LFO2/Keytrack/LFO3/Mod Matrix tracking, and procedural 2-notch 10×8 LCD glyph.
- **Mod Matrix Destinations `11..14` + `>` 5-Char Layout:** Added `FLTDC`, `FLTSU`, and sequential Cross-Mod `M2AMT` / `M3AMT`; updated Line 1 to `M1:*ENV2 > CUTOF` with clean 5-char destination names (`0..14`).
- **Arp Time Division (`MenuBtn 4` Page 7) & Osc Semitone `-24..+24`:** Exposed all 16 stock Arp Clock Divisions in the physical Arp Menu (`patch[0x55]`, `@0x1EF37` mirror, `0x15F1A` live sync, native Flash save/recall) and widened Osc 1/2/3 Semitone (`CC 40/48/56`) to `[40, 88]` (`-24..+24`, `64 = 0` legacy-safe) on both Pot (`0x08AB8`, preserving `r0` ADC span) and Encoder (`0x07F38`).

---

## 3. Hardware Verification Checklist (Before Merging `v1.7.0` to `main` / `x-os`)
1. Flash `dist/xstation_xos_v1.7.0.syx` (`RCVE 1.7.00`); verify Boot Logo `X-OS 1.7.0` and idle `[C][V]` telemetry calibration.
2. Play sustained 8-voice `SSAW7` chords + 24 dB Ladder + 96 kHz Distortion: verify lower CPU bar, no premature voice stealing (guard raised to `81%`/`89%`), crisp MIDI/knob response, and clean Filter knob scaling `0..127` / `-64..+63` on Cutoff, Resonance, Overdrive, Mod Env Depth, Filter LFO Depth, and Keytrack.
3. Sweep Resonance `0 → 127` on 24 dB `Analog` vs `Digital` LP: verify full passband bass retention on `Analog`.
4. Cycle Filter Type `LP → BP → HP → NOTCH → PHASER → LP`: verify `"PHASER   "` readout, 2-notch 10×8 LCD curve, dual-notch sweep + Resonance feedback.
5. Open Mod Matrix (`Select`): verify `M1:*ENV2 > CUTOF` 5-char labels (`0..14`), test `FLTDC`/`FLTSU` and chained Cross-Mod (`LFO1 > M2AMT` modulating `LFO2 > CUTOF`), and confirm live `Control` knob Quick-Depth.
6. Press physical **Arp Menu** (`MenuBtn 4`) → Page 7 `"Arp Time Div"` (or Page Down from Page 0 to wrap directly to Page 7): sweep `32nd T .. 1 bar` with Arp running + save/recall patch.
7. Sweep Osc 1/2/3 Semitone pots & encoder: verify `-24 .. +24` (`0` at center detent) and confirm non-Synth templates remain stock.
