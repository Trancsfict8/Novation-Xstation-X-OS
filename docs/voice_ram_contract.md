# Novation X-Station H8S/2320 <-> DSP56367 Per-Voice RAM Contract

Verified word-for-word against stock H8S parameter writers (`0x11CD4..0x13A80`, `0x143DE..0x1480A`) and stock DSP56367 voice control (`P:$0950..P:$0B49`).

The H8S manages **8 polyphonic voices** (`v = 0..7`):
- **X-RAM Voice Params (Host -> DSP):** Base `X:$002E + v * $64` (100 words per voice; `X:$002E..$034D`).
- **Y-RAM Voice State & Readback (DSP <-> Host):** Base `Y:$0077 + v * $15` (21 words per voice; `Y:$0077..$011E`).

---

## 1. Per-Voice X-RAM Parameter Layout (`X:$002E + v * $64`)

| Offset | Voice 0 Addr | Stock Function / H8S Parameter | Format / Notes |
|---:|---|---|---|
| `+$00` | `X:$002E` | **Trigger / Gate / Mode Flags** | Bit 7 (`$80`): `NOTE_TRIG` (DSP clears after latching into `Y:(r4+$07)`); Bit 6 (`$40`): load portamento start note `+$63`; Bit 4: Mod Env gate; Bit 3: Amp Env gate; Bits 2..0: Env3/Env2/Env1 attack flags; Bits 15..8: osc phase reset; Bits 23..16: LFO sync/retrig flags |
| `+$01` | `X:$002F` | Mod Controller Base Ptr | `$000066` (points to smoothed `Y:$66..$68` Mod Wheel / AT / Breath) |
| `+$02` | `X:$0030` | **Hard Sync Mode (Osc 1/2 Sync)** | `$000006` = Sync OFF (stock dummy slot), `$000003` = Sync ON (verified H8S `0x12228` & DSP `P:$0C0E..$0C20`) |
| `+$03` | `X:$0031` | **Osc 1 Waveform Index** | `$000400 + wave_idx * 9` (`wave_idx` = `0..16`) |
| `+$04` | `X:$0032` | **Osc 1 PW / Shape** | Signed Q23 (`-$800000..+$7FFFFF`) |
| `+$05` | `X:$0033` | Osc 1 PW Mod (Mod Env) | Signed Q23 (`patch[0x0E]` -> `VY_ENV2_LVL`) |
| `+$06` | `X:$0034` | Osc 1 PW Mod (LFO 2) | Signed Q23 (`patch[0x0D]` -> `VY_LFO2_OUT`) |
| `+$07` | `X:$0035` | **Osc 1 Base Pitch** | 16-octave Q23 (`$080000` = 1 octave; H8S pre-compensates 44.1 vs 48 kHz!) |
| `+$08` | `X:$0036` | Osc 1 Pitch Mod (Mod Env) | Signed Q23 |
| `+$09` | `X:$0037` | Osc 1 Pitch Mod (LFO 1) | Signed Q23 |
| `+$0A` | `X:$0038` | Osc 1 Pitch Mod (Mod Wheel) | Signed Q23 |
| `+$0B` | `X:$0039` | Osc 1 Pitch Mod (Aftertouch) | Signed Q23 |
| `+$0C` | `X:$003A` | Osc 1 Pitch Mod (Breath) | Signed Q23 |
| `+$0D` | `X:$003B` | Osc 1 Linear Pitch Offset | Signed Q23 |
| `+$0E..+$18` | `X:$003C..$0046` | **Osc 2 Block (11 words)** | Identical layout to Osc 1 (`+$0E` = Wave, `+$0F` = PW, `+$12` = Base Pitch) |
| `+$19..+$23` | `X:$0047..$0051` | **Osc 3 Block (11 words)** | Identical layout to Osc 1 (`+$19` = Wave, `+$1A` = PW, `+$1D` = Base Pitch) |
| `+$24` | `X:$0052` | **Mixer: Ext / Audio In Level** | Unsigned Q23 (`$000000..$1FC000`, max `0.25`); `+$25` = Mod depth (`patch[0x2a]`) |
| `+$26` | `X:$0054` | **Mixer: Osc 3 Level** | Unsigned Q23 (`$000000..$1FC000`, max `0.25`); `+$27` = Mod depth (`patch[0x27]`) |
| `+$28` | `X:$0056` | **Mixer: Osc 2 Level** | Unsigned Q23 (`$000000..$1FC000`, max `0.25`); `+$29` = Mod depth (`patch[0x26]`) |
| `+$2A` | `X:$0058` | **Mixer: Osc 1 Level** | Unsigned Q23 (`$000000..$1FC000`, max `0.25`); `+$2B`, `+$2C` = Mod depths (`patch[0x25]`) |
| `+$2D` | `X:$005B` | **Mixer: Noise Level** | Unsigned Q23 (`$000000..$1FC000`, max `0.25`); `+$2E` = Mod depth (`patch[0x28]`, verified `P:$0C4A..$0C4C`) |
| `+$2F` | `X:$005D` | **Mixer: Ring Mod (1×2) / X-Mod** | Unsigned Q23 (`$000000..$1FC000`, max `0.25`); `+$30` = Mod depth (`patch[0x29]`, verified `P:$0C4C..$0C4D`) |
| `+$31` | `X:$005F` | **Filter Overdrive** | Unsigned Q23 (`$000000..$7FFFFF`) |
| `+$32` | `X:$0060` | **Filter Slope / Mode** | Mode selector (`12 dB` vs `24 dB`) |
| `+$33` | `X:$0061` | **Filter Resonance (Q)** | Unsigned Q23 |
| `+$34` | `X:$0062` | **Filter Cutoff Base** | Log cutoff (`$080000` = 1 octave) |
| `+$35..+$3A` | `X:$0063..$0068` | Filter Cutoff Mods | Mod Env, LFO 2, Mod Wheel, Aftertouch, Breath, Keytrack |
| `+$3B..+$3C` | `X:$0069..$006A` | **Filter Type (LP / BP / HP)** | Routing offsets for LP/BP/HP tap selection |
| `+$3D..+$3F` | `X:$006B..$006D` | **FM Level (Osc 2 -> 3)** | `+$3D` = FM Base, `+$3E` = Mod Env depth, `+$3F` = LFO depth |
| `+$40..+$42` | `X:$006E..$0070` | **Env 3 (Aux/Pitch)** | `+$40` = Velocity/Peak, `+$41` = Attack, `+$42` = Decay |
| `+$43` | `X:$0071` | **Amp Env (Env 1) Target Peak** | Velocity-scaled peak (`$000000..$7FFFFF`) |
| `+$44` | `X:$0072` | **Amp Env Attack Rate** | Additive step per control tick (`env += peak * rate`) |
| `+$45` | `X:$0073` | **Amp Env Decay Rate** | Exp decay coeff per control tick (`env -= (env - sus) * rate`) |
| `+$46` | `X:$0074` | **Amp Env Release Rate** | Exp release coeff per control tick (`env -= env * rate`) |
| `+$47` | `X:$0075` | **Amp Env Sustain Level** | Fractional of peak (`$000000..$7FFFFF`) |
| `+$48` | `X:$0076` | **Voice Output Level / Scale** | Voice gain multiplier |
| `+$49..+$4A` | `X:$0077..$0078` | Voice Output Tap / Bus Index | `0` = Synth bus |
| `+$4B..+$4F` | `X:$0079..$007D` | **Mod Env (Env 2) ADSR** | `+$4B` = Peak, `+$4C` = Attack, `+$4D` = Decay, `+$4E` = Release, `+$4F` = Sustain |
| `+$50..+$57` | `X:$007E..$0085` | **LFO 1 Block (8 words)** | `+$50` = Wave ptr, `+$51` = Free rate, `+$52` = Delay/fade, `+$53` = Sync rate, `+$54..+$57` = Mode/Depth |
| `+$58..+$5F` | `X:$0086..$008D` | **LFO 2 Block (8 words)** | Identical 8-word layout to LFO 1 |
| `+$60` | `X:$008E` | **Portamento Target Note** | `(midi_note - 60) << 16` (signed 8.16 semitones relative to C4!) |
| `+$61` | `X:$008F` | **Portamento Linear Step** | Linear glide step per tick |
| `+$62` | `X:$0090` | **Portamento Exp Rate** | Exponential glide coeff per tick |
| `+$63` | `X:$0091` | **Portamento Start Note** | Latched into `Y:(r4+$0E)` when `X:$002E` bit 6 is set |

