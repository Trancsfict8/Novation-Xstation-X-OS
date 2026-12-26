# Session Handoff — Novation X-Station X-OS `v1.5.2` (Hardware-Verified `main` Release)

**Date:** 2026-12-26 | **Current Branch:** `dev` (in sync with `main` / `x-os` @ `v1.5.2`)  
**Current Hardware-Verified Release (`main` & `x-os`):** **`v1.5.2`** (`dist/xstation_xos_v1.5.2.syx`, Grand Checksum **`0x039179519`**, SysEx Tag **`00 0d 02 00 00`** → flash screen **`RCVE 1.5.02`**, Global **`XStation XOS` / `1.5.2`**, Boot Logo **`X-OS 1.5.2`**, GitHub Release `v1.5.2` + `X-Station-XOS-Patcher_v1.5.2.exe`).

---

## 1. Resource & Guardrail Snapshot (`v1.5.2`)
- **DSP56367 P-RAM:** **`3,478 / 3,660` P-words (`95.0%`, `182`w Main Tail free — `+178`w reclaimed vs `v1.5.1`)** — `0` undecoded Ghidra words, `0` `lra` instructions. IVT1 (`P:$0002..$003D`) = `60/60`w, IVT2 (`P:$0040..$00FF`) = `192/192`w.
- **Bootloader Guardrail (`0x00000..0x03FFF`):** **`PASS`** before & after `.syx` round-trip (`0` unauthorized bytes modified).
- **LCD Overrides (`config/lcd_overrides.json`):** **`25`** safe in-place ASCII overrides.
- **CGRAM Slots (`0x00..0x08`):** `0x02..0x04` (live Osc/Dist/Filter/ADSR/EQ graphics), `0x05` (Voice Stack Meter, Col 7), `0x06` (1-cell Vertical CPU Meter, Col 6), **`0x07` FREE**, `0x08` (400 ms Lightning Bolt, Col 8).
- **H8S Caves & Custom SRAM:** **`1,422 B`** remaining verified free cave reserve (**`366 B < 0x10000`** incl. `82 B` `Delay_P1`, `70 B` `Reverb_P1`, `54 B` `Dead09EC2`, `100 B` dead 0-XREF fns, `38 B` `S5_ChorMega` tail + **`1,056 B >= 0x10000`** incl. `448 B` Osc 3 & `397 B` Osc 2 mega-caves, `56 B` `S6_Env3Peak`, `62 B` dead 0-XREF fns); **`4 B`** boot-zeroed internal RAM (`0xFFF408..0xFFF40B`). Full map in [`docs/CAVES.md`](CAVES.md).

---

## 2. Shipped in `v1.5.2` (Hardware-Verified)
- **DSP56367 P-RAM Compaction & Cycle Wins (`+178`w → `182`w free, `-253` to `-742` cyc/block):** IVT1/IVT2 packing (`bio_clr_256` + `owf_fold_1`), zero-page scalar promotion (`Y:$003B..$003F`), boot/DAX/short-encoding compaction, loop-rolled `DMA1..3`, hoisted `a2` Hard Sync (`-742` cyc/blk), hardware `DO #$02` Fat Saw, MSB-aligned `VS_FLAGS` (`-48` cyc/blk).
- **Audio Edge-Case Fixes:** `fx_dist.inc` drive-smoother clamp (`move x0,a`) preventing LFO 3 + Dist Level > 1.0 overshoot; `fx_eq.inc` `rep #$08` state clear on 0 dB True Bypass.
- **H8S/2320 Cave Reclamation (`+1,186 B` → `1,422 B` free) & Unified Builder:** Full 630 B Osc 1/2/3 HI08 body dedup (`60/60` H8/300H Emu parity), unlinked bypassed `Delay_P1`/`Reverb_P1`, skipped Note-On `VX_ENV3_PEAK`, registered 0-XREF dead caves, and shared `build_patched_rom()` wired into both `scripts/build_and_pack.py` and `patcher/xos_patcher.py`.

---

## 3. Ready for Next Development Stage (`dev`)
- Working tree clean on `dev` (synced to `main` @ `v1.5.2`).
- **Funded Headroom for Future Features (e.g., Additional Filter Characters):** **`182`w DSP P-RAM**, **`1,422 B` H8S ROM caves** (`366 B < 0x10000` + `1,056 B >= 0x10000`), and freed **`CGRAM 0x07`**.
