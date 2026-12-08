# Novation X-Station DSP56367 Hardware Initialization Map

Extracted verbatim via Ghidra Headless (`DSP56300:LE:24:default`) from stock `XS3003 OS.syx`:
- **Stage 1 Bootstrap Stub:** ROM `0x0DFEE..0x0E00C` (HI08 header `count=8, start=P:$0000`) -> `build/stock_dsp_stage1.bin`
- **Stage 2 Main Firmware:** ROM `0x0E00C..0x10AF6` (HI08 header `count=0x0E4C (3660), start=P:$0000`) -> `build/stock_dsp.bin`

---

## 1. Stage 1 Bootstrap Stub (ROM `0x0DFEE`, Untouched)

The H8S sends this 8-word stub first (`0x14988`) to reconfigure DSP56367 `OMR` internal memory switch (`MS` + memory mode bits) and jump back to the on-chip bootstrap ROM (`P:$FF0000`) to receive Stage 2 over HI08:

| P-Addr | Word | Disassembly | Function |
|---|---|---|---|
| `P:$0000` | `0444BA` | `movec omr,x0` | Read Operating Mode Register |
| `P:$0001` | `0AC46E` | `bset #$0e,x0` | Set OMR bit 14 |
| `P:$0002` | `0AC467` | `bset #$07,x0` | Set `MS` (Memory Switch) |
| `P:$0003` | `0AC476` | `bset #$16,x0` | Set OMR bit 22 |
| `P:$0004` | `0AC455` | `bclr #$15,x0` | Clear OMR bit 21 |
| `P:$0005` | `04C4BA` | `movec x0,omr` | Commit OMR |
| `P:$0006` | `0AF080 FF0000` | `jmp >$ff0000` | Re-enter on-chip HI08 bootstrap ROM |

---

## 2. Interrupt Vector Table (`P:$0000..P:$00FF`)

Only **two** vectors are populated in stock firmware; all others are zero/NOP:

| Vector | Word(s) | Disassembly | Meaning |
|---|---|---|---|
| `P:$0000` | `0A8224` | `bset #$04,x:<<$ffffc2` | **Reset:** Set `HCR.HF3` = 1 (signals "DSP busy / booting" to H8S) |
| `P:$0001` | `0C0100` | `jmp $0100` | Jump to hardware init at `P:$0100` |
| `P:$003E` | `0BF080 0003A6` | `jsr >$0003a6` | **ESAI Transmit Last Slot Interrupt (`TLIE`)** — fires once per stereo frame |

---

## 3. Verbatim Boot Peripheral Register Sequence (`P:$0100..P:$01A5`)

### 3.1 Core PLL & External SRAM Bus (`P:$0100..P:$010A`)
| P-Addr | Register | Address | Value Written | Purpose |
|---|---|---|---|---|
| `P:$0100` | `PCTL` | `X:$FFFFFD` | `$0D001C` | PLL Control: `MF=$01C` (x29 -> ~174 MHz core), `PEN=1`, `XTLD=1`, `XTLR=1` |
| `P:$0102` | `BCR` | `X:$FFFFFB` | `$000082` | Bus Control Register (external SRAM wait states) |
| `P:$0104` | `AAR0` | `X:$FFFFF9` | `$040631` | Address Attribute Register 0: External SRAM bank (`X:$040000+` wavetables/delay lines) |
| `P:$0106` | `AAR1` | `X:$FFFFF8` | `$020731` | Address Attribute Register 1: Hardware latch at `X:$020000` (analog preamp PGA/relay latch) |
| `P:$0108` | `SP`, `SC` | core regs | `$00`, `$00` | Reset hardware stack pointer & stack counter (`movec #$0,sp; movec #$0,sc; nop`) |

*(Note: `P:$010B` calls `jsr $01A6` to set `M0..M7 = $FFFF` linear addressing and zero internal X/Y RAM `$0000..$1BFF` + X RAM `$1C00..$33FF`, then zeros 4 words at external SRAM `X:$040000..$040003`.)*

