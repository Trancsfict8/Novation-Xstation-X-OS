# Novation X-Station X-OS — H8S/2320 Resource Registry (`docs/CAVES.md`)

Single source of truth for all custom H8S/2320 ROM caves, hook sites, HD44780 CGRAM slots, and custom H8S SRAM allocations outside the permanently write-protected bootloader sector (`0x00000..0x03FFF`).

> [!IMPORTANT]
> Update this file in the **same commit** whenever any H8S cave, hook site, CGRAM slot, or custom SRAM address is added, resized, or modified (see [`docs/RULES.md`](RULES.md)).

---

## 1. Active H8S Hook & Patch Sites

| ROM Address | Stock Bytes | Patched Instruction / Data | Target | Stage / Owner | Purpose |
|---|---|---|---|---|---|
| `0x049E6..0x049E9` | `5C 00 31 78` (`bsr 0x07B62`) | `5E 01 43 10` (`jsr @0x14310`) | `C12` | Stage 2 (`v1.4.4`) | Line 1 `"Osc 1/2/3 Character "` rename in Synth Mode |
| `0x04B6A..0x04B6D` | `5C 00 3E 80` (`bsr 0x089EE`) | `5A 01 0C 02` (`jmp @0x10C02`) | `V12-P1` | V12 | Line 2 `"  0-Spread Mode-"` Pan Mod Rate readout |
| `0x04B8E..0x04B91` | `5C 00 2F DA` (`bsr 0x07B6C`) | `5E 01 3F 9E` (`jsr @0x13F9E`) | `C2+` | Stage 2 (`v1.4.4`) | Line 2 Osc/Dist/Filter/ADSR CGRAM (`0x02..0x04`) & smart readouts |
| `0x0A414..0x0A427` | `F9 00 ... F9 00` (20 B dead init) | `6A 28 ... 68 98` (14 B + 6 B nop) | In-place | Stage 4 (`v1.4.6`) | Task B: Synth-Mode (`@0x1D288 == 0x29`) boot/template FX ch = Part 1 (`@0x1B2B0 = 1`) + LED ON |
| `0x0A43A..0x0A43D` | `00 00 A6 1C` | `00 00 00 00` | — | Stage 4 (`v1.4.6`) | Unlink bypassed Delay Menu Page 2 (`@0x17C98`) |
| `0x0A5CA..0x0A5CB` | `A6 1C` | `00 00` | — | Stage 4 (`v1.4.6`) | Unlink bypassed `Delay_P1.next_page` |
| `0x0A798..0x0A799` | `A8 12` | `00 00` | — | Stage 4 (`v1.4.6`) | Unlink bypassed `Chor_P1.next_page` |
| `0x0A952..0x0A953` | `A9 A0` | `00 00` | — | Stage 4 (`v1.4.6`) | Unlink bypassed `Comp_P1.next_page` |
| `0x0AAFE..0x0AB23` | Stock Dist Edit desc (`38 B`) | Updated in-place (`Dst Type`/`Dist Mix`, `next=0xAB3C`) | `NotAvail` | Stage 3 (`v1.4.5`) | Distortion Page 1 Quick-Edit linked to Page 2 Menu (`0x0AB3C`) |
| `0x0B406..0x0B409` | `00 00 B9 BC` (FX `1/2` btn) | `00 00 AA 88` (`fx_btn12_guard`) | `Comp4` tail | Stage 4 (`v1.4.6`) | Task B: Lock FX `1/2` button in Synth Mode (`!= 0x29` passes through to `0x0B9BC`) |
| `0x0B40C..0x0B40F` | `00 00 B9 EE` (FX `1+2` btn) | `00 00 AA 90` (`fx_btn_both_guard`) | `Comp4` tail | Stage 4 (`v1.4.6`) | Task B: Lock FX `1+2` button in Synth Mode (`!= 0x29` passes through to `0x0B9EE`) |
| `0x11B4C..0x11B4F` | Stock WT uploader entry | `58 00 00 9E` (`bra 0x11BEE`) | — | Stage 1/2 (`v1.4.3`) | Skip bypassed 9-block Flash WT boot uploader (`C5`) |
| `0x13AE2..0x13AE5` | Stock Comp HI08 sender | `58 00 01 36` (`bra 0x13C1C`) | — | Stage 1/2 (`v1.4.3`) | Skip bypassed Compressor HI08 sender (`C3`) |
| `0x13C8E..0x13C91` | Stock EQ-MW HI08 sender | `58 00 00 7C` (`bra 0x13D0E`) | — | Stage 2 (`v1.4.4`) | Skip bypassed EQ-MW HI08 sender (`C4`) |
| `0x13D8A..0x13D8D` | Stock Chorus HI08 sender | `58 00 01 9E` (`bra 0x13F2C`) | — | Stage 1 (`v1.4.1`) | Skip bypassed Chorus/Phaser HI08 sender (`C1`) |
| `0x14748..0x1474B` | `5C 00 D5 16` (`bsr 0x11C62`) | `5E 00 AB 70` (`jsr @0x0AB70`) | `NotAvail` tail | Stage 4 (`v1.4.6`) | Task A: Voice-steal funnel hook (latches `@0xFFF409 = 5`, tails to `0x11C62`) |
| `0x14EB8..0x14EB9` | `55 40` (`bsr 0x14EFA`) | `00 00` (`nop`) | — | Stage 4 (`v1.4.6`) | Skip dead Delay table builder `C8` (frees `50 B` ROM + `136 B` SRAM `0x17C06..0x17C8D`) |
| `0x17134..0x17137` | `5C 00 D1 2E` (`bsr 0x14266`) | `5A 01 4E FA` (`jmp @0x14EFA`) | `C8` | Stage 4 (`v1.4.6`) | Task A: `16 ms` (`62.5 Hz`) main-loop heartbeat hook for `12.5 Hz` idle telemetry |

