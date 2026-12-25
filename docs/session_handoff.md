# Session Handoff — Novation X-Station X-OS `v1.5.2` (Audit Space Reclamation & Hygiene, `dev`)

**Date:** 2026-12-25 | **Current Branch:** `dev` (pending hardware test for `v1.5.2`)  
**Latest Build (`dev`):** **`v1.5.2`** (`dist/xstation_xos_v1.5.2.syx`, Grand Checksum **`0x039179519`**, SysEx Tag **`00 0d 02 00 00`** → flash screen **`RCVE 1.5.02`**, Global **`XStation XOS` / `1.5.2`**, Boot Logo **`X-OS 1.5.2`**)  
**Last Hardware-Verified Baseline (`main` / `x-os`):** **`v1.5.1`** (Grand Checksum `0x039705E8B`, GitHub Release `v1.5.1` + `X-Station-XOS-Patcher_v1.5.1.exe`).

---

## 1. Resource & Guardrail Snapshot (`v1.5.2`)
- **DSP56367 P-RAM:** **`3,478 / 3,660` P-words (`95.0%`, `182`w Main Tail free — `+178`w reclaimed vs `v1.5.1`)** — `0` undecoded Ghidra words, `0` `lra` instructions. IVT1 (`P:$0002..$003D`) = `60/60`w, IVT2 (`P:$0040..$00FF`) = `192/192`w.
- **Bootloader Guardrail (`0x00000..0x03FFF`):** **`PASS`** before & after `.syx` round-trip (`0` unauthorized bytes modified).
- **CGRAM Slots (`0x00..0x08`):** `0x02..0x04` (live Osc/Dist/Filter/ADSR/EQ graphics), `0x05` (Voice Stack Meter, Col 7), `0x06` (1-cell Vertical CPU Meter, Col 6), **`0x07` FREE**, `0x08` (400 ms Lightning Bolt, Col 8).
- **H8S Caves & Custom SRAM:** **`1,422 B`** remaining verified free cave reserve (**`366 B < 0x10000`** incl. `82 B` `Delay_P1`, `70 B` `Reverb_P1`, `54 B` `Dead09EC2`, `100 B` dead 0-XREF fns, `38 B` `S5_ChorMega` tail + **`1,056 B >= 0x10000`** incl. `448 B` Osc 3 & `397 B` Osc 2 mega-caves, `56 B` `S6_Env3Peak`, `62 B` dead 0-XREF fns); **`4 B`** boot-zeroed internal RAM (`0xFFF408..0xFFF40B`). Full map in [`docs/CAVES.md`](CAVES.md).

---

## 2. Implemented in `v1.5.2` (Batches 1–4b, Stage-Verified on `dev`)
- **DSP56367 Space Reclamation & Cycle Wins (`+178` P-words free, `-253` to `-742` cyc/block, 100% bit-exact audio & boot LUTs):**
  - **Batch 1 (`DSP-01/02/04/05/06` + `fx_dist` fix):** Boot-only compaction in `hw_init.inc`/`hi08.inc`/`osc_engine.inc`, atomic `bclr`/`bset` on `Y_BLOCK_READY`, 1-word `movep` on DAX regs, short `#<imm8` & `x:<X_TEMPO_RATE` encodings, zero-page promotion of `Y_VOL_MAIN_CUR/STEP`, `Y_VOL_PH_CUR`, `Y_PAN_VAL`, `Y_FX_DIST_CUR` (`Y:$003B..$003F`), removed 6 dead `Y_FX_EQ_*` equates, and added `move x0,a` in `fx_dist.inc` so LFO 3 + Dist Level > 1.0 never overshoots the smoother.
  - **Batch 2 (`DSP-03/07/08/09` + `fx_eq` bypass clear):** Compacted IVT1 (`P:$0002..$003D`) & IVT2 (`P:$0040..$00FF`) to relocate `bio_clr_256` (`6w`) + `owf_fold_1` (`12w`) out of `P:$0100+`; added `rep #$08` `Y_FX_EQ_L/R` state clear on 0 dB EQ bypass; hoisted `inc2` + `a2` wrap-bit check in `voice_audio.inc` Hard Sync (`-742` cyc/blk!); converted `osc_w9_fatsaw` to nested hardware `do #$02`; applied short encodings in `fx_dist`/`filter_zdf`/`osc_engine`.
  - **Batch 3 (`DSP-10/11`):** MSB-aligned DSP-private `VS_FLAGS` (`b0..6` → `b16..22`, `-48` cyc/blk) and loop-rolled `DMA1..3` boot init (`do #$03`).
- **H8S/2320 ROM Cave Reclamation & Tooling (`+1,186 B` net free, `60/60` H8/300H Emu HI08 parity):**
  - **`H8S-01` (`+816 B` net `>= 0x10000`):** Full 630-byte Osc 1/2/3 HI08 body deduplication (`0x12244..0x124B9` shared via `S6_OscDedup_Drv` @ `0x124C2` [64 B], `8` unstrided `er6→er4` nibble patches, and `osc_lin_rd`), relocating `S6b_Osc2Cave_Send` (`0x12502`) & `S6b_Osc3Cave_Menu3` (`0x12748`) to open **`397 B`** + **`448 B`** contiguous mega-caves (`60/60` Note-On & Dirty-Bit bit-for-bit HI08 parity vs `stock_rom.bin`).
  - **`H8S-02/03/04/05`:** Unlinked bypassed `Delay_P1`/`Reverb_P1` (`+152 B < 0x10000`; pruned 4 unlinked strings in `config/lcd_overrides.json`), skipped bypassed Note-On `VX_ENV3_PEAK` (`0x134AC`, `+56 B >= 0x10000`), and registered verified 0-XREF dead caves (`+100 B < 0x10000`, `+62 B >= 0x10000`).
  - **`H8S-06` (`build_patched_rom()` unification):** Extracted shared `build_patched_rom()` in `scripts/build_and_pack.py` and wired `patcher/xos_patcher.py` to call it (verified 100% byte-identical `.syx`).

---

## 3. Hardware Verification Checklist & Next Steps
- [ ] Flash `dist/xstation_xos_v1.5.2.syx` (`RCVE 1.5.02`, Global `1.5.2`, Boot Logo `X-OS 1.5.2`), sanity-check Osc 1/2/3 pitch/wave/PW/modulations, Hard Sync, Fat Saw, Distortion + LFO 3 `Dist Drv`, 3-Band EQ bypass/re-engage, and `MenuBtn 3` Pages 14–15.
- **Funded Headroom for Future Features (e.g., Additional Filter Characters):** **`182`w DSP P-RAM**, **`1,422 B` H8S ROM caves** (`366 B < 0x10000` + `1,056 B >= 0x10000`), and freed **`CGRAM 0x07`**.
