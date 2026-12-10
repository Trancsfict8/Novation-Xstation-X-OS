# Novation X-Station H8S/2320 ASCII LCD String Table

Scanned from `build/stock_rom.bin` (`XS3003 OS.syx`, 95,872 bytes) with ROM pointer cross-verification.

> [!IMPORTANT]
> **In-Place Override Rule:** Every string below is **null-terminated (`0x00`)** and referenced by fixed ROM pointers. Any replacement string MUST be `<= Max Byte Length`, padded with ASCII space (`0x20`) if desired, and MUST preserve the trailing `0x00` terminator at `ROM Offset + Max Byte Length`.
>
> *(Note: Front-panel synth knob names such as "Osc 1 Pitch" and "Filter Cutoff" are stored in Template 41 in the separate user-template flash area, not inside `XS3003 OS.syx`. The OS ROM holds the boot splash, global menus, FX/Audio Input parameter menus, and synth parameter option-value labels listed below.)*

---

## 1. Boot Splash & Identity Strings

| ROM Offset | Max Byte Length | Terminator / Padding | Stock Label | Linked Context / Notes |
|---|---|---|---|---|
| `0x00277` | 11 | `0x00` terminated, `0x20` padded | `X-Station  ` | Bootloader model string |
| `0x00288` | 8 | `0x00` terminated, `0x20` padded | `version ` | Bootloader version prefix |
| `0x03502` | 12 | `0x00` terminated, `0x20` padded | `    XStation` | **Main Boot Splash Line 1** (ptr @ `0x0351A`) — *safe test override!* |
| `0x0350F` | 11 | `0x00` terminated, `0x20` padded | `     3.0.03` | **Main Boot Splash Line 2** (ptr @ `0x0352A`) — *safe test override!* |
| `0x11897` | 13 | `0x00` terminated, `0x20` padded | `SYNTH PROG   ` | Synth program header label |

---

## 2. Effects & Audio Input Parameter Labels (`0x0A512..0x0ACCB`)