---

## 2. Used H8S ROM Caves (`0` External XREFs, All `>= 0x04000`)

| Cave ID | Address Range | Used / Cap | Spare | Owner / Stage | How Freed / Contents |
|---|---|---:|---:|---|---|
| `S4_BootFX` | `0x0A414..0x0A427` | `14 / 20 B` | `6 B` *(nop)* | Stage 4 (`v1.4.6`) | Dead/overwritten FX init bytes inside `0x0A3FE`; Synth-Mode Part 1 boot default |
| `Delay_P2` | `0x0A61C..0x0A679` | `94 / 94 B` | `0 B` | Stage 4 (`v1.4.6`) | Bypassed Delay Menu P2 (unlinked `0x0A5CA`/`0x0A43A`); HI08 `Y:$053C` poll + `> $5900` guard + level calc |
| `Chor_P2` | `0x0A812..0x0A845` | `44 / 52 B` | `8 B` | Stage 4 (`v1.4.6`) | Bypassed Chorus Menu P2 (unlinked `0x0A798`); procedural Virus Battery masks + `cg1`/`cg_rep` |
| `Chor_P3` | `0x0A852..0x0A885` | `46 / 52 B` | `6 B` | Stage 4 (`v1.4.6`) | Bypassed Chorus Menu P3 (unlinked `0x0A798`); 16 B Battery CGRAM `0x06..0x07` stream *(string `0x0A846` intact)* |
| `Comp_P2` | `0x0A9A0..0x0A9D3` | `50 / 52 B` | `2 B` | Stage 4 (`v1.4.6`) | Bypassed Comp Menu P2 (unlinked `0x0A952`); shared `dec_div` + `telem_not_idle` cache invalidate & decay |
| `Comp_P2b` | `0x0A9E0..0x0AA13` | `52 / 52 B` | `0 B` | Stage 4 (`v1.4.6`) | Bypassed Comp Menu P2b (unlinked `0x0A952`); DDRAM `0x89..0x8B` writer + post-draw hold decay *(string `0x0A9D4` intact)* |
| `Comp3` | `0x0AA2C..0x0AA5F` | `52 / 52 B` | `0 B` | Stage 4 (`v1.4.6`) | Orphaned 0-XREF Comp3; Idle Guard check 4 + `12.5 Hz` dispatch + 20 B Bolt CGRAM uploader *(strings `0x0AA14`/`0x0AA20`/`0x0AA60` intact)* |
| `Comp4-Str` | `0x0AA70..0x0AA87` | `24 / 24 B` | `0 B` | Stage 3 (`v1.4.5`) | Orphaned 0-XREF Comp4 desc; dedicated `"Dst Type:\0Dist Mix    :\0"` |
| `Comp4` tail | `0x0AA88..0x0AAAB` | `36 / 36 B` | `0 B` | Stage 4 (`v1.4.6`) | Orphaned 0-XREF Comp4 code; Task B FX `1/2` & `1+2` Synth-Mode guards (`26 B`) + shared `pop_tail`/`c3_exit` (`10 B`) |
| `NotAvail` | `0x0AB3C..0x0AB6F` | `52 / 52 B` | `0 B` | Stage 3 (`v1.4.5`) | Dead 0-XREF `"Not Available"` screen; Distortion Page 2 Menu (`Compensation`/`Output Level`) + 14 B `on_enter` |
| `NotAvail` tail | `0x0AB70..0x0AB79` | `10 / 10 B` | `0 B` | Stage 4 (`v1.4.6`) | Dead `NotAvail` tail; Voice-Steal Latch Stub (`0x14748` → `@0xFFF409 = 5`, `jmp @0x11C62`) |
| `C7` | `0x0DDFA..0x0DE41` | `66 / 72 B` | `6 B` | Stage 2 (`v1.4.4`) | Freed WT table; `plot_px` + `shr5_r0l`/`shr4_r0l` |
| `RevTbl` | `0x0DEF6..0x0DF0D` | `24 / 24 B` | `0 B` | Stage 2 (`v1.4.4`) | Compact `6×4 B` Reverb Type table for `Rev2Dist` |
| `C9+` | `0x0DF0E..0x0DFA1` | `144 / 148 B` | `4 B` | Stage 2 (`v1.4.4`) | Freed Reverb/Delay tables; procedural `do_adsr` (`15×8`) |
| `V12-P1` | `0x10C02..0x10C25` | `36 / 49 B` | `13 B` | V12 | Dead KS4/KS5 dump strings (`0x10C02..0x10C32`); `-Spread Mode-` router |
| `V12-P2` | `0x10C44..0x10C65` | `34 / 38 B` | `4 B` | V12 | Dead KS4/KS5 dump strings (`0x10C44..0x10C69`); `-Spread Mode-` display |
| `V12-Str` | `0x10C79..0x10C89` | `17 / 17 B` | `0 B` | V12 | Dead KS4/KS5 string; `"  0-Spread Mode-\0"` |
| `C5` | `0x11B50..0x11BED` | `158 / 158 B` | `0 B` | Stage 2 + Stage 4 | Bypassed WT boot uploader (`0x11B4C` skip); `Waves 14..16` (`150 B`) + Stage 4 S1 Bolt sprite (`8 B` @ `0x11BE6..0x11BED`) |
| `C6` | `0x11C1C..0x11C49` | `45 / 46 B` | `1 B` | Stage 2 (`v1.4.4`) | Dead WT helper; 4 Dist transfer curves (`40 B`) + `" BYP\0"` (`5 B`) |
| `C13` | `0x1389C..0x13947` | `168 / 172 B` | `4 B` | Stage 2 (`v1.4.4`) | Dead 0-XREF fn; procedural `do_filter` (`10×8`) + `OPEN` |
| `C3` | `0x13AE6..0x13C1B` | `300 / 310 B` | `10 B` | Stage 2 (`v1.4.3`) | Bypassed Comp HI08 sender (`0x13AE2` skip); `Waves 8..13` (`300 B`) |
| `C4` | `0x13C92..0x13D0D` | `120 / 124 B` | `4 B` | Stage 2 (`v1.4.4`) | Bypassed EQ-MW sender (`0x13C8E` skip); `draw_seg` + `plot_vline` |
| `C1` | `0x13D8E..0x13F2B` | `414 / 414 B` | `0 B` | Stage 2 (`v1.4.4`) | Bypassed Chorus HI08 sender (`0x13D8A` skip); `Waves 0..7` (`400 B`) + `" OPEN\0     \0\x04\0"` (`14 B`) |
| `Rev2Dist` | `0x13F42..0x13F9D` | `92 / 94 B` | `2 B` | Stage 2 (`v1.4.4`) | Compact bit-exact 2-word `0x4C4` + `0x4D0` HI08 sender |
| `C2+` | `0x13F9E..0x141AF` | `530 / 530 B` | `0 B` | Stage 2 (`v1.4.4`) | Freed Reverb+Delay HI08 sender; main `0x04B8E` dispatcher + `unpack_10x8` + `proc_enter`/`proc_finish` |
| `C11b` | `0x1424C..0x14265` | `15 / 26 B` | `11 B` | Stage 2 (`v1.4.4`) | Freed `isqrt`; `"Osc  Character "` (`15 B`) |
| `C12` | `0x14310..0x1436F` | `90 / 96 B` | `6 B` | Stage 2 (`v1.4.4`) | Dead 0-XREF fn; Line 1 `0x049E6` `"Osc X Character "` hook |
| `C8` | `0x14EFA..0x14F2B` | `48 / 50 B` | `2 B` | Stage 4 (`v1.4.6`) | Dead Delay table builder (`0x14EB8` → `nop`); Telemetry Tick Entry (`0x17134`) + Idle Guard checks 1..3 |

