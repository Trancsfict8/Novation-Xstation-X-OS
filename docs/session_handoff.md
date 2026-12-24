# Session Handoff — Novation X-Station X-OS `v1.4.9` (`dev`)

**Date:** 2026-12-24 | **Branch:** `dev` (pending physical hardware verification — do not merge to `main` yet)  
**Current `dev` Build:** `v1.4.9` (`dist/xstation_xos_v1.4.9.syx`, Grand Checksum **`0x03965D8F3`**, SysEx Tag **`00 0c 09 00 00`** → flash screen **`RCVE 1.4.09`**, Global **`XStation XOS` / `1.4.9`**)  
**Last Hardware-Verified Baselines:** `dev`: `v1.4.8` (`b052994`, `0x039522602`); `main` / `x-os`: `v1.3.1` (`0x0392F0143`, `RCVE 1.3.01`)

---

## 1. Resource & Guardrail Snapshot
- **DSP56367 P-RAM:** **`3,656 / 3,660` P-words (`99.9%`, `4`w Main Tail free)** — **`0` DSP changes** in Stage 6b (`src/` 100% untouched; `0` undecoded Ghidra words, `0` `lra` instructions).
- **Bootloader Guardrail (`0x00000..0x03FFF`):** **`PASS`** before & after `.syx` round-trip (`0` unauthorized bytes modified).
- **CGRAM Slots (`0x00..0x08`):** `0x02..0x04` (Stage 2 + Stage 5 3-Band EQ Curve), `0x05` (Stage 5 Voice Stack Meter), `0x06..0x07` (Stage 4 Virus Battery), `0x08` (Stage 4 Lightning Bolt); `0x00..0x07` temporarily hosts 20×16 Boot Logo.
- **H8S Caves & Custom SRAM:** **`192 B`** remaining verified free cave reserve (`70 B < 0x10000` incl. untouched `54 B` @ `0x09EC2..0x09EF7` + `122 B >= 0x10000`, **+28 B net gain** via Osc 1/2/3 HI08 pmod dedup); **`4 B`** boot-zeroed internal RAM used (`0xFFF408..0xFFF40B`, `~500 B` free + `136 B` ext SRAM `0x17C06..0x17C8D`). Full registry in [`docs/CAVES.md`](CAVES.md).

---

## 2. Latest Stage — `v1.4.9` (Stage 6b: LFO 3 Edit Submenu — `MenuBtn 3` Virtual Pages 14 & 15, `0` DSP Words)
1. **Verified Free Patch Byte & Native Flash Persistence:**
   - Audited `patch[0xBC]` (`0x18632`) alongside `patch[0xB5]` (`0x1862B`): **`0x00` in ROM Init (`0x10C8A`)**, **`0x00` in `100/100` `../Presets/1.3.0.syx`**, **`0` direct/indexed/CC/NRPN/FX/part-copy references** (`0x00..0xDC` Flash-saved natively). Blacklisted `patch[0xB6]` in [`docs/CAVES.md`](CAVES.md) (copied by `0x16C4A` → `0x17AAC` Part 0 **Keyzone Low**, dropping Note-On `0x15710` for notes `< patch[0xB6]`).
   - Full LFO 3 patch map: `0xAD` Rate, `0xAE` Wave, `0xAF` Depth, `0xB4` Dest, **`0xB5` bit 0 Unipolar (`X:$0504`)**, **`0xBC` Init Phase `0..127` (`X:$0501`)**.
2. **`MenuBtn 3` (`LFO Edit`) Virtual Pages 14 & 15 + Wrap-Around (`scripts/build_and_pack.py`):**
   - Bumped `0x0D85F` from `0x0E` → `0x10` (`14 → 16` pages) with MenuBtn 3 wrap-around (`0x0DA60 → s6b_page_wrap`: `15 → 0` and 1-click wrap-back `0 → 15`; all other submenus `@0x1F294 != 3` stay 100% stock clamp).
   - Intercepted `on_enter` (`0x0D954`), Page Up/Down redraw (`0x0DA72`), and Data/Value encoder edit (`0x0DA1A`) strictly when `@0x1F294 == 3 && @0x1B196 >= 14` (Pages `0..13` and all other submenus stay 100% stock):
     - **Page 14 (`"LFO 3 Unipolar"`):** `OFF` (Bipolar, `X:$0504 = $000000`) / `ON ` (Unipolar, `X:$0504 = $400000`) stored in `patch[0xB5]` bit 0 (preserving upper bits).
     - **Page 15 (`"LFO 3 Init Phase"`):** `0..127` (matching stock LFO 1/2 Init Phase format) stored in `patch[0xBC]` → `X:$0501` (`phase << 17`).
   - Relocated & expanded `s6_lfo3_send` (`0x1265C`, `152 B`) so **all 6 words** (`X:$0500/$0501/$0502/$0504/$0507/$0508`) transmit on every patch recall (`0x14248`) and live encoder/panel edit.
