# Session Handoff — Novation X-Station X-OS `v1.4.7` (`dev`)

**Date:** 2026-12-24 | **Branch:** `dev` (pending physical hardware verification — do not merge to `main` yet)  
**Current `dev` Build:** `v1.4.7` (`dist/xstation_xos_v1.4.7.syx`, Grand Checksum **`0x039245402`**, SysEx Tag **`00 0c 07 00 00`** → flash screen **`RCVE 1.4.07`**, Global **`XStation XOS` / `1.4.7`**)  
**Last Hardware-Verified Baselines:** `dev`: `v1.4.6` (`24b7b06`, `0x039422991`); `main` / `x-os`: `v1.3.1` (`0x0392F0143`, `RCVE 1.3.01`)

---

## 1. Resource & Guardrail Snapshot
- **DSP56367 P-RAM:** **`3,585 / 3,660` P-words (`98.0%`, `75`w Main Tail free)** — **`-65`w net savings** (`-50`w retired `X_DIST_DECAY`, `-15`w stock Pan Mod + independent `X_PAN_SPREAD`), `0` undecoded Ghidra words, `0` `lra` instructions.
- **Bootloader Guardrail (`0x00000..0x03FFF`):** **`PASS`** before & after `.syx` round-trip (`0` unauthorized bytes modified).
- **CGRAM Slots (`0x00..0x08`):** `0x02..0x04` (Stage 2 + Stage 5 3-Band EQ Curve), **`0x05` (Stage 5 Voice Stack Meter)**, `0x06..0x07` (Stage 4 Virus Battery), `0x08` (Stage 4 Lightning Bolt); `0x00..0x07` temporarily hosts 20×16 Boot Logo.
- **H8S Caves & Custom SRAM:** **`70 B`** remaining verified free cave reserve; **`4 B`** boot-zeroed internal RAM used (`0xFFF408..0xFFF40B`, `~500 B` free + `136 B` ext SRAM `0x17C06..0x17C8D`). Full registry in [`docs/CAVES.md`](CAVES.md).

---

## 2. Latest Stage — `v1.4.7` (Stage 5: Final UI & Workflow Polish — 5 Features)
1. **EQ Page 2 (`Pan Spread  :` + `Output Level:` Mirror) & Independent Stock Pan Mod:**
   - Linked `EQ_P1` (`0x0ABCC`) → **`EQ_P2`** (`0x0A9D6`, automatic physical **Menu LED ON**) hosting Line 1 `Pan Spread  :` (`FX+0x20`, `patch[0xD8]`, SRAM `0x1864E`, bypassed Comp Attack — verified `0x00` on Init & `0/100` stock presets, streamed via `Rev2Dist` `0x13F42` → **`X_PAN_SPREAD` `X:$0519`**) and Line 2 `Output Level:` mirror (`+0x2C`, `X:$04F1`).
   - Restored `0x04B6A` to stock (`bsr 0x089EE`) and updated [`src/inc/voice_ctrl.inc`](../src/inc/voice_ctrl.inc) so **Pan Mod Rate/Depth LFO** runs 100% stock simultaneously with per-voice `±X_PAN_SPREAD`.
   - Retired obsolete Reverb-page `X_DIST_DECAY` last-touched logic in [`src/inc/fx_dist.inc`](../src/inc/fx_dist.inc) (`-50`w, eliminates ghost drive on stock patches) and removed obsolete `CC 25` check from `C2+`.
2. **Skip Dead FX Blocks (`4 ↔ 5`) & Boot Default Distortion (`4`):**
   - Hooked `0x0BA9A` (`fx_sel_hook` @ `0x0AA18`, Synth Mode `@0x1D288 == 0x29` only) to toggle **Distortion (`4`) ↔ EQ (`5`)** cleanly with LED updates; Audio/Controller templates (`!= 0x29`) pass through stock (`0x0B86E`).
   - Extended `0x0A414` (`boot_fx_dist` @ `0x0AA36`) so Synth Mode boots/enters directly to **Part 1 (Synth) + Distortion (`4`)** with both LEDs lit.
3. **Live Active Voice Stack Meter (`CGRAM 0x05`, Line 1 Col 8 `DDRAM 0x88`):**
   - Counts active voices `0..8` (gated + releasing tails from `0x17AF4 + v*0x12`) on each `12.5 Hz` idle tick, cached in `0x00FFF40B` (`count + 1`, `0x00` = boot/off-idle dirty), rendering **`X-OS    [V][BB][!] 000`**.
4. **Live 15×8 3-Band EQ Curve Graphic + Signed Mid Range (`-64..+63`):**
   - Procedural 3-band Bass/Mid/Treble response curve (`CGRAM 0x02..0x04` @ `DDRAM 0xC9..0xCB`, reusing Stage 2 `draw_seg`/`plot_px`) on **EQ Page 1** (`0x0ABC8`, trimmed `"Treble:"`/`"Bass  :"`) and **EQ Mid Range** (`0x0AB86`, switched to signed **`-64..+63`** via `0x0AE70`/`0x0AF4A`).