---

## 3. Remaining Verified Free ROM Caves

### Immediately Free Tails (`83 B` Total — Zero `lcd_overrides.json` Boundaries Affected)

| Region | Address Range | Free Bytes | Address Class | Notes |
|---|---|---:|---|---|
| `V12-P1` tail | `0x10C26..0x10C32` | `13 B` (`12 B` even) | `>= 0x10000` | Between `V12-P1` and live `0x10C33` (`SOUND RECEIVED`) |
| `C11b` tail | `0x1425B..0x14265` | `11 B` (`10 B` even) | `>= 0x10000` | After `"Osc  Character "` |
| `C3` tail | `0x13C12..0x13C1B` | `10 B` | `>= 0x10000` | After `Waves 8..13` |
| `Chor_P2` tail | `0x0A83E..0x0A845` | `8 B` | `< 0x10000` | Before `0x0A846` (`lcd_overrides.json` `"Feedback  :"`) |
| `Chor_P3` tail | `0x0A880..0x0A885` | `6 B` | `< 0x10000` | Before `0x0A886` (`Compress Ratio:`) |
| `C7` tail | `0x0DE3C..0x0DE41` | `6 B` | `< 0x10000` | Before live `0x0DE42` LUT |
| `C12` tail | `0x1436A..0x1436F` | `6 B` | `>= 0x10000` | After Line 1 hook |
| `C4` tail | `0x13D0A..0x13D0D` | `4 B` | `>= 0x10000` | After `plot_vline` |
| `C9+` tail | `0x0DF9E..0x0DFA1` | `4 B` | `< 0x10000` | Before live `0x0DFA2` LUT |
| `C13` tail | `0x13944..0x13947` | `4 B` | `>= 0x10000` | After `do_filter` |
| `V12-P2` tail | `0x10C66..0x10C69` | `4 B` | `>= 0x10000` | Before live `0x10C6A` (`RECD PROGRAM`) |
| `Comp_P2` tail | `0x0A9D2..0x0A9D3` | `2 B` | `< 0x10000` | Before `0x0A9D4` (`Hold time:`) |
| `Rev2Dist` tail | `0x13F9C..0x13F9D` | `2 B` | `>= 0x10000` | Before `C2+` |
| `C8` tail | `0x14F2A..0x14F2B` | `2 B` | `>= 0x10000` | Before `0x14F2C` |
| `C6` tail | `0x11C49` | `1 B` | `>= 0x10000` | Odd byte after `" BYP\0"` |

