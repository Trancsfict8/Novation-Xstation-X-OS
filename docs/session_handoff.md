# Session Handoff — Novation X-Station X-OS `v1.7.3` (Hardware-Verified & Released)

**Date:** 2026-12-31 | **Active Branch:** `dev` (in sync with `main` @ tag `v1.7.3` & `x-os` `main`)  
**Latest Hardware-Verified Release:** **`v1.7.3`** (`dist/xstation_xos_v1.7.3.syx`, Grand Checksum **`0x039BE6CAF`**, SysEx Tag **`00 0f 03 00 00`** → flash screen **`RCVE 1.7.03`**, Global **`XStation XOS` / `1.7.3`**, Boot Logo **`X-OS 1.7.3`**, `.syx` SHA-256 `10cd9921ecef04faedd678d4157b4fe1696d5127b8bc7da23bf431fe11ed1d65`).

---

## 1. Resource & Performance Snapshot (`v1.7.3`)
- **DSP56367 P-RAM:** **`3,653 / 3,660` P-words (`99.8%`, `11`w total free: `7`w Main Tail + `2`w IVT2 + `2`w IVT1)** — `0` undecoded Ghidra DSP words, `0` `lra` instructions. IVT1 = `58/60`w, IVT2 = `190/192`w.
- **DSP56367 Internal RAM:** `1,648`w free X-RAM (`$2590..$2BFF` + `896`w `$1C80..$1FFF`), `2,266`w free Y-RAM (`$1326..$1BFF`).
- **DSP56300Emu 32-Sample Block Cycles (48 kHz budget `72,534` cyc, Synth Core):**
  - `1× SSAW7 + 24 dB Ladder` (`0-MM`): `8v = 49,286` (**`67.95%`**) | `10v = 61,435` (**`84.70%`**) | `12v = 73,584` (`101.45%` — capped cleanly by `78%` guard)
  - `1× SSAW7 + 24 dB Ladder` (`3-MM`): `8v = 49,702` (**`68.52%`**) | `10v = 61,955` (**`85.42%`**) | `12v = 74,208` (`102.31%`)
  - `1× SSAW7 + 4-Stage Phaser` (`3-MM`): `8v = 44,006` (**`60.67%`**) | `10v = 54,835` (**`75.60%`**) | `12v = 65,664` (**`90.53%`**)
  - `1× Saw + 12 dB SVF` (`3-MM`): `8v = 35,614` (**`49.10%`**) | `10v = 44,387` (**`61.19%`**) | `12v = 53,160` (**`73.29%`**)
- **H8S/2320 Caves & Custom SRAM:** **100% unchanged from `v1.7.2`** (`0` H8S code diffs); **`377 B`** verified free cave reserve (**`179 B < 0x10000`** + **`198 B >= 0x10000`**), **`6 B`** internal RAM (`0xFFF408..0xFFF40D`), `CGRAM 0x07` free, `26` safe in-place LCD overrides, permanent Bootloader Guardrail (`0x00000..0x03FFF`) **PASS**. Full registry in [`docs/CAVES.md`](CAVES.md).

---

## 2. Shipped Highlights in `v1.7.3`
- **12-Voice DSP-Side Ghost Release Polyphony (`8 + 4` Voices, `0 B` H8S ROM):** Transparently hands off stolen releasing tails (`v = 0..7 → g = 8..11`) with `X_OLD_PITCH[8×3]` preservation, `SSAW7` phase/filter continuity, clickless block-0 zero-reset on voice `v`, Mono Legato (`ATK1 = 0`) & Mono Retrig (`v == 0`, `1..7` idle) guards, `Y_GLFO_VBASE` `v < 8` guard, complete Unison-4 capture, and a `~78%` (`$5800`) spawn gate + ghost-first `vc_cpu_guard`.
- **Zero-Feature-Cut DSP56367 Compaction & CPU Speedup (`+161`w Reclaimed, `-4.9%..-6.6%` CPU):** 132 legal parallel ALU+Move folds, 18 redundant `nop`/`tst` removals, contiguous 4-aligned distortion rings (`$1300..$131D`), short-imm `X_DIST_TYPE`, and zero-page `Y_TMR_PREV` (`$002D`) — cutting 8-voice `1× SSAW7 + 24 dB Ladder` core load from `72.89% → 67.95%` (`100%` bit-exact parity).

---

## 3. Clean Baseline & Next Milestone
- Working tree is clean on `dev`, aligned with `main` (`v1.7.3`) and public `x-os` (`main` + `v1.7.3` GitHub Release).
- **Parked Next (`v1.8.0`):** Global Stereo FX Phaser (keeping 12-voice Ghost Release intact; headroom: `11`w DSP P-RAM + remaining optional compaction candidates, `377 B` H8S ROM caves, `CGRAM 0x07`, `1,648`w X-RAM / `2,266`w Y-RAM).