3. **H8S Cave Reclamation (`+364 B` fresh `>= 0x10000`, `0` `< 0x10000` bytes touched):**
   - Deduplicated the identical `200 B` Osc 1/2/3 HI08 pitch-mod block (`0x123C2..0x12489` tail-calling `0x14B92`), freeing `S6b_Osc2Cave` (`0x1265C..0x12707`, `172 B`) and `S6b_Osc3Cave` (`0x128C6..0x12985`, `192 B`).
- **Verification (`PASS` on `build/verify_roundtrip_rom.bin` & `build/helloworld.bin`):**
  - **DSP:** `0` `src/` edits; Ghidra DSP `3,100` lines / `0` undecoded / `0` `lra`.
  - **H8S:** Ghidra H8S `249` decoded instructions across all 6 Stage 6b code ranges (`0` undecoded bytes, `0` refs to `0x1862C`, `4` refs to `0x18632`); H8/300H emulator **`8/8` Stage 6b suites `PASS`** (incl. **Suite 8 Full FX Saveback `0x17070` + Recall `0x16C1E → 0x16C4A → 0x16F54` + MIDI Note-On `0x1570A`** triggering all notes `24..72` with `Unipolar = 1` & `Init Phase = 127` streaming `X:$0504 = $400000` & `X:$0501 = $FE0000`, plus `0→13→14→15→0` / `0→15` wrap-back, 0-bleed LCD, 12-trial bit-exact Osc 1/2/3 & LFO 1/2 parity vs. `build/stock_rom.bin`, and Init + `100/100` `Presets/1.3.0.syx` defaults).

---

## 3. Earlier Unmerged `dev` Stages (`v1.4.0..v1.4.8` — Hardware-Verified)
- **`v1.4.0..v1.4.6`:** Bootloader guardrail, Osc Character morphs, 17-wave 10×8 glyphs, Analog Envelopes, live Distortion/Filter/ADSR CGRAM, True 2-page Distortion FX Menu, `12.5 Hz` idle CPU Virus Battery + 400 ms Bolt + Synth FX Part 1 lock.
- **`v1.4.7` (Stage 5):** EQ Page 2 (`Pan Spread` + `Output Level` mirror) & simultaneous Stock Pan Mod LFO, FX Select `4 ↔ 5` + Boot Default Distortion (`4`), Live Voice Stack Meter (`CGRAM 0x05`), Live 15×8 3-Band EQ Curve + Signed Mid (`-64..+63`), Custom 20×16 X-OS Pixel Boot Logo (`0x088FC`).
- **`v1.4.8` (Stage 6, `b052994`):** Global LFO 3 + 7 locked destinations (`Flt Cut/Res/Env`, `Dist Drv`, `Entropy`, `Amp Trem`, `LFO1+2FM`), wired 3rd LFO LED, `Waveform ▲` / `Dest ▼` button split, Bank 2 Speed/Delay knobs, native Flash persistence (`patch[0xAD..0xAF, 0xB4]`).

---

## 4. Hardware Verification Checklist (`v1.4.9`) & Next Step
1. **Flash & Boot:** Flash `dist/xstation_xos_v1.4.9.syx` (`RCVE 1.4.09`), confirm Global `XStation XOS` / `1.4.9` and Boot Logo `X-OS 1.4.9`.
2. **`MenuBtn 3` Navigation & Wrap-Around:** Press `LFO Edit` (`MenuBtn 3`) → Page Down once from Page 0 confirms instant wrap `0 → 15` (`LFO 3 Init Phase`), Page Down again → Page 14 (`LFO 3 Unipolar`), Page Up twice → `14 → 15 → 0`; confirm Pages `0..13` and all other `MenuBtn` submenus remain 100% stock.
3. **Live Edits & Audio Audition:** Toggle `LFO 3 Unipolar` `OFF ↔ ON` (confirm unipolar positive-only sweeps on `Flt Cut`/`Flt Res`/`Dist Drv`), dial `LFO 3 Init Phase` `0..127` (confirm clean 3→1 digit LCD with zero bleed and audible live phase shift on slow LFO 3 sweeps).
4. **Flash Save & Stock Presets:** Save & reload a patch with `Unipolar = ON` and non-zero `Init Phase` → confirm persistence; load Init & stock presets → confirm `OFF` (Bipolar) and `0` Phase, plus identical Osc 1/2/3 pitch modulation.
- **Next Step:** After physical hardware sign-off on `v1.4.9`, consolidate `CHANGELOG.md`, merge `dev` → `main`, push clean `Cleanroom/` split to `x-os` `main`, and build/publish standalone `X-Station-XOS-Patcher_v1.4.9.exe` + GitHub Release.
