# Novation X-Station H8S/2320 <-> DSP56367 HI08 Host Protocol

Verified simultaneously from both sides:
- **H8S/2320 ROM (`build/stock_rom.bin`):** HI08 memory-mapped at `0x00600000` (`0x14982..0x14C6C`, `0x11A50..0x11C48`)
- **DSP56367 Firmware (`build/stock_dsp.bin`):** Polled HI08 handler at `P:$081F..P:$083A` (invoked once per audio sample from `P:$003E` ESAI ISR)

---

## 1. Electrical & Register Mapping

The H8S/2320 accesses the DSP56367 HI08 registers at base `0x00600000` (word-spaced even addresses):

| H8S Address | HI08 Host Reg | DSP-Side Reg | Used Bits |
|---|---|---|---|
| `0x600000` | `ICR` | `HSR` (`X:$FFFFC3`) | Bit 3 (`0x08`) -> `HF0` (1 = Address/Command word, 0 = Data word) |
| `0x600004` | `ISR` | `HCR`/`HSR` | Bit 0 (`RXDF`), Bit 1 (`TXDE`), Bit 2 (`TRDY`), Bit 4 (`HF3` from DSP `HCR` bit 4) |
| `0x60000A` | `TXH` / `RXH` | `HRX`/`HTX` [23:16] | MSB byte of 24-bit word |
| `0x60000C` | `TXM` / `RXM` | `HRX`/`HTX` [15:8] | Middle byte of 24-bit word |
| `0x60000E` | `TXL` / `RXL` | `HRX`/`HTX` [7:0] | LSB byte of 24-bit word |

> [!NOTE]
> The stock firmware does **not** use HI08 interrupts (`P:$0020+`). Instead, `P:$081F` is polled every stereo audio sample (44.1 / 48 kHz) inside the `P:$003E` ESAI Transmit Last Slot ISR.

---

## 2. Wire Protocol (Direct X/Y RAM Memory-Mapped Bridge)

The H8S uses HI08 as a direct 24-bit read/write bridge into DSP56367 X and Y internal RAM:

### 2.1 Host-to-DSP (`HRX` / `X:$FFFFC6`)
When `HSR.HRDF` (bit 0) is set, DSP reads 24-bit word `W` from `X:$FFFFC6`:

1. **`HF0 == 1` (`HSR` bit 3 set) — Command / Address Word:**
   - **Bit 23 == 0 (Set Write Pointer):**
     - `X:$0001 = W` (saves space select in bit 15: `0` = X-RAM, `1` = Y-RAM)
     - `X:$0000 = W & $007FFF` (15-bit RAM address)
     - H8S routine: `0x14AA0` (`hi08_set_addr`)
   - **Bit 23 == 1 (Read Y-RAM Word -> Reply via `HTX`):**
     - `addr = W & $007FFF`
     - Reads `Y:(addr)` and writes it immediately to `HTX` (`X:$FFFFC7`)
     - H8S routine: `0x14BD2` (`hi08_read_y_word_at_r4`)

2. **`HF0 == 0` (`HSR` bit 3 clear) — Auto-Incrementing Data Write:**
   - Loads `r4 = X:$0000`.
   - If `X:$0001` bit 15 == 1: writes `W` to `Y:(r4)+`.
   - Else (`X:$0001` bit 15 == 0): writes `W` to `X:(r4)+`.
   - Stores updated `X:$0000 = r4`.
   - H8S routines: `0x14B36` (`hi08_write_word_at_r4`), `0x14B92` (`hi08_write_word_seq`).

### 2.2 Ownership of MIDI / Voice Allocation
- **H8S/2320 owns:** MIDI/USB parsing, keyboard scanning, front-panel knobs/buttons/LEDs/LCD, patch storage, 8-voice polyphonic voice allocation (`0x14580`), pitch/envelope/filter math, and FX parameter scaling.
- **DSP56367 owns:** Real-time audio synthesis/DSP, reading pre-computed 24-bit fixed-point parameters directly from its X/Y RAM, hardware CODEC/ESAI/DAX I/O, and hardware peak-meter LEDs.

---

## 3. Exact Boot Handshake Sequence (`0x14982` -> `0x11AAC`)

Every single step below is **blocking** on the H8S side — omitting any step causes the H8S to spin forever or reset:

| Step | Direction | Mechanism | H8S Address | Requirement |
|---|---|---|---|---|
| 1 | H8S -> DSP | HI08 Bootstrap | `0x14988` | Sends Stage 1 (8 words from `0x0DFEE`), delays ~10 ms |
| 2 | H8S -> DSP | HI08 Bootstrap | `0x149AA` | Sends Stage 2 (`count` words from `0x0E00C`) |
| 3 | DSP -> H8S | `HCR.HF3` (`X:$FFFFC2` bit 4) | `0x149D8` | DSP sets `HF3=1` at `P:$0000`, runs HW init, enables ESAI ISR, clears `HF3=0`. H8S waits until `ISR & 0x10 == 0`. |
| 4 | H8S -> DSP | Write `Y:$0600..$09FF` | `0x149FC` | H8S writes 1,024 words (exp + reciprocal LUTs). DSP must drain `HRX` continuously. |
| 5 | H8S -> DSP | Write `Y:$0C00..$0FFF` | `0x11B14` | H8S writes 1,024 words (harmonic table; last write sets `Y:$0FFF != 0`). |
| 6 | DSP -> H8S | Read `Y:$002C` via `HTX` | `0x11C0E` | **Blocking poll:** H8S reads `Y:$002C` until MSB byte `[23:16] == $80` (DSP writes `$800000`). |
| 7 | Both | 9x Wavetable Blocks (`Y:$002C`) | `0x11B58` | For each block: H8S writes data to `Y:$0C00+`, writes command (`MSB != $80`) to `Y:$002C`, then **blocks** at `0x11C0E` waiting for DSP to write `$800000` back to `Y:$002C`. |
| 8 | Both | End Wavetable Load (`Y:$002C`/`Y:$002B`) | `0x11BF2` | H8S writes `$FFFFFF` to `Y:$002C`, then **blocks** reading `Y:$002B` until LSB byte `[7:0] != 0` (DSP writes `$000001`). |
| 9 | DSP -> H8S | Read `Y:$0044` via `HTX` | `0x11A50` | H8S reads Timer 1 sample-period count `Y:$0044` (compares low 16 bits against `$0763`: `<= $0763` -> 48 kHz, `> $0763` -> 44.1 kHz). |

