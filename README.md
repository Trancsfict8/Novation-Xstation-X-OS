# Novation X-Station X-OS

A clean-room, open-source **Motorola DSP56367** synthesis and effects engine for the **Novation X-Station** (`XS3003 OS`). X-OS replaces the entire 3,660-word Stage 2 DSP audio engine from scratch while leaving the factory H8S/2320 host OS executable code untouched—preserving every knob, button, MIDI CC, patch slot, and LCD workflow.

---

## What Changed From Stock (`XS3003 OS`)

| Subsystem | Stock `XS3003 OS` | **X-Station X-OS (v1.3.1)** |
|---|---|---|
| **Audio Engine Architecture** | Sample-by-sample ISR | **16-sample ping-pong ESAI DMA block engine** (`0.33 ms` latency @ 48 kHz) with minimal 2.1% ISR overhead, `+12 dB` pre-FX bus gain, and **`-3 dBFS` stereo brickwall safety limiter** |
| **Oscillators (8-Voice Poly)** | Basic VA + static ROM waves | **17-slot modern oscillator engine**: PolyBLEP Saw/PWM, PolyBLAMP Triangle, **JP-8000 7-Saw Supersaw (`SSAW7`)**, **Virus TI-style Fat Saw**, West-Coast Wavefolder, Thru-Zero Linear FM, 5 Morphing Spectral Wavetables, Hard Sync, Ring Mod |
| **Anti-Aliasing** | Static tables | **Flat-Top (Top-20%) 8-band mipmaps** + `< 187.5 Hz` naive-saw bypass + tightened octave crossover (`< 0.18 dB` seam) |
| **Filter** | Stock digital filter | **Zero-Delay Feedback (ZDF) Nonlinear Filter**: 24 dB Roland/Prophet 4-pole Ladder + 12 dB Cytomic TPT SVF (LP/BP/HP), **`~19.8 kHz` max cutoff**, zero HF limit cycles, and **Wide-Open LP Bypass** (`24 kHz` pass-through, `-29.2%` CPU) |
| **Modulation & Stereo Imaging** | Standard LFOs & Pan Mod | 32 LFO shapes including **`SMTH RAND`** (Perlin-style smooth random), LFO 1/2 Delay/Fade/Mode, Mixer Level Mods, + **Spread Mode** (`Pan Mod Rate == 0` & `Sync == Off` spreads alternating voices L/R) |
| **Overload Protection** | Fixed | **Two-Tier Dynamic CPU Guard** (`78% / 87%` via hardware `M_TCR1`) prevents audio crackles on worst-case 8-voice chords |
| **FX Engine** | Multi-FX (Input + Synth) | **Focused Synth Part 1 FX**: **4-Mode 2× Oversampled (96 kHz) Stereo Distortion** (`Tube`, `H-Clip`, `Rectif`, `SRR` via `Dst Type:` / `Dst Level:` + phase-aligned **`Dist Mix    :`**) → **3-Band Stereo TPT EQ**, both with True Bypass |

> **Stock Preset Compatibility Note:**  
> **Stock X-Station factory presets are not 100% compatible with X-OS** due to the custom VA oscillator core, `+12 dB` gain staging, ZDF filter response, and remapped FX controls (`Dist Mix    :` / `Dst Type:` / `Dst Level:` on the Reverb FX page; Delay, Chorus, Reverb, and Compressor bypassed). Note that Init patches default Reverb Level (`Dist Mix`) to `0`, so raise `Dist Mix:` > 0 to engage Distortion. For best results, **start from an Init patch** when designing sounds on X-OS.

> **Why Delay, Chorus, Reverb, and Audio Input 2 (Part 0) FX Are Excluded:**  
> The DSP56367 Stage 2 slot is strictly capped at **3,660 P-words** (`3,638 / 3,660` used in v1.3.1, `22w` free) and **3,625 cycles/sample @ 48 kHz**. X-OS intentionally dedicates that P-RAM and cycle budget to **8-voice modern oscillators (incl. 7-saw `SSAW7`), true ZDF nonlinear filtering, and 4-mode 96 kHz 2× oversampled stereo distortion with parallel Dry/Wet mix + stereo TPT EQ** rather than spreading it thin across time-based FX or external input FX.

---

## Feature List

