# Session Handoff — Novation X-Station X-OS `v1.6.0` (`v1.6.0a` on `dev`)

**Date:** 2026-12-26 | **Current Branch:** `dev` (`v1.6.0a` Synth Core Polish, pre-hardware test)  
**Last Hardware-Verified Release (`main` & `x-os`):** **`v1.5.2`** (`dist/xstation_xos_v1.5.2.syx`, Grand Checksum `0x039179519`, `RCVE 1.5.02`).  
**Current `dev` Candidate Build:** **`v1.6.0`** (`dist/xstation_xos_v1.6.0.syx`, Grand Checksum **`0x0396AA254`**, SysEx Tag **`00 0e 00 00 00`** → flash screen **`RCVE 1.6.00`**, Global **`XStation XOS` / `1.6.0`**, Boot Logo **`X-OS 1.6.0`**, `xos_patcher.py` byte-identical verified).

---

## 1. Resource & Guardrail Snapshot (`v1.6.0a`)
- **DSP56367 P-RAM:** **`3,579 / 3,660` P-words (`97.8%`, `81`w Main Tail free)** — `0` undecoded Ghidra DSP words, `0` `lra` instructions. IVT1 = `60/60`w, IVT2 = `192/192`w.
- **H8S/2320 Caves & Custom SRAM:** **`1,080 B`** remaining verified free cave reserve (**`340 B < 0x10000`** incl. `60 B` `Reverb_P1`, `56 B` `Delay_P1` tail, `54 B` `Dead09EC2`, `100 B` dead 0-XREF fns, `38 B` `S5_ChorMega` tail + **`740 B >= 0x10000`** incl. `312 B` `S6b_Osc2Cave_Send`, `123 B` `S6b_Osc3Cave_Menu3`, `95 B` `S6_Env2Cave_RateEnc`, `56 B` `S6_Env3Peak`, `62 B` dead 0-XREF fns); `0` undecoded Ghidra H8S instructions across all new/patched code; **`4 B`** boot-zeroed internal RAM (`0xFFF408..0xFFF40B`). Full map in [`docs/CAVES.md`](CAVES.md).
- **Bootloader Guardrail (`0x00000..0x03FFF`):** **`PASS`** before & after `.syx` round-trip.
- **LCD Overrides (`config/lcd_overrides.json`):** **`26`** safe in-place ASCII overrides (`WT:SYNC`, `WT:GROWL`, `WT:METAL`, `WT:MONST`, `WT:ACID`, `NOISE` @ `0x0976B`).
- **CGRAM Slots (`0x00..0x08`):** `0x02..0x04` (live Osc/Dist/Filter+Notch/ADSR/EQ graphics), `0x05` (Voice Stack), `0x06` (CPU Meter), **`0x07` FREE**, `0x08` (Lightning Bolt).

---

## 2. Implemented in `v1.6.0a` (Emulation + Ghidra Verified, Pending Hardware Test)
1. **Noise LFO Waveform (LFO 1 / 2 / 3):** Shape 31 (`NOISE` @ `0x0976B`, `0` H8S code bytes) emits broadband `fs/16` white noise via shared `vc_lfsr_next` (`Y_LFSR_STATE`), respecting bipolar/unipolar & depth scaling.
2. **Colored Noise Env 2 Cutoff + Wider Sweep:** Wired `VX_O1/2/3_P_ENV2` into colored noise (`Waves 5..7`: HP / BP / HBP) at `fs/16` + 0-P-word ~5.5-octave cutoff range; Wave 4 stays raw white noise.
3. **Filter Menu Pages 3 & 4 + `12 dB Notch`:**
   - Bit-packed native Flash byte `patch[0xB2]` (`0x18628`, `0x00` legacy default) → `X_FILT_CHAR` (`X:$0509`).
   - `MenuBtn 2` (`0x0D85E` `2→4`, wrap `3 ↔ 0`): **Page 3 `Filter Model`** (`Analog` / `Digital`, saving `-64` to `-96 cyc/blk/voice` in Digital mode) and **Page 4 `Overdrive Type`** (`Tube` / `Hard` ±0.375 / `Digital` 24-bit integer wrap-around at ±0.50).
   - **`12 dB Notch` (`Type 3`):** `x_in - (2R)*v1` forced to 12 dB SVF; Synth-only `0x073B2` `LP→BP→HP→NOTCH→LP`, `0x0DAA6` `"NOTCH    "`, and procedural 10×8 Filter LCD Notch V-dip (`s7_filt_notch`, narrows with Resonance).
4. **Redesigned "Intense" Wavetables (`Waves 12..16`) + Auto-Generated Glyphs:**
   - Option W2 boot post-pass (`bio_wt_post_sub`, External SRAM 4×256w) for `WT:SYNC`, `WT:GROWL`, `WT:METAL`, `WT:MONST`, `WT:ACID`; `build_and_pack.py` auto-generates all 25 10×8 CGRAM glyphs directly from `p_wt_recipes` (synced with `dsp_sim.py`).

---

## 3. Next Steps
- **Hardware Test `dist/xstation_xos_v1.6.0.syx`:** Verify LFO 1/2/3 `NOISE`, Noise Waves 5..7 Env 2 sweep, `MenuBtn 2` Pages 3–4 (`Filter Model` / `Overdrive Type`, Save/Recall via `patch[0xB2]`), `LP→BP→HP→NOTCH` button + Notch LCD V-dip + non-Synth template pass-through, and Waves 12..16 timbres/glyphs.
- **Next Feature (`v1.6.0b`):** 3-Slot Mod Matrix funded by **`81`w DSP P-RAM** + **`1,080 B` H8S caves** (`340 B < 0x10000` + `740 B >= 0x10000`).
