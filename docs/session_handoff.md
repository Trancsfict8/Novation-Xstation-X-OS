# Session Handoff — Novation X-Station X-OS `v1.6.1` (`v1.6.0b` on `dev`)

**Date:** 2026-12-26 | **Current Branch:** `dev` (`v1.6.0b` 3-Slot Modulation Matrix + Amp Env Velocity Fix, pre-hardware test)  
**Last Hardware-Verified Release (`main` & `x-os`):** **`v1.5.2`** (`dist/xstation_xos_v1.5.2.syx`, Grand Checksum `0x039179519`, `RCVE 1.5.02`).  
**Last Hardware-Verified `dev` Baseline:** **`v1.6.0a`** (`v1.6.0`, `dist/xstation_xos_v1.6.0.syx`, Grand Checksum `0x0396AA254`, `RCVE 1.6.00`).  
**Current `dev` Candidate Build:** **`v1.6.1`** (`dist/xstation_xos_v1.6.1.syx`, Grand Checksum **`0x039A94B80`**, SysEx Tag **`00 0e 01 00 00`** → flash screen **`RCVE 1.6.01`**, Global **`XStation XOS` / `1.6.1`**, Boot Logo **`X-OS 1.6.1`**, `xos_patcher.py` byte-identical verified SHA-256 `4a7c68d9c7651efff334e3ee497ff44d0c8416ecee03171cb3627cedb27e4523`).

---

## 1. Resource & Guardrail Snapshot (`v1.6.0b` / `v1.6.1`)
- **DSP56367 P-RAM:** **`3,653 / 3,660` P-words (`99.8%`, `7`w Main Tail free)** — `0` undecoded Ghidra DSP words, `0` `lra` instructions. IVT1 = `60/60`w, IVT2 = `192/192`w.
- **DSP56300Emu 8-Voice Cycles:** 0 active slots (`X_MM_ANY=0`) = `11,423` ctrl + `34,668` audio (`46,091` tot); 3 active slots (`X_MM_ANY=1`) = `11,775` ctrl + `34,668` audio (`46,443` tot; **`+352` cyc across all 8 voices**, `+44` cyc/voice).
- **H8S/2320 Caves & Custom SRAM:** **`150 B`** remaining verified free cave reserve (**`48 B < 0x10000`** + **`102 B >= 0x10000`**); `0` undecoded Ghidra H8S instructions across all 13 new/modified ranges (`289` lines); **`6 B`** boot-zeroed internal RAM (`0xFFF408..0xFFF40D`). Full map in [`docs/CAVES.md`](CAVES.md).
- **Bootloader Guardrail (`0x00000..0x03FFF`):** **`PASS`** before & after `.syx` round-trip.
- **CGRAM Slots (`0x00..0x08`):** `0x02..0x04` (live Osc/Dist/Filter+Notch/ADSR/EQ graphics), `0x05` (Voice Stack), `0x06` (CPU Meter), **`0x07` FREE**, `0x08` (Lightning Bolt).

---

## 2. Implemented in `v1.6.0b` (`v1.6.1`, Emulation + Ghidra Verified, Pending Hardware Test)
1. **Amp Env Velocity Regression Fix + Raw Velocity Source:** Restored stock `0x134B4..0x134EF` (`VX_ENV1_PEAK` Amp Env Velocity) and replaced true bypassed `VX_ENV3_PEAK` (`0x13478..0x134B3`) with `s6_vel_send` (streams raw Note-On MIDI velocity `0..127` → `VX_VEL` @ `X:$006E + v*$64`).
2. **DSP56367 3-Slot Modulation Matrix (`fs/16`, `74`w net):**
   - Zero-page 10-word destination bus (`Y_MM_DST..Y_MM_DR` @ `Y:$0000..$0009`), zero-copy source bus (`Y_MM_SRCS` @ `Y:$0066..$006E`), HI08 block `X_MM_ANY` (`X:$050D`, fast-skip when all depths `== 0`) + 3×3 slots (`X:$050E..$0516`), and per-voice persistent state (`VS_MM_LFOR/LFOA/DR` @ `X_VSTATE+$26..$28`).
   - **8 Sources:** `LFO1`, `LFO2`, `LFO3` (raw pre-depth `y0` capture — active even at panel Depth=0), `ENV1`, `ENV2`, `VELO` (`VX_VEL`), `AFTT`, `MODW`.
   - **10 Destinations:** `0:OFF`, `1:CUT`, `2:RES`, `3:DRV`, `4:CHAR` (`OSC_PW` Osc 1–3), `5:PITC` (All-Osc Pitch `>>3`), `6:DETU` (Opposing Osc1 `+Δ`/Osc2 `-Δ`/Osc3 `0`), `7:LFRT` (LFO 1+2 Rate), `8:LFAM` (LFO 1+2 Amount, clamped `>=0` no inversion), `9:AMPD` (Amp Env 1 Decay/Release time, Env 2 untouched).
