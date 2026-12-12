# Novation X-Station DSP56367 Parameter & Knob Map

Derived from H8S/2320 parameter writers (`0x01200..0x01246`, `0x11C4A..0x14EAE`) and DSP56367 memory layout (`P:$021B..P:$028C`, `P:$0444..P:$04F4`, `P:$083B..P:$0909`).

The H8S writes directly into DSP56367 `X:` and `Y:` internal RAM using the 16-bit HI08 address word:
- Bit 15 = `0` (`0x0000..0x7FFF`) -> **`X:` RAM**
- Bit 15 = `1` (`0x8000..0xFFFF`) -> **`Y:` RAM**

---

## 1. Always-Live Hardware Pots & Controllers (Active Without Pressing Any Key!)

These parameters are written directly to DSP `X:` RAM immediately whenever the physical control is turned, **even before any MIDI note is triggered**:

| Param / HI08 Word | DSP RAM Address | Value Range (24-bit) | H8S Writer | Stock Function / Physical Control |
|---|---|---|---|---|
| `0x0002` | `X:$0002` | `$000008` | `0x11AD2` | Synth voice count (init = 8) |
| `0x0003` | `X:$0003` | `$000002` | `0x11ADE` | FX channel count (init = 2) |
| `0x0004` | `X:$0004` | 24-bit tempo phase | `0x1508E` | Master MIDI/Global Clock rate |
| `0x0005` | `X:$0005` | 24-bit tempo inv | `0x15062` | Master MIDI/Global Clock period |
| `0x0006` | `X:$0006` | `$000000..$7FFFFF` | `0x14E00` | Audio Input 1 fine digital gain |
| `0x0007` | `X:$0007` | `$000000..$7FFFFF` | `0x14E00` | Audio Input 2 fine digital gain |
| `0x0021` | `X:$0021` | `$000000..$7E0200` (unsigned Q23, squared) | `0x14E94` (from `0x0121A`) | **Main / Audio Out Volume** physical pot (polled continuously!) |
| `0x0022` | `X:$0022` | `$000000..$7E0200` (unsigned Q23, squared) | `0x14E9C` (from `0x01236`) | **Headphones Volume** physical pot (polled continuously!) |
| `0x0023` | `X:$0023` | `$000000..$7E0000` (unsigned Q23) | `0x14E66` (from `0x01228`) | **Direct Monitor / USB Mix** (side A, polled continuously!) |
| `0x0024` | `X:$0024` | `$000000..$7E0000` (unsigned Q23) | `0x14E66` (from `0x01228`) | **Direct Monitor / USB Mix** (side B, complementary) |
| `0x0025` | `X:$0025` | `$000000..$7FFE00` (unsigned Q23) | `0x11F20` | **Mod Wheel / Controller 1** (part 0; part 1 at `X:$0028`) |
| `0x0026` | `X:$0026` | `$000000..$7FFE00` (unsigned Q23) | `0x11F38` | **Aftertouch / Controller 2** (part 0; part 1 at `X:$0029`) |
| `0x0027` | `X:$0027` | `$000000..$7FFE00` (unsigned Q23) | `0x11F50` | **Breath / Controller 3** (part 0; part 1 at `X:$002A`) |

---

## 2. Always-Live Effects & Channel Strip Knobs (`X:$04A6..X:$051D`)

Written by H8S `0x13AC2..0x14248` with **no active-voice check** — stride `$3C` (60 words per part):
- **Part 0 (`X:$04A6..$04E1`) = Audio Input FX** (ignored in Cleanroom Stage 4)
- **Part 1 (`X:$04E2..$051D`) = Synth Engine FX** (add `+$3C` to every Part 0 address below; e.g., Synth Pan Mod Rate = `X:$051A`, Sync = `X:$051B`, Depth = `X:$051C`, Balance = `X:$051D`!)

