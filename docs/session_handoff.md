# Session Handoff — Novation X-Station X-OS `v1.4.6` (`dev`)

**Date:** 2026-12-23 | **Branch:** `dev` (pending physical hardware verification — do not merge to `main` yet)  
**Current `dev` Build:** `v1.4.6` (`dist/xstation_xos_v1.4.6.syx`, Grand Checksum **`0x039422991`**, SysEx Tag **`00 0c 06 00 00`** → flash screen **`RCVE 1.4.06`**, Global **`XStation XOS` / `1.4.6`**)  
**Last Hardware-Verified Baselines:** `dev`: `v1.4.5` (`563ea13`, `0x0393CBD4E`); `main` / `x-os`: `v1.3.1` (`0x0392F0143`, `RCVE 1.3.01`)

---

## 1. Resource & Guardrail Snapshot
- **DSP56367 P-RAM:** **`3,650 / 3,660` P-words (`99.7%`, `10`w Main Tail free)** — `src/` untouched since `v1.4.2`, `0` undecoded Ghidra words, `0` `lra` instructions.
- **Bootloader Guardrail (`0x00000..0x03FFF`):** **`PASS`** before & after `.syx` round-trip (`0` unauthorized bytes modified).
- **CGRAM Slots (`0x00..0x08`):** `0x02..0x04` (Stage 2), **`0x05` FREE**, `0x06..0x07` (Stage 4 Virus Battery), `0x08` (slot 0 alias, Stage 4 Lightning Bolt).
- **H8S Caves & Custom SRAM:** **`83 B`** immediately free verified tails (`48 B` Stage 2 + `18 B` Stage 4 + `17 B` V12) + **`134 B`** reclaimable unreachable bypassed-FX string pockets (`< 0x10000`); **`3 B`** boot-zeroed internal RAM used (`0xFFF408..0xFFF40A`, `~500+ B` free + `136 B` ext SRAM `0x17C06..0x17C8D`). Full registry in [`docs/CAVES.md`](CAVES.md).

---

## 2. Latest Stage — `v1.4.6` (Stage 4: Live Idle-Screen Telemetry + Synth-Mode FX Channel Lock)
- **Task A — Live Idle-Screen Telemetry (`12.5 Hz`, CGRAM `0x06..0x08`, `0` DSP changes):**
  - Updated `0x11897` in [`config/lcd_overrides.json`](../config/lcd_overrides.json) (`"SYNTH PROG   "` → **`"X-OS         "`**), placing `[Battery L][Battery R][Steal]` at Line 1 Cols `9..11` (`DDRAM 0x89..0x8B`) → **`X-OS     [BB][!] 000`** (zero collision with `000..299` patch numbers or 16-char Line 2 patch names).
  - Hooked `16 ms` (`62.5 Hz`) main-loop heartbeat at `0x17134` (`C8` `0x14EFA`) throttled by `N = 5` (`80 ms` = **`12.5 Hz`**) via `0x00FFF408`, polling DSP `Y_CPU_LOAD_LAST` (`Y:$053C`) over HI08 via stock `0x14BD2` (verified `0` ISRs touch HI08).
  - Procedural 8-level Virus-style `10×8` horizontal battery (`L0..L7`, `r4l / 14` → `~12.3%`/step, hitting `L6` at `BLK_GUARD_T1 = $5900` and `L7` at `>= $6200`) streamed to CGRAM `0x06..0x07` only when level changes; DDRAM `0x89..0x8B` refreshed each `80 ms` tick so patch changes recover cleanly.
  - Pop-up Lightning Bolt sprite (`Option S1`, `8 B` in `C5` tail `0x11BE6`, CGRAM `0x08`) latched for exact `5` ticks (**`400 ms`**) on either H8S 8-voice steal (`0x14748` → `NotAvail` tail `0x0AB70`) or DSP `vc_cpu_guard` (`Y_CPU_LOAD_LAST > $005900`).
  - 4-way Idle Guard (`@0x1F293 != 0`, `@0x190D8 == 0x4EC8`, `@0x19110 == 0`, `@0x1D2D5 == 0`) prevents any HI08/LCD activity during knob popups, FX menus, Global, or timed messages, invalidates `@0xFFF40A = 0x00` for instant 1-tick repaint on return, and keeps decaying `steal_hold` off-screen.
