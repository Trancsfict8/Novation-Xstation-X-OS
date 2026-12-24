# Session Handoff — Novation X-Station X-OS v1.4.5 (Dev Build — Pending Hardware Verification)

**Date:** 2026-12-23  
**Status:** **`dev` STAGE-VERIFIED — PENDING PHYSICAL HARDWARE VERIFICATION (DO NOT MERGE TO `main` YET)**  
**Current `dev` Test Build:** `v1.4.5` (`dist/xstation_xos_v1.4.5.syx`, Grand Checksum **`0x0393CBD4E`**, SysEx Tag **`00 0c 05 00 00`** → hardware flash screen **`RCVE 1.4.05`**, Global screen **`XStation XOS` / `1.4.5`**)  
**Last Hardware-Verified Builds:** `v1.4.4` (`dev`, commit `b53118f`, Grand Checksum `0x039384A23`); `v1.3.1` (`main` / `x-os`, Grand Checksum `0x0392F0143`, SysEx Tag `00 0b 01 00 00` → `RCVE 1.3.01`)

---

## 0. v1.4.5 Update (`dev` — Stage 3: True 2-Page Distortion FX Menu + Automatic Physical Menu LED Indicator)
- **Zero DSP56367 Changes:** `src/` 100% untouched — DSP P-RAM remains **`3,650 / 3,660` P-words (`99.7%`, `10`w Main Tail free)**; existing HI08 IDs (`X:$04EB`, `X:$04ED`, `X:$04F1`, `X:$04FE`, `X:$0500`, `X:$050C`) and Synth Patch mapping table `0x118C8` 100% intact for native preset save/recall.
- **Bootloader & Stage 2 Guardrails Preserved:** `0x00000..0x03FFF` bootloader untouched (`PASS` before & after `.syx` round-trip), CGRAM `0x05..0x08` untouched for Stage 4, and all Stage 2 (`v1.4.4`) Line 1/Line 2 CGRAM hooks untouched.
- **Stage 3 Implementation (Option C + Dedicated Strings — Pure FX Data-Table + Standard 14 B `on_enter` Trampoline, `0` H8S Engine/LED Hooks):**
  1. **FX Level Knob (`0x0AABC`, always active):** **`Distort Level:`** (`FX[+0x2A]` ↔ `Patch[0x61]` `0x185D7` → `X:$04EB`).
  2. **Distortion Page 1 — Quick-Edit (`0x0AAFE..0x0AB23`, Menu LED OFF):** Updated in-place to Line 1 **`Dst Type:`** (`0x0AA70`, `FX[+0x0B]` ↔ `Patch[0xE5]` `0x1865B` → `X:$050C`, `draw=0xA6F8`, `knob=0xA716`) and Line 2 **`Dist Mix    :`** (`0x0AA7A`, `FX[+0x0A]` ↔ `Patch[0x6B]` `0x185E1` → `X:$04FE`, `draw=0xB086`, `knob=0xAF44`), with `next_page` (`0x0AB02`) linked to **`0x0AB3C`** (populating `@0x00017C98` via stock `0x0A578`).
  3. **Distortion Page 2 — Menu (`0x0AB3C..0x0AB6F`, `52/62 B` in 0-XREF dead `NotAvail` cave, Menu LED ON):** Pressing the physical FX **`MENU`** button (`0x0BAA2`) enters `0x0AB3C` and automatically lights the physical **Menu LED** via stock SRAM LED struct `@0x0000B28E` (`@0x00017A4B` bit 6, `@0x00017CB0 = 1`), latching Line 1 **`Compensation:`** (`0x0AAE2`, `FX[+0x2B]` ↔ `Patch[0x63]` → `X:$04ED`) and Line 2 **`Output Level:`** (`0x0AAF0`, `FX[+0x2C]` ↔ `Patch[0xD2]` → `X:$04F1`, `-12..+12 dB`). Its 14 B `on_enter` trampoline at `0x0AB62` (`bsr 0x0000A3D8; mov.l #0x0000AB50, er6; bra 0x0000A5F2`) saves `@0x00017CA2 = 0xAB3C` so turning **`Distort Level`** pops up and returns cleanly to Page 2 with the Menu LED still ON. Exiting via **`MENU`**, switching to EQ/Reverb, or turning any Synth knob automatically turns the Menu LED OFF.
  4. **Dedicated Distortion Strings & Reverb Cleanup:** Placed dedicated `"Dst Type:\0Dist Mix    :\0"` (`24 B`) in orphaned 0-external-XREF `Comp4` dead space (`0x0AA70..0x0AA87`) and relabeled bypassed Reverb (`0x0A67A`/`0x0A6AE`/`0x0A6B8`) in `config/lcd_overrides.json` to **`no control`** / **`no ctrl`** so all 4 bypassed FX blocks read consistently.
- **Remaining Verified Cave Reserve for Stage 4 (`~242 B` total untouched):**
  - `C8` (`0x14EFA..0x14F2B`): **`48 B`** completely untouched
  - Stage 2 spare tails (`C3/C4/C5/C6/C7/C9+/C11b/C12/C13/Rev2Dist`): **`56 B`** untouched
  - `NotAvail` tail (`0x0AB70..0x0AB79`): **`10 B`** untouched
  - `Comp3+4` remaining (`0x0AA14..0x0AA6F` + `0x0AA88..0x0AAAB`, `< 0x10000`): **`128 B`** (`88 B` outside `lcd_overrides.json` strings) + additional audited dead ROM caves.
- **Verification (All `PASS` on `build/verify_roundtrip_rom.bin`):**
  - **Bootloader Guardrail:** `PASS` before & after `.syx` round-trip (`0` bytes modified in `0x00000..0x03FFF` outside `0x001B8..0x001B9` & Global LCD).
  - **Ghidra H8S Disassembly (`H8:BE:32:H8300`):** `245` instructions, **`0` undecoded `db` bytes** across Stage 3 (`0x0AB28..0x0AB3C`, `0x0AB62..0x0AB70`) and Stage 2 hook sites (`0x049E6`, `0x04B8E`, `0x14310`, `0x13F42..0x141B0`).
  - **Ghidra DSP56367 Disassembly (`helloworld_verified.asm`):** `3,650 / 3,660` words, `0` `lra` instructions (identical to `v1.4.4`).
  - **H8/300H Instruction Emulator (`12/12` End-to-End Suites `PASS`):** FX Select Distortion (`@17C92=0xAABC`, `@17C94=0xAAFE`, `@17C98=0xAB3C`), Page 1 Quick-Edit (`Dst Type` 0..5 & `Dist Mix` 0..127, Menu LED OFF), `MENU` entry to Page 2 (`Compensation` & `Output Level` `-12..+12 dB`, Menu LED `@0xB28E=1`, `@0x17A4B` bit 6 set, `0x0052E` SPI TX), Page 2 latching (no auto-return), `Distort Level` knob popup & return-to-Page-2 via `@0x17CA2`, Page Up/Down clean no-op, all 4 Menu-OFF exit paths (2nd `MENU` press, switch to EQ, switch to Reverb + `"no control"`/`"no ctrl"`, Synth knob touch `0x07278`), native Patch Save (`0x17070`) & Recall (`0x16F54`) bit-exact round-trip, and Stage 2 (`0x049E6` + `0x04B8E`) regression checks.