5. **Custom 20×16 X-OS Pixel Boot Logo (`0x088FC`, `>= 0x04000` Only):**
   - Boot-once hook at `0x088FC` → `boot_logo` (`0x06B48`): unpacks 8 lossless 5-bit tiles (`40 B` @ `0x10C02`) to CGRAM `0x00..0x07`, displays 2-line **`X-STATION` / `X-OS 1.4.7`** splash (`0x10C44`), holds ~0.9 s (`0x0DF92`), and returns cleanly before Idle Screen draws.
- **Verification (`PASS` on `build/verify_roundtrip_rom.bin` & `build/helloworld.bin`):**
  - **DSP:** `test_asm56367.py` `PASS`, `dsp_sim.py --check` `PASS`, `DSP56300Emu` `6/6` suites `PASS` (stock Pan Mod LFO, tempo-sync Pan LFO, independent `X_PAN_SPREAD`, simultaneous LFO+Spread, Distortion True Bypass immune to stale `X:$0500`, Tube/H-Clip/Rectif), Ghidra DSP `0` undecoded words / `0` `lra`.
  - **H8S:** Ghidra H8S `588` decoded instructions (`0` undecoded bytes), H8/300H instruction emulator **`6/6` suites `PASS`** (EQ P2 + `Rev2Dist`, FX `4 ↔ 5` + Boot Dist + non-Synth passthrough, Voice Stack `0..8` + cold-boot CGRAM `0x05` overwrite + Stage 4 Battery/Bolt, 15×8 EQ Curve + signed Mid, 64/64 Boot Logo CGRAM bytes + `0x2D0000` delay, Stages 1–3 regressions).

---

## 3. Earlier Unmerged `dev` Stages (`v1.4.0..v1.4.6`, Hardware-Verified)
- **`v1.4.0..v1.4.3`:** Bootloader guardrail, Sine/Saw Character morphs, 17-wave 10×8 Osc glyphs, RC-charge Attack & power-law Decay/Release envelopes.
- **`v1.4.4` (Stage 2):** Dynamic `"Osc 1/2/3 Character "` Line 1 + live Distortion/Filter/ADSR CGRAM (`0x02..0x04`) & `BYP`/`OPEN`.
- **`v1.4.5` (Stage 3):** True 2-page Distortion FX Menu (`Dst Type`/`Dist Mix`, `Compensation`/`Output Level` + Menu LED).
- **`v1.4.6` (Stage 4):** Live `12.5 Hz` idle CPU Virus Battery + 400 ms Lightning Bolt (`CGRAM 0x06..0x08`) + Synth FX Part 1 lock.

---

## 4. Hardware Verification Checklist (`v1.4.7`) & Next Step
1. **Boot Logo & Boot FX Default:** Flash `dist/xstation_xos_v1.4.7.syx` (`RCVE 1.4.07`), reboot → confirm 20×16 **X-OS** pixel logo + `X-OS 1.4.7` holds ~0.9 s, transitions cleanly to Idle **`X-OS    [V][BB]  000`** with **Synth (Part 1) + Distortion (`4`)** LEDs lit.
2. **FX Select `4 ↔ 5` & Non-Synth Templates:** Press FX Select Up/Down in Synth Mode → confirm instant toggle **Distortion ↔ EQ** (zero dead blocks); switch to an Audio/Controller template → confirm FX Select & `1/2`/`1+2` remain 100% stock.
3. **EQ Page 1, Signed Mid & EQ Page 2 (`Pan Spread`):** Turn EQ knob → confirm signed `-64..+63` + live 15×8 EQ curve; press FX Menu → Page 1 (`Treble:`/`Bass  :` + live curve); press FX Menu again → Page 2 (`Pan Spread  :` / `Output Level:`, physical **Menu LED ON**); turn `Mid Range:` and confirm clean return to Page 2.
4. **Simultaneous Pan Mod LFO + Pan Spread & Patch Save/Recall:** Set `Pan Mod Depth` + `Rate` (verify stock LFO sweeps stereo), then raise `Pan Spread` on EQ Page 2 → confirm voices alternate L/R around the moving LFO; save & reload patch → confirm `Pan Spread` persists; confirm Init/stock patches have `Pan Spread = 0` and clean Distortion bypass.
5. **Voice Stack Meter (`0..8`):** Play 1→8 notes with long release tail → confirm vertical bar `[V]` climbs smoothly to full 8 rows and falls as tails finish, and repaints cleanly after popups/FX menus.
- **Next Step:** After physical hardware sign-off on `v1.4.7`, consolidate `v1.4.0..v1.4.7` into `CHANGELOG.md`, merge `dev` → `main`, push `Cleanroom/` subtree to `x-os`, and publish matching `v1.4.7` standalone `.exe` & GitHub Release.