| Param / HI08 Word | DSP RAM Address | Value Range (24-bit) | H8S Writer | Stock Function / Physical FX Knob |
|---|---|---|---|---|
| `0x04A7` | `X:$04A7` | 24-bit coeff | `0x13B16` | Compressor Attack (`er6+0x20`) |
| `0x04A8` | `X:$04A8` | 24-bit coeff | `0x13B44` | Compressor Release (`er6+0x22`) |
| `0x04A9` | `X:$04A9` | 24-bit coeff | `0x13B72` | Compressor Hold (`er6+0x21`) |
| `0x04AC` | `X:$04AC` | 24-bit signed | `0x13BD8` | Compressor Threshold (`er6+0x1F`) |
| `0x04AD` | `X:$04AD` | 24-bit ratio | `0x13BFE` | Compressor Ratio (`er6+0x1E`) |
| `0x04AE` | `X:$04AE` | 24-bit gain | `0x13C18` | Compressor Auto/Manual Gain (`er6+0x24`) |
| `0x04AF` | `X:$04AF` | `$000000..$7FFFFF` | `0x13C32` | **Distortion Level** (`er6+0x2A`) |
| `0x04B1` | `X:$04B1` | `$3C0000..$780000` | `0x13C8A` | **Distortion Compensation / Output** (`er6+0x2B`) |
| `0x04B5` | `X:$04B5` | 24-bit signed | `0x13D2C` | **EQ / Output Level** (`er6+0x2C`) |
| `0x04B6` | `X:$04B6` (`+$3C` = `X:$04F2`) | `$C00000..$7E0000` | `0x13D46` | **EQ Bass** (`er6+0x30`, `0` = 0 dB, 200 Hz Low Shelf) |
| `0x04B7` | `X:$04B7` (`+$3C` = `X:$04F3`) | `$C00000..$7E0000` | `0x13D64` | **EQ Treble** (`er6+0x31`, `0` = 0 dB, 5.6 kHz High Shelf — verified DSP `P:$0D1C`) |
| `0x04B8` | `X:$04B8` (`+$3C` = `X:$04F4`) | `$C00000..$7E0000` | `0x13D82` | **EQ Mid Range** (`er6+0x32`, `0` = 0 dB, 2.0 kHz Mid Bell — verified DSP `P:$0D26`) |
| `0x04B9` | `X:$04B9` | 24-bit rate | `0x13DE8` | **Chorus Rate** (`er6+0x16`) |
| `0x04BB` | `X:$04BB` | `0` or `1` | `0x13DFE` | **Chorus / Phaser Type** (`er6+0x15`) |
| `0x04BC` | `X:$04BC` | 24-bit depth | `0x13E1C/76` | **Chorus Mod Depth** (`er6+0x17`) |
| `0x04BD` | `X:$04BD` | 24-bit centre | `0x13E50/B8` | **Chorus Mod Centre** (`er6+0x18`) |
| `0x04BE` | `X:$04BE` | signed Q23 | `0x13ED8` | **Chorus Feedback** (`er6+0x19`) |
| `0x04BF` | `X:$04BF` | `$000000..$7F0000` (linear `0..127 << 16`) | `0x13EEE` | **Chorus Level** (`er6+0x14`) — *ideal always-live front-panel FX knob!* |
| `0x04C2` | `X:$04C2` | `$000000..$7F0000` (linear `0..127 << 16`) | `0x13F3E` | **Reverb Level** (`er6+0x0A`) — *ideal always-live front-panel FX knob!* |
| `0x04C4` | `X:$04C4` | `$000000..$7F0000` | `0x13FC0` | **Reverb Decay** (`er6+0x0C`) |
| `0x04D6` | `X:$04D6` | 24-bit samples | `0x140F4` | **Delay Time** (`er6+0x01`) |
| `0x04DA` | `X:$04DA` | `$000000..$7F0000` (linear `0..127 << 16`) | `0x1414E` | **Delay Level** (`er6+0x00`) — *ideal always-live front-panel FX knob!* |
| `0x04DC` | `X:$04DC` | `$000000..$7F0000` | `0x14192` | **Delay Feedback** (`er6+0x02`) |
| `0x04DD` | `X:$04DD` | `$000000..$7F0000` | `0x141AC` | **Delay Stereo Width** (`er6+0x03`) |
| `0x04E1` | `X:$04E1` | signed Q23 | `0x14E42` | **Input 1 / Synth Pan** |

---

## 3. Per-Voice Synth Parameters (`X:$002E + voice*$64`, 8 Voices)

> [!IMPORTANT]
> H8S `0x13A38` skips updating per-voice DSP addresses for voices whose active flag (`@(0x8, er3)`) is `0`. Once a note is played on the keyboard (activating Voice 0), turning any synth knob immediately updates `X:$002E..X:$0091`.