- **Oscillators (Waves `0..16`, with LCD wave-name overrides):**
  - `0` Sine · `1` PolyBLAMP Phase-Tilt Triangle · `2` PolyBLEP Saw · `3` PolyBLEP PWM (5–95%)
  - `4..7` 24-bit Galois LFSR White / HP / BP / HBP Noise
  - `8` **SSAW7** (Loop-inverted JP-8000 7-Saw Supersaw on Osc 1 & 2 with authentic concave detune curve `0.20*u + 0.80*u^8`, fixed equal high-mix law, non-uniform stacked unison phases, & fundamental HPF)
  - `9` **VIRUS SAW** (Always-on slowly beating dual-saw with subtle parabolic ramp tilt)
  - `10` **WAVEFOLD** (West-Coast 3-pass wavefolder) · `11` **THRU-Z FM** (2-op Thru-Zero Linear FM)
  - `12..16` **Morphing Spectral Wavetables** (`WT:GLASS`, `WT:VOCAL`, `WT:BRASS`, `WT:METAL`, `WT:ACID`) in external SRAM
  - Sub-sample **Hard Sync** (Osc 2 → Osc 1), **Ring Mod** (Osc 1 × Osc 2), Osc 2 → Osc 3 **TZFM**, and stock-matched **Osc Start Phase** reset.
- **ZDF Nonlinear Filter:**
  - **24 dB/oct** Roland/Prophet 4-pole ZDF Ladder (LP/BP/HP) with exact `(1 - G) * S` TPT feedback, Q21 pre-division headroom, and conditional linear/nonlinear overdrive.
  - **12 dB/oct** Cytomic TPT SVF (LP/BP/HP) with extended Q23 headroom and high-frequency resonance taming above ~12 kHz for zero limit cycles even at `Cutoff = 127`, `Res = 127`, `Overdrive = 127`.
  - Wide upper cutoff span (`19.5 Hz .. ~19.8 kHz @ 48 kHz`), 10.7 ms cutoff knob smoother, instant Note-On keytrack snap, and **Wide-Open LP Bypass** (`Cutoff == 127`, `Res == 0`, `Overdrive == 0` passes full 24 kHz audio untouched and saves `-29.2%` CPU across 8 voices).
- **Modulation, LFOs & Spread Mode:**
  - Dual ADSRs with click-free retrigger/voice-steal pickup and full H8S readback compatibility.
  - All **32 Factory LFO shapes** (free rate + MIDI tempo sync + S&H), with **LFO Shape 5 (`SMTH RAND`)** upgraded to a C1 cubic smoothstep Smooth Random wave on both LFO 1 & 2, plus full **LFO 1/2 Delay, Fade-In, Gate Delay, Bipolar/Unipolar Mode**, and **Mixer Level Modulations** (Osc 1/2/3, Noise, Ring).
  - **Spread Mode** on Part 1 Pan Mod (`Rate == 0`, `Sync == Off`): `Depth 0 → 127` smoothly widens alternating voices from mono to hard L/R.
- **Stereo FX & Output Stage (Synth Part 1, `+12 dB Boost → Distortion → EQ → -3 dBFS Limiter`):**
  - **4-Mode 2× Oversampled (96 kHz) Stereo Distortion + Parallel Dry/Wet Mix:** 4-tap linear-phase symmetric halfband FIR up/downsampling (`15.9 dB` 13 kHz alias suppression), 4 selectable modes (**`Tube`** asymmetric soft-clip, **`H-Clip`** tight diode/fuzz, **`Rectif`** Virus-style full-wave rectifier, **`SRR`** sample rate reducer `48 kHz → 375 Hz`), 3.0-sample phase-aligned Dry/Wet blend (`Dist Mix    :` on `X:$04FE`, zero comb filtering), 36 dB Compensation (`X:$04ED`), 36 dB Output Level (`-24..+12 dB`, `X:$04F1`), Mod Wheel depth (`X:$04EC`), 15 Hz DC blocker, and True Bypass whenever `Distortion Level == 0` or `Dist Mix == 0`.
  - **Single-Screen Distortion Control (Reverb FX Page):** **`Dist Mix    :`** (`X:$04FE`, `0..127` Dry/Wet), **`Dst Type:`** (`X:$050C`, `Tube` / `H-Clip` / `Rectif` / `SRR`, `--` aliases to `Tube`), and **`Dst Level:`** (`X:$0500`, mirrors Distortion Amount using **last-touched handoff** with `Distort Level` `X:$04EB`).
  - **3-Band Stereo TPT EQ:** Stock-layout Bass (`200 Hz` Low Shelf), Mid (`2.0 kHz` `Q=1.0` Bell), and Treble (`5.6 kHz` High Shelf) with True Bypass at center (`0 dB`).
  - **Output Protection:** `+12 dB` pre-FX synth bus makeup gain + stereo-linked **`-3 dBFS` brickwall safety limiter** ahead of the ESAI DACs.

---

## Prerequisites, Legal & Disclaimer

> **Unofficial Project — No Affiliation Disclaimer:**  
> This project is an independent, unofficial community effort and is **in no way affiliated with, endorsed by, sponsored by, or supported by Novation or Focusrite Audio Engineering Ltd.** All product names, trademarks, and registered trademarks (including *Novation*, *X-Station*, and *Focusrite*) are the property of their respective owners and are used strictly for hardware identification and compatibility purposes. Do **not** contact Novation/Focusrite support regarding this firmware.

