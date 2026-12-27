# Session Handoff — Novation X-Station X-OS `v1.6.3` (Released on `main` & `x-os`)

**Date:** 2026-12-27 | **Current Branch:** `dev` (clean, synced with `main` @ `v1.6.3`)  
**Latest Hardware-Verified Release (`main` & `x-os`):** **`v1.6.3`** (`dist/xstation_xos_v1.6.3.syx`, Grand Checksum **`0x039968EE3`**, SysEx Tag **`00 0e 03 00 00`** → flash screen **`RCVE 1.6.03`**, Global **`XStation XOS` / `1.6.3`**, Boot Logo **`X-OS 1.6.3`**, `.syx` SHA-256 `d313248690332ae3a70a99ad1659d582d7633d6cf72eb8c068e1638a4044c6ff`).  
**Standalone Patcher Release:** `X-Station-XOS-Patcher_v1.6.3.exe` published on `Trancsfict8/Novation-Xstation-X-OS` (`v1.6.3` latest).

---

## 1. Resource & Guardrail Snapshot (`v1.6.3`)
- **DSP56367 P-RAM:** **`3,659 / 3,660` P-words (`100.0%`, `1`w Main Tail free)** — `0` undecoded Ghidra DSP words, `0` `lra` instructions. IVT1 = `60/60`w, IVT2 = `192/192`w.
- **DSP56300Emu 8-Voice Cycles (48 kHz budget `~36,267` cyc):** 0 active Mod Matrix slots = `8,847` ctrl + `21,948` render (`30,795` tot, `84.9%`); 3 active slots (`AMPD`/`AMPR`/`L1RT`) = `9,567` ctrl + `21,948` render (`31,515` tot, `86.9%`, `+720` ctrl cyc).
- **H8S/2320 Caves & Custom SRAM:** **`142 B`** remaining verified free cave reserve (**`44 B < 0x10000`** + **`98 B >= 0x10000`**); `0` undecoded Ghidra H8S instructions; **`6 B`** boot-zeroed internal RAM (`0xFFF408..0xFFF40D`). Full map in [`docs/CAVES.md`](CAVES.md).
- **Bootloader Guardrail (`0x00000..0x03FFF`):** **`PASS`** before & after `.syx` round-trip.
- **CGRAM Slots (`0x00..0x08`):** `0x02..0x04` (live Osc/Dist/Filter+Notch/ADSR/EQ graphics), `0x05` (Voice Stack), `0x06` (CPU Meter), **`0x07` FREE**, `0x08` (Lightning Bolt).

---

## 2. Highlights Shipped in `v1.6.3` (Merged to `main` & `x-os`)
- **Synth Core Polish (`v1.6.0a`):** Noise LFO waveform (Shape 31 `NOISE`), Colored Noise Osc → Env 2 Depth (`Waves 5..7`, ~5.5-oct cutoff sweep), `MenuBtn 2` Filter Pages 3 & 4 (`Analog`/`Digital` Filter Model, `Tube`/`Hard`/`Digital` wrap Overdrive), **12 dB Notch** (`Type 3` + 10×8 V-dip glyph), and redesigned intense Wavetables (`WT:SYNC`, `WT:GROWL`, `WT:METAL`, `WT:MONST`, `WT:ACID` + auto-generated 10×8 CGRAM glyphs).
- **3-Slot Modulation Matrix & Polish (`v1.6.0b`–`v1.6.3`):** Restored Amp Env Velocity (`VX_ENV1_PEAK` + raw `VX_VEL`), LFO 3 **`Dest = 7 (OFF)`** override, 3-Slot Mod Matrix (**8 Sources** × **11 Destinations** incl. full-range exponential `L1RT`/`L2RT`/`AMPD`/`AMPR`), Synth-Mode lower-right front-panel UI (`Select`, `Bank/Page`, `Data/Value`, always-active `Control` Live Quick-Depth), and native Flash save/recall (`patch[0x7C/8B, D0/47, 5F/60]`).

---

## 3. Next Session Starting Point
- `dev` and `main` are clean and aligned at hardware-verified **`v1.6.3`**.
- Ready for next `dev` milestone (note: `1`w DSP P-RAM free + `142 B` H8S cave reserve remain — any new DSP feature will begin with a targeted P-word compaction pass first).
