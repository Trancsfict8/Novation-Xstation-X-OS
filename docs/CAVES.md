# Novation X-Station X-OS — H8S/2320 Resource Registry (`docs/CAVES.md`)

Single source of truth for all custom H8S/2320 ROM caves, hook sites, HD44780 CGRAM slots, and custom H8S SRAM allocations outside the permanently write-protected bootloader sector (`0x00000..0x03FFF`).

> [!IMPORTANT]
> Update this file in the **same commit** whenever any H8S cave, hook site, CGRAM slot, or custom SRAM address is added, resized, or modified (see [`docs/RULES.md`](RULES.md)).

---

## 1. Active H8S Hook & Patch Sites

| ROM Address | Stock Bytes | Patched Instruction / Data | Target | Stage / Owner | Purpose |
|---|---|---|---|---|---|
| `0x049E6..0x049E9` | `5C 00 31 78` (`bsr 0x07B62`) | `5E 01 43 10` (`jsr @0x14310`) | `C12` | Stage 2 (`v1.4.4`) | Line 1 `"Osc 1/2/3 Character "` rename in Synth Mode |
| `0x04B8E..0x04B91` | `5C 00 2F DA` (`bsr 0x07B6C`) | `5E 01 3F 8A` (`jsr @0x13F8A`) | `C2+` | Stage 2/5 (`v1.4.7`) | Line 2 Osc/Dist/Filter/ADSR CGRAM (`0x02..0x04`) & smart readouts (CC 25 retired) |
| `0x073B2..0x073B9` | `78 60 6A 21 00 00 00 12` | `5E 01 25 BE 00 00 00 00` (`jsr @0x125BE; 2×nop`) | `S6b_Osc2Cave_Send` | `v1.6.0a`/`v2.0.0` | Synth-only (`@0x1D288 == 0x29`) Filter Type button `max = 3` (`LP → BP → HP → NOTCH → LP`); non-Synth stock |
| `0x07F38..0x07F3F` | `78 60 6A 2D 00 00 00 11` | `5E 01 20 FC 00 00 00 00` (`jsr @0x120FC; 2×nop`) | `S7c_OscPitchCave` | `v1.7.0` | Synth-only Osc 1/2/3 Semitone (`CC 40/48/56`) encoder clamp widen `[52, 76] → [40, 88]` (`-24..+24`, `64 = 0`) |
| `0x080F6..0x080FF` | `6A 2E 00 01 F2 94 5A 00 D9 5C` | `5A 01 6A 06 00 00 00 00 00 00` (`jmp @0x16A06; 3×nop`) | `S7b_16A06_PopupRet` | `v1.6.0b` | `POPUP_ARM` menu-return hook (`mm_popup_ret`): returns to `mm_draw_menu` if `@0x190D8 == MM_DESC`, else stock `0x0D95C` |
| `0x088FC..0x088FF` | `5C 00 AB C0` (`bsr 0x034C0`) | `5E 00 6B 48` (`jsr @0x06B48`) | `DeadPadFn` | Stage 5 (`v1.4.7`) | Boot-once `>= 0x04000` custom 20×16 **X-OS** pixel logo + live `VERSION` splash (~0.9 s) |
| `0x08AB8..0x08ABF` | `78 60 6A 21 00 00 00 12` | `5E 01 20 E4 00 00 00 00` (`jsr @0x120E4; 2×nop`) | `S7c_OscPitchCave` | `v1.7.0` | Synth-only Osc 1/2/3 Semitone (`CC 40/48/56`) pot scaler widen `[52, 76] → [40, 88]` (`-24..+24`, `64 = 0`) |
| `0x0A414..0x0A427` | `F9 00 ... F9 00` (`20 B` dead) | `6A 28 ... 58 00 06 08` (`20 B`) | `S5_CompMega` | Stage 4/5 (`v1.5.1`) | Synth Mode (`@0x1D288 == 0x29`): default Part 1 (`@0x1B2B0 = 1`) + Distortion (`4`) + LEDs |
| `0x0A42C..0x0A42F` | `00 00 A5 C6` | `00 00 00 00` | — | `v1.5.2` (`H8S-02`) | Unlink bypassed `Delay_P1` init ptr (`@0x17C94`, frees `0x0A5A0..0x0A5F1` = `82 B`) |
| `0x0A43A..0x0A43D` | `00 00 A6 1C` | `00 00 00 00` | — | Stage 4 (`v1.4.6`) | Unlink bypassed Delay Menu Page 2 (`@0x17C98`) |
| `0x0A524..0x0A525` | `A5 C6` | `00 00` | — | `v1.5.2` (`H8S-02`) | Unlink bypassed `Delay_Level.next_page` (`Delay_P1`) |
| `0x0A5CA..0x0A5CB` | `A6 1C` | `00 00` | — | Stage 4 (`v1.4.6`) | Unlink bypassed `Delay_P1.next_page` |
| `0x0A68C..0x0A68D` | `A6 C4` | `00 00` | — | `v1.5.2` (`H8S-02`) | Unlink bypassed `Reverb_Level.next_page` (`Reverb_P1`, frees `0x0A6AE..0x0A6E9` + `0x0A6EE..0x0A6F7` = `70 B`) |
| `0x0A74E..0x0A74F` | `A7 94` (`Chor_P1`) | `A5 B0` (`PHASER_P1`) | `S7_DelayP1_TypeStr` | Stage 5 / `v2.0.0` | Relinked FX Block 2 `Chor_Level.next_page` → `PHASER_P1` (`Phaser Rate`/`Feedback` → `PHASER_P2` `0x087A2`) |
| `0x0A89A..0x0A89B` | `A9 34` | `00 00` | — | Stage 5 (`v1.4.7`) | Unlink bypassed `Comp_P1` (`0x0A934`) so `S5_CompMega` spans `0x0A934..0x0AA6F` |
| `0x0AAFE..0x0AB23` | Stock Dist Edit desc (`38 B`) | Updated in-place (`Dst Type`/`Dist Mix`, `next=0xAB3C`) | `NotAvail` | Stage 3 (`v1.4.5`) | Distortion Page 1 Quick-Edit linked to Page 2 Menu (`0x0AB3C`) |
| `0x0AB8C..0x0AB8D` | `AB 9A` (`eq_mid_enter`) | `A6 02` (`S5_EqMidEnter`) | `S5_EqMidEnter` | Stage 5 (`v1.4.7`) | EQ Mid Range signed `-64..+63` (`0x0AE70`/`0x0AF4A`) + live 15×8 EQ curve + EQ P2 Menu LED |
| `0x0ABCC..0x0ABCD` | `00 00` (`EQ_P1.next_page`) | `A9 D0` (`EQ_P2`) | `S5_CompMega` | Stage 5 (`v1.5.1`) | Link EQ Page 1 → EQ Page 2 (`Pan Spread  :` `+0x20` / `Output Level:` `+0x2C`, Menu LED ON) |
| `0x0ABE8..0x0ABED` | `B0 BA AF 4A AF 4A` | `A7 E8 A7 EE A7 EE` | `S5_ChorMega` | Stage 5 (`v1.5.1`) | EQ Page 1 `draw2` & `knob1`/`knob2` hooks for live 15×8 3-band EQ curve (`CGRAM 0x02..0x04`) |
| `0x0B406..0x0B409` | `00 00 B9 BC` (FX `1/2` btn) | `00 00 AA 88` (`fx_btn12_guard`) | `Comp4` tail | Stage 4 (`v1.4.6`) | Lock FX `1/2` button in Synth Mode (`!= 0x29` passes through to `0x0B9BC`) |
| `0x0B40C..0x0B40F` | `00 00 B9 EE` (FX `1+2` btn) | `00 00 AA 90` (`fx_btn_both_guard`) | `Comp4` tail | Stage 4 (`v1.4.6`) | Lock FX `1+2` button in Synth Mode (`!= 0x29` passes through to `0x0B9EE`) |
| `0x0B51A..0x0B51D` | `00 00 72 78` (`Select` btn, `cid 0x87`) | `00 01 2F 78` (`mm_select_btn`) | `S6_Env2Cave_RateEnc` | `v1.6.0b` | Synth Mode (`@0x1D288 == 0x29`): enter Mod Matrix (`MM_DESC`) + blink Play/Synth LED, or cycle `M1→M2→M3→M1` (`!= 0x29` → `0x07278`) |
| `0x0B538..0x0B53B` | `00 00 B6 E8` (LFO Btn A) | `00 01 31 82` (`s6_lfo_btn`) | `S6_LfoDedup_UI` | Stage 6 (`v1.4.8`) | Synth Mode `Waveform ▲` wrap-around / `Dest ▼` button split (`!= 0x29` → `0x0B6E8`) |
| `0x0B53E..0x0B541` | `00 00 B6 E8` (LFO Btn B) | `00 01 31 82` (`s6_lfo_btn`) | `S6_LfoDedup_UI` | Stage 6 (`v1.4.8`) | Synth Mode `Waveform ▲` wrap-around / `Dest ▼` button split (`!= 0x29` → `0x0B6E8`) |
| `0x0B544..0x0B547` | `00 00 B9 88` (LFO Select) | `00 01 30 54` (`s6_lfo_sel`) | `S6_RatePkt_Sel` | Stage 6 (`v1.4.8`) | Synth Mode 3-way `LFO 1 → 2 → 3` + wired 3rd LED (`0x17A4D` bit 2; `!= 0x29` → `0x0B988`) |
| `0x0B574..0x0B577` | `00 00 B7 04` (LFO Speed) | `00 01 32 32` (`s6_lfo_knob`) | `S6_LfoDedup_UI` | Stage 6 (`v1.4.8`) | Bank 2 `LFO Speed` → LFO 3 Rate `patch[0xAD]` (`X:$0502`); LFO 1/2 & non-Synth → `0x0B704` |
| `0x0B59E..0x0B5A1` | `00 00 B7 04` (LFO Delay) | `00 01 32 32` (`s6_lfo_knob`) | `S6_LfoDedup_UI` | Stage 6 (`v1.4.8`) | Bank 2 `LFO Delay` → LFO 3 Depth `patch[0xAF]` (`X:$0507`); LFO 1/2 & non-Synth → `0x0B704` |
| `0x0B60A..0x0B60D` | `00 00 7F 98` (`Control` knob, `cid 0x88`) | `00 01 1D 92` (`mm_control_knob`) | `S7c_OscModCave` | `v1.6.0b`/`v1.7.0` | Synth Mode Live Quick-Depth (`-64..+63`, center `64=OFF`) for active slot (relocated from `0x087A2` in `v1.7.0`; `!= 0x29` → `0x07F98`) |
| `0x0BA9A..0x0BA9D` | `5C 00 FD D0` (`bsr 0x0B86E`) | `5E 00 AA 12` (`jsr @0x0AA12`) | `S5_CompMega` | Stage 5 / `v2.0.0` | Synth Mode 3-way directional FX Select Up/Down (`2 Phaser ↔ 4 Distortion ↔ 5 EQ` + physical LEDs); non-Synth calls stock `0x0B86E` |
| `0x0D85E` | `02` (`2` pages) | `04` (`4` pages) | — | `v1.6.0a` | Append virtual Pages 2 & 3 (`Filter Model` / `Overdrive Type`) to `MenuBtn 2` Filter Edit |
| `0x0D85F` | `0E` (`14` pages) | `11` (`17` pages) | — | Stage 6b / `v1.7.1` | Append virtual Pages 14, 15 & 16 (`LFO 3 Unipolar` / `LFO 3 Init Phase` / `LFO 3 Delay`) to `MenuBtn 3` LFO Edit |
| `0x0D860` | `07` (`7` pages) | `08` (`8` pages) | — | `v1.7.0` | Append virtual Page 7 (`Arp Time Div`, `patch[0x55]` `0..15`) to `MenuBtn 4` Arp Edit (`@0x1B197`) |
| `0x0D954..0x0D957` | `5E 00 49 64` (`jsr @0x04964`) | `5A 01 27 AE` (`jmp @0x127AE`) | `S6b_Osc3Cave_Menu3` | Stage 6b / `v1.7.1` | `MenuBtn` `on_enter` intercept: MB2 P2/P3, MB3 P14–P16, & MB4 P7 render cleanly without flicker |
| `0x0DA1A..0x0DA21` | `F8 01 6A A8 00 01 D3 03` | `5A 01 28 74 00 00 00 00` (`jmp @0x12874; 2×nop`) | `S6b_Osc3Cave_Menu3` | Stage 6b / `v1.7.1` | `MenuBtn` encoder edit intercept: MB2 P2/P3 (`patch[0xB2]`), MB3 P14–P16 (`patch[0xB5/BC/59]`), & MB4 P7 (`patch[0x55]` + `@0x1EF37` + live `0x15F1A`) |
| `0x0DA60..0x0DA65` | `4B 14 0C 6E 1A 0E` (clamp) | `5A 01 27 48 00 00` (`jmp @0x12748; nop`) | `S6b_Osc3Cave_Menu3` | Stage 6b / `v1.7.1` | `MenuBtn 2` (`3 ↔ 0`), `MenuBtn 3` (`16 ↔ 0`), & `MenuBtn 4` (`7 ↔ 0`) page wrap-around; all other menus stay stock clamp |
| `0x0DA72..0x0DA75` | `5E 00 49 B2` (`jsr @0x049B2`) | `5E 01 27 D0` (`jsr @0x127D0`) | `S6b_Osc3Cave_Menu3` | Stage 6b / `v1.7.1` | `MenuBtn` Page Up/Down redraw intercept: renders MB2 P2/P3, MB3 P14–P16 (`s7d_dr_p1516`), & MB4 P7 (`Arp Time Div` via stock `0x09866`) |
| `0x0DAA6..0x0DAA7` | `98 D0` (`filt_type_str`) | `A5 A0` (`s7_filt_type_str`) | `S7_DelayP1_TypeStr` | `v1.6.0a`/`v2.0.0` | Filter Type string wrapper: `3 → "NOTCH    "`, `0..2` chains to stock `0x098D0` |
| `0x11B4C..0x11B4F` | Stock WT uploader entry | `58 00 00 9E` (`bra 0x11BEE`) | — | Stage 1/2 (`v1.4.3`) | Skip bypassed 9-block Flash WT boot uploader (`C5`) |
| `0x11CD4..0x11CDB` | `78 60 6A 29 00 00 00 0A` | `58 00 00 80 00 00 00 00` (`bra 0x11D58; 2×nop`) | `S7c_OscModDrv` | `v1.7.0` | Deduplicated 3-osc PitchMod HI08 driver entry (shares `0x11CDC..0x11D55`, `rts` @ `0x11D56`, `bra 0x11E72`; frees `224 B` @ `0x11D92..0x11E71`) |
| `0x11F56..0x11F5B` | `6B 21 00 01 7A 86` | `58 00 00 D4 00 00` (`bra 0x1202E; nop`) | `S7c_OscPitchDrv` | `v1.7.0` | Deduplicated 3-osc Pitch HI08 driver entry (shares `0x11F5C..0x1202B` w/ `er4` unstrided patches `0x11F5D/AF` + `0x11F64` `mov.b r0h,r0h`; frees `382 B` @ `0x12074..0x121F1`) |
| `0x12208..0x1220B` | `58 00 0D EA` (`bra 0x12FF6`) | `58 00 0F 4A` (`bra 0x13156`) | `S6_Lfo12Drv` | Stage 6 (`v1.4.8`) | Note-On tail branch → `lfo12_driver` so Note-On uploads LFO 1 + LFO 2 + Portamento (`VX_PORTA_TGT` pitch) |
| `0x12240..0x1224B` | Stock `bsr 0x14B92` + `patch[0x80]` | `bra 0x124C8` + `er4+er3` `patch[0x80+i]` (`12 B`) | `S6_OscDedup_Drv` | `v1.5.2` (`H8S-01`) | Full 630 B Osc 1/2/3 HI08 body dedup entry + `+1`-strided wave lookup (`+8` nibble patches `er6→er4` + `0x122BE` `r0h=r3l`) |
| `0x1248E..0x12495` | `78 30 6A 21 00 00 00 0E` | `bsr 0x124F0; nop; nop` (`8 B`) | `S6_OscDedup_Drv` | `v1.5.2` (`H8S-01`) | Parameterized `voice_state[0x0E + osc_idx]` read (`osc_lin_rd`) preserving `er3` |
| `0x124C2..0x12501` | Stock Osc 2 body (`630 B`) | `osc2_entry`/`osc1_enter`/`osc_common_run`/`osc_lin_rd` (`64 B`) | `S6_OscDedup_Drv` | `v1.5.2` (`H8S-01`) | Shared Osc 1/2/3 HI08 driver (frees `0x12502..0x12737` = `566 B` mega-cave!) |
| `0x12740..0x12747` | Stock Osc 3 body (`630 B`) | `er3 = 2; bra 0x124CE` (`8 B`) | `S6_Osc3_Entry` | `v1.5.2` (`H8S-01`) | Shared Osc 3 entry trampoline (frees `0x12748..0x129B5` = `622 B` mega-cave!) |
| `0x12D6A..0x12D79` | Stock Env 3 HI08 writer | `79 04 00 71 ... 58 00 01 48` (`16 B`) | `S6_Env3Skip` | Stage 6 (`v1.4.8`) | Skip bypassed Env 3 HI08 writer; call shared Env 1/2 `0x12E00` + branch to `0x12EC2` |
| `0x12E6A..0x12E99` | Stock Env 1 Dec/Rel (`88 B`) | Compact `env_dr_send` (`48 B`, ends `rts`) | `S6_Env1DR_Sub` | Stage 6 (`v1.4.8`) | Deduped Env 1/2 Decay & Release HI08 subroutine (frees `0x12E9A..0x12EC1`, `40 B`) |
| `0x12F14..0x12F29` | Stock Env 2 Peak..Rel (`194 B`) | `er6 += 5; bsr 0x12E00; bra 0x12FD6` (`22 B`) | `S6_Env2Call` | Stage 6 (`v1.4.8`) | Reuse Env 1 Peak/Atk/Dec/Rel HI08 writer for Env 2 (frees `0x12F2A..0x12FD5`, `172 B`) |
| `0x12FEE..0x12FF1` | `79 04 00 7E` (LFO 1 entry) | `58 00 01 64` (`bra 0x13156`) | `S6_Lfo12Drv` | Stage 6 (`v1.4.8`) | 2-pass LFO 1/2 HI08 dedup driver (`er6+1` / `er4+3`; 3 nibble patches at `0x1301F/45/E9`) |
| `0x1304C..0x13053` | Stock LFO rate math (`60 B`) | `bsr 0x12F2A; bra 0x13088` (`8 B`) | `S6_RateCall` | Stage 6 (`v1.4.8`) | Call shared `lfo_calc_rate` (frees `0x13054..0x13087`, `52 B`) |
| `0x13478..0x134B3` | Stock `VX_ENV3_PEAK` (`60 B`) | `s6_vel_send` (`24 B`) + `mm_page_btn` (`26 B`) | `S7b_VelFix_PageBtn` | `v1.6.0b` | Restores stock `0x134B4..0x134EF` (`VX_ENV1_PEAK` Amp Env Velocity!), streams raw Note-On vel → `VX_VEL` (`X:$006E`), hosts `mm_page_btn` |
| `0x138F2..0x138F5` | `C13` `flp` (`do_filter`) | `5A 01 21 0A` (`jmp @0x1210A`) | `S7c_OscPitchCave` | `v1.6.0a`/`v2.0.0` | `do_filter` Notch hook (`s7_filt_notch`): `3` plots 10×8 Notch V-dip, `0..2` → `flp_cont` |
| `0x13AE2..0x13AE5` | Stock Comp HI08 sender | `58 00 01 36` (`bra 0x13C1C`) | — | Stage 1/2 (`v1.4.3`) | Skip bypassed Compressor HI08 sender (`C3`) |
| `0x13C8E..0x13C91` | Stock EQ-MW HI08 sender | `58 00 00 7C` (`bra 0x13D0E`) | — | Stage 2 (`v1.4.4`) | Skip bypassed EQ-MW HI08 sender (`C4`) |
| `0x13D8A..0x13D8D` | Stock Chorus HI08 sender | `58 00 01 9E` (`bra 0x13F2C`) | — | Stage 1 (`v1.4.1`) | Skip bypassed Chorus/Phaser HI08 sender (`C1`) |
| `0x14248..0x1424B` | `54 70 54 70` (`rts; rts`) | `5A 01 2D EA` (`jmp @0x12DEA`) | `S6_Env3_Str_Fx` | Stage 6 / `v2.0.0` | Patch-recall / FX-update tail hook: stream FX Block 2 Phaser (`X:$04F5..$04F9`) + LFO 3 + Mod Matrix HI08 when `@0x17AB9 != 0` (Synth Part 1) |
| `0x14748..0x1474B` | `5C 00 D5 16` (`bsr 0x11C62`) | `5E 00 AB 70` (`jsr @0x0AB70`) | `NotAvail` tail | Stage 4 (`v1.4.6`) | Voice-steal funnel hook (latches `@0xFFF409 = 5`, tails to `0x11C62`) |
| `0x149B0..0x149B3` | `5C 00 00 98` (`bsr 0x14A4C`) | `5C 00 E8 F2` (`bsr 0x132A6`) | `S3_Entry` | `v2.0.1` | Option A2 Single-Header Split-Feed Stage 3 DSP Boot Overlay (`3,660 + 232 = 3,892`w ceiling; stock `0x149AA` `er4=0x0E00C` & Stage 1 `OMR` `0x0DFEE` untouched) |
| `0x14EB8..0x14EB9` | `55 40` (`bsr 0x14EFA`) | `00 00` (`nop`) | — | Stage 4 (`v1.4.6`) | Skip dead Delay table builder `C8` (frees `50 B` ROM + `136 B` SRAM `0x17C06..0x17C8D`) |
| `0x1592E..0x15931` | `58 70 00 AC` (`beq 0x159DE`) | `00 00 00 00` (`2×nop`) | — | `v2.0.1` | Safely ignore legacy A-Station (`0x40`) SysEx RX (falls through to `0x15938: bra 0x15942 -> rts`); native X-Station (`0x42`, `0x15928 -> 0x15A1E`) untouched |
| `0x15934..0x15937` | `58 70 00 A6` (`beq 0x159DE`) | `00 00 00 00` (`2×nop`) | — | `v2.0.1` | Safely ignore legacy K-Station (`0x41`) SysEx RX (frees `T1_P1/P2/P3` for Stage 3 DSP payload) |
| `0x17134..0x17137` | `5C 00 D1 2E` (`bsr 0x14266`) | `5A 01 4E FA` (`jmp @0x14EFA`) | `C8` | Stage 4 (`v1.4.6`) | `16 ms` (`62.5 Hz`) main-loop heartbeat hook for `12.5 Hz` idle telemetry |