### Reclaimable Unreachable `lcd_overrides.json` String Pockets (`134 B` Reserve, `< 0x10000`)
These strings belong strictly to the unlinked bypassed FX Menu pages (`Delay_P2`, `Chor_P2`/`P3`, `Comp_P2`/`P2b`/`P3`/`P4`) and can be reclaimed anytime by removing their unused entries from [`config/lcd_overrides.json`](../config/lcd_overrides.json):
- `0x0A602..0x0A61B` (`26 B`: `"Stereo Width:\0"` + `"L/R Ratio:\0"` — contiguous with `Delay_P2`!)
- `0x0A7FA..0x0A811` (`24 B`: `"Mod Depth :\0"` + `"Mod Centre:\0"` — contiguous with `Chor_P2`!)
- `0x0A846..0x0A851` (`12 B`: `"Feedback  :\0"` — bridges `Chor_P2` + `Chor_P3` into `116 B`!)
- `0x0A98C..0x0A99F` (`20 B`: `"Attack  :\0"` + `"Release :\0"` — contiguous with `Comp_P2`!)
- `0x0A9D4..0x0A9DF` (`12 B`: `"Hold time:\0\0"` — bridges `Comp_P2` + `Comp_P2b`!)
- `0x0AA14..0x0AA2B` (`24 B`: `"Peak Sens :\0"` + `"Auto gain :\0"` — bridges `Comp_P2b` + `Comp3`!)
- `0x0AA60..0x0AA6F` (`16 B`: `"Manual Gain:\0\0"` + `2 B` — contiguous with `Comp3`!)