- **Task B — Boot-Default & Synth-Mode Lock FX Channel to Synth (Part 1, `@0x0001D288 == 0x29`):**
  - In-place inside dead `0x0A414..0x0A427`: forces `@0x0001B2B0 = 1` in Synth Mode so boot and Synth-Mode entry default to Synth FX (Part 1) with the physical **Input 2 / Synth LED** lit (`0x0A45E → 0x0B368`).
  - Guarded FX button table entries `0x0B406` (`1/2` → `0x0B9BC`) and `0x0B40C` (`1+2` → `0x0B9EE`) in `Comp4` tail (`0x0AA88..0x0AAA1`) to `rts` in Synth Mode while keeping Audio Interface / Controller templates (`!= 0x29`) 100% functional.
- **Verification (`PASS` on `build/verify_roundtrip_rom.bin`):**
  - **Ghidra H8S (`H8:BE:32:H8300`):** `169` instructions decoded across all 10 Stage 4 caves & 4 hooks, **`0` undecoded bytes**, balanced stacks.
  - **H8/300H Instruction Emulator (`7/7` Suites `PASS`):** All 15 CPU load / `L0..L7` / `$5900` vs `$5901` / reg+SP / CGRAM `0x02..0x05` isolation checks, `12.5 Hz` throttle & patch-change recovery, H8S voice-steal hook + exact `400 ms` hold, DSP guard trigger + decay, all 5 off-idle guards + instant 1-tick popup-return repaint, Task B Synth lock vs. non-Synth Audio Interface pass-through, and Stages 1–3 regressions.

## 3. Earlier Unmerged `dev` Stages (`v1.4.0..v1.4.5`, Hardware-Verified)
- **`v1.4.0`:** Permanent `0x00000..0x03FFF` bootloader guardrail + Sine/Saw `OSC_PW` "Character" morphs.
- **`v1.4.1` / `v1.4.3`:** Lossless 5-bit packed `10×8` CGRAM Osc Character glyphs across all 17 waveforms (`0..16`).
- **`v1.4.2`:** Analog RC-charge Attack & musical power-law Decay/Release envelopes (Env 1 & Env 2) + `-8w` P-RAM reclamation.
- **`v1.4.4` (Stage 2):** Dynamic Line 1 `"Osc 1/2/3 Character "` rename + live Distortion/Filter/ADSR CGRAM (`0x02..0x04`) & `BYP`/`OPEN` readouts.
- **`v1.4.5` (Stage 3):** True 2-page Distortion FX Menu (Page 1 `Dst Type`/`Dist Mix`, Page 2 `Compensation`/`Output Level` with automatic Menu LED) + Reverb `"no control"` cleanup.

---

## 4. Hardware Verification Checklist (`v1.4.6`) & Next Step
1. Flash **`dist/xstation_xos_v1.4.6.syx`** (`RCVE 1.4.06`, Global `XStation XOS` / `1.4.6`).
2. **Task B Boot & Lock:** Confirm unit boots directly to **Synth FX (Part 1)** with the Synth/Input 2 LED lit; press physical FX `1/2` and `1+2` buttons in Synth Mode → confirm locked on Part 1; switch to any Controller/Audio template → confirm `1/2` and `1+2` buttons still toggle Input 1/2/1+2 normally.
3. **Task A Live CPU Meter:** Confirm idle screen shows **`X-OS     [BB]  000`** with `L0` empty battery; hold 1..8 voices (especially SSAW7 + 24 dB NL + Dist) → confirm live smooth Virus battery fill `L0..L7` without flicker, and confirm switching patches repaints `[BB]` cleanly.
4. **Task A Voice-Steal & Guard Sprite:** Play 9+ notes (poly voice steal) and heavy Dual SSAW7 (`vc_cpu_guard`) → confirm Lightning Bolt pops up immediately to the right of the battery for ~400 ms and clears cleanly.
5. **Popup & Stage 2/3 Regression:** Turn Osc Character / Filter / ADSR / Dist knobs and open FX Distortion Page 1 & Page 2 (Menu LED ON) → confirm zero telemetry overwrite while popups/menus are open, and instant repaint on return to Idle.
- **Next Step:** After physical hardware sign-off on `v1.4.6`, consolidate `v1.4.0..v1.4.6` into `CHANGELOG.md`, merge `dev` → `main`, push `Cleanroom/` subtree to `x-os`, and publish matching `v1.4.6` standalone `.exe` & GitHub Release.