---

## 2. Per-Voice Y-RAM State & H8S Readback Contract (`Y:$0077 + v * $15`)

> [!IMPORTANT]
> The stock H8S directly reads/writes **3 addresses** inside each voice's 21-word Y-RAM block. Keeping these exact offsets guarantees 100% compatibility with H8S Note-Off, Portamento, and Polyphonic Voice Stealing:

| Offset | Voice 0 Addr | Direction | Meaning |
|---:|---|---|---|
| `+$07` | `Y:$007E` | **H8S Write & Read** | **Gate & Env Phase Flags:** DSP copies `X:(r0)` here on `NOTE_TRIG`; H8S writes **`$000000`** here on **Note Off** (`0x133C0`)! H8S also reads it at `0x143DE`. |
| `+$0E` | `Y:$0085` | **H8S Read** | **Current Portamento Pitch** `(note - 60) << 16` — read by H8S (`0x1480A`) on new legato notes to compute glide distance. |
| `+$0F` | `Y:$0086` | DSP Internal | Env 3 current level |
| `+$10` | `Y:$0087` | **H8S Read** | **Amp Env (Env 1) Current Level** (`$000000..$7FFFFF`) — read by H8S (`0x14400`) to pick the quietest voice during voice stealing! |
| `+$11` | `Y:$0088` | DSP Internal | Mod Env (Env 2) current level |
| `+$12` | `Y:$0089` | DSP Internal | LFO 1 current output (signed Q23) |
| `+$13` | `Y:$008A` | DSP Internal | LFO 2 current output (signed Q23) |
| `+$14` | `Y:$008B` | DSP Internal | Current Portamento pitch delta (`Y:$0085 * 2/3` -> `$080000` per octave!) |