*(Note: Old V12 hook at `0x04B6A` was restored to stock `5C 00 3E 80` (`bsr 0x089EE`) in `v1.4.7` so Pan Mod Rate/Depth operate 100% stock independently of EQ Page 2 `Pan Spread`.)*

---

## 2. Used H8S ROM Caves (`0` External XREFs, All `>= 0x04000`)

| Cave ID | Address Range | Used / Cap | Spare | Owner / Stage | How Freed / Contents |
|---|---|---:|---:|---|---|
| `S7b_04FB0_NotchStr` | `0x04FB0..0x04FBB` | `10 / 12 B` | `2 B` | `v1.6.2` | Dead 0-XREF fn (`< 0x10000`); relocated `"NOTCH    \0"` (`10 B`) for `s7_filt_type_str` |
| `DeadPadFn` | `0x06B48..0x06B85` | `62 / 62 B` | `0 B` | Stage 5 (`v1.4.7`) | Dead 0-XREF pad function; Boot Logo `boot_logo` (`0x088FC` hook) + 5-bit CGRAM `0x00..0x07` unpacker |
| `S8_PhaserP2_087A2` | `0x087A2..0x087D5` | `52 / 52 B` | `0 B` | `v2.0.0` | Dead 0-XREF fn (`< 0x10000`); FX Block 2 `PHASER_P2` Menu (`Stereo Sprd :` `+0x17` / `Sweep Center:` `+0x18`, Menu LED ON via `0x75C8`) + `on_enter` (`0x087C8`) |
| `S7d_09BA6_LfoDlyCalc` | `0x09BA6..0x09BC9` | `36 / 36 B` | `0 B` | `v1.7.1` | Dead 0-XREF fn (`< 0x10000`); `lfo_calc_delay` (exact stock `0x130F0` exponential LFO Delay curve via `@0x17A90`) |
| `S7d_09EC2_Lfo3P1516` | `0x09EC2..0x09EF7` | `52 / 54 B` | `2 B` | `v1.7.1` | Dead 0-XREF fn (`< 0x10000`); `s7d_dr_p1516` shared `MenuBtn 3` P15 (`LFO 3 Init Phase`) & P16 (`LFO 3 Delay`) LCD renderer |
| `S4_BootFX` | `0x0A414..0x0A427` | `20 / 20 B` | `0 B` | Stage 4/5 (`v1.5.1`) | Dead FX init inside `0x0A3FE`; Synth Part 1 (`@0x1B2B0=1`) + jump to `boot_fx_dist` (`0x0AA30`) |
| `S7_DelayP1_TypeStr` | `0x0A5A0..0x0A5F1` | `78 / 82 B` | `4 B` | `v1.6.0a`/`v2.0.0` | Unlinked `Delay_P1` (`< 0x10000`); `s7_filt_type_str` (`16 B`, Notch only) + FX Block 2 `PHASER_P1` (`0x0A5B0`, `48 B`: Rate `+0x16` / Feedback `+0x19`, next `0x087A2`) + `"Phaser Rate :\0"` (`14 B`) |
| `S5_EqMidEnter` | `0x0A602..0x0A61B` | `26 / 26 B` | `0 B` | Stage 5 (`v1.4.7`) | Reclaimed Delay P2 strings (`0x0A602..0x0A61B`); EQ Mid signed `-64..+63` entry + curve + Menu LED |
| `Delay_P2` | `0x0A61C..0x0A679` | `94 / 94 B` | `0 B` | Stage 4 (`v1.5.1`/`v1.7.0`) | Bypassed Delay Menu P2; HI08 `Y:$053C` poll + `> $5C00` guard (~81%) + `0..8` CPU vertical bar level (`r0h / 13`) |
| `S7b_RevP1_MMDesc` | `0x0A6AE..0x0A6E9` | `58 / 60 B` | `2 B` | `v1.6.0b` | Unlinked `Reverb_P1` part A (`< 0x10000`); `MM_DESC` (`20 B`) + 3 trampolines (`12 B`) + `MM_SLOT_OFFS` (`6 B`) + `MM_SRC_DSP_LUT` (`8 B`) + `"Depth: \0OFF\0"` (`12 B`) |
| `S7b_RevP1B_Arrow` | `0x0A6EE..0x0A6F7` | `3 / 10 B` | `7 B` | `v1.6.0b`/`v1.7.0` | Unlinked `Reverb_P1` part B (`< 0x10000`); `STR_MM_ARROW` (`" >\0"`, `3 B` for 5-char DST layout) |
| `S5_ChorMega` | `0x0A770..0x0A885` | `278 / 278 B` | `0 B` | Stage 5 / `v2.0.0` | Unlinked `Chor_P1..P3`; 1-Cell CPU (`0x06`) + Voice Stack (`0x05`) + `draw_eq_curve` (`240 B`) + Phaser strings (`0x0A860..0x0A885`, `38 B`: `"Feedback:\0"`, `"Stereo Sprd :\0"`, `"Sweep Center:\0"`) |
| `S5_CompMega` | `0x0A934..0x0AA6F` | `314 / 316 B` | `2 B` | Stage 5 / `v2.0.0` | Unlinked `Comp_P1..P3`; Telemetry Idle/DDRAM/Bolt + `EQ_P2` (`0x0A9D0`) + 3-way directional `fx_sel_hook` (`0x0AA12`, `40 B`: `2↔4↔5`) + `boot_fx_dist` (`0x0AA3A`) |
| `Comp4-Str` | `0x0AA70..0x0AA87` | `24 / 24 B` | `0 B` | Stage 3 (`v1.4.5`) | Orphaned 0-XREF Comp4 desc; dedicated `"Dst Type:\0Dist Mix    :\0"` |
| `Comp4` tail | `0x0AA88..0x0AAAB` | `36 / 36 B` | `0 B` | Stage 4 (`v1.4.6`) | Orphaned 0-XREF Comp4 code; FX `1/2` & `1+2` Synth-Mode guards (`26 B`) + shared `pop_tail`/`c3_exit` (`10 B`) |
| `NotAvail` | `0x0AB3C..0x0AB6F` | `52 / 52 B` | `0 B` | Stage 3 (`v1.4.5`) | Dead 0-XREF `"Not Available"` screen; Distortion Page 2 Menu (`Compensation`/`Output Level`) + `on_enter` |
| `NotAvail` tail | `0x0AB70..0x0AB79` | `10 / 10 B` | `0 B` | Stage 4 (`v1.4.6`) | Dead `NotAvail` tail; Voice-Steal Latch Stub (`0x14748` → `@0xFFF409 = 5`, `jmp @0x11C62`) |
| `C7` | `0x0DDFA..0x0DE41` | `66 / 72 B` | `6 B` | Stage 2 (`v1.4.4`) | Freed WT table; `plot_px` + `shr5_r0l`/`shr4_r0l` (shared by Stage 2 + Stage 5 EQ curve) |
| `RevTbl` | `0x0DEF6..0x0DF01` | `12 / 12 B` | `0 B` | Stage 5 (`v1.4.7`) | Compact `6×2 B` Dist Type LUT (`0, 2, 4, 6, 0, 0`) for `Rev2Dist` (shrunk `-12 B` in `v1.4.7`) |
| `C9+` | `0x0DF02..0x0DF91` | `144 / 144 B` | `0 B` | Stage 2/5 (`v1.4.7`) | Freed Reverb/Delay tables (shifted `-12 B`); procedural `do_adsr` (`15×8`) |
| `S5_BootLogo_Delay` | `0x0DF92..0x0DFA1` | `12 / 16 B` | `4 B` | Stage 5 (`v1.4.7`) | Tail freed by `RevTbl`/`C9+` compaction; ~0.9 s boot logo delay loop (`mov.l #0x2D0000, er0`) |
| `V12-P1` | `0x10C02..0x10C32` | `40 / 49 B` | `9 B` | Stage 5 (`v1.4.7`) | Reclaimed V12 cave; 5-bit packed 20×16 **X-OS** Boot Logo tiles (`8 tiles × 5 B = 40 B`) |
| `V12-P2` | `0x10C44..0x10C69` | `35 / 38 B` | `3 B` | Stage 5 (`v1.4.7`) | Reclaimed V12 cave; Boot Logo 2-line splash string (`" X-STATION "` / `" X-OS <VER>"`) |
| `S5_BootLogo_Show` | `0x10C7A..0x10C89` | `14 / 16 B` | `3 B`* | Stage 5 (`v1.4.7`) | Reclaimed `V12-Str` (`0x10C79` odd `1 B` + `2 B` tail); `0x07A2` splash display + delay trampoline |
| `C5` | `0x11B50..0x11BED` | `158 / 158 B` | `0 B` | Stage 2 + Stage 4 | Bypassed WT boot uploader (`0x11B4C` skip); `Waves 14..16` (`150 B`) + Stage 4 S1 Bolt (`8 B` @ `0x11BE6`) |
| `C6` | `0x11C1C..0x11C49` | `45 / 46 B` | `1 B` | Stage 2 (`v1.4.4`) | Dead WT helper; 4 Dist transfer curves (`40 B`) + `" BYP\0"` (`5 B`) |
| `S7c_OscModCave` | `0x11D92..0x11E71` | `218 / 224 B` | `6 B` | `v1.7.0`/`v2.0.0` | Osc 1/2/3 PitchMod dedup; `mm_control_knob`, `mm_get_slot_ptrs`, `MM_SRC_NAMES` + `mm_put_star`, `mm_sel_install`, `mm_putN`, + Phaser HI08 helpers `ph_u7_wr`/`ph_s7_wr` (`28 B` @ `0x11E50`) |
| `S7c_OscPitchCave` | `0x12074..0x121F1` | `382 / 382 B` | `0 B` | `v1.7.0`/`v2.0.0` | Osc 1/2/3 Pitch dedup; `15×5` `MM_DST_NAMES`, `osc_semi_chk`/`pot`/`enc`, `s7_filt_notch` (`32 B`, Notch only), `"Arp Time Div\0"`, `mm_enc_turn`, + `phaser_hi08_send` (`54 B` @ `0x121BC`, streams `X:$04F5..$04F9` from Part 1 FX `0x1B300`) |
| `S6b_Osc2Cave_Send` | `0x12502..0x12737` | `564 / 566 B` | `2 B` | Stage 6b / `v2.0.1` | Full Osc 1/2/3 dedup; `s6_lfo3_send`, `s7_filt_type_max`, `mm_hi08_send`, `mm_draw_menu`/`mm_draw_common` + **`S3_Tbl`** (`0x12726..0x12735`, `16 B` packed `(cnt8<<24)\|addr24` Stage 3 descriptor table) |
| `S6b_Osc3Cave_Menu3` | `0x12748..0x129B5` | `615 / 622 B` | `7 B` | Stage 6b / `v1.7.1` | Full Osc 1/2/3 dedup; `s6b_page_wrap` (`MB2/3/4`), `s6b_chk_l3`, `s6b_enter_disp`, `s6b_disp`, `s6b_enc` (Filter P2/P3, Arp P7, LFO 3 P14–P16), strings |
| `S6_Env3_Str_Fx` | `0x12D7A..0x12DFF` | `130 / 134 B` | `4 B` | Stage 6 / `v2.0.0` | Bypassed Env 3 HI08 writer; LFO 3 LCD & 8-Dest strings (`112 B`) + `s6_lfo3_from_fx` (`18 B` @ `0x12DEA`: chains `phaser_hi08_send` + `s6_lfo3_send`) |
| `S6_Env1Cave_ShowDest` | `0x12E9A..0x12EC1` | `38 / 40 B` | `2 B` | Stage 6 (`v1.4.8`) | Deduped Env 1 Dec/Rel tail; `s6_show_dest` (`"LFO 3 Dest"` + dest name LCD readout) |
| `S6_Env2Cave_RateEnc` | `0x12F2A..0x12FD5` | `172 / 172 B` | `0 B` | Stage 6 / `v1.6.0b` | Deduped Env 2 Peak..Rel; shared `lfo_calc_rate` (`60 B`), `"LFO 3 Unipolar\0"` (`16 B`), `mm_select_btn` (`96 B` @ `0x12F78`) |
| `S6_RatePkt_Sel` | `0x13054..0x13087` | `52 / 52 B` | `0 B` | Stage 6 / `v2.0.1` | Extracted LFO rate math; `s6_lfo_sel` (`42 B`) + **`S3_Setup`** (`0x1307E..0x13087`, `10 B`: `mov.l #0x12726, er2; bra s3_loop_go`) |
| `S6_LfoDedup_UI` | `0x13182..0x132B1` | `304 / 304 B` | `0 B` | Stage 6 / `v2.0.1` | 2-pass LFO 1/2 HI08 dedup (`46 B` driver @ `0x13154`); `s6_lfo_btn` (`0x13182`) + `s6_lfo_knob` (`0x13232`) + **`S3_Entry`** (`0x132A6..0x132B1`, `12 B`: `mov.w #(2+s2_w), e3; bsr 0x14A58; bra s3_setup`) |
| `S7b_VelFix_PageBtn` | `0x13478..0x134B3` | `50 / 60 B` | `10 B` | `v1.6.0b` | Bypassed `VX_ENV3_PEAK` (`0x134B4..0x134EF` restored stock!); `s6_vel_send` (`24 B` @ `0x13478`) + `mm_page_btn` (`26 B` @ `0x13490`) |
| `C13` | `0x1389C..0x13947` | `168 / 172 B` | `4 B` | Stage 2 (`v1.4.4`) | Dead 0-XREF fn; procedural `do_filter` (`10×8`) + `OPEN` |
| `C3` | `0x13AE6..0x13C1B` | `305 / 310 B` | `5 B` | Stage 2 + Stage 5 | Bypassed Comp HI08 sender; `Waves 8..13` (`300 B`) + `STR_EQ_LCD` (`b"\xC9\x02\x03\x04\0"` @ `0x13C12`) |
| `C4` | `0x13C92..0x13D0D` | `120 / 124 B` | `4 B` | Stage 2 (`v1.4.4`) | Bypassed EQ-MW sender; `draw_seg` + `plot_vline` (shared by Stage 2 + Stage 5 EQ curve) |
| `C1` | `0x13D8E..0x13F2B` | `414 / 414 B` | `0 B` | Stage 2 (`v1.4.4`) | Bypassed Chorus HI08 sender; `Waves 0..7` (`400 B`) + `" OPEN\0     \0\x04\0"` (`14 B`) |
| `Rev2Dist` | `0x13F42..0x13F89` | `72 / 72 B` | `0 B` | Stage 5 (`v1.4.7`) | Compact 2-word HI08 sender: `FX+0x0B` → `X:$050C` (Dist Type) + `FX+0x20` → `X:$0519` (`X_PAN_SPREAD`) |
| `C2+` | `0x13F8A..0x141AF` | `544 / 550 B` | `6 B` | Stage 2/5 (`v1.4.7`) | Main `0x04B8E` dispatcher + `unpack_10x8` + `proc_enter`/`proc_finish` + shared `pf_stream`/`eq_finish` (`0x1418A`) |
| `C11b` | `0x1424C..0x14265` | `15 / 26 B` | `11 B` | Stage 2 (`v1.4.4`) | Freed `isqrt`; `"Osc  Character "` (`15 B`) |
| `C12` | `0x14310..0x1436F` | `90 / 96 B` | `6 B` | Stage 2 (`v1.4.4`) | Dead 0-XREF fn; Line 1 `0x049E6` `"Osc X Character "` hook |
| `C8` | `0x14EFA..0x14F2B` | `48 / 50 B` | `2 B` | Stage 4 (`v1.4.6`) | Dead Delay table builder (`0x14EB8` → `nop`); Telemetry Tick Entry (`0x17134`) + Idle Guard checks 1..3 |
| `S3_Loop` (`Dead15892`) | `0x15892..0x158AF` | `30 / 30 B` | `0 B` | `v2.0.1` | Dead 0-XREF fn; Option A2 Stage 3 HI08 split-feed loop (`s3_loop_go`: walks packed `S3_Tbl` calling stock TXDE loop `0x14A58`, returns to `0x149B4`) |
| `T1_P4_RamTest` *(Stage 3 DSP)* | `0x0DD5E..0x0DD94` | `15 / 55 B` (`5 / 18w`) | `13w` (`40 B`) | `v2.0.1` | Dead 0-XREF CPU RAM test strings (`0x0DD95` `"SEND MIDI OS ?"` untouched); Stage 3 DSP Pocket 4 |
| `T1_P3_KStatTbl` *(Stage 3 DSP)* | `0x10D0A..0x10D66` | `93 / 93 B` (`31 / 31w`) | `0w` (`0 B`) | `v2.0.1` | Legacy K-Station `0x5D`-byte patch template (`0` callers post-`0x1592E` skip); Stage 3 DSP Pocket 3 |
| `T1_P2_KStatDisp` *(Stage 3 DSP)* | `0x159DE..0x15A1D` | `63 / 64 B` (`21 / 21w`) | `1 B` | `v2.0.1` | Legacy A/K-Station (`0x40`/`0x41`) SysEx RX handler (`0x159DC` live `rts` untouched); Stage 3 DSP Pocket 2 |
| `T1_P1_KStatMain` *(Stage 3 DSP)* | `0x15C5C..0x15E41` | `486 / 486 B` (`162 / 162w`) | `0w` (`0 B`) | `v2.0.1` | Legacy A/K-Station (`0x40`/`0x41`) SysEx Importer (Main); Stage 3 DSP Pocket 1 |
| `S7b_15EDA_CtrlPopup` | `0x15EDA..0x15EF9` | `32 / 32 B` | `0 B` | `v1.6.0b` | Dead 0-XREF fn; `mm_ctrl_popup` (`18 B`, Live Quick-Depth popup w/ `[C][V]` clear) + `mm_fx_exit` (`14 B` @ `0x15EEC`) |
| `S6_Dead1685A_Prep` | `0x1685A..0x16879` | `30 / 32 B` | `2 B` | Stage 6 (`v1.4.8`) | Verified 0-XREF dead MIDI wrapper; `s6_ui_prep` (FX menu LED clean exit + Synth popup prep) |
| `S7b_16A06_PopupRet` | `0x16A06..0x16A23` | `30 / 30 B` | `0 B` | `v1.6.0b` | Dead 0-XREF fn; `mm_popup_ret` (`0x080F6` hook: returns to `mm_draw_menu` if `MM_DESC`, else stock `0x0D95C`) |

