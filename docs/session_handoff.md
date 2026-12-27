# Session Handoff — Novation X-Station X-OS `v1.6.2` (`v1.6.0b` Final Polish on `dev`)

**Date:** 2026-12-27 | **Current Branch:** `dev` (`v1.6.0b` Mod Matrix + LFO 3 `OFF` + Split Exp `L1RT`/`L2RT`, pre-hardware test)  
**Last Hardware-Verified Release (`main` & `x-os`):** **`v1.5.2`** (`dist/xstation_xos_v1.5.2.syx`, Grand Checksum `0x039179519`, `RCVE 1.5.02`).  
**Last Hardware-Verified `dev` Baseline:** **`v1.6.0a`** (`v1.6.0`) + **`v1.6.1`** (`e80aace`, Mod Matrix hardware test).  
**Current `dev` Candidate Build:** **`v1.6.2`** (`dist/xstation_xos_v1.6.2.syx`, Grand Checksum **`0x03995FB52`**, SysEx Tag **`00 0e 02 00 00`** → flash screen **`RCVE 1.6.02`**, Global **`XStation XOS` / `1.6.2`**, Boot Logo **`X-OS 1.6.2`**, `xos_patcher.py` byte-identical SHA-256 `dd6b4690eeeee01b2a88c6f78cab8edff108a1e279cfc7df4f506cbe17dbfcf1`).

---

## 1. Resource & Guardrail Snapshot (`v1.6.2`)
- **DSP56367 P-RAM:** **`3,652 / 3,660` P-words (`99.8%`, `8`w Main Tail free)** — `0` undecoded Ghidra DSP words, `0` `lra` instructions. IVT1 = `60/60`w, IVT2 = `192/192`w.
- **DSP56300Emu 8-Voice Cycles:** 0 active slots (`X_MM_ANY=0`) = `11,671` ctrl + `34,668` audio (`46,339` tot); 3 active slots (incl. exp `L1RT`) = `12,351` ctrl + `34,668` audio (`47,019` tot; **`+680` ctrl cyc across all 8 voices**, `+85` cyc/voice).
- **H8S/2320 Caves & Custom SRAM:** **`142 B`** remaining verified free cave reserve (**`44 B < 0x10000`** + **`98 B >= 0x10000`**); `0` undecoded Ghidra H8S instructions (`317` lines); **`6 B`** boot-zeroed internal RAM (`0xFFF408..0xFFF40D`). Full map in [`docs/CAVES.md`](CAVES.md).
- **Bootloader Guardrail (`0x00000..0x03FFF`):** **`PASS`** before & after `.syx` round-trip.
- **CGRAM Slots (`0x00..0x08`):** `0x02..0x04` (live Osc/Dist/Filter+Notch/ADSR/EQ graphics), `0x05` (Voice Stack), `0x06` (CPU Meter), **`0x07` FREE**, `0x08` (Lightning Bolt).

---

## 2. Implemented in `v1.6.2` (Emulation + Ghidra Verified, Pending Hardware Test)
1. **LFO 3 Panel Destination Override (`Dest = 7: OFF`, `0` DSP words, `+4 B` H8S):**
   - Added `"OFF\0"` (`Dest = 7`) to `STAGE6_STRINGS_BLOB` (`S6_Env3_Str_Fx`), bumped `s6_lfo_btn` (`0..7 → 0`) and `s6_lfo3_send` (`> 7` clamp) while keeping `0..6` 100% preset-compatible.
   - Reuses existing `cmp #$06,b; jgt <cub_lfo3_dn` in `voice_ctrl.inc` (`0` DSP words): zeroes all 7 panel destinations (`Y:$0034..$003A`) even at `X_LFO3_DEPTH = 127` while `Y_MM_LFO3` still outputs full-scale raw LFO 3 to the Mod Matrix.
2. **Split Mod Matrix `L1RT` / `L2RT` + Exponential Rate Scaling (`0..10` = 11 Destinations):**
   - Expanded destination bus to 11 zero-page words (`Y:$0000..$000A`: `0:OFF`, `1:CUT`, `2:RES`, `3:DRV`, `4:CHAR`, `5:PITC`, `6:DETU`, **`7:L1RT`**, **`8:L2RT`**, `9:LFAM`, `10:AMPD`) and `X_VSTATE+$26..$29` (`VS_MM_LFO1R/LFO2R/LFOA/DR`).
   - Relocated `"NOTCH    \0"` (`10 B`) to `Dead04FB0` (`0x04FB0`) to fit `11×4` `MM_DST_NAMES` in `S7_DelayP1_NotchStr` (`74/82 B`), bumped `mm_hi08_send`/`mm_draw_common`/`mm_enc_turn` bounds to `0..10`.
   - Replaced linear LFO rate mod in `vc_lfo_step` with independent `L1RT` (`x1=$01`) / `L2RT` (`x1=$08`) **exponential scaling** (`2^(11*mod)` via `vc_exp_lut`, `±5.41` oct = `42.7×` @ bipolar LFO `±0.492`, driving knob `64` → exact knob `127` max `$0AAA00` and slowing smoothly to `1/42.7×` without stalling at `0 Hz`).
   - Bit-exact P-word compaction (`hw_init.inc` `-3w`, `fx_dist.inc` `-2w`, `osc_engine.inc` `-4w`, `voice_ctrl.inc` contiguous `MW/AT/BR` `DO #$03` + `4f` Mixer walk): nets **`8`w P-RAM free** (`3,652 / 3,660`).
- *Earlier unmerged `dev` stages:* **`v1.6.1`** (3-Slot Mod Matrix UI/HI08/6 patch bytes `0x7C/0x8B`, `0xD0/0x47`, `0x5F/0x60`, `VX_ENV1_PEAK` Amp Env Velocity fix + `VX_VEL`), **`v1.6.0a`** (Noise LFO, Colored Noise Env 2, `MenuBtn 2` Filter Model/OD + `12 dB Notch`, intense `Waves 12..16`).

---

## 3. Hardware Verification Checklist (`dist/xstation_xos_v1.6.2.syx`) & Next Step
- Flash **`dist/xstation_xos_v1.6.2.syx`** (`RCVE 1.6.02`), then confirm on physical X-Station:
  1. **LFO 3 `Dest = OFF`:** Cycle LFO 3 Dest `0..7 → 0`, verify `"OFF"` on LCD, confirm `X_LFO3_DEPTH = 127` produces zero panel modulation while `LFO3 -> CUT` in Mod Matrix modulates at full scale, and verify `WRITE` save/recall.
  2. **Split Exp `L1RT` & `L2RT`:** Route `LFO2 -> L1RT` at `+63` with LFO 1 Rate = `64` (sweeps cleanly up to full `127` speed on peaks and slows smoothly without stalling on troughs while LFO 2 stays steady); test `LFO1 -> L2RT`, self-FM (`LFO1 -> L1RT`), and shifted `LFAM` / `AMPD`.
  3. **Quick Sanity Check:** Confirm Filter `NOTCH` still displays `"NOTCH    "` cleanly.
- **After hardware sign-off:** Consolidate `v1.6.0a + v1.6.0b` (`v1.6.2`) into `CHANGELOG.md`, merge `dev → main`, push `Cleanroom/` subtree split to `x-os`, build `X-Station-XOS-Patcher_v1.6.2.exe`, and publish GitHub Release per [`docs/RULES.md`](RULES.md).
