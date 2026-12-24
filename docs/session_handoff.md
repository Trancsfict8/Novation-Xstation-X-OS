# Session Handoff — Novation X-Station X-OS `v1.4.8` (`dev`)

**Date:** 2026-12-24 | **Branch:** `dev` (pending physical hardware verification — do not merge to `main` yet)  
**Current `dev` Build:** `v1.4.8` (`dist/xstation_xos_v1.4.8.syx`, Grand Checksum **`0x03952D755`**, SysEx Tag **`00 0c 08 00 00`** → flash screen **`RCVE 1.4.08`**, Global **`XStation XOS` / `1.4.8`**)  
**Last Hardware-Verified Baselines:** `dev`: `v1.4.6` (`24b7b06`, `0x039422991`); `main` / `x-os`: `v1.3.1` (`0x0392F0143`, `RCVE 1.3.01`)

---

## 1. Resource & Guardrail Snapshot
- **DSP56367 P-RAM:** **`3,656 / 3,660` P-words (`99.9%`, `4`w Main Tail free)** — **`+71`w** for full Global LFO 3 + Pre-Decoded 7-Slot Dest Router (`0` undecoded Ghidra words, `0` `lra` instructions).
- **Bootloader Guardrail (`0x00000..0x03FFF`):** **`PASS`** before & after `.syx` round-trip (`0` unauthorized bytes modified).
- **CGRAM Slots (`0x00..0x08`):** `0x02..0x04` (Stage 2 + Stage 5 3-Band EQ Curve), `0x05` (Stage 5 Voice Stack Meter), `0x06..0x07` (Stage 4 Virus Battery), `0x08` (Stage 4 Lightning Bolt); `0x00..0x07` temporarily hosts 20×16 Boot Logo.
- **H8S Caves & Custom SRAM:** **`168 B`** remaining verified free cave reserve (`70 B < 0x10000` incl. untouched `54 B` @ `0x09EC2..0x09EF7` + `98 B >= 0x10000`); **`4 B`** boot-zeroed internal RAM used (`0xFFF408..0xFFF40B`, `~500 B` free + `136 B` ext SRAM `0x17C06..0x17C8D`). Full registry in [`docs/CAVES.md`](CAVES.md).

---

## 2. Latest Stage — `v1.4.8` (Stage 6: Global LFO 3 + Wired 3rd LED + `Waveform` / `Dest` Split)
1. **DSP56367 Global LFO 3 Engine & Zero-Page Pre-Decoded 7-Slot Router (`src/inc/voice_ctrl.inc`, `fx_dist.inc`, `defs.inc`, `osc_engine.inc`):**
   - Reuses stock `vc_lfo_step` unmodified (all 32 factory waveforms incl. `SMTH RAND`) with state/router in verified-unused zero-page **`Y:$0030..$003A`** (`Y_LFO3_PH..Y_LFO3_GATE`, `Y_L3_CUT..Y_L3_FM`), boot-initialized `Y_LFO3_DLY = $7FFFFF`, and HI08 contract in bypassed Part 1 Reverb X-RAM **`X:$0500..$0508`** (`X_LFO3_WAVE`, `X_LFO3_PHOFF` [Stage 6b], `X_LFO3_RATE`, `X_LFO3_SYNC`, `X_LFO3_MODE` [Stage 6b], `X_LFO3_DELAY`, `X_LFO3_DSYNC`, `X_LFO3_DEPTH`, `X_LFO3_DEST`).
   - **7 Locked Destinations:**
     - `0: Flt Cut` — Filter Cutoff (`vc_calc_filter`)
     - `1: Flt Res` — Filter Resonance (`vc_calc_filter`, bypass-safe)
     - `2: Flt Env` — Filter Env 2 → Cutoff Depth (`vc_calc_filter`)
     - `3: Dist Drv` — Distortion Drive (`fx_dist.inc`, True Bypass safe when `<= 0`)
     - `4: Entropy` — Destabilizer Macro fanning out simultaneously to `Y_L3_CUT` (`+a>>3`), `Y_L3_RES` (`-a>>3`), `Y_L3_AMP` (`-a>>4`), and `Y_L3_DETUNE` (`-a>>7` opposing Osc 1 `+` vs. Osc 2 `-` pitch drift in `vc_calc_osc`, CCR-clean `tst a`)
     - `5: Amp Trem` — Symmetric unclipped Amp Tremolo (`lfo3 - depth/2` in `[-depth, 0]`; silent-voice snap checks `VY_ENV1_LVL` so 100% square tremolo troughs never wipe `VY_ENV2_LVL`/filter states mid-note)
     - `6: LFO1+2FM` — Cross-LFO FM (LFO 3 → LFO 1 & 2 Rate in `vc_lfo_step`, guarded by `x1 != 0` so LFO 3 never self-FMs)
