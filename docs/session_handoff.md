# Session Handoff — Novation X-Station X-OS `v1.7.1` (`dev` — Awaiting Hardware Verification)

**Date:** 2026-12-29 | **Current Branch:** `dev` (`v1.7.1` built & verified in emulators; do NOT merge/push to `main` or `x-os` until hardware-verified)  
**Latest `dev` Build:** **`v1.7.1`** (`dist/xstation_xos_v1.7.1.syx`, Grand Checksum **`0x039A7E5AE`**, SysEx Tag **`00 0f 01 00 00`** → flash screen **`RCVE 1.7.01`**, Global **`XStation XOS` / `1.7.1`**, Boot Logo **`X-OS 1.7.1`**, `.syx` SHA-256 `d697391592d84d7e4b2ca04923cacccbd8b3b679c23710f944980dee26da80c7`).  
**Latest Hardware-Verified Release (`main` & `x-os`):** **`v1.6.3`** (`0x039968EE3`).

---

## 1. Resource & Verification Snapshot (`v1.7.1`)
- **DSP56367 P-RAM:** **`3,659 / 3,660` P-words (`100.0%`, `1`w Main Tail free)** — `0` undecoded Ghidra DSP instructions, `0` `lra` instructions. IVT1 = `60/60`w, IVT2 = `192/192`w. PolyBLEP/PolyBLAMP, `SSAW7`, and 96 kHz 2× OS Distortion preserved 100% intact.
- **DSP56300Emu 8-Voice Cycles (32-sample block, 48 kHz budget `72,534` cyc):**
  - `0` active Mod Matrix + 24 dB Ladder: `9,580` ctrl + `43,434` render = `53,014` (**`73.1%`**)
  - `3` active Mod Matrix + 24 dB Ladder: `10,004` ctrl + `43,434` render = `53,438` (**`73.7%`**)
  - `3` active Mod Matrix + 4-Stage Phaser: `9,636` ctrl + `36,306` render = `45,942` (**`63.3%`**)
- **H8S/2320 Caves & Custom SRAM:** **`377 B`** verified free cave reserve (**`179 B < 0x10000`** + **`198 B >= 0x10000`**); **`6 B`** internal RAM (`0xFFF408..0xFFF40D`). Full map in [`docs/CAVES.md`](CAVES.md).
- **All Automated Gates PASS:** `test_asm56367.py`, `dsp_sim.py --check` (all 26 gates incl. `v1.7.1` live `DSP56300Emu` `Common=ON` free-run, `Delay=0` Block-0 instant 100% @ 48k/44.1k/OneShot, Wide-Open Bypass `VS_FILT_CUR` tracking, and `LFO 3 Delay` Note-On reset with zero Block-0 spike), `build_and_pack.py --verify-ghidra` (0 undecoded DSP & H8S words), live-ROM H8/300H MenuBtn 3 P16 regression suite (`0 <-> 16` wrap, P15/P16 LCD draw, `0..127` clamp, HI08 `X:$0505` @ 48k/44.1k, `0x17070` WRITE & `0xDD`-byte Flash recall survival), bootloader guardrail `PASS`, and `xos_patcher.py --self-test` byte-identical parity.

---

