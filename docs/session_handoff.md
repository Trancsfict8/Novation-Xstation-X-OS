# Session Handoff — Novation X-Station X-OS `v1.5.1` (Hardware-Verified, `main` / `x-os` Synced)

**Date:** 2026-12-24 | **Current Branch:** `dev` (in sync with hardware-verified `main` / `x-os` **`v1.5.1`**)  
**Latest Release Build:** **`v1.5.1`** (`dist/xstation_xos_v1.5.1.syx`, Grand Checksum **`0x039705E8B`**, SysEx Tag **`00 0d 01 00 00`** → flash screen **`RCVE 1.5.01`**, Global **`XStation XOS` / `1.5.1`**, Boot Logo **`X-OS 1.5.1`**)  
**Last Hardware-Verified Baseline (`main` / `x-os`):** **`v1.5.1`** (Grand Checksum `0x039705E8B`, GitHub Release `v1.5.1` + `X-Station-XOS-Patcher_v1.5.1.exe`).

---

## 1. Resource & Guardrail Snapshot (`v1.5.1`)
- **DSP56367 P-RAM:** **`3,656 / 3,660` P-words (`99.9%`, `4`w Main Tail free)** — `0` undecoded Ghidra words, `0` `lra` instructions.
- **Bootloader Guardrail (`0x00000..0x03FFF`):** **`PASS`** before & after `.syx` round-trip (`0` unauthorized bytes modified).
- **CGRAM Slots (`0x00..0x08`):** `0x02..0x04` (live Osc/Dist/Filter/ADSR/EQ graphics), `0x05` (Voice Stack Meter, Col 7), `0x06` (1-cell Vertical CPU Meter, Col 6), **`0x07` FREE** (reclaimed in `v1.5.1`), `0x08` (400 ms Lightning Bolt, Col 8); `0x00..0x07` temporarily hosts the 20×16 Boot Logo.
- **H8S Caves & Custom SRAM:** **`236 B`** remaining verified free cave reserve (`114 B < 0x10000` incl. `54 B` `Dead09EC2` + `38 B` `S5_ChorMega` tail + `12 B` `S5_CompMega` tail, plus `122 B >= 0x10000`); **`4 B`** boot-zeroed internal RAM (`0xFFF408..0xFFF40B`). Full map in [`docs/CAVES.md`](CAVES.md).

---

## 2. Shipped in `v1.5.1` (Hardware-Verified)
- **DSP Low-Register CPU Guard & Shared Note-On Pop Fixes:**
  - Tightened `BLK_GUARD_T1`/`T2` (`$5200/$5B00`, ~`72% / 80%`) and sped `vcg_fade` (`asr b` `-50%`/blk + `$004000` floor) → **7× faster voice shedding** (`21.0 ms` → **`3.00 ms`**).
  - Added branchless `fz_byp_seed` (`P:$0BFF..$0C0A`) seeding `s1..s4` during Wide-Open LP Bypass + fixed hardware `Res = 0` offset (`$59CB00` + `1.425×` Q rescale) → eliminates `BYP 1↔0` pops.
  - Removed redundant `VS_FILT_S1..S4` zeroing in `vc_chk_phrst` (clickless Osc Start Phase retrigger) and removed `jset #$16` fast-attack bypass in `vc_env_step` (click-free **`1.33 ms`** `Atk = 0`).
  - Persisted register `bset`/`bclr` (`0x0AC040/60`) and `bchg` (`0x0BC040`) decodes in `tools/dsp56300_emu.py`.
- **H8S-Only UI/LCD Polish:**
  - Replaced 2-cell horizontal battery (`CGRAM 0x06..0x07`) with a matched 5-px **1-cell vertical CPU bar meter** (`CGRAM 0x06`, freeing **`CGRAM 0x07`** + **`44 B`** of `< 0x10000` caves), `#.#.#` (`0x15`) top-10% ceiling row, Bolt synced to `> $5200`, shifted left to Line 1 Cols `6..8` (`X-OS  [C][V][!]    000`).
  - Renamed Wave 9 (`0x095EF`) `"VIRUS SAW"` → **`"Fat Saw"`** and redesigned the 20×16 `X-OS` boot splash emblem (`0x088FC`) with balanced `6+1+6+1+6` proportions and no bottom underline.

---

## 3. Next Steps
- Clean baseline ready on `dev` (synced with `main` and `x-os` `v1.5.1`).
- Available headroom for future work: `4`w DSP Main Tail, **`236 B`** H8S ROM cave reserve (`114 B < 0x10000`), and freed **`CGRAM 0x07`**.