---

## 3. Remaining Verified Free ROM Caves (`116 B` Total: `29 B` `< 0x10000` + `87 B` `>= 0x10000`)

| Region | Address Range | Free Bytes | Address Class | Notes |
|---|---|---:|---|---|
| `C11b` tail | `0x1425B..0x14265` | `11 B` (`10 B` even) | `>= 0x10000` | After `"Osc  Character "` |
| `S7b_VelFix_PageBtn` tail | `0x134AA..0x134B3` | `10 B` | `>= 0x10000` | After `mm_page_btn`, before restored stock `0x134B4` (`VX_ENV1_PEAK`) |
| `V12-P1` tail | `0x10C2A..0x10C32` | `9 B` (`8 B` even) | `>= 0x10000` | After 40 B Boot Logo tiles, before `0x10C33` (`SOUND RECEIVED`) |
| `S6b_Osc3Cave_Menu3` tail | `0x129AF..0x129B5` | `7 B` (`6 B` even) | `>= 0x10000` | After `"LFO 3 Delay\0"` |
| `S7b_RevP1B_Arrow` tail | `0x0A6F1..0x0A6F7` | `7 B` (`6 B` even) | `< 0x10000` | After `STR_MM_ARROW` (`" >\0"`), before live `0x0A6F8` |
| `C7` tail | `0x0DE3C..0x0DE41` | `6 B` | `< 0x10000` | Before live `0x0DE42` LUT |
| `S7c_OscModCave` tail | `0x11E6C..0x11E71` | `6 B` | `>= 0x10000` | After `ph_s7_wr`, before stock Filter Mod `0x11E72` |
| `C2+` tail | `0x141AA..0x141AF` | `6 B` | `>= 0x10000` | After `eq_finish` |
| `C12` tail | `0x1436A..0x1436F` | `6 B` | `>= 0x10000` | After Line 1 hook |
| `C3` tail | `0x13C17..0x13C1B` | `5 B` (`4 B` even) | `>= 0x10000` | After `STR_EQ_LCD` |
| `S7_DelayP1_TypeStr` tail | `0x0A5EE..0x0A5F1` | `4 B` | `< 0x10000` | After `STR_PH_RATE` (`"Phaser Rate :\0"`), before live `0x0A5F2` |
| `S5_BootLogo_Delay` tail | `0x0DF9E..0x0DFA1` | `4 B` | `< 0x10000` | Before live `0x0DFA2` LUT |
| `S6_Env3_Str_Fx` tail | `0x12DFC..0x12DFF` | `4 B` | `>= 0x10000` | After `s6_lfo3_from_fx` |
| `C4` tail | `0x13D0A..0x13D0D` | `4 B` | `>= 0x10000` | After `plot_vline` |
| `C13` tail | `0x13944..0x13947` | `4 B` | `>= 0x10000` | After `do_filter` |
| `V12-P2` tail | `0x10C67..0x10C69` | `3 B` (`2 B` even) | `>= 0x10000` | After Boot Logo splash string, before `0x10C6A` |
| `S5_BootLogo_Show` pad/tail | `0x10C79`, `0x10C88..0x10C89` | `3 B` (`2 B` even) | `>= 0x10000` | 1 odd pad byte + 2 B tail before `0x10C8A` |
| `S5_CompMega` tail | `0x0AA6E..0x0AA6F` | `2 B` | `< 0x10000` | Before `0x0AA70` (`Comp4-Str`) |
| `S7b_04FB0_NotchStr` tail | `0x04FBA..0x04FBB` | `2 B` | `< 0x10000` | After `"NOTCH    \0"` |
| `S7d_09EC2_Lfo3P1516` tail | `0x09EF6..0x09EF7` | `2 B` | `< 0x10000` | After `s7d_dr_p1516` |
| `S7b_RevP1_MMDesc` tail | `0x0A6E8..0x0A6E9` | `2 B` | `< 0x10000` | After `STR_MM_OFF`, before live `0x0A6EA` |
| `S6b_Osc2Cave_Send` tail | `0x12736..0x12737` | `2 B` | `>= 0x10000` | After `S3_Tbl` (`0x12726..0x12735`, 4×4 B) |
| `S6_Env1Cave_ShowDest` tail | `0x12EC0..0x12EC1` | `2 B` | `>= 0x10000` | After `s6_show_dest` |
| `C8` tail | `0x14F2A..0x14F2B` | `2 B` | `>= 0x10000` | Before `0x14F2C` |
| `S6_Dead1685A_Prep` tail | `0x16878..0x16879` | `2 B` | `>= 0x10000` | After `s6_ui_prep` |
| `C6` tail | `0x11C49` | `1 B` | `>= 0x10000` | Odd byte after `" BYP\0"` |