---

## 3. Exact Pitch-to-Phase-Increment Formula (Concert Pitch A4 = 440.00 Hz)

Verified directly against H8S `0x0DDD6` (44.1 kHz) / `0x0DDE8` (48.0 kHz) and stock DSP `P:$09EA..P:$09F6`:
1. Compute `pitch = X_OSC_BASE_PITCH + Y_PORTA_DELTA + (pitch_mods)`, clamped `>= 0` (`$080000` = 1 octave).
   - Because H8S writes sample-rate-compensated base pitch (`0x733C * 2/3` at 44.1 kHz, `0x71C4 * 2/3` at 48.0 kHz), no separate sample-rate branch is needed!
2. Extract 9-bit fractional index `n2 = (pitch >> 10) & $01FF` into the H8S-uploaded 512-entry `2^x` LUT at **`Y:$0600..$07FF`**.
3. Extract integer octave `oct = pitch >> 19` (`0..15`).
4. Load `lut = Y:($0600 + n2)` into `b0` (`b = 00 : 000000 : lut`), and shift left by `(oct + 9)` bits (`asl a1, b, a`) -> `a1` is the exact **24-bit unsigned phase increment per sample** (`$0258AF` at 48 kHz / `$028D48` at 44.1 kHz for A4 = 440.0 Hz)!
5. Optional linear interpolation using the 10-bit sub-index `(pitch & $3FF)` and `ln(2)/512` (`$002C64`) yields `< 0.1 cent` pitch accuracy across the entire 128-note MIDI range.