---

## 4. DSP-to-Host Callback & Hardware Output Categorization

Exhaustive scan of `stock_rom.bin` confirms there are only **4** call sites to `hi08_read_y_word_at_r4` (`0x14BD2`) in the entire H8S OS!

### Bucket A — Mandatory (System Stability)
Omitting these will hang H8S boot, break HI08 transfers, or misconfigure sample-rate/DAC routing:

| Callback / Signal | Register / RAM | H8S Reader / Caller | Required Clean-Room Behavior |
|---|---|---|---|
| **Boot Busy/Ready Flag** | `HCR.HF3` (`X:$FFFFC2` bit 4) | `0x149D8` (`ISR & 0x10`) | Set `HF3=1` at `P:$0000`; clear `HF3=0` after HW init + ESAI ISR enabled. |
| **HI08 Read/Write Bridge** | `HRX` (`$FFFFC6`), `HTX` (`$FFFFC7`), `HSR` (`$FFFFC3`) | All `0x14AA0..0x14C6C` | Poll `HRDF` every sample in ESAI ISR; honor `HF0=1` (addr set / `bit23=1` Y-RAM read -> `HTX`) and `HF0=0` (auto-inc X/Y write). |
| **Wavetable Upload Ack** | `Y:$002C` (read via `0x802C`) | `0x11C0E` (boot loop) | Wait for `Y:$0FFF != 0`, write `$800000` to `Y:$002C`, ack every non-`$800000` write back to `$800000` until `$FFFFFF` arrives. |
| **DSP Main-Loop Ready** | `Y:$002B` (read via `0x802B`) | `0x11C00` (boot end) | After `$FFFFFF` received in `Y:$002C`, write `$000001` to `Y:$002B`. |
| **Sample-Rate Period** | `Y:$0044` (read via `0x8044`) | `0x11A50` (boot & runtime) | Compute `TCR1_now - TCR1_prev` (`X:$FFFF88`) every ESAI sample and store in `Y:$0044` (`~$0714` at 48 kHz, `~$07B4` at 44.1 kHz). |
| **Voice State Readback** | `Y:$007E`, `Y:$0085`, `Y:$0087` (+ `v*$15`) | `0x11CAE` (`0x143DE/400/80A`) | Handled automatically by the generic `Y:(r4)` read bridge in `P:$081F` (returning 0 when unused is safe). |

### Bucket B — Repurposable (UI Feedback & Auxiliary Hardware)
The H8S does **not** depend on these for stability; custom DSP firmware can freely repurpose them:

| Hardware Output | Register / Address | Stock Function | Repurposing Idea |
|---|---|---|---|
| **Input 1/2 Signal & Clip LEDs** | `PRRC` (`X:$FFFFBE`) bits `0, 1, 2, 5` (open-drain, `PDRC=0`) | PWM peak/clip meters driven by `P:$0DF8..$0E4A` | Custom LFO blink, voice activity, CPU meter, or tuner LEDs |
| **Debug / CPU Load Pin** | `PDRC` (`X:$FFFFBD`) bit `8` | Set high on ISR entry (`P:$03A6`), low on exit (`P:$03EA`) | Scope-probe ISR cycle budget |
| **Preamp Relay/PGA Latch** | `X:$020000` + `HDR` (`X:$FFFFC9`) bits 14–15 | Mirrors `Y:$0046` / `Y:$0047` input gain switches (`P:$04D8`) | Preserve if using analog inputs; otherwise idle at `0` |
| **DAX S/PDIF Channel Status** | `X:$FFFFD0..$FFFFD7` | Mirrors stereo out + 44.1/48 kHz status bit | Optional S/PDIF audio output (easy to feed with main stereo out) |

### Hardware Debugging Tip: 4-LED Real-Time Logic Analyzer (`M_PRRC`)
Because the DSP56367 has no JTAG/UART console exposed on stock hardware, the 4 front-panel Audio Input/Clip LEDs on **Port C** provide an instant, zero-overhead **4-bit real-time hardware logic analyzer** (proven during Stage 1 bring-up to isolate the reversed mixer offset order in 2 flashes!):
- Initialize `M_PDRC = $000000` and `M_PRRC = $000FD8` (keeps ESAI + bit 8 debug pin as outputs, starts all 4 open-drain LEDs **OFF**).
- Toggle individual LEDs from `audio_isr` via single-word `bset`/`bclr` on `x:<<M_PRRC` (`1` = LED **ON**, `0` = LED **OFF**):
  - **Bit 0 (`#$00`):** Front-panel **Input 1 Signal** LED
  - **Bit 1 (`#$01`):** Front-panel **Input 1 Clip** LED
  - **Bit 2 (`#$02`):** Front-panel **Input 2 Signal** LED
  - **Bit 5 (`#$05`):** Front-panel **Input 2 Clip** LED
- Use these 4 bits in Stages 2–4 to verify threshold crossings, filter stability/clipping, SRAM read/write activity, or worst-case ISR flags live on real hardware without touching H8S code.