| ROM Offset | Max Byte Length | Terminator / Padding | Stock Label | Linked DSP RAM Param |
|---|---|---|---|---|
| `0x0A512` | 12 | `0x00` terminated | `Delay Level:` | `X:$04DA` (Delay Level) |
| `0x0A5AE` | 11 | `0x00` terminated | `Delay Time:` | `X:$04D6` (Delay Time) |
| `0x0A5BA` | 11 | `0x00` terminated | `Feedback  :` | `X:$04DC` (Delay Feedback) |
| `0x0A602` | 13 | `0x00` terminated | `Stereo Width:` | `X:$04DD` (Delay Stereo Width) |
| `0x0A610` | 10 | `0x00` terminated | `L/R Ratio:` | `X:$04D8` / `X:$04D9` (Delay L/R Ratio) |
| `0x0A67A` | 13 | `0x00` terminated | `Reverb Level:` | `X:$04C2` (Reverb Level) |
| `0x0A6AE` | 9 | `0x00` terminated | `Rev Type:` | `X:$04C7..$04D2` (Reverb Type) |
| `0x0A6B8` | 10 | `0x00` terminated | `Rev Decay:` | `X:$04C4` (Reverb Decay) |
| `0x0A73C` | 13 | `0x00` terminated | `Chorus Level:` | `X:$04BF` (Chorus Level) |
| `0x0A770` | 10 | `0x00` terminated | `Chor Type:` | `X:$04BB` (Chorus/Phaser Type) |
| `0x0A77B` | 10 | `0x00` terminated | `Rate     :` | `X:$04B9` (Chorus Rate) |
| `0x0A786` | 6 | `0x00` terminated | `Chorus` | `X:$04BB = 0` |
| `0x0A78D` | 6 | `0x00` terminated | `Phaser` | `X:$04BB = 1` |
| `0x0A7FA` | 11 | `0x00` terminated | `Mod Depth :` | `X:$04BC` (Chorus Mod Depth) |
| `0x0A806` | 11 | `0x00` terminated | `Mod Centre:` | `X:$04BD` (Chorus Mod Centre) |
| `0x0A846` | 11 | `0x00` terminated | `Feedback  :` | `X:$04BE` (Chorus Feedback) |
| `0x0A886` | 15 | `0x00` terminated | `Compress Ratio:` | `X:$04AD` (Comp Ratio) |
| `0x0A934` | 12 | `0x00` terminated | `Threshold dB` | `X:$04AC` (Comp Threshold) |
| `0x0A941` | 12 | `0x00` terminated, `0x20` padded | `Auto Gain   ` | `X:$04AE` (Comp Auto Gain) |
| `0x0A98C` | 9 | `0x00` terminated | `Attack  :` | `X:$04A7` (Comp Attack) |
| `0x0A996` | 9 | `0x00` terminated | `Release :` | `X:$04A8` (Comp Release) |
| `0x0A9D4` | 10 | `0x00` terminated | `Hold time:` | `X:$04A9` (Comp Hold) |
| `0x0AA14` | 11 | `0x00` terminated | `Peak Sens :` | Compressor Peak Sens |
| `0x0AA20` | 11 | `0x00` terminated | `Auto gain :` | `X:$04AE` |
| `0x0AA60` | 12 | `0x00` terminated | `Manual Gain:` | `X:$04AE` |
| `0x0AAAC` | 14 | `0x00` terminated | `Distort Level:` | `X:$04AF` (Distortion Level) |
| `0x0AAE2` | 13 | `0x00` terminated | `Compensation:` | `X:$04B1` (Distortion Comp) |
| `0x0AAF0` | 13 | `0x00` terminated | `Output Level:` | `X:$04B5` (FX Output Level) |
| `0x0AB7A` | 10 | `0x00` terminated | `Mid Range:` | `X:$04B7` (EQ Mid) |
| `0x0ABAC` | 13 | `0x00` terminated | `Treble Level:` | `X:$04B8` (EQ Treble) |
| `0x0ABBA` | 13 | `0x00` terminated | `Bass Level  :` | `X:$04B6` (EQ Bass) |
| `0x0ABF8` | 13 | `0x00` terminated | `Input 1 Gain:` | `Y:$0046` / `X:$0006` (Input 1 Gain) |
| `0x0ACCA` | 10 | `0x00` terminated | `Balance  :` | `X:$04E1` (Pan / Balance) |

---

## 3. Synth Option-Value Strings (`0x094FE..0x09980`)