*(Warning: `0x1728C..0x1767F` at the end of `stock_rom.bin` is **live BSS SRAM** — keypad/MIDI/ADC buffers — never a ROM cave!)*

---

## 4. HD44780 CGRAM Slot Map (`0x00..0x08`)

| Slot | DDRAM Code | CGRAM Offset | Status / Owner | Assignment |
|---:|---:|---:|---|---|
| 0 | `0x08` *(alias)* | `0x00..0x07` | **Used — Stage 4** | Pop-Up Voice-Stealing / DSP Guard Lightning Bolt (`Option S1`, `8 B`) *(boot-time Tile 0)* |
| 1 | `0x01` | `0x08..0x0F` | **Reserved / Boot** | Escape byte in stock `0x007BA4` *(used safely at boot via raw `0x007A2` for Boot Logo Tile 1)* |
| 2 | `0x02` | `0x10..0x17` | **Used — Stage 2 + 5** | 10×8 Osc/Dist/Filter Left; 15×8 ADSR & **3-Band EQ Curve** Cols `0..4` *(boot-time Tile 2)* |
| 3 | `0x03` | `0x18..0x1F` | **Used — Stage 2 + 5** | 10×8 Osc/Dist/Filter Right; 15×8 ADSR & **3-Band EQ Curve** Cols `5..9` *(boot-time Tile 3)* |
| 4 | `0x04` | `0x20..0x27` | **Used — Stage 2 + 5** | 15×8 Live Procedural ADSR Contour & **3-Band EQ Curve** Cols `10..14` *(boot-time Tile 4)* |
| 5 | `0x05` | `0x28..0x2F` | **Used — Stage 5 / `v1.5.1`** | Live 0..8 Active Voice Stack Vertical Bar Meter (Line 1 Col 7, `X-OS  [C][V][!]    000`) *(boot-time Tile 5)* |
| 6 | `0x06` | `0x30..0x37` | **Used — `v1.5.1`** | 1-Cell Vertical CPU Load Bar Meter (Line 1 Col 6, `0..8` levels + `#.#.#` top-10% ceiling) *(boot-time Tile 6)* |
| 7 | `0x07` | `0x38..0x3F` | **FREE (`v1.5.1`)** | Freed when 2-cell battery was replaced by 1-cell vertical CPU meter *(boot-time Tile 7 only)* |

