# Novation X-Station H8S/2320 Verified Bootloader Address Ranges

Verified directly from Hitachi H8S/2320 disassembly of `build/stock_rom.bin` (`XS3003 OS.syx`, `95,872` bytes = `0x17680`).

> [!CAUTION]
> **Permanent Build Invariant:** Modifying any protected byte in the ranges below can brick the X-Station bootloader or prevent OS boot (`NEED MIDI O/S` / hang). Every protected range is enforced byte-for-byte by `verify_bootloader_protection()` in [`scripts/build_and_pack.py`](../scripts/build_and_pack.py) both **before** and **after** `.syx` repacking.

---

## 1. Hardware External Flash vs. Runtime SRAM Map

On the X-Station H8S/2320 board, external Flash is wired at `0x00800000` (mapped to `0x000000` on cold reset) and External SRAM is wired at `0x00A00000`:

| Physical Address Range | Size | Role | Disassembly Proof (`stock_rom.bin`) |
|---|---:|---|---|
| Flash `0x800000..0x803FFF` | `16 KB` (`0x4000`) | **Hardware-Resident Bootloader Sector** (never erased/written by OS updates) | `0x002F2..0x0030C` copies `0x4000` bytes `0x800000 -> 0xA00000` in update mode; `0x0103C..0x0105E` hard-blocks flash writes to `< 0x804000` (`sub.l #0x800000,er0; cmp.l #0x4000,er0; bcc 0x1062`) |
| Flash `0x804000..0x81B67F` | `95,872 B` (`0x17680`) | **OS Image Flash Region** (destination of `.syx` `RCVE` / USB OS Update) | `0x003E0..0x003EC`: `mov.l #0xA04000,er5; mov.l #0x804000,er6; bsr 0x00000BD0` |
| Flash `0x81B680..0x81B683` | `4 B` | **Stored 32-bit Grand Checksum** (sum of all big-endian 16-bit words) | `0x0036E..0x00390` checks computed sum `er3` vs `@0x81B680` (`er2`); mismatch prints `NEED MIDI O/S` and halts |
| SRAM `0xA00000..0xA1767F` → remapped `0x000000..0x01767F` | `95,872 B` (`0x17680`) | **Live Runtime OS Image** (copied from Flash `0x804000` on every normal boot) | `0x0035E..0x0036C` copies Flash `0x804000+` into SRAM `0xA00000+`; `0x003A6..0x003D1` copies bus-remap stub to internal RAM `0xFFEC00` (`0xFFFF6F=0`, `0xFFFED1=0xDE`), remaps SRAM to `0x000000`, and jumps to `0x00000180` → `0x00000310` → **`0x00001BFA`** |

---

## 2. Detailed Byte Map of `0x00000..0x03FFF` in `build/stock_rom.bin`

Because the `.syx` OS image is copied to `0xA00000` and remapped to `0x000000` on boot, its lower `16 KB` (`0x00000..0x03FFF`) carries the live exception vector table, bootloader magic header, SysEx/USB `RCVE` flasher, core ISRs, and bootloader-called hardware init routines:

