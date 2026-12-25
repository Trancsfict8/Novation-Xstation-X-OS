# Session Handoff — Novation X-Station X-OS `v1.5.1` (`dev`, Pending HW Verification)

**Date:** 2026-12-24 | **Current Branch:** `dev` (ahead of hardware-verified `main` / `x-os` **`v1.5.0`**)  
**Latest Test Build:** **`v1.5.1`** (`dist/xstation_xos_v1.5.1.syx`, Grand Checksum **`0x039705E8B`**, SysEx Tag **`00 0d 01 00 00`** → flash screen **`RCVE 1.5.01`**, Global **`XStation XOS` / `1.5.1`**, Boot Logo **`X-OS 1.5.1`**)  
**Last Hardware-Verified Baseline (`main` / `x-os`):** **`v1.5.0`** (`c8d17bf`, Grand Checksum `0x03965D1E2`).

---

## 1. Resource & Guardrail Snapshot (`v1.5.1`)
- **DSP56367 P-RAM:** **`3,656 / 3,660` P-words (`99.9%`, `4`w Main Tail free)** — `0` undecoded Ghidra words, `0` `lra` instructions.
- **Bootloader Guardrail (`0x00000..0x03FFF`):** **`PASS`** before & after `.syx` round-trip (`0` unauthorized bytes modified).
- **CGRAM Slots (`0x00..0x08`):** `0x02..0x04` (live Osc/Dist/Filter/ADSR/EQ graphics), `0x05` (Voice Stack Meter, Col 7), `0x06` (1-cell Vertical CPU Meter, Col 6), **`0x07` FREE** (reclaimed in `v1.5.1`), `0x08` (400 ms Lightning Bolt, Col 8); `0x00..0x07` temporarily hosts the 20×16 Boot Logo.
- **H8S Caves & Custom SRAM:** **`236 B`** remaining verified free cave reserve (`114 B < 0x10000` incl. `54 B` `Dead09EC2` + `38 B` `S5_ChorMega` tail + `12 B` `S5_CompMega` tail, plus `122 B >= 0x10000`); **`4 B`** boot-zeroed internal RAM (`0xFFF408..0xFFF40B`). Full map in [`docs/CAVES.md`](CAVES.md).

---

## 2. `v1.5.1` Changes on `dev` (DSP Fixes + H8S UI/LCD Polish)
- **DSP Low-Register CPU Guard & Shared Note-On Pop Fixes (`src/inc/`, `tools/dsp56300_emu.py`, `scripts/dsp_sim.py`):**
  - Tightened `BLK_GUARD_T1`/`T2` (`$5200/$5B00`, ~72%/80%) and sped `vcg_fade` (`asr b` `-50%`/blk + `$004000` floor) → **7× faster voice shedding** (`63` blocks / `21.0 ms` → **`9` blocks / `3.00 ms`**).
  - Added branchless `fz_byp_seed` (`P:$0BFF..$0C0A`) in `filter_zdf.inc` seeding `s2..s4 = Y_VOICE_MIX[15]` & `s1 = 0` (12 dB) / `Y_VOICE_MIX[15]` (24 dB) during Wide-Open LP Bypass + fixed hardware `Res = 0` offset (`$59CB00` + `1.425×` Q rescale) → eliminates `BYP 1↔0` pops (`MAX |dx|` Saw `0.4287 → 0.0019`, `0.1033 → 0.0029`; WT `0.4130 → 0.0204`).
  - Removed redundant `VS_FILT_S1..S4` zeroing in `vc_chk_phrst` (retrigger `MAX |dx|` Saw `0.2905 → 0.0116`, WT `0.1010 → 0.0061`) and removed `jset #$16` fast-attack bypass in `vc_env_step` (`1.33 ms` smooth `Atk = 0`).
  - Persisted register `bset`/`bclr` (`0x0AC040/60`) and `bchg` (`0x0BC040`) decodes in `tools/dsp56300_emu.py`.
- **H8S-Only UI/LCD Polish (`scripts/build_and_pack.py`, `config/lcd_overrides.json`, `docs/CAVES.md`):**
  - **Idle-Screen Telemetry Redesign:** Replaced 2-cell horizontal battery (`CGRAM 0x06..0x07`) with a matched 5-px **1-cell vertical CPU bar meter** (`CGRAM 0x06`, freeing **`CGRAM 0x07`** + **`44 B`** of `< 0x10000` ROM caves): `0..8` levels (`r0h / 13`), filling rows `7→1` solid (`0x1F`) with `#.#.#` (`0x15`) on row `0` in the top ~10% (`>= $6800`), Bolt guard synced to `> $5200`, left-shifted to Line 1 **Cols `6..8`**: `X-OS  [C][V][!]    000`.
  - **Wave 9 Rename:** In-place LCD override `0x095EF` updated from `"VIRUS SAW "` → **`"Fat Saw   "`**.
  - **20×16 `X-OS` Boot Emblem (`0x088FC`):** Redesigned 8 packed 5×8 tiles (`6 px X + 1 px gap + 6 px O + 1 px gap + 6 px S`, rows `2..13` centered with 2 px top/bottom margin and no bottom underline bar).

---

## 3. Automated Verification & Hardware Test Checklist
- **Automated Verification (`v1.5.1`):** `test_asm56367.py` **PASS**, `dsp_sim.py --check` **PASS**, Ghidra DSP (`3,656`w, `0` undecoded, `0` `lra`) **PASS**, Bootloader Guardrail (`0x00000..0x03FFF`) **PASS**, `DSP56300Emu` shedding (`3.00 ms`) & transient gates **PASS**, H8/300H instruction emulator (all 9 CPU levels `L0..L8` + `#.#.#` cap, Voice `0..8`, Cols `6..8` DDRAM, `CGRAM 0x07` untouched, 64 B boot emblem unpack & splash string, stack balanced) **PASS**.
- **Hardware Verification Checklist (Flash `dist/xstation_xos_v1.5.1.syx`):**
  1. Confirm flash screen `RCVE 1.5.01`, redesigned balanced `X-OS` 20×16 boot emblem + `X-OS 1.5.1`, Global screen `XStation XOS / 1.5.1`.
  2. Confirm idle screen Line 1 layout `X-OS  [C][V][!]    000` (Cols `6..8`: CPU bar, Voice bar, Bolt), `#.#.#` top row near CPU ceiling, and Wave 9 label `"Fat Saw"`.
  3. Test low-register (`< C4`) chord mashing on `Osc 1 = Plain Saw + Osc 2 = Wavetable` (no red-LED crackles) and single-note / retrigger Note-Ons (`Atk = 0` & `4`, Cutoff near/at `127`, `Start Phase = 0` & `> 0`, 12 dB & 24 dB) for zero pops.
- **Next Step:** Await physical hardware sign-off on `v1.5.1`; then update `CHANGELOG.md`, merge `dev → main`, push `Cleanroom/` split to `x-os`, and publish `X-Station-XOS-Patcher_v1.5.1.exe` + GitHub Release.