### 3.2 HI08 Host Interface & GPIO (`P:$0118..P:$011D`)
| P-Addr | Register | Address | Operation / Value | Purpose |
|---|---|---|---|---|
| `P:$0118` | `HPCR` | `X:$FFFFC4` | `bclr #$04` | Clear `HREN` / Host Request Enable |
| `P:$0119` | `HPCR` | `X:$FFFFC4` | `bset #$00` | Set `HEN = 1` (Host Enable) |
| `P:$011A` | `HDDR` | `X:$FFFFC8` | `$00C000` | HI08 GPIO direction: bits 14–15 as outputs (input preamp control lines) |
| `P:$011C` | `HDR` | `X:$FFFFC9` | `$000000` | HI08 GPIO data = 0 |

### 3.3 Audio & HI08 DMA Channels 0–5 (`P:$011E..P:$0152`)

Audio I/O runs via hardware DMA channels 0–4 transferring 2 words (Left + Right stereo frame) per frame between ESAI data registers and `Y:$0054..Y:$005D`:

| DMA Ch | Regs (`DCR/DCO/DSR/DDR`) | `DCR` | `DCO` | `DSR` (Src) | `DDR` (Dst) | Enabled at Boot | Function |
|---|---|---|---|---|---|---|---|
| **DMA0** | `FFFFEC..EF` | `$285AC4` | `$000002` | `$FFFFA8` (`RX0`) | `$000054` (`Y:$54..$55`) | Yes (`bset #$17`) | ESAI RX0 -> Stereo Input 1 L/R |
| **DMA4** | `FFFFDC..DF` | `$285AC4` | `$000002` | `$FFFFA9` (`RX1`) | `$000056` (`Y:$56..$57`) | Yes (`bset #$17`) | ESAI RX1 -> Stereo Input 2 / USB RX L/R |
| **DMA1** | `FFFFE8..EB` | `$286251` | `$000002` | `$000058` (`Y:$58..$59`) | `$FFFFA0` (`TX0`) | Yes (`bset #$17`) | Stereo Out 0 (USB/Send) -> ESAI TX0 |
| **DMA2** | `FFFFE4..E7` | `$286251` | `$000002` | `$00005A` (`Y:$5A..$5B`) | `$FFFFA1` (`TX1`) | Yes (`bset #$17`) | Stereo Out 1 (Main Analog) -> ESAI TX1 |
| **DMA3** | `FFFFE0..E3` | `$286251` | `$000002` | `$00005C` (`Y:$5C..$5D`) | `$FFFFA2` (`TX2`) | Yes (`bset #$17`) | Stereo Out 2 (Headphones/Aux) -> ESAI TX2 |
| **DMA5** | `FFFFD8..DB` | `$2882C4` | `$0003E8` | `$FFFFC6` (`HRX`) | `$000000` | No | Configured, not enabled (`DE=0`) |

> [!IMPORTANT]
> Inside the `P:$003E` ESAI ISR (`P:$0843..P:$084B`), the firmware reloads the 5 DMA RAM pointers every stereo frame (`DDR0=$54`, `DDR4=$56`, `DSR1=$58`, `DSR2=$5A`, `DSR3=$5C`).

### 3.4 ESAI & Port C Configuration (`P:$0153..P:$016A`)
| P-Addr | Register | Address | Value Written | Purpose |
|---|---|---|---|---|
| `P:$0153` | `TCCR` | `X:$FFFFB6` | `$0CC306` | ESAI Transmit Clock Control |
| `P:$0155` | `TCR` | `X:$FFFFB5` | `$817D00` | ESAI TX Control (`TLIE=1`, TX0–2 disabled during init) |
| `P:$0157` | `RCCR` | `X:$FFFFB8` | `$0CC306` | ESAI Receive Clock Control |
| `P:$0159` | `RCR` | `X:$FFFFB7` | `$017D00` | ESAI RX Control (RX0–1 disabled during init) |
| `P:$015B` | `SAICR` | `X:$FFFFB4` | `$000040` | ESAI Common Control (`SYN=1` synchronous RX/TX) |
| `P:$015D` | `PCRC` | `X:$FFFFBF` | `$000ED8` | Port C Control: bits 3,4,6,7,9,10,11 = ESAI; bits 0,1,2,5,8 = GPIO |
| `P:$015F` | `PRRC` | `X:$FFFFBE` | `$000FFF` | Port C Direction: bits 0–11 configured as outputs |
| `P:$0161` | `TX0` | `X:$FFFFA0` | `$000000` | Preload TX0 = 0 |
| `P:$0163` | `TX1` | `X:$FFFFA1` | `$000000` | Preload TX1 = 0 |
| `P:$0165` | `TX2` | `X:$FFFFA2` | `$000000` | Preload TX2 = 0 |
| `P:$0167` | `TCR` | `X:$FFFFB5` | `$817D07` | Enable ESAI Transmitters `TE0`, `TE1`, `TE2` + `TLIE` (fires `P:$003E`) |
| `P:$0169` | `RCR` | `X:$FFFFB7` | `$017D03` | Enable ESAI Receivers `RE0`, `RE1` |

