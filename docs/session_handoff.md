# Session Handoff — Novation X-Station X-OS `v1.5.1` (`dev`, Pending HW Verification)

**Date:** 2026-12-24 | **Current Branch:** `dev` (ahead of hardware-verified `main` / `x-os` **`v1.5.0`**)  
**Latest Test Build:** **`v1.5.1`** (`dist/xstation_xos_v1.5.1.syx`, Grand Checksum **`0x0396F20E8`**, SysEx Tag **`00 0d 01 00 00`** → flash screen **`RCVE 1.5.01`**, Global **`XStation XOS` / `1.5.1`**, Boot Logo **`X-OS 1.5.1`**)  
**Last Hardware-Verified Baseline (`main` / `x-os`):** **`v1.5.0`** (`c8d17bf`, Grand Checksum `0x03965D1E2`).

---

## 1. Resource & Guardrail Snapshot (`v1.5.1`)
- **DSP56367 P-RAM:** **`3,656 / 3,660` P-words (`99.9%`, `4`w Main Tail free)** — `0` undecoded Ghidra words, `0` `lra` instructions (net `0`w delta vs. `v1.5.0` via 1-word `add #<imm` reclaims + `vc_chk_phrst` / `vc_env_step` cleanup).
- **Bootloader Guardrail (`0x00000..0x03FFF`):** **`PASS`** before & after `.syx` round-trip (`0` unauthorized bytes modified).
- **LCD Overrides, CGRAM (`0x00..0x08`), H8S Caves (`192 B` free) & Custom SRAM (`0xFFF408..0xFFF40B`):** Unchanged from `v1.5.0`; full registry in [`docs/CAVES.md`](CAVES.md).

---

## 2. `v1.5.1` Changes on `dev` (Low-Register CPU Guard & Shared Note-On Pop Fixes)
- **Faster Two-Tier `vc_cpu_guard` (`src/inc/defs.inc`, `src/inc/voice_ctrl.inc`):**
  - Root cause of low-register (`< C4`) vs. high-register (`>= C4`) CPU gap: Filter Keytrack pulling `< C4` notes below Wide-Open LP Bypass (`$40A000`, `+22.3%` emu / `~+25.6%` silicon CPU), combined with `vcg_fade` taking `63` blocks (`21.0 ms`) to shed a voice.
  - Tightened `BLK_GUARD_T1` (`$5900 → $5200`, ~72%) & `BLK_GUARD_T2` (`$6300 → $5B00`, ~80%) and sped `vcg_fade` to `asr b` (`-50%`/block) + `$004000` (`-54 dBFS`) snap floor → cuts voice shedding **7×** from **`63` blocks (`21.0 ms`) → `9` blocks (`3.00 ms`)** (`0` P-words).
- **Clickless Wide-Open LP Bypass Transitions (`src/inc/filter_zdf.inc`, `src/inc/voice_ctrl.inc`):**
  - Added branchless `fz_byp_seed` (`P:$0BFF..$0C0A`) seeding `s2..s4 = Y_VOICE_MIX[15]` and `s1 = 0` (12 dB SVF) or `Y_VOICE_MIX[15]` (24 dB Ladder) during Wide-Open LP Bypass → eliminates `BYP 1→0` zero-drop pops (`MAX |dx|`: Saw `0.4287 → 0.0019`, 12 dB `0.3850 → 0.0019`, WT `0.4130 → 0.0204`, Fresh Env 2 `0.0497 → 0.0010`).
  - Fixed hardware `Res = 0` offset (`#>$7fffff → #>$59cb00` + `1.425×` Q rescale) so active 24 dB Ladder matches Bypass at exact **`0.00 dB`** (`k = 0.000`, eliminating `-2.12 dB` `BYP 0→1` step: Saw `0.1033 → 0.0029`).
- **Clickless Retrigger & Smooth Minimum Analog Attack (`src/inc/voice_ctrl.inc`, `scripts/dsp_sim.py`):**
  - Removed redundant `VS_FILT_S1..S4` zeroing inside `vc_chk_phrst` (already cleared on voice silence) → eliminates `Start Phase != 0` retrigger pops (Saw `0.2905 → 0.0116`, WT `0.1010 → 0.0061`, `-8`w).
  - Removed `jset #$16,a1,ves_have_rate` fast-attack bypass in `vc_env_step` for a monotonic analog `Atk = 0` curve (`1.33 ms`, Saw `Atk = 0` `MAX |dx|` `0.0309 → 0.0132`, `-2`w; updated `dsp_sim.py` assertion `<= 1.5 ms`).
- **Emulator Fix (`tools/dsp56300_emu.py`):** Persisted register `bset`/`bclr` (`0x0AC040/60`) and `bchg` (`0x0BC040`) decodes for exact future DSP56367 audits.

---

## 3. Automated Verification & Hardware Test Checklist
- **Automated Verification (`v1.5.1`):** `test_asm56367.py` **PASS**, `dsp_sim.py --check` **PASS**, Ghidra DSP (`3,656`w, `0` undecoded, `0` `lra`) **PASS**, Bootloader Guardrail (`0x00000..0x03FFF`) **PASS**, `DSP56300Emu` chord-mash shedding (`3.00 ms`) & transient gates **PASS**.
- **Hardware Verification Checklist (Flash `dist/xstation_xos_v1.5.1.syx`):**
  1. Confirm flash screen `RCVE 1.5.01`, Boot Logo `X-OS 1.5.1`, Global screen `XStation XOS / 1.5.1`.
  2. Test `Osc 1 = Plain Saw + Osc 2 = Wavetable` low-register (`< C4`) chord mashing: confirm no Input 2 red-LED crackles/underruns and clean voice shedding.
  3. Test single-note & rapid retrigger Note-Ons on Plain Saw alone and Wavetable alone (`Atk = 0` & `Atk = 4`, Cutoff near/at `127` with Keytrack / Env 2, `Start Phase = 0` & `> 0`, 12 dB & 24 dB): confirm zero pops and smooth Resonance `0..127` self-oscillation.
- **Next Step:** After physical hardware sign-off on `v1.5.1`, update `CHANGELOG.md`, merge `dev → main`, push `Cleanroom/` split to `x-os`, and publish matching `X-Station-XOS-Patcher_v1.5.1.exe` + GitHub Release.
