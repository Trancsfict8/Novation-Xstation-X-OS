# Session Handoff — Novation X-Station X-OS `v2.0.1` (`main` & `dev` Synced — Hardware-Verified)

**Date:** 2026-12-31 | **Active Branch:** `dev` (synced with hardware-verified `main` @ `v2.0.1`)  
**Current Hardware-Verified Baseline:** **`v2.0.1`** (`dist/xstation_xos_v2.0.1.syx`, Grand Checksum **`0x0394B33B9`**, SysEx Tag **`00 10 01 00 00`** → flash screen **`RCVE 2.0.01`**, Global **`XStation XOS` / `2.0.1`**, Boot Logo **`X-OS 2.0.1`**, `.syx` SHA-256 `e8fc5f8b610276f390da3ed7243aa01f136e1f4fba23dce7dc3273ffc940b990`).

---

## 1. Resource & Performance Snapshot (`v2.0.1`)
- **DSP56367 P-RAM (`3,892`w Ceiling via Stage 3 Option A2):** **`3,653 / 3,892` used (`93.9%`, `239`w total free: `221`w Stage 2 tail `P:$0D6F..$0E4B` + `13`w Stage 3 tail `P:$0F27..$0F33` + `3`w IVT1 + `2`w IVT2; span `3,879`w `P:$0000..$0F26`)** — `0` undecoded Ghidra DSP/H8S words, `0` `lra` instructions. Stock Stage 1 `OMR` (`0x0DFEE`, `MS=1, MSW[1:0]=10, CE=0`) untouched.
- **DSP56367 Internal RAM:** `1,648`w free X-RAM (`$2590..$2BFF` + `896`w `$1C80..$1FFF`), `2,255`w free Y-RAM (`$1331..$1BFF`).
- **`DSP56300Emu` Parity vs. `v2.0.0`:** **100% bit-exact** boot LUTs (`9e5b0713dc647ced`), 12-voice Ghost+SSAW7+Ladder+Phaser+Dist+EQ audio (`bcc2b77e2b745d96`), and **`0` cycle delta** (`[65891, 65156, 65426, 91964, 89306, 89302]`).
- **H8S/2320 Caves & Custom SRAM:** **`116 B`** verified free cave reserve (**`29 B < 0x10000`** + **`87 B >= 0x10000`**), `6 B` internal RAM (`0xFFF408..0xFFF40D`), `CGRAM 0x07` free, `26` in-place LCD overrides, Bootloader Guardrail (`0x00000..0x03FFF`) **PASS**. Full registry in [`docs/CAVES.md`](CAVES.md).

---

## 2. Latest Merged Release (`v2.0.1` — Hardware-Verified)
- **Stage 3 DSP56367 Boot Overlay (Option A2 Single-Header Split-Feed, `+232`w → `3,892`w Ceiling):**
  - Reclaimed 4 Tier 1 Flash pockets (`698 B` = `+232`w: legacy A/K-Station `0x40`/`0x41` SysEx importer/dispatcher/template + dead factory CPU RAM test strings) streamed by a `68 B` (`>= 0x10000`) H8S split-feed loader (`0x149B0 → S3_Entry/S3_Setup/S3_Loop/S3_Tbl`, `0`w DSP overhead).
  - Relocated `voice_audio.inc` + `main_block_loop` (`219`w) to `P:$0E4C..$0F26` spanning all 4 Stage 3 pockets (`162 + 21 + 31 + 5`w), hardware-verified with 100% bit-exact audio/LUT parity vs `v2.0.0` and `0` cycle delta.
  - Native X-Station (`0x42`) SysEx, Stage 1 `OMR` (`0x0DFEE`), Bootloader (`0x00000..0x03FFF`), and Tier 2 FX menus (`Delay_Level`, `Reverb_Level`, `Comp_Level`) remain 100% untouched.

---

## 3. Next Step
- Clean `dev` baseline ready for the next synthesis/FX milestone leveraging the unlocked **`239`w** 0-wait DSP56367 P-RAM headroom and **`116 B`** H8S cave reserve.