### 3.5 External CODEC Bit-Banged SPI Init & Timers (`P:$016B..P:$01A5`)
> [!CAUTION]
> **Critical for audio output:** The DSP bit-bangs three 16-bit control words over Port E (`Y:$FFFF9D..$FFFF9F`) to initialize/unmute the external AKM audio CODEC! Omitting this leaves the DAC muted.

| P-Addr | Register | Address | Value Written | Purpose |
|---|---|---|---|---|
| `P:$016B` | `PCRE` | `Y:$FFFF9F` | `$000000` | Port E Control: all GPIO |
| `P:$016D` | `PRRE` | `Y:$FFFF9E` | `$0000DB` | Port E Direction: bits 0,1,3,4,6,7 outputs (bit0=CS, bit6=SCLK, bit7=SDATA) |
| `P:$016F` | `TCSR0` | `X:$FFFF8F` | `$002800` | Timer 0 Control/Status |
| `P:$0173` | `PDRC` | `X:$FFFFBD` | `$000000` | Port C GPIO Data = 0 (open-drain LEDs + debug pin bit 8 low) |
| `P:$0175` | `PDRE` | `Y:$FFFF9D` | `$000043` | Codec SPI idle (`CS=1`, `SCLK=1`) + delay (`bsr $018D`, 100 NOPs) |
| `P:$0179` | SPI Word 1 | via `bsr $0191` | `$A260` | CODEC Reg 2 = `$60` (16-bit MSB-first SPI write via `PDRE`) |
| `P:$017D` | SPI Word 2 | via `bsr $0191` | `$A30D` | CODEC Reg 3 = `$0D` |
| `P:$0181` | SPI Word 3 | via `bsr $0191` | `$A103` | CODEC Reg 1 = `$03` (power-up / unmute) |
| `P:$0185` | `TCSR1` | `X:$FFFF8B` | `$000001` | Enable Timer 1 free-running counter (`TCR1` at `X:$FFFF88`) for 44.1/48 kHz measurement |
| `P:$0187` | `IPRP` | `X:$FFFFFE` | `$000001` | Enable ESAI interrupt at IPL 0 (`ESL[1:0] = 01`) |
| `P:$0189` | `MR` | core reg | `andi #$7C,mr` | Unmask interrupts (`I1:I0 = 00`) — `P:$003E` ISR begins firing |
| `P:$018A` | `HCR` | `X:$FFFFC2` | `bclr #$04` | Clear `HF3 = 0` — signals **Boot Ready** to H8S (`0x149D8`) |

### 3.6 DAX (S/PDIF Transmitter) Lazy Init (`P:$08F6..P:$0902`, inside ISR)
Executed on first audio sample when `PCRD & 3 != 3`:
- `X:$FFFFD0` (`XCTR`) = `$000008`
- `X:$FFFFD6` (`PRRD`) = `$000003`
- `X:$FFFFD7` (`PCRD`) = `$000003`
- Per-sample writes: `X:$FFFFD2` (`XDAT0`, Left), `X:$FFFFD3` (`XDAT1`, Right), `X:$FFFFD1` (`XCS`, channel status: `$9000` on frame `$18` if 48 kHz, else `$0000`).
