# Session Handoff — Novation X-Station X-OS `v2.0.1` (`dev` — Stage 3 DSP Boot Overlay, Pending Hardware Test)

**Date:** 2026-12-31 | **Active Branch:** `dev` (`v2.0.1`, ahead of hardware-verified `main` @ `v2.0.0`)  
**Current `dev` Build:** **`v2.0.1`** (`dist/xstation_xos_v2.0.1.syx`, Grand Checksum **`0x0394B33B9`**, SysEx Tag **`00 10 01 00 00`** → flash screen **`RCVE 2.0.01`**, Global **`XStation XOS` / `2.0.1`**, Boot Logo **`X-OS 2.0.1`**, `.syx` SHA-256 `e8fc5f8b610276f390da3ed7243aa01f136e1f4fba23dce7dc3273ffc940b990`).  
**Last Hardware-Verified `main` Release:** **`v2.0.0`** (`dist/xstation_xos_v2.0.0.syx`, Grand Checksum **`0x039A6536E`**, `RCVE 2.0.00`).

---

## 1. Resource & Performance Snapshot (`v2.0.1`)
- **DSP56367 P-RAM (`3,892`w Cap via Stage 3 Option A2):** **`3,653 / 3,892` used (`93.9%`, `239`w total free: `221`w Stage 2 tail `P:$0D6F..$0E4B` + `13`w Stage 3 tail `P:$0F27..$0F33` + `3`w IVT1 + `2`w IVT2; span `3,879`w `P:$0000..$0F26`)** — `0` undecoded Ghidra DSP words, `0` `lra` instructions. Stock Stage 1 `OMR` (`0x0DFEE`, `MS=1, MSW[1:0]=10, CE=0`) untouched.
- **DSP56367 Internal RAM:** `1,648`w free X-RAM (`$2590..$2BFF` + `896`w `$1C80..$1FFF`), `2,255`w free Y-RAM (`$1331..$1BFF`).
- **`DSP56300Emu` Parity vs. `v2.0.0`:** **100% bit-exact** boot LUTs (`9e5b0713dc647ced`), 12-voice Ghost+SSAW7+Ladder+Phaser+Dist+EQ audio (`bcc2b77e2b745d96`), and **`0` cycle delta** (`[65891, 65156, 65426, 91964, 89306, 89302]`).
- **H8S/2320 Caves & Custom SRAM:** **`116 B`** verified free cave reserve (**`29 B < 0x10000` untouched** + **`87 B >= 0x10000`**), `6 B` internal RAM (`0xFFF408..0xFFF40D`), `CGRAM 0x07` free, `26` in-place LCD overrides, Bootloader Guardrail (`0x00000..0x03FFF`) **PASS**. Full registry in [`docs/CAVES.md`](CAVES.md).

---

## 2. Latest Unmerged `dev` Stage (`v2.0.1` — Option A2 Tier 1 Stage 3 DSP Boot Overlay, `+232`w)
- **Tier 1 Flash Reclamation (`698 B` = `+232`w, Ceiling `3,892`w / `P:$0F33`):**
  - `T1_P1_KStatMain` (`0x15C5C..0x15E41`, `486 B` = `162`w) + `T1_P2_KStatDisp` (`0x159DE..0x15A1D`, `64 B` = `21`w; `0x159DC` live `rts` untouched) + `T1_P3_KStatTbl` (`0x10D0A..0x10D66`, `93 B` = `31`w) + `T1_P4_RamTest` (`0x0DD5E..0x0DD94`, `55 B` = `18`w; `0x0DD95` `"SEND MIDI OS ?"` untouched).
  - Cleanly ignores legacy A/K-Station (`0x40`/`0x41`) SysEx via `nop; nop` at `0x1592E` & `0x15934`; native X-Station (`0x42`, `0x15928 -> 0x15A1E`) and Tier 2 FX menus (`Comp_Level`/`Reverb_Level`/`Delay_Level`) remain 100% untouched.
- **Option A2 Single-Header Split-Feed H8S Loader (`68 B >= 0x10000`, `0`w DSP overhead):**
  - Hooks `0x149B0` (`bsr 0x132A6` right after stock `mov.l #0x0E00C, er4`) → `S3_Entry` (`0x132A6`, `12 B`) → `S3_Setup` (`0x1307E`, `10 B`) → `S3_Loop` (`0x15892` `Dead15892`, `30 B`) walking `S3_Tbl` (`0x12726`, `16 B` packed `(cnt8<<24)|addr24`) and calling stock TXDE-polled HI08 loop `0x14A58` verbatim.
  - Verified in H8/300H live-ROM emulator (`TXDE=ready` & `3-poll-stall`: all `3,879` words + header `(3879, P:$0000)` 100% word-for-word exact, `SP/ER5/ER6` preserved; SysEx `0x40`/`0x41` ignored, `0x42 -> 0x15A1E`) and Ghidra H8S disassembly (`0` invalid instructions).
- **4-Pocket Silicon Proof-of-Execution (`P:$0E4C..$0F26`, `219`w):**
  - Placed `voice_audio.inc` (`206`w) + `main_block_loop` (`13`w) at `org P:$0E4C`, spanning **all 4 Tier 1 pockets** (`162 + 21 + 31 + 5 = 219`w) so every rendered audio block proves end-to-end multi-pocket Stage 3 execution on silicon.

---

## 3. Active Hardware Verification Checklist (`dist/xstation_xos_v2.0.1.syx`) & Next Step
- [ ] Flash `dist/xstation_xos_v2.0.1.syx`: confirm `RCVE 2.0.01`, boot splash `X-OS 2.0.1`, Global `XStation XOS / 2.0.1`.
- [ ] Play polyphonic chords (Saw/SSAW7 + 24 dB Ladder + Ghost Release): clean audio proves all 4 Stage 3 pockets (`voice_audio.inc` + `main_block_loop` @ `P:$0E4C..$0F26`) streamed and executed cleanly at 0-wait.
- [ ] Engage Global Stereo Phaser, 4-Mode Distortion, 3-Band EQ, and verify native X-Station SysEx Patch Dump/Receive still works cleanly.
- **Next Step:** After hardware sign-off on `v2.0.1`, use the unlocked **`239`w** P-RAM headroom for the next synth/FX milestone on `dev` (or merge `v2.0.1` once approved).