---

## 5. Custom H8S SRAM Allocations & Verified Free Reserve

| Address | Size | Bank / Init | Owner | Purpose |
|---|---:|---|---|---|
| `0x00FFF408` | `1 B` | Internal RAM (`0xFFEC00..0xFFFBFF`, boot-zeroed, 16-bit short abs) | Stage 4 (`v1.4.6`) | `telem_div` — `16 ms` heartbeat divider (`N = 5` → `80 ms` / `12.5 Hz`) |
| `0x00FFF409` | `1 B` | Internal RAM (boot-zeroed, 16-bit short abs) | Stage 4 (`v1.4.6`) | `steal_hold` — Sticky voice-steal / DSP `vc_cpu_guard` hold (`5` ticks = `400 ms`) |
| `0x00FFF40A` | `1 B` | Internal RAM (boot-zeroed, 16-bit short abs) | Stage 4 / `v1.5.1` | `telem_cache` — `0x00` = dirty/off-idle (instant repaint + Bolt upload), `1..9` = cached CPU vertical bar level `L0..L8 + 1` |
| `0x00FFF40B` | `1 B` | Internal RAM (boot-zeroed, 16-bit short abs) | Stage 5 (`v1.4.7`) | `voice_cache` — `0x00` = dirty/boot/off-idle (forces CGRAM `0x05` repaint), `1..9` = cached active voice count `0..8 + 1` |
| `0x00FFF40C` | `1 B` | Internal RAM (boot-zeroed, 16-bit short abs) | `v1.6.0b` | `mm_slot` — Active Mod Matrix slot index (`0..2` → `M1..M3`), persisted across Matrix & live `Control` Quick-Depth |
| `0x00FFF40D` | `1 B` | Internal RAM (boot-zeroed, 16-bit short abs) | `v1.6.0b` | `mm_field` — Active Mod Matrix `*` cursor field (`0=*SRC`, `1=*DST`, `2=*Depth`) |