> **Use At Your Own Risk — No Warranty:**  
> This software and firmware are provided **"AS IS"**, without warranty of any kind, express or implied. By building, patching, or flashing this firmware onto your hardware, **you assume all risks** — including potential data loss, preset incompatibility, interrupted updates, or hardware malfunction. Always back up your user patches and templates first, keep your original factory `XS3003 OS.syx` safe, and understand that recovering from a failed flash or unbootable OS requires a 5-pin DIN MIDI interface.

> **Clean-Room Copyright Notice:**  
> This repository contains **100% clean-room DSP56367 source code, tooling, and documentation**. It does **not** include any copyrighted Novation factory firmware, H8S ROM binaries, or `.syx` files.

To build a flashable `.syx` image for your hardware, you must supply your own legally obtained copy of the factory **`XS3003 OS.syx`** (Novation X-Station OS 3.0.03) and place it in the root of this directory as `XS3003 OS.syx` (which is git-ignored) or select it via the GUI patcher.

- **Required:** Python 3.10+ (standard library only — zero external pip dependencies).
- **Optional:** [Ghidra](https://ghidra-sre.org/) (`DSP56300:LE:24:default`) for automated round-trip disassembly verification (`--verify-ghidra`).

---

## How to Patch & Install X-OS

There are **two ways** to patch your factory `XS3003 OS.syx` into X-OS — both produce the exact same bit-for-bit verified `.syx` firmware:

| Method | Best For | Requirements |
|---|---|---|
| **Option 1: GUI Firmware Patcher & MIDI Flasher** (`X-Station-XOS-Patcher_v<VERSION>.exe` or `patcher/xos_patcher.py`) | **Most users** — all-in-one GUI to pick your factory `.syx`, patch it, and flash over USB MIDI or 5-pin DIN MIDI | **Pre-built `.exe` ([GitHub Releases](https://github.com/Trancsfict8/Novation-Xstation-X-OS/releases)):** None (no Python needed!)<br>**From source:** Python 3.10+ (stdlib only) |
| **Option 2: Command-Line Build Scripts** (`scripts/build_and_pack.py`) | **Developers & custom DSP/LCD builds** — assemble, test, and pack `.syx` from the terminal (plus optional Ghidra verification) | Python 3.10+ (stdlib only); optional Ghidra + MIDI-OX / SysEx Librarian |

---

### Option 1 — GUI Firmware Patcher & MIDI Flasher (Recommended)

The GUI patcher lives in [`patcher/`](patcher/) and handles everything in one window: validating your factory `XS3003 OS.syx`, assembling and patching X-OS locally, verifying all SysEx checksums via a full round-trip, and sending the firmware directly to your X-Station over **USB MIDI** or a **5-pin DIN MIDI interface**.

- **Easiest (Windows — No Python Required):** Check the **[GitHub Releases](https://github.com/Trancsfict8/Novation-Xstation-X-OS/releases)** page to download the pre-built standalone **`X-Station-XOS-Patcher_v<VERSION>.exe`** for the latest release and double-click it.
- **Run from Source (or Build the `.exe` Yourself):**
```powershell
# Run directly from Python source (zero pip dependencies on Windows)
python patcher/xos_patcher.py

# Or build the standalone single-file Windows .exe yourself (requires PyInstaller)
python patcher/build_exe.py
# -> patcher/dist/X-Station-XOS-Patcher_v<VERSION>.exe
```

1. **Step 1:** Browse to your legally obtained factory `XS3003 OS.syx` (validates stock OS 3.0.03 checksums).
2. **Step 2:** Click **Patch Firmware** to assemble the clean-room DSP56367 engine, inject LCD overrides & version tags, save the verified `.syx`, and run full round-trip SysEx verification.
3. **Step 3:** Put your X-Station into OS Update / Flash mode using one of the two methods below, select **`XStation`** (USB MIDI) or your **5-pin DIN MIDI interface** from the dropdown, confirm the disclaimers, and click **Send Firmware to X-Station**.

#### How to Enter X-Station OS Flash Mode (USB vs. 5-Pin DIN)

- **Method 1 — USB MIDI Update (Synth Powered ON Normally):**
  1. Power ON your X-Station normally and connect it via USB.
  2. Press **`GLOBAL`** and scroll through the Global menu to the page that says **`New OS from USB...`**.
  3. Select **`XStation`** in the MIDI Output dropdown and transmit the `.syx`.
- **Method 2 — Hardware Bootloader / Emergency Recovery Mode (5-Pin DIN MIDI ONLY):**
  1. Connect a **5-pin DIN MIDI** cable from your MIDI interface's **MIDI OUT** to the X-Station's **5-pin DIN MIDI IN**.
  2. With the X-Station powered OFF, hold down **`STEREO` + `INPUT` + `PHANTOM`** simultaneously while powering ON.
  3. Select your **external MIDI interface** in the MIDI Output dropdown and transmit the `.syx`.
  - **Note:** The `STEREO` + `INPUT` + `PHANTOM` power-on button combo **only works over the 5-pin DIN MIDI port — it does NOT work over USB MIDI.**

> **CRITICAL — Failed Flash / Failed Boot Recovery Warning:**  
> If a firmware flash fails mid-transfer or the X-Station fails to boot, the normal UI (`GLOBAL` → `New OS from USB...`) will be inaccessible. In that event, holding **`STEREO` + `INPUT` + `PHANTOM`** during power-on is the **only** way to re-flash firmware — and because that hardware bootloader **only accepts 5-pin DIN MIDI**, you **must have a 5-pin DIN MIDI interface/cable** to recover.

> **Preset Compatibility & Backup Reminder:**  
> All old / stock factory presets will **not** sound the same on X-OS — start fresh from **Init patches** or use **premade X-OS compatible presets**. Always back up your user patches first and keep your original factory `XS3003 OS.syx` safe so you can revert at any time.

---

### Option 2 — Command-Line Build Scripts (Developer & Build Guide)

#### 1. Run Automated Verification Suites
```powershell
# Verify custom DSP56367 assembler encodings (bit-exact against DSP56300 spec)
python scripts/test_asm56367.py

# Run Q23 fixed-point reference simulations (Oscillators, ZDF Filter, Spread, 2x OS Distortion, TPT EQ)
python scripts/dsp_sim.py --check
```

#### 2. Assemble & Pack Flashable Firmware (`.syx`)
Place your stock `XS3003 OS.syx` in the repository root, then run:
```powershell
# Assemble src/main.asm, inject Stage 2 DSP image, apply LCD overrides, and pack .syx
python scripts/build_and_pack.py -o dist/xstation_xos.syx

# With optional Ghidra Headless round-trip disassembly verification
python scripts/build_and_pack.py --verify-ghidra -o dist/xstation_xos.syx
```
The packer verifies that the assembled DSP image fits within the `3,660`-word slot, validates all per-packet and grand SysEx checksums via a full unpack round-trip, and writes the flashable SysEx file to `dist/xstation_xos.syx`.

#### 3. Customizing Assembly or LCD Wave Labels
- **DSP Modules:** Edit modular assembly files in `src/inc/` (`osc_engine.inc`, `filter_zdf.inc`, `voice_ctrl.inc`, `fx_dist.inc`, `fx_eq.inc`, `defs.inc`). `build_and_pack.py` prints a per-file P-word budget on every build.
- **LCD Wave Labels:** Edit `config/lcd_overrides.json` (enforces strict ASCII length and null-terminator preservation).
- **Flashing to Hardware:** Either use `patcher/xos_patcher.py` (or the standalone `.exe`) or transmit `dist/xstation_xos.syx` via MIDI-OX / SysEx Librarian:
  - **USB MIDI (powered on):** Press `GLOBAL` and scroll to **`New OS from USB...`**, then send over the `XStation` USB MIDI port.
  - **5-Pin DIN Bootloader / Recovery (powered off):** Hold **`STEREO` + `INPUT` + `PHANTOM`** while powering ON, then send over **5-pin DIN MIDI** (this combo does **not** work over USB MIDI, and is the **only** recovery path if a flash fails or the unit won't boot).

---

## Documentation
- **[CHANGELOG.md](CHANGELOG.md)** — Release history for all hardware-verified `main` releases (`v1.0.0`, `v1.2.2`, `v1.3.1`).
- **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)** — Full technical architecture, memory map, DMA block engine, oscillator/ZDF/FX DSP math, and CPU budget.
- **[docs/RULES.md](docs/RULES.md)** — Engineering invariants, `VERSION` single-source-of-truth rules, and hardware-verified release workflow.
- **[docs/param_map.md](docs/param_map.md)** — Verified H8S ↔ DSP56367 X-RAM/Y-RAM parameter & knob map (including Part 1 Synth FX `X:$04E2..$051D`).
- **[docs/voice_ram_contract.md](docs/voice_ram_contract.md)** — Word-for-word 8-voice H8S ↔ DSP RAM contract and exact concert-pitch LUT formula.
- **[docs/hi08_protocol.md](docs/hi08_protocol.md)** & **[docs/hw_init.md](docs/hw_init.md)** — HI08 mailbox protocol, boot sequence, and hardware peripheral initialization.