## 2. Highlights Built in `v1.7.1` (`dev`)
- **Fix 1 — True Free-Running Global LFO 1 & 2 (`Common = ON`):** Added DSP-private `Y_GLFO1_PH`/`Y_GLFO2_PH` (`Y:$0538..$0539`) and `Y_GLFO_VBASE` (`Y:$000F`, latched in `vc_active`), advancing both phases once per 32-sample block at `cub_done` (after `cub_voice_loop` for exact `0`-block skew). Eliminates idle-voice phase freeze, stale round-robin staccato wakes, and H8S `0x14512` `FIRST NOTE` staccato overwrites of `Y:$007F`/`Y:$0082`, while keeping `Common = OFF` per-voice KeySync 100% intact.
- **Fix 2A — Instant 100% LFO 1/2/3 on Block 0 at `Delay = 0`:** Added `VX_LFOx_DELAY >= $100000` (and uninit LFO 3 `DELAY|DSYNC == 0`) guard at `vls_no_fm` forcing `VY_LFOx_DLY = $7FFFFF`, eliminating the `3.33–4.00 ms` Fade-In cutoff catch-up slew and `2.67 ms` One-Shot/Gate-Delay mute at `Delay = 0` while preserving `Delay >= 1` (`<= $0EC000`) at both 44.1 kHz and 48 kHz.
- **Fix 2B — Wide-Open LP Bypass `VS_FILT_CUR` Tracking:** Added `jset #$04,y:<Y_TMP3,vcf_sm_snap` at `vcf_sm_go` so exiting Wide-Open LP Bypass (`1 -> 0`) never glitches from a stale frozen cutoff.
- **LFO 3 Delay (`0..127`, Every Note-On Reset, `MenuBtn 3` Page 16):** Assigned clean `0x00`-default `patch[0x59]` (`0x185CF`, 0 FX/CTL/MB/code refs, verified `0x00` on ROM Init & 100/100 `Presets/1.3.0.syx`), bumped `0x0D85F` `0x10 → 0x11` (`0 ↔ 16` wrap), added shared `s7d_dr_p1516` (`Dead09EC2`) & stock `lfo_calc_delay` (`Dead09BA6`) streaming `X_LFO3_DELAY` (`X:$0505`), and added pre-LFO-3 8-voice `VX_FLAGS` bit 7 trigger scan in `ctrl_update_block` for zero Block-0 spikes.
- **Earlier Unmerged `dev` Highlights (`v1.7.0`):** 32-sample block engine + zero-page compaction, Analog `c = 0.50` 24 dB resonance bass comp, Per-Voice 4-Stage Phaser (`Type 4`), Mod Matrix `FLTDC`/`FLTSU`/`M2AMT`/`M3AMT` + `>` 5-char layout, `MenuBtn 4` P7 `Arp Time Div`, and Osc 1/2/3 Semitone `-24..+24`.

---

## 3. Hardware Verification Checklist (Before Merging `v1.7.1` to `main` / `x-os`)
1. Flash `dist/xstation_xos_v1.7.1.syx` (`RCVE 1.7.01`); verify Boot Logo `X-OS 1.7.1`, Global `1.7.1`, and idle `[C][V]` telemetry.
2. **Staccato `LFO 2 → Filter Cutoff` (`Init Phase != 0`, `Delay = 0`, `Common = ON`):** Play staccato notes across round-robin voices — verify continuous free-running LFO phase (zero reset/freeze between notes) and instant Block-0 cutoff attack (zero catch-up chirp); toggle `Common = OFF` + `KeySync = ON` and verify clean per-voice `Init Phase` reset; set `LFO 2 Delay >= 1` and verify smooth fade-in.
3. **Wide-Open LP Bypass Exit:** Sweep Filter Cutoff up to `OPEN` (`127`, Res `0`, Drv `0`) and back down via LFO 2 / knob — verify glitch-free transition.
4. **LFO 3 Delay (`MenuBtn 3` Page 16):** Press LFO Menu → Page Down from Page 0 to wrap directly to Page 16 `"LFO 3 Delay"` (`0..127`): verify `0` is instant 100%, `> 0` resets cleanly on every Note-On and smoothly fades in LFO 3 (both panel dests and Mod Matrix `LFO3`), and persists across `WRITE` save/recall.
5. Verify `v1.7.0` features: 8-voice `SSAW7` + 24 dB Analog `c = 0.50` bass retention + 96 kHz Distortion, `PHASER` (`Type 4`) + 2-notch LCD glyph, Mod Matrix `FLTDC`/`FLTSU`/Cross-Mod `M2AMT`/`M3AMT`, `MenuBtn 4` P7 `Arp Time Div`, and Osc Semitone `-24..+24`.