| Offset (Voice 0) | DSP RAM Address | Value Range (24-bit) | H8S Writer | Stock Function / Physical Synth Knob |
|---|---|---|---|---|
| `0x002E` | `X:$002E` (+`v*$64`) | bitfield | `0x13472/692` | Voice trigger / gate / glide mode flags |
| `0x002F..0x0034` | `X:$002F..$0034` | 24-bit params | `0x1220C` | **Osc 1** wave/table/FM/PW/mod params |
| `0x0035` | `X:$0035` (+`v*$64`) | 24-bit phase inc | `0x12030` | **Osc 1 Pitch** (Octave + Semitone + Detune + Note) |
| `0x0037` | `X:$0037` (+`v*$64`) | signed Q23 | `0x11D5A` | **Osc 1 Pitch Mod** (LFO/Env/Wheel) |
| `0x003C..0x0046` | `X:$003C..$0046` | 24-bit params | `0x124BA` | **Osc 2** block (`X:$0040` = Osc 2 Pitch, `X:$0042` = Pitch Mod) |
| `0x0047..0x0051` | `X:$0047..$0051` | 24-bit params | `0x12738` | **Osc 3** block (`X:$004B` = Osc 3 Pitch, `X:$004D` = Pitch Mod) |
| `0x0052..0x005E` | `X:$0052..$005E` | 24-bit params | `0x129B6` | **Mixer** (Osc 1/2/3 levels, Ring Mod, Noise) |
| `0x005F..0x006A` | `X:$005F..$006A` | 24-bit params | `0x12B26` | **Filter Mod / LFO / Env** (`X:$0064` = Filter Env/Wheel Mod) |
| `0x006B` | `X:$006B` (+`v*$64`) | `$000000..$7E0200` (quadratic `0..127`) | `0x12D06` | **Filter Cutoff Frequency** (`er6+0x38`) |
| `0x006C` | `X:$006C` (+`v*$64`) | signed Q23 | `0x12D42` | **Filter Resonance / Overdrive** (`er6+0x39`) |
| `0x006E..0x007D` | `X:$006E..$007D` | 24-bit params | `0x12D6A..` | **Filter Env / Velocity / ADSR** |
| `0x007E..0x0091` | `X:$007E..$0091` | 24-bit params | `0x12FEE` | **Amp Env / LFO1 / LFO2 / Keytrack / Portamento** |

---

## 4. Reserved System & Audio DMA Y-RAM Addresses (`Y:$0000..Y:$0FFF`)

| Y-RAM Address | Direction | Purpose |
|---|---|---|
| `Y:$002B` | DSP -> H8S | Boot Main-Loop Ready flag (`$000001` = ready; polled by H8S `0x11C00`) |
| `Y:$002C` | Bidirectional | Wavetable upload handshake (`$800000` = DSP ready/ack; `$FFFFFF` = H8S done) |
| `Y:$0043` | DSP internal | Previous Timer 1 (`TCR1`) sample capture |
| `Y:$0044` | DSP -> H8S | Live Timer 1 sample period (`<= $0763` -> 48 kHz, `> $0763` -> 44.1 kHz) |
| `Y:$0045` | H8S -> DSP | Audio routing / monitor switches (`0x14D6C`) |
| `Y:$0046`, `Y:$0047` | H8S -> DSP | Analog Input 1 & 2 preamp hardware gain/pad (`0x14DB8/C2`) |
| `Y:$0054`, `Y:$0055` | ESAI RX0 -> DSP | DMA0 stereo audio input 1 (L/R) |
| `Y:$0056`, `Y:$0057` | ESAI RX1 -> DSP | DMA4 stereo audio input 2 / USB RX (L/R) |
| `Y:$0058`, `Y:$0059` | DSP -> ESAI TX0 | DMA1 stereo audio output 0 (USB TX / Send) |
| `Y:$005A`, `Y:$005B` | DSP -> ESAI TX1 | DMA2 stereo audio output 1 (**Main Analog Outs L/R**) |
| `Y:$005C`, `Y:$005D` | DSP -> ESAI TX2 | DMA3 stereo audio output 2 (**Headphones / Aux Outs L/R**) |
| `Y:$0062..$0068` | DSP internal | Smoothed copies of `X:$0021..$0027` (`Y:$62`=Main Vol, `Y:$63`=Phones Vol) |
| `Y:$0600..$09FF` | H8S -> DSP | Boot-uploaded exp/reciprocal tables (1,024 words from `0x149FC`) |
| `Y:$0C00..$0FFF` | H8S -> DSP | Boot-uploaded wavetable staging buffer (`Y:$0FFF != 0` ends initial wait) |