### Verified Free H8S SRAM Reserve
- **Internal RAM (`0x00FFF40E..0x00FFF5FF`, `~498 B` safe):** Zero-initialized at boot (`0x01BFA..0x01C0C`), supports 4-byte 16-bit short absolute addressing (`@0xFFF4xx:16`), sits above highest static internal-RAM variable (`0xFFF406..0xFFF407`) and `> 1.5 KB` below stack base `er7 = 0x00FFFC00`.
- **External SRAM (`0x00017C06..0x00017C8D`, `136 B`):** Permanently freed when dead Delay table builder `C8` (`0x14EFA`) was disabled at `0x14EB8` (not boot-zeroed; 24-bit addressing).

---

## 6. Custom Native Patch Bytes (`0x00..0xDC`, Flash-Saved @ `0x18576`) & Blacklist

| Patch Offset | H8S SRAM | Status / Owner | Assignment / Stock Role |
|---|---|---|---|
| `patch[0x47]` | `0x185BD` | **Used — `v1.6.0b`** | Mod Matrix Slot 2 Depth (`s7` two's complement `0x00`=OFF, `0x01..0x3F`=+1..+63, `0x40..0x7F`=-64..-1, 7-bit SysEx safe) → `X:$0513` |
| `patch[0x59]` | `0x185CF` | **Used — `v1.7.1`** | LFO 3 Delay (`0..127`, verified `0x00` on Init `0x10C8A` & 100/100 `Presets/1.3.0.syx`, 0 FX/CTL/MB/code refs) → `X_LFO3_DELAY` (`X:$0505`, stock exp curve via `@0x17A90`) |
| `patch[0x5F]` | `0x185D5` | **Used — `v1.6.0b`** | Mod Matrix Slot 3 Config (`(src<<4)\|dst`, `0x00` default) → `X:$0514..$0515` |
| `patch[0x60]` | `0x185D6` | **Used — `v1.6.0b`** | Mod Matrix Slot 3 Depth (`s7` two's complement `0x00`=OFF, 7-bit SysEx safe) → `X:$0516` |
| `patch[0x7C]` | `0x185F2` | **Used — `v1.6.0b`** | Mod Matrix Slot 1 Config (`(src<<4)\|dst`, `0x00` default) → `X:$050E..$050F` |
| `patch[0x8B]` | `0x18601` | **Used — `v1.6.0b`** | Mod Matrix Slot 1 Depth (`s7` two's complement `0x00`=OFF, 7-bit SysEx safe) → `X:$0510` |
| `patch[0xAD]` | `0x18623` | **Used — Stage 6** | LFO 3 Rate (`0..127`) → `X_LFO3_RATE` (`X:$0502`) |
| `patch[0xAE]` | `0x18624` | **Used — Stage 6** | LFO 3 Wave (`0..31`) → `X_LFO3_WAVE` (`X:$0500`) |
| `patch[0xAF]` | `0x18625` | **Used — Stage 6** | LFO 3 Depth (`0..127`) → `X_LFO3_DEPTH` (`X:$0507`) |
| `patch[0xB2]` | `0x18628` | **Used — `v1.6.0a`** | Filter Character (bit 0 = Model `0:Analog/1:Digital`, bits 1..2 = Overdrive Type `0:Tube/1:Hard/2:Digital` wrap; `0x00` default) → `X_FILT_CHAR` (`X:$0509`) |
| `patch[0xB4]` | `0x1862A` | **Used — Stage 6 / `v1.6.2`** | LFO 3 Dest (`0..7`, `7 = OFF`) → `X_LFO3_DEST` (`X:$0508`; copied to unused `0x17AAA`, old reader `0x14310` dead/`C12`) |
| `patch[0xB5]` | `0x1862B` | **Used — Stage 6b** | LFO 3 Unipolar (bit 0: `0`=Bipolar, `1`=Unipolar) → `X_LFO3_MODE` (`X:$0504`; `0x17AAB` overwritten by MIDI RX `0x1565A`) |
| `patch[0xBC]` | `0x18632` | **Used — Stage 6b** | LFO 3 Init Phase (`0..127`) → `X_LFO3_PHOFF` (`X:$0501 = phase << 17`; `0` stock/CC/FX/table/part refs!) |
| `patch[0xD0]` | `0x18646` | **Used — `v1.6.0b`** | Mod Matrix Slot 2 Config (`(src<<4)\|dst`, `0x00` default) → `X:$0511..$0512` |
| **`patch[0x7B]`** | `0x185F1` | **BLACKLISTED** | Live target in stock `bitfield_tbl[0]` (`0x1182E..0x11884`, CC 104) |
| **`patch[0x7F]`** | `0x185F5` | **BLACKLISTED** | Live target in stock `bitfield_tbl[1]` (`0x1182E..0x11884`, CC 105) |
| **`patch[0xB3]`** | `0x18629` | **BLACKLISTED** | Copied by `0x16C4A` → `part_state[+0x09]` (`0x17AA9`, Part Volume, Init=`0x7F`) |
| **`patch[0xB6]`** | `0x1862C` | **BLACKLISTED** | Copied by `0x16C4A` → `part_state[+0x0C]` (`0x17AAC`, **Part 0 Keyzone Low** — Note-On `0x15710` & Note-Off `0x156A2` drop all notes `< patch[0xB6]`!) |
| **`patch[0xB7]`** | `0x1862D` | **BLACKLISTED** | Copied by `0x16C4A` → `part_state[+0x0D]` (`0x17AAD`, **Part 0 Keyzone High**, Init=`0x7F`) |
| **`patch[0xB9]`** | `0x1862F` | **BLACKLISTED** | Copied by `0x16C4A` → `part_state[+0x0F]` (`0x17AAF`, Part Fine Tune, read at `0x122FB`/`0x12579`/`0x127F7`) |
| **`patch[0xBA]`** | `0x18630` | **BLACKLISTED** | Copied by `0x16C4A` → `part_state[+0x10]` (`0x17AB0`, Velocity Curve, read at `0x147BE`) |