## 0a. v1.4.4 Update (`dev` — Stage 2 H8S UI Hooks: Line 1 `Character` Rename + Live Distortion / Filter / ADSR CGRAM Graphics & Smart Readouts — Hardware-Verified)
- **Zero DSP56367 Changes:** `src/` 100% untouched — DSP P-RAM remains **`3,650 / 3,660` P-words (`99.7%`, `10`w Main Tail free)**, identical to `v1.4.2`/`v1.4.3`.
- **Escape-Safe CGRAM Budget:** Strictly uses CGRAM slots **`0x02..0x04`** (`0x05..0x08` untouched and reserved for Stage 4 Idle Telemetry).
- **Stage 2 Features Implemented (All Display-Only H8S/2320 Hooks, Bootloader `0x00000..0x03FFF` 100% Untouched):**
  1. **Dynamic Line 1 `"Osc 1/2/3 Character "` Rename (`0x049E6` → `C12` `0x14310`):** Replaces Template 42's `"Osc X Manual PW "` on Line 1 strictly when `@0x0001D288 == 0x29` (Synth Mode) and `CC ∈ {45, 53, 61}` (`0x2D/0x35/0x3D`); all other 253 CCs, non-CC controls, and non-Synth templates pass directly through to `0x00007B62` with `r1l = 0x10` and `er0..er7`/stack untouched.
  2. **Distortion Transfer Curves (`10×8`, CGRAM `0x02..0x03`) + Smart `BYP` (`CC 90/91/25`):** On `Distort Level` (`0x5A`), `Dist Mix` (`0x5B`), or `Dst Level` (`0x19`), unpacks the active `Dst Type` (`@0x0001865B`: `0=Tube`, `1=H-Clip`, `2=Rectif`, `3=SRR`, `4..5→Tube`) from `40 B` 5-bit packed curves in `C6` and appends **` BYP`** whenever bypassed (matching `fx_dist.inc`: `live_val == 0`, or turning `Dist Mix > 0` with both `DistortLvl == 0 && DstLvl == 0`, or turning drive `> 0` with `DistMix == 0`), or `"     "` to clear stale `BYP`.
  3. **Live Procedural Filter Response (`10×8`, CGRAM `0x02..0x03`) + Smart `OPEN` (`CC 104/105/106`):** On `Overdrive` (`0x68`), `Cutoff` (`0x69`), or `Resonance` (`0x6A`), reads live Filter Type (`@0x00018602`: `0=LP, 1=BP, 2=HP`), Cutoff (`@0x000185A4`), Resonance (`@0x000185A2`), and Overdrive (`@0x000185A1`) with live-knob substitution, renders a connected 10×8 frequency-response curve, and appends **` OPEN`** iff `LP && Cut==127 && Res==0 && Drive==0` (matching DSP Wide-Open LP Bypass), or `"     "` otherwise.
  4. **Live Procedural ADSR Contour (`15×8`, CGRAM `0x02..0x04`) (`CC 108..111`, `114..117`):** On Amp Env (Env 1: `@0x000185B4..0x000185B7`) or Mod/Filter Env (Env 2: odd-aligned `@0x000185B9..0x000185BC`, alignment-safe byte reads), renders a connected 5-segment 15×8 ADSR contour reflecting all 4 live A/D/S/R values.
  5. **All-17-Wave Osc Character Glyphs (`v1.4.3`) & Pan Spread (`0 -Spread Mode-`) Preserved 100%.**
- **Verified Cave Usage Summary (`0` External XREFs, All Outside `0x00000..0x03FFF`):**
  - `C1` (`0x13D8A..0x13F2B`, Bypassed Chorus): Waves `0..7` (`400 B`) + `" OPEN\0"` / `"     \0"` / `"\x04\0"` (`14 B`) = **`414 / 414 B`** (`0 B` spare)
  - `C3` (`0x13AE2..0x13C1B`, Bypassed Comp): Waves `8..13` = **`300 / 310 B`** (`10 B` spare)
  - `C5` (`0x11B4C..0x11BED`, Bypassed WT Boot): Waves `14..16` = **`150 / 158 B`** (`8 B` spare)
  - `C6` (`0x11C1C..0x11C49`, Dead WT Helper): 4 Dist curves (`40 B`) + `" BYP\0"` (`5 B`) = **`45 / 46 B`** (`1 B` spare)
  - `RevTbl` + `Rev2Dist` (`0x0DEF6..0x0DF0D` `24 B` + `0x13F42..0x13F9D` **`92 / 94 B`**): Bit-exact 2-word `0x4C4` (`X_DIST_DECAY`) + `0x4D0` (`X_DIST_TYPE`) HI08 sender (`2 B` spare)
  - `C2+` (`0x13F9E..0x141AF`, Freed Reverb+Delay): Main `0x04B8E` dispatcher + Osc 0..16 + Dist(`BYP`) + `unpack_10x8` + `proc_enter`/`proc_finish` + `append_2c_tag` = **`530 / 530 B`** (`0 B` spare)
  - `C13` (`0x1389C..0x13947`, Dead 0-XREF fn): `do_filter` = **`168 / 172 B`** (`4 B` spare)
  - `C9+` (`0x0DF0E..0x0DFA1`, Freed Rev/Delay tables): `do_adsr` = **`144 / 148 B`** (`4 B` spare)
  - `C4` (`0x13C8E..0x13D0D`, Bypassed EQ-MW `0x4B2..0x4B4`): `draw_seg` + `plot_vline` = **`120 / 124 B`** (`4 B` spare)
  - `C12` (`0x14310..0x1436F`, Dead 0-XREF fn): Line 1 `0x049E6` hook = **`90 / 96 B`** (`6 B` spare)
  - `C7` (`0x0DDFA..0x0DE41`, Freed WT table): `plot_px` + `shr5_r0l`/`shr4_r0l` = **`66 / 72 B`** (`6 B` spare)
  - `C11b` (`0x1424C..0x14265`, Freed `isqrt`): `"Osc  Character "` = **`15 / 26 B`** (`11 B` spare)
  - **Untouched Reserve for Stages 3–4:** `C8` (`0x14EFA..0x14F2B`, **`48 B`** completely untouched) + **`56 B`** spare tails + additional audited dead ROM caves.