---

## 4. HD44780 CGRAM Slot Map (`0x00..0x08`)

| Slot | DDRAM Code | CGRAM Offset | Status / Owner | Assignment |
|---:|---:|---:|---|---|
| 0 | `0x08` *(alias)* | `0x00..0x07` | **Used — Stage 4** | Pop-Up Voice-Stealing / DSP Guard Lightning Bolt (`Option S1`, `8 B`) |
| 1 | `0x01` | `0x08..0x0F` | **Reserved / Avoid** | `0x01` is cursor-positioning escape byte in stock `0x007BA4` |
| 2 | `0x02` | `0x10..0x17` | **Used — Stage 2** | 10×8 Osc 17-Wave / Dist Curve / Filter Response Left; 15×8 ADSR Cols `0..4` |
| 3 | `0x03` | `0x18..0x1F` | **Used — Stage 2** | 10×8 Osc 17-Wave / Dist Curve / Filter Response Right; 15×8 ADSR Cols `5..9` |
| 4 | `0x04` | `0x20..0x27` | **Used — Stage 2** | 15×8 Live Procedural ADSR Contour Cols `10..14` |
| 5 | `0x05` | `0x28..0x2F` | **FREE** | Untouched — available for future UI glyphs |
| 6 | `0x06` | `0x30..0x37` | **Used — Stage 4** | Procedural 10×8 Virus-Style Battery CPU Load Bar (Left half) |
| 7 | `0x07` | `0x38..0x3F` | **Used — Stage 4** | Procedural 10×8 Virus-Style Battery CPU Load Bar (Right half + nub) |

---

## 5. Custom H8S SRAM Allocations & Verified Free Reserve

| Address | Size | Bank / Init | Owner | Purpose |
|---|---:|---|---|---|
| `0x00FFF408` | `1 B` | Internal RAM (`0xFFEC00..0xFFFBFF`, boot-zeroed, 16-bit short abs) | Stage 4 (`v1.4.6`) | `telem_div` — `16 ms` heartbeat divider (`N = 5` → `80 ms` / `12.5 Hz`) |
| `0x00FFF409` | `1 B` | Internal RAM (boot-zeroed, 16-bit short abs) | Stage 4 (`v1.4.6`) | `steal_hold` — Sticky voice-steal / DSP `vc_cpu_guard` hold (`5` ticks = `400 ms`) |
| `0x00FFF40A` | `1 B` | Internal RAM (boot-zeroed, 16-bit short abs) | Stage 4 (`v1.4.6`) | `telem_cache` — `0x00` = dirty/off-idle (instant repaint + Bolt upload), `1..8` = cached battery level `L0..L7 + 1` |

### Verified Free H8S SRAM Reserve
- **Internal RAM (`0x00FFF40B..0x00FFF5FF`, `~500+ B` safe):** Zero-initialized at boot (`0x01BFA..0x01C0C`), supports 4-byte 16-bit short absolute addressing (`@0xFFF4xx:16`), sits above highest static internal-RAM variable (`0xFFF406..0xFFF407`) and `> 1.5 KB` below stack base `er7 = 0x00FFFC00`.
- **External SRAM (`0x00017C06..0x00017C8D`, `136 B`):** Permanently freed when dead Delay table builder `C8` (`0x14EFA`) was disabled at `0x14EB8` (not boot-zeroed; 24-bit addressing).
