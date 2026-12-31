# Session Handoff — Novation X-Station X-OS `v1.7.3` (Stage-Verified on `dev`, Pending Hardware Test)

**Date:** 2026-12-30 | **Active Branch:** `dev` (unmerged ahead of hardware-verified `main` @ `v1.7.2`)  
**Current `dev` Build:** **`v1.7.3`** (`dist/xstation_xos_v1.7.3.syx`, Grand Checksum **`0x039BE6CAF`**, SysEx Tag **`00 0f 03 00 00`** → flash screen **`RCVE 1.7.03`**, Global **`XStation XOS` / `1.7.3`**, Boot Logo **`X-OS 1.7.3`**, `.syx` SHA-256 `10cd9921ecef04faedd678d4157b4fe1696d5127b8bc7da23bf431fe11ed1d65`).  
**Last Hardware-Verified `main` Release:** **`v1.7.2`** (`0x0399B5319`, `RCVE 1.7.02`).

---

## 1. Resource & Performance Snapshot (`v1.7.3`)
- **DSP56367 P-RAM:** **`3,653 / 3,660` P-words (`99.8%`, `7`w Main Tail + `2`w IVT2 + `2`w IVT1 = `11`w free)** — `0` undecoded Ghidra words, `0` `lra` instructions. IVT1 = `58/60`w, IVT2 = `190/192`w.
- **DSP56367 Internal RAM:** `1,648`w free X-RAM (`$2590..$2BFF` + `896`w `$1C80..$1FFF`), `2,266`w free Y-RAM (`$1326..$1BFF`).
- **DSP56300Emu 32-Sample Block Cycles (48 kHz budget `72,534` cyc, Synth Core):**
  - `1× SSAW7 + 24 dB Ladder` (`0-MM`): `8v = 49,286` (**`67.95%`**) | `10v = 61,435` (**`84.70%`**) | `12v = 73,584` (`101.45%` — capped cleanly by `78%` guard)
  - `1× SSAW7 + 24 dB Ladder` (`3-MM`): `8v = 49,702` (**`68.52%`**) | `10v = 61,955` (**`85.42%`**) | `12v = 74,208` (`102.31%`)
  - `1× SSAW7 + 4-Stage Phaser` (`3-MM`): `8v = 44,006` (**`60.67%`**) | `10v = 54,835` (**`75.60%`**) | `12v = 65,664` (**`90.53%`**)
  - `1× Saw + 12 dB SVF` (`3-MM`): `8v = 35,614` (**`49.10%`**) | `10v = 44,387` (**`61.19%`**) | `12v = 53,160` (**`73.29%`**)
- **H8S/2320 Caves & Custom SRAM:** **100% unchanged from `v1.7.2`** (`0` H8S code diffs — verified ONLY the 3 version bytes differ outside DSP Stage 2); **`377 B`** free caves (`179 B < 0x10000` + `198 B >= 0x10000`), `CGRAM 0x07` free, Bootloader Guardrail (`0x00000..0x03FFF`) **PASS**. Full map in [`docs/CAVES.md`](CAVES.md).

---

## 2. Unmerged `dev` Changes Since `v1.7.2`
- **Phase 1 (`10820cd`):** Low-risk zero-feature-cut DSP compaction (`-161`w reclaimed across all 11 DSP modules: 132 parallel ALU+Move folds, 18 redundant `nop`/`tst` removals, contiguous 4-aligned L/R distortion rings, short-imm `X_DIST_TYPE`, `Y_TMR_PREV` → ZP `$002D`; 100% bit-exact parity, `-4.9%..-6.6%` CPU).
- **Phase 2 (`v1.7.3` — 12-Voice DSP-Side Ghost Release Polyphony, `N = 4`, `0 B` H8S):**
  - Contiguous 12-voice `X_VSTATE` (`$2000..$22FF`), `X_SS_PH_BASE` (`$2310..$23CF`), `Y_VSTATE` (`$0077..$0172`, strictly `< $0177`), `Y_SS_INC_BASE` (`$0400..$04BF`), `Y_FILT_BASE_SM` (`$04C0..$04CB`), plus `X_OLD_PITCH` (`$23D0..$23E7`) and `X_GHOST_VX` (`$2400..$258F`).
  - `vc_ghost_handoff` + IVT2 `vgh_copy_x`/`vgh_copy_y`: intercepts polyphonic voice steals (`ATK1=1`, `VY_ENV1_LVL >= $010000`, `< 78%` spawn gate, Mono-Retrig guard), copies live state + patches 6 note fields (`VX_FLAGS=0`, `O1..3_PITCH`, `FILT_CUTOFF`, `PORTA_TGT`), forces `VY_GATE_FLAGS = 0`, and zero-resets voice `v` for clickless block-0 hand-off.
  - Ghost-first `vc_cpu_guard` (`>= 78%` `$5800`) sheds the quietest ghost (`v = 8..11`) before ever touching H8S voices (`0..7`); `Y_GLFO_VBASE` guarded to `v < 8`.

---

## 3. Active Hardware Verification Checklist (`dist/xstation_xos_v1.7.3.syx`)
1. Flash `dist/xstation_xos_v1.7.3.syx`: confirm `RCVE 1.7.03`, Boot Logo `X-OS 1.7.3`, Global `XStation XOS` / `1.7.3`.
2. **Polyphonic 10–12 Voice Bloom:** Play rapid 10–12 note sustained arpeggios/chords on long-release pads (`12 dB SVF`, `4-Stage Phaser`, `24 dB Ladder` + `SSAW7`): confirm stolen tails ring out smoothly with zero pitch jump, zero block-0 click/double-volume pop, and zero audio dropouts.
3. **Mono Legato & Mono Retrig:** Confirm overlapping Mono Legato slides and staccato Mono Retrig basslines stay strictly monophonic (0 ghost bleed).
4. **Unison-4 & Heavy Stress:** Confirm Unison-4 2-chord overlap catches all 4 tails, and heavy `2× SSAW7 + 24 dB + Active Dist + EQ` chords gracefully shed ghosts first with zero crackles/overruns.
5. **Next Step:** After hardware sign-off, update `CHANGELOG.md`, merge `dev → main`, push `x-os` subtree split, and build/publish `X-Station-XOS-Patcher_v1.7.3.exe` + GitHub Release.