| ROM Offset | Max Byte Length | Terminator / Padding | Stock Label | Linked Parameter |
|---|---|---|---|---|
| `0x094FE` | 7 | `0x00` terminated | `Chamber` | Reverb Type 0 |
| `0x09506` | 6 | `0x00` terminated | `S-Room` | Reverb Type 1 |
| `0x0950D` | 6 | `0x00` terminated | `L-Room` | Reverb Type 2 |
| `0x09514` | 6 | `0x00` terminated | `S-Hall` | Reverb Type 3 |
| `0x0951B` | 6 | `0x00` terminated | `L-Hall` | Reverb Type 4 |
| `0x09522` | 6 | `0x00` terminated | `G-Hall` | Reverb Type 5 |
| `0x095A2` | 4 | `0x00` terminated | `SINE` | Osc Waveform 0 (`SINE`) |
| `0x095A7` | 8 | `0x00` terminated | `TRIANGLE` | Osc Waveform 1 (`TRIANGLE` / PolyBLAMP Tilt Tri) |
| `0x095B0` | 8 | `0x00` terminated | `SAWTOOTH` | Osc Waveform 2 (`SAWTOOTH` / PolyBLEP Saw) |
| `0x095B9` | 9 | `0x00` terminated | `SQR/PULSE` | Osc Waveform 3 (`SQR/PULSE` / PolyBLEP PWM) |
| `0x095C3` | 9 | `0x00` terminated | `WHT/NOISE` | Osc Waveform 4 (LFSR White Noise) |
| `0x095CD` | 8 | `0x00` terminated | `HP NOISE` | Osc Waveform 5 (HP Colored Noise) |
| `0x095D6` | 8 | `0x00` terminated | `BP NOISE` | Osc Waveform 6 (BP Colored Noise) |
| `0x095DF` | 9 | `0x00` terminated | `HBP NOISE` | Osc Waveform 7 (HBP / Air Noise) |
| `0x095E9` | 5 | `0x00` terminated | `ORGAN` | Osc Waveform 8 -> **`SSAW5`** (JP-8000 5-Saw Supersaw) |
| `0x095EF` | 10 | `0x00` terminated | `HARPSICORD` | Osc Waveform 9 -> **`VIRUS SAW`** (Virus TI Fat Saw) |
| `0x095FA` | 9 | `0x00` terminated | `ELECPIANO` | Osc Waveform 10 -> **`WAVEFOLD`** (West-Coast Wavefolder) |
| `0x09604` | 9 | `0x00` terminated | `SLAP BASS` | Osc Waveform 11 -> **`THRU-Z FM`** (2-Op Thru-Zero FM) |
| `0x0960E` | 9 | `0x00` terminated | `RHODPIANO` | Osc Waveform 12 -> **`WT:GLASS`** (Morph Wavetable 0) |
| `0x09618` | 9 | `0x00` terminated | `RHOD TINE` | Osc Waveform 13 -> **`WT:VOCAL`** (Morph Wavetable 1) |
| `0x09622` | 9 | `0x00` terminated | `WHURLY EP` | Osc Waveform 14 -> **`WT:BRASS`** (Morph Wavetable 2) |
| `0x0962C` | 8 | `0x00` terminated | `CLAVINET` | Osc Waveform 15 -> **`WT:METAL`** (Morph Wavetable 3) |
| `0x09635` | 8 | `0x00` terminated | `ANA BASS` | Osc Waveform 16 -> **`WT:ACID`** (Morph Wavetable 4) |
| `0x098B0` | 9 | `0x00` terminated, `0x20` padded | `LOW-PASS ` | Filter Type 0 |
| `0x098BA` | 9 | `0x00` terminated | `BAND-PASS` | Filter Type 1 |
| `0x098C4` | 9 | `0x00` terminated | `HIGH-PASS` | Filter Type 2 |
| `0x0996A` | 8 | `0x00` terminated | `12dB/OCT` | Filter Slope 0 |
| `0x09973` | 8 | `0x00` terminated | `24dB/OCT` | Filter Slope 1 |

---

## 4. Global & Synth Settings Menu Labels (`0x03C02..0x03D90`)

| ROM Offset | Max Byte Length | Terminator / Padding | Stock Label | Linked Setting |
|---|---|---|---|---|
| `0x03C02` | 5 | `0x00` terminated | `44.1K` | Sample rate 44.1 kHz (`Y:$0044 > $0763`) |
| `0x03C08` | 5 | `0x00` terminated, `0x20` padded | `48K  ` | Sample rate 48 kHz (`Y:$0044 <= $0763`) |
| `0x03C0E` | 15 | `0x00` terminated | `Def SampleRate:` | Default sample rate menu |
| `0x03C5A` | 16 | `0x00` terminated | `Synth Tune Cents` | Global master tune |
| `0x03C90` | 15 | `0x00` terminated | `Synth Transpose` | Global transpose |
| `0x03CC4` | 16 | `0x00` terminated | `Synth Glob Sync:` | Global clock sync |
| `0x03D06` | 15 | `0x00` terminated | `Synth Vel Resp:` | Velocity curve |
| `0x03D46` | 16 | `0x00` terminated | `Syn Local Cntrl:` | Local control |
| `0x03D7C` | 15 | `0x00` terminated | `Synth Midi Src:` | Synth MIDI source |