2. **H8S Front-Panel LFO 3 Controls, Wired 3rd LED & Native Flash Patch Persistence (`scripts/build_and_pack.py`):**
   - **Native Patch Bytes (`0x00..0xDC`, Flash-saved, verified `0x00` on Init `0x10C8A` & `100/100` `Presets/1.3.0.syx`):** `patch[0xAD]` Rate (`0x18623`), `patch[0xAE]` Wave (`0x18624`), `patch[0xAF]` Depth (`0x18625`), `patch[0xB4]` Dest (`0x1862A`); `patch[0xB5]` reserved untouched for Stage 6b LFO 3 Mode.
   - **All Synth-Mode Only (`@0x0001D288 == 0x29`; non-Synth templates pass through 100% stock):**
     - **LFO Select (`0x0B544` → `s6_lfo_sel` @ `0x13054`):** 3-way `LFO 1 → LFO 2 → LFO 3` lighting the wired 3rd LFO LED (`0x17A4D` bit 2 via stock descriptor `0x0B2A0` + `0x0B86C`), reloading `@0x0B2A0` safely after `0x0B8F2`.
     - **`Waveform` ▲ (`bit4 == 0`):** Wrap-around up-only (`0..31 → 0`) for active LFO 1, 2, or 3 with `"LFO 1/2/3 Waveform"` + stock wave name readout.
     - **`Dest` ▼ (`bit4 == 1`):** Cycles LFO 3 Dest (`0..6 → 0`) + `"LFO 3 Dest"` LCD readout — **live even while LFO 1 or 2 is selected**.
     - **Bank 2 Knobs (`0x0B574`/`0x0B59E` → `s6_lfo_knob` @ `0x13232`):** `LFO Speed` → LFO 3 Rate (`0..127`), `LFO Delay` → LFO 3 Depth (`0..127`), with `@0x1D304` preview guard and FX Menu LED clean exit (`s6_ui_prep` @ `0x1685A`).
   - **Reclaimed `>= 0x10000` Caves (`0` `< 0x10000` bytes used):** Bypassed Env 3 (`134 B`), deduped Env 1 Dec/Rel (`40 B`), deduped Env 2 Peak..Rel (`172 B`), extracted `lfo_calc_rate` (`52 B`), 2-pass LFO 1/2 HI08 dedup (`304 B`), and dead 0-XREF `0x1685A` (`32 B`); patch-recall hook at `0x14248` streams LFO 3 whenever Synth Part 1 (`@0x17AB9 != 0`) updates.