3. **H8S Front-Panel Mod Matrix UI (Synth Mode `@0x1D288 == 0x29` ONLY; 100% stock pass-through when `!= 0x29`):**
   - **`Select` (`0x0B51A`):** Enters `MM_DESC` (`0x0A6AE`) + blinks **Play/Synth LED** (`@0x1F292=1`, `@0x004730=0x00FA`; Play/Synth exits cleanly via stock `0x0D986`); inside Matrix cycles `M1→M2→M3→M1` (`@0xFFF40C`).
   - **`Bank/Page` (`MM_DESC+0x08`):** Cycles `*` cursor across `*SRC ↔ *DST ↔ *Depth` (`@0xFFF40D`).
   - **`Data/Value` (`MM_DESC+0x0A`):** Edits active field (`SRC 0..7` wrap, `DST 0..9` wrap, bipolar `Depth -64..+63` clamp, displays **`Depth: OFF`** at `0`).
   - **`Control` knob (`0x0B60A`):** Always-active Live Quick-Depth (`-64..+63`, pot center `64=OFF`) for active slot — in-place inside Matrix (cursor untouched), or clean temporary popup from Idle (`M1: ENV2 -> DETU` / ` Depth: +36` or `OFF`, `LCD_CLR_L2`, `[C][V]` cache invalidation, Play/Synth LED unlatched).
   - **Normal Synth knobs & `WRITE`:** Normal knobs pop up & auto-return to Matrix (`0x080F6 → mm_popup_ret`); `WRITE` (`0x6658`) saves all 6 verified-clean 7-bit SysEx-safe patch bytes (`0x7C/0x8B`, `0xD0/0x47`, `0x5F/0x60`; `0x00` in Init & 100/100 presets).
- *Earlier unmerged `dev` baseline (`v1.6.0a`, hardware-verified):* Noise LFO (`NOISE` Shape 31), Colored Noise Env 2 sweep, `MenuBtn 2` Filter Model/Overdrive Type + `12 dB Notch`, redesigned `Waves 12..16` + auto-generated glyphs.

---

## 3. Hardware Verification Checklist (`dist/xstation_xos_v1.6.1.syx`) & Next Step
- Flash **`dist/xstation_xos_v1.6.1.syx`** (`RCVE 1.6.01`, Global `XStation XOS / 1.6.1`), then verify on physical X-Station:
  1. **Amp Env Velocity fix:** Confirm Amp Env Velocity (`patch[0x3D]`) responds cleanly to soft/hard hits again.
  2. **Matrix UX:** `Select` enters Matrix + Play/Synth LED blinks + cycles `M1→M2→M3→M1`; `Play/Synth` exits cleanly; `Bank/Page` moves `*SRC`/`*DST`/`*Depth`; `Data/Value` edits & shows `Depth: OFF` at `0`; normal Synth knob pops up & auto-returns; `WRITE` saves/recalls slots across power cycle.
  3. **`Control` Live Quick-Depth:** Sweeps active slot's depth live both inside Matrix and from Idle (`M1: SRC -> DST` / `Depth: ±XX` or `OFF`, zero bleed over `Init Program`, `[C][V]` repaints cleanly, Play/Synth LED stays off); `Level` knob 100% stock; non-Synth templates (`!= 0x29`) 100% stock pass-through.
  4. **Audio Matrix Check:** Spot-check all 8 sources (incl. `LFO3` with panel Depth=0 and `VELO`) and all 10 destinations (incl. `DETU`, `LFRT`, `LFAM`, `AMPD`).
- **After hardware sign-off:** Consolidate `v1.6.0a + v1.6.0b` into `CHANGELOG.md`, merge `dev → main`, push `Cleanroom/` subtree split to `x-os`, build `X-Station-XOS-Patcher_v1.6.1.exe`, and publish GitHub Release per [`docs/RULES.md`](RULES.md).
