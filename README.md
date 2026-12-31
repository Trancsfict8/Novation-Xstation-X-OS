# Novation X-Station X-OS

A clean-room, open-source **Motorola DSP56367** synthesis and effects engine + display/workflow enhancement suite for the **Novation X-Station** (`XS3003 OS`). X-OS replaces the entire Stage 2 DSP audio engine from scratch—expanding 0-wait internal P-RAM capacity to **3,892 words** via an Option A2 Stage 3 boot overlay—while protecting the factory H8S/2320 bootloader sector (`0x00000..0x03FFF`) byte-for-byte and preserving every knob, button, MIDI CC, patch slot, and factory template workflow.

---

## What Changed From Stock (`XS3003 OS`)

| Subsystem | Stock `XS3003 OS` | **X-Station X-OS (v2.0.1)** |
|---|---|---|
| **Audio Engine Architecture** | Sample-by-sample ISR (8v) | **12-Voice (`8` H8S + `4` DSP Ghost Release, `0 B` H8S) 32-sample ping-pong ESAI DMA block engine** (`0.67 ms` latency @ 48 kHz; 8v `1× SSAW7 + 24 dB`: **`69.95%` bypass / `76.08%` Active Phaser / `89.57%` Phaser + Dist + EQ**, 10v `92.50%` Active Phaser) with minimal ~1.5% ISR overhead, **Ghost-First (`78%`) + Two-Tier (`81% / 89%`) CPU Guard**, `+12 dB` pre-FX bus gain, and **`-3 dBFS` stereo brickwall safety limiter** |
| **Oscillators (12v Effective Poly)** | Basic VA + static ROM waves | **17-slot modern oscillator engine**: Sine wavefold, Tri phase-tilt, Saw parabolic bend (**Osc Character**), PolyBLEP PWM, Colored Noise w/ **Env 2 cutoff mod** (~5.5-oct sweep), **JP-8000 7-Saw Supersaw (`SSAW7`)**, **Fat Saw**, West-Coast Wavefolder, Thru-Zero Linear FM, **5 Intense Morphing Spectral Wavetables** (`WT:SYNC..ACID`), Hard Sync, Ring Mod, & **`-24..+24` Osc 1/2/3 Semitone** |
| **Envelopes** | Linear/digital stock EG | **Analog RC-Charge / Exponential Env 1 & Env 2**: `1.33 ms` click-free instant attack, `251 ms` @ 12 o'clock decay/release, zero-stall Sustain-Up floor, exact Release-to-zero, full Amp Env Velocity, + Mod Matrix exponential **`AMPDC`/`AMPRL`/`FLTDC`** & **`FLTSU`** |
| **Filter** | Stock digital filter | **Zero-Delay Feedback (ZDF) Nonlinear Filter**: 24 dB Roland/Prophet 4-pole Ladder w/ **Analog `c = 0.50` resonance bass comp (`+8.56 dB`)** + 12 dB Cytomic TPT SVF (**LP / BP / HP / 12 dB Notch**), **`Analog`/`Digital` Filter Model**, **`Tube`/`Hard`/`Digital` Overdrive**, **`~19.8 kHz` max cutoff**, zero HF limit cycles, and **glitch-free Wide-Open LP Bypass** (`24 kHz` pass-through, `-29.2%` CPU) |
| **Modulation, LFO 3, Arp & Mod Matrix** | 2 LFOs & Pan Mod | **32 LFO shapes** (`SMTH RAND`, `NOISE`), **true free-running global `Common = ON`** LFO 1/2 + **instant Block-0 `Delay = 0`** + **Global LFO 3** (wired **3rd LFO LED**, 7 destinations + **`OFF`**, **`MenuBtn 3` P14–16** incl. **LFO 3 Delay**) + **3-Slot Mod Matrix** (**8 Sources × 15 Destinations** w/ `FLTDC`/`FLTSU` + Cross-Mod `M2AMT`/`M3AMT`, `>` 5-char layout, & live `Control` Quick-Depth) + **`MenuBtn 4` P7 Arp Time Div** (all 16 clock divisions) + simultaneous **Pan Spread** & **Pan Mod LFO** |
| **Live LCD Graphics & Telemetry** | Static ASCII text | **Live CGRAM parameter graphics** (all 17 Osc Character glyphs, Filter LP/BP/HP/**Notch V-dip** + `OPEN`, 15×8 ADSR, 15×8 3-Band EQ + signed Mid `-64..+63`, 4 Dist curves + `BYP`), **`12.5 Hz` Idle Telemetry** (1-cell vertical CPU meter w/ top-10% ceiling + `0..8` Voice Stack + 400 ms Bolt), & **20×16 `X-OS` Pixel Boot Logo** |
| **FX Engine & Workflow** | Multi-FX (Input + Synth) | **Focused Synth Part 1 3-Block Stereo FX** (Part 1 boot-default + FX `1/2` & `1+2` lock in Synth Mode; 3-way directional FX Select **`Phaser ↔ Distortion ↔ EQ`**): **True 2-Page 4-Mode 96 kHz Stereo Distortion** (`Tube`/`H-Clip`/`Rectif`/`SRR` + phase-aligned `Dist Mix`) → **True 2-Page Global Stereo 4-Stage FX Phaser** (`+2.5 dB` compensated 50/50 mix, Rate, `±0.85` FB, `0°..180°` Stereo Sprd, `±2 oct` Sweep Center, 12-cyc True Bypass) → **True 2-Page 3-Band TPT EQ** (`Pan Spread` + `Output Level` on P2) |

> **Stock Preset Compatibility Note:**  
> **Stock X-Station factory presets are not 100% compatible with X-OS** due to the custom VA oscillator core, analog RC envelopes, `+12 dB` gain staging, ZDF filter response, and focused Synth FX architecture (Delay, Reverb, and Compressor bypassed). Note that Init patches default `Dist Mix    :` and `Phaser Level:` to `0`, so raise `Dist Mix    :` > 0 on **Distortion Page 1** or turn **Phaser Level** > 0 on **FX Block 2** to engage them. For best results, **start from an Init patch** when designing sounds on X-OS.

> **Why Delay, Reverb, Compressor, and Audio Input 2 (Part 0) FX Are Excluded:**  
> Even with X-OS's Stage 3 DSP56367 boot overlay expanding 0-wait internal P-RAM from the stock `3,660` words to **`3,892` P-words** (`3,653 / 3,892` used in v2.0.1, `239`w total free headroom for upcoming synth/FX upgrades), the DSP56367 runs at **3,625 cycles/sample @ 48 kHz**. X-OS intentionally dedicates that P-RAM and cycle budget to **12-voice effective polyphony (8 H8S voices + 4 DSP Ghost Release tail slots) with modern oscillators (incl. all-naive 7-saw `SSAW7`, intense wavetables & Osc Character morphs), analog RC envelopes, multi-model ZDF nonlinear filtering + 12 dB Notch, Global LFO 3 + `Entropy`, a 15-destination Cross-Mod 3-Slot Modulation Matrix, and 3 simultaneous stereo Synth FX blocks (4-mode 96 kHz 2× oversampled stereo distortion + Global Stereo 4-Stage All-Pass Phaser + stereo 3-band TPT EQ)** rather than spreading it thin across time-based FX or external input FX.

---

## Feature List & Front-Panel Control Map

- **Oscillators (Waves `0..16`, Live 10×8 CGRAM Wave-Shape Glyphs & Dynamic `"Osc 1/2/3 Character"` LCD):**
  - `0` Sine (**Wavefold** via `PW`/Character) · `1` PolyBLAMP **Phase-Tilt** Triangle · `2` PolyBLEP Saw (**Parabolic Bend** via `PW`/Character) · `3` PolyBLEP PWM (5–95%)
  - `4..7` 24-bit Galois LFSR White / HP / BP / HBP Noise (**~5.5-octave** cutoff sweep + front-panel **Osc Mod Env Depth** → Noise cutoff modulation on `Waves 5..7`)
  - `8` **SSAW7** (All-naive loop-inverted JP-8000 7-Saw Supersaw on Osc 1 & 2 with concave detune curve `0.20*u + 0.80*u^8`, fixed equal high-mix law, non-uniform stacked unison phases, $f_0$-tracking fundamental HPF, zero crossover seam across the keyboard, & live detune-bar glyph)
  - `9` **Fat Saw** (Always-on slowly beating dual-saw with 180°-boot-aligned Flat-Top mipmaps and subtle parabolic ramp tilt)
  - `10` **WAVEFOLD** (West-Coast 3-pass wavefolder) · `11` **THRU-Z FM** (2-op Thru-Zero Linear FM)
  - `12..16` **Intense Morphing Spectral Wavetables** (`WT:SYNC`, `WT:GROWL`, `WT:METAL`, `WT:MONST`, `WT:ACID`) in external SRAM with matching auto-generated 10×8 CGRAM glyphs
  - Sub-sample **Hard Sync** (Osc 2 → Osc 1), **Ring Mod** (Osc 1 × Osc 2), Osc 2 → Osc 3 **TZFM**, stock-matched **Osc Start Phase** reset, and widened **`-24..+24` Osc 1/2/3 Semitone** (`CC 40/48/56`, `64 = 0` legacy center, Pot & Encoder).
- **Analog RC Envelopes (Env 1 & Env 2) + Live 15×8 ADSR Contour:**
  - Authentic RC-charge Attack (`1.33 ms` click-free instant → `227 ms` @ 12 o'clock → `8.06 s` max) and exponential power-law Decay/Release (`6.3 ms` → `251 ms` @ 12 o'clock → `8.84 s` max) with full Amp Env Velocity, anti-stall Sustain-Up floor, click-free retrigger pickup, and full H8S readback compatibility.
- **ZDF Nonlinear Filter (`MenuBtn 2` P3/P4) + `12 dB Notch` + Live 10×8 Response & `OPEN` Readout:**
  - **24 dB/oct** Roland/Prophet 4-pole ZDF Ladder (LP/BP/HP) with **exact Analog `c = 0.50` resonance bass compensation** (`+8.56 dB` passband low-end retained at high Q) and **12 dB/oct** Cytomic TPT SVF (**LP / BP / HP / Notch**, Type `0..3` with live **10×8 V-dip** glyph on Notch).
  - Runs up to **`~19.8 kHz`** with zero HF limit cycles, 10.7 ms cutoff smoother, instant Note-On keytrack snap, and **Wide-Open LP Bypass** (`Cutoff == 127`, `Res == 0`, `Overdrive == 0` displays **`OPEN`**, passes full 24 kHz audio untouched, continuously tracks `VS_FILT_CUR` for glitch-free bypass exit, and saves `-29.2%` CPU).
  - **`Filter Edit` Submenu (`MenuBtn 2`, Pages 3 & 4, wrap-around `0 ↔ 3`):** Page 3 **`Filter Model`** (`Analog` / `Digital`) and Page 4 **`Overdrive Type`** (`Tube` / `Hard` / `Digital` wrap), saved natively in Flash (`patch[0xB2]`).
- **Global LFO 3 + `Entropy` Macro + Wired 3rd LFO LED + LFO Edit Submenu (`MenuBtn 3`):**
  - **LFO 1 & 2:** All 32 Factory shapes (free + MIDI clock sync + S&H), with Shape 5 upgraded to **`SMTH RAND`** (C1 cubic smoothstep) and Shape 31 upgraded to **`NOISE`** (`fs/32` LFSR), **true free-running global `Common = ON`** (immune to idle-voice freeze and staccato resets while keeping `Common = OFF` 100% per-voice KeySync), **instant 100% Block-0 output at `Delay = 0`** (zero cutoff catch-up slew), full Delay/Fade-In/Gate-Delay/Mode for `Delay >= 1`, and Mixer Level Mods.
  - **LFO Select Button:** Cycles `LFO 1 → LFO 2 → LFO 3` in Synth Mode, lighting the physical **3rd LFO LED**.
  - **LFO 3 Panel Controls (Bank 2):**
    - **`Waveform` (▲ top button):** Cycles all 32 LFO waveforms with wrap-around.
    - **`Dest` (▼ bottom button):** Cycles 7 locked destinations + **`OFF`** (`0..7 → 0`) — **`Flt Cut`**, **`Flt Res`**, **`Flt Env`**, **`Dist Drv`**, **`Entropy`** (4-target analog instability macro), **`Amp Trem`** (symmetric unclipped tremolo), **`LFO1+2FM`**, and **`OFF`** (silences all panel destinations so LFO 3 can drive the Mod Matrix exclusively).
    - **`LFO Speed` & `LFO Delay` Knobs:** Control LFO 3 **Rate** and **Depth**.
  - **`LFO Edit` Submenu (`MenuBtn 3`, Pages 14–16, wrap-around `0 ↔ 16`):**
    - **Page 14 (`LFO 3 Unipolar`):** `OFF` (Bipolar) / `ON ` (Unipolar).
    - **Page 15 (`LFO 3 Init Phase`):** `0..127` start phase.
    - **Page 16 (`LFO 3 Delay`):** `0..127` fade-in delay (`0` = instant 100%, `> 0` resets on every Note-On using the stock exponential delay curve, saved in `patch[0x59]`).
    - All 7 LFO 3 parameters (`Rate`, `Wave`, `Depth`, `Dest`, `Unipolar`, `Init Phase`, `Delay`) save and recall natively in Flash presets.
- **Arp Time Division (`MenuBtn 4` Page 7, wrap-around `0 ↔ 7`):**
  - Exposes all **16 stock Arp Clock Divisions** (`32nd T` .. `1 bar`) directly on **`MenuBtn 4` Page 7 (`"Arp Time Div"`)**, synced live to the Arp clock engine (`patch[0x55]`) with native Flash save/recall.
- **3-Slot Modulation Matrix (Synth Mode Lower-Right Panel, 100% Stock Pass-Through Outside Synth Mode):**
  - **8 Sources:** `LFO1`, `LFO2`, raw pre-depth `LFO3`, `ENV1`, `ENV2`, `VELO` (raw Note-On Velocity), `AFTT` (Aftertouch), `MODW` (Mod Wheel).
  - **15 Destinations (5-Char `>` Layout):** `OFF  `, `CUTOF` (Filter Cutoff), `RESON` (Filter Resonance), `DRIVE` (Filter Overdrive), `CHAR ` (Osc Character), `PITCH` (All-Osc Pitch), `AMPRL` (Amp Release, exp), `LFO1R` (LFO 1 Rate, exp), `LFO2R` (LFO 2 Rate, exp), `LFAMT` (LFO 1+2 Amount), `AMPDC` (Amp Decay, exp), **`FLTDC`** (Filter Env 2 Decay, exp), **`FLTSU`** (Filter Env 2 Sustain), and sequential Cross-Mod **`M2AMT`** (Slot 2 Depth) & **`M3AMT`** (Slot 3 Depth).
  - **Front-Panel Controls:**
    - **`Select` button:** Enters Mod Matrix + blinks Play/Synth LED (press `Play/Synth` to exit); inside Matrix, cycles **`M1 → M2 → M3 → M1`**.
    - **`Bank/Page Up & Down`:** Moves `*` cursor across **`*SRC` ↔ `*DST` ↔ `*Depth`**.
    - **`Data/Value` knob:** Edits the selected field (bipolar Depth `-64..+63`, **`Depth: OFF`** at `0`).
    - **`Control` knob (Live Quick-Depth):** Always-active bipolar Depth for the active slot — edits Depth in-place inside Matrix without moving the `*` cursor, or pops up cleanly from Idle (`M1: ENV2 > CUTOF / Depth: +36`) and auto-returns without latching the menu LED.
  - All 3 slots save and recall natively in Flash presets (`0x00` = `OFF` on legacy patches).
- **Stereo FX & Output Stage (Synth Part 1, `+12 dB Boost → Distortion → Global Stereo Phaser → EQ → -3 dBFS Limiter`):**
  - **Synth-Mode FX Workflow:** Boots into **Part 1 (Synth) + Distortion** with FX `1/2` & `1+2` buttons locked in Synth Mode (Audio Interface / Controller templates stay 100% stock), and 3-way directional FX Select Up/Down cycles **`Phaser (Chorus LED) ↔ Distortion ↔ EQ`**.
  - **True 2-Page 4-Mode 96 kHz Stereo Distortion (Automatic Menu LED):**
    - **Page 1 (Menu LED OFF):** **`Dst Type:`** (`Tube`, `H-Clip`, `Rectif`, `SRR`) and **`Dist Mix    :`** (exact 3.0-sample phase-aligned Dry/Wet blend, `0` = True Bypass + **`BYP`** readout + live transfer curve glyphs).
    - **Page 2 (Menu LED ON):** **`Compensation:`** (`36 dB`) and **`Output Level:`** (`-24..+12 dB`).
  - **True 2-Page Global Stereo 4-Stage All-Pass FX Phaser (FX Block 2, Physical Chorus/Phaser LED):**
    - **FX Level Knob (`Phaser Level:`):** Loudness-compensated 50/50 mix (`+2.47 dB` passband presence + `-41.5 / -40.2 dB` infinite-null notches at `127`, bit-exact `12`-cycle True Bypass at `0` for 100% legacy preset parity).
    - **Page 1 (Menu LED OFF):** **`Phaser Rate :`** (`~0.02..15 Hz` exponential stereo triangle LFO) and signed **`Feedback:`** (`-64..+63` → `±0.85` bipolar feedback clamped via shared Q23-guarded `fz_fb_sat`).
    - **Page 2 (Menu LED ON):** **`Stereo Sprd :`** (`0..127` → `0°..180°` L/R LFO phase offset, Init `64 = 90°`) and **`Sweep Center:`** (`0..127` → `±2.0 oct` sweep shift), all saved & recalled natively in Flash patches.
  - **True 2-Page 3-Band Stereo TPT EQ + Simultaneous Pan Spread & Pan Mod LFO:**
    - **Page 1 (Menu LED OFF):** **`Treble:`** (`5.6 kHz`), **`Bass  :`** (`200 Hz`), and signed **`Mid Range:`** (`2.0 kHz`, `-64..+63`) with live **15×8 3-Band EQ Curve** and True Bypass at `0 dB`.
    - **Page 2 (Menu LED ON):** Dedicated **`Pan Spread  :`** (`0..127`, Init `0`, spreads alternating voices L/R simultaneously alongside stock **Pan Mod LFO**) and **`Output Level:`** mirror.
- **Live Idle-Screen Telemetry (`12.5 Hz`) & Custom 20×16 `X-OS` Boot Logo:**
  - Synth Idle Line 1 (`X-OS  [C][V][!]    000`) shows a live **1-cell vertical CPU bar meter** (bottom-to-top fill with alternating `#.#.#` top-10% ceiling indicator), **`0..8` Active Voice Stack Meter**, and **400 ms sticky Lightning Bolt** on H8S voice steal or DSP CPU Guard (**Ghost-First `78%`**, H8S Tier 1/2 `81% / 89%`).
  - Power-on displays a balanced 20×16 **`X-OS`** pixel emblem and live firmware version (`X-STATION / X-OS 2.0.1`).

---

## Prerequisites, Legal & Disclaimer

> **Unofficial Project — No Affiliation Disclaimer:**  
> This project is an independent, unofficial community effort and is **in no way affiliated with, endorsed by, sponsored by, or supported by Novation or Focusrite Audio Engineering Ltd.** All product names, trademarks, and registered trademarks (including *Novation*, *X-Station*, and *Focusrite*) are the property of their respective owners and are used strictly for hardware identification and compatibility purposes. Do **not** contact Novation/Focusrite support regarding this firmware.

> **Use At Your Own Risk — No Warranty:**  
> This software and firmware are provided **"AS IS"**, without warranty of any kind, express or implied. By building, patching, or flashing this firmware onto your hardware, **you assume all risks** — including potential data loss, preset incompatibility, interrupted updates, or hardware malfunction. Always back up your user patches and templates first, keep your original factory `XS3003 OS.syx` safe, and understand that recovering from a failed flash or unbootable OS requires a 5-pin DIN MIDI interface.

> **Clean-Room Copyright Notice:**  
> This repository contains **100% clean-room DSP56367 source code, H8S display/UI patch builders, tooling, and documentation**. It does **not** include any copyrighted Novation factory firmware, H8S ROM binaries, or `.syx` files.

To build a flashable `.syx` image for your hardware, you must supply your own legally obtained copy of the factory **`XS3003 OS.syx`** (Novation X-Station OS 3.0.03) and place it in the root of this directory as `XS3003 OS.syx` (which is git-ignored) or select it via the GUI patcher.

- **Required:** Python 3.10+ (standard library only — zero external pip dependencies).
- **Optional:** [Ghidra](https://ghidra-sre.org/) (`DSP56300:LE:24:default` & `H8:BE:32:H8300`) for automated round-trip disassembly verification (`--verify-ghidra`).

---

## How to Patch & Install X-OS

There are **two ways** to patch your factory `XS3003 OS.syx` into X-OS — both produce the exact same bit-for-bit verified `.syx` firmware (with permanent `0x00000..0x03FFF` bootloader protection):

| Method | Best For | Requirements |
|---|---|---|
| **Option 1: GUI Firmware Patcher & MIDI Flasher** (`X-Station-XOS-Patcher_v<VERSION>.exe` or `patcher/xos_patcher.py`) | **Most users** — all-in-one GUI to pick your factory `.syx`, patch it, and flash over USB MIDI or 5-pin DIN MIDI | **Pre-built `.exe` ([GitHub Releases](https://github.com/Trancsfict8/Novation-Xstation-X-OS/releases)):** None (no Python needed!)<br>**From source:** Python 3.10+ (stdlib only) |
| **Option 2: Command-Line Build Scripts** (`scripts/build_and_pack.py`) | **Developers & custom DSP/LCD builds** — assemble, test, and pack `.syx` from the terminal (plus optional Ghidra verification) | Python 3.10+ (stdlib only); optional Ghidra + MIDI-OX / SysEx Librarian |

---

### Option 1 — GUI Firmware Patcher & MIDI Flasher (Recommended)

The GUI patcher lives in [`patcher/`](patcher/) and handles everything in one window: validating your factory `XS3003 OS.syx`, assembling and patching X-OS locally, enforcing the bootloader protection guardrail and full round-trip SysEx checksum verification, and sending the firmware directly to your X-Station over **USB MIDI** or a **5-pin DIN MIDI interface**.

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
2. **Step 2:** Click **Patch Firmware** to assemble the clean-room DSP56367 engine, apply LCD overrides, UI/LFO 3 hooks, & version tags, save the verified `.syx`, and run full round-trip SysEx + bootloader verification.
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

# Run Q23 fixed-point & live DSP56300Emu regression simulations
python scripts/dsp_sim.py --check
```

#### 2. Assemble & Pack Flashable Firmware (`.syx`)
Place your stock `XS3003 OS.syx` in the repository root, then run:
```powershell
# Assemble src/main.asm, inject Stage 2 + Stage 3 DSP image, apply LCD overrides & H8S UI hooks, and pack .syx
python scripts/build_and_pack.py -o dist/xstation_xos_v2.0.1.syx

# With optional Ghidra Headless round-trip disassembly verification
python scripts/build_and_pack.py --verify-ghidra -o dist/xstation_xos_v2.0.1.syx
```
The packer verifies that the assembled DSP image fits within the `3,892`-word Stage 2 + Stage 3 P-RAM ceiling, enforces byte-for-byte protection of `0x00000..0x03FFF`, validates all per-packet and grand SysEx checksums via a full unpack round-trip, and writes the flashable SysEx file to `dist/xstation_xos_v2.0.1.syx`.

#### 3. Customizing Assembly or LCD Wave Labels
- **DSP Modules:** Edit modular assembly files in `src/inc/` (`osc_engine.inc`, `filter_zdf.inc`, `voice_ctrl.inc`, `fx_dist.inc`, `fx_phaser.inc`, `fx_eq.inc`, `defs.inc`). `build_and_pack.py` prints a per-file P-word budget on every build.
- **LCD Wave Labels:** Edit `config/lcd_overrides.json` (enforces strict ASCII length and null-terminator preservation).
- **Flashing to Hardware:** Either use `patcher/xos_patcher.py` (or the standalone `.exe`) or transmit `dist/xstation_xos_v2.0.1.syx` via MIDI-OX / SysEx Librarian using the USB or 5-pin DIN instructions above.

---

## Documentation
- **[CHANGELOG.md](CHANGELOG.md)** — Release history for all hardware-verified `main` releases (`v1.0.0`, `v1.2.2`, `v1.3.1`, `v1.5.0`, `v1.5.1`, `v1.5.2`, `v1.6.3`, `v1.7.1`, `v1.7.2`, `v1.7.3`, `v2.0.0`, `v2.0.1`).
- **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)** — Full technical architecture, memory map, DMA block engine, oscillator/envelope/ZDF/Phaser/LFO 3/Mod Matrix/FX DSP math, Stage 3 boot overlay, and H8S UI hook summary.
- **[docs/CAVES.md](docs/CAVES.md)** — Single source of truth for all H8S/2320 ROM caves (`116 B` free reserve), hook sites, HD44780 CGRAM slots (`0x00..0x08`), custom SRAM, and native patch-byte allocations.
- **[docs/bootloader_map.md](docs/bootloader_map.md)** — Verified H8S/2320 bootloader sector byte map (`0x00000..0x03FFF`) enforced on every build.
- **[docs/RULES.md](docs/RULES.md)** — Engineering invariants, `VERSION` single-source-of-truth rules, and hardware-verified release workflow.
- **[docs/param_map.md](docs/param_map.md)** — Verified H8S ↔ DSP56367 X-RAM/Y-RAM parameter & knob map (including Part 1 Synth FX & LFO 3 `X:$04E2..$051D`).
- **[docs/voice_ram_contract.md](docs/voice_ram_contract.md)** — Word-for-word 8-voice H8S ↔ DSP RAM contract and exact concert-pitch LUT formula.
- **[docs/hi08_protocol.md](docs/hi08_protocol.md)** & **[docs/hw_init.md](docs/hw_init.md)** — HI08 mailbox protocol, boot sequence, and hardware peripheral initialization.