| ROM Offset Range | Size (Bytes) | Status | Contents & Verification Notes |
|---|---:|---|---|
| **`0x00000..0x0017F`** | `384` | **LOCKED (byte-exact)** | **H8S/2320 Exception Vector Table** (`vec[0]` Reset = `0x00000292`; default = `0x00000170` `rte`; active ISRs: `vec[19]` `0x04C`=`0x0014AE` USB, `vec[28]` `0x070`=`0x00210C`, `vec[32]` `0x080`=`0x00112E` Tick, `vec[80..82]` `0x140..0x148`=`0x000E44`/`0x000E58`/`0x000F2A` SCI0 MIDI, `vec[86]` `0x158`=`0x000FE0` SCI1 MIDI) |
| **`0x00180..0x00183`** | `4` | **LOCKED (byte-exact)** | Post-SRAM-remap entry trampoline: `5A 00 03 10` (`jmp @0x00000310`) |
| **`0x00184..0x00187`** | `4` | **LOCKED (byte-exact)** | ROM image byte size: `0x00017680` (`95,872` bytes; read at `0x00348` and `0x00BD0`) |
| **`0x00188..0x0018F`** | `8` | **LOCKED (byte-exact)** | Header metadata (`00 D6 00 00 00 00 00 00`) |
| **`0x00190..0x001B7`** | `40` (`0x28`) | **LOCKED (byte-exact)** | **40-Byte Bootloader Magic Header** (`NOVATION EMS LTD REMOTE-25 C2003\x00 \x29\x02\x01\x7F\x00\x00`). Verified byte-for-byte against Flash `0x804190` at `0x00324..0x00340`; any single-byte difference halts boot with `NEED MIDI O/S` |
| **`0x001B8..0x001B9`** | `2` | **Authorized (`VERSION`)** | **ROM Version Bytes** (`18 03` → `(major<<3)\|minor, patch`, 7-bit MIDI-safe). Sits immediately after the `0x28`-byte magic (`0x00190 + 0x28 = 0x001B8`); controls boot splash `version M.m` & MIDI Identity Reply |
| **`0x001BA..0x001BF`** | `6` | **LOCKED (byte-exact)** | Header trailing padding (`00 00 00 00 00 00`) |
| **`0x001C0..0x00291`** | `210` | **LOCKED (byte-exact)** | Bootloader LCD strings (`NO CHANGES`, `PACKET ERROR`, `CHECKSUM ERROR`, `NEW MIDI O/S ?`, `press WRITE`, `ARE YOU SURE ??`, `WAITING NEW O/S`, `O/S UPDATE DONE`, `SWITCH OFF - ON`, `OS SHORT `, `INSTALLING`, `RCVE `, `NEED MIDI O/S`, `X-Station  `, `-oct`, `version `) |
| **`0x00292..0x003FB`** | `362` | **LOCKED (byte-exact)** | Cold reset entry (`0x00292`), update-mode `0x4000`-byte copy (`0x002F2`), post-remap dispatch (`0x00310` → `0x003D2` or `0x001BFA`), normal-boot magic/checksum/SRAM copy (`0x00324..0x003A0`), `0xFFEC00` bus-remap stub (`0x003A6..0x003D1`), `INSTALLING` flash caller (`0x003D2..0x003FB`) |
| **`0x003FC..0x004E7`** | `236` | **LOCKED (byte-exact)** | Bus/GPIO/timer/SCI hardware initialization and `OS SHORT` size check (`0x004C6`) |
| **`0x004E8..0x00A05`** | `1,310` | **LOCKED (byte-exact)** | LED mux (`0x004E8`), HD44780 LCD driver (`0x0064C..0x007B5`, incl. unused CGRAM helpers `0x0074A`/`0x00752`), numeric/hex/version formatting (`0x007B6..0x00A05`) |
| **`0x00A06..0x00D8F`** | `906` | **LOCKED (byte-exact)** | Bootloader keypad scan (`0x00A56..0x00B0B`) and SysEx `RCVE` protocol + 7-bit bitstream decoder (`0x00B0C..0x00D8F`) |
| **`0x00D90..0x0102B`** | `668` | **LOCKED (byte-exact)** | SCI0 & SCI1 MIDI ring buffers and interrupt handlers (`0x00E44`, `0x00E58`, `0x00F2A`, `0x00FE0`) |
| **`0x0102C..0x0112D`** | `258` | **LOCKED (byte-exact)** | 256-byte External Flash page programmer (`0x5555=AA`, `0x2AAA=55`, `0x5555=A0`) with hard `0x4000` boot-sector write-protect check (`0x0104A`) |
| **`0x0112E..0x0119F`** | `114` | **LOCKED (byte-exact)** | System Tick Timer ISR (`vec[32]`) |
| **`0x011A0..0x01BF9`** | `2,650` | **LOCKED (byte-exact)** | System tick helpers, DSP reset/I2C (`0x01258..0x0145D`), USB MIDI driver & USB OS Update entry (`0x0145E..0x01BF9`; jumps to `0x00000B0C` at `0x01A96`). Ends immediately before Main OS entry **`0x00001BFA`** |
| **`0x01BFA..0x03501`** | `6,408` | **LOCKED (byte-exact)** | Remainder of `16 KB` boot-sector mirror starting at Main OS entry `0x01BFA` (includes `0x0313C` LED/DAC init called by bootloader `0x002B4`) |
| **`0x03502..0x0350D`** | `12` | **Authorized (Global LCD)** | Global OS Screen Line 1 ASCII string (`    XStation` → `XStation XOS`) |
| **`0x0350E`** | `1` | **LOCKED (byte-exact)** | Global OS Screen Line 1 `0x00` null terminator |
| **`0x0350F..0x03519`** | `11` | **Authorized (Global LCD)** | Global OS Screen Line 2 ASCII string (`     3.0.03` → `{VERSION_CENTERED_16}`) |
| **`0x0351A..0x03FFF`** | `2,790` | **LOCKED (byte-exact)** | Global OS Screen Line 2 `0x00` null terminator (`0x0351A`) + remainder of `16 KB` boot-sector mirror |

---

## 3. Automated Build Guardrail (`scripts/build_and_pack.py`)

`BOOTLOADER_PROTECTED_RANGES` in [`scripts/build_and_pack.py`](../scripts/build_and_pack.py) enforces exact byte-for-byte equality against `build/stock_rom.bin` across all five locked intervals:

```python
BOOTLOADER_PROTECTED_RANGES = (
    (0x00000, 0x001B8, "H8S vector table, remap entry & 40-byte boot magic"),
    (0x001BA, 0x01BFA, "H8S bootloader, RCVE SysEx/USB flasher & core ISRs"),
    (0x01BFA, 0x03502, "16 KB boot-sector mirror (incl. 0x0313C) pre-Global LCD"),
    (0x0350E, 0x0350F, "Global LCD Line 1 null terminator"),
    (0x0351A, 0x04000, "16 KB boot-sector mirror post-Global LCD"),
)
```

In addition, `verify_bootloader_protection()` verifies that:
1. Packed ROM length equals stock ROM length (`95,872` bytes).
2. `0x001B8..0x001B9` equals the exact 7-bit MIDI-safe `VERSION` encoding (`tag[1:3]`).
3. Both the pre-pack ROM image **and** the round-trip unpacked `.syx` image pass all checks; any single-byte mismatch aborts the build immediately with the exact offending ROM offset and byte values.