- **Verification (`PASS` on `build/verify_roundtrip_rom.bin` & `build/helloworld.bin`):**
  - **DSP:** `test_asm56367.py` `PASS`, `dsp_sim.py --check` `PASS`, `DSP56300Emu` Stage 6 `10/10` + Stage 5 `6/6` suites `PASS` (all 7 destinations incl. Entropy 4-target opposing Osc1/2 drift, symmetric Amp Trem w/ Env2/filter preserved, LFO1+2FM w/ 0 self-FM, zero ghost mod across `dest=0..7,255` at `Depth=0`), Ghidra DSP `3,100` lines / `0` undecoded / `0` `lra`.
  - **H8S:** Ghidra H8S `246` decoded instructions across all 13 Stage 6 ranges (`0` undecoded bytes), H8/300H instruction emulator **`7/7` Stage 6 suites `PASS`** (3-way LFO Select + wired 3rd LED, Wave ▲ wrap 31→0, Dest ▼ across all 3 banks, Bank 2 knobs + preview guard + FX LED exit, **bit-exact HI08 parity** of Env 1/2 & LFO 1/2 dedup vs. `stock_rom.bin` across 15 randomized free+synced trials, Init + `100/100` `Presets/1.3.0.syx` `Depth == 0` recall) + Stage 5 Suites 1–4 `PASS`.

---

## 3. Earlier Unmerged `dev` Stages (`v1.4.0..v1.4.7`)
- **`v1.4.0..v1.4.6` (Hardware-Verified):** Bootloader guardrail, Osc Character morphs, 17-wave 10×8 glyphs, Analog Envelopes, live Distortion/Filter/ADSR CGRAM, True 2-page Distortion FX Menu, `12.5 Hz` idle CPU Virus Battery + 400 ms Bolt + Synth FX Part 1 lock.
- **`v1.4.7` (Stage 5):** EQ Page 2 (`Pan Spread` + `Output Level` mirror) & simultaneous Stock Pan Mod LFO, FX Select `4 ↔ 5` + Boot Default Distortion (`4`), Live Voice Stack Meter (`CGRAM 0x05`), Live 15×8 3-Band EQ Curve + Signed Mid (`-64..+63`), Custom 20×16 X-OS Pixel Boot Logo (`0x088FC`).

---

## 4. Hardware Verification Checklist (`v1.4.8`) & Next Step
1. **Boot & Stage 5 Sanity:** Flash `dist/xstation_xos_v1.4.8.syx` (`RCVE 1.4.08`), reboot → confirm 20×16 **X-OS** logo + `X-OS 1.4.8`, Idle screen with Voice Stack + Virus Battery, Boot default Synth + Distortion (`4`), FX `4 ↔ 5` toggle, and EQ Page 2 `Pan Spread`.
2. **LFO Select & 3rd LED:** Press LFO Select repeatedly in Synth Mode → confirm `LFO 1 → LFO 2 → LFO 3 → LFO 1`, confirm **wired 3rd LFO LED** lights cleanly on LFO 3 and LCD shows `"LFO 3 Dest"` + current destination.
3. **`Waveform` ▲ & `Dest` ▼ Split:** Press `Waveform` ▲ on LFO 1, 2, and 3 → confirm wrap-around `0..31 → 0` and `"LFO 1/2/3 Waveform"` + wave name (incl. `SMTH RAND`). Press `Dest` ▼ while on LFO 1, LFO 2, and LFO 3 → confirm it always cycles `Flt Cut → Flt Res → Flt Env → Dist Drv → Entropy → Amp Trem → LFO1+2FM → Flt Cut`.
4. **Bank 2 Knobs & All 7 Destinations:** Select LFO 3, turn `LFO Speed` (Rate `0..127`) & `LFO Delay` (Depth `0..127`) → audition all 7 destinations (especially `Entropy` organic detune/filter/sag macro, `Amp Trem` clean unclipped tremolo, and `LFO1+2FM` cross-LFO FM). Save & reload patch → confirm LFO 3 Rate/Wave/Depth/Dest persist; load stock/Init patches → confirm `Depth = 0` and zero ghost modulation.
5. **Non-Synth Templates:** Switch to an Audio/Controller template → confirm LFO Select, Waveform Up/Down, Speed, and Delay remain 100% stock.
- **Next Step:** Optional **Stage 6b** (`~175–195 B` H8S, `0` DSP words) to append LFO 3 Unipolar/Bipolar (`patch[0xB5]` → `X:$0504`) and Init Phase (`X:$0501`) to `MenuBtn 3`; or after hardware sign-off, merge `dev` → `main` and publish release.