- **Verification (All `PASS` on `build/verify_roundtrip_rom.bin`):**
  - **Bootloader Guardrail:** `PASS` before & after `.syx` round-trip (`0` bytes modified in `0x00000..0x03FFF` outside `0x001B8..0x001B9` & Global LCD).
  - **Ghidra H8S Disassembly (`H8:BE:32:H8300`):** **`459` instructions, `0` undecoded bytes** across all 12 patched ranges; exact branch targets and balanced stack verified.
  - **Ghidra DSP56367 Disassembly (`helloworld_verified.asm`):** `3,650 / 3,660` words, `0` undecoded words, `0` `lra` instructions.
  - **Exhaustive H8/300H Instruction Emulator (`11,719` runs):**
    - `6,528` Osc 1..3 × Waves `0..16` × `0..127` (`PASS`)
    - `576` Distortion `CC 90/91/25` × 6 `Dst Types` × active/`BYP` matrix (`PASS`, Sanity Check #1)
    - `810` Filter `CC 104/105/106` × LP/BP/HP × Cutoff/Res/Drive + `OPEN` (`PASS`)
    - `1,250` ADSR Env 1 & Env 2 (odd `0x185B9`) 15×8 renders (`PASS`)
    - `261` Line 1 `0x049E6` checks (`3` exact matches + `258` strict pass-throughs with `r1l = 0x10` & `er0..er7`/stack preserved, `PASS`, Sanity Check #2)
    - `2,048` `Rev2Dist` runs (`0x4C4` + `0x4D0` 100% bit-exact vs `stock_rom.bin` across 44.1/48 kHz & all types/decays, `PASS`)
    - `246` Line 2 pass-through guards (all 239 unhooked CCs, non-Synth templates, V12 Spread Mode `0x10C79`, non-CC, wave > 16, `PASS`).

## 0a. v1.4.3 Update (`dev` — All-17-Wave Live 10×8 CGRAM Wave-Shape Glyphs with Lossless 5-Bit Packing)
- **Zero DSP56367 Changes:** `src/` 100% untouched — DSP P-RAM remains **`3,650 / 3,660` P-words (`99.7%`, `10`w Main Tail free)**, identical to `v1.4.2`.
- **Full 17-Waveform Coverage (`Waves 0..16`, 85 Frames × 5 Character Stages):**
  - **Waves `0..3` (Sine, Tri, Saw, Pulse):** Preserved existing Stage 1 5-stage morph bitmaps.
  - **Waves `4..7` (White / HP / BP / HBP Colored Noise):** 5-stage full-band speckle (White) and sweeping filter-response / air-shelf icons (HP, BP, HBP) tracking cutoff left → right.
  - **Wave `8` (`SSAW7`):** 5-stage JP-8000 detune comb bars fanning from tight `0%` center unison stack to full 10-column spread fan.
  - **Wave `9` (`VIRUS SAW`):** 5-stage dual-saw beat separation (`0px` tight lock → `180°` dual saw).
  - **Wave `10` (`WAVEFOLD`) & Wave `11` (`THRU-Z FM`):** 5-stage Buchla wavefolder (`0..3` folds) and 2:1 TZFM carrier morph (sine → pinch → double-lobe → metallic ripples).
  - **Waves `12..16` (`WT:GLASS`, `WT:VOCAL`, `WT:BRASS`, `WT:METAL`, `WT:ACID`):** Data-driven 5-stage bitmaps (`u = 0.05, 0.275, 0.50, 0.725, 0.95`) generated directly from `p_wt_recipes` in `src/inc/osc_engine.inc`.
- **Lossless 5-Bit CGRAM Packing (`10 B/frame` = `850 B` total, saving `510 B` over uncompressed `1,360 B`) & Verified ROM Caves (`0` external XREFs, bootloader `0x00000..0x03FFF` untouched):**
  - **Hook Site (`0x04B8E..0x04B91`):** `bsr 0x00007B6C` → `jsr @0x00014060` (tail-calling `jmp @0x00007B6C`).
  - **Cave 2 Expanded (`0x1405C..0x141AF`, Bypassed Reverb Out `0x4D3..0x4D5` + Delay `0x4D6..0x4DD`, `336 B` usable):** `0x1405C: bra 0x000141B0`; **`0x14060..0x14175` (`278/336 B`, `58 B` spare)** = H8/300H 3-bank dispatcher + alignment-safe byte-loaded 40-bit `shlr.b`/`rotxr.l` 5-bit CGRAM unpacker + explicit `jsr @0x00006E60` DDRAM Line 2 Col 0 restore (guard `wave <= 16`).
  - **Cave 1 (`0x13D8A..0x13F2B`, Bypassed Chorus/Phaser, `414 B` usable):** `0x13D8A: bra 0x00013F2C`; **`0x13D8E..0x13F1D` (`400/414 B`, `14 B` spare)** = Waves `0..7` (`40 × 10 B`).
  - **Cave 3 (`0x13AE2..0x13C1B`, Bypassed Compressor, `310 B` usable):** `0x13AE2: bra 0x00013C1C`; **`0x13AE6..0x13C11` (`300/310 B`, `10 B` spare)** = Waves `8..13` (`30 × 10 B`).
  - **Cave 5 (`0x11B4C..0x11BED`, Bypassed Stock 9-Block Flash WT Boot Uploader, `158 B` usable):** `0x11B4C: bra 0x00011BEE` *(ignored by Cleanroom `hi08.inc`, which immediately exits `wt_wait_cmd` on `$FFFFFF` — also speeds up power-on boot!)*; **`0x11B50..0x11BE5` (`150/158 B`, `8 B` spare)** = Waves `14..16` (`15 × 10 B`).
  - **Verified Remaining Cave Reserve for Stages 2–4 (`~635 B` free):** Untouched caves `C4` (`0x13C8E..0x13D0D`, `124 B`), `C6` (`0x11C1C..0x11C49`, `46 B`), `C7` (`0x0DDFA..0x0DE41`, `72 B`), `C8` (`0x14EFA..0x14F2B`, `48 B`), `C9` (`0x0DF6E..0x0DFA1`, `52 B`), `C10` (`0x13F42..0x13F6F`, `42 B`), `C11` (`0x13FC4..0x13FEB` + `0x1424C..0x14265`, `62 B`), `C12` (`0x14310..0x1436F`, `96 B`) = **`542 B`** untouched + **`90 B`** spare tails in `C1/C2/C3/C5`.
- **Verification:**
  - **Bootloader Guardrail:** `PASS` before & after `.syx` round-trip (`0` bytes modified in `0x00000..0x03FFF` outside `0x001B8..0x001B9` & Global LCD).
  - **Ghidra H8S Disassembly (`H8:BE:32:H8300` on `verify_roundtrip_rom.bin`):** `0` invalid/undecoded `db` bytes across `0x04B8E`, `0x11B4C`, `0x13AE2`, `0x13D8A`, and `0x1405C..0x14175`; all branch targets and push/pop depths verified exact.
  - **Exhaustive H8/300H Instruction Emulator:** `PASS` across all **6,528** Osc 1/2/3 × Wave `0..16` × Character `0..127` glyph renders (100% bit-exact 16-byte CGRAM output + DDRAM restore + LCD string) and **261** pass-through guards (all 253 non-PW CCs, non-Synth templates, V12 Spread Mode ROM ptr `0x10C79`, non-CC controls, wave `> 16`), with 100% exact `er0..er7` & stack preservation.

## 0a. v1.4.2 Update (`dev` — Analog RC-Attack & Musical Power-Law Decay/Release Envelopes for Env 1 & Env 2)
- **Root Cause Diagnosed (`stock_rom.bin` + `voice_ctrl.inc`):**
  - Stock H8S sends pre-mapped exponential Decay/Release rates spanning **13.21 octaves (`9,475:1`)** shifted **`3.03×` faster** than Attack (`0x46E8` vs `0x4082`), compressing `0..44` (bottom 35% of knob travel) into sub-35 ms clicks, squeezing the entire `50 ms – 1.6 s` musical pluck sweet spot into `48..96` (38% travel, `3.25×` per 16 ticks), and exploding `96..127` to `1.6 s – 14.5 s` (`28.5 s` to `-40 dB`, flat-topping Filter Cutoff at 19.8 kHz for up to 1–2 s).
  - Secondary DSP bugs fixed: linear Attack could stall at 0 on ultra-low velocity (`peak * atk < 2^23`), Sustain-Up could stall below target, and idle-voice early exit left `VY_ENV2_LVL` frozen non-zero after short Amp Release.
- **DSP56367 Envelope Redesign (`src/inc/voice_ctrl.inc`, `+32w` net in `voice_ctrl.inc`, **`-8w` net overall** after bit-exact 1-word cleanups):**
  1. **Shared `14w` Power-Law Rate Remapper (`vc_remap_rate`):** Uses `clb + normf + sub 0.5 + mpy 0.78125 (#<$64) + add bias` tail-calling existing `vc_exp_lut` (`Y_EXP_LUT`, zero extra LUTs, `rate == 0` guard) to compress H8S's 13.2-oct rate onto a smooth **`10.3`-octave (`~1,400:1`)** analog knob curve (`2.4×` per 16 ticks, preserving 44.1/48 kHz SR compensation within `< 2%`).
  2. **Unified 1-Pole Analog Envelope Engine (`vc_env_step`, Env 1 & Env 2):**
     - **Analog RC-Charge Attack (`bias = #<$6E`):** Exponential charge toward `1.25 × peak` overshoot target (`half_tgt = 0.625 * peak` in Q22) for punchy rise and rounded knee into Decay, with a razor-sharp fast-attack bypass for `Atk 0..2` (`jset #$16, a1` → **`0.33 ms` @ Atk 0**, **`0.67 ms` @ Atk 1..2**), smooth pickup on retrigger, **`227 ms` @ 64**, **`8.06 s` @ 127**.
     - **Musical Exponential Decay & Release (`bias = #<$67`):** **`6.3 ms` @ 0**, **`16.3 ms` @ 16**, **`40.7 ms` @ 32**, **`101 ms` @ 48**, **`251 ms` @ 64** (`t50% = 76 ms`), **`620 ms` @ 80**, **`1.53 s` @ 96**, **`3.79 s` @ 112**, **`8.84 s` @ 127** (`17.5 s` to `-40 dB`) — placing `6 ms – 1.53 s` across 75% of knob travel!
     - **Zero Q23 Stalling Everywhere:** Hardware-saturated 24-bit step check (`move b, x0; move x0, b; tst b`) applies a `+1 LSB` anti-stall floor on upward truncation (low-velocity Attack down to `0.4%` peak & Sustain-Up at `Dec = 127`) while exact 56-bit `diff = (half_tgt << 1) - cur` guarantees exact `$000000` arrival on Release.
  3. **Idle-Voice `VY_ENV2_LVL` Reset:** Clears `VY_ENV2_LVL` alongside `VS_FILT_S1..S4` when a voice reaches silence so recycled voices never inherit a frozen Env 2 level.
  4. **Bit-Exact 1-Word Immediate & Pipeline Cleanups (`-40w` across `voice_ctrl.inc`, `osc_engine.inc`, `filter_zdf.inc`, `voice_audio.inc`, `fx_dist.inc`, `audio_io.inc`; `hw_init.inc` & bootloader 100% untouched):** Converted 31× `#>$XX0000` → 1-word `#<$XX`, 3× `n0/n2` short immediates, `and #$0f,a` / `cmp #$20,a` / `add #$30,a`, hoisted `vc_pan_gains` `$7FFFFF`, derived `atk_mask = gate_mask >> 3`, and removed redundant `tst a` / excess `nop`s before `DO`.
- **Verification & P-RAM Footprint:**
  - **P-RAM:** **`3,650 / 3,660` P-words (`99.7%`, `10`w Main Tail free — gained `+8w` over `v1.4.1`!)**, **`0` undecoded Ghidra words**, **`0` `lra` instructions**.
  - **Bootloader Guardrail:** `PASS` before & after `.syx` round-trip (`0` bytes touched in `0x00000..0x03FFF` outside `0x001B8..0x001B9` & Global LCD).
  - **`test_asm56367.py` & `dsp_sim.py --check`:** `PASS` (including new Section 8 envelope suite).
  - **`DSP56300Emu` Machine-Code Verification & 8-Voice Benchmarks (`×1.36` est. silicon @ 48 kHz = `3,625` cyc/s):**
    - Verified bit-exact Attack (`0=0.33ms, 1=0.67ms, 64=227.3ms, 127=8.06s, pickup@50%=155.3ms, vel0.4%=9.10s`), Decay/Release (`t10%`: `0=6.3ms, 32=40.7ms, 64=250.7ms, 96=1.53s, 127=8.84s`, exact `0` arrival), Sustain-Up zero-stall at `Dec = 127`, and idle-voice `VY_ENV2_LVL` reset.
    - Idle (0v, FX off): **`116.6 cyc/s (4.38%)`** (`-0.6 cyc/s` faster than v1.4.0).
    - 8v Single SSAW7 (mip) + 24 dB NL + Dist(Tube)+Mix+EQ: **`2,407.5 cyc/s (90.32%)`** (`+1.16%` vs v1.4.0).
    - 8v Sine / Tri / Saw Character (PW=+63) + 24 dB NL + Dist(Tube)+Mix+EQ: **`2,244.6 / 2,249.0 / 2,259.1 cyc/s (84.21% / 84.38% / 84.76%)`**.

## 0a. v1.4.1 Update (`dev` — Surgical Display-Only H8S 10×8 CGRAM Wave-Shape Glyph Hook)
- **Zero DSP56367 Changes:** `src/` completely untouched — DSP P-RAM remains identical to `v1.4.0` (**`3,658 / 3,660` P-words (`99.9%`, `2`w Main Tail free)**, `0` undecoded DSP Ghidra words, `0` `lra` instructions).
- **Pre-Patch H8S/2320 ROM Verification Findings (`build/stock_rom.bin`):**
  1. **Osc 1/2/3 Character (PW) Filter (`0x04AD0..0x04B96`):** Active control struct pointer `@0x0001D28C` has control type `@(0x10, er1) == 0x01` (MIDI CC), raw `0..127` Character value `@(0x19, er1)`, and CC number `@(0x17, er1)` = **`0x2D` (CC 45, Osc 1 PW)**, **`0x35` (CC 53, Osc 2 PW)**, **`0x3D` (CC 61, Osc 3 PW)** (verified from H8S CC→Patch table at `0x1161E`). Filtered via `(CC - 0x2D)` multiple-of-8 & `>> 3 <= 2` → exact `osc_idx ∈ {0, 1, 2}`.
  2. **Active Waveform Lookup:** Contiguous in Synth Patch RAM (`0x00018576 + 0x80..0x82`): **`0x000185F6`** (Osc 1), **`0x000185F7`** (Osc 2), **`0x000185F8`** (Osc 3), holding `0=Sine, 1=Tri, 2=Saw, 3=Pulse, 4..16=Other`.
  3. **DDRAM Restore Mandatory:** `0x007B6C` / `0x007BA4` streams `@er0+` directly to `0x00760` *without* issuing an HD44780 Set DDRAM Address command, so after streaming 16 CGRAM bytes via unused bootloader helpers `0x0074A` (`lcd_set_cgram_addr`, `r6l = 0x10`) and `0x00752` (`lcd_write_cgram_data`), the trampoline explicitly calls **`jsr @0x00006E60`** (`0xC0` = Set DDRAM Line 2 Col 0, preserving all registers).
  4. **Actual String Buffer (`0x0001904D`):** `0x04B88..0x04B8A` (`mov.b #0x3, r5l; bsr 0x00006cd2`) right-justifies the formatted number from `0x0001D2EF` into **`0x0001904D`** (`17`-byte buffer before `0x0001905E`, always 3 chars + `\0` at `@(3, er6)`) and returns `er6 = 0x0001904D`. The hook defensively verifies `er6 == 0x0001904D` (protecting V12 `-Spread Mode-` ROM pointer `0x00010C79` and enum strings), appends `"  \x02\x03\x00"` at `@(3..7, er6)` for Waves `0..3`, and appends `"    \x00"` for Waves `4..16` (clearing any stale glyph in cols `5..6`).
  5. **Verified ROM Caves (No `0xFF` Cave Exists in `stock_rom.bin`; `0x1728C..0x1767F` Is Live `.bss`):** Longest `0xFF` run outside bootloader is 6 bytes, and the `1,012`-byte `0x00` block at `0x1728C..0x1767F` has 50 live `.bss` RAM references (untouched). Placed hook cleanly inside two permanently-bypassed FX HI08 sender blocks inside `0x13AC2` with **0 external callers** (Reverb `0x13F2C..0x14087`, Dist, EQ, Pan Mod, and `0x00000..0x03FFF` bootloader 100% untouched):
     - **Hook site (`0x04B8E..0x04B91`):** `bsr 0x00007B6C` → `jsr @0x0001408C` (tail-calling `jmp @0x00007B6C`).
     - **Cave 1 — Bypassed Chorus/Phaser Sender (`0x13D8A..0x13F2B`, `418` B):** `0x13D8A: bra 0x00013F2C`; **`0x13D8E..0x13ECD` (`320` B)** = 20 × 16-byte 10×8 CGRAM Wave Bitmap Table (`94` B spare).
     - **Cave 2 — Bypassed Delay Sender (`0x14088..0x141AF`, `296` B):** `0x14088: bra 0x000141B0`; **`0x1408C..0x14175` (`234` B)** = H8/300H Display Trampoline (`58` B spare).
- **Verification:**
  - **Bootloader Protection Guardrail:** `PASS` before & after `.syx` round-trip (`0` bytes touched in `0x00000..0x03FFF` outside `0x001B8..0x001B9` & Global LCD).
  - **Ghidra H8S Disassembly (`H8:BE:32:H8300`):** `0` invalid/undecoded `db` instructions across `0x04B8E`, `0x13D8A`, and `0x14088..0x14175`; all branch targets and stack push/pop depths verified exact.
  - **Exhaustive H8S Instruction Emulator:** `PASS` across all **6,528** Osc 1/2/3 × Wave `0..16` × PW `0..127` combinations (`1,536` glyph renders + `4,992` wave > 3 clears), all `256` MIDI CCs, non-Synth templates, V12 Spread Mode (`er6 = 0x10C79`), and non-CC control types — 100% exact register & stack preservation.
  - **Rules Updated:** Documented the controlled surgical display-only H8S hook exception in `docs/RULES.md` Rule #2.

## 0a. v1.4.0 Update (Hardware-Verified on `dev` — Permanent Bootloader Guardrail & Basic Oscillator "Character" Morphs)
- **Permanent H8S/2320 Bootloader Sector Protection Guardrail (`scripts/build_and_pack.py`, `docs/RULES.md`):**
  - Disassembly-verified flash & RAM layout in `build/stock_rom.bin`:
    - Hardware Flash bootloader sector is **`0x800000..0x803FFF`** (`16 KB`, write-protected by `0x0104A: cmp.l #0x4000, er0`; SysEx `RCVE` flashes `.syx` to `0x804000..0x81B67F` via `0x003E6`).
    - Inside `stock_rom.bin` (remapped to `0x000000` in SRAM on boot), the embedded bootloader, exception vectors (`Reset = 0x00000292`), remap entry (`0x00180: jmp @0x00000310`), 40-byte boot magic (`0x00190..0x001B7`, verified at `0x00324..0x00340`), `RCVE` SysEx/USB flasher, `0x0102C` flash programmer, and core ISRs occupy **`0x00000..0x01BF9`** (ending immediately before Main OS entry `0x00001BFA`), and the bootloader also calls `0x0313C` inside the `16 KB` sector mirror (`0x00000..0x03FFF`).
  - Added hard byte-for-byte `verify_bootloader_protection()` assertion in `scripts/build_and_pack.py` (enforced both before and after `.syx` repacking) verifying `0x00000..0x001B7`, `0x001BA..0x01BF9`, `0x01BFA..0x03501`, `0x0350E`, and `0x0351A..0x03FFF` are 100% byte-identical to `stock_rom.bin`, allowing only `0x001B8..0x001B9` (`VERSION` tag) and Global LCD ASCII strings (`0x03502..0x0350D`, `0x0350F..0x03519`). Documented as Rule #1 in `docs/RULES.md`.
- **Basic Oscillator "Character" Morphs via `OSC_PW` (`src/inc/osc_engine.inc`, `+20w` net):**
  - **Wave 0 — Sine Character (`osc_w0_sine`, `+13w`):** Hoists `|y1|` into `Y_TMP8`, `+0.5` into `x1`, and `-0.5` into `y1` before `DO #$10,ow0_end` (preserving `x1` in the linear interpolator via `b` accumulator and reclaiming the redundant `movec m2` `nop`). Drives linear-interpolated sine by `s * (1 + 2*|pw|)` (`±0.5` → `±1.40`) into shared **`jsr <owf_fold_1>`** (placed legally at `LA - 3` = `P:$07E3` with `LA = P:$07E6`). At `PW = 0`: 100% bit-exact pure Sine (`H2/H3 < -117 dBc`, `39.94 cyc/s`); at `PW = ±63`: smooth odd-harmonic fold (`peak ±0.4984`, `H3 - H1 = +7.0 dB`, `39.16 cyc/s`, zero clipping).
  - **Wave 2 — Saw Character (`osc_w2_saw`, `+7w`):** Reuses `y1` preserved by `osc_polyblep` to apply parabolic ramp bend `y = x + 2*y1*(0.25 - x^2)` right after `sub b,a`. At `PW = 0`: 100% bit-exact pure PolyBLEP Saw (`H2 - H1 = -6.0 dB`); at `PW = ±32`: strictly monotonic sharkfin (`peak [-0.4996, +0.5000]`); at `PW = ±63`: bowed parabolic sharkfin (`peak [-0.4994, +0.5889]`, reset edges pinned at `±0.5`, `+1.19 dB` fundamental boost, `39.62 cyc/s`, zero clipping).
  - **Wave 1 — Triangle Character (`osc_w1_tri`, `0w`):** Left untouched at stock PolyBLAMP phase-tilt (`max |warp| = 0.1125` cycles, strictly monotonic `min_dph = +12004`, `H2 - H1 = -12.5 dB` at `PW = ±63`, `36.4 cyc/s`); `0.625` scale was tested in Q23 sim and rejected due to non-monotonic step dips (`min_dph = -2471`) on the 10-bit stepped sine LUT.
- **LCD PWM Rename Audit (`config/lcd_overrides.json`, `0` edits):** Confirmed `0` hits for `PWM`/`Pulse Width`/`Osc`/`PW` in `build/stock_rom.bin` — front-panel synth knob labels live in Synth Template 42 (`0x29`) in separate user-template flash outside `XS3003 OS.syx`, so no ROM LCD override is possible/needed without touching template flash.
- **Read-Only CGRAM Wave-Glyph Feasibility Audit (Zero H8S Edits):**
  - Osc PW live display runs through `0x04AD0..0x04B96` (`0x04B6A: bsr 0x000089ee` → `0x08A2C..0x08A36` signed bipolar `-64..+63` → `0x089BA` → `0x04B8E: bsr 0x00007b6c`).
  - Stock bootloader LCD driver already exposes HD44780 CGRAM helpers at `0x0074A` (`lcd_set_cgram_addr`, `0x40 + r6l`) and `0x00752` (`lcd_write_cgram_data`) with **0 callers across the entire ROM** — **all 8 CGRAM slots (`0x00..0x07`) are 100% free** (slots `0x02..0x07` + `0x08` alias of slot 0 are directly embeddable in `0x007B6C` C-strings without colliding with `0x00` null or `0x007BA4`'s `0x01` cursor-position escape).
- **Verification & P-RAM Footprint:** **`3,658 / 3,660` P-words (`99.9%`, `2`w Main Tail free)**, **`0` undecoded Ghidra words**, **`0` `lra` instructions**, `PASS` on `test_asm56367.py`, `dsp_sim.py --check`, `DSP56300Emu` functional & 8-voice cycle checks (`8v Sine/Tri/Saw Character + 24 dB NL + Dist + EQ` = `2,196.9 / 2,170.1 / 2,188.8 cyc/s` = `82.4% / 81.4% / 82.1% @ 48 kHz`), bootloader guardrail positive & negative tests, and `.syx` round-trip verification.

---

## 0a. v1.3.1 Release (Hardware-Verified on `main`: JP-8000 `SSAW7` Detune Curve, Equal High-Mix & Stacked Phases)
- **Root Cause (Measured via Side-by-Side WAV Analysis vs. Real JP-8000 at C3 = 130.8 Hz):**
  - In `v1.3.0`, linearly coupling Mix to the PW/Detune knob (`side_gain = 0.03 + 0.27*u`) buried the 6 side saws at `-24 dB` during subtle detune (`~2%` spread) and caused a `-2.6 dB` mid-sweep RMS dip; the linear detune ramp squeezed all musical detuning into the bottom 20% of the knob; and `±0.90` `OSC_PW` pre-scaling floored `u` at `0.05` (preventing true `0.00%` unison).
- **Fixed Equal JP-8000 High-Mix Law (`src/inc/osc_engine.inc`, `-17w` net in `osc_engine.inc`):**
  - Replaced per-block PW-coupled Mix calculation with fixed equal JP-8000 high-mix gain across all 7 saws (**`0.28`** = `$23D70A` on `±0.5` mipmap / **`0.14`** = `$11EB85` on `±1.0` naive saw; worst-case coherent peak `7 × 0.5 × 0.28 = 0.980 < 1.0`, zero clipping, faster kernel: `40.62 cyc/s` naive / `55.69 cyc/s` mipmap in `DSP56300Emu`).
  - Kept `oss_hpf` unchanged (`base_inc >> 2`) per user preference (future candidate to raise toward `f0` if tighter JP-8000 sub-rolloff is desired).
- **True `0.00%..100%` JP-8000 Concave Detune Curve (`src/inc/voice_ctrl.inc`, `+18w`):**
  - Rescaled `±0.90` `OSC_PW` to true `u ∈ [0.00..1.00]` (`a = max(0, (pw >> 1) + 0.45)`, `u = sat(a + a/8)`) and applied the JP-8000 concave curve **`det(u) = 0.20*u + 0.80*u^8`**: exact **`0.00%`** locked unison at `PW=0`, **`±0.56%`** at `PW=32`, **`±1.15%`** at `PW=64`, **`±2.64%`** at `PW=96`, **`±5.29%`** at `PW=112`, and full **`-11.00% / +10.74%`** at `PW=127`.
- **Non-Uniform Quadratic Boot Phase Stagger (`src/inc/osc_engine.inc`, `boot_init_osc_tables`):**
  - Replaced uniform `1/7`-cycle stagger (`$249249`, which cancels `H1..H6` by `-63 dB` when all 7 saws have equal gain at true `0.00%` detune) with non-uniform quadratic stagger (`step_0 = $11EB85`, `delta = $51EB85` → phases `[0.00, 0.07, 0.46, 0.17, 0.20, 0.55, 0.22]` cyc), delivering **`+1.34 dB` (C3 naive) / `+1.52 dB` (A4 mipmap)** stacked unison boost at `0%` detune (matching the real JP-8000's measured `+1.35 dB`!) and `-0.01 dB` F3/G3 crossover continuity in `dsp_sim.py`.
- **P-RAM Footprint:** **`3,638 / 3,660` P-words (`99.4%`, `22`w Main Tail free — `+1w` net vs v1.3.0)**, **`0` undecoded Ghidra words**, **`0` `lra` instructions**, `PASS` on `test_asm56367.py`, `dsp_sim.py --check`, `DSP56300Emu` functional/cycle checks, and `.syx` round-trip verification.

## 0b. v1.3.0 Update (Loop-Inverted 7-Saw `SSAW7` & Parallel Distortion Dry/Wet Mix)
- **7-Saw Supersaw (`SSAW7`, `src/inc/osc_engine.inc`, `src/inc/voice_ctrl.inc`, `src/inc/defs.inc`, `config/lcd_overrides.json`):**
  - Replaced unrolled 5-saw `SSAW5` (`147w`) with loop-inverted 7-saw **`SSAW7`** (`102w`, **`-45w`** in kernel / **`-42w`** net across all files): nested hardware `DO #$07` outer saw loop around a pipelined **`6`-cycle** `DO #$0F` mipmap inner loop (`add y0,b  a,x:(r1)+`) and **`4`-cycle** `DO #$10` `< 187.5 Hz` naive-saw bypass (`add y0,b  x:(r1),a`), accumulating directly into destination `X:(r3)[16]` (`X_OSC_BUF` / `X_OSC2_BUF`) with branchless `center_gain → side_gain` handoff and in-place 1-pole sub-fundamental HPF.
  - Restored all **7 asymmetric JP-8000 detune ratios** (`[0, -0.1100, -0.0629, -0.0195, +0.0199, +0.0622, +0.1075]`) with `1/7`-cycle boot stagger (`$249249`).
  - Rebalanced the **JP-8000 Mix Law** to the **0-clip Balanced curve**: `center_gain = 0.80 - 0.58*u` (`0.77 → 0.51 → 0.25`) and `side_gain = 0.03 + 0.27*u` (`0.044 → 0.165 → 0.286`), delivering **`88.8%` (`+9.0 dB`) sideband power share** at max Mix with worst-case coherent peak `0.984 < 1.0` (`+0.10 dB` F3/G3 crossover continuity in `dsp_sim.py`).
  - Relocated per-voice 7-saw phases + HPF states out of full 64-word `X_VSTATE` into dedicated 0-wait internal X-RAM **`X_SS_PH_BASE = $2210`** (`X:$2210..$228F`, stride `$10`: Osc 1 `PH0..6`+`HPF`, Osc 2 `PH0..6`+`HPF`; `2,416w` still free below `X:$2BFF`), packed Virus Fat Saw phases contiguously (`VS_FS1..3` at `+$20..+$25`, freeing `8w`/voice in `X_VSTATE` `+$26..+$2D` and saving `-5w` in `osc_w9_fatsaw`), and updated `vc_chk_phrst` & `vc_calc_ss_incs` (`DO #$07`).
  - Relabeled Wave 8 (`0x095E9`) from `SSAW5` → **`SSAW7`**.
- **Parallel Distortion Dry/Wet Mix (`src/inc/fx_dist.inc`, `src/inc/defs.inc`, `config/lcd_overrides.json`, `+22w`):**
  - Remapped always-live Part 1 Reverb Level **`X_DIST_MIX = X:$04FE`** (`$000000..$7F0000` = `0..127 << 16`) as a dedicated **Distortion Dry/Wet Mix** control (`0` = 100% Dry / True Bypass, `127` = 100% Wet via `sat(mix + (mix >> 6))` → exact `$7FFFFF` with `dry_gain == 0`), relabeled at `0x0A67A` → **`Dist Mix    :`** alongside `Dst Type:` and `Dst Level:` on the Reverb FX page.
  - **Exact 3.0-sample phase-aligned blend (zero comb filtering, zero extra RAM):** Captures `x[n-3]` already read from `Y_FX_DIST_*_UP` (`Y_TMP6`) and blends `Y_TMP6 * ((1 - wet) * outlvl / 4)` (`Y_TMP7`) into the Q21 post-DC-blocker accumulator right before `asl #$02` (`50/50 @ 8 kHz = -0.36 dB`, zero notch).
  - Updated `fxd_chk_active` to trigger **True Bypass** whenever **either** `Distortion Level == 0` **or** `Dist Mix == 0` (`4.4 cyc/s` bit-exact dry pass-through). *(UX note: Init patches default `Reverb Level` = `0`, so raise `Dist Mix:` > 0 to engage Distortion.)*
- **P-RAM Footprint:** **`3,637 / 3,660` P-words (`99.4%`, `23`w Main Tail free — gained `+20w` over v1.2.2!)**, **`0` undecoded Ghidra words**, **`0` `lra` instructions**, `PASS` on `test_asm56367.py`, `dsp_sim.py --check`, `DSP56300Emu` functional checks, and `.syx` round-trip verification.

---

## 0a. v1.2.2 Baseline (Hardware-Verified on `main`)
- **Hardware Verified on v1.2.1:**
  - Clean boot (`RCVE 1.2.01`, `XStation XOS` / `1.2.1`).
  - **Filter (~19.8 kHz max cutoff + Wide-Open LP Bypass + HF resonance stability): HARDWARE VERIFIED!**
  - **Smooth Random LFO (`SMTH RAND`, Shape 5): HARDWARE VERIFIED!**
- **Distortion Type Selector Fix (`src/inc/fx_dist.inc`):**
  - Root cause: H8S `0x14B6C..0x14B86` transmits `er1 >> 8` over HI08, so `Rev Type` (`X:$050C`, `ws[7]`) receives exact integer delay counts **`$0002A0..$000E4E`** (shifted 8 bits lower than `$02A000..$0E4E00`). Fixed thresholds to **`$000340` / `$0004A0` / `$000620` / `$000820`** (cleanly bisecting all 6 slots at both 44.1 kHz & 48.0 kHz).
- **Duplicate Distortion Amount on Reverb Menu Line 2 (`src/inc/fx_dist.inc`, `src/inc/defs.inc`, `config/lcd_overrides.json`):**
  - Relabeled `0x0A6B8` (`Rev Decay:`, 10 chars) → **`Dst Level:`** directly underneath **`Dst Type:`** (`0x0A6AE`) on the Reverb FX page so you can adjust Distortion Type & Distortion Amount on the same screen without paging down to Distortion!
  - Uses **last-touched source logic** (`X_DIST_LVL` `X:$04EB` vs normalized `X_DIST_DECAY` `X:$0500`, `0..127` → `0.00..1.00`): defaults to `X_DIST_LVL` on boot/patch load (zero unwanted distortion on stock patches), switches smoothly to `Dst Level:` as soon as you turn Reverb page Line 2, preserves `Dst Level:` while auditioning `Dst Type:`, and hands control straight back to `Distort Level` whenever you turn the Distortion knob.
- **P-RAM Footprint:** **`3,657 / 3,660` P-words (`99.9%`)** (`3`w Main Tail free, IVT1 & IVT2 100% packed cleanly to `P:$003D` / `P:$00FF`, **`0` undecoded Ghidra words**, `0` `lra` instructions). Removed redundant EQ dirty-check (`-33w` in IVT2) and relocated `vc_exp_lut`, `va_run_osc`, and `ow_noise_pre` into IVT2.

## 0a. v1.2.1 Hotfix (v1.2.0 Boot Hang / Blank Screen Fixed!)
- **Root Cause (`src/inc/hw_init.inc` + `scripts/asm56367.py`):** In v1.2.0, `hw_init.inc` replaced 5 `movep #>$000000, x/y:<<addr` writes (`M_TX0` `$FFFFA0`, `M_TX1` `$FFFFA1`, `M_TX2` `$FFFFA2`, `M_PCRE` `$FFFF9F`, `M_PDRC` `$FFFFBD`) with `movep y0, x/y:<<addr`. Because DSP56367 has no 1-word register `movep` encoding for `X:$FFFFA0..$FFFFBF` or `Y:$FFFF80..$FFFFBF`, `asm56367.py` silently emitted `0x04C6A0..A2` (`movec y0,m0/m1/m2` — zeroing `M0..M2` to bit-reversed mode!), `0x04C61F` (`lra r6,n7` — skipping Port E CODEC SPI init!), and `0x04C6BD` (`movec y0,ssl` — corrupting hardware stack `SSL`!).
- **Fix:**
  1. Restored all 5 verbatim `movep #>$000000, x/y:<<...` writes in `src/inc/hw_init.inc` (verified 100% clean in Ghidra `helloworld_verified.asm`, `0` `lra` instructions, `0` undecoded words).
  2. Locked down `scripts/asm56367.py` to raise a hard `ValueError` if any register `movep` targets `X:$FFFFA0..$FFFFBF` or `Y:$FFFF80..$FFFFBF` so this class of bug can never happen again.
  3. Relocated `vc_mix_chk` (`6w`) into IVT Pocket 2 (`P:$00F6..$00FB`) alongside `vc_div_q23`, keeping P-RAM at **`3,654 / 3,660` P-words (`99.8%`, `6w` tail + `4w` IVT2 = `10w` free)**!

---

## 0. v1.2.0 Feature Release (Filter Air + Wide-Open Bypass, Smooth Random LFO, 4-Mode 2× OS Distortion)

1. **Filter Max Cutoff (~19.8 kHz) + Wide-Open LP Bypass (`src/inc/voice_ctrl.inc`, `src/inc/filter_zdf.inc`):**
   - Raised upper cutoff caps in `vc_calc_filter` (`$7B8000 → $7FC000`, `f ≤ $700000`, `g_q21 ≤ $720000` → `G ≤ 0.781`, **`fc ≈ 19.8 kHz @ 48 kHz`**) and fixed 12 dB SVF `g_q21 + R_q21` Q23 headroom (`asr b` + `$040000` → exact `1/(1 + g*(g + 2R))` to >20 kHz).
   - Strengthened HF resonance taper above ~12 kHz (`G > $440000`: `k_q21 *= (1 - (G - 0.531))`) so `fc = 0 → 127 → 0` @ `Res = 127` + `Overdrive = 127` stays **100% free of period-doubling limit cycles** on both 24 dB Ladder and 12 dB SVF (verified in `dsp_sim.py` & `DSP56300Emu`).
   - Added **Wide-Open LP Bypass** (`VS_FILT_MODE` bit 4): when `Type == LP`, effective `cutoff == 127` (`eff_cutoff >> 1 >= $40A000`), `resonance == 0` (`VX_FILT_RES >= $597000`, matching both real hardware `$59CB00` and sim `$7FFFFF`), and `overdrive == 0`, `filter_zdf_block` returns immediately (`9` cyc), passing full-bandwidth 24 kHz audio bit-exact and saving **`-29.21%` CPU** across 8 voices.
2. **Smooth Random ("Perlin-Style") LFO Wave (`src/inc/voice_ctrl.inc`, `src/inc/defs.inc`, `config/lcd_overrides.json`):**
   - Replaced redundant LFO Shape 5 (`QUANT S/H`) on **both LFO 1 and LFO 2** with C1-continuous cubic smoothstep random (`s(u) = 3u² - 2u³`) interpolating `prev_rand → target_rand` at block rate (`fs/16`).
   - Stores `prev_rand` in unused DSP-private stock slots `VY_LFO1_PREV` (`+$09`) and `VY_LFO2_PREV` (`+$0C`), aligned to raw phase `y:(r2)` so cycle wraps always occur smoothly at `u = 0`.
   - Relabeled `0x09676` (`QUANT S/H` → **`SMTH RAND`**) in `config/lcd_overrides.json`.
3. **4-Mode 2× Oversampled Stereo Distortion + `Rev Type:` Enum Selector (`src/inc/fx_dist.inc`, `src/inc/defs.inc`, `config/lcd_overrides.json`):**
   - Expanded `fx_dist.inc` (reusing the 2× OS 96 kHz halfband FIR, Compensation, `-24..+12 dB` Output Level on `X_DIST_OUTLVL` `X:$04F1`, and 15 Hz DC blocker) to **4 selectable modes**:
     1. **Tube (`Tube`):** Existing asymmetric triode/diode soft-clipper (tail-calling shared `fz_sat`).
     2. **Hard Clip (`H-Clip`):** Tight symmetric diode/fuzz rail clamp (`±0.75 Q23`).
     3. **Rectifier (`Rectif`):** Virus-style full-wave rectification (`abs(x)` with `1×..16×` drive scaling so heavy drive stays punchy octave-fuzz without collapsing to DC + existing 15 Hz DC blocker).
     4. **Sample Rate Reducer (`SRR`):** Drive-scaled 96 kHz sample-and-hold decimator (`48 kHz → 375 Hz`, unity-level comp bypass, L/R state in `Y:$11B2..$11B5`).
   - **Control Mapping (Zero-H8S-Code-Patch Invariant Preserved):** Verified in `stock_rom.bin` that `X:$0007` (Input 2 Gain) is hard-zeroed by H8S `0x14DB0` in Synth Mode (`0x01D288 == 0x29`). Kept `X:$04F1` (`Output Level:`) as Distortion Output Level and repurposed bypassed Part 1 **`Rev Type:`** (`X_DIST_TYPE` = `X:$050C`, strictly monotonic across all 6 slots at both 44.1 kHz & 48 kHz, always live even when Reverb Level = `0`) as **`Dst Type:`** (`0x0A6AE`) with dedicated LCD mode names at `0x094FE..0x09527` (`Tube`, `H-Clip`, `Rectif`, `SRR`, `--`, `--` where slots 4–5 alias cleanly to Tube).
4. **P-Word Reclamations & IVT Pocket Placement (`-72w` reclaimed + `28w` relocated to IVT pockets):**
   - Relocated `fz_sat` (`10w` exact) → IVT Pocket 1 (`P:$0034..$003D`) and `vc_div_q23` (`18w`) → IVT Pocket 2 (`P:$00E4..$00F5`), leaving `10w` free in IVT2 (`P:$00F6..$00FF`) + `5w` free in Main Tail (`P:$0E47..$0E4B`).
   - Compacted boot-only `hw_init.inc` (`-13w`), boot-only `osc_engine.inc` (`vc_div_q23` mipmaps, `bio_clr_256`, shared noise epilogue, `-21w`), `voice_audio.inc` (`va_run_osc` tail-call `jmp (r1)`, `-10w`), `voice_ctrl.inc` (`vc_calc_ss_incs` hoist, LFO 1→2 pointer step, branchless clamps/LFSR, `-19w`), `fx_eq.inc` (`DO #$03` recalc loop, `-9w`), and `fx_dist.inc` (`mpy x0,x0,a`, `-3w`).
   - **P-RAM Footprint:** **`3,655 / 3,660` P-words (`99.9%`)** (`5`w tail + `10`w in `P:$00F6..$00FF` = **`15`w free**, **`0` undecoded Ghidra words**).

---

## 1. P-Word Breakdown (v1.4.0/v1.4.1 → v1.4.2)

| Module | v1.4.0/v1.4.1 | v1.4.2 | Net Delta |
|---|---:|---:|---:|
| `src/main.asm` (incl. `awb_master_limiter` + `fz_sat`) | 77 | 77 | 0 *(IVT1)* |
| `src/inc/fx_eq.inc` (incl. `synth_bus_boost` + IVT2 helpers) | 192 | 192 | 0 *(IVT2)* |
| `src/inc/hw_init.inc` | 201 | 201 | 0 *(untouched)* |
| `src/inc/hi08.inc` | 49 | 49 | 0 |
| `src/inc/audio_io.inc` | 224 | 220 | -4 |
| `src/inc/voice_ctrl.inc` | 1,119 | 1,151 | +32 *(analog envs + cleanups)* |
| `src/inc/osc_engine.inc` | 967 | 947 | -20 *(1w short-imm & cleanups)* |
| `src/inc/filter_zdf.inc` | 210 | 208 | -2 |
| `src/inc/voice_audio.inc` | 267 | 261 | -6 |
| `src/inc/fx_dist.inc` | 350 | 342 | -8 |
| **Total Span (incl. IVT & `2`w reset gap)** | **3,658 / 3,660** | **3,650 / 3,660** | **-8 (`10w` free)** |

---

## 2. DSP56300Emu Apples-to-Apples Benchmarks (`×1.36` Est. Silicon @ 48 kHz = `3,625` cyc/sample)

*(Main-loop block cycles/sample excluding `audio_isr` `57.2 cyc/s` / `2.15%`, matching v1.2.0 baseline methodology; total incl. ISR shown in parentheses for key v1.3.0 rows.)*

| Scenario | v1.2.0 (`SSAW5`) | v1.3.0 (`SSAW7` + Mix) | Net Delta |
|---|---:|---:|---:|
| Idle (0v, FX off) | 114.7 cyc/s (4.30%) | **117.2 cyc/s (4.40%)** *(incl. ISR: 174.4 / 6.54%)* | +2.5 cyc/s (+0.10%) |
| 8v Single SSAW (mip) + Wide-Open LP Bypass | 1134.8 cyc/s (42.57%) | **1222.6 cyc/s (45.87%)** *(incl. ISR: 1279.8 / 48.01%)* | +87.8 cyc/s (+3.30%) |
| 8v Single SSAW (mip) + 12 dB SVF Lin | 1452.8 cyc/s (54.50%) | **1539.1 cyc/s (57.74%)** *(incl. ISR: 1596.3 / 59.89%)* | +86.3 cyc/s (+3.24%) |
| 8v Single SSAW (naive `<188 Hz`) + 24 dB NL + Dist(Tube)+Mix+EQ | — | **2251.2 cyc/s (84.46%)** *(incl. ISR: 2308.4 / 86.61%)* | — |
| 8v Single SSAW (mip) + 24 dB NL + Dist(Tube)+Mix+EQ | 2275.8 cyc/s (85.38%) | **2376.5 cyc/s (89.16%)** *(incl. ISR: 2433.7 / 91.31%)* | +100.7 cyc/s (+3.78%) |
| 8v Single SSAW (mip) + 24 dB NL + Dist(Rectif)+Mix+EQ | — | **2401.0 cyc/s (90.08%)** *(incl. ISR: 2458.2 / 92.23%)* | — |
| 8v Dual SSAW7 (mip) + Wide-Open LP Bypass | — | **1828.9 cyc/s (68.62%)** *(incl. ISR: 1886.1 / 70.76%)* | — |
| 8v Dual SSAW7 (mip) + 12 dB SVF Lin + Dist(Tube)+Mix+EQ | — | **2474.2 cyc/s (92.83%)** *(incl. ISR: 2531.4 / 94.97%)* | — |
| 6v Dual SSAW7 (mip) + 24 dB NL + Dist(Tube)+Mix+EQ *(guarded)* | — | **2349.6 cyc/s (88.15%)** *(incl. ISR: 2406.8 / 90.30%)* | `vc_cpu_guard` 78%/87% |
| 8v Dual SSAW7 (mip) + 24 dB NL + Dist(Tube)+Mix+EQ *(unguarded)* | — | **2979.0 cyc/s (111.76%)** *(incl. ISR: 3036.2 / 113.91%)* | Guard trims → 6v |
| FX Only: 2× OS Dist + Mix (`Tube` / `H-Clip` / `Rectif` / `SRR`) | 212.2 / 192.5 / 236.7 / 180.4 | **222.4 / 202.7 / 246.9 / 194.8 cyc/s** | **(8.34% / 7.60% / 9.26% / 7.31%)** |
| FX Only: Dist Mix == 0 True Bypass | — | **4.4 cyc/s (0.17%)** | Bit-exact dry |
| FX Only: 3-Band TPT EQ | 117.8 cyc/s (4.42%) | **119.4 cyc/s (4.48%)** | +1.6 cyc/s (+0.06%) |

---

## 3. Previous v1.1.1 / v1.1.2 Changes Included on `dev`
- **v1.1.2:** Pre-FX `+12 dB` (`×4`) synth bus make-up (`synth_bus_boost`), matched Distortion drive (`asl #$0a`), raised brickwall limiter ceiling to `-3 dBFS` (`$5A8279`).
- **v1.1.1:** Fixed pegged CPU LEDs (`bclr x:<<M_PRRC`), added stereo-linked brickwall safety limiter (`awb_master_limiter` in `P:$0004..$0033`), tamed Distortion turn-on jump.
- **v1.1.0:** `VERSION` single-source-of-truth, 23 bypassed FX LCD overrides, Phase A optimizations (`-70w`), LFO 1/2 Delay/Fade-In/Mode + Mixer Level Mod Depths.

---

## 4. Hardware Verification Gate (`v1.4.5` — Pending Physical Test on `dev`)
- **Test Artifact to Flash:** **`dist/xstation_xos_v1.4.5.syx`** (Grand Checksum **`0x0393CBD4E`**, SysEx tag **`00 0c 05 00 00`** → flash screen **`RCVE 1.4.05`**, Global screen **`XStation XOS` / `1.4.5`**).
- **Hardware Checklist before merging to `main`:**
  1. Flash `dist/xstation_xos_v1.4.5.syx` and verify boot (`RCVE 1.4.05` + `XStation XOS` / `1.4.5`).
  2. **Stage 3 Distortion Page 1 (Menu LED OFF):** Select Distortion in the FX section → verify FX Level knob controls **`Distort Level:`**, FX Param 1 knob controls **`Dst Type:`** (`Tube`/`H-Clip`/`Rectif`/`SRR`), and FX Param 2 knob controls **`Dist Mix    :`** (`0..127`) with the Menu LED OFF.
  3. **Stage 3 Distortion Page 2 + Menu LED ON:** Press the physical FX **`MENU`** button → verify the **Menu LED lights up** and LCD latches **`Compensation:`** (Param 1) / **`Output Level:`** (`-12..+12`, Param 2). Turn **`Distort Level:`** while on Page 2 → verify it pops up and returns cleanly to Page 2 with the Menu LED still ON.
  4. **Stage 3 Menu LED Exit & Reverb Cleanup:** Verify pressing **`MENU`** again, switching FX to EQ or Reverb, or turning any Synth knob turns the **Menu LED OFF** cleanly. Confirm Reverb now displays **`no control`** / **`no ctrl`**.
  5. **Native Preset Save/Recall:** Dial in all 5 Distortion parameters (`Distort Level`, `Dst Type`, `Dist Mix`, `Compensation`, `Output Level`), save patch, switch away & recall → verify 100% exact recall of all 5 values.
  6. **Stage 2 Regression Quick-Check:** Confirm Osc `Character` Line 1 rename, Distortion/Filter/ADSR CGRAM graphics + `BYP`/`OPEN`, and all 17 Osc waveforms remain 100% intact.
- **Last Hardware-Verified Release (`main`):** `v1.3.1` (`dist/xstation_xos_v1.3.1.syx`, Grand Checksum `0x0392F0143`); last hardware-verified `dev` build: `v1.4.4` (`commit b53118f`).
