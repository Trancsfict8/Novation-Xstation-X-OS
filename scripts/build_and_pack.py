#!/usr/bin/env python3
"""
Clean-room build, inject, LCD-override, and .syx repack pipeline for Novation X-Station.

Pipeline:
  1. Ensure stock ROM is unpacked from XS3003 OS.syx -> build/stock_rom.bin
  2. Assemble src/main.asm -> build/helloworld.bin, build/helloworld.lod, build/helloworld_le24.bin
  3. Verify DSP Stage 2 fits within the stock slot (ROM 0x0E00C..0x10AF6, max 3660 words)
  4. Inject 6-byte HI08 header + assembled DSP payload and zero-pad unused slot space
  5. Apply optional in-place H8S ASCII LCD overrides (strict length + null-terminator check)
  6. Repack into dist/xstation_helloworld.syx with valid per-packet and grand checksums
  7. Optionally verify assembled DSP binary with Ghidra Headless round-trip disassembly
"""

from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

import asm56367
import repack_syx
import unpack_syx

DSP_STAGE2_HEADER_OFFSET = 0x0E00C
DSP_STAGE2_END_OFFSET = 0x10AF6
DSP_STAGE2_MAX_WORDS = 0x0E4C  # 3660 words (10,980 payload bytes + 6 header bytes = 10,986 bytes)

# Stage 3 DSP Boot Overlay — Option A2 Single-Header Split-Feed (v2.0.1, Tier 1 = +232w -> 3,892w / P:$0F33)
# Stock Stage 1 OMR (0x0DFEE: MS=1, MSW[1:0]=10, CE=0) provides 436w contiguous 0-wait P-RAM at P:$0E4C..$0FFF.
# Tier 1 reclaims 698 B across 4 verified dead/legacy pockets (leaving Tier 2 FX menus & native 0x42 SysEx untouched):
DSP_STAGE3_POCKETS: tuple[tuple[str, int, int], ...] = (
    ("T1_P1_KStatMain", 0x15C5C, 0x15E42),  # 486 B -> 162w (Legacy 0x40/0x41 A/K-Station SysEx importer)
    ("T1_P2_KStatDisp", 0x159DE, 0x15A1E),  #  64 B ->  21w (Legacy 0x40/0x41 SysEx RX handler; 0x159DC rts untouched)
    ("T1_P3_KStatTbl",  0x10D0A, 0x10D67),  #  93 B ->  31w (Legacy K-Station 0x5D-byte patch template)
    ("T1_P4_RamTest",   0x0DD5E, 0x0DD95),  #  55 B ->  18w (Dead 0-XREF CPU RAM test strings; 0x0DD95 untouched)
)
DSP_STAGE3_MAX_WORDS = sum((end - start) // 3 for _, start, end in DSP_STAGE3_POCKETS)  # 232 words
DSP_TOTAL_MAX_WORDS = DSP_STAGE2_MAX_WORDS + DSP_STAGE3_MAX_WORDS  # 3,892 words (P:$0000..$0F33)

STAGE3_BOOT_HOOK_ADDR  = 0x149B0  # Stock: 5C 00 00 98 (bsr 0x14A4C) right after mov.l #0x0000E00C, er4
STAGE3_KSTAT_SKIP_ADDR = 0x1592C  # Stock: A0 40 58 70 00 AC A0 41 58 70 00 A6 (A/K-Station 0x40/0x41 -> 0x159DE)
STAGE3_ENTRY_CAVE_ADDR = 0x132A6  # S6_LfoDedup_UI tail (12 B: 0x132A6..0x132B1) -> s3_entry
STAGE3_SETUP_CAVE_ADDR = 0x1307E  # S6_RatePkt_Sel tail (10 B: 0x1307E..0x13087) -> s3_setup
STAGE3_LOOP_CAVE_ADDR  = 0x15892  # Dead15892 (30 B: 0x15892..0x158AF) -> s3_loop_go
STAGE3_TBL_CAVE_ADDR   = 0x12726  # S6b_Osc2Cave_Send tail (18 B: 0x12726..0x12737) -> S3_TBL (<= 16 B)

ROM_VERSION_BYTES_OFFSET = 0x001B8  # Stock: 0x18 0x03 -> (major<<3)|minor, patch

# Permanent H8S/2320 Bootloader Sector Protection Ranges (verified from stock_rom.bin disassembly):
#   - Hardware Flash bootloader sector is 0x800000..0x803FFF (16 KB, write-protected at 0x0104A: cmp.l #0x4000,er0).
#   - Inside stock_rom.bin (flashed to 0x804000..0x81B67F, remapped to 0x000000 in SRAM on boot):
#       0x00000..0x001B7 : Exception vectors (Reset=0x00292), remap jmp @0x0310, ROM len, 40B boot magic (0x00190..0x001B7)
#       0x001B8..0x001B9 : ONLY authorized 2-byte VERSION slot (outside 0x28-byte boot magic)
#       0x001BA..0x01BF9 : Bootloader strings, reset/checksum/remap, RCVE SysEx/USB flasher, 0x0102C flash writer, ISRs
#       0x01BFA..0x03FFF : Remainder of 16 KB sector mirror (incl. 0x0313C called by bootloader 0x002B4),
#                          except authorized Global OS Screen ASCII strings at 0x03502..0x0350D & 0x0350F..0x03519.
BOOTLOADER_SECTOR_END = 0x04000
BOOTLOADER_PROTECTED_RANGES = (
    (0x00000, 0x001B8, "H8S vector table, remap entry & 40-byte boot magic"),
    (0x001BA, 0x01BFA, "H8S bootloader, RCVE SysEx/USB flasher & core ISRs"),
    (0x01BFA, 0x03502, "16 KB boot-sector mirror (incl. 0x0313C) pre-Global LCD"),
    (0x0350E, 0x0350F, "Global LCD Line 1 null terminator"),
    (0x0351A, 0x04000, "16 KB boot-sector mirror post-Global LCD"),
)
DEFAULT_GHIDRA = Path(r"E:\User\Documents\ghidra_12.1.4_PUBLIC\support\analyzeHeadless.bat")


def load_version(version_path: Path) -> tuple[str, int, int, int, bytes]:
    """Read semver MAJOR.MINOR.PATCH from VERSION and encode Novation bootloader tag bytes."""
    ver_str = version_path.read_text(encoding="utf-8").strip()
    parts = ver_str.split(".")
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        raise ValueError(f"Invalid VERSION {ver_str!r} in {version_path}: expected MAJOR.MINOR.PATCH")
    major, minor, patch = (int(p) for p in parts)
    if not (0 <= major <= 15 and 0 <= minor <= 7 and 0 <= patch <= 99):
        raise ValueError(
            f"VERSION {ver_str!r} out of Novation bootloader range (major 0..15, minor 0..7, patch 0..99)"
        )
    ver_b0 = (major << 3) | minor
    ver_b1 = patch
    assert ver_b0 < 0x80 and ver_b1 < 0x80, "Encoded version bytes must be 7-bit MIDI-safe"
    tag = bytes([0x00, ver_b0, ver_b1, 0x00, 0x00])
    return ver_str, major, minor, patch, tag


def apply_rom_version_bytes(rom: bytearray, ver_str: str, tag: bytes) -> None:
    """Update H8S bootloader header version bytes at 0x001B8..0x001B9 (stock 0x18 0x03 = 3.0.03)."""
    actual = bytes(rom[ROM_VERSION_BYTES_OFFSET : ROM_VERSION_BYTES_OFFSET + 2])
    if actual != bytes([0x18, 0x03]):
        raise ValueError(
            f"Unexpected stock version bytes at 0x{ROM_VERSION_BYTES_OFFSET:05X}: "
            f"found {actual.hex(' ')}, expected '18 03'"
        )
    rom[ROM_VERSION_BYTES_OFFSET] = tag[1]
    rom[ROM_VERSION_BYTES_OFFSET + 1] = tag[2]
    print(
        f"Updated ROM bootloader version @ 0x{ROM_VERSION_BYTES_OFFSET:05X}: "
        f"18 03 (3.0.03) -> {tag[1]:02x} {tag[2]:02x} ({ver_str} / RCVE {tag[1]>>3}.{tag[1]&7}.{tag[2]:02d})"
    )


def verify_bootloader_protection(rom: bytes | bytearray, stock_rom: bytes, expected_ver_bytes: bytes) -> None:
    """Hard byte-for-byte guardrail aborting the build if any protected bootloader byte is modified."""
    if len(rom) != len(stock_rom):
        raise SystemExit(
            f"ABORT [BOOTLOADER GUARDRAIL]: Packed ROM length ({len(rom)}) != stock ROM length ({len(stock_rom)})"
        )
    for start, end, label in BOOTLOADER_PROTECTED_RANGES:
        if rom[start:end] != stock_rom[start:end]:
            for off in range(start, end):
                if rom[off] != stock_rom[off]:
                    raise SystemExit(
                        f"ABORT [BOOTLOADER GUARDRAIL]: Protected byte modified at ROM 0x{off:05X} "
                        f"({label}, range 0x{start:05X}..0x{end - 1:05X}): "
                        f"stock=0x{stock_rom[off]:02X}, packed=0x{rom[off]:02X}. "
                        f"Build aborted to prevent bricking the X-Station bootloader."
                    )
    actual_ver = bytes(rom[ROM_VERSION_BYTES_OFFSET : ROM_VERSION_BYTES_OFFSET + 2])
    if actual_ver != expected_ver_bytes:
        raise SystemExit(
            f"ABORT [BOOTLOADER GUARDRAIL]: ROM version bytes @ 0x{ROM_VERSION_BYTES_OFFSET:05X} "
            f"are {actual_ver.hex(' ')}, expected {expected_ver_bytes.hex(' ')}"
        )
    print(
        f"PASS [BOOTLOADER GUARDRAIL]: 0x00000..0x001B7, 0x001BA..0x01BF9 (core bootloader/RCVE), "
        f"and 0x01BFA..0x03FFF (excl. Global LCD 0x03502/0x0350F) byte-identical to stock_rom.bin!"
    )


def apply_lcd_overrides(rom: bytearray, overrides_path: Path, version_str: str | None = None) -> int:
    if not overrides_path.exists():
        return 0
    cfg = json.loads(overrides_path.read_text(encoding="utf-8"))
    entries = cfg.get("overrides", [])
    applied = 0
    for idx, entry in enumerate(entries):
        off = int(entry["rom_offset"], 0) if isinstance(entry["rom_offset"], str) else int(entry["rom_offset"])
        max_len = int(entry["max_length"])
        expected = entry.get("expected_stock")
        replacement = entry["replacement"]
        if version_str is not None:
            if replacement == "{VERSION_CENTERED_16}":
                # Visually center on the 16-char LCD (matching stock '     3.0.03') within max_len
                pad_left = min(max(0, (16 - len(version_str)) // 2), max(0, max_len - len(version_str)))
                replacement = (" " * pad_left) + version_str
            else:
                replacement = replacement.replace("{VERSION}", version_str)

        # Reject non-ASCII characters
        try:
            repl_bytes = replacement.encode("ascii")
        except UnicodeEncodeError as exc:
            raise ValueError(f"LCD override #{idx} at 0x{off:05X}: replacement must be pure ASCII") from exc

        if len(repl_bytes) > max_len:
            raise ValueError(
                f"LCD override #{idx} at 0x{off:05X} ABORTED: replacement {replacement!r} "
                f"({len(repl_bytes)} bytes) exceeds max_length ({max_len})"
            )

        # Verify null terminator sits right at off + max_len
        if rom[off + max_len] != 0x00:
            raise ValueError(
                f"LCD override #{idx} at 0x{off:05X} ABORTED: expected 0x00 terminator at "
                f"0x{off + max_len:05X}, found 0x{rom[off + max_len]:02X}"
            )

        actual_stock = rom[off : off + max_len].decode("ascii", errors="replace")
        if expected is not None and actual_stock != expected:
            raise ValueError(
                f"LCD override #{idx} at 0x{off:05X} ABORTED: ROM contains {actual_stock!r}, "
                f"expected {expected!r}"
            )

        # Pad with 0x20 spaces to max_len, preserving the 0x00 terminator untouched
        padded = repl_bytes + b" " * (max_len - len(repl_bytes))
        rom[off : off + max_len] = padded
        print(f"  LCD override @ 0x{off:05X}: {actual_stock!r} -> {padded.decode('ascii')!r}")
        applied += 1
    return applied


# Stage 5 (v1.4.7) replaced the old V12 '-Spread Mode-' H8S hook (0x04B6A restored to stock bsr 0x000089EE).
# Its freed dead KS4/KS5 string pockets (0x10C02 [49B], 0x10C44 [38B], 0x10C79 [17B]) now host the X-OS Pixel Boot Logo.
STAGE5_BOOT_LOGO_HOOK = 0x088FC       # Stock: bsr 0x000034C0 (5C 00 AB C0) inside boot-once 0x087FE (>= 0x04000!)
STAGE5_BOOT_CODE_ADDR = 0x06B48       # Dead 0-XREF pad fn (62 B: 0x06B48..0x06B85) -> boot_logo unpacker
STAGE5_BOOT_TILES_ADDR = 0x10C02      # Freed V12-P1 (40/49 B: 8 tiles x 5 B lossless 5-bit packed)
STAGE5_BOOT_STR_ADDR = 0x10C44        # Freed V12-P2 (34/38 B: 2-line splash with live VERSION)
STAGE5_BOOT_SHOW_ADDR = 0x10C7A       # Freed V12-Str (14/16 B: print splash + jmp bl_delay)
STAGE5_BOOT_DELAY_ADDR = 0x0DF92      # Freed RevTbl+C9+ tail (12/16 B: ~0.9s calibrated delay + rts)

# 8 custom 5x8 HD44780 CGRAM tiles (0x00..0x07) forming a balanced 20x16 (4x2 cell) "X-OS" boot emblem:
#   6 px X (cols 0..5) + 1 px gap (col 6) + 6 px O (cols 7..12) + 1 px gap (col 13) + 6 px S (cols 14..19)
#   Vertically centered on rows 2..13 (12 px tall, 2 px top/bottom margin, zero bottom underline bar).
#   Line 1: [T0][T1][T2][T3] ("XOS" top) + " X-STATION "
#   Line 2: [T4][T5][T6][T7] ("XOS" bot) + " X-OS <VER>"
_BOOT_LOGO_CANVAS_20X16: list[str] = [
    "....................",  # y= 0 (2 px top margin)
    "....................",  # y= 1
    "##..##..####...#####",  # y= 2
    "##..##.######.######",  # y= 3
    ".####..##..##.##....",  # y= 4
    ".####..##..##.##....",  # y= 5
    "..##...##..##.##....",  # y= 6
    "..##...##..##..####.",  # y= 7 (seam)
    "..##...##..##..####.",  # y= 8 (seam)
    "..##...##..##.....##",  # y= 9
    ".####..##..##.....##",  # y=10
    ".####..##..##.....##",  # y=11
    "##..##.######.######",  # y=12
    "##..##..####..#####.",  # y=13
    "....................",  # y=14 (2 px bottom margin)
    "....................",  # y=15
]
BOOT_LOGO_TILES: list[list[str]] = [
    [_BOOT_LOGO_CANVAS_20X16[(row_grp * 8) + r][col_grp * 5 : (col_grp + 1) * 5] for r in range(8)]
    for row_grp in range(2)
    for col_grp in range(4)
]


def encode_packed_5x8_tiles(tiles: list[list[str]]) -> bytes:
    """Lossless 5-bit pack N 5x8 CGRAM tiles into 5*N bytes (big-endian 40-bit per tile)."""
    out = bytearray()
    for t_idx, rows in enumerate(tiles):
        assert len(rows) == 8, f"Tile {t_idx}: expected 8 rows"
        v40 = 0
        for r_idx, row in enumerate(rows):
            assert len(row) == 5 and set(row) <= {"#", "."}, f"Tile {t_idx} row {r_idx}: invalid {row!r}"
            rb = 0
            for c in range(5):
                rb = (rb << 1) | (1 if row[c] == "#" else 0)
            v40 |= rb << (5 * r_idx)
        out.extend(v40.to_bytes(5, "big"))
    return bytes(out)


# Display-only H8S/2320 UI hooks (v1.4.1 -> v1.4.4 Stage 2):
#   - Line 1 Hook (0x049E6 -> C12 @ 0x14310): Dynamic "Osc 1/2/3 Character " label (Synth Mode Osc 1/2/3 PW only)
#   - Line 2 Hook (0x04B8E -> C2+ @ 0x13F9E):
#       * Osc 1/2/3 Character (CC 45/53/61): All 17 Waveforms (0..16, 85 frames x 10 B lossless 5-bit packed)
#       * Distortion (CC 90/91/25): 4 Transfer Curves (Tube/H-Clip/Rectif/SRR, 40 B packed) + smart " BYP" readout
#       * Filter (CC 104/105/106): Procedural 10x8 live LP/BP/HP response + Wide-Open LP " OPEN" readout
#       * Env 1/2 ADSR (CC 108..111, 114..117): Procedural 15x8 live ADSR contour (CGRAM 0x02..0x04)
#   - Strictly uses escape-safe CGRAM slots 0x02..0x04 (0x05..0x08 reserved for Stage 4 Idle Telemetry)
#   - Bootloader sector 0x00000..0x03FFF, all active HI08 FX/EQ/Dist/Pan senders, and DSP56367 100% untouched.
LINE1_CHAR_HOOK_ADDR = 0x049E6
WAVE_GLYPH_HOOK_ADDR = 0x04B8E
WAVE_GLYPH_CAVE1_SKIP = 0x13D8A
WAVE_GLYPH_CAVE1_END = 0x13F2C
WAVE_GLYPH_BANK0_ADDR = 0x13D8E   # C1: Waves 0..7 (400 B) + STR_OPEN/CLR/ADSR (14 B) = 414/414 B
WAVE_GLYPH_CAVE3_SKIP = 0x13AE2
WAVE_GLYPH_CAVE3_END = 0x13C1C
WAVE_GLYPH_BANK1_ADDR = 0x13AE6   # C3: Waves 8..13 (300/310 B)
WAVE_GLYPH_CAVE5_SKIP = 0x11B4C
WAVE_GLYPH_CAVE5_END = 0x11BEE
WAVE_GLYPH_BANK2_ADDR = 0x11B50   # C5: Waves 14..16 (150/158 B)
STAGE2_CAVE4_SKIP = 0x13C8E       # C4: Bypassed EQ-MW 0x4B2..0x4B4 (bra 0x13D0E + draw_seg/plot_vline, 120/124 B)
STAGE2_CAVE4_END = 0x13D0E
STAGE2_CAVE6_ADDR = 0x11C1C       # C6: Dead WT helper (Dist 4 curves 40 B + " BYP\0" 5 B = 45/46 B)
STAGE2_CAVE7_ADDR = 0x0DDFA       # C7: Freed WT table (plot_px + shr5/4_r0l = 66/72 B)
STAGE2_REVTBL_ADDR = 0x0DEF6      # Compact 6x2B Reverb w7 table (12 B: 0x0DEF6..0x0DF01)
STAGE2_CAVE9_ADDR = 0x0DF02       # C9+: Freed Reverb/Delay tables (do_adsr 144 B: 0x0DF02..0x0DF91; 0x0DF92..0x0DFA1 = 16 B)
STAGE2_CAVE13_ADDR = 0x1389C      # C13: Dead 0-XREF fn (do_filter, 168/172 B)
STAGE2_REV2_ADDR = 0x13F42        # Compact 2-word Pan Spread (0x4DD) + Dst Type (0x4D0) sender (72 B: 0x13F42..0x13F89)
WAVE_GLYPH_CODE_ADDR = 0x13F8A    # C2+: Main 0x04B8E dispatcher + Dist + unpack_10x8 + proc_finish + eq_finish (550 B cap)
WAVE_GLYPH_CAVE2_END = 0x141B0
STAGE5_EQ_LCD_STR_ADDR = 0x13C12  # C3 spare tail (5/10 B): "\xC9\x02\x03\x04\x00" (Line 2 Col 9 EQ curve)
STAGE2_CAVE11B_ADDR = 0x1424C     # C11b: Freed isqrt ("Osc  Character " 15/26 B)
STAGE2_CAVE12_ADDR = 0x14310      # C12: Dead 0-XREF fn (Line 1 "Osc X Character " hook, 90/96 B)

# 85 frames (17 waves x 5 stages) x 8 rows x 10 cols:
# Left 5 cols -> HD44780 CGRAM slot 0x02 (5 packed bytes); Right 5 cols -> CGRAM slot 0x03 (5 packed bytes).
# Waves 12..16 are derived directly from `p_wt_recipes` in src/inc/osc_engine.inc at u = 0.05, 0.275, 0.50, 0.725, 0.95.
WAVE_GLYPH_FRAMES: list[tuple[str, str, list[str]]] = [
    # Wave 0: Sine (symmetric wavefold on |PW|)
    ("W0 Sine", "S0 Deep Fold (-64..-49)", [
        ".#.#......",
        "#...#.....",
        "#.#.#.....",
        "....#.....",
        ".....#....",
        ".....#.#.#",
        ".....#...#",
        "......#.#.",
    ]),
    ("W0 Sine", "S1 Mild Fold (-48..-17)", [
        ".#.#......",
        "#.#.#.....",
        "#...#.....",
        "#...#.....",
        ".....#...#",
        ".....#...#",
        ".....#.#.#",
        "......#.#.",
    ]),
    ("W0 Sine", "S2 Pure Sine (-16..+15)", [
        "..#.......",
        ".#.#......",
        "#...#.....",
        "#...#.....",
        ".....#...#",
        ".....#...#",
        "......#.#.",
        ".......#..",
    ]),
    ("W0 Sine", "S3 Mild Fold (+16..+47)", [
        ".#.#......",
        "#.#.#.....",
        "#...#.....",
        "#...#.....",
        ".....#...#",
        ".....#...#",
        ".....#.#.#",
        "......#.#.",
    ]),
    ("W0 Sine", "S4 Deep Fold (+48..+63)", [
        ".#.#......",
        "#...#.....",
        "#.#.#.....",
        "....#.....",
        ".....#....",
        ".....#.#.#",
        ".....#...#",
        "......#.#.",
    ]),
    # Wave 1: Triangle (left-skewed saw -> symmetric tri -> right-skewed saw)
    ("W1 Tri", "S0 Left Saw (-64..-49)", [
        ".#........",
        ".##.......",
        "#..#......",
        "#...#.....",
        "#....#....",
        "#.....#...",
        "#......#..",
        "#.......##",
    ]),
    ("W1 Tri", "S1 Left Tilt (-48..-17)", [
        "..#.......",
        "..##......",
        ".#..#.....",
        ".#...#....",
        "#.....#...",
        "#......#..",
        "#.......#.",
        "#........#",
    ]),
    ("W1 Tri", "S2 Pure Tri (-16..+15)", [
        "....##....",
        "...#..#...",
        "...#..#...",
        "..#....#..",
        "..#....#..",
        ".#......#.",
        ".#......#.",
        "#........#",
    ]),
    ("W1 Tri", "S3 Right Tilt (+16..+47)", [
        ".......#..",
        "......##..",
        ".....#..#.",
        "....#...#.",
        "...#.....#",
        "..#......#",
        ".#.......#",
        "#........#",
    ]),
    ("W1 Tri", "S4 Right Saw (+48..+63)", [
        "........#.",
        ".......##.",
        "......#..#",
        ".....#...#",
        "....#....#",
        "...#.....#",
        "..#......#",
        "##.......#",
    ]),
    # Wave 2: Saw (concave bow -> straight saw -> convex sharkfin)
    ("W2 Saw", "S0 Full Concave (-64..-49)", [
        "........##",
        "........##",
        ".......#.#",
        ".......#.#",
        "......#..#",
        ".....#...#",
        "...##....#",
        "###......#",
    ]),
    ("W2 Saw", "S1 Mild Concave (-48..-17)", [
        "........##",
        ".......#.#",
        "......#..#",
        "......#..#",
        ".....#...#",
        "...##....#",
        ".##......#",
        "#........#",
    ]),
    ("W2 Saw", "S2 Straight Saw (-16..+15)", [
        "........##",
        ".......#.#",
        "......#..#",
        ".....#...#",
        "....#....#",
        "...#.....#",
        "..#......#",
        "##.......#",
    ]),
    ("W2 Saw", "S3 Mild Convex (+16..+47)", [
        "......####",
        "....##...#",
        "...#.....#",
        "..#......#",
        ".#.......#",
        ".#.......#",
        "#........#",
        "#........#",
    ]),
    ("W2 Saw", "S4 Full Sharkfin (+48..+63)", [
        "...#######",
        "..#......#",
        ".#.......#",
        ".#.......#",
        "#........#",
        "#........#",
        "#........#",
        "#........#",
    ]),
    # Wave 3: Pulse (15% narrow -> 30% -> 50% square -> 70% -> 85% wide)
    ("W3 Pulse", "S0 Narrow 15% (-64..-49)", [
        "##........",
        "##........",
        "##........",
        "##........",
        "##........",
        "##........",
        "##........",
        "#.########",
    ]),
    ("W3 Pulse", "S1 30% Pulse (-48..-17)", [
        "###.......",
        "#.#.......",
        "#.#.......",
        "#.#.......",
        "#.#.......",
        "#.#.......",
        "#.#.......",
        "#..#######",
    ]),
    ("W3 Pulse", "S2 50% Square (-16..+15)", [
        "#####.....",
        "#...#.....",
        "#...#.....",
        "#...#.....",
        "#...#.....",
        "#...#.....",
        "#...#.....",
        "#....#####",
    ]),
    ("W3 Pulse", "S3 70% Pulse (+16..+47)", [
        "#######...",
        "#.....#...",
        "#.....#...",
        "#.....#...",
        "#.....#...",
        "#.....#...",
        "#.....#...",
        "#......###",
    ]),
    ("W3 Pulse", "S4 Wide 85% (+48..+63)", [
        "#########.",
        "#.......#.",
        "#.......#.",
        "#.......#.",
        "#.......#.",
        "#.......#.",
        "#.......#.",
        "#........#",
    ]),
    # Wave 4: White Noise (5 subtle full-band speckle textures)
    ("W4 White", "S0 Speckle 0", [
        ".#...#..#.",
        "...#..#...",
        "#...#....#",
        "..#...#...",
        ".#..#...#.",
        "...#..#..#",
        "#....#..#.",
        "..#.#....#",
    ]),
    ("W4 White", "S1 Speckle 1", [
        "..#.#...#.",
        "#....#.#..",
        "..#...#..#",
        ".#..#...#.",
        "....#..#..",
        "#.#...#..#",
        "...#.#....",
        ".#....#.#.",
    ]),
    ("W4 White", "S2 Speckle 2", [
        "#..#..#...",
        "..#....#.#",
        ".#..#.#...",
        "...#...#.#",
        "#....#..#.",
        "..#.#....#",
        ".#...#.#..",
        "...#....#.",
    ]),
    ("W4 White", "S3 Speckle 3", [
        "...#.#..#.",
        ".#....#..#",
        "..#.#...#.",
        "#....#.#..",
        "..#...#..#",
        ".#..#....#",
        "#..#..#...",
        "....#..#.#",
    ]),
    ("W4 White", "S4 Speckle 4", [
        ".#..#....#",
        "...#..#.#.",
        "#.#....#..",
        "...#.#...#",
        ".#....#.#.",
        "..#.#...#.",
        "#....#..#.",
        "..#...#..#",
    ]),
    # Wave 5: HP Noise (1-pole HP slope sweeping L -> R)
    ("W5 HP Noise", "S0 Low Cut", [
        "..########",
        ".#..#..#.#",
        ".#.#..#...",
        "#...#..#.#",
        "#.#...#...",
        "#...#..#.#",
        "#.#..#..#.",
        "#.........",
    ]),
    ("W5 HP Noise", "S1 Mid-Lo HP", [
        "....######",
        "...#..#..#",
        "..#.#...#.",
        "..#...#..#",
        ".#..#..#..",
        ".#...#..#.",
        "#..#..#..#",
        "#.........",
    ]),
    ("W5 HP Noise", "S2 Mid HP", [
        ".....#####",
        "....#..#.#",
        "...#.#..#.",
        "...#..#..#",
        "..#..#..#.",
        "..#...#..#",
        ".#..#..#..",
        "##........",
    ]),
    ("W5 HP Noise", "S3 Mid-Hi HP", [
        ".......###",
        "......#..#",
        ".....#.#..",
        ".....#..#.",
        "....#..#.#",
        "....#.#..#",
        "...#...#..",
        "####......",
    ]),
    ("W5 HP Noise", "S4 High HP", [
        "........##",
        ".......#.#",
        ".......#..",
        "......#..#",
        "......#.#.",
        ".....#..#.",
        ".....#...#",
        "######....",
    ]),
    # Wave 6: BP Noise (band-pass peak sweeping L -> R)
    ("W6 BP Noise", "S0 Lo Band", [
        ".##.......",
        "#..#......",
        "#.#.#.....",
        "#...#.....",
        "#.#..#....",
        "#..#.#....",
        "#.#...#...",
        "#......###",
    ]),
    ("W6 BP Noise", "S1 Mid-Lo BP", [
        "..##......",
        ".#..#.....",
        ".#.#.#....",
        "#....#....",
        "#.#..#....",
        "#..#..#...",
        "#.#...#...",
        "#......###",
    ]),
    ("W6 BP Noise", "S2 Center BP", [
        "....##....",
        "...#..#...",
        "...#.#.#..",
        "..#....#..",
        "..#.#..#..",
        ".#...#..#.",
        ".#..#.#.#.",
        "##.......#",
    ]),
    ("W6 BP Noise", "S3 Mid-Hi BP", [
        "......##..",
        ".....#..#.",
        "....#.#.#.",
        "....#....#",
        "....#..#.#",
        "...#..#..#",
        "...#...#.#",
        "###......#",
    ]),
    ("W6 BP Noise", "S4 Hi Band", [
        ".......##.",
        "......#..#",
        ".....#.#.#",
        ".....#...#",
        "....#..#.#",
        "....#.#..#",
        "...#...#.#",
        "###......#",
    ]),
    # Wave 7: HBP / Air Noise (steep 2-pole HP wall sweeping L -> R)
    ("W7 HBP Air", "S0 Wide Air", [
        ".#########",
        ".#.#..#.#.",
        ".#..#..#.#",
        ".#.#.#...#",
        ".#..#..#..",
        ".#.#..#.#.",
        ".#...#..#.",
        "##........",
    ]),
    ("W7 HBP Air", "S1 Lo-Mid Air", [
        "...#######",
        "...#.#..#.",
        "...#..#..#",
        "...#.#.#..",
        "...#..#..#",
        "...#.#..#.",
        "...#..#..#",
        "####......",
    ]),
    ("W7 HBP Air", "S2 Mid Air", [
        ".....#####",
        ".....#.#.#",
        ".....#..#.",
        ".....#.#.#",
        ".....#..#.",
        ".....#.#.#",
        ".....#..#.",
        "######....",
    ]),
    ("W7 HBP Air", "S3 Bright Air", [
        ".......###",
        ".......#.#",
        ".......#..",
        ".......#.#",
        ".......#..",
        ".......#.#",
        ".......#..",
        "########..",
    ]),
    ("W7 HBP Air", "S4 Top Air", [
        "........##",
        "........##",
        "........#.",
        "........##",
        "........#.",
        "........##",
        "........#.",
        "#########.",
    ]),
    # Wave 8: SSAW7 (JP-8000 Detune Spread Bars: 0% Unison -> Wide Fan)
    ("W8 SSAW7", "S0 0% Unison", [
        "....##....",
        "....##....",
        "....##....",
        "....##....",
        "....##....",
        "....##....",
        "....##....",
        "....##....",
    ]),
    ("W8 SSAW7", "S1 1% Tight", [
        "....#.....",
        "....#.....",
        "....#.....",
        "..#.#.#...",
        "..#.#.#...",
        "..#.#.#...",
        "..#.#.#...",
        "..#.#.#...",
    ]),
    ("W8 SSAW7", "S2 2% Lush", [
        "....#.....",
        "....#.....",
        "..#.#.#...",
        "..#.#.#...",
        "#.#.#.#.#.",
        "#.#.#.#.#.",
        "#.#.#.#.#.",
        "#.#.#.#.#.",
    ]),
    ("W8 SSAW7", "S3 5% Wide", [
        "....#.....",
        "....#.....",
        "..#.#..#..",
        "..#.#..#..",
        "#.#.##.#.#",
        "#.#.##.#.#",
        "#.#.##.#.#",
        "#.#.##.#.#",
    ]),
    ("W8 SSAW7", "S4 100% Fan", [
        "....##....",
        "..#.##.#..",
        "..#.##.#..",
        "#.#.##.#.#",
        "#.#.##.#.#",
        "#.#.##.#.#",
        "#.#.##.#.#",
        "#.#.##.#.#",
    ]),
    # Wave 9: Virus TI Fat Saw (dual saw teeth separating wider)
    ("W9 Virus Saw", "S0 Tight Lock", [
        "........##",
        ".......#.#",
        "......#..#",
        ".....#...#",
        "....#....#",
        "...#.....#",
        "..#......#",
        "##.......#",
    ]),
    ("W9 Virus Saw", "S1 Slow Beat", [
        ".......#.#",
        "......##.#",
        ".....#.#.#",
        "....#.#..#",
        "...#.#...#",
        "..#.#....#",
        ".#.#.....#",
        "##......##",
    ]),
    ("W9 Virus Saw", "S2 Warm Drift", [
        "......#..#",
        ".....##..#",
        "....#.#.#.",
        "...#..#.#.",
        "..#...##..",
        ".#...#.#..",
        "#...#..#..",
        "#..#.....#",
    ]),
    ("W9 Virus Saw", "S3 Wide Beat", [
        ".....#...#",
        "....##..##",
        "...#.#.#.#",
        "..#..#.#.#",
        ".#...##..#",
        "#...#.#..#",
        "...#..#..#",
        "..#......#",
    ]),
    ("W9 Virus Saw", "S4 180 Dual", [
        "....#....#",
        "...##...##",
        "..#.#..#.#",
        ".#..#.#..#",
        ".#..#.#..#",
        "#...##...#",
        "#...##...#",
        "#...##...#",
    ]),
    # Wave 10: West-Coast Wavefolder (clean sine -> 1 -> 2 -> 3 Buchla folds)
    ("W10 Wavefold", "S0 Pure Sine", [
        "..#.......",
        ".#.#......",
        "#...#.....",
        "#...#.....",
        ".....#...#",
        ".....#...#",
        "......#.#.",
        ".......#..",
    ]),
    ("W10 Wavefold", "S1 1st Fold", [
        ".#.#......",
        "#.#.#.....",
        "#...#.....",
        "....#.....",
        ".....#....",
        ".....#...#",
        ".....#.#.#",
        "......#.#.",
    ]),
    ("W10 Wavefold", "S2 2nd Fold", [
        "#...#.....",
        "#.#.#.....",
        "#.#.#.....",
        "..#.#.....",
        ".....#.#..",
        ".....#.#.#",
        ".....#.#.#",
        ".....#...#",
    ]),
    ("W10 Wavefold", "S3 Deep Fold", [
        "#.#.#.....",
        "#.#.#..#..",
        "#.#.#.#.#.",
        "#.#.#.#.#.",
        ".#.#.#.#.#",
        ".#.#.#.#.#",
        "..#..#.#.#",
        ".....#.#.#",
    ]),
    ("W10 Wavefold", "S4 Max Buchla", [
        "#.#.#.#.#.",
        "#.#.#.#.#.",
        "#.#.#.#.#.",
        "#.#.#.#.#.",
        ".#.#.#.#.#",
        ".#.#.#.#.#",
        ".#.#.#.#.#",
        ".#.#.#.#.#",
    ]),
    # Wave 11: Thru-Zero Linear FM (2:1 carrier morph)
    ("W11 TZFM", "S0 Pure Sine", [
        "..#.......",
        ".#.#......",
        "#...#.....",
        "#...#.....",
        ".....#...#",
        ".....#...#",
        "......#.#.",
        ".......#..",
    ]),
    ("W11 TZFM", "S1 Mild Pinch", [
        ".###......",
        "#...#.....",
        "#...#.....",
        "....#.....",
        ".....#....",
        ".....#...#",
        ".....#...#",
        "......###.",
    ]),
    ("W11 TZFM", "S2 Double Lobe", [
        "#.#.......",
        "#.#.#.....",
        "#...#.....",
        ".#..#.....",
        ".....#..#.",
        ".....#...#",
        ".....#.#.#",
        ".......#.#",
    ]),
    ("W11 TZFM", "S3 Deep TZFM", [
        "#..#......",
        "#.##.#....",
        "#.#..#.#..",
        ".#...#.#..",
        "..#.#...#.",
        "..#.#..#.#",
        "....#.##.#",
        "......#..#",
    ]),
    ("W11 TZFM", "S4 Metallic", [
        "#.#...#...",
        "#.#.#.#.#.",
        ".#.#.#.#.#",
        ".#.#.#.#..",
        "..#.#.#.#.",
        "#.#.#.#.#.",
        ".#.#.#.#.#",
        "...#...#.#",
    ]),
    # Wave 12: WT:GLASS (data-driven p_wt_recipes at u = 0.05, 0.275, 0.50, 0.725, 0.95)
    ("W12 WT:GLASS", "S0 u=0.05", [
        ".##.......",
        "#..#......",
        "....#.....",
        "....#.....",
        ".....#....",
        ".....#....",
        "......#..#",
        ".......##.",
    ]),
    ("W12 WT:GLASS", "S1 u=0.275", [
        ".#.#......",
        "#.#.#.....",
        "....#.....",
        "....#.....",
        ".....#....",
        ".....#....",
        ".....#.#.#",
        "......#.#.",
    ]),
    ("W12 WT:GLASS", "S2 u=0.50", [
        "..#.......",
        "##.#......",
        "...##.....",
        "....#.....",
        ".....#....",
        ".....##...",
        ".......###",
        ".......#..",
    ]),
    ("W12 WT:GLASS", "S3 u=0.725", [
        "..#.......",
        "#.#.......",
        ".#.##.....",
        "...##.....",
        ".....##...",
        ".....##.#.",
        ".......###",
        ".......#..",
    ]),
    ("W12 WT:GLASS", "S4 u=0.95", [
        "..#.......",
        "#.###.....",
        ".#.##.....",
        ".#..#.....",
        ".....#..#.",
        ".....##.##",
        ".....#.#.#",
        ".......#..",
    ]),
    # Wave 13: WT:VOCAL (data-driven p_wt_recipes)
    ("W13 WT:VOCAL", "S0 u=0.05", [
        "##........",
        "..#.......",
        "...#......",
        "....#.....",
        ".....#....",
        "......#...",
        ".......#..",
        "........##",
    ]),
    ("W13 WT:VOCAL", "S1 u=0.275", [
        "#.........",
        "#.#.......",
        ".##.......",
        ".#.#.##...",
        "...##.#.#.",
        ".......##.",
        ".......#.#",
        ".........#",
    ]),
    ("W13 WT:VOCAL", "S2 u=0.50", [
        "#.........",
        ".#........",
        ".###......",
        "....#.....",
        ".....#....",
        "......###.",
        ".........#",
        ".........#",
    ]),
    ("W13 WT:VOCAL", "S3 u=0.725", [
        "#.........",
        "#.#.......",
        ".####.....",
        ".#..#...#.",
        ".#...#..#.",
        ".....###.#",
        ".......#.#",
        ".........#",
    ]),
    ("W13 WT:VOCAL", "S4 u=0.95", [
        "#.........",
        "#.#.......",
        ".###......",
        ".#..#...#.",
        ".#...#..#.",
        "......##.#",
        ".......#.#",
        ".........#",
    ]),
    # Wave 14: WT:BRASS (data-driven p_wt_recipes)
    ("W14 WT:BRASS", "S0 u=0.05", [
        "#.........",
        ".#........",
        ".###......",
        "....#.....",
        ".....#....",
        "......###.",
        ".........#",
        ".........#",
    ]),
    ("W14 WT:BRASS", "S1 u=0.275", [
        "#.........",
        ".#..#.....",
        "..###.....",
        "....#.....",
        ".....#....",
        ".....###..",
        ".....#..#.",
        ".........#",
    ]),
    ("W14 WT:BRASS", "S2 u=0.50", [
        "#.........",
        ".#..#.....",
        ".####.....",
        "....#.....",
        ".....##...",
        ".....####.",
        ".....#...#",
        ".........#",
    ]),
    ("W14 WT:BRASS", "S3 u=0.725", [
        "#.........",
        ".#........",
        ".##.#.....",
        "...##.#...",
        "...#.###..",
        ".....#.##.",
        ".........#",
        ".........#",
    ]),
    ("W14 WT:BRASS", "S4 u=0.95", [
        "#.........",
        ".#........",
        "..###.....",
        "....#.....",
        ".....#....",
        ".....###..",
        "........#.",
        ".........#",
    ]),
    # Wave 15: WT:METAL (data-driven p_wt_recipes)
    ("W15 WT:METAL", "S0 u=0.05", [
        "#.........",
        ".#........",
        "..##......",
        "....#.....",
        ".....#....",
        "......##..",
        "........#.",
        ".........#",
    ]),
    ("W15 WT:METAL", "S1 u=0.275", [
        "#.........",
        ".#........",
        ".##.#.....",
        "...##.#...",
        "...#.###..",
        ".....#.##.",
        ".........#",
        ".........#",
    ]),
    ("W15 WT:METAL", "S2 u=0.50", [
        "#.........",
        ".#.#......",
        ".##.#.....",
        "...#.#.#..",
        "..#.#.#.#.",
        ".....#.##.",
        "......#.#.",
        ".........#",
    ]),
    ("W15 WT:METAL", "S3 u=0.725", [
        "#.#.......",
        "#.#.......",
        ".##.#.#...",
        ".#.##.#...",
        "...#.##.#.",
        "...#.#.##.",
        ".......#.#",
        ".......#.#",
    ]),
    ("W15 WT:METAL", "S4 u=0.95", [
        "#.........",
        "#.........",
        ".##.......",
        ".#.##.#...",
        "...#.#.##.",
        ".......##.",
        ".........#",
        ".........#",
    ]),
    # Wave 16: WT:ACID (data-driven p_wt_recipes)
    ("W16 WT:ACID", "S0 u=0.05", [
        ".##.......",
        "#.#.......",
        "...#......",
        "...##.....",
        ".....##...",
        "......#...",
        ".......#.#",
        ".......##.",
    ]),
    ("W16 WT:ACID", "S1 u=0.275", [
        "#.#.......",
        ".##.......",
        ".#.#......",
        "...#..#...",
        "...#.###..",
        "....#..##.",
        ".......###",
        ".......#.#",
    ]),
    ("W16 WT:ACID", "S2 u=0.50", [
        "#.........",
        ".##.......",
        "..#.......",
        "...#.##...",
        "...##..#..",
        ".......#..",
        "........#.",
        ".........#",
    ]),
    ("W16 WT:ACID", "S3 u=0.725", [
        "#.........",
        "#.#.......",
        ".###......",
        ".#.##...#.",
        ".#...##.#.",
        ".......#.#",
        ".......#.#",
        ".........#",
    ]),
    ("W16 WT:ACID", "S4 u=0.95", [
        "#.........",
        "#.#.......",
        ".##.#.....",
        ".#.##.#...",
        "...#.##.#.",
        ".....#.##.",
        ".......#.#",
        ".........#",
    ]),
]


DIST_CURVE_FRAMES: list[tuple[str, str, list[str]]] = [
    ("Dist 0: Tube", "S-Curve Soft Clip", [
        ".......###",
        "......#...",
        ".....#....",
        "....#.....",
        "....#.....",
        "...#......",
        "..#.......",
        "##........",
    ]),
    ("Dist 1: H-Clip", "Flat-Top Rail Clamp", [
        ".....#####",
        ".....#....",
        "....#.....",
        "....#.....",
        "....#.....",
        "....#.....",
        "...#......",
        "####......",
    ]),
    ("Dist 2: Rectif", "Full-Wave Folded V", [
        "#........#",
        "#........#",
        ".#......#.",
        ".#......#.",
        "..#....#..",
        "..#....#..",
        "...#..#...",
        "....##....",
    ]),
    ("Dist 3: SRR", "Stepped Staircase", [
        ".......###",
        ".......#..",
        ".....###..",
        ".....#....",
        "..####....",
        "..#.......",
        "###.......",
        "#.........",
    ]),
]


def encode_packed_10x8_frames(frames: list[tuple[str, str, list[str]]]) -> bytes:
    """Lossless 5-bit pack 10x8 CGRAM frames into 10 B/frame (5 B left char + 5 B right char)."""
    out = bytearray()
    for name, stage_name, rows in frames:
        assert len(rows) == 8, f"{name} {stage_name}: expected 8 rows"
        left40 = 0
        right40 = 0
        for r_idx, row in enumerate(rows):
            assert len(row) == 10 and set(row) <= {"#", "."}, f"{name} {stage_name}: invalid row {row!r}"
            lb = 0
            rb = 0
            for c in range(5):
                lb = (lb << 1) | (1 if row[c] == "#" else 0)
                rb = (rb << 1) | (1 if row[c + 5] == "#" else 0)
            left40 |= lb << (5 * r_idx)
            right40 |= rb << (5 * r_idx)
        out.extend(left40.to_bytes(5, "big"))
        out.extend(right40.to_bytes(5, "big"))
    return bytes(out)


def _resolve_osc_inc_path() -> Path:
    """Locate src/inc/osc_engine.inc in both CLI workspace and PyInstaller --onefile bundles."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        p = Path(meipass) / "src" / "inc" / "osc_engine.inc"
        if p.exists():
            return p
    return SCRIPT_DIR.parent / "src" / "inc" / "osc_engine.inc"


def parse_wt_recipes_from_osc_inc(osc_inc_path: Path | None = None) -> list[list[tuple[list[tuple[int, int]], int]]]:
    """Parse 5 banks x 4 frames of ([(k, amp16), ...], post_mode) directly from p_wt_recipes in osc_engine.inc."""
    path = osc_inc_path or _resolve_osc_inc_path()
    text = path.read_text(encoding="utf-8")
    m = re.search(r"^\s*p_wt_recipes:\s*$", text, re.MULTILINE)
    if not m:
        raise ValueError(f"p_wt_recipes label not found in {path}")
    words: list[int] = []
    for line in text[m.end() :].splitlines():
        code = line.split(";", 1)[0].strip()
        if not code:
            continue
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*:", code):
            break
        if code.lower().startswith("dc"):
            for tok in re.findall(r"\$([0-9a-fA-F]+)", code):
                words.append(int(tok, 16) & 0xFFFFFF)
    frames: list[tuple[list[tuple[int, int]], int]] = []
    cur: list[tuple[int, int]] = []
    for w in words:
        k = (w >> 16) & 0xFF
        amp16 = w & 0xFFFF
        if k == 0:
            frames.append((cur, amp16 & 0x03))
            cur = []
        else:
            cur.append((k, amp16))
    assert len(frames) == 20, f"Expected 20 wavetable frames in {path}, got {len(frames)}"
    return [frames[b * 4 : (b + 1) * 4] for b in range(5)]


def synthesize_wt_banks_q23(osc_inc_path: Path | None = None) -> list[list[list[int]]]:
    """Bit-accurate Q23 replica of boot_init_osc_tables + bio_wt_post_sub (Option W2, 5 banks x 4 frames x 256w)."""
    q_max, q_min, q_one = 0x7FFFFF, -0x800000, 0x800000

    def sat24(x: int) -> int:
        return q_max if x > q_max else (q_min if x < q_min else x)

    def qmul(a: int, b: int) -> int:
        return sat24((a * b + (1 << 22)) >> 23)

    def owf_fold_1(a: int) -> int:
        # Exact 56-bit DSP56367 accumulator arithmetic (no premature 24-bit clamp!)
        if a > 0x400000:
            return 0x800000 - a
        if a < -0x400000:
            return -0x800000 - a
        return a

    def fz_sat(a: int) -> int:
        x0 = sat24(a)
        x2 = qmul(x0, x0)
        x3 = qmul(x2, x0)
        return sat24(qmul(x0, 0x600000) + qmul(x0, 0x600000) - (x3 >> 1))

    sine_lut = [sat24(int(round(0.5 * math.sin(2.0 * math.pi * i / 1024.0) * q_one))) for i in range(1024)]
    recipes = parse_wt_recipes_from_osc_inc(osc_inc_path)
    banks: list[list[list[int]]] = []
    for bank in recipes:
        b_frames: list[list[int]] = []
        for terms, mode in bank:
            buf = [0] * 256
            for k, amp16 in terms:
                x0 = amp16 << 8
                if x0 >= 0x800000:
                    x0 -= 0x1000000
                for i in range(256):
                    y0 = sine_lut[(i * k * 4) & 1023]
                    buf[i] = sat24(buf[i] + qmul(x0, y0) + qmul(x0, y0))
            if mode == 1:
                for i in range(256):
                    a = buf[i]
                    a = owf_fold_1(owf_fold_1((a << 1) + a))
                    buf[i] = sat24(fz_sat(sat24(a << 1)) >> 1)
            elif mode in (2, 3):
                acc = 0
                w = q_max
                for i in range(256):
                    if mode == 2:
                        v = qmul(buf[i], w)
                        w = sat24(w - 0x008000)
                    else:
                        a = buf[i]
                        v = fz_sat(sat24((a << 1) + abs(a))) >> 1
                    buf[i] = v
                    acc += v >> 1
                dc = sat24(acc >> 7)
                for i in range(256):
                    buf[i] = sat24(buf[i] - dc)
            b_frames.append(buf)
        banks.append(b_frames)
    return banks


def generate_wt_glyph_frames(osc_inc_path: Path | None = None) -> list[tuple[str, str, list[str]]]:
    """Auto-generate the 25 10x8 HD44780 CGRAM wave glyphs for Waves 12..16 directly from osc_engine.inc."""
    wt_names = ("W12 WT:SYNC", "W13 WT:GROWL", "W14 WT:METAL", "W15 WT:MONST", "W16 WT:ACID")
    stages = (0.05, 0.275, 0.50, 0.725, 0.95)
    banks = synthesize_wt_banks_q23(osc_inc_path)
    out: list[tuple[str, str, list[str]]] = []
    for b_idx, frames in enumerate(banks):
        for s_idx, u in enumerate(stages):
            pos = 3.0 * u  # 0.75 * u * 4 (matches osc_wt_common)
            fi = min(2, int(pos))
            frac = pos - fi
            fA, fB = frames[fi], frames[fi + 1]
            cyc = [fA[i] + frac * (fB[i] - fA[i]) for i in range(256)]
            lo, hi = min(cyc), max(cyc)
            span = max(1.0, hi - lo)
            grid = [["." for _ in range(10)] for _ in range(8)]
            # Sample each of the 10 horizontal columns across its 25.6-sample slice (min..max envelope + connect!)
            col_ranges: list[tuple[int, int]] = []
            for c in range(10):
                i0 = int(c * 256 / 10)
                i1 = max(i0 + 1, int((c + 1) * 256 / 10))
                seg = cyc[i0:i1]
                # Map peak-to-peak inside column onto rows 0 (top/+max) .. 7 (bot/-min)
                y_top = 7 - int(round(7.0 * (max(seg) - lo) / span))
                y_bot = 7 - int(round(7.0 * (min(seg) - lo) / span))
                y_top = max(0, min(7, y_top))
                y_bot = max(0, min(7, y_bot))
                # Keep crisp 1-3 px vertical trace unless genuine high-frequency fold/sync excursion
                y_mid = 7 - int(round(7.0 * (cyc[(i0 + i1) // 2] - lo) / span))
                col_ranges.append((y_top, y_bot, max(0, min(7, y_mid))))
            for c in range(10):
                y_top, y_bot, y_mid = col_ranges[c]
                if y_bot - y_top <= 3:
                    for r in range(y_top, y_bot + 1):
                        grid[r][c] = "#"
                else:
                    # High-density column: mark peaks + center so ridges stay readable on 5x8 LCD
                    grid[y_top][c] = "#"
                    grid[y_mid][c] = "#"
                    grid[y_bot][c] = "#"
                if c > 0:
                    _, _, prev_m = col_ranges[c - 1]
                    for r in range(min(prev_m, y_mid), max(prev_m, y_mid) + 1):
                        if grid[r][c] == "." and abs(prev_m - y_mid) <= 2:
                            grid[r][c] = "#"
            out.append((wt_names[b_idx], f"S{s_idx} u={u:.3g}", ["".join(row) for row in grid]))
    assert len(out) == 25
    return out


def get_resolved_wave_glyph_frames(osc_inc_path: Path | None = None) -> list[tuple[str, str, list[str]]]:
    """Return all 85 10x8 Osc glyph frames with Waves 12..16 auto-generated from src/inc/osc_engine.inc."""
    assert len(WAVE_GLYPH_FRAMES) == 85
    return WAVE_GLYPH_FRAMES[:60] + generate_wt_glyph_frames(osc_inc_path)


def encode_wave_glyph_table() -> bytes:
    """Lossless 5-bit pack all 85 10x8 Osc frames into 850 bytes (Waves 12..16 auto-generated from DSP tables)."""
    frames = get_resolved_wave_glyph_frames()
    out = encode_packed_10x8_frames(frames)
    assert len(out) == 850
    return out


def encode_dist_curve_table() -> bytes:
    """Lossless 5-bit pack the 4 10x8 Distortion transfer curves into 40 bytes."""
    assert len(DIST_CURVE_FRAMES) == 4
    out = encode_packed_10x8_frames(DIST_CURVE_FRAMES)
    assert len(out) == 40
    return out


def format_wave_glyph_preview() -> str:
    """Render an ASCII preview grid of all 85 Osc wave glyphs + 4 Distortion transfer curves."""
    frames = get_resolved_wave_glyph_frames()
    lines: list[str] = []
    for w_idx in range(17):
        chunk = frames[w_idx * 5 : (w_idx + 1) * 5]
        lines.append(f"=== {chunk[0][0]} ===")
        lines.append("  ".join(f"{stage[:13]:<13}" for _, stage, _ in chunk))
        for r in range(8):
            lines.append("  ".join(f"{rows[r][:5]}|{rows[r][5:]}  " for _, _, rows in chunk))
        lines.append("")
    lines.append("=== Distortion Transfer Curves ===")
    lines.append("  ".join(f"{name[:13]:<13}" for name, _, _ in DIST_CURVE_FRAMES))
    for r in range(8):
        lines.append("  ".join(f"{rows[r][:5]}|{rows[r][5:]}  " for _, _, rows in DIST_CURVE_FRAMES))
    lines.append("")
    return "\n".join(lines)


class H8Asm:
    """Minimal byte-exact H8/300H assembler/linker for surgical display-only ROM caves."""

    def __init__(self, base: int, limit: int, name: str):
        self.base = base
        self.limit = limit
        self.name = name
        self.buf = bytearray()
        self.labels: dict[str, int] = {}
        self.fixups: list[tuple[int, str, int]] = []  # (offset, label, kind: 1=d8, 2=d16, 3=aa24, 4=imm32)

    def pc(self) -> int:
        return self.base + len(self.buf)

    def emit(self, *bs: int) -> None:
        self.buf.extend(bs)

    def mark(self, name: str) -> None:
        self.labels[name] = self.pc()

    def bcc8(self, op: int, target: str) -> None:
        self.emit(op)
        self.fixups.append((len(self.buf), target, 1))
        self.emit(0x00)

    def bcc16(self, cond_hi: int, target: str) -> None:
        self.emit(0x58, cond_hi)
        self.fixups.append((len(self.buf), target, 2))
        self.emit(0x00, 0x00)

    def bsr16(self, target: str) -> None:
        self.emit(0x5C, 0x00)
        self.fixups.append((len(self.buf), target, 2))
        self.emit(0x00, 0x00)

    def jmp24(self, target: str) -> None:
        self.emit(0x5A)
        self.fixups.append((len(self.buf), target, 3))
        self.emit(0x00, 0x00, 0x00)

    def jsr24(self, target: str) -> None:
        self.emit(0x5E)
        self.fixups.append((len(self.buf), target, 3))
        self.emit(0x00, 0x00, 0x00)

    def movl_imm(self, reg: int, target: str) -> None:
        self.emit(0x7A, reg & 7)
        self.fixups.append((len(self.buf), target, 4))
        self.emit(0, 0, 0, 0)

    def resolve(self, ext_syms: dict[str, int]) -> bytes:
        syms = {**ext_syms, **self.labels}
        for off, name, kind in self.fixups:
            tgt = syms[name]
            if kind == 1:
                disp = tgt - (self.base + off + 1)
                assert -128 <= disp <= 127 and (disp & 1) == 0, f"{self.name}: d8 overflow {name}: {disp}"
                self.buf[off] = disp & 0xFF
            elif kind == 2:
                disp = tgt - (self.base + off + 2)
                assert -32768 <= disp <= 32767 and (disp & 1) == 0, f"{self.name}: d16 overflow {name}: {disp}"
                self.buf[off : off + 2] = disp.to_bytes(2, "big", signed=True)
            elif kind == 3:
                self.buf[off : off + 3] = tgt.to_bytes(3, "big")
            elif kind == 4:
                self.buf[off : off + 4] = tgt.to_bytes(4, "big")
        assert len(self.buf) <= self.limit, f"{self.name}: OVERFLOW {len(self.buf)} > {self.limit}"
        assert self.base >= BOOTLOADER_SECTOR_END, f"{self.name}: violates bootloader protection!"
        return bytes(self.buf)


def build_stage2_ui_caves() -> dict[str, tuple[int, int, bytes]]:
    """Assemble and cross-link all Stage 2 (v1.4.4) H8/300H UI caves."""
    ext = {
        "HI08_PART_WR":  0x00011CBC,
        "PAN_MOD_START": 0x000141B0,
        "BANK0":         WAVE_GLYPH_BANK0_ADDR,
        "BANK1":         WAVE_GLYPH_BANK1_ADDR,
        "BANK2":         WAVE_GLYPH_BANK2_ADDR,
        "DIST_TBL":      STAGE2_CAVE6_ADDR,
        "STR_OPEN":      0x00013F1E,  # " OPEN\0" (6 B in C1 tail)
        "STR_CLR":       0x00013F24,  # "     \0" (6 B in C1 tail)
        "STR_ADSR":      0x00013F2A,  # "\x04\0"  (2 B in C1 tail)
        "STR_EMPTY":     0x00013F2B,  # "\0"      (shared null!)
        "STR_BYP":       0x00011C44,  # " BYP\0"  (5 B in C6 tail)
        "STR_OSC_CHAR":  STAGE2_CAVE11B_ADDR,  # "Osc  Character " (15 B in C11b)
        "STR_EQ_LCD":    STAGE5_EQ_LCD_STR_ADDR,  # "\xC9\x02\x03\x04\x00" (5 B in C3 tail)
    }

    # 0. Rev2Dist @ 0x13F42 (72 / 72 B): Compact 2-word Pan Spread (FX+0x20 -> 0x4DD/X:$0519) + Dst Type (0x4D0/X:$050C)
    rev2 = H8Asm(STAGE2_REV2_ADDR, WAVE_GLYPH_CODE_ADDR - STAGE2_REV2_ADDR, "Rev2Dist")
    rev2.emit(0x6E, 0x61, 0x00, 0x20)                                      # mov.b @(0x20, er6), r1h (Pan Spread 0..127, Init=0)
    rev2.emit(0x0C, 0x19, 0x10, 0x09, 0x0D, 0x19, 0x18, 0x11)              # r1l=v<<1; e1=r1; r1h=0 -> $000000..$7FFE00
    rev2.emit(0x79, 0x04, 0x04, 0xDD)                                      # mov.w #0x04DD, r4 (Part 1 = X:$0519)
    rev2.bsr16("HI08_PART_WR")
    rev2.emit(0x6E, 0x68, 0x00, 0x0B, 0xA8, 0x05)                          # r0l = min(DstType, 5)
    rev2.bcc8(0x43, "r_ok")
    rev2.emit(0xF8, 0x05)
    rev2.mark("r_ok")
    rev2.emit(0x10, 0x08, 0x17, 0x50, 0x17, 0x70)                          # er0 = type * 2
    rev2.emit(0x7A, 0x10, 0x00, 0x00, 0xDE, 0xF6, 0x69, 0x01, 0x10, 0x11)  # r1 = w7[type] << 1
    rev2.emit(0x6B, 0x28, 0x00, 0x01, 0x7A, 0x84, 0x52, 0x81)              # er1 = (w7<<1) * sample_rate
    rev2.emit(0x79, 0x01, 0x01, 0x00, 0x52, 0x91, 0x79, 0x04, 0x04, 0xD0)  # er1 = e1 << 8, r4 = 0x04D0
    rev2.bsr16("HI08_PART_WR")
    rev2.bcc16(0x00, "PAN_MOD_START")

    assert (rev2.pc() + 1) & ~1 == WAVE_GLYPH_CODE_ADDR

    # 1. C2+ @ 0x13F8A (550 / 550 B): Main 0x04B8E dispatcher + Osc 0..16 + Dist(BYP) + unpack_10x8 + proc_enter/finish
    c2 = H8Asm(WAVE_GLYPH_CODE_ADDR, WAVE_GLYPH_CAVE2_END - WAVE_GLYPH_CODE_ADDR, "C2_Mega")
    c2.mark("entry_04b8e")
    c2.emit(0x01, 0x00, 0x6D, 0xF0)                                        # push.l er0
    c2.emit(0x6A, 0x28, 0x00, 0x01, 0xD2, 0x88, 0xA8, 0x29)                # Synth Mode (@0x1D288 == 0x29)?
    c2.bcc16(0x60, "pass0")
    c2.emit(0x01, 0x00, 0x6D, 0xF1)                                        # push.l er1
    c2.emit(0x7A, 0x26, 0x00, 0x01, 0x90, 0x4D)                            # er6 == 0x0001904D?
    c2.bcc16(0x60, "pass1")
    c2.emit(0x01, 0x00, 0x6B, 0x21, 0x00, 0x01, 0xD2, 0x8C)                # er1 = active ctrl struct ptr
    c2.emit(0x6E, 0x18, 0x00, 0x10, 0xA8, 0x01)                            # ctrl_type == 0x01 (MIDI CC)?
    c2.bcc16(0x60, "pass1")

    # Osc 1/2/3 Character (PW): CC in {0x2D, 0x35, 0x3D} -> osc_idx in {0, 1, 2}
    c2.emit(0x6E, 0x18, 0x00, 0x17, 0x88, 0xD3, 0x0C, 0x80, 0xE0, 0x07)
    c2.bcc8(0x46, "s2_router")
    c2.emit(0x11, 0x08, 0x11, 0x08, 0x11, 0x08, 0xA8, 0x02)
    c2.bcc8(0x42, "s2_router")

    # Osc 1/2/3 Waves 0..16 lookup
    c2.emit(0x17, 0x50, 0x17, 0x70, 0x78, 0x00, 0x6A, 0x20, 0x00, 0x01, 0x85, 0xF6, 0xA0, 0x10)
    c2.bcc16(0x20, "pass1")
    c2.emit(0x6E, 0x18, 0x00, 0x19, 0xE8, 0x7F, 0x88, 0x10)
    c2.jsr24("shr5_r0l")
    c2.emit(0xA0, 0x08)
    c2.bcc8(0x44, "chk_b1")
    c2.movl_imm(1, "BANK0")
    c2.bcc8(0x40, "calc_ptr")
    c2.mark("chk_b1")
    c2.emit(0xA0, 0x0E)
    c2.bcc8(0x44, "use_b2")
    c2.emit(0x80, 0xF8)
    c2.movl_imm(1, "BANK1")
    c2.bcc8(0x40, "calc_ptr")
    c2.mark("use_b2")
    c2.emit(0x80, 0xF2)
    c2.movl_imm(1, "BANK2")

    c2.mark("calc_ptr")
    c2.emit(0x01, 0x00, 0x6D, 0xF2)
    c2.emit(0x0C, 0x0A, 0xF2, 0x05, 0x50, 0x22, 0x08, 0x8A, 0xF2, 0x0A, 0x50, 0x22)
    c2.emit(0x17, 0x72, 0x0F, 0x90, 0x0A, 0xA0, 0x01, 0x00, 0x6D, 0x72)
    c2.bsr16("unpack_10x8")
    c2.movl_imm(0, "STR_EMPTY")
    c2.bcc16(0x00, "append_2c_tag")

    # Stage 2 CC Router: r0l = CC, r0h = live_val (0..127)
    c2.mark("s2_router")
    c2.emit(0x6E, 0x18, 0x00, 0x17, 0x6E, 0x10, 0x00, 0x19, 0xE0, 0x7F)
    c2.emit(0xA8, 0x68)
    c2.bcc8(0x45, "s2_chk_dist")
    c2.emit(0xA8, 0x6A)
    c2.bcc8(0x43, "proc_enter")
    c2.emit(0xA8, 0x6C)
    c2.bcc8(0x45, "s2_pass")
    c2.emit(0xA8, 0x6F)
    c2.bcc8(0x43, "proc_enter")
    c2.emit(0xA8, 0x72)
    c2.bcc8(0x45, "s2_pass")
    c2.emit(0xA8, 0x75)
    c2.bcc8(0x43, "proc_enter")
    c2.mark("s2_pass")
    c2.bcc16(0x00, "pass1")

    # Shared procedural prologue: push er2..er5 + 24 B zeroed stack (CGRAM @ er5) -> Filter or ADSR
    c2.mark("proc_enter")
    c2.emit(0x01, 0x00, 0x6D, 0xF2, 0x01, 0x00, 0x6D, 0xF3, 0x01, 0x00, 0x6D, 0xF4, 0x01, 0x00, 0x6D, 0xF5)
    c2.emit(0x1A, 0xD5, 0xF9, 0x06)                                        # er5 = 0, push 6 x 4B = 24 B
    c2.mark("pe_z")
    c2.emit(0x01, 0x00, 0x6D, 0xF5, 0x1A, 0x09)
    c2.bcc8(0x46, "pe_z")
    c2.emit(0x0F, 0xF5)                                                    # er5 = sp (24 B CGRAM buf)
    c2.emit(0xA8, 0x6A)                                                    # CC <= 0x6A -> Filter, else ADSR
    c2.bcc8(0x42, "pe_adsr")
    c2.jmp24("do_filter")
    c2.mark("pe_adsr")
    c2.jmp24("do_adsr")

    c2.mark("s2_chk_dist")
    c2.emit(0xA8, 0x5A)                                                    # CC 90 = Distort Level
    c2.bcc8(0x47, "do_dist")
    c2.emit(0xA8, 0x5B)                                                    # CC 91 = Dist Mix
    c2.bcc8(0x46, "s2_pass")

    # Distortion handler (r0l = CC 90/91, r0h = live_val): BYP iff Distort Level==0 || Dist Mix==0
    c2.mark("do_dist")
    c2.emit(0xF9, 0x01, 0x0C, 0x00)                                        # r1l = 1 (BYP); live_val == 0?
    c2.bcc8(0x47, "d_byp")
    c2.emit(0xA8, 0x5B)                                                    # Turning Dist Mix (>0)?
    c2.bcc8(0x46, "d_cmix")
    c2.emit(0x6A, 0x28, 0x00, 0x01, 0x85, 0xD7)                            # Distort Level == 0 -> BYP
    c2.bcc8(0x47, "d_byp")
    c2.bcc8(0x40, "d_act")
    c2.mark("d_cmix")
    c2.emit(0x6A, 0x28, 0x00, 0x01, 0x85, 0xE1)                            # Turning Distort Level (>0): Dist Mix == 0 -> BYP
    c2.bcc8(0x47, "d_byp")
    c2.mark("d_act")
    c2.emit(0xF9, 0x00)                                                    # r1l = 0 (Active)
    c2.mark("d_byp")
    c2.emit(0x6A, 0x28, 0x00, 0x01, 0x86, 0x5B, 0xA8, 0x03)                # Dst Type (0..3; 4..5 -> 0 Tube)
    c2.bcc8(0x43, "d_tok")
    c2.emit(0xF8, 0x00)
    c2.mark("d_tok")
    c2.emit(0xF0, 0x0A, 0x50, 0x00, 0x17, 0x70)                            # er0 = type * 10
    c2.emit(0x7A, 0x10, *STAGE2_CAVE6_ADDR.to_bytes(4, "big"))             # add.l #DIST_TBL, er0
    c2.bcc8(0x55, "unpack_10x8")
    c2.movl_imm(0, "STR_CLR")
    c2.emit(0x0C, 0x99)
    c2.bcc8(0x47, "d_app")
    c2.movl_imm(0, "STR_BYP")
    c2.mark("d_app")
    c2.bcc16(0x00, "append_2c_tag")

    # Shared alignment-safe 5-bit unpacker (er0 = packed 10 B ptr -> CGRAM 0x02..0x03 + DDRAM restore)
    c2.mark("unpack_10x8")
    c2.emit(0x01, 0x00, 0x6D, 0xF1, 0x01, 0x00, 0x6D, 0xF2)
    c2.emit(0x01, 0x00, 0x6D, 0xF3, 0x01, 0x00, 0x6D, 0xF6)
    c2.emit(0xFE, 0x10, 0x5E, 0x00, 0x07, 0x4A, 0xF1, 0x02)
    c2.mark("u_char")
    c2.emit(0x6C, 0x0B, 0x6C, 0x02, 0x6C, 0x0A, 0x0D, 0x2A, 0x6C, 0x02, 0x6C, 0x0A, 0xF9, 0x08)
    c2.mark("u_row")
    c2.emit(0x0C, 0xAE, 0xEE, 0x1F, 0x5E, 0x00, 0x07, 0x52, 0xF3, 0x05)
    c2.mark("u_sh")
    c2.emit(0x11, 0x0B, 0x13, 0x32, 0x1A, 0x03)
    c2.bcc8(0x46, "u_sh")
    c2.emit(0x1A, 0x09)
    c2.bcc8(0x46, "u_row")
    c2.emit(0x1A, 0x01)
    c2.bcc8(0x46, "u_char")
    c2.emit(0x5E, 0x00, 0x6E, 0x60)
    c2.emit(0x01, 0x00, 0x6D, 0x76, 0x01, 0x00, 0x6D, 0x73)
    c2.emit(0x01, 0x00, 0x6D, 0x72, 0x01, 0x00, 0x6D, 0x71, 0x54, 0x70)

    # Shared CGRAM 0x02.. streamer (r1l bytes from @er5+) & procedural epilogue
    c2.mark("proc_finish")
    c2.bcc8(0x55, "pf_stream")
    c2.emit(0x5E, 0x00, 0x6E, 0x60)                                        # restore DDRAM Line 2
    c2.emit(0x7A, 0x17, 0x00, 0x00, 0x00, 0x18)                            # add.l #24, sp
    c2.emit(0x01, 0x00, 0x6D, 0x75, 0x01, 0x00, 0x6D, 0x74, 0x01, 0x00, 0x6D, 0x73, 0x01, 0x00, 0x6D, 0x72)

    # Append "  \x02\x03" (aligned 32-bit store @ 0x00019050) + NUL-terminated suffix @ er0 -> 0x00019054
    # Uses r6l as scratch byte (mov.b sets Z; adds #1 preserves CCR) and restores r6l=0x4D (er6==0x0001904D).
    c2.mark("append_2c_tag")
    c2.emit(0x7A, 0x01, 0x20, 0x20, 0x02, 0x03)
    c2.emit(0x01, 0x00, 0x6B, 0xA1, 0x00, 0x01, 0x90, 0x50)
    c2.emit(0x7A, 0x01, 0x00, 0x01, 0x90, 0x54)
    c2.mark("app_cp")
    c2.emit(0x6C, 0x0E, 0x68, 0x9E, 0x0B, 0x01)
    c2.bcc8(0x46, "app_cp")
    c2.emit(0xFE, 0x4D)
    c2.mark("pass1")
    c2.emit(0x01, 0x00, 0x6D, 0x71)
    c2.mark("pass0")
    c2.emit(0x01, 0x00, 0x6D, 0x70)
    c2.emit(0x5A, 0x00, 0x7B, 0x6C)

    # Shared CGRAM 0x02.. stream subroutine (16 B; only touches r6l) + Stage 5 Live 3-Band EQ curve epilogue (32 B)
    c2.mark("pf_stream")
    c2.emit(0xFE, 0x10, 0x5E, 0x00, 0x07, 0x4A)
    c2.mark("pf_lp")
    c2.emit(0x6C, 0x5E, 0x5E, 0x00, 0x07, 0x52, 0x1A, 0x09)
    c2.bcc8(0x46, "pf_lp")
    c2.emit(0x54, 0x70)
    c2.mark("eq_finish")
    c2.emit(0xF9, 0x18)                                                    # mov.b #24, r1l
    c2.bcc8(0x55, "pf_stream")                                             # stream 24 B @er5+ -> CGRAM 0x02..0x04
    c2.movl_imm(6, "STR_EQ_LCD")                                           # "\xC9\x02\x03\x04\x00" (Line 2 Col 9)
    c2.emit(0x5E, 0x00, 0x07, 0xA2)                                        # jsr @0x000007A2 (LCD_PRINT_STR)
    c2.emit(0x7A, 0x17, 0x00, 0x00, 0x00, 0x18)                            # add.l #24, sp
    c2.emit(0x01, 0x00, 0x6D, 0x75, 0x6D, 0x74, 0x6D, 0x73, 0x6D, 0x72, 0x54, 0x70)  # pop er5,r4,r3,r2; rts

    # 2. C4 @ 0x13C92 (120 / 124 B): draw_seg(r2h=x0, r2l=y0, r3h=x1, r3l=y1, er5=buf) + plot_vline
    c4 = H8Asm(STAGE2_CAVE4_SKIP + 4, STAGE2_CAVE4_END - (STAGE2_CAVE4_SKIP + 4), "C4_DrawSeg_Vline")
    c4.mark("draw_seg")
    c4.emit(0x01, 0x00, 0x6D, 0xF0, 0x01, 0x00, 0x6D, 0xF1, 0x01, 0x00, 0x6D, 0xF4)
    c4.emit(0x0C, 0x3C, 0x18, 0x2C, 0x0C, 0xA1, 0x0C, 0x24, 0xF9, 0x00)    # r4l=dx, r1h=y0, r4h=x0, r1l=0
    c4.mark("ds_lp")
    c4.emit(0x0C, 0xCC)
    c4.bcc8(0x46, "ds_c")
    c4.emit(0x0C, 0xB8)
    c4.bcc8(0x40, "ds_vl")
    c4.mark("ds_c")
    c4.emit(0x0C, 0xB8, 0x18, 0xA8)
    c4.bcc8(0x44, "ds_p")
    c4.emit(0x17, 0x88, 0x0C, 0x90, 0x50, 0x00, 0x51, 0xC0)
    c4.emit(0x0C, 0xA0, 0x18, 0x80, 0x0C, 0x08)
    c4.bcc8(0x40, "ds_vl")
    c4.mark("ds_p")
    c4.emit(0x0C, 0x90, 0x50, 0x00, 0x51, 0xC0, 0x08, 0xA8)
    c4.mark("ds_vl")
    c4.emit(0x6D, 0xF4, 0x0C, 0x8C)
    c4.bcc8(0x55, "plot_vline")
    c4.emit(0x6D, 0x74, 0x0C, 0x81, 0x0A, 0x04, 0x0A, 0x09, 0x1C, 0xC9)
    c4.bcc8(0x43, "ds_lp")
    c4.emit(0x01, 0x00, 0x6D, 0x74, 0x01, 0x00, 0x6D, 0x71, 0x01, 0x00, 0x6D, 0x70, 0x54, 0x70)

    c4.mark("plot_vline")
    c4.emit(0x6D, 0xF4)
    c4.jsr24("plot_px")
    c4.mark("pv_lp")
    c4.emit(0x1C, 0x1C)
    c4.bcc8(0x47, "pv_dn")
    c4.bcc8(0x44, "pv_dec")
    c4.emit(0x0A, 0x0C)
    c4.bcc8(0x40, "pv_go")
    c4.mark("pv_dec")
    c4.emit(0x1A, 0x0C)
    c4.mark("pv_go")
    c4.jsr24("plot_px")
    c4.bcc8(0x40, "pv_lp")
    c4.mark("pv_dn")
    c4.emit(0x6D, 0x74, 0x54, 0x70)

    # 3. C7 @ 0x0DDFA (66 / 72 B): plot_px(r4h=x, r4l=y, er5=buf) + shared shr5_r0l / shr4_r0l
    c7 = H8Asm(STAGE2_CAVE7_ADDR, 72, "C7_PlotPx_Shr")
    c7.mark("plot_px")
    c7.emit(0x01, 0x00, 0x6D, 0xF0, 0x6D, 0xF1)
    c7.emit(0x0C, 0x48, 0x17, 0x50, 0xF9, 0x05, 0x51, 0x90)
    c7.emit(0x10, 0x08, 0x10, 0x08, 0x10, 0x08, 0x08, 0xC8)
    c7.emit(0xF9, 0x10, 0x0C, 0x00)
    c7.bcc8(0x47, "px_m")
    c7.mark("px_sh")
    c7.emit(0x11, 0x09, 0x1A, 0x00)
    c7.bcc8(0x46, "px_sh")
    c7.mark("px_m")
    c7.emit(0x17, 0x50, 0x17, 0x70, 0x0A, 0xD0)
    c7.emit(0x68, 0x01, 0x14, 0x91, 0x68, 0x81)
    c7.emit(0x6D, 0x71, 0x01, 0x00, 0x6D, 0x70, 0x54, 0x70)
    c7.mark("shr5_r0l")
    c7.emit(0x11, 0x08)
    c7.mark("shr4_r0l")
    c7.emit(0x11, 0x08, 0x11, 0x08, 0x11, 0x08, 0x11, 0x08, 0x54, 0x70)

    # 4. C13 @ 0x1389C (168 / 172 B): Live 10x8 Procedural Filter Response (LP/BP/HP) + Wide-Open LP " OPEN"
    c13 = H8Asm(STAGE2_CAVE13_ADDR, 172, "C13_Filter")
    c13.mark("do_filter")
    c13.emit(0x7A, 0x03, 0x00, 0x01, 0x85, 0xA1)                           # er3 = 0x185A1 (Drive)
    c13.emit(0x6E, 0x32, 0x00, 0x03, 0x6E, 0x3A, 0x00, 0x01, 0x68, 0x34, 0x6E, 0x3B, 0x00, 0x61)
    c13.emit(0xA8, 0x69)
    c13.bcc8(0x46, "fc1")
    c13.emit(0x0C, 0x02)
    c13.mark("fc1")
    c13.emit(0xA8, 0x6A)
    c13.bcc8(0x46, "fc2")
    c13.emit(0x0C, 0x0A)
    c13.mark("fc2")
    c13.emit(0xA8, 0x68)
    c13.bcc8(0x46, "fc3")
    c13.emit(0x0C, 0x04)
    c13.mark("fc3")
    c13.emit(0xF9, 0x00, 0x0C, 0xBB)                                       # OPEN iff LP && Cut==127 && Res==0 && Drv==0
    c13.bcc8(0x46, "fno")
    c13.emit(0xA2, 0x7F)
    c13.bcc8(0x46, "fno")
    c13.emit(0x0C, 0xAA)
    c13.bcc8(0x46, "fno")
    c13.emit(0x0C, 0x44)
    c13.bcc8(0x46, "fno")
    c13.emit(0xF9, 0x01)
    c13.mark("fno")
    c13.emit(0xA2, 0x7F)
    c13.bcc8(0x46, "fsc")
    c13.emit(0xF2, 0x09)
    c13.bcc8(0x40, "fsr")
    c13.mark("fsc")
    c13.emit(0x11, 0x02, 0x11, 0x02, 0x11, 0x02, 0x11, 0x02, 0x0A, 0x02)
    c13.mark("fsr")
    c13.emit(0x0C, 0xA8)
    c13.jsr24("shr5_r0l")
    c13.emit(0x0C, 0x8A, 0xF4, 0x00)
    c13.mark("flp")
    c13.emit(0x0C, 0x48, 0x18, 0x28)
    c13.mark("flp_cont")
    c13.bcc8(0x46, "fnz")
    c13.emit(0xFC, 0x03, 0x18, 0xAC)
    c13.bcc8(0x40, "fpl")
    c13.mark("fnz")
    c13.bcc8(0x4B, "fng")
    c13.emit(0xAB, 0x02)
    c13.bcc8(0x47, "ffl")
    c13.bcc8(0x40, "fsl")
    c13.mark("fng")
    c13.emit(0x0C, 0xBB)
    c13.bcc8(0x47, "ffl")
    c13.emit(0x17, 0x88)
    c13.mark("fsl")
    c13.emit(0x10, 0x08, 0x88, 0x03, 0xA8, 0x07)
    c13.bcc8(0x43, "fcl")
    c13.emit(0xF8, 0x07)
    c13.mark("fcl")
    c13.emit(0x0C, 0x8C)
    c13.bcc8(0x40, "fpl")
    c13.mark("ffl")
    c13.emit(0xFC, 0x03)
    c13.mark("fpl")
    c13.emit(0x0C, 0x44)
    c13.bcc8(0x46, "fgo")
    c13.emit(0x0C, 0xC1)
    c13.mark("fgo")
    c13.jsr24("plot_vline")
    c13.emit(0x0C, 0xC1, 0x0A, 0x04, 0xA4, 0x0A)
    c13.bcc8(0x45, "flp")
    c13.movl_imm(0, "STR_CLR")
    c13.emit(0x0C, 0x99)
    c13.bcc8(0x47, "fdn")
    c13.movl_imm(0, "STR_OPEN")
    c13.mark("fdn")
    c13.emit(0xF9, 0x10)
    c13.jmp24("proc_finish")

    # 5. C9+ @ 0x0DF02 (144 / 144 B): Live 15x8 Procedural ADSR Contour (Env 1 & Env 2, CGRAM 0x02..0x04)
    c9 = H8Asm(STAGE2_CAVE9_ADDR, 144, "C9+_ADSR")
    c9.mark("do_adsr")
    c9.emit(0x7A, 0x01, 0x00, 0x01, 0x85, 0xB4)
    c9.emit(0x88, 0x94, 0xA8, 0x04)
    c9.bcc8(0x45, "ald")
    c9.emit(0x88, 0xFA, 0x0B, 0x91, 0x0B, 0x01)
    c9.mark("ald")
    c9.emit(0x6C, 0x14, 0x6C, 0x1C, 0x6C, 0x13, 0x6C, 0x1B, 0x0D, 0x31)
    c9.emit(0x0C, 0x88)
    c9.bcc8(0x46, "as1")
    c9.emit(0x0C, 0x04)
    c9.mark("as1")
    c9.emit(0x1A, 0x08)
    c9.bcc8(0x46, "as2")
    c9.emit(0x0C, 0x0C)
    c9.mark("as2")
    c9.emit(0x1A, 0x08)
    c9.bcc8(0x46, "as3")
    c9.emit(0x0C, 0x01)
    c9.mark("as3")
    c9.emit(0x1A, 0x08)
    c9.bcc8(0x46, "acv")
    c9.emit(0x0C, 0x09)
    c9.mark("acv")
    c9.emit(0x0C, 0x48)
    c9.jsr24("shr5_r0l")
    c9.emit(0x0C, 0x84)
    c9.emit(0x0C, 0xC8)
    c9.jsr24("shr5_r0l")
    c9.emit(0x08, 0x48, 0x0A, 0x08, 0x0C, 0x8C)
    c9.emit(0x0C, 0x18)
    c9.jsr24("shr4_r0l")
    c9.emit(0xF0, 0x07, 0x18, 0x80, 0x0C, 0x01)
    c9.emit(0x0C, 0x98)
    c9.jsr24("shr5_r0l")
    c9.emit(0x88, 0x0B, 0x0C, 0x89)
    c9.emit(0x79, 0x02, 0x00, 0x07, 0x0C, 0x43, 0xFB, 0x00)
    c9.bcc8(0x55, "ad_seg")
    c9.emit(0x0C, 0xC3, 0x0C, 0x1B)
    c9.bcc8(0x55, "ad_seg")
    c9.emit(0xF3, 0x0A)
    c9.bcc8(0x55, "ad_seg")
    c9.emit(0x0C, 0x93, 0xFB, 0x07)
    c9.bcc8(0x55, "ad_seg")
    c9.emit(0xF3, 0x0E)
    c9.bcc8(0x55, "ad_seg")
    c9.movl_imm(0, "STR_ADSR")
    c9.emit(0xF9, 0x18)
    c9.jmp24("proc_finish")
    c9.mark("ad_seg")
    c9.jsr24("draw_seg")
    c9.emit(0x0D, 0x32, 0x54, 0x70)

    # 6. C12 @ 0x14310 (90 / 96 B): Dynamic Line 1 "Osc 1/2/3 Character " Hook (strictly Synth Mode Osc 1..3 PW)
    c12 = H8Asm(STAGE2_CAVE12_ADDR, 96, "C12_Line1")
    c12.mark("line1_hook")
    c12.emit(0x6D, 0xF2, 0x6A, 0x2A, 0x00, 0x01, 0xD2, 0x88, 0xAA, 0x29)
    c12.bcc8(0x46, "l1p")
    c12.emit(0x6E, 0x0A, 0x00, 0x10, 0xAA, 0x01)
    c12.bcc8(0x46, "l1p")
    c12.emit(0x6E, 0x0A, 0x00, 0x17, 0x8A, 0xD3, 0x0C, 0xA2, 0xE2, 0x07)
    c12.bcc8(0x46, "l1p")
    c12.emit(0x11, 0x0A, 0x11, 0x0A, 0x11, 0x0A, 0xAA, 0x02)
    c12.bcc8(0x42, "l1p")
    c12.emit(0x01, 0x00, 0x6D, 0xF0, 0x6D, 0xF6)
    c12.movl_imm(0, "STR_OSC_CHAR")
    c12.emit(0xF9, 0x04, 0x5E, 0x00, 0x7B, 0x62)
    c12.emit(0x0C, 0xAE, 0x8E, 0x31, 0x5E, 0x00, 0x7B, 0x24)
    c12.emit(0xF9, 0x0B, 0x5E, 0x00, 0x7B, 0x62)
    c12.emit(0x6D, 0x76, 0x01, 0x00, 0x6D, 0x70, 0x6D, 0x72, 0x54, 0x70)
    c12.mark("l1p")
    c12.emit(0x6D, 0x72, 0x5A, 0x00, 0x7B, 0x62)

    blocks = (rev2, c2, c4, c7, c13, c9, c12)
    all_syms = dict(ext)
    for b in blocks:
        all_syms.update(b.labels)
    return {b.name: (b.base, b.limit, b.resolve(all_syms)) for b in blocks}, all_syms


def apply_wave_glyph_lcd_hook(rom: bytearray) -> dict[str, int]:
    """Apply Stage 2 (v1.4.4) + Stage 5 Rev2Dist/eq_finish display-only H8S Line 1 + Line 2 CGRAM UI hooks."""
    # Strict stock-ROM assertions before touching a single byte
    assert bytes(rom[LINE1_CHAR_HOOK_ADDR : LINE1_CHAR_HOOK_ADDR + 4]) == bytes([0x5C, 0x00, 0x31, 0x78]), (
        "Unexpected stock opcode at 0x049E6 (expected bsr 0x00007B62)"
    )
    assert bytes(rom[WAVE_GLYPH_HOOK_ADDR : WAVE_GLYPH_HOOK_ADDR + 4]) == bytes([0x5C, 0x00, 0x2F, 0xDA]), (
        "Unexpected stock opcode at 0x04B8E (expected bsr 0x00007B6C)"
    )
    assert bytes(rom[WAVE_GLYPH_CAVE1_SKIP : WAVE_GLYPH_CAVE1_SKIP + 8]) == bytes(
        [0x78, 0x60, 0x6A, 0x2B, 0x00, 0x00, 0x00, 0x15]
    ), "Unexpected stock bytes at bypassed Chorus/Phaser cave 0x13D8A"
    assert bytes(rom[WAVE_GLYPH_CAVE3_SKIP : WAVE_GLYPH_CAVE3_SKIP + 8]) == bytes(
        [0x1A, 0x91, 0x79, 0x04, 0x04, 0xA6, 0x5C, 0x00]
    ), "Unexpected stock bytes at bypassed Compressor cave 0x13AE2"
    assert bytes(rom[WAVE_GLYPH_CAVE5_SKIP : WAVE_GLYPH_CAVE5_SKIP + 8]) == bytes(
        [0x7A, 0x00, 0x00, 0x00, 0xDD, 0xFA, 0x7A, 0x02]
    ), "Unexpected stock bytes at bypassed 9-Block WT boot uploader cave 0x11B4C"
    assert bytes(rom[STAGE2_CAVE4_SKIP : STAGE2_CAVE4_SKIP + 8]) == bytes(
        [0x6A, 0x28, 0x00, 0x01, 0x7A, 0xB9, 0x47, 0x5E]
    ), "Unexpected stock bytes at bypassed EQ-MW cave C4 0x13C8E"
    assert bytes(rom[STAGE2_CAVE6_ADDR : STAGE2_CAVE6_ADDR + 8]) == bytes(
        [0x79, 0x04, 0x8C, 0x00, 0x5C, 0x00, 0x2F, 0x06]
    ), "Unexpected stock bytes at dead WT helper cave C6 0x11C1C"
    assert bytes(rom[STAGE2_CAVE7_ADDR : STAGE2_CAVE7_ADDR + 8]) == bytes(
        [0x04, 0x00, 0x00, 0x00, 0x27, 0x10, 0x00, 0x00]
    ), "Unexpected stock bytes at freed WT table cave C7 0x0DDFA"
    assert bytes(rom[STAGE2_CAVE13_ADDR : STAGE2_CAVE13_ADDR + 8]) == bytes(
        [0xF8, 0x00, 0x6A, 0xA8, 0x00, 0x01, 0x7A, 0x99]
    ), "Unexpected stock bytes at dead 0-XREF cave C13 0x1389C"
    assert bytes(rom[STAGE2_REV2_ADDR : STAGE2_REV2_ADDR + 8]) == bytes(
        [0x6A, 0x28, 0x00, 0x01, 0x7A, 0xB9, 0x47, 0x1C]
    ), "Unexpected stock bytes at Reverb sender 0x13F42"
    assert bytes(rom[STAGE2_CAVE11B_ADDR : STAGE2_CAVE11B_ADDR + 8]) == bytes(
        [0x6D, 0xF1, 0x18, 0x88, 0xF0, 0x80, 0x08, 0x08]
    ), "Unexpected stock bytes at freed isqrt cave C11b 0x1424C"
    assert bytes(rom[STAGE2_CAVE12_ADDR : STAGE2_CAVE12_ADDR + 8]) == bytes(
        [0x5C, 0x00, 0x05, 0x8C, 0x78, 0x00, 0x6A, 0xAD]
    ), "Unexpected stock bytes at dead 0-XREF cave C12 0x14310"

    # Extract 6x2B compact Reverb Type w7 table from stock 0x0DEF6..0x0DF6D BEFORE overwriting
    rev_compact = bytearray()
    for t in range(6):
        row = rom[STAGE2_REVTBL_ADDR + t * 20 : STAGE2_REVTBL_ADDR + (t + 1) * 20]
        rev_compact.extend([row[14], row[15]])
    assert len(rev_compact) == 12
    assert bytes(rev_compact) == bytes.fromhex("01F402BC03E804E206D609C4")

    table = encode_wave_glyph_table()
    bank0 = table[0:400]      # Waves 0..7   (40 frames x 10 B)
    bank1 = table[400:700]    # Waves 8..13  (30 frames x 10 B)
    bank2 = table[700:850]    # Waves 14..16 (15 frames x 10 B)
    dist_tbl = encode_dist_curve_table()  # 4 frames x 10 B = 40 B
    caves, stage2_syms = build_stage2_ui_caves()

    # C1 (0x13D8A): bra 0x00013F2C + Bank 0 (400 B) + Stage 2 literals (14 B) = 414/414 B
    c1_disp = WAVE_GLYPH_CAVE1_END - (WAVE_GLYPH_CAVE1_SKIP + 4)
    rom[WAVE_GLYPH_CAVE1_SKIP : WAVE_GLYPH_CAVE1_SKIP + 4] = bytes([0x58, 0x00]) + c1_disp.to_bytes(2, "big")
    rom[WAVE_GLYPH_BANK0_ADDR : WAVE_GLYPH_BANK0_ADDR + 400] = bank0
    c1_lits = b" OPEN\x00     \x00\x04\x00"
    assert len(c1_lits) == 14 and 0x13F1E + len(c1_lits) == WAVE_GLYPH_CAVE1_END
    rom[0x13F1E : 0x13F1E + len(c1_lits)] = c1_lits

    # C3 (0x13AE2): bra 0x00013C1C + Bank 1 (300 B) + Stage 5 EQ LCD string (5 B @ 0x13C12) = 305/310 B
    c3_disp = WAVE_GLYPH_CAVE3_END - (WAVE_GLYPH_CAVE3_SKIP + 4)
    rom[WAVE_GLYPH_CAVE3_SKIP : WAVE_GLYPH_CAVE3_SKIP + 4] = bytes([0x58, 0x00]) + c3_disp.to_bytes(2, "big")
    rom[WAVE_GLYPH_BANK1_ADDR : WAVE_GLYPH_BANK1_ADDR + 300] = bank1
    eq_lcd_str = b"\xc9\x02\x03\x04\x00"
    rom[STAGE5_EQ_LCD_STR_ADDR : STAGE5_EQ_LCD_STR_ADDR + len(eq_lcd_str)] = eq_lcd_str

    # C5 (0x11B4C): bra 0x00011BEE + Bank 2 (150/158 B)
    c5_disp = WAVE_GLYPH_CAVE5_END - (WAVE_GLYPH_CAVE5_SKIP + 4)
    rom[WAVE_GLYPH_CAVE5_SKIP : WAVE_GLYPH_CAVE5_SKIP + 4] = bytes([0x58, 0x00]) + c5_disp.to_bytes(2, "big")
    rom[WAVE_GLYPH_BANK2_ADDR : WAVE_GLYPH_BANK2_ADDR + 150] = bank2

    # C4 (0x13C8E): bra 0x00013D0E + draw_seg/plot_vline
    c4_disp = STAGE2_CAVE4_END - (STAGE2_CAVE4_SKIP + 4)
    rom[STAGE2_CAVE4_SKIP : STAGE2_CAVE4_SKIP + 4] = bytes([0x58, 0x00]) + c4_disp.to_bytes(2, "big")

    # C6 (0x11C1C): 4 Dist curves (40 B) + " BYP\0" (5 B) = 45/46 B
    rom[STAGE2_CAVE6_ADDR : STAGE2_CAVE6_ADDR + 40] = dist_tbl
    rom[0x11C44:0x11C49] = b" BYP\x00"

    # Compact Reverb Type w7 table (0x0DEF6..0x0DF01, 12 B) + C11b ("Osc  Character ", 15/26 B)
    rom[STAGE2_REVTBL_ADDR : STAGE2_REVTBL_ADDR + 12] = rev_compact
    osc_char_str = b"Osc  Character "
    assert len(osc_char_str) == 15
    rom[STAGE2_CAVE11B_ADDR : STAGE2_CAVE11B_ADDR + 15] = osc_char_str

    # Write all assembled Stage 2 H8/300H code caves
    for name, (base, limit, payload) in caves.items():
        rom[base : base + len(payload)] = payload

    # Hook Line 1 (0x049E6 -> jsr @0x00014310) & Line 2 (0x04B8E -> jsr @0x00013F8A)
    rom[LINE1_CHAR_HOOK_ADDR : LINE1_CHAR_HOOK_ADDR + 4] = bytes([0x5E]) + STAGE2_CAVE12_ADDR.to_bytes(3, "big")
    rom[WAVE_GLYPH_HOOK_ADDR : WAVE_GLYPH_HOOK_ADDR + 4] = bytes([0x5E]) + WAVE_GLYPH_CODE_ADDR.to_bytes(3, "big")

    summary = ", ".join(f"{n}@0x{b:05X}[{len(p)}/{l}B]" for n, (b, l, p) in caves.items())
    print(f"Applied Stage 2 display-only H8S UI hooks (Line1 0x{LINE1_CHAR_HOOK_ADDR:05X}, Line2 0x{WAVE_GLYPH_HOOK_ADDR:05X}): {summary}")
    return stage2_syms


# Stage 3 (v1.4.5): True 2-Page Distortion FX Menu + Automatic Physical Menu LED Indicator (Option C + Dedicated Strings)
#   - Dedicated Distortion strings in orphaned dead Comp4 cave (0x0AA70..0x0AA87, 24 B, 0 external XREFs):
#       0x0AA70: "Dst Type:\0" (10 B), 0x0AA7A: "Dist Mix    :\0" (14 B)
#   - Page 1 Quick-Edit (0x0AAFE..0x0AB23, Menu LED OFF, updated in-place):
#       Line 1: Dst Type (FX+0x0B -> X:$050C, pos=0x0900, draw=0xA6F8, knob=0xA716)
#       Line 2: Dist Mix (FX+0x0A -> X:$04FE, pos=0x0D01, draw=0xB086, knob=0xAF44)
#       next_page (0x0AB02) -> 0xAB3C (populates @0x00017C98 via 0x0A578 -> enables FX MENU button & Menu LED @0x0000B28E)
#   - Page 2 Menu (0x0AB3C..0x0AB6F = 52/62 B in 0-XREF NotAvail cave 0x0AB3C..0x0AB79, Menu LED ON):
#       Line 1: Compensation (0x0AAE2, FX+0x2B -> X:$04ED, pos=0x0D00, draw=0xB06E, knob=0xAF44)
#       Line 2: Output Level (0x0AAF0, FX+0x2C -> X:$04F1, pos=0x0D01, draw=0xB0BA, knob=0xAB32)
#       on_enter @ 0x0AB62 (14 B): bsr 0x0000A3D8 (saves @0x17CA2 so Distort Level knob returns to Page 2!)
#                                  mov.l #0x0000AB50, er6; bra 0x0000A5F2
STAGE3_DIST_STR_ADDR = 0x0AA70
STAGE3_DIST_P1_DESC = 0x0AAFE
STAGE3_DIST_P2_DESC = 0x0AB3C
STAGE3_DIST_P2_CFG = 0x0AB50
STAGE3_DIST_P2_ENTER = 0x0AB62


def apply_distortion_menu_page2(rom: bytearray) -> None:
    """Apply Stage 3 (v1.4.5) True 2-Page Distortion FX Menu (Option C + Dedicated Strings, 0 H8S logic hooks)."""
    # Strict stock-ROM assertions before touching a single byte
    assert bytes(rom[STAGE3_DIST_STR_ADDR : STAGE3_DIST_STR_ADDR + 12]) == bytes(
        [0xAA, 0x2C, 0x00, 0x00, 0xAA, 0x98, 0x75, 0xC8, 0x00, 0x00, 0x66, 0x58]
    ), "Unexpected stock bytes in orphaned Comp4 cave 0x0AA70..0x0AA7B"
    assert bytes(rom[STAGE3_DIST_P1_DESC : STAGE3_DIST_P1_DESC + 38]) == bytes.fromhex(
        "AAE2 AABC 0000 AB28 0000 0000 6658 AAF0 0000 0000 "
        "00000000 2B 2C 0D00 0D01 B06E B0BA AF44 AB32"
    ), "Unexpected stock bytes in Distortion Edit descriptor 0x0AAFE..0x0AB23"
    assert bytes(rom[STAGE3_DIST_P2_DESC : STAGE3_DIST_P2_DESC + 14]) == b"Not Available\x00", (
        "Unexpected stock string in dead NotAvail cave 0x0AB3C"
    )
    assert bytes(rom[0x0AB4A : 0x0AB7A]) == bytes.fromhex(
        "AB3C 0000 0000 AB70 0000 0000 6658 0000 0000 0000 "
        "00000000 00 00 0D00 0D01 A5AC A5AC A5AC A5AC "
        "7A06 0000 AB5E 5800 FA78"
    ), "Unexpected stock bytes in dead NotAvail descriptor 0x0AB4A..0x0AB79"

    # 1. Dedicated Distortion strings at 0x0AA70..0x0AA87 (24 B in orphaned Comp4 cave)
    dist_strs = b"Dst Type:\x00Dist Mix    :\x00"
    assert len(dist_strs) == 24
    str_dst_type = STAGE3_DIST_STR_ADDR          # 0x0AA70
    str_dist_mix = STAGE3_DIST_STR_ADDR + 10     # 0x0AA7A
    rom[STAGE3_DIST_STR_ADDR : STAGE3_DIST_STR_ADDR + len(dist_strs)] = dist_strs

    # 2. Distortion Page 1 Quick-Edit (0x0AAFE..0x0AB23, Menu LED OFF): Dst Type + Dist Mix, next -> 0xAB3C
    p1_desc = b"".join(
        w.to_bytes(2, "big")
        for w in (
            str_dst_type,        # +0x00 line1_str ("Dst Type:")
            0xAABC,              # +0x02 prev_page (Distort Level)
            STAGE3_DIST_P2_DESC, # +0x04 next_page -> Page 2 Menu (0xAB3C -> @0x17C98!)
            0xAB28,              # +0x06 on_enter_fn (unchanged: mov.l #0xAB12, er6; bra 0xA5F2)
            0x0000,              # +0x08 on_page_btn_fn (0 = Quick-Edit, matches Delay/Chorus/Comp)
            0x0000,              # +0x0A
            0x6658,              # +0x0C on_save_fn
            str_dist_mix,        # +0x0E line2_str ("Dist Mix    :")
            0x0000,              # +0x10
            0x0000,              # +0x12
        )
    )
    p1_cfg = (
        bytes(4)                 # +0x00 runtime FX base ptr (populated by 0x0A5FA)
        + bytes([0x0B, 0x0A])    # +0x04 fx_off1=0x0B (Dst Type), +0x05 fx_off2=0x0A (Dist Mix)
        + b"".join(
            w.to_bytes(2, "big")
            for w in (
                0x0900,          # +0x06 pos1 (row 0, col 9)
                0x0D01,          # +0x08 pos2 (row 1, col 13)
                0xA6F8,          # +0x0A draw1 (Dst Type enum drawer)
                0xB086,          # +0x0C draw2 (Line 2 unsigned 0..127 drawer)
                0xA716,          # +0x0E knob1 (Dst Type 0..5 scaler + redraw)
                0xAF44,          # +0x10 knob2 (unsigned 0..127 writer + redraw)
            )
        )
    )
    assert len(p1_desc) == 20 and len(p1_cfg) == 18
    rom[STAGE3_DIST_P1_DESC : STAGE3_DIST_P1_DESC + 38] = p1_desc + p1_cfg

    # 3. Distortion Page 2 Menu (0x0AB3C..0x0AB6F, 52/62 B in NotAvail cave, Menu LED ON): Compensation + Output Level
    p2_desc = b"".join(
        w.to_bytes(2, "big")
        for w in (
            0xAAE2,              # +0x00 line1_str ("Compensation:")
            0x0000,              # +0x02 prev_page (NULL, matches Delay Menu 0xA61C)
            0x0000,              # +0x04 next_page (NULL, 1 Menu page)
            STAGE3_DIST_P2_ENTER,# +0x06 on_enter_fn (0xAB62)
            0x75C8,              # +0x08 on_page_btn_fn (standard Menu handler)
            0x0000,              # +0x0A
            0x6658,              # +0x0C on_save_fn
            0xAAF0,              # +0x0E line2_str ("Output Level:")
            0x0000,              # +0x10
            0x0000,              # +0x12
        )
    )
    p2_cfg = (
        bytes(4)                 # +0x00 runtime FX base ptr (populated by 0x0A5FA)
        + bytes([0x2B, 0x2C])    # +0x04 fx_off1=0x2B (Compensation), +0x05 fx_off2=0x2C (Output Level)
        + b"".join(
            w.to_bytes(2, "big")
            for w in (
                0x0D00,          # +0x06 pos1 (row 0, col 13)
                0x0D01,          # +0x08 pos2 (row 1, col 13)
                0xB06E,          # +0x0A draw1 (Line 1 unsigned 0..127 drawer)
                0xB0BA,          # +0x0C draw2 (Line 2 signed -12..+12 drawer)
                0xAF44,          # +0x0E knob1 (Compensation 0..127 writer + redraw)
                0xAB32,          # +0x10 knob2 (Output Level -12..+12 scaler via 0xAB24 + redraw)
            )
        )
    )
    p2_enter = H8Asm(STAGE3_DIST_P2_ENTER, 14, "Stage3_DistP2_Enter")
    p2_enter.bsr16("SAVE_MENU_SCREEN")            # bsr 0x0000A3D8 (returns to Page 2 after Distort Level knob)
    p2_enter.movl_imm(6, "DIST_P2_CFG")           # mov.l #0x0000AB50, er6
    p2_enter.bcc16(0x00, "FX_EDIT_ENTER")         # bra 0x0000A5F2
    p2_code = p2_enter.resolve({
        "SAVE_MENU_SCREEN": 0x0000A3D8,
        "DIST_P2_CFG":      STAGE3_DIST_P2_CFG,
        "FX_EDIT_ENTER":    0x0000A5F2,
    })
    assert len(p2_desc) == 20 and len(p2_cfg) == 18 and len(p2_code) == 14
    rom[STAGE3_DIST_P2_DESC : STAGE3_DIST_P2_DESC + 52] = p2_desc + p2_cfg + p2_code

    print(
        f"Applied Stage 3 True 2-Page Distortion FX Menu (P1@0x{STAGE3_DIST_P1_DESC:05X}: Dst Type/Dist Mix, "
        f"P2@0x{STAGE3_DIST_P2_DESC:05X}[52/62B]: Compensation/Output Level, Str@0x{STAGE3_DIST_STR_ADDR:05X}[24B])"
    )


# Stage 4 (v1.4.6) + Stage 5 (v1.4.7) + v1.5.1 Polish:
#   - Live Idle-Screen Telemetry (12.5 Hz, CGRAM 0x05, 0x06, 0x08; CGRAM 0x07 FREED!):
#       * Left-shifted Line 1 Cols 6..8 -> "X-OS  [C][V][!]    000":
#           - Col 6 (DDRAM 0x86): 1-cell Vertical CPU Meter (CGRAM 0x06, Y_CPU_LOAD_LAST Y:$053C,
#             0..8 levels, bottom-to-top rows 7..1 solid + top ~10% ceiling row 0 '#.#.#' 0x15)
#           - Col 7 (DDRAM 0x87): Active Voice Stack Meter (CGRAM 0x05, 0..8 voices from 0x17AF4 stride 0x12)
#           - Col 8 (DDRAM 0x88): Pop-Up Lightning Bolt (CGRAM 0x08 / ' ', 400 ms hold on steal or >$5200 guard)
#   - Synth-Mode FX Workflow & EQ Page 2:
#       * Boot & Synth-Mode entry (@0x1D288 == 0x29) defaults to Part 1 (Synth) + Distortion (4) with both LEDs ON
#       * FX 1/2 & 1+2 buttons locked to Part 1 in Synth Mode; FX Up/Down (0x0BA9A) toggles 4 (Dist) <-> 5 (EQ)
#       * EQ Page 2 (0x0A9D6, Menu LED ON): Line 1 "Pan Spread  :" (FX+0x20 -> X:$0519, Init=0) / Line 2 "Output Level:" (+0x2C)
#       * Live 15x8 3-Band EQ Curve (CGRAM 0x02..0x04) on EQ Page 1 (Treble/Bass) & Mid Range (signed -64..+63!)
#   - Custom 20x16 X-OS Pixel Boot Logo (0x088FC inside boot-once 0x087FE, strictly >= 0x04000, ~0.9s hold)
STAGE4_BOOT_FX_ADDR = 0x0A414    # 20 B in-place dead init inside 0x0A3FE
STAGE5_DELAY_STR_ADDR = 0x0A602  # 26 B (0x0A602..0x0A61B, unreachable Delay_P2 strings -> eq_mid_enter)
STAGE4_DELAY_P2_ADDR = 0x0A61C   # 94 B (0x0A61C..0x0A679, bypassed Delay Menu P2 -> HI08 poll + guard + CPU lvl)
STAGE5_CHOR_MEGA_ADDR = 0x0A770  # 278 B (0x0A770..0x0A885, unlinked Chor_P1+P2+P3 -> Battery + VoiceStack + EQ Curve)
STAGE5_COMP_MEGA_ADDR = 0x0A934  # 316 B (0x0A934..0x0AA6F, unlinked Comp_P1+P2+P2b+Comp3 -> S4 + EQ_P2 + FX45 + BootDist)
STAGE4_COMP4_ADDR = 0x0AA88      # 36 B (0x0AA88..0x0AAAB, orphaned Comp4 tail -> FX 1/2 & 1+2 guards + pop_tail/c3_exit)
STAGE4_NOTAVAIL_ADDR = 0x0AB70   # 10 B (0x0AB70..0x0AB79, orphaned NotAvail tail -> Voice-Steal Latch Stub)
STAGE4_C5_TAIL_ADDR = 0x11BE6    #  8 B (0x11BE6..0x11BED, Stage 2 C5 spare tail -> 8 B Bolt sprite)
STAGE4_C8_ADDR = 0x14EFA         # 50 B (0x14EFA..0x14F2B, freed via 0x14EB8 -> nop; Telemetry Entry + Guard 1..3)
STAGE4_STEAL_HOOK_ADDR = 0x14748 # Stock: bsr 0x00011C62 (5C 00 D5 16)
STAGE4_TICK_HOOK_ADDR = 0x17134  # Stock: bsr 0x00014266 (5C 00 D1 2E, 16 ms = 62.5 Hz heartbeat)
STAGE5_FX_SEL_HOOK_ADDR = 0x0BA9A  # Stock: bsr 0x0000B86E (5C 00 FD D0, FX Select Up/Down)
STAGE4_BOLT_SPRITE = bytes([0x06, 0x0C, 0x1E, 0x06, 0x0C, 0x18, 0x10, 0x00])  # Option S1: Lightning Bolt


def build_stage4_and_stage5_caves(stage2_syms: dict[str, int]) -> tuple[dict[str, tuple[int, int, bytes]], dict[str, int]]:
    """Assemble and cross-link all Stage 4 + Stage 5 H8/300H caves."""
    ext = {
        "ORIG_14266":     0x00014266,
        "ORIG_11C62":     0x00011C62,
        "ORIG_B86E":      0x0000B86E,
        "ORIG_B8A8":      0x0000B8A8,
        "ORIG_B9BC":      0x0000B9BC,
        "ORIG_B9EE":      0x0000B9EE,
        "ORIG_34C0":      0x000034C0,
        "ORIG_A45E":      0x0000A45E,
        "ORIG_A578":      0x0000A578,
        "ORIG_A5F2":      0x0000A5F2,
        "ORIG_A3D8":      0x0000A3D8,
        "ORIG_AB9A":      0x0000AB9A,
        "ORIG_AE70":      0x0000AE70,
        "ORIG_AF4A":      0x0000AF4A,
        "ORIG_AF5E":      0x0000AF5E,
        "ORIG_B0BA":      0x0000B0BA,
        "ORIG_B0F2":      0x0000B0F2,
        "ORIG_B10C":      0x0000B10C,
        "FX_CH_APPLY":    0x0000A428,
        "HI08_READ_Y":    0x00014BD2,
        "LCD_CGRAM_ADDR": 0x0000074A,
        "LCD_CGRAM_DATA": 0x00000752,
        "LCD_WRITE":      0x00000760,
        "LCD_PRINT_STR":  0x000007A2,
        "SPRITE_BOLT":    STAGE4_C5_TAIL_ADDR,
        "BOOT_TILES":     STAGE5_BOOT_TILES_ADDR,
        "BOOT_STR":       STAGE5_BOOT_STR_ADDR,
        "DRAW_SEG":       stage2_syms["draw_seg"],
        "SHR4_R0L":       stage2_syms["shr4_r0l"],
        "EQ_FINISH":      stage2_syms["eq_finish"],
    }

    # 1. Boot/Template-Switch Synth FX Default (0x0A414..0x0A427, 20 / 20 B in-place)
    boot_fx = H8Asm(STAGE4_BOOT_FX_ADDR, 20, "S4_BootFX")
    boot_fx.emit(0x6A, 0x28, 0x00, 0x01, 0xD2, 0x88)      # mov.b @0x0001D288, r0l
    boot_fx.emit(0xA8, 0x29)                              # cmp.b #0x29, r0l (Synth Mode?)
    boot_fx.bcc8(0x46, "FX_CH_APPLY")                     # bne   0x0A428 (non-Synth -> 100% stock)
    boot_fx.emit(0xF8, 0x01, 0x68, 0x98)                  # @0x1B2B0 = 1 (Part 1 Synth FX)
    boot_fx.emit(0xF8, 0x04)                              # r0l = 4 (Distortion)
    boot_fx.bcc16(0x00, "boot_fx_dist")                   # bra   boot_fx_dist

    # 2. NotAvail tail (0x0AB70..0x0AB79, 10 / 10 B): Voice-Steal Latch Stub (hooked at 0x14748)
    steal = H8Asm(STAGE4_NOTAVAIL_ADDR, 10, "S4_StealLatch")
    steal.mark("steal_latch")
    steal.emit(0xF8, 0x05)                                # mov.b #0x5, r0l (5 x 80ms = 400 ms sticky hold)
    steal.emit(0x6A, 0x88, 0xF4, 0x09)                    # mov.b r0l, @0xFFF409:16
    steal.jmp24("ORIG_11C62")                             # jmp   @0x00011C62

    # 3. Comp4 tail (0x0AA88..0x0AAAB, 36 / 36 B): FX 1/2 & 1+2 Synth-Mode Guards + Shared Exit Tail
    comp4 = H8Asm(STAGE4_COMP4_ADDR, 36, "S4_BtnGuard_Exit")
    comp4.mark("fx_btn12_guard")                          # @ 0x0AA88 (dispatched from 0x0B406)
    comp4.bcc8(0x55, "fx_chk_synth")
    comp4.bcc8(0x47, "fx_btn_rts")
    comp4.jmp24("ORIG_B9BC")
    comp4.mark("fx_btn_both_guard")                       # @ 0x0AA90 (dispatched from 0x0B40C)
    comp4.bcc8(0x55, "fx_chk_synth")
    comp4.bcc8(0x47, "fx_btn_rts")
    comp4.jmp24("ORIG_B9EE")
    comp4.mark("fx_chk_synth")
    comp4.emit(0x6A, 0x28, 0x00, 0x01, 0xD2, 0x88)
    comp4.emit(0xA8, 0x29)
    comp4.mark("fx_btn_rts")
    comp4.emit(0x54, 0x70)
    comp4.mark("pop_tail")                                # @ 0x0AAA2 (10 B: pop er1; pop er0; rts)
    comp4.emit(0x01, 0x00, 0x6D, 0x71)
    comp4.mark("c3_exit")                                 # @ 0x0AAA6
    comp4.emit(0x01, 0x00, 0x6D, 0x70, 0x54, 0x70)

    # 4. C8 (0x14EFA..0x14F2B, 48 / 50 B): Telemetry Tick Entry (hooked at 0x17134) + Idle Guard Checks 1..3
    c8 = H8Asm(STAGE4_C8_ADDR, 50, "S4_C8_Guard")
    c8.mark("telem_entry")
    c8.jsr24("ORIG_14266")
    c8.emit(0x01, 0x00, 0x6D, 0xF0)
    c8.emit(0x6A, 0x28, 0x00, 0x01, 0xF2, 0x93)
    c8.bcc8(0x47, "c8_not_idle")
    c8.emit(0x01, 0x00, 0x6B, 0x20, 0x00, 0x01, 0x90, 0xD8)
    c8.emit(0x7A, 0x20, 0x00, 0x00, 0x4E, 0xC8)
    c8.bcc8(0x46, "c8_not_idle")
    c8.emit(0x6A, 0x28, 0x00, 0x01, 0x91, 0x10)
    c8.bcc8(0x46, "c8_not_idle")
    c8.jmp24("telem_guard2")
    c8.mark("c8_not_idle")
    c8.jmp24("telem_not_idle")

    # 5. Delay_P2 (0x0A61C..0x0A679, 94 / 94 B): HI08 Y:$053C Poll + Guard >$5C00 + CPU Level (0..8) + Cache Check
    dp2 = H8Asm(STAGE4_DELAY_P2_ADDR, 94, "S4_DelayP2_Poll")
    dp2.mark("poll_draw")
    dp2.emit(0x01, 0x00, 0x6D, 0xF1, 0x6D, 0xF2)
    dp2.emit(0x6D, 0xF4, 0x01, 0x00, 0x6D, 0xF5, 0x6D, 0xF6)
    dp2.emit(0x79, 0x04, 0x85, 0x3C)
    dp2.jsr24("HI08_READ_Y")
    dp2.emit(0x0C, 0xC0, 0x0C, 0x44)
    dp2.bcc8(0x47, "no_hi24")
    dp2.emit(0x79, 0x00, 0xFF, 0xFF)
    dp2.mark("no_hi24")
    dp2.emit(0x79, 0x20, 0x5C, 0x00)                      # Sync with v1.7.0 BLK_GUARD_T1 ($5C00 ~81%)
    dp2.bcc8(0x43, "no_guard")
    dp2.emit(0xF9, 0x05, 0x6A, 0x89, 0xF4, 0x09)
    dp2.mark("no_guard")
    dp2.emit(0x0C, 0x08, 0x17, 0x50)
    dp2.emit(0xF9, 0x0D, 0x51, 0x90)                      # r0l = r0h / 13 (0..8; lvl 8 >= $6800 = top ~10%!)
    dp2.emit(0xA8, 0x08)
    dp2.bcc8(0x43, "lvl_ok")
    dp2.emit(0xF8, 0x08)
    dp2.mark("lvl_ok")
    dp2.emit(0x0A, 0x08)                                  # cache value = lvl + 1 (1..9; 0 = dirty)
    dp2.emit(0x6A, 0x09, 0xF4, 0x0A, 0x1C, 0x89)
    dp2.bcc16(0x70, "voice_stack_upd")                    # CPU unchanged -> still update Voice Stack!
    dp2.emit(0x6A, 0x88, 0xF4, 0x0A)
    dp2.emit(0x1A, 0x08)                                  # restore r0l = lvl (0..8)
    dp2.emit(0x0C, 0x99)
    dp2.bcc8(0x46, "go_cpu")
    dp2.emit(0xFE, 0x00)
    dp2.jsr24("LCD_CGRAM_ADDR")
    dp2.bsr16("bolt_upload")
    dp2.mark("go_cpu")
    dp2.bcc16(0x00, "cpu_cgram")

    # 6. Delay_P2_Str (0x0A602..0x0A61B, 26 / 26 B, < 0x10000): EQ Mid Range Signed (-64..+63) + Live 3-Band EQ Curve
    dstr = H8Asm(STAGE5_DELAY_STR_ADDR, 26, "S5_EqMidEnter")
    dstr.mark("eq_mid_enter")
    dstr.bsr16("ORIG_AB9A")                               # sets @1D296=fx+0x32, @1D290=0x0D01, @17CB1=0, @17C94/98
    dstr.movl_imm(6, "eq_mid_knob")                       # signed -64..+63 knob + live EQ curve
    dstr.emit(0x01, 0x00, 0x6B, 0xA6, 0x00, 0x01, 0x7C, 0xAA)
    dstr.bsr16("ORIG_AE70")                               # draw signed -64..+63 at 0x0D01
    dstr.bcc16(0x00, "draw_eq_curve")                     # render 15x8 3-band EQ curve at Line 2 Cols 9..11

    # 7. Chor_Mega (0x0A770..0x0A885, 242 / 278 B, 36 B reclaimed, < 0x10000):
    #    1-Cell Vertical CPU Meter (36 B, CGRAM 0x06; 0x07 FREED!) + Voice Stack (68 B, 0x05) + cg helpers (12 B) + EQ Curve (126 B)
    cm = H8Asm(STAGE5_CHOR_MEGA_ADDR, 278, "S5_ChorMega")
    cm.mark("cpu_cgram")                                  # 36 B: CGRAM 0x06 (addr 0x30), 0..8 vertical bar + '#.#.#' top-10% cap
    cm.emit(0xFE, 0x30)                                   # CGRAM slot 0x06 (addr 0x30; 0x07 untouched/freed!)
    cm.jsr24("LCD_CGRAM_ADDR")
    cm.emit(0xA8, 0x08)                                   # cmp.b #8, r0l (top ~10% ceiling?)
    cm.bcc8(0x46, "cpu_norm")                             # bne cpu_norm
    cm.emit(0xFE, 0x15)                                   # row 0 = '#.#.#' (0x15) ceiling indicator
    cm.bcc8(0x55, "cg1")
    cm.emit(0xF9, 0x07)                                   # rows 1..7 = 7 solid rows
    cm.bcc8(0x40, "cpu_fill")
    cm.mark("cpu_norm")
    cm.emit(0xF9, 0x08, 0x18, 0x89)                       # r1l = 8 - lvl (empty rows: 1..8)
    cm.emit(0xFE, 0x11)                                   # '#...#' empty rail
    cm.bcc8(0x55, "cg_rep")
    cm.emit(0x0C, 0x89)                                   # r1l = lvl (filled rows: 0..7)
    cm.bcc8(0x47, "voice_stack_upd")                      # lvl == 0 -> done!
    cm.mark("cpu_fill")
    cm.emit(0xFE, 0x1F)                                   # '#####' solid bar
    cm.bcc8(0x55, "cg_rep")
    # Falls directly into Live Active Voice Stack Meter (CGRAM 0x05, 0..8 voices; matched 5-px rail/bar style!)
    cm.mark("voice_stack_upd")
    cm.emit(0x7A, 0x01, 0x00, 0x01, 0x7A, 0xF4)           # er1 = &voice[0].state (+0x08)
    cm.emit(0xF8, 0x01, 0xFA, 0x08)                       # r0l = 1 (count+1), r2l = 8 voices
    cm.mark("vs_lp")
    cm.emit(0x69, 0x14)                                   # mov.w @er1, r4 (Z=1 iff silent 0x0000)
    cm.bcc8(0x47, "vs_nx")
    cm.emit(0x0A, 0x08)                                   # inc.b r0l
    cm.mark("vs_nx")
    cm.emit(0x7A, 0x11, 0x00, 0x00, 0x00, 0x12)           # add.l #0x12, er1
    cm.emit(0x1A, 0x0A)                                   # dec.b r2l
    cm.bcc8(0x46, "vs_lp")
    cm.emit(0x6A, 0x09, 0xF4, 0x0B, 0x1C, 0x89)           # r1l = @0xFFF40B (0=dirty, 1..9=cached); cmp r0l, r1l
    cm.bcc8(0x47, "vs_dn")
    cm.emit(0x6A, 0x88, 0xF4, 0x0B)                       # store new voice_cache (1..9)
    cm.emit(0x1A, 0x08)                                   # restore r0l = count (0..8)
    cm.emit(0xFE, 0x28)                                   # CGRAM slot 0x05 (addr 0x28)
    cm.jsr24("LCD_CGRAM_ADDR")
    cm.emit(0xF9, 0x08, 0x18, 0x89)                       # r1l = 8 - count (empty rows)
    cm.bcc8(0x47, "vs_fl")
    cm.emit(0xFE, 0x11)                                   # "#...#" empty rail (matches CPU meter!)
    cm.bcc8(0x55, "cg_rep")
    cm.mark("vs_fl")
    cm.emit(0x0C, 0x89)                                   # r1l = count (filled rows)
    cm.bcc8(0x47, "vs_dn")
    cm.emit(0xFE, 0x1F)                                   # "#####" filled bar (matches CPU meter!)
    cm.bcc8(0x55, "cg_rep")
    cm.mark("vs_dn")
    cm.bcc16(0x00, "ddram_only")
    cm.mark("cg1")                                        # Shared CGRAM byte repeater (within bsr8 of both bat & vs!)
    cm.emit(0xF9, 0x01)
    cm.mark("cg_rep")
    cm.jsr24("LCD_CGRAM_DATA")
    cm.emit(0x1A, 0x09)
    cm.bcc8(0x46, "cg_rep")
    cm.emit(0x54, 0x70)

    # Feature 4: EQ Page 1 & Mid Range Wrappers + Procedural 15x8 3-Band EQ Curve (126 B)
    cm.mark("eq_mid_knob")                                # 6 B: signed -64..+63 Mid knob + live curve
    cm.bsr16("ORIG_AF4A")
    cm.bcc8(0x40, "draw_eq_curve")
    cm.mark("eq_p1_draw2")                                # 6 B: Bass signed draw + live curve
    cm.bsr16("ORIG_B0BA")
    cm.bcc8(0x40, "draw_eq_curve")
    cm.mark("eq_p1_knob")                                 # 10 B: Treble/Bass knob + live curve + cursor restore
    cm.bsr16("ORIG_AF4A")
    cm.bcc8(0x55, "draw_eq_curve")
    cm.bcc16(0x00, "ORIG_B0F2")

    cm.mark("draw_eq_curve")                              # 104 B: renders 15x8 Bass/Mid/Treble curve -> CGRAM 0x02..0x04
    cm.emit(0x6D, 0xF2, 0x6D, 0xF3, 0x6D, 0xF4, 0x01, 0x00, 0x6D, 0xF5)  # push r2,r3,r4,er5
    cm.emit(0x1A, 0xD5, 0xF9, 0x06)                       # er5 = 0; push 6 x 4 B = 24 B CGRAM buf
    cm.mark("eq_z")
    cm.emit(0x01, 0x00, 0x6D, 0xF5, 0x1A, 0x09)
    cm.bcc8(0x46, "eq_z")
    cm.emit(0x0F, 0xF5)                                   # er5 = sp (24 B CGRAM buf)
    cm.emit(0x01, 0x00, 0x6B, 0x21, 0x00, 0x01, 0x7A, 0x54)  # er1 = active FX struct (@0x17A54)
    cm.emit(0x6E, 0x18, 0x00, 0x30)                       # r0l = Bass (+0x30)
    cm.bcc8(0x55, "eq_by")
    cm.emit(0x0C, 0x84)                                   # r4h = yB
    cm.emit(0x6E, 0x18, 0x00, 0x32)                       # r0l = Mid (+0x32)
    cm.bcc8(0x55, "eq_by")
    cm.emit(0x0C, 0x8C)                                   # r4l = yM
    cm.emit(0x6E, 0x18, 0x00, 0x31)                       # r0l = Treble (+0x31)
    cm.bcc8(0x55, "eq_by")
    cm.emit(0x0C, 0x81)                                   # r1h = yT
    cm.emit(0x18, 0x22, 0x0C, 0x4A)                       # r2h = 0 (x0), r2l = yB (y0)
    cm.emit(0xF3, 0x03, 0x0C, 0x4B)                       # (3, yB) low-shelf plateau
    cm.bcc8(0x55, "eq_seg")
    cm.emit(0xF3, 0x07, 0x0C, 0xCB)                       # (7, yM) mid bell peak
    cm.bcc8(0x55, "eq_seg")
    cm.emit(0xF3, 0x0B, 0x0C, 0x1B)                       # (11, yT) high-shelf knee
    cm.bcc8(0x55, "eq_seg")
    cm.emit(0xF3, 0x0E)                                   # (14, yT) high-shelf plateau
    cm.bcc8(0x55, "eq_seg")
    cm.jmp24("EQ_FINISH")                                 # CGRAM 0x02..0x04 + "\xC9\x02\x03\x04" + sp+=24 + pop + rts!
    cm.mark("eq_seg")                                     # 8 B
    cm.jsr24("DRAW_SEG")
    cm.emit(0x0D, 0x32, 0x54, 0x70)                       # mov.w r3, r2; rts
    cm.mark("eq_by")                                      # 10 B: r0l = 7 - (r0l >> 4)
    cm.jsr24("SHR4_R0L")
    cm.emit(0x17, 0x88, 0x88, 0x07, 0x54, 0x70)           # neg.b r0l; add.b #7, r0l; rts
    # v2.0.0 Global Stereo FX Phaser Page 1/2 Strings in S5_ChorMega tail (0x0A860..0x0A885, 38 / 38 B exact!)
    assert cm.pc() == 0x0A860, f"Unexpected S5_ChorMega tail PC 0x{cm.pc():05X}"
    cm.mark("STR_PH_FB")                                  # 0x0A860 (10 B)
    cm.emit(*b"Feedback:\x00")
    cm.mark("STR_PH_SPRD")                                # 0x0A86A (14 B)
    cm.emit(*b"Stereo Sprd :\x00")
    cm.mark("STR_PH_CTR")                                 # 0x0A878 (14 B -> ends 0x0A886 exact!)
    cm.emit(*b"Sweep Center:\x00")

    # 8. Comp_Mega (0x0A934..0x0AA6F, 306 / 316 B, 10 B free, < 0x10000):
    #    Stage 4 Utils+DDRAM+Guard2+Bolt (158 B) + EQ Page 2 & Str (66 B) + FX 4<->5 Hook (30 B) + Boot Dist (52 B)
    cmp = H8Asm(STAGE5_COMP_MEGA_ADDR, 316, "S5_CompMega")
    cmp.mark("dec_div")                                   # 24 B
    cmp.emit(0x6A, 0x08, 0xF4, 0x08)
    cmp.bcc8(0x47, "dd_fire")
    cmp.emit(0x1A, 0x08, 0x6A, 0x88, 0xF4, 0x08)
    cmp.bcc8(0x46, "dd_ret")
    cmp.mark("dd_fire")
    cmp.emit(0xF8, 0x05, 0x6A, 0x88, 0xF4, 0x08)
    cmp.emit(0x18, 0x88)
    cmp.mark("dd_ret")
    cmp.emit(0x54, 0x70)
    cmp.mark("telem_not_idle")                            # 30 B
    cmp.emit(0xF8, 0x00, 0x6A, 0x88, 0xF4, 0x0A)          # invalidate CPU cache = 0x00
    cmp.emit(0x6A, 0x88, 0xF4, 0x0B)                      # invalidate Voice cache = 0x00 (boot-safe!)
    cmp.bcc8(0x55, "dec_div")
    cmp.bcc8(0x46, "oid_exit")
    cmp.emit(0x6A, 0x08, 0xF4, 0x09)
    cmp.bcc8(0x47, "oid_exit")
    cmp.emit(0x1A, 0x08, 0x6A, 0x88, 0xF4, 0x09)
    cmp.mark("oid_exit")
    cmp.bcc16(0x00, "c3_exit")
    cmp.mark("telem_guard2")                              # 32 B
    cmp.emit(0x6A, 0x28, 0x00, 0x01, 0xD2, 0xD5)
    cmp.bcc8(0x46, "telem_not_idle")
    cmp.emit(0x6A, 0x08, 0xF4, 0x0A)
    cmp.bcc8(0x47, "c3_imm")
    cmp.bcc8(0x55, "dec_div")
    cmp.bcc16(0x60, "c3_exit")
    cmp.mark("c3_imm")
    cmp.emit(0xF8, 0x05, 0x6A, 0x88, 0xF4, 0x08)
    cmp.bcc16(0x00, "poll_draw")
    cmp.mark("bolt_upload")                               # 20 B
    cmp.movl_imm(1, "SPRITE_BOLT")
    cmp.emit(0xFA, 0x08)
    cmp.mark("s_lp")
    cmp.emit(0x6C, 0x1E)
    cmp.jsr24("LCD_CGRAM_DATA")
    cmp.emit(0x1A, 0x0A)
    cmp.bcc8(0x46, "s_lp")
    cmp.emit(0x54, 0x70)
    cmp.mark("ddram_only")                                # 50 B (6 B reclaimed!): Line 1 Cols 6..8 -> [C][V][!]
    cmp.emit(0xFE, 0x86)                                  # Line 1 Col 6 (DDRAM 0x86, 2 spaces after "X-OS")
    cmp.jsr24("LCD_WRITE")
    cmp.emit(0xFE, 0x06)                                  # Col 6: 1-Cell Vertical CPU Meter (CGRAM 0x06)
    cmp.jsr24("LCD_WRITE")
    cmp.emit(0xFE, 0x05)                                  # Col 7: Active Voice Stack Meter (CGRAM 0x05)
    cmp.jsr24("LCD_WRITE")
    cmp.emit(0xFE, 0x20)                                  # Col 8: ' ' when idle
    cmp.emit(0x6A, 0x08, 0xF4, 0x09)
    cmp.bcc8(0x47, "wr_st")
    cmp.emit(0x1A, 0x08, 0x6A, 0x88, 0xF4, 0x09)
    cmp.emit(0xFE, 0x08)                                  # Col 8: Option S1 Lightning Bolt (CGRAM 0x08)
    cmp.mark("wr_st")
    cmp.jsr24("LCD_WRITE")
    cmp.emit(0x6D, 0x76, 0x01, 0x00, 0x6D, 0x75, 0x6D, 0x74, 0x6D, 0x72)
    cmp.bcc16(0x00, "pop_tail")

    # Feature 1: EQ Page 2 Menu Descriptor + Config + on_enter + "Pan Spread  :\0" (66 B, < 0x10000!)
    assert (cmp.pc() & 1) == 0, "EQ_P2_DESC must be even-aligned"
    eq_p2_desc_addr = cmp.pc()
    eq_p2_cfg_addr = eq_p2_desc_addr + 20
    eq_p2_enter_addr = eq_p2_cfg_addr + 18
    str_pan_spread_addr = eq_p2_enter_addr + 14
    cmp.mark("eq_p2_desc")
    for w in (
        str_pan_spread_addr,  # +0x00 line1_str ("Pan Spread  :")
        0x0000,               # +0x02 prev_page (NULL)
        0x0000,               # +0x04 next_page (NULL, 1 Menu page)
        eq_p2_enter_addr,     # +0x06 on_enter_fn
        0x75C8,               # +0x08 on_page_btn_fn (Menu handler -> Menu LED ON!)
        0x0000,               # +0x0A
        0x6658,               # +0x0C on_save_fn
        0xAAF0,               # +0x0E line2_str ("Output Level:", reused!)
        0x0000,               # +0x10
        0x0000,               # +0x12
    ):
        cmp.emit(*w.to_bytes(2, "big"))
    cmp.mark("eq_p2_cfg")
    cmp.emit(0, 0, 0, 0)                                  # +0x00 runtime FX base ptr (populated by 0x0A5FA)
    cmp.emit(0x20, 0x2C)                                  # +0x04 fx_off1=0x20 (Pan Spread, Init=0), +0x05 fx_off2=0x2C (OutLvl)
    for w in (
        0x0D00,               # +0x06 pos1 (row 0, col 13)
        0x0D01,               # +0x08 pos2 (row 1, col 13)
        0xB06E,               # +0x0A draw1 (Line 1 unsigned 0..127)
        0xB0BA,               # +0x0C draw2 (Line 2 signed -12..+12)
        0xAF44,               # +0x0E knob1 (Pan Spread 0..127 writer + redraw)
        0xAB32,               # +0x10 knob2 (Output Level -12..+12 scaler + redraw)
    ):
        cmp.emit(*w.to_bytes(2, "big"))
    cmp.mark("eq_p2_enter")                               # 14 B
    cmp.bsr16("ORIG_A3D8")                                # saves @0x17CA2 so Mid Range knob returns to EQ Page 2!
    cmp.movl_imm(6, "eq_p2_cfg")
    cmp.bcc16(0x00, "ORIG_A5F2")
    cmp.mark("str_pan_spread")                            # 14 B
    cmp.emit(*b"Pan Spread  :\x00")

    # Feature 2a: v2.0.0 3-Way Directional FX Select Up/Down (2 Phaser <-> 4 Dist <-> 5 EQ in Synth Mode; 40 B)
    # Stock caller @ 0x0BA92 loads signed delta (+1 / -1) into r5l and er6 = 0x0000B289.
    cmp.mark("fx_sel_hook")
    cmp.emit(0x6A, 0x28, 0x00, 0x01, 0xD2, 0x88, 0xA8, 0x29)
    cmp.bcc16(0x60, "ORIG_B86E")                          # non-Synth (!= 0x29) -> 100% stock 0..5 cycle
    cmp.emit(0x68, 0x68, 0x08, 0xD8)                      # r0l = @0xB289 + r5l (signed ±1)
    cmp.emit(0xA8, 0x03)                                  # hit bypassed Compressor (3)?
    cmp.bcc8(0x46, "sel_lo")
    cmp.emit(0x08, 0xD8)                                  # skip 3 in direction of r5l (2+1->4, 4-1->2)
    cmp.mark("sel_lo")
    cmp.emit(0xA8, 0x02)                                  # < 2 (came from 2-1)?
    cmp.bcc8(0x44, "sel_hi")                              # bhs sel_hi (unsigned >= 2)
    cmp.emit(0xF8, 0x05)                                  # wrap to 5 (EQ)
    cmp.mark("sel_hi")
    cmp.emit(0xA8, 0x06)                                  # >= 6 (came from 5+1)?
    cmp.bcc8(0x45, "sel_wr")                              # blo sel_wr (unsigned < 6)
    cmp.emit(0xF8, 0x02)                                  # wrap to 2 (Phaser)
    cmp.mark("sel_wr")
    cmp.emit(0x68, 0xE8)                                  # mov.b r0l, @er6 (@0x0000B289 = 2, 4, or 5)
    cmp.jmp24("ORIG_B8A8")                                # update physical FX LED & return to 0x0BA9E -> 0x0BBEE

    # Feature 2b: Synth-Mode Boot/Template Default to Distortion (4) + Part 1 LED (52 B)
    cmp.mark("boot_fx_dist")
    cmp.emit(0x6A, 0xA8, 0x00, 0x00, 0xB2, 0x89)          # @0x0000B289 = 4 (Distortion)
    cmp.bsr16("ORIG_A45E")                                # set @17A54/@17A58 + light Synth & Dist LEDs!
    cmp.emit(0x7A, 0x06, 0x00, 0x00, 0xAA, 0xBC)          # er6 = 0x0000AABC (Distort Level)
    cmp.emit(0x6B, 0xA6, 0x00, 0x01, 0x7C, 0x92)          # @0x17C92 = 0xAABC
    cmp.bsr16("ORIG_A578")                                # @0x17C94 = 0xAAFE (Dist_P1), @0x17C98 = 0xAB3C (Dist_P2)
    cmp.emit(0x7A, 0x06, 0x00, 0x00, 0xAB, 0x12)          # er6 = 0x0000AB12 (Dist_P1_cfg)
    cmp.emit(0x01, 0x00, 0x6B, 0x25, 0x00, 0x01, 0x7A, 0x54)  # er5 = @0x17A54 (Part 1 FX base)
    cmp.emit(0x01, 0x00, 0x69, 0xE5)                      # Dist_P1_cfg.base = er5
    cmp.bsr16("ORIG_AF5E")                                # load Dist_P1_cfg -> @17A5C..@17A7C
    cmp.bcc16(0x00, "ORIG_B10C")                          # select line 1 -> rts from 0x0A3FE

    # 9. Feature 5: Custom X-OS Pixel Boot Logo (0x088FC -> DeadPadFn 62 B + V12-Str 14 B + C9+ tail 12 B)
    bl_code = H8Asm(STAGE5_BOOT_CODE_ADDR, 62, "S5_BootLogo_Unpack")
    bl_code.mark("boot_logo")
    bl_code.bsr16("ORIG_34C0")                            # stock tail init of 0x087FE
    bl_code.emit(0xFE, 0x00)                              # CGRAM addr 0x00 (slots 0..7)
    bl_code.jsr24("LCD_CGRAM_ADDR")
    bl_code.movl_imm(0, "BOOT_TILES")                     # er0 = 0x10C02 (40 B 5-bit packed 8 tiles)
    bl_code.emit(0xF1, 0x08)                              # r1h = 8 tiles
    bl_code.mark("bl_tile")
    bl_code.emit(0x6C, 0x0B, 0x6C, 0x02, 0x6C, 0x0A, 0x0D, 0x2A, 0x6C, 0x02, 0x6C, 0x0A, 0xF9, 0x08)
    bl_code.mark("bl_row")
    bl_code.emit(0x0C, 0xAE, 0xEE, 0x1F)
    bl_code.jsr24("LCD_CGRAM_DATA")
    bl_code.emit(0xF3, 0x05)
    bl_code.mark("bl_sh")
    bl_code.emit(0x11, 0x0B, 0x13, 0x32, 0x1A, 0x03)
    bl_code.bcc8(0x46, "bl_sh")
    bl_code.emit(0x1A, 0x09)
    bl_code.bcc8(0x46, "bl_row")
    bl_code.emit(0x1A, 0x01)
    bl_code.bcc8(0x46, "bl_tile")
    bl_code.jmp24("bl_show")

    bl_show = H8Asm(STAGE5_BOOT_SHOW_ADDR, 16, "S5_BootLogo_Show")
    bl_show.mark("bl_show")
    bl_show.movl_imm(6, "BOOT_STR")                       # 0x10C44: 2-line pixel X-OS + live VERSION splash
    bl_show.jsr24("LCD_PRINT_STR")
    bl_show.jmp24("bl_delay")

    bl_dly = H8Asm(STAGE5_BOOT_DELAY_ADDR, 16, "S5_BootLogo_Delay")
    bl_dly.mark("bl_delay")
    bl_dly.emit(0x7A, 0x00, 0x00, 0x2D, 0x00, 0x00)       # mov.l #0x002D0000, er0 (~0.9 s @ 20 MHz H8S/2320)
    bl_dly.mark("bl_dl")
    bl_dly.emit(0x1B, 0x70)                               # dec.l #1, er0
    bl_dly.bcc8(0x46, "bl_dl")
    bl_dly.emit(0x54, 0x70)                               # rts

    blocks = (boot_fx, steal, comp4, c8, dp2, dstr, cm, cmp, bl_code, bl_show, bl_dly)
    all_syms = dict(ext)
    for b in blocks:
        all_syms.update(b.labels)
    return {b.name: (b.base, b.limit, b.resolve(all_syms)) for b in blocks}, all_syms


def apply_stage4_and_stage5(rom: bytearray, stage2_syms: dict[str, int], ver_str: str) -> None:
    """Apply Stage 4 (Telemetry + FX Lock) & Stage 5 (EQ P2, FX 4<->5, Voice Stack, EQ Curve, Boot Logo)."""
    # Strict stock-ROM assertions before touching a single byte
    assert bytes(rom[0x04B6A:0x04B6E]) == bytes.fromhex("5C00 3E80"), "0x04B6A must remain stock bsr 0x000089EE"
    assert bytes(rom[STAGE4_BOOT_FX_ADDR : STAGE4_BOOT_FX_ADDR + 20]) == bytes.fromhex(
        "F900 0F81 7A11 0000 0038 0100 6BA1 0001 7A54 F900"
    ), "Unexpected stock bytes at FX boot init 0x0A414..0x0A427"
    assert bytes(rom[0x0A42A:0x0A430]) == bytes.fromhex("7A00 0000 A5C6"), "Unexpected stock Delay_P1 init at 0x0A42A"
    assert bytes(rom[0x0A438:0x0A43E]) == bytes.fromhex("7A00 0000 A61C"), "Unexpected stock Delay_P2 init at 0x0A438"
    assert bytes(rom[0x0A524:0x0A526]) == bytes.fromhex("A5C6"), "Unexpected stock Delay_Level next_page at 0x0A524"
    assert bytes(rom[0x0A5CA:0x0A5CC]) == bytes.fromhex("A61C"), "Unexpected stock Delay_P1 next_page at 0x0A5CA"
    assert bytes(rom[0x0A68C:0x0A68E]) == bytes.fromhex("A6C4"), "Unexpected stock Reverb_Level next_page at 0x0A68C"
    assert bytes(rom[0x0A74E:0x0A750]) == bytes.fromhex("A794"), "Unexpected stock Chor_Level next_page at 0x0A74E"
    assert bytes(rom[0x0A89A:0x0A89C]) == bytes.fromhex("A94E"), "Unexpected stock Comp_Level next_page at 0x0A89A"
    assert bytes(rom[0x0AB8C:0x0AB8E]) == bytes.fromhex("AB9A"), "Unexpected stock EQ Mid Range on_enter at 0x0AB8C"
    assert bytes(rom[0x0ABCC:0x0ABCE]) == bytes.fromhex("0000"), "Unexpected stock EQ_P1 next_page at 0x0ABCC"
    assert bytes(rom[0x0ABE8:0x0ABEE]) == bytes.fromhex("B0BA AF4A AF4A"), "Unexpected stock EQ_P1 draw2/knob at 0x0ABE8"
    assert bytes(rom[0x0B406:0x0B40A]) == bytes.fromhex("0000 B9BC"), "Unexpected stock FX 1/2 button entry at 0x0B406"
    assert bytes(rom[0x0B40C:0x0B410]) == bytes.fromhex("0000 B9EE"), "Unexpected stock FX 1+2 button entry at 0x0B40C"
    assert bytes(rom[STAGE5_FX_SEL_HOOK_ADDR : STAGE5_FX_SEL_HOOK_ADDR + 4]) == bytes.fromhex(
        "5C00 FDD0"
    ), "Unexpected stock opcode at FX Select Up/Down 0x0BA9A"
    assert bytes(rom[STAGE5_BOOT_LOGO_HOOK : STAGE5_BOOT_LOGO_HOOK + 4]) == bytes.fromhex(
        "5C00 ABC0"
    ), "Unexpected stock opcode at boot-once 0x088FC"
    assert bytes(rom[STAGE5_BOOT_CODE_ADDR : STAGE5_BOOT_CODE_ADDR + 8]) == bytes.fromhex(
        "0100 6DF0 0100 6DF1"
    ), "Unexpected stock bytes at dead pad fn 0x06B48"
    assert bytes(rom[0x10C02:0x10C13]) == b"\xffDUMPING PROGRAM\x00"
    assert bytes(rom[0x10C33:0x10C43]) == b"\xffSOUND RECEIVED\x00"
    assert bytes(rom[0x10C43:0x10C58]) == b"\xffPERF SOUND RECEIVED\x00"
    assert bytes(rom[0x10C6A:0x10C79]) == b"\xffRECD PROGRAM \x00"
    assert bytes(rom[0x10C79:0x10C8A]) == b"\xffRECEIVED PERF \x00\x00"
    assert bytes(rom[STAGE4_STEAL_HOOK_ADDR : STAGE4_STEAL_HOOK_ADDR + 4]) == bytes.fromhex(
        "5C00 D516"
    ), "Unexpected stock opcode at voice-steal site 0x14748"
    assert bytes(rom[0x14EB8:0x14EBA]) == bytes.fromhex("5540"), "Unexpected stock bsr 0x14EFA at 0x14EB8"
    assert bytes(rom[STAGE4_TICK_HOOK_ADDR : STAGE4_TICK_HOOK_ADDR + 4]) == bytes.fromhex(
        "5C00 D12E"
    ), "Unexpected stock opcode at 16ms tick site 0x17134"
    assert bytes(rom[STAGE4_C8_ADDR : STAGE4_C8_ADDR + 8]) == bytes.fromhex(
        "7900 8312 6B21 0001"
    ), "Unexpected stock bytes at C8 0x14EFA"

    caves, s5_syms = build_stage4_and_stage5_caves(stage2_syms)

    # Unlink permanently-bypassed FX Menu/Edit sub-pages & C8 dead Delay table
    rom[0x0A42C:0x0A430] = bytes(4)     # Delay init @0x17C94 = 0x00000000 (frees Delay_P1 0x0A5A0..0x0A5F1 = 82 B)
    rom[0x0A43A:0x0A43E] = bytes(4)     # Delay init @0x17C98 = 0x00000000
    rom[0x0A524:0x0A526] = bytes(2)     # Delay_Level.next_page = 0x0000
    rom[0x0A5CA:0x0A5CC] = bytes(2)     # Delay_P1.next_page = 0x0000
    rom[0x0A68C:0x0A68E] = bytes(2)     # Reverb_Level.next_page = 0x0000 (frees Reverb_P1 0x0A6AE..0x0A6E9/EE..F7 = 70 B)
    rom[0x0A74E:0x0A750] = bytes(2)     # Chor_Level.next_page = 0x0000 (frees Chor_P1+P2+P3 = 278 B)
    rom[0x0A89A:0x0A89C] = bytes(2)     # Comp_Level.next_page = 0x0000 (frees Comp_P1+P2+P2b+Comp3 = 316 B)
    rom[0x14EB8:0x14EBA] = bytes(2)     # nop (skip dead Delay table builder C8 @ 0x14EFA)

    # Write Option S1 Lightning Bolt sprite (8 B @ 0x11BE6)
    rom[STAGE4_C5_TAIL_ADDR : STAGE4_C5_TAIL_ADDR + 8] = STAGE4_BOLT_SPRITE

    # Write Feature 5 Boot Logo 40 B packed tiles (@ 0x10C02) & 35 B 2-line splash string (@ 0x10C44)
    boot_tiles = encode_packed_5x8_tiles(BOOT_LOGO_TILES)
    assert len(boot_tiles) == 40
    rom[STAGE5_BOOT_TILES_ADDR : STAGE5_BOOT_TILES_ADDR + 40] = boot_tiles
    ver_lbl = f"X-OS {ver_str}"
    assert len(ver_lbl) <= 10, f"Boot logo version label too long: {ver_lbl!r}"
    boot_str = b"\xff \x08\x01\x02\x03 X-STATION \xc0 \x04\x05\x06\x07 " + f"{ver_lbl:<10}".encode("ascii") + b"\x00"
    assert len(boot_str) == 35 <= 38
    rom[STAGE5_BOOT_STR_ADDR : STAGE5_BOOT_STR_ADDR + len(boot_str)] = boot_str

    # Write all assembled Stage 4 + Stage 5 H8/300H cave payloads
    for name, (base, limit, payload) in caves.items():
        rom[base : base + len(payload)] = payload

    # Guardrail: adjacent live SysEx strings in 0x10C33 & 0x10C6A strictly untouched
    assert bytes(rom[0x10C33:0x10C43]) == b"\xffSOUND RECEIVED\x00"
    assert bytes(rom[0x10C6A:0x10C79]) == b"\xffRECD PROGRAM \x00"

    # Patch Stage 5 Feature 1 & 4 EQ descriptors (< 0x10000)
    rom[0x0AB8C:0x0AB8E] = s5_syms["eq_mid_enter"].to_bytes(2, "big")
    rom[0x0ABCC:0x0ABCE] = s5_syms["eq_p2_desc"].to_bytes(2, "big")
    rom[0x0ABE8:0x0ABEA] = s5_syms["eq_p1_draw2"].to_bytes(2, "big")
    rom[0x0ABEA:0x0ABEC] = s5_syms["eq_p1_knob"].to_bytes(2, "big")
    rom[0x0ABEC:0x0ABEE] = s5_syms["eq_p1_knob"].to_bytes(2, "big")

    # Patch Stage 4/5 FX button & select hooks
    rom[0x0B406:0x0B40A] = STAGE4_COMP4_ADDR.to_bytes(4, "big")
    rom[0x0B40C:0x0B410] = (STAGE4_COMP4_ADDR + 8).to_bytes(4, "big")
    rom[STAGE5_FX_SEL_HOOK_ADDR : STAGE5_FX_SEL_HOOK_ADDR + 4] = bytes([0x5E]) + s5_syms["fx_sel_hook"].to_bytes(3, "big")

    # Patch Stage 4 telemetry hooks & Stage 5 boot logo hook (>= 0x04000)
    rom[STAGE4_STEAL_HOOK_ADDR : STAGE4_STEAL_HOOK_ADDR + 4] = bytes([0x5E]) + STAGE4_NOTAVAIL_ADDR.to_bytes(3, "big")
    rom[STAGE4_TICK_HOOK_ADDR : STAGE4_TICK_HOOK_ADDR + 4] = bytes([0x5A]) + STAGE4_C8_ADDR.to_bytes(3, "big")
    rom[STAGE5_BOOT_LOGO_HOOK : STAGE5_BOOT_LOGO_HOOK + 4] = bytes([0x5E]) + STAGE5_BOOT_CODE_ADDR.to_bytes(3, "big")

    summary = ", ".join(f"{n}@0x{b:05X}[{len(p)}/{l}B]" for n, (b, l, p) in caves.items())
    print(
        f"Applied Stage 4+5 (EQ_P2@0x{s5_syms['eq_p2_desc']:05X}, FX45@0x{s5_syms['fx_sel_hook']:05X}, "
        f"BootLogo@0x{STAGE5_BOOT_CODE_ADDR:05X}): {summary}"
    )


# Stage 6 (v1.4.8) + Stage 6b (v1.4.9):
#   - Stage 6: Global LFO 3 + 3rd Wired LFO LED + Waveform / Dest Button Split + 7 Locked Destinations
#   - Stage 6b: LFO 3 Edit Submenu (MenuBtn 3 @ 0x0D852..0x0DA76, 0 DSP P-words):
#       * Bump 0x0D85F: 0x0E -> 0x10 (14 -> 16 pages) + MenuBtn 3 wrap-around (15->0 & 0->15; !=3 stays stock clamp)
#       * Page 14 ("LFO 3 Unipolar"): OFF (Bipolar) / ON  (Unipolar) in patch[0xB5] bit 0 -> X:$0504 (0 or $400000)
#       * Page 15 ("LFO 3 Init Phase"): 0..127 in patch[0xBC] (verified 0x00 in Init & 100/100 Presets; 0xB6 is Keyzone Low!) -> X:$0501 (phase<<17)
#   - Reclaimed Caves (all >= 0x10000, 0 bootloader bytes, 0 <0x10000 bytes touched):
#       * S6_OscDedup (0x124C2..0x12737 & 0x12740..0x129B5, 1,186 B net after 74 B driver/entries):
#           Full 630 B Osc 1/2/3 HI08 body dedup! Hosts S6b_Osc2Cave_Send @ 0x12504 (169 B, 394 B free @ 0x125AE..0x12737)
#           & S6b_Osc3Cave_Menu3 @ 0x12748 (188 B, 434 B free @ 0x12804..0x129B5) -> 828 B contiguous free!
#       * S6_Env3     (0x12D7A..0x12DFF, 134 B net): Bypassed Env 3 HI08 writer -> LFO 3 strings + s6_lfo3_from_fx
#       * S6_Env1Cave (0x12E9A..0x12EC1,  40 B net): Deduped Env 1 Dec/Rel tail -> s6_show_dest
#       * S6_Env2Cave (0x12F2A..0x12FD5, 172 B net): Deduped Env 2 Peak..Rel -> lfo_calc_rate + s6b_enc + STR_L3_UNIP
#       * S6_RatePkt  (0x13054..0x13087,  52 B net): Extracted stock LFO rate math -> s6_lfo_sel
#       * S6_LfoDedup (0x13182..0x132B1, 304 B net): 2-pass LFO 1/2 HI08 dedup -> s6_lfo_btn + s6_lfo_knob
#       * S6_Env3Peak (0x134B0..0x134E7,  56 B net): Bypassed Note-On VX_ENV3_PEAK skip (bra 0x134E8 @ 0x134AC)
#       * S6_Dead1685A(0x1685A..0x16879,  32 B net): Verified 0-XREF dead MIDI wrapper -> s6_ui_prep
#   - Native Flash-Saved Patch Bytes (0x00..0xDC, verified 0x00 on Init 0x10C8A & 100/100 Presets/1.3.0.syx):
#       * patch[0xAD] (0x18623): LFO 3 Rate (0..127)      -> X_LFO3_RATE  (X:$0502, stock exp LUT 0x148B6)
#       * patch[0xAE] (0x18624): LFO 3 Wave (0..31)       -> X_LFO3_WAVE  (X:$0500, $0499 + wave*4)
#       * patch[0xAF] (0x18625): LFO 3 Depth (0..127)     -> X_LFO3_DEPTH (X:$0507, 0..$7FFE00; 0=silent)
#       * patch[0xB4] (0x1862A): LFO 3 Dest (0..6)        -> X_LFO3_DEST  (X:$0508: Flt Cut/Res/Env, Dist Drv, Entropy, Amp Trem, LFO1+2FM)
#       * patch[0xB5] (0x1862B): LFO 3 Mode (bit 0: 0/1)  -> X_LFO3_MODE  (X:$0504: 0=Bipolar, $400000=Unipolar)
#       * patch[0xBC] (0x18632): LFO 3 Init Phase (0..127)-> X_LFO3_PHOFF (X:$0501: phase << 17) [0xB6 blacklisted: Keyzone Low!]
STAGE6_OSC1_SYNC_BR   = 0x12240   # Stock: 5C 00 29 4E (bsr 0x14B92) -> bra osc1_enter (0x124C8)
STAGE6_OSC1_BODY_ADDR = 0x12244   # Shared 630 B Osc 1/2/3 HI08 body (0x12244..0x124B9, ends in rts!)
STAGE6_OSC1_LIN_HOOK  = 0x1248E   # Stock: 78 30 6A 21 00 00 00 0E -> bsr osc_lin_rd + nop + nop
STAGE6_OSC2_DRV_ADDR  = 0x124C2   # 64 B: osc2_entry (6) + osc1_enter (8) + osc_common_run (32? 34) + osc_lin_rd (16/18) -> 64 B!
STAGE6B_OSC2_CAVE     = 0x12502   # 566 B contiguous (0x12502..0x12737) -> S6b_Osc2Cave_Send (169 B, 396 B free @ 0x125AC!)
STAGE6_OSC3_ENTRY     = 0x12740   # 8 B: osc3_entry (er3 = 2; bra osc_common_run)
STAGE6B_OSC3_CAVE     = 0x12748   # 622 B contiguous (0x12748..0x129B5) -> S6b_Osc3Cave_Menu3 + v1.6.0b mm_enc_turn
STAGE6_VEL_HOOK       = 0x13478   # 60 B (0x13478..0x134B3, stock bypassed VX_ENV3_PEAK; 0x134B4..0x134EF VX_ENV1_PEAK restored!)
STAGE6B_MB2_CNT_ADDR  = 0x0D85E   # Stock: 0x02 (2 pages) -> 0x04 (4 pages: +Filter Model, +Overdrive Type)
STAGE6B_MB3_CNT_ADDR  = 0x0D85F   # Stock: 0x0E (14 pages) -> 0x11 (17 pages: 0..16 incl. LFO 3 Unipolar/Phase/Delay!)
STAGE7C_MB4_CNT_ADDR  = 0x0D860   # v1.7.0 Stock: 0x07 (7 pages, Arp Menu) -> 0x08 (8 pages: +Page 7 Arp Time Div)
STAGE6B_MB3_ENT_HOOK  = 0x0D954   # Stock: 5E 00 49 64 (jsr @0x04964) -> jmp @s6b_enter_disp
STAGE6B_MB3_ENC_HOOK  = 0x0DA1A   # Stock: F8 01 6A A8 00 01 D3 03 -> jmp @s6b_enc + nop + nop
STAGE6B_MB3_WRAP_HOOK = 0x0DA60   # Stock: 4B 14 0C 6E 1A 0E -> jmp @s6b_page_wrap + nop
STAGE6B_MB3_DISP_HOOK = 0x0DA72   # Stock: 5E 00 49 B2 (jsr @0x049B2) -> jsr @s6b_disp
STAGE7_FT_MAX_HOOK    = 0x073B2   # Stock: 78 60 6A 21 00 00 00 12 (mov.b @(0x12,er6),r1h) -> jsr @s7_filt_type_max
STAGE7_FT_STR_PTR     = 0x0DAA6   # Stock: 98 D0 (Filter Type LCD enum ptr) -> A5 A0 (Delay_P1 <0x10000!)
STAGE7_DELAY_P1_CAVE  = 0x0A5A0   # Unlinked Delay_P1 cave (82 B cap: 0x0A5A0..0x0A5F1, < 0x10000; 38 B used, 44 B free!)
# v1.6.0b / v1.7.0 3-Slot Modulation Matrix & v1.7.0 Mega-Caves:
STAGE7B_MM_REVP1_CAVE = 0x0A6AE   # 60 B (<0x10000, unlinked Reverb_P1 A): MM_DESC (20B) + 3x4B tramps + LUTs/strings
STAGE7B_MM_REVP1B_CV  = 0x0A6EE   # 10 B (<0x10000, unlinked Reverb_P1 B): STR_MM_ARROW (" >\0", 3 B used, 7 B free!)
STAGE7B_MM_04FB0_CAVE = 0x04FB0   # 12 B (<0x10000, Dead04FB0): STR_NOTCH ("NOTCH    \0", 10 B)
STAGE7B_MM_15EDA_CAVE = 0x15EDA   # 32 B (>=0x10000, Dead15EDA): mm_ctrl_popup + mm_fx_exit
STAGE7B_MM_16A06_CAVE = 0x16A06   # 30 B (>=0x10000, Dead16A06): mm_popup_ret (0x080F6 normal-knob auto-return)
STAGE7B_MM_SEL_PTR    = 0x0B51A   # Stock: 00 00 72 78 (cid 0x87 lower-right Select button)
STAGE7B_MM_CTRL_PTR   = 0x0B60A   # Stock: 00 00 7F 98 (cid 0x88 lower-right Control knob)
STAGE7B_MM_POPUP_HOOK = 0x080F6   # Stock: 6A 2E 00 01 F2 94 5A 00 D9 5C (POPUP_ARM menu return)
# v1.7.0 Mega-Caves (>=0x10000) + Osc Semitone +-24 hooks (frees 0x087A2, 0x09BA6, 0x09EC2, 0x0A860 <0x10000!):
STAGE7C_MOD_BR_ADDR   = 0x11CD4   # Stock: 78 60 6A 29 00 00 00 0A -> bra.w mod_drv + nop + nop
STAGE7C_MOD_DRV_ADDR  = 0x11D56   # 60 B: 2 B rts + 58 B 3-osc PitchMod loop (ends 0x11D92 -> bra 0x11E72)
STAGE7C_MOD_CAVE_ADDR = 0x11D92   # 224 B contiguous (>=0x10000): relocated v1.6.0b routines + mm_putN
STAGE7C_PIT_BR_ADDR   = 0x11F56   # Stock: 6B 21 00 01 7A 86 -> bra.w pitch_drv + nop
STAGE7C_PIT_DRV_ADDR  = 0x1202C   # 72 B: 2 B rts + 70 B 3-osc Pitch loop (ends 0x12074)
STAGE7C_PIT_CAVE_ADDR = 0x12074   # 382 B contiguous (>=0x10000): MM_DST_NAMES(76B) + mm_enc_turn + osc_semi + s7_filt_notch
STAGE7C_SEMI_POT_HOOK = 0x08AB8   # Stock: 78 60 6A 21 00 00 00 12 (mov.b @(0x12,er6),r1h) -> jsr @osc_semi_pot
STAGE7C_SEMI_ENC_HOOK = 0x07F38   # Stock: 78 60 6A 2D 00 00 00 11 (mov.b @(0x11,er6),r5l) -> jsr @osc_semi_enc
# v1.7.1 LFO 3 Delay (MenuBtn 3 Page 16, patch[0x59] @ 0x185CF -> X_LFO3_DELAY X:$0505):
STAGE7D_LFO3DLY_CALC  = 0x09BA6   # 36 B (<0x10000, Dead09BA6): lfo_calc_delay (exact stock 0x130F0 exp delay curve!)
STAGE7D_LFO3DLY_DRAW  = 0x09EC2   # 54 B (<0x10000, Dead09EC2): s7d_dr_p1516 (shared P15 Init Phase & P16 Delay LCD draw!)

STAGE6_ENV3_SKIP_ADDR = 0x12D6A   # 16 B skip (mov.w #0x71,r4; bsr 0x11C4A; bsr 0x12E00; bra 0x12EC2)
STAGE6_ENV3_CAVE_ADDR = 0x12D7A   # 134 B contiguous (0x12D7A..0x12DFF)
STAGE6_ENV1_DR_ADDR   = 0x12E6A   # 48 B deduped Env 1/2 Dec/Rel + env_dr_send (0x12E6A..0x12E99, ends in rts!)
STAGE6_ENV1_CAVE_ADDR = 0x12E9A   # 40 B contiguous (0x12E9A..0x12EC1) -> s6_show_dest (38/40 B!)
STAGE6_ENV2_CALL_ADDR = 0x12F14   # 22 B Env 2 Peak+Atk+Dec+Rel caller (push er6; add #5,er6; bsr 0x12E00; pop er6; bra 0x12FD6)
STAGE6_ENV2_CAVE_ADDR = 0x12F2A   # 172 B contiguous (0x12F2A..0x12FD5) -> lfo_calc_rate + s6b_enc + STR_L3_UNIP
STAGE6_RATE_CALL_ADDR = 0x1304C   # 8 B call+bra (bsr lfo_calc_rate; bra 0x13088)
STAGE6_RATE_PKT_ADDR  = 0x13054   # 52 B contiguous (0x13054..0x13087) -> s6_lfo_sel (42/52 B!)
STAGE6_LFO1_ENTRY     = 0x12FEE   # 4 B bra to lfo12_driver @ 0x13156
STAGE6_NOTEON_LFO_JMP = 0x12208   # Stock: 58 00 0D EA (bra 0x12FF6) -> bra lfo12_driver (0x13156) so Note-On runs LFO1+LFO2+Porta!
STAGE6_LFO_DRV_ADDR   = 0x13154   # 2 B rts (for 0x12FF6 sub) + 44 B lfo12_driver (0x13154..0x13181)
STAGE6_LFO_CAVE_ADDR  = 0x13182   # 304 B contiguous (0x13182..0x132B1) -> s6_lfo_btn + s6_lfo_knob
STAGE6_DEAD1685A_ADDR = 0x1685A   # 32 B verified 0-XREF cave (0x1685A..0x16879) -> s6_ui_prep (30/32 B!)
STAGE6_FX_TAIL_HOOK   = 0x14248   # Stock: 54 70 54 70 (rts; rts at tail of Pan Mod LFO 0x141B0 -> jmp s6_lfo3_from_fx)
STAGE6_BTN_A_PTR      = 0x0B538   # Stock: 00 00 B6 E8 (p0=3, 0x4F)
STAGE6_BTN_B_PTR      = 0x0B53E   # Stock: 00 00 B6 E8 (p0=2, 0x4E)
STAGE6_LFO_SEL_PTR    = 0x0B544   # Stock: 00 00 B9 88 (LFO Select 1/2/3)
STAGE6_SPEED_KNOB_PTR = 0x0B574   # Stock: 00 00 B7 04 (p0=0, LFO Speed -> LFO 3 Rate)
STAGE6_DELAY_KNOB_PTR = 0x0B59E   # Stock: 00 00 B7 04 (p0=1, LFO Delay -> LFO 3 Depth)

STAGE6_STRINGS_BLOB = (
    b"LFO 3 Dest\x00"        # +0  (11 B)
    b"LFO 3 Rate\x00"        # +11 (11 B)
    b"LFO 3 Depth\x00"       # +22 (12 B)
    b"LFO \x00"              # +34 (5 B)
    b" Waveform\x00"         # +39 (10 B)
    b"Flt Cut\x00"           # +49 (Dest 0, 8 B)
    b"Flt Res\x00"           # +57 (Dest 1, 8 B)
    b"Flt Env\x00"           # +65 (Dest 2, 8 B)
    b"Dist Drv\x00"          # +73 (Dest 3, 9 B)
    b"Entropy\x00"           # +82 (Dest 4, 8 B)
    b"Amp Trem\x00"          # +90 (Dest 5, 9 B)
    b"LFO1+2FM\x00"          # +99 (Dest 6, 9 B)
    b"OFF\x00"               # +108 (Dest 7, 4 B — silences panel Dest while LFO3 drives Mod Matrix!)
)  # Total = 112 B (even!)


def build_stage6_lfo3_caves(stage2_syms: dict[str, int]) -> tuple[dict[str, tuple[int, int, bytes]], dict[str, int]]:
    """Assemble and cross-link all Stage 6/6b (LFO 3) + v1.6.0a (Filter Menu P2/P3 & 12 dB Notch) H8/300H caves."""
    str_base = STAGE6_ENV3_CAVE_ADDR
    ext = {
        "HI08_VOICE_PTR":   0x00011C4A,
        "HI08_VOICE_WR":    0x00011CBC,
        "GET_VSTATE_ER3":   0x0001488C,
        "NOTEON_ENV1_PK":   0x000134B4,
        "HI08_INIT":        0x00014B18,
        "HI08_WR_X":        0x00014B3C,
        "HI08_WR_WORD":     0x00014B92,
        "EXP_LUT_FN":       0x000148B6,
        "OSC_COMMON_BODY":  STAGE6_OSC1_BODY_ADDR,
        "ENV_PADR_SUB":     0x00012E00,
        "LFO1_BODY":        0x00012FF6,
        "PORTA_CONT":       0x000132B2,
        "ENV1_SUS_CONT":    0x00012EC2,
        "ENV2_SUS_CONT":    0x00012FD6,
        "LFO_RATE_CONT":    0x00013088,
        "ORIG_4836":        0x00004836,
        "ORIG_4964":        0x00004964,
        "ORIG_49B2":        0x000049B2,
        "ORIG_70E0":        0x000070E0,
        "ORIG_7278":        0x00007278,
        "ORIG_7F98":        0x00007F98,
        "ORIG_98D0":        0x000098D0,
        "ORIG_B6E8":        0x0000B6E8,
        "ORIG_B704":        0x0000B704,
        "ORIG_B86C":        0x0000B86C,
        "ORIG_B988":        0x0000B988,
        "ORIG_B992":        0x0000B992,
        "ORIG_BAF6":        0x0000BAF6,
        "ORIG_D95C":        0x0000D95C,
        "MENUBTN_ENC_CONT": 0x0000DA22,
        "MENUBTN_STORE":    0x0000DA66,
        "MENUBTN_RTS":      0x0000DA76,
        "GET_CTRL_PTR":     0x00008288,
        "POPUP_ARM":        0x00008100,
        "LCD_PRINT_L1":     0x00007B8A,
        "LCD_PRINT_L2":     0x00007B94,
        "LCD_PRINT_STR":    0x00007B6C,
        "LCD_PUTCH":        0x00007B24,
        "LCD_CLR_L2":       0x00006E4C,
        "LCD_LINE1_POS":    0x00006E58,
        "LCD_LINE2_POS":    0x00006E60,
        "LCD_PRINT_U8":     0x00008946,
        "LCD_PRINT_S8":     0x0000895A,
        "NTH_STR":          0x0000922C,
        "LFO_WAVE_STR":     0x00009776,
        "SYNC_STR_FN":      0x00009866,  # Stock Arp/LFO sync string formatter (r6l=0..15 -> er6="32nd T".."1 bar")
        "SAVE_MENU_SCREEN": 0x0000A3D8,  # Stock FX menu screen saver (@0x17CA2 -> return to Page 2 after Level knob)
        "FX_EDIT_ENTER":    0x0000A5F2,  # Stock FX Edit/Menu page installer (er6 = cfg struct)
        "ARP_SET_SYNC":     0x00015F1A,  # Stock Arp clock divider updater (r1l=0..15; updates live Arp timer!)
        "OSC_MOD_BODY":     0x00011CDC,  # Shared 122 B Osc 1/2/3 PitchMod body (ends in rts @ 0x11D56)
        "FILT_MOD_CONT":    0x00011E72,  # Stock Filter Mod continuation after Osc 3 PitchMod
        "OSC_PITCH_BODY":   0x00011F5C,  # Shared 208 B Osc 1/2/3 Pitch body (ends in rts @ 0x1202C)
        "STR_STOCK_OFF":    0x0000991E,  # Stock ROM "OFF\0"
        "STR_STOCK_ON":     0x00009922,  # Stock ROM "ON \0"
        "STR_L3_DEST":      str_base + 0,
        "STR_L3_RATE":      str_base + 11,
        "STR_L3_DEPTH":     str_base + 22,
        "STR_LFO_PFX":      str_base + 34,
        "STR_WAVE_SFX":     str_base + 39,
        "STR_DEST_TBL":     str_base + 49,
        "C13_FLP_CONT":     stage2_syms["flp_cont"],
        "C13_FPL":          stage2_syms["fpl"],
        "SHR4_R0L":         stage2_syms["shr4_r0l"],
    }

    # 0a. Full 630-byte Osc 1/2/3 HI08 Body Deduplication (0x12244..0x124B9 shared across Osc 1/2/3!)
    #     Reclaims 564 B @ 0x12504..0x12737 + 622 B @ 0x12748..0x129B5 = 1,186 B total (828 B free after S6b caves)!
    osc1_sync_br = H8Asm(STAGE6_OSC1_SYNC_BR, 4, "S6_Osc1SyncBr")
    osc1_sync_br.bcc16(0x00, "osc1_enter")                # 4 B: bra osc1_enter (0x124C8)

    osc1_lin_hook = H8Asm(STAGE6_OSC1_LIN_HOOK, 8, "S6_Osc1LinHook")
    osc1_lin_hook.bsr16("osc_lin_rd")                     # 4 B: read voice_state[0x0E + osc_idx] -> r1h (preserves er3!)
    osc1_lin_hook.emit(0x00, 0x00, 0x00, 0x00)            # 4 B: clean nop pad

    osc_drv = H8Asm(STAGE6_OSC2_DRV_ADDR, 64, "S6_OscDedup_Drv")
    osc_drv.mark("osc2_entry")                            # 0x124C2 (6 B): Osc 2 Note-On & Dirty-Bit entry
    osc_drv.emit(0x1A, 0xB3, 0x0A, 0x0B)                  # sub.l er3, er3; inc.b r3l (er3 = 1)
    osc_drv.bcc8(0x40, "osc_common_run")                  # bra.s osc_common_run
    osc_drv.mark("osc1_enter")                            # 0x124C8 (8 B): Osc 1 displaced sync write + er3 = 0
    osc_drv.bsr16("HI08_WR_WORD")                         # displaced 0x12240: write VX_SYNC_MODE
    osc_drv.emit(0x1A, 0xB3)                              # sub.l er3, er3 (er3 = 0; falls straight into osc_common_run!)
    osc_drv.mark("osc_common_run")                        # 0x124D0 (34 B): shared Osc 1/2/3 wrapper (er3 = 0/1/2)
    osc_drv.emit(0x01, 0x00, 0x6D, 0xF4)                  # push.l er4
    osc_drv.emit(0x01, 0x00, 0x6D, 0xF6)                  # push.l er6
    osc_drv.emit(0x0F, 0xE4)                              # mov.l er6, er4 (er4 = unmodified patch_base!)
    osc_drv.emit(0x0F, 0xB2, 0x10, 0x0A, 0x10, 0x0A, 0x10, 0x0A, 0x0A, 0xA6)  # er6 += 8 * osc_idx
    osc_drv.bsr16("OSC_COMMON_BODY")                      # call shared 630 B Osc 1/2/3 body @ 0x12244!
    osc_drv.emit(0x01, 0x00, 0x6D, 0x76)                  # pop.l er6
    osc_drv.emit(0x01, 0x00, 0x6D, 0x74)                  # pop.l er4
    osc_drv.emit(0x54, 0x70)                              # rts
    osc_drv.mark("osc_lin_rd")                            # 0x124F2 (18 B): voice_state[0x0E + (er6-er4)>>3] -> r1h
    osc_drv.emit(0x0F, 0xE2, 0x1A, 0xC2)                  # er2 = er6 - er4 (0, 8, or 16)
    osc_drv.emit(0x11, 0x0A, 0x11, 0x0A, 0x11, 0x0A)      # er2 >>= 3 (0, 1, or 2; upper 24 bits already 0!)
    osc_drv.emit(0x0A, 0xB2)                              # er2 += er3 (voice_state + osc_idx; er3 untouched!)
    osc_drv.emit(0x6E, 0x21, 0x00, 0x0E, 0x54, 0x70)      # mov.b @(0x0E, er2), r1h; rts

    osc3_entry = H8Asm(STAGE6_OSC3_ENTRY, 8, "S6_Osc3_Entry")
    osc3_entry.emit(0x1A, 0xB3, 0xFB, 0x02)               # sub.l er3, er3; mov.b #2, r3l (er3 = 2)
    osc3_entry.bcc16(0x00, "osc_common_run")              # bra osc_common_run

    # 0b. S6b_Osc2Cave @ 0x12502 (566 B cap; 169 B used -> 396 B contiguous free @ 0x125AC..0x12737!)
    s6b_send = H8Asm(STAGE6B_OSC2_CAVE, 566, "S6b_Osc2Cave_Send")
    s6b_send.mark("s6_lfo3_send")
    s6b_send.emit(0x6D, 0xF2, 0x6D, 0xF4, 0x01, 0x00, 0x6D, 0xF5)  # push.w r2; push.w r4; push.l er5
    s6b_send.bsr16("HI08_INIT")                           # er5 = 0x600000, invalidate @0x17B7C = 0xFFFF
    # Wave -> X:$0500 (patch[0xAE] @ 0x18624; r4 auto-inc -> 0x0501)
    s6b_send.emit(0x6A, 0x21, 0x00, 0x01, 0x86, 0x24, 0xE1, 0x1F)  # r1h = patch[0xAE] & 0x1F
    s6b_send.emit(0x10, 0x01, 0x10, 0x01, 0x19, 0x99)     # r1h <<= 2; e1 = 0
    s6b_send.emit(0x7A, 0x11, 0x00, 0x04, 0x99, 0x00)     # er1 += 0x049900
    s6b_send.emit(0x79, 0x04, 0x05, 0x00)                 # r4 = 0x0500
    s6b_send.bsr16("HI08_WR_X")
    # Init Phase -> X:$0501 (patch[0xBC] @ 0x18632; r4 already == 0x0501, auto-inc -> 0x0502!)
    s6b_send.emit(0x6A, 0x21, 0x00, 0x01, 0x86, 0x32, 0xE1, 0x7F)  # r1h = patch[0xBC] & 0x7F (0..127)
    s6b_send.emit(0x10, 0x01, 0x18, 0x99, 0x0D, 0x19, 0x18, 0x11)  # r1h<<=1; r1l=0; e1=r1; r1h=0 -> phase << 17!
    s6b_send.bsr16("HI08_WR_X")
    # Rate -> X:$0502 (patch[0xAD] @ 0x18623; r4 already == 0x0502, preserved across lfo_calc_rate!)
    s6b_send.emit(0x6A, 0x20, 0x00, 0x01, 0x86, 0x23)     # r0h = patch[0xAD]
    s6b_send.bsr16("lfo_calc_rate")
    s6b_send.bsr16("HI08_WR_X")
    # Mode -> X:$0504 (patch[0xB5] bit 0 @ 0x1862B: 0=Bipolar $000000, 1=Unipolar $400000)
    s6b_send.emit(0x1A, 0x91)                             # er1 = 0 (Bipolar)
    s6b_send.emit(0x6A, 0x28, 0x00, 0x01, 0x86, 0x2B, 0x73, 0x08)  # r0l = patch[0xB5]; btst #0, r0l
    s6b_send.bcc8(0x47, "l3m_bip")
    s6b_send.emit(0x7A, 0x01, 0x40, 0x00, 0x00, 0x00)     # er1 = 0x40000000 ($400000 Unipolar)
    s6b_send.mark("l3m_bip")
    s6b_send.emit(0x79, 0x04, 0x05, 0x04)                 # r4 = 0x0504
    s6b_send.bsr16("HI08_WR_X")                           # r4 auto-inc -> 0x0505!
    # v1.7.1 LFO 3 Delay -> X:$0505 (patch[0x59] @ 0x185CF, 0..127; r4 already == 0x0505!)
    s6b_send.emit(0x6A, 0x28, 0x00, 0x01, 0x85, 0xCF, 0xE8, 0x7F)  # r0l = patch[0x59] & 0x7F
    s6b_send.jsr24("lfo_calc_delay")                      # er1 = stock exp delay curve (@0x17A90; Delay=0 -> $10C800/$12C000!)
    s6b_send.bsr16("HI08_WR_X")                           # write X_LFO3_DELAY (X:$0505)!
    # Depth -> X:$0507 (patch[0xAF] @ 0x18625; r4 auto-inc -> 0x0508!)
    s6b_send.emit(0x6A, 0x21, 0x00, 0x01, 0x86, 0x25, 0xE1, 0x7F)  # r1h = patch[0xAF] & 0x7F
    s6b_send.emit(0x0C, 0x19, 0x10, 0x09, 0x0D, 0x19, 0x18, 0x11)  # r1l=v<<1; e1=r1; r1h=0 -> $000000..$7FFE00
    s6b_send.emit(0x79, 0x04, 0x05, 0x07)                 # r4 = 0x0507
    s6b_send.bsr16("HI08_WR_X")
    # Dest -> X:$0508 (patch[0xB4] @ 0x1862A; 0..7 where 7=OFF; r4 already == 0x0508, auto-inc -> 0x0509!)
    s6b_send.emit(0x1A, 0x91, 0x6A, 0x21, 0x00, 0x01, 0x86, 0x2A, 0xA1, 0x07)  # er1=0; r1h=patch[0xB4]; cmp #7
    s6b_send.bcc8(0x43, "l3d_ok")
    s6b_send.emit(0x18, 0x11)                             # clamp >7 -> 0
    s6b_send.mark("l3d_ok")
    s6b_send.bsr16("HI08_WR_X")
    # v1.6.0a Filter Character -> X:$0509 (patch[0xB2] & 0x07 @ 0x18628; r4 already == 0x0509!)
    s6b_send.emit(0x1A, 0x91, 0x6A, 0x21, 0x00, 0x01, 0x86, 0x28, 0xE1, 0x07)  # er1=0; r1h=patch[0xB2]&7
    s6b_send.bsr16("HI08_WR_X")
    # v1.6.0b 3-Slot Mod Matrix -> X:$050D..$0516 (chained so boot, patch recall & live edits auto-stream!)
    s6b_send.bsr16("mm_hi08_send")
    s6b_send.emit(0x01, 0x00, 0x6D, 0x75, 0x6D, 0x74, 0x6D, 0x72, 0x54, 0x70)  # pop.l er5; pop.w r4; pop.w r2; rts
    s6b_send.mark("STR_L3_PHASE")
    s6b_send.emit(*b"LFO 3 Init Phase\x00\x00")           # 17 B + 1 B even pad

    # v2.0.0 Filter Type Button Max=3 Hook (0x073B2 -> jsr @s7_filt_type_max; 28 B)
    # In Synth Mode (@0x1D288==0x29) & Filter Type ctrl ((@(0x15,er6)&0x3F)==0x31), expand max 2 -> 3 (LP/BP/HP/Notch)!
    s6b_send.mark("s7_filt_type_max")
    s6b_send.emit(0x6E, 0x61, 0x00, 0x12)                 # mov.b @(0x12, er6), r1h (stock max)
    s6b_send.emit(0x6A, 0x20, 0x00, 0x01, 0xD2, 0x88, 0xA0, 0x29)  # Synth Mode?
    s6b_send.bcc8(0x46, "ftm_rts")
    s6b_send.emit(0x6E, 0x60, 0x00, 0x15, 0xE0, 0x3F, 0xA0, 0x31)  # bit5 + fmt ID 0x11 == Filter Type!
    s6b_send.bcc8(0x46, "ftm_rts")
    s6b_send.emit(0xF1, 0x03)                             # max = 3 (LP/BP/HP/Notch; Phaser moved to FX Block 2!)
    s6b_send.mark("ftm_rts")
    s6b_send.emit(0x54, 0x70)                             # rts

    # v1.6.0b / v1.7.0 Mod Matrix HI08 Streamer (X:$050D X_MM_ANY + X:$050E..$0516 3x3 unpacked slots)
    # Called from s6_lfo3_send (er5 = 0x600000 already initialized!). Preserves er3, er5, er6!
    s6b_send.mark("mm_hi08_send")
    s6b_send.emit(0x01, 0x00, 0x6D, 0xF3)                 # push.l er3
    # Compute X_MM_ANY = (patch[0x8B] | patch[0x47] | patch[0x60]) & 0x7F -> X:$050D (auto-inc r4 -> 0x050E!)
    s6b_send.emit(0x1A, 0x91)                             # er1 = 0
    s6b_send.emit(0x6A, 0x21, 0x00, 0x01, 0x86, 0x01)     # r1h = patch[0x8B] (M1 depth)
    s6b_send.emit(0x6A, 0x28, 0x00, 0x01, 0x85, 0xBD, 0x14, 0x81)  # r1h |= patch[0x47] (M2 depth)
    s6b_send.emit(0x6A, 0x28, 0x00, 0x01, 0x85, 0xD6, 0x14, 0x81, 0xE1, 0x7F)  # r1h |= patch[0x60]; &= 0x7F
    s6b_send.emit(0x79, 0x04, 0x05, 0x0D)                 # r4 = 0x050D (X_MM_ANY)
    s6b_send.bsr16("HI08_WR_X")                           # write X_MM_ANY; r4 auto-inc -> 0x050E!
    # Loop i = 0..2 over MM_SLOT_OFFS[2*i..2*i+1] -> stream [src_off, dst_id, depth_q23]
    s6b_send.movl_imm(3, "MM_SLOT_OFFS")                  # er3 = &MM_SLOT_OFFS (6 B)
    s6b_send.emit(0xF2, 0x03)                             # r2h = 3 slots
    s6b_send.mark("mm_tx_lp")
    s6b_send.emit(0x1A, 0x80, 0x6C, 0x38, 0x7A, 0x10, 0x00, 0x01, 0x85, 0x76)  # er0 = 0x18576 + cfg_off
    s6b_send.emit(0x68, 0x0A)                             # r2l = patch[cfg_off] (packed (src<<4)|dst)
    # Word 0: src_off = MM_SRC_DSP_LUT[(cfg >> 4) & 7] (reuses C7 SHR4_R0L!)
    s6b_send.emit(0x1A, 0x80, 0x0C, 0xA8)
    s6b_send.jsr24("SHR4_R0L")
    s6b_send.emit(0xE8, 0x07)
    s6b_send.emit(0x7A, 0x10)                             # add.l #MM_SRC_DSP_LUT, er0
    s6b_send.fixups.append((len(s6b_send.buf), "MM_SRC_DSP_LUT", 4))
    s6b_send.emit(0, 0, 0, 0)
    s6b_send.emit(0x1A, 0x91, 0x68, 0x01)                 # er1 = 0; r1h = src_off (0..8)
    s6b_send.bsr16("HI08_WR_X")
    # Word 1: dst_id = cfg & 0x0F (clamp >14 -> 0)
    s6b_send.emit(0x1A, 0x91, 0x0C, 0xA1, 0xE1, 0x0F, 0xA1, 0x0E)  # er1=0; r1h=cfg&0xF; cmp #14
    s6b_send.bcc8(0x43, "mm_dok")                         # bls mm_dok
    s6b_send.emit(0x18, 0x11)                             # clamp >14 -> 0 (OFF)
    s6b_send.mark("mm_dok")
    s6b_send.bsr16("HI08_WR_X")
    # Word 2: depth_q23 = (s7(patch[dep_off]) << 17) -> top byte r1h = (dep & 0x7F) << 1 -> e1=r1; r1h=0!
    s6b_send.emit(0x1A, 0x80, 0x6C, 0x38, 0x7A, 0x10, 0x00, 0x01, 0x85, 0x76)  # er0 = 0x18576 + dep_off
    s6b_send.emit(0x68, 0x01, 0x10, 0x01, 0x18, 0x99, 0x0D, 0x19, 0x18, 0x11)  # r1h=dep<<1; r1l=0; e1=r1; r1h=0
    s6b_send.bsr16("HI08_WR_X")
    s6b_send.emit(0x1A, 0x02)                             # dec.b r2h
    s6b_send.bcc8(0x46, "mm_tx_lp")
    s6b_send.emit(0x01, 0x00, 0x6D, 0x73, 0x54, 0x70)     # pop.l er3; rts

    # v1.7.0 Shared Matrix LCD Renderer (Line 1: "M1:*ENV2 > CUTOF", Line 2: " Depth: +36" / "*Depth: OFF")
    # mm_draw_menu: shows '*' cursor (r4l=1); mm_draw_common: caller sets r4l (1=Menu, 0=Live Control Popup)
    s6b_send.mark("mm_draw_menu")
    s6b_send.emit(0xFC, 0x01)                             # mov.b #1, r4l (show '*' cursor)
    s6b_send.mark("mm_draw_common")
    s6b_send.emit(0x01, 0x00, 0x6D, 0xF2, 0x01, 0x00, 0x6D, 0xF3, 0x01, 0x00, 0x6D, 0xF5)  # push er2,er3,er5
    s6b_send.bsr16("mm_get_slot_ptrs")                    # er2=&cfg, er3=&dep (preserves r4l!)
    s6b_send.jsr24("LCD_LINE1_POS")                       # Line 1 Col 0
    s6b_send.emit(0xFE, 0x4D)                             # 'M'
    s6b_send.jsr24("LCD_PUTCH")
    s6b_send.emit(0x6A, 0x0E, 0xF4, 0x0C, 0x8E, 0x31)     # '1' + mm_slot
    s6b_send.jsr24("LCD_PUTCH")
    s6b_send.emit(0xFE, 0x3A)                             # ':'
    s6b_send.jsr24("LCD_PUTCH")
    s6b_send.emit(0xF8, 0x00)                             # field 0 = *SRC (Col 3)
    s6b_send.bsr16("mm_put_star")
    # 4-char SRC name (Cols 4..7): er5 = MM_SRC_NAMES + 4*((@er2 >> 4) & 7)
    s6b_send.emit(0x1A, 0xD5, 0x68, 0x2D, 0x11, 0x0D, 0x11, 0x0D, 0xED, 0x1C)  # r5l = 4*src
    s6b_send.emit(0x7A, 0x15)                             # add.l #MM_SRC_NAMES, er5
    s6b_send.fixups.append((len(s6b_send.buf), "MM_SRC_NAMES", 4))
    s6b_send.emit(0, 0, 0, 0)
    s6b_send.emit(0xF0, 0x04)                             # r0h = 4 chars
    s6b_send.bsr16("mm_putN")
    # " >" (2 chars: Cols 8..9 via STR_MM_ARROW!)
    s6b_send.movl_imm(6, "STR_MM_ARROW")
    s6b_send.jsr24("LCD_PRINT_STR")
    s6b_send.emit(0xF8, 0x01)                             # field 1 = *DST (Col 10)
    s6b_send.bsr16("mm_put_star")
    # 5-char DST name (Cols 11..15): er5 = MM_DST_NAMES + 5*(@er2 & 0x0F, clamp >14 -> 0)
    s6b_send.emit(0x1A, 0xD5, 0x68, 0x2D, 0xED, 0x0F, 0xAD, 0x0E)
    s6b_send.bcc8(0x43, "mmd_ok")
    s6b_send.emit(0x18, 0xDD)
    s6b_send.mark("mmd_ok")
    s6b_send.emit(0x0C, 0xD8, 0x10, 0x0D, 0x10, 0x0D, 0x08, 0x8D)  # r5l = 5 * dst (max 70 <= 255!)
    s6b_send.emit(0x7A, 0x15)                             # add.l #MM_DST_NAMES, er5
    s6b_send.fixups.append((len(s6b_send.buf), "MM_DST_NAMES", 4))
    s6b_send.emit(0, 0, 0, 0)
    s6b_send.emit(0xF0, 0x05)                             # r0h = 5 chars!
    s6b_send.bsr16("mm_putN")
    # Line 2: LCD_CLR_L2 (0x06E4C, zero bleed!) + "*Depth: " + "OFF" / signed -64..+63!
    s6b_send.jsr24("LCD_CLR_L2")
    s6b_send.jsr24("LCD_LINE2_POS")
    s6b_send.emit(0xF8, 0x02)                             # field 2 = *Depth
    s6b_send.bsr16("mm_put_star")
    s6b_send.movl_imm(6, "STR_MM_DEPTH")                  # "Depth: "
    s6b_send.jsr24("LCD_PRINT_STR")
    s6b_send.emit(0x68, 0x3E, 0xEE, 0x7F)                 # r6l = @er3 & 0x7F (0 = OFF!)
    s6b_send.bcc8(0x46, "mm_s8")
    s6b_send.movl_imm(6, "STR_MM_OFF")                    # "OFF"
    s6b_send.jsr24("LCD_PRINT_STR")
    s6b_send.bcc8(0x40, "mm_dr_dn")
    s6b_send.mark("mm_s8")
    s6b_send.emit(0x10, 0x0E, 0x11, 0x8E)                 # shll.b r6l; shar.b r6l (sign-extend 7-bit -> -64..+63!)
    s6b_send.jsr24("LCD_PRINT_S8")                        # stock 0x0895A signed 3-char printer (+36 / -64)!
    s6b_send.mark("mm_dr_dn")
    s6b_send.emit(0x01, 0x00, 0x6D, 0x75, 0x01, 0x00, 0x6D, 0x73, 0x01, 0x00, 0x6D, 0x72, 0x54, 0x70)

    # 0b2. v2.0.0 s7_filt_type_str (16 B, Notch only) + PHASER_P1 (48 B) + STR_PH_RATE (14 B) in Delay_P1 (< 0x10000: 78 / 82 B!)
    s7_ft_str = H8Asm(STAGE7_DELAY_P1_CAVE, 82, "S7_DelayP1_TypeStr")
    s7_ft_str.mark("s7_filt_type_str")
    s7_ft_str.emit(0xAE, 0x03)                            # cmp.b #3, r6l
    s7_ft_str.bcc8(0x47, "ft_notch")
    s7_ft_str.jmp24("ORIG_98D0")                          # 0..2 -> stock LOW-PASS / BAND-PASS / HIGH-PASS
    s7_ft_str.mark("ft_notch")
    s7_ft_str.movl_imm(6, "STR_NOTCH")                    # 3 -> "NOTCH    " (in Dead04FB0!)
    s7_ft_str.emit(0x54, 0x70)
    # v2.0.0 Phaser Page 1 Quick-Edit (Menu LED OFF, linked from Chor_Level 0x0A74E -> next PHASER_P2 @ 0x087A2!)
    assert (s7_ft_str.pc() & 1) == 0, "PHASER_P1_DESC must be even-aligned"
    ph_p1_desc_addr = s7_ft_str.pc()
    ph_p1_cfg_addr = ph_p1_desc_addr + 20
    ph_p1_enter_addr = ph_p1_cfg_addr + 18
    str_ph_rate_addr = ph_p1_enter_addr + 10
    s7_ft_str.mark("phaser_p1_desc")
    for w in (
        str_ph_rate_addr,     # +0x00 line1_str ("Phaser Rate :")
        0xA74A,               # +0x02 prev_page (Chor_Level -> "Phaser Level:")
        0x87A2,               # +0x04 next_page (PHASER_P2 @ Dead087A2 -> Menu LED!)
        ph_p1_enter_addr,     # +0x06 on_enter_fn
        0x0000,               # +0x08 on_page_btn_fn (0 = Quick-Edit, matches Dist P1)
        0x0000,               # +0x0A
        0x6658,               # +0x0C on_save_fn
        0xA860,               # +0x0E line2_str ("Feedback:" in S5_ChorMega tail!)
        0x0000,               # +0x10
        0x0000,               # +0x12
    ):
        s7_ft_str.emit(*w.to_bytes(2, "big"))
    s7_ft_str.mark("phaser_p1_cfg")
    s7_ft_str.emit(0, 0, 0, 0)                            # +0x00 runtime FX base ptr (populated by 0x0A5FA)
    s7_ft_str.emit(0x16, 0x19)                            # +0x04 fx_off1=0x16 (Rate), +0x05 fx_off2=0x19 (Feedback)
    for w in (
        0x0D00,               # +0x06 pos1 (row 0, col 13)
        0x0D01,               # +0x08 pos2 (row 1, col 13)
        0xB06E,               # +0x0A draw1 (Line 1 unsigned 0..127)
        0xB0BA,               # +0x0C draw2 (Line 2 signed -64..+63)
        0xAF44,               # +0x0E knob1 (Rate 0..127 writer + redraw)
        0xAF4A,               # +0x10 knob2 (Feedback -64..+63 writer + redraw)
    ):
        s7_ft_str.emit(*w.to_bytes(2, "big"))
    s7_ft_str.mark("phaser_p1_enter")                     # 10 B (matches Dist P1 @ 0xAB28)
    s7_ft_str.movl_imm(6, "phaser_p1_cfg")
    s7_ft_str.bcc16(0x00, "FX_EDIT_ENTER")
    s7_ft_str.mark("STR_PH_RATE")                         # 14 B (total 78 / 82 B -> 4 B spare!)
    s7_ft_str.emit(*b"Phaser Rate :\x00")

    # 0b2a. v2.0.0 Phaser Page 2 Menu in Dead087A2 (< 0x10000: 52 / 52 B exact, Menu LED ON!)
    ph_p2 = H8Asm(0x087A2, 52, "S8_PhaserP2_087A2")
    ph_p2.mark("phaser_p2_desc")                          # 0x087A2 (20 B)
    for w in (
        0xA86A,               # +0x00 line1_str ("Stereo Sprd :" in S5_ChorMega tail!)
        0x0000,               # +0x02 prev_page (NULL, matches Dist P2 & EQ P2)
        0x0000,               # +0x04 next_page (NULL, 1 Menu page)
        0x87C8,               # +0x06 on_enter_fn (phaser_p2_enter)
        0x75C8,               # +0x08 on_page_btn_fn (Menu handler -> Menu LED ON!)
        0x0000,               # +0x0A
        0x6658,               # +0x0C on_save_fn
        0xA878,               # +0x0E line2_str ("Sweep Center:" in S5_ChorMega tail!)
        0x0000,               # +0x10
        0x0000,               # +0x12
    ):
        ph_p2.emit(*w.to_bytes(2, "big"))
    ph_p2.mark("phaser_p2_cfg")                           # 0x087B6 (18 B)
    ph_p2.emit(0, 0, 0, 0)                                # +0x00 runtime FX base ptr (populated by 0x0A5FA)
    ph_p2.emit(0x17, 0x18)                                # +0x04 fx_off1=0x17 (Stereo Spread), +0x05 fx_off2=0x18 (Sweep Center)
    for w in (
        0x0D00,               # +0x06 pos1 (row 0, col 13)
        0x0D01,               # +0x08 pos2 (row 1, col 13)
        0xB06E,               # +0x0A draw1 (Line 1 unsigned 0..127)
        0xB086,               # +0x0C draw2 (Line 2 unsigned 0..127)
        0xAF44,               # +0x0E knob1 (Stereo Spread 0..127 writer + redraw)
        0xAF44,               # +0x10 knob2 (Sweep Center 0..127 writer + redraw)
    ):
        ph_p2.emit(*w.to_bytes(2, "big"))
    ph_p2.mark("phaser_p2_enter")                         # 0x087C8 (14 B -> ends 0x087D6 exact!)
    ph_p2.bsr16("SAVE_MENU_SCREEN")                       # returns to Page 2 after Phaser Level knob
    ph_p2.movl_imm(6, "phaser_p2_cfg")
    ph_p2.bcc16(0x00, "FX_EDIT_ENTER")

    # 0b2b. Dead04FB0 (0x04FB0..0x04FBB, 10 / 12 B < 0x10000): STR_NOTCH ("NOTCH    \0")
    mm_04fb0 = H8Asm(STAGE7B_MM_04FB0_CAVE, 12, "S7b_04FB0_NotchStr")
    mm_04fb0.mark("STR_NOTCH")
    mm_04fb0.emit(*b"NOTCH    \x00")                      # 10 B (2 B spare!)

    # 0b3. v1.6.0b MM_DESC (<0x10000) + trampolines + LUTs + strings in Reverb_P1 part A (58 / 60 B!)
    mm_revp1 = H8Asm(STAGE7B_MM_REVP1_CAVE, 60, "S7b_RevP1_MMDesc")
    mm_revp1.mark("MM_DESC")                              # 20 B screen descriptor (< 0x10000!)
    mm_desc_base = STAGE7B_MM_REVP1_CAVE
    for w in (
        0x0000,               # +0x00 line1_str
        0x0000,               # +0x02 prev_page
        0x0000,               # +0x04 next_page
        mm_desc_base + 20,    # +0x06 on_enter -> mm_tramp_enter
        mm_desc_base + 24,    # +0x08 on_page_btn -> mm_tramp_page (@0x190EC)
        mm_desc_base + 28,    # +0x0A on_encoder -> mm_tramp_enc (@0x190F4)
        0x6658,               # +0x0C on_write -> stock WRITE (@0x190F8)
        0x0000,               # +0x0E line2_str
        0x4FBC,               # +0x10 on_prog_btn -> stock Prog Up/Down (@0x190F0)
        0x0000,               # +0x12
    ):
        mm_revp1.emit(*w.to_bytes(2, "big"))
    mm_revp1.jmp24("mm_draw_menu")                        # +20 (4 B): mm_tramp_enter
    mm_revp1.jmp24("mm_page_btn")                         # +24 (4 B): mm_tramp_page
    mm_revp1.jmp24("mm_enc_turn")                         # +28 (4 B): mm_tramp_enc
    mm_revp1.mark("MM_SLOT_OFFS")                         # 6 B: M1(7C,8B), M2(D0,47), M3(5F,60)
    mm_revp1.emit(0x7C, 0x8B, 0xD0, 0x47, 0x5F, 0x60)
    mm_revp1.mark("MM_SRC_DSP_LUT")                       # 8 B: UI 0..7 -> Y_MM_SRCS($66..$6E) offsets (skips $68!)
    mm_revp1.emit(6, 7, 3, 4, 5, 8, 1, 0)
    mm_revp1.mark("STR_MM_DEPTH")                         # 8 B
    mm_revp1.emit(*b"Depth: \x00")
    mm_revp1.mark("STR_MM_OFF")                           # 4 B
    mm_revp1.emit(*b"OFF\x00")

    # 0b3b. Reverb_P1 part B (0x0A6EE..0x0A6F7, 3 / 10 B): STR_MM_ARROW (" >\0", v1.7.0 5-char DST layout!)
    mm_revp1b = H8Asm(STAGE7B_MM_REVP1B_CV, 10, "S7b_RevP1B_Arrow")
    mm_revp1b.mark("STR_MM_ARROW")                        # 3 B (" >\0", 7 B spare!)
    mm_revp1b.emit(*b" >\x00")

    # 0b3c. v1.7.0 Mega-Cave 2: Osc 1/2/3 PitchMod Dedup (0x11CD4..0x11E71 -> frees 224 B @ 0x11D92!)
    #       Hosts relocated v1.6.0b routines (freeing 0x087A2, 0x09BA6, 0x09EC2, 0x0A860 = +180 B < 0x10000!) + mm_putN
    s7c_mod_br = H8Asm(STAGE7C_MOD_BR_ADDR, 8, "S7c_OscModBr")
    s7c_mod_br.bcc16(0x00, "osc_mod_drv")                 # 4 B: bra.w osc_mod_drv (0x11D58)
    s7c_mod_br.emit(0x00, 0x00, 0x00, 0x00)               # 4 B: clean nop pad

    s7c_mod_drv = H8Asm(STAGE7C_MOD_DRV_ADDR, 60, "S7c_OscModDrv")
    s7c_mod_drv.emit(0x54, 0x70)                          # 0x11D56: rts (terminates shared 122 B OscMod body!)
    s7c_mod_drv.mark("osc_mod_drv")                       # 0x11D58 (58 B -> ends 0x11D92!)
    s7c_mod_drv.emit(0x01, 0x00, 0x6D, 0xF4, 0x0F, 0xE4)  # push.l er4; mov.l er6, er4 (strided patch_base)
    s7c_mod_drv.emit(0xFA, 0x37, 0xF2, 0x03)              # r2l = 0x37 (HI08 addr), r2h = 3 oscs
    s7c_mod_drv.mark("om_lp")
    s7c_mod_drv.emit(0x6D, 0xF2)                          # push.w r2
    s7c_mod_drv.emit(0x6E, 0x49, 0x00, 0x0A)              # mov.b @(0x0A:16, er4), r1l (patch[0x0A + 8*i])
    s7c_mod_drv.bsr16("OSC_MOD_BODY")                     # shared 122 B PitchMod body -> er1 (er4/er6 untouched!)
    s7c_mod_drv.emit(0x6D, 0x72)                          # pop.w r2
    s7c_mod_drv.emit(0x01, 0x00, 0x6D, 0xF4)              # push.l er4
    s7c_mod_drv.emit(0x0C, 0xAC, 0x18, 0x44)              # r4l = r2l; r4h = 0 -> r4 = 0x0037/42/4D
    s7c_mod_drv.bsr16("HI08_VOICE_WR")                    # write HI08!
    s7c_mod_drv.emit(0x01, 0x00, 0x6D, 0x74)              # pop.l er4
    s7c_mod_drv.emit(0x7A, 0x14, 0x00, 0x00, 0x00, 0x08)  # add.l #8, er4
    s7c_mod_drv.emit(0x8A, 0x0B, 0x1A, 0x02)              # add.b #0x0B, r2l; dec.b r2h
    s7c_mod_drv.bcc8(0x46, "om_lp")                       # bne om_lp
    s7c_mod_drv.emit(0x01, 0x00, 0x6D, 0x74)              # pop.l er4
    s7c_mod_drv.bcc16(0x00, "FILT_MOD_CONT")              # bra.w 0x11E72 (stock Filter Mod!)

    s7c_mod_cave = H8Asm(STAGE7C_MOD_CAVE_ADDR, 224, "S7c_OscModCave")
    # Relocated from 0x087A2 (<0x10000): mm_control_knob (52 B)
    s7c_mod_cave.mark("mm_control_knob")
    s7c_mod_cave.emit(0x6A, 0x28, 0x00, 0x01, 0xD2, 0x88, 0xA8, 0x29)  # Synth Mode?
    s7c_mod_cave.bcc8(0x47, "ck_syn")
    s7c_mod_cave.jmp24("ORIG_7F98")                                    # non-Synth -> 100% stock!
    s7c_mod_cave.mark("ck_syn")
    s7c_mod_cave.emit(0x0C, 0x49, 0x89, 0xC0, 0xE9, 0x7F)              # r1l = (r4h - 0x40) & 0x7F
    s7c_mod_cave.bsr16("mm_get_slot_ptrs")                             # er3 = &patch_dep (preserves r1l!)
    s7c_mod_cave.emit(0x68, 0xB9)                                      # mov.b r1l, @er3
    s7c_mod_cave.bsr16("s6_lfo3_send")                                 # stream Mod Matrix HI08 immediately!
    s7c_mod_cave.emit(0x01, 0x00, 0x6B, 0x20, 0x00, 0x01, 0x90, 0xD8)  # er0 = @0x190D8
    s7c_mod_cave.emit(0x7A, 0x20)                                      # cmp.l #MM_DESC, er0
    s7c_mod_cave.fixups.append((len(s7c_mod_cave.buf), "MM_DESC", 4))
    s7c_mod_cave.emit(0, 0, 0, 0)
    s7c_mod_cave.bcc8(0x46, "ck_pop")
    s7c_mod_cave.bcc16(0x00, "mm_draw_menu")                           # inside Matrix -> redraw in-place!
    s7c_mod_cave.mark("ck_pop")
    s7c_mod_cave.jmp24("mm_ctrl_popup")
    # Relocated from 0x09BA6 (<0x10000): mm_get_slot_ptrs (36 B)
    s7c_mod_cave.mark("mm_get_slot_ptrs")
    s7c_mod_cave.emit(0x1A, 0x80, 0x6A, 0x08, 0xF4, 0x0C, 0x10, 0x08)  # er0=0; r0l=@0xFFF40C<<1 (0,2,4)
    s7c_mod_cave.emit(0x7A, 0x10)                                      # add.l #MM_SLOT_OFFS, er0
    s7c_mod_cave.fixups.append((len(s7c_mod_cave.buf), "MM_SLOT_OFFS", 4))
    s7c_mod_cave.emit(0, 0, 0, 0)
    s7c_mod_cave.emit(0x1A, 0xA2, 0x6C, 0x0A, 0x7A, 0x12, 0x00, 0x01, 0x85, 0x76)  # er2 = 0x18576 + cfg_off
    s7c_mod_cave.emit(0x1A, 0xB3, 0x68, 0x0B, 0x7A, 0x13, 0x00, 0x01, 0x85, 0x76)  # er3 = 0x18576 + dep_off
    s7c_mod_cave.emit(0x54, 0x70)                                      # rts
    # Relocated from 0x09EC2 (<0x10000): MM_SRC_NAMES (32 B) + mm_put_star (20 B)
    s7c_mod_cave.mark("MM_SRC_NAMES")
    s7c_mod_cave.emit(*b"LFO1LFO2LFO3ENV1ENV2VELOAFTTMODW")
    s7c_mod_cave.mark("mm_put_star")                                   # r4l=show_cursor, r0l=field_id -> '*' or ' '
    s7c_mod_cave.emit(0xFE, 0x20, 0x0C, 0xCC)                          # r6l=' '; tst r4l
    s7c_mod_cave.bcc8(0x47, "ps_go")
    s7c_mod_cave.emit(0x6A, 0x00, 0xF4, 0x0D, 0x1C, 0x80)              # r0h=@0xFFF40D; cmp r0l, r0h
    s7c_mod_cave.bcc8(0x46, "ps_go")
    s7c_mod_cave.emit(0xFE, 0x2A)                                      # '*'
    s7c_mod_cave.mark("ps_go")
    s7c_mod_cave.jmp24("LCD_PUTCH")
    # Relocated from 0x0A860 (<0x10000): mm_sel_install (38 B)
    s7c_mod_cave.mark("mm_sel_install")
    s7c_mod_cave.emit(0x1A, 0x80, 0x01, 0x00, 0x6B, 0xA0, 0x00, 0x01, 0x91, 0x16)  # @0x19116 = 0
    s7c_mod_cave.emit(0x6B, 0x80, 0xF4, 0x0A)                          # zero [C][V] caches
    s7c_mod_cave.emit(0xF8, 0x01)                                      # r0l = 1 (Play/Synth mode)
    s7c_mod_cave.movl_imm(5, "MM_DESC")                                # er5 = MM_DESC (<0x10000!)
    s7c_mod_cave.jsr24("ORIG_70E0")                                    # install screen & call mm_draw_menu!
    s7c_mod_cave.emit(0x79, 0x06, 0x00, 0xFA, 0x6B, 0x86, 0x47, 0x30, 0x54, 0x70)  # blink Play/Synth LED; rts!
    # Parameterized N-char LCD printer (12 B; r0h = char count 4 or 5, er5 = src ptr)
    s7c_mod_cave.mark("mm_putN")
    s7c_mod_cave.emit(0x6C, 0x5E)                                      # mov.b @er5+, r6l
    s7c_mod_cave.jsr24("LCD_PUTCH")
    s7c_mod_cave.emit(0x1A, 0x00)                                      # dec.b r0h
    s7c_mod_cave.bcc8(0x46, "mm_putN")
    s7c_mod_cave.emit(0x54, 0x70)                                      # rts
    # v2.0.0 Phaser HI08 Unsigned (0..127 -> $000000..$7FFE00) & Signed ((v-64)<<17 -> $800000..$7E0000) Helpers (28 B -> 218/224 B!)
    s7c_mod_cave.mark("ph_u7_wr")                                      # 14 B: r1h = 0..127 -> tail-call HI08_WR_X
    s7c_mod_cave.emit(0xE1, 0x7F, 0x0C, 0x19, 0x10, 0x09, 0x0D, 0x19, 0x18, 0x11)
    s7c_mod_cave.bcc16(0x00, "HI08_WR_X")
    s7c_mod_cave.mark("ph_s7_wr")                                      # 14 B: r1h = 0..127 (center 64) -> signed Q23 -> tail-call HI08_WR_X
    s7c_mod_cave.emit(0x81, 0xC0, 0x10, 0x01, 0x18, 0x99, 0x0D, 0x19, 0x18, 0x11)
    s7c_mod_cave.bcc16(0x00, "HI08_WR_X")

    # 0b3d. v1.7.0 Mega-Cave 1: Osc 1/2/3 Pitch Dedup (0x11F56..0x121F1 -> frees 382 B @ 0x12074!)
    #       Hosts MM_DST_NAMES (15x5 = 76 B), mm_enc_turn (110 B), osc_semi_chk/pot/enc (62 B), s7_filt_notch+Phaser (64 B)
    s7c_pit_br = H8Asm(STAGE7C_PIT_BR_ADDR, 6, "S7c_OscPitchBr")
    s7c_pit_br.bcc16(0x00, "osc_pitch_drv")                            # 4 B: bra.w osc_pitch_drv (0x1202E)
    s7c_pit_br.emit(0x00, 0x00)                                        # 2 B: clean nop pad

    s7c_pit_drv = H8Asm(STAGE7C_PIT_DRV_ADDR, 72, "S7c_OscPitchDrv")
    s7c_pit_drv.emit(0x54, 0x70)                                       # 0x1202C: rts (terminates shared 208 B Pitch body!)
    s7c_pit_drv.mark("osc_pitch_drv")                                  # 0x1202E (70 B -> ends 0x12074!)
    s7c_pit_drv.emit(0x01, 0x00, 0x6D, 0xF4, 0x01, 0x00, 0x6D, 0xF6)   # push.l er4; push.l er6
    s7c_pit_drv.emit(0x0F, 0xE4, 0x19, 0x22, 0xFA, 0x35)               # er4=unmodified patch_base; r2h=0, r2l=0x35
    s7c_pit_drv.mark("op_lp")
    s7c_pit_drv.emit(0x6D, 0xF2)                                       # push.w r2
    s7c_pit_drv.emit(0x6B, 0x21, 0x00, 0x01, 0x7A, 0x86)               # displaced 0x11F56: mov.w @0x17A86, r1
    s7c_pit_drv.emit(0x0C, 0x20)                                       # mov.b r2h, r0h (osc_idx 0/1/2 for 0x11F64 nop!)
    s7c_pit_drv.bsr16("OSC_PITCH_BODY")                                # shared 208 B Pitch body -> er1 (er4/er6 untouched!)
    s7c_pit_drv.emit(0x6D, 0x72)                                       # pop.w r2
    s7c_pit_drv.emit(0x01, 0x00, 0x6D, 0xF4)                           # push.l er4
    s7c_pit_drv.emit(0x0C, 0xAC, 0x18, 0x44)                           # r4 = 0x0035/40/4B
    s7c_pit_drv.bsr16("HI08_VOICE_WR")                                 # write HI08!
    s7c_pit_drv.emit(0x01, 0x00, 0x6D, 0x74)                           # pop.l er4
    s7c_pit_drv.emit(0x7A, 0x16, 0x00, 0x00, 0x00, 0x08)               # add.l #8, er6 (strided Semitone/Detune/PB!)
    s7c_pit_drv.emit(0x8A, 0x0B, 0x0A, 0x02, 0xA2, 0x03)               # r2l+=0x0B; inc.b r2h; cmp.b #3, r2h
    s7c_pit_drv.bcc8(0x46, "op_lp")                                    # bne op_lp
    s7c_pit_drv.emit(0x01, 0x00, 0x6D, 0x76, 0x01, 0x00, 0x6D, 0x74, 0x54, 0x70)  # pop er6; pop er4; rts

    s7c_pit_cave = H8Asm(STAGE7C_PIT_CAVE_ADDR, 382, "S7c_OscPitchCave")
    # 1. v1.7.0 15 x 5-char Mod Matrix Destination Names (75 B + 1 B even pad = 76 B)
    mm_dst_5 = (
        b"OFF  " b"CUTOF" b"RESON" b"DRIVE" b"CHAR "
        b"PITCH" b"AMPRL" b"LFO1R" b"LFO2R" b"LFAMT"
        b"AMPDC" b"FLTDC" b"FLTSU" b"M2AMT" b"M3AMT"
    )
    assert len(mm_dst_5) == 75
    s7c_pit_cave.mark("MM_DST_NAMES")
    s7c_pit_cave.emit(*mm_dst_5, 0x00)                                 # 76 B (even-aligned!)
    # 2. v1.7.0 Osc Semitone -24..+24 hooks (shared predicate + pot scaler + encoder = 62 B!)
    s7c_pit_cave.mark("osc_semi_chk")                                  # Z=1 if Synth Mode & CC 40/48/56; clobbers r0l only!
    s7c_pit_cave.emit(0x6A, 0x28, 0x00, 0x01, 0xD2, 0x88, 0xA8, 0x29)  # @0x1D288 == 0x29 (Synth Mode)?
    s7c_pit_cave.bcc8(0x46, "osc_no")
    s7c_pit_cave.emit(0x6E, 0x68, 0x00, 0x10, 0xE8, 0x0F, 0xA8, 0x01)  # (@(0x10,er6) & 0x0F) == 1 (MIDI CC)?
    s7c_pit_cave.bcc8(0x46, "osc_no")
    s7c_pit_cave.emit(0x6E, 0x68, 0x00, 0x17)                          # r0l = @(0x17, er6) (CC#)
    s7c_pit_cave.emit(0xA8, 0x28)                                      # CC 40 (Osc 1 Semi)?
    s7c_pit_cave.bcc8(0x47, "osc_no")                                  # beq -> returns with Z=1!
    s7c_pit_cave.emit(0xA8, 0x30)                                      # CC 48 (Osc 2 Semi)?
    s7c_pit_cave.bcc8(0x47, "osc_no")                                  # beq -> returns with Z=1!
    s7c_pit_cave.emit(0xA8, 0x38)                                      # CC 56 (Osc 3 Semi)? (sets Z=1 if match, Z=0 else!)
    s7c_pit_cave.mark("osc_no")
    s7c_pit_cave.emit(0x54, 0x70)                                      # rts
    s7c_pit_cave.mark("osc_semi_pot")                                  # Hook @ 0x08AB8 (pot scaler): widen [52,76] -> [40,88]
    s7c_pit_cave.emit(0x6D, 0xF0)                                      # push.w r0 (CRITICAL: preserve r0=0x007F ADC span for 0x08AEA divxu.w r0,er1!)
    s7c_pit_cave.emit(0x6E, 0x61, 0x00, 0x12)                          # displaced 0x08AB8: mov.b @(0x12,er6), r1h
    s7c_pit_cave.bcc8(0x55, "osc_semi_chk")
    s7c_pit_cave.bcc8(0x46, "osp_rts")
    s7c_pit_cave.emit(0xF9, 0x28, 0x6A, 0xA9, 0x00, 0x01, 0xEB, 0x32)  # r1l = 40; @0x1EB32 = 40
    s7c_pit_cave.emit(0xF1, 0x58)                                      # r1h = 88 (caller 0x08AC0 stores @0x1EB33!)
    s7c_pit_cave.mark("osp_rts")
    s7c_pit_cave.emit(0x6D, 0x70, 0x54, 0x70)                          # pop.w r0; rts
    s7c_pit_cave.mark("osc_semi_enc")                                  # Hook @ 0x07F38 (encoder): widen [52,76] -> [40,88]
    s7c_pit_cave.emit(0x6E, 0x6D, 0x00, 0x11)                          # displaced 0x07F38: mov.b @(0x11,er6), r5l
    s7c_pit_cave.bcc8(0x55, "osc_semi_chk")
    s7c_pit_cave.bcc8(0x46, "ose_rts")
    s7c_pit_cave.emit(0x79, 0x05, 0x58, 0x28)                          # mov.w #0x5828, r5 (r5h=88 max, r5l=40 min!)
    s7c_pit_cave.mark("ose_rts")
    s7c_pit_cave.emit(0x54, 0x70)                                      # rts
    # 3. v2.0.0 Procedural 10x8 Filter LCD Graphic Notch (Type 3) Branch (32 B; Type 4 Phaser moved to FX Block 2!)
    s7c_pit_cave.mark("s7_filt_notch")
    s7c_pit_cave.emit(0xAB, 0x03)                                      # cmp.b #3, r3l (Type == 3 Notch?)
    s7c_pit_cave.bcc8(0x47, "fn_do")                                   # beq fn_do
    s7c_pit_cave.emit(0x0C, 0x48, 0x18, 0x28)                          # displaced flp: r0l = x - fc_col
    s7c_pit_cave.jmp24("C13_FLP_CONT")                                 # LP/BP/HP -> exact stock C13 path!
    s7c_pit_cave.mark("fn_do")
    s7c_pit_cave.emit(0x0C, 0x48, 0x18, 0x28)                          # diff = x - fc_col
    s7c_pit_cave.bcc8(0x4A, "fn_abs")
    s7c_pit_cave.emit(0x17, 0x88)                                      # r0l = |diff|
    s7c_pit_cave.mark("fn_abs")
    s7c_pit_cave.emit(0xFC, 0x03)                                      # default passband y = 3
    s7c_pit_cave.emit(0xA8, 0x00)                                      # |diff| == 0?
    s7c_pit_cave.bcc8(0x46, "fn_side")
    s7c_pit_cave.emit(0xFC, 0x07)                                      # deep V-dip bottom y = 7
    s7c_pit_cave.bcc8(0x40, "fn_plot")
    s7c_pit_cave.mark("fn_side")
    s7c_pit_cave.emit(0xA8, 0x01)                                      # |diff| == 1?
    s7c_pit_cave.bcc8(0x46, "fn_plot")
    s7c_pit_cave.emit(0xFC, 0x06, 0x18, 0xAC)                          # walls: y = 6 - res_h (falls through to fn_plot!)
    s7c_pit_cave.mark("fn_plot")
    s7c_pit_cave.jmp24("C13_FPL")                                      # -> plot_vline in C13!
    s7c_pit_cave.mark("STR_ARP_TDIV")
    s7c_pit_cave.emit(*b"Arp Time Div\x00\x00")                         # 13 B + 1 B even pad = 14 B
    # 4. v1.7.0 Mod Matrix Data/Value Encoder Handler (MM_DESC+0x0A, DST wrap 0..14; 110 B)
    s7c_pit_cave.mark("mm_enc_turn")
    s7c_pit_cave.emit(0xF8, 0x01, 0x6A, 0xA8, 0x00, 0x01, 0xD3, 0x03)  # @0x1D303 = 1
    s7c_pit_cave.emit(0x0C, 0xEE)                                      # delta r6l == 0?
    s7c_pit_cave.bcc8(0x46, "me_go")
    s7c_pit_cave.emit(0x54, 0x70)                                      # rts
    s7c_pit_cave.mark("me_go")
    s7c_pit_cave.bsr16("mm_get_slot_ptrs")                             # er2=&cfg, er3=&dep (preserves r6l!)
    s7c_pit_cave.emit(0x6A, 0x08, 0xF4, 0x0D)                          # r0l = @0xFFF40D (mm_field: 0=SRC, 1=DST, 2=Depth)
    s7c_pit_cave.bcc8(0x46, "me_chk1")
    # Field 0 (*SRC): wrap 0..7 in high nibble of @er2
    s7c_pit_cave.emit(0x68, 0x21, 0x0C, 0xE9)
    s7c_pit_cave.emit(0x10, 0x09, 0x10, 0x09, 0x10, 0x09, 0x10, 0x09)
    s7c_pit_cave.emit(0x08, 0x19, 0xE9, 0x70)
    s7c_pit_cave.emit(0xE1, 0x0F, 0x14, 0x91, 0x68, 0xA1)
    s7c_pit_cave.bcc8(0x40, "me_tx")
    s7c_pit_cave.mark("me_chk1")
    s7c_pit_cave.emit(0xA8, 0x01)                                      # Field 1 (*DST)?
    s7c_pit_cave.bcc8(0x46, "me_dep")
    # Field 1 (*DST): wrap 0..14 in low nibble of @er2
    s7c_pit_cave.emit(0x68, 0x21, 0x0C, 0x19, 0xE9, 0x0F, 0x08, 0xE9)
    s7c_pit_cave.bcc8(0x4A, "me_dp")
    s7c_pit_cave.emit(0xF9, 0x0E)                                      # <0 -> wrap to 14 (M3AMT)
    s7c_pit_cave.bcc8(0x40, "me_dst")
    s7c_pit_cave.mark("me_dp")
    s7c_pit_cave.emit(0xA9, 0x0F)                                      # >= 15?
    s7c_pit_cave.bcc8(0x45, "me_dst")                                  # bcs (0..14 ok)
    s7c_pit_cave.emit(0xF9, 0x00)                                      # >=15 -> wrap to 0 (OFF)
    s7c_pit_cave.mark("me_dst")
    s7c_pit_cave.emit(0xE1, 0xF0, 0x14, 0x91, 0x68, 0xA1)
    s7c_pit_cave.bcc8(0x40, "me_tx")
    # Field 2 (*Depth): sign-extend 7-bit -> 16-bit, add signed delta, clamp [-64..+63], store & 0x7F!
    s7c_pit_cave.mark("me_dep")
    s7c_pit_cave.emit(0x68, 0x39, 0x10, 0x09, 0x11, 0x89, 0x17, 0xD1)
    s7c_pit_cave.emit(0x17, 0xD6, 0x09, 0x61)
    s7c_pit_cave.emit(0x79, 0x21, 0xFF, 0xC0)
    s7c_pit_cave.bcc8(0x4C, "me_hi")
    s7c_pit_cave.emit(0xF9, 0x40)
    s7c_pit_cave.bcc8(0x40, "me_ds")
    s7c_pit_cave.mark("me_hi")
    s7c_pit_cave.emit(0x79, 0x21, 0x00, 0x3F)
    s7c_pit_cave.bcc8(0x4F, "me_dm")
    s7c_pit_cave.emit(0xF9, 0x3F)
    s7c_pit_cave.mark("me_dm")
    s7c_pit_cave.emit(0xE9, 0x7F)
    s7c_pit_cave.mark("me_ds")
    s7c_pit_cave.emit(0x68, 0xB9)
    s7c_pit_cave.mark("me_tx")
    s7c_pit_cave.bsr16("s6_lfo3_send")                                 # stream Mod Matrix HI08!
    s7c_pit_cave.bcc16(0x00, "mm_draw_menu")                           # redraw Matrix!
    # 5. v2.0.0 Global Stereo FX Phaser 5-Param HI08 Streamer (54 B -> 382/382 B exact!)
    #    Called from s6_lfo3_from_fx (er5 == 0x600000 live; Synth Part 1 FX struct == 0x0001B300!)
    #    Streams contiguous X:$04F5..$04F9: Rate, Mix, Stereo Spread, Feedback, Sweep Center.
    s7c_pit_cave.mark("phaser_hi08_send")
    s7c_pit_cave.emit(0x7A, 0x06, 0x00, 0x01, 0xB3, 0x00)              # er6 = 0x0001B300 (Part 1 Synth FX struct)
    s7c_pit_cave.emit(0x6E, 0x60, 0x00, 0x16)                          # r0h = FX+0x16 (Phaser Rate 0..127)
    s7c_pit_cave.bsr16("lfo_calc_rate")                                # er1 = exp rate (preserves er5, er6)
    s7c_pit_cave.emit(0x79, 0x04, 0x04, 0xF5)                          # r4 = 0x04F5 (X_PH_RATE)
    s7c_pit_cave.bsr16("HI08_WR_X")                                    # -> X:$04F5 (r4 auto-inc -> 0x04F6)
    s7c_pit_cave.emit(0x6E, 0x61, 0x00, 0x14)                          # r1h = FX+0x14 (Phaser Level/Mix)
    s7c_pit_cave.bsr16("ph_u7_wr")                                     # -> X:$04F6 (r4 -> 0x04F7)
    s7c_pit_cave.emit(0x6E, 0x61, 0x00, 0x17)                          # r1h = FX+0x17 (Stereo Spread)
    s7c_pit_cave.bsr16("ph_u7_wr")                                     # -> X:$04F7 (r4 -> 0x04F8)
    s7c_pit_cave.emit(0x6E, 0x61, 0x00, 0x19)                          # r1h = FX+0x19 (Feedback)
    s7c_pit_cave.bsr16("ph_s7_wr")                                     # -> X:$04F8 (r4 -> 0x04F9)
    s7c_pit_cave.emit(0x6E, 0x61, 0x00, 0x18)                          # r1h = FX+0x18 (Sweep Center)
    s7c_pit_cave.bcc16(0x00, "ph_s7_wr")                               # -> X:$04F9 & tail-return!

    mm_cpop = H8Asm(STAGE7B_MM_15EDA_CAVE, 32, "S7b_15EDA_CtrlPopup")
    mm_cpop.mark("mm_ctrl_popup")
    mm_cpop.jsr24("s6_ui_prep")                           # clean FX menu exit + Synth popup flags
    mm_cpop.emit(0x19, 0x44, 0x6B, 0x84, 0xF4, 0x0A)      # r4=0; mov.w r4, @0xFFF40A:16 (zeroes [C][V] caches!)
    mm_cpop.jsr24("mm_draw_common")                       # r4l=0 -> no '*' cursor, L1 slot/route + L2 Depth/OFF!
    mm_cpop.jmp24("POPUP_ARM")                            # auto-return cleanly without latching Play/Synth LED!
    mm_cpop.mark("mm_fx_exit")                            # 14 B: exit FX menu LED if open (used by mm_select_btn!)
    mm_cpop.emit(0x6A, 0x28, 0x00, 0x00, 0xB2, 0x8E)      # mov.b @0xB28E, r0l
    mm_cpop.bcc8(0x47, "mfe_rts")
    mm_cpop.jsr24("ORIG_BAF6")
    mm_cpop.mark("mfe_rts")
    mm_cpop.emit(0x54, 0x70)                              # rts

    # 0b6. v1.6.0b mm_popup_ret (Dead16A06: 30 / 30 B; hooked at 0x080F6..0x080FF)
    mm_pret = H8Asm(STAGE7B_MM_16A06_CAVE, 30, "S7b_16A06_PopupRet")
    mm_pret.mark("mm_popup_ret")
    mm_pret.emit(0x01, 0x00, 0x6B, 0x20, 0x00, 0x01, 0x90, 0xD8)  # er0 = @0x190D8
    mm_pret.emit(0x7A, 0x20)                              # cmp.l #MM_DESC, er0
    mm_pret.fixups.append((len(mm_pret.buf), "MM_DESC", 4))
    mm_pret.emit(0, 0, 0, 0)
    mm_pret.bcc8(0x47, "pr_mm")                           # inside Matrix -> return cleanly to Matrix!
    mm_pret.emit(0x6A, 0x2E, 0x00, 0x01, 0xF2, 0x94)      # displaced 0x080F6: mov.b @0x1F294, r6l
    mm_pret.jmp24("ORIG_D95C")                            # 100% stock MenuBtn return!
    mm_pret.mark("pr_mm")
    mm_pret.jmp24("mm_draw_menu")                         # redraw Matrix (Play/Synth LED blink stays armed!)

    # 0b7. v1.6.0b Raw Note-On Velocity -> VX_VEL (0x13478..0x1348F, 24 B; restores stock 0x134B4 VX_ENV1_PEAK!)
    #      + mm_page_btn (0x13490..0x134B3, 36 B cap: Bank/Page Up & Down cycles *SRC <-> *DST <-> *Depth)
    mm_vel_pg = H8Asm(STAGE6_VEL_HOOK, 60, "S7b_VelFix_PageBtn")
    mm_vel_pg.mark("s6_vel_send")                         # 24 B @ 0x13478
    mm_vel_pg.bsr16("GET_VSTATE_ER3")                     # er3 = active voice_state
    mm_vel_pg.emit(0x6E, 0x31, 0x00, 0x06)                # mov.b @(0x6, er3), r1h (raw MIDI vel 0..127)
    mm_vel_pg.emit(0x18, 0x99, 0x0D, 0x19, 0x18, 0x11)    # r1l=0; e1=r1; r1h=0 -> er1 = vel << 24 (DSP $00..$7F0000)
    mm_vel_pg.emit(0x79, 0x04, 0x00, 0x6E)                # mov.w #0x006E, r4 (VX_VEL = X:$006E + v*$64)
    mm_vel_pg.bsr16("HI08_VOICE_WR")                      # write raw vel -> VX_VEL!
    mm_vel_pg.bcc8(0x40, "NOTEON_ENV1_PK")                # bra.s 0x134B4 (stock VX_ENV1_PEAK patch[0x3D]!)
    mm_vel_pg.mark("mm_page_btn")                         # 26 B @ 0x13490 (dispatched via MM_DESC+0x08; r6l=+1/-1)
    mm_vel_pg.emit(0x6A, 0x08, 0xF4, 0x0D, 0x08, 0xE8)    # r0l = @0xFFF40D + r6l
    mm_vel_pg.bcc8(0x4A, "mp_pos")                        # bpl mp_pos
    mm_vel_pg.emit(0xF8, 0x02)                            # wrap <0 -> 2 (*Depth)
    mm_vel_pg.bcc8(0x40, "mp_st")
    mm_vel_pg.mark("mp_pos")
    mm_vel_pg.emit(0xA8, 0x03)                            # cmp #3, r0l
    mm_vel_pg.bcc8(0x45, "mp_st")                         # bcs mp_st
    mm_vel_pg.emit(0xF8, 0x00)                            # wrap >=3 -> 0 (*SRC)
    mm_vel_pg.mark("mp_st")
    mm_vel_pg.emit(0x6A, 0x88, 0xF4, 0x0D)                # @0xFFF40D = r0l
    mm_vel_pg.jmp24("mm_draw_menu")                       # redraw Matrix with updated '*' cursor!

    # 0c. S6b_Osc3Cave @ 0x12748 (622 B cap): MenuBtn 2 (Filter P2/P3) + MenuBtn 3 (LFO 3 P14/P15) + MenuBtn 4 (Arp P7)!
    s6b_ui = H8Asm(STAGE6B_OSC3_CAVE, 622, "S6b_Osc3Cave_Menu3")
    # MenuBtn 2 (Filter), MenuBtn 3 (LFO) & MenuBtn 4 (Arp) wrap-around (0x0DA60 hook; preserves er0 using r1l!)
    s6b_ui.mark("s6b_page_wrap")
    s6b_ui.emit(0x6A, 0x29, 0x00, 0x01, 0xF2, 0x94, 0xA9, 0x03)    # @0x1F294 == 3 (LFO)?
    s6b_ui.bcc8(0x47, "pw_wrap")
    s6b_ui.emit(0xA9, 0x02)                                        # @0x1F294 == 2 (Filter)?
    s6b_ui.bcc8(0x47, "pw_wrap")
    s6b_ui.emit(0xA9, 0x04)                                        # @0x1F294 == 4 (Arp)?
    s6b_ui.bcc8(0x46, "pw_stock")                                  # all other menus -> 100% stock clamp!
    s6b_ui.mark("pw_wrap")
    s6b_ui.emit(0x0C, 0xEE)                                        # test sign of r6l (0xFF underflow vs overflow)
    s6b_ui.bcc8(0x4B, "pw_max")                                    # bmi -> wrap to max page!
    s6b_ui.emit(0xFE, 0x00)                                        # overflow -> wrap to page 0!
    s6b_ui.jmp24("MENUBTN_STORE")
    s6b_ui.mark("pw_stock")
    s6b_ui.emit(0x1C, 0x6E)                                        # cmp.b r6h, r6l (exact stock CCR!)
    s6b_ui.bcc8(0x4A, "pw_max")                                    # bpl -> clamp to page_cnt - 1
    s6b_ui.jmp24("MENUBTN_RTS")                                    # bmi -> clamp at 0
    s6b_ui.mark("pw_max")
    s6b_ui.emit(0x0C, 0x6E, 0x1A, 0x0E)                            # mov.b r6h, r6l; dec.b r6l
    s6b_ui.jmp24("MENUBTN_STORE")

    # Shared virtual page check: returns r0l = 2/3 (Filter), 7 (Arp Time Div), or 14/15 (LFO 3), else 0 (Z=1)
    # Preserves r6l (encoder delta)!
    s6b_ui.mark("s6b_chk_l3")
    s6b_ui.emit(0x6A, 0x28, 0x00, 0x01, 0xF2, 0x94, 0xA8, 0x03)    # @0x1F294 == 3?
    s6b_ui.bcc8(0x46, "chk_f")
    s6b_ui.emit(0x6A, 0x28, 0x00, 0x01, 0xB1, 0x96, 0xA8, 0x0E)    # @0x1B196 >= 14?
    s6b_ui.bcc8(0x44, "chk_yes")
    s6b_ui.bcc8(0x40, "chk_no")
    s6b_ui.mark("chk_f")
    s6b_ui.emit(0xA8, 0x02)                                        # @0x1F294 == 2 (Filter Menu)?
    s6b_ui.bcc8(0x46, "chk_a")
    s6b_ui.emit(0x6A, 0x28, 0x00, 0x01, 0xB1, 0x95, 0xA8, 0x02)    # @0x1B195 >= 2?
    s6b_ui.bcc8(0x44, "chk_yes")
    s6b_ui.bcc8(0x40, "chk_no")
    s6b_ui.mark("chk_a")
    s6b_ui.emit(0xA8, 0x04)                                        # @0x1F294 == 4 (Arp Menu)?
    s6b_ui.bcc8(0x46, "chk_no")
    s6b_ui.emit(0x6A, 0x28, 0x00, 0x01, 0xB1, 0x97, 0xA8, 0x07)    # @0x1B197 >= 7?
    s6b_ui.bcc8(0x44, "chk_yes")
    s6b_ui.mark("chk_no")
    s6b_ui.emit(0x18, 0x88)                                        # sub.b r0l, r0l (0)
    s6b_ui.mark("chk_yes")
    s6b_ui.emit(0x0C, 0x88, 0x54, 0x70)                            # mov.b r0l, r0l (sets Z); rts

    # MenuBtn on_enter hook (0x0D954): stock jsr 0x4964 + jmp 0x49B2 unless virtual page (2/3/7/14/15)
    s6b_ui.mark("s6b_enter_disp")
    s6b_ui.bcc8(0x55, "s6b_chk_l3")
    s6b_ui.bcc8(0x46, "ent_l3")
    s6b_ui.jsr24("ORIG_4964")
    s6b_ui.jmp24("ORIG_49B2")
    s6b_ui.mark("ent_l3")
    s6b_ui.emit(0x79, 0x00, 0x00, 0x01)                            # mov.w #0x0001, r0 (r0h=0, r0l=1)
    s6b_ui.emit(0x6B, 0xA0, 0x00, 0x01, 0xD2, 0x90)                # @0x1D290 = 1
    s6b_ui.emit(0x6A, 0xA8, 0x00, 0x01, 0xD2, 0xE7)                # @0x1D2E7 = 1
    s6b_ui.emit(0x6A, 0xA0, 0x00, 0x01, 0xD2, 0xD4)                # @0x1D2D4 = 0
    # Falls directly into s6b_disp!

    # MenuBtn Page Up/Down & Encoder redraw hook (0x0DA72)
    s6b_ui.mark("s6b_disp")
    s6b_ui.bcc8(0x55, "s6b_chk_l3")
    s6b_ui.bcc8(0x46, "s6b_draw_page")
    s6b_ui.jmp24("ORIG_49B2")

    # Render virtual page r0l in {2=Filter Model, 3=Overdrive Type, 7=Arp Time Div, 14=LFO 3 Unipolar, 15=LFO 3 Init Phase}
    s6b_ui.mark("s6b_draw_page")
    s6b_ui.emit(0xA8, 0x02)                                        # Filter Page 2 (Filter Model)?
    s6b_ui.bcc8(0x46, "dr_chk3")
    s6b_ui.movl_imm(6, "STR_FILT_MOD")
    s6b_ui.jsr24("LCD_PRINT_L1")
    s6b_ui.movl_imm(6, "STR_ANALOG")
    s6b_ui.emit(0x6A, 0x28, 0x00, 0x01, 0x86, 0x28, 0x73, 0x08)    # patch[0xB2] bit 0
    s6b_ui.bcc8(0x47, "dr_l2")
    s6b_ui.movl_imm(6, "STR_DIGITAL")
    s6b_ui.mark("dr_l2")
    s6b_ui.jmp24("LCD_PRINT_L2")
    s6b_ui.mark("dr_chk3")
    s6b_ui.emit(0xA8, 0x03)                                        # Filter Page 3 (Overdrive Type)?
    s6b_ui.bcc8(0x46, "dr_chk7")
    s6b_ui.movl_imm(6, "STR_OD_TYPE")
    s6b_ui.jsr24("LCD_PRINT_L1")
    s6b_ui.emit(0x6D, 0xF5)                                        # push.w r5
    s6b_ui.emit(0x6A, 0x2D, 0x00, 0x01, 0x86, 0x28, 0x11, 0x0D, 0xED, 0x03, 0xAD, 0x02)  # r5l = (patch[0xB2]>>1)&3; cmp #2
    s6b_ui.bcc8(0x43, "dr_odok")
    s6b_ui.emit(0x18, 0xDD)                                        # clamp >2 -> 0 (Tube)
    s6b_ui.mark("dr_odok")
    s6b_ui.movl_imm(6, "STR_OD_TBL")                               # "Tube\0Hard\0Digital\0"
    s6b_ui.jsr24("NTH_STR")
    s6b_ui.emit(0x6D, 0x75)                                        # pop.w r5
    s6b_ui.bcc8(0x40, "dr_l2")
    s6b_ui.mark("dr_chk7")
    s6b_ui.emit(0xA8, 0x07)                                        # Arp Page 7 (Arp Time Div)?
    s6b_ui.bcc8(0x46, "dr_chk14")
    s6b_ui.movl_imm(6, "STR_ARP_TDIV")
    s6b_ui.jsr24("LCD_PRINT_L1")
    s6b_ui.emit(0x6A, 0x2E, 0x00, 0x01, 0x85, 0xCB, 0xEE, 0x0F)    # r6l = patch[0x55] & 0x0F (0..15)
    s6b_ui.jsr24("SYNC_STR_FN")                                    # stock 0x09866 -> er6 = "32nd T".."1 bar"!
    s6b_ui.bcc8(0x40, "dr_l2")
    s6b_ui.mark("dr_chk14")
    s6b_ui.emit(0xA8, 0x0E)                                        # LFO 3 Page 14 (Unipolar)?
    s6b_ui.bcc8(0x46, "dr_p15")
    s6b_ui.movl_imm(6, "STR_L3_UNIP")
    s6b_ui.jsr24("LCD_PRINT_L1")
    s6b_ui.movl_imm(6, "STR_STOCK_OFF")                            # "OFF\0" @ 0x0000991E
    s6b_ui.emit(0x6A, 0x28, 0x00, 0x01, 0x86, 0x2B, 0x73, 0x08)    # patch[0xB5] bit 0
    s6b_ui.bcc8(0x47, "dr_l2")
    s6b_ui.movl_imm(6, "STR_STOCK_ON")                             # "ON \0" @ 0x00009922
    s6b_ui.bcc8(0x40, "dr_l2")
    s6b_ui.mark("dr_p15")
    s6b_ui.jmp24("s7d_dr_p1516")                                   # P15 (Init Phase) & P16 (Delay) shared draw in Dead09EC2!

    # Expanded MenuBtn 2 + 3 + 4 Encoder Edit Hook (0x0DA1A)
    s6b_ui.mark("s6b_enc")
    s6b_ui.bsr16("s6b_chk_l3")
    s6b_ui.bcc8(0x46, "enc_virt")
    s6b_ui.emit(0xF8, 0x01, 0x6A, 0xA8, 0x00, 0x01, 0xD3, 0x03)    # exact displaced 0x0DA1A..0x0DA21
    s6b_ui.jmp24("MENUBTN_ENC_CONT")                               # jmp @0x0000DA22 (100% stock!)
    s6b_ui.mark("enc_virt")
    s6b_ui.emit(0xF9, 0x01, 0x6A, 0xA9, 0x00, 0x01, 0xD3, 0x03)    # @0x1D303 = 1
    s6b_ui.emit(0x0C, 0xEE)                                        # delta r6l == 0?
    s6b_ui.bcc16(0x70, "enc_dn")
    s6b_ui.emit(0xA8, 0x02)                                        # Filter Page 2 (Model)?
    s6b_ui.bcc8(0x46, "enc_chk3")
    s6b_ui.emit(0x6A, 0x29, 0x00, 0x01, 0x86, 0x28, 0x0C, 0xEE)    # r1l = patch[0xB2]; test delta sign
    s6b_ui.bcc8(0x4B, "enc_fmod0")
    s6b_ui.emit(0x70, 0x09)                                        # bset #0, r1l (Digital)
    s6b_ui.bcc8(0x40, "enc_sb2")
    s6b_ui.mark("enc_fmod0")
    s6b_ui.emit(0x72, 0x09)                                        # bclr #0, r1l (Analog)
    s6b_ui.mark("enc_sb2")
    s6b_ui.emit(0x6A, 0xA9, 0x00, 0x01, 0x86, 0x28)                # store patch[0xB2]
    s6b_ui.bcc16(0x00, "enc_tx")
    s6b_ui.mark("enc_chk3")
    s6b_ui.emit(0xA8, 0x03)                                        # Filter Page 3 (Overdrive Type)?
    s6b_ui.bcc8(0x46, "enc_chk7")
    s6b_ui.emit(0x6A, 0x21, 0x00, 0x01, 0x86, 0x28, 0x0C, 0x19)    # r1h = patch[0xB2]; r1l = r1h
    s6b_ui.emit(0x11, 0x09, 0xE9, 0x03, 0x08, 0xE9)                # r1l = ((r1l>>1)&3) + delta
    s6b_ui.bcc8(0x4A, "enc_odpos")
    s6b_ui.emit(0xF9, 0x00)                                        # clamp 0 (Tube)
    s6b_ui.bcc8(0x40, "enc_odpk")
    s6b_ui.mark("enc_odpos")
    s6b_ui.emit(0xA9, 0x02)                                        # <= 2?
    s6b_ui.bcc8(0x43, "enc_odpk")
    s6b_ui.emit(0xF9, 0x02)                                        # clamp 2 (Digital Wrap)
    s6b_ui.mark("enc_odpk")
    s6b_ui.emit(0x10, 0x09, 0xE1, 0xF9, 0x14, 0x91)                # r1l<<=1; r1h&=0xF9; r1h|=r1l
    s6b_ui.emit(0x6A, 0xA1, 0x00, 0x01, 0x86, 0x28)                # store patch[0xB2]
    s6b_ui.bcc16(0x00, "enc_tx")
    s6b_ui.mark("enc_chk7")
    s6b_ui.emit(0xA8, 0x07)                                        # Arp Page 7 (Arp Time Div)?
    s6b_ui.bcc8(0x46, "enc_chk14")
    s6b_ui.emit(0x6A, 0x29, 0x00, 0x01, 0x85, 0xCB, 0xE9, 0x0F, 0x08, 0xE9)  # r1l = (patch[0x55]&0xF) + delta
    s6b_ui.bcc8(0x4A, "enc_apos")
    s6b_ui.emit(0xF9, 0x00)                                        # clamp 0 (32nd T)
    s6b_ui.bcc8(0x40, "enc_ast")
    s6b_ui.mark("enc_apos")
    s6b_ui.emit(0xA9, 0x0F)                                        # <= 15?
    s6b_ui.bcc8(0x43, "enc_ast")
    s6b_ui.emit(0xF9, 0x0F)                                        # clamp 15 (1 bar)
    s6b_ui.mark("enc_ast")
    s6b_ui.emit(0x6A, 0xA9, 0x00, 0x01, 0x85, 0xCB)                # store patch[0x55] (@0x185CB)
    s6b_ui.emit(0x6A, 0xA9, 0x00, 0x01, 0xEF, 0x37)                # mirror into MenuBtn 5 P0 (@0x1EB42+38*0x1A+0x19)
    s6b_ui.emit(0x6D, 0xF2, 0x6A, 0x22, 0x00, 0x01, 0x7A, 0xB4)    # push.w r2; r2h = @0x17AB4 (save part_idx)
    s6b_ui.emit(0x18, 0x88, 0x6A, 0xA8, 0x00, 0x01, 0x7A, 0xB4)    # @0x17AB4 = 0 (Synth Part 0)
    s6b_ui.jsr24("ARP_SET_SYNC")                                   # live Arp engine divider update!
    s6b_ui.emit(0x6A, 0xA2, 0x00, 0x01, 0x7A, 0xB4, 0x6D, 0x72)    # restore @0x17AB4; pop.w r2
    s6b_ui.bcc8(0x40, "enc_dn")                                    # redraw Arp Time Div page!
    s6b_ui.mark("enc_chk14")
    s6b_ui.emit(0xA8, 0x0E)                                        # LFO 3 Page 14 (Unipolar) or 15 (Phase)?
    s6b_ui.bcc8(0x46, "enc_p15")
    s6b_ui.emit(0x6A, 0x29, 0x00, 0x01, 0x86, 0x2B, 0x0C, 0xEE)    # r1l = patch[0xB5]; test delta sign
    s6b_ui.bcc8(0x4B, "enc_off")
    s6b_ui.emit(0x70, 0x09)                                        # bset #0, r1l (ON / Unipolar)
    s6b_ui.bcc8(0x40, "enc_sb5")
    s6b_ui.mark("enc_off")
    s6b_ui.emit(0x72, 0x09)                                        # bclr #0, r1l (OFF / Bipolar)
    s6b_ui.mark("enc_sb5")
    s6b_ui.emit(0x6A, 0xA9, 0x00, 0x01, 0x86, 0x2B)                # store patch[0xB5]
    s6b_ui.bcc8(0x40, "enc_tx")
    s6b_ui.mark("enc_p15")                                         # Shared 0..127 clamp: P15=patch[0xBC] (0x18632), P16=patch[0x59] (0x185CF)
    s6b_ui.emit(0xA8, 0x0F)                                        # cmp.b #15, r0l
    s6b_ui.bcc8(0x46, "enc_p16")
    s6b_ui.emit(0x7A, 0x00, 0x00, 0x01, 0x86, 0x32)                # er0 = 0x18632 (patch[0xBC] LFO 3 Init Phase)
    s6b_ui.bcc8(0x40, "enc_u7")
    s6b_ui.mark("enc_p16")
    s6b_ui.emit(0x7A, 0x00, 0x00, 0x01, 0x85, 0xCF)                # er0 = 0x185CF (patch[0x59] LFO 3 Delay)
    s6b_ui.mark("enc_u7")
    s6b_ui.emit(0x68, 0x09, 0xE9, 0x7F)                            # r1l = @er0 & 0x7F
    s6b_ui.emit(0x08, 0xE9)                                        # add.b r6l, r1l
    s6b_ui.bcc8(0x4A, "enc_sbc")
    s6b_ui.emit(0x0C, 0xEE)
    s6b_ui.bcc8(0x4A, "enc_c7f")
    s6b_ui.emit(0xF9, 0x00)
    s6b_ui.bcc8(0x40, "enc_sbc")
    s6b_ui.mark("enc_c7f")
    s6b_ui.emit(0xF9, 0x7F)
    s6b_ui.mark("enc_sbc")
    s6b_ui.emit(0x68, 0x89)                                        # store @er0 (patch[0xBC] or patch[0x59])
    s6b_ui.mark("enc_tx")
    s6b_ui.bsr16("s6_lfo3_send")                                   # stream X:$0500..$0509 (LFO 3 + Filter Char!)
    s6b_ui.mark("enc_dn")
    s6b_ui.bcc16(0x00, "s6b_disp")                                 # redraw virtual page cleanly!

    # Filter Menu Page 2 & 3 strings + LFO 3 Delay string (65 B; "Digital\0" shared!)
    s6b_ui.mark("STR_FILT_MOD")
    s6b_ui.emit(*b"Filter Model\x00")                              # 13 B
    s6b_ui.mark("STR_OD_TYPE")
    s6b_ui.emit(*b"Overdrive Type\x00")                            # 15 B
    s6b_ui.mark("STR_ANALOG")
    s6b_ui.emit(*b"Analog\x00")                                    # 7 B
    s6b_ui.mark("STR_OD_TBL")
    s6b_ui.emit(*b"Tube\x00Hard\x00")                              # 10 B
    s6b_ui.mark("STR_DIGITAL")
    s6b_ui.emit(*b"Digital\x00")                                   # 8 B (shared!)
    s6b_ui.mark("STR_L3_DELAY")
    s6b_ui.emit(*b"LFO 3 Delay\x00")                               # 12 B

    # 0d. v1.7.1 LFO 3 Delay caves in vacated <0x10000 dead fns (Dead09BA6 36/36 B, Dead09EC2 52/54 B):
    s7d_dly_calc = H8Asm(STAGE7D_LFO3DLY_CALC, 36, "S7d_09BA6_LfoDlyCalc")
    s7d_dly_calc.mark("lfo_calc_delay")                            # Exact stock 0x130F0..0x13111 exp delay curve (@0x17A90)!
    s7d_dly_calc.emit(0xD8, 0x7F, 0x0C, 0x82, 0xF0, 0x50, 0x50, 0x00)
    s7d_dly_calc.emit(0xFA, 0x73, 0x18, 0xA2)
    s7d_dly_calc.bcc8(0x43, "lcd_sr")
    s7d_dly_calc.emit(0x18, 0xAA, 0x09, 0x20)
    s7d_dly_calc.mark("lcd_sr")
    s7d_dly_calc.emit(0x6B, 0x28, 0x00, 0x01, 0x7A, 0x90, 0x09, 0x80)
    s7d_dly_calc.jsr24("EXP_LUT_FN")
    s7d_dly_calc.emit(0x11, 0x30, 0x0F, 0x81, 0x54, 0x70)

    s7d_dly_draw = H8Asm(STAGE7D_LFO3DLY_DRAW, 54, "S7d_09EC2_Lfo3P1516")
    s7d_dly_draw.mark("s7d_dr_p1516")                              # Shared MenuBtn 3 P15 (Init Phase) & P16 (Delay) LCD draw!
    s7d_dly_draw.emit(0xA8, 0x0F)                                  # cmp.b #15, r0l
    s7d_dly_draw.bcc8(0x46, "dr_p16")
    s7d_dly_draw.movl_imm(6, "STR_L3_PHASE")
    s7d_dly_draw.emit(0x6A, 0x28, 0x00, 0x01, 0x86, 0x32)          # r0l = patch[0xBC]
    s7d_dly_draw.bcc8(0x40, "dr_u7_go")
    s7d_dly_draw.mark("dr_p16")
    s7d_dly_draw.movl_imm(6, "STR_L3_DELAY")
    s7d_dly_draw.emit(0x6A, 0x28, 0x00, 0x01, 0x85, 0xCF)          # r0l = patch[0x59]
    s7d_dly_draw.mark("dr_u7_go")
    s7d_dly_draw.emit(0x6D, 0xF0)                                  # push.w r0 (preserve patch val across LCD calls)
    s7d_dly_draw.jsr24("LCD_PRINT_L1")
    s7d_dly_draw.jsr24("LCD_CLR_L2")
    s7d_dly_draw.jsr24("LCD_LINE2_POS")
    s7d_dly_draw.emit(0x6D, 0x76, 0xEE, 0x7F)                      # pop.w r6; r6l &= 0x7F (0..127)
    s7d_dly_draw.jmp24("LCD_PRINT_U8")

    # 1. Env3 skip + Env 1 PADR caller @ 0x12D6A (16 / 16 B)
    env3_skip = H8Asm(STAGE6_ENV3_SKIP_ADDR, 16, "S6_Env3Skip")
    env3_skip.emit(0x79, 0x04, 0x00, 0x71)                # mov.w #0x0071, r4 (VX_ENV1_PEAK)
    env3_skip.bsr16("HI08_VOICE_PTR")                     # set per-voice HI08 ptr
    env3_skip.bsr16("ENV_PADR_SUB")                       # Env 1 Peak + Atk + Dec + Rel (0x12E00..0x12EA1)
    env3_skip.bcc16(0x00, "ENV1_SUS_CONT")                # bra 0x00012EC2 (Env 1 Sustain + VoiceLvl + Env 2)

    # 2. S6_Env3 @ 0x12D7A (134 B cap): 112 B strings + s6_lfo3_from_fx (18 B w/ phaser_hi08_send) = 130 / 134 B (4 B spare!)
    s6_env3 = H8Asm(STAGE6_ENV3_CAVE_ADDR, 134, "S6_Env3_Str_Fx")
    s6_env3.emit(*STAGE6_STRINGS_BLOB)                    # 112 B (ends at 0x12DEA, even!)
    s6_env3.mark("s6_lfo3_from_fx")                       # 18 B: hooked from 0x14248 (tail of 0x141B0)
    s6_env3.emit(0x6A, 0x28, 0x00, 0x01, 0x7A, 0xB9)      # mov.b @0x17AB9, r0l (Synth Mode Part 1?)
    s6_env3.bcc8(0x47, "fx_rts")
    s6_env3.bsr16("phaser_hi08_send")                     # v2.0.0: stream FX Block 2 Phaser X:$04F5..$04F9!
    s6_env3.bsr16("s6_lfo3_send")
    s6_env3.mark("fx_rts")
    s6_env3.emit(0x54, 0x70)

    # 3. Env 1/2 shared Peak+Atk+Dec+Rel tail @ 0x12E6A (48 B: 0x12E6A..0x12E99; rts returns to Env 1 or Env 2!)
    env1_dr = H8Asm(STAGE6_ENV1_DR_ADDR, 48, "S6_Env1DR_Sub")
    env1_dr.emit(0x6E, 0x68, 0x00, 0x3F)                  # mov.b @(0x3F, er6), r0l (Env1 Dec / Env2 Dec via +5!)
    env1_dr.bcc8(0x55, "env_dr_send")
    env1_dr.emit(0x6E, 0x68, 0x00, 0x41)                  # mov.b @(0x41, er6), r0l (Env1 Rel / Env2 Rel via +5!)
    # Falls directly into env_dr_send -> rts returns from 0x12E00 (saves 4 B!)
    env1_dr.mark("env_dr_send")                           # Exact 38 B stock Dec/Rel curve + HI08 write + rts!
    env1_dr.emit(0xD8, 0x7F, 0x0C, 0x82, 0xF0, 0x6B, 0x50, 0x00, 0xFA, 0x7F, 0x18, 0xA2)
    env1_dr.bcc8(0x43, "edr_ok")
    env1_dr.emit(0x18, 0xAA, 0x09, 0x20)
    env1_dr.mark("edr_ok")
    env1_dr.emit(0x6B, 0x28, 0x00, 0x01, 0x7A, 0x8C, 0x09, 0x80)
    env1_dr.bsr16("EXP_LUT_FN")
    env1_dr.emit(0x0F, 0x81)
    env1_dr.bsr16("HI08_WR_WORD")
    env1_dr.emit(0x54, 0x70)

    # 4. S6_Env1_Cave @ 0x12E9A (40 B cap: 0x12E9A..0x12EC1) -> s6_show_dest (38 / 40 B, +2 B spare!)
    s6_rpkt = H8Asm(STAGE6_ENV1_CAVE_ADDR, 40, "S6_Env1Cave_ShowDest")
    s6_rpkt.mark("s6_show_dest")                          # 38 B: LCD "LFO 3 Dest" / dest name + popup arm!
    s6_rpkt.bsr16("s6_ui_prep")
    s6_rpkt.movl_imm(6, "STR_L3_DEST")
    s6_rpkt.jsr24("LCD_PRINT_L1")
    s6_rpkt.emit(0x6A, 0x2D, 0x00, 0x01, 0x86, 0x2A)      # mov.b @0x1862A, r5l (patch[0xB4] Dest 0..6)
    s6_rpkt.movl_imm(6, "STR_DEST_TBL")
    s6_rpkt.jsr24("NTH_STR")
    s6_rpkt.jsr24("LCD_PRINT_L2")
    s6_rpkt.jmp24("POPUP_ARM")

    # 5. Env 2 PADR caller @ 0x12F14 (22 / 22 B) + S6_Env2_Cave @ 0x12F2A (172 B cap): lfo_calc_rate + s6b_enc + STR_L3_UNIP!
    env2_call = H8Asm(STAGE6_ENV2_CALL_ADDR, 22, "S6_Env2Call")
    env2_call.emit(0x01, 0x00, 0x6D, 0xF6)                # push.l er6
    env2_call.emit(0x7A, 0x16, 0x00, 0x00, 0x00, 0x05)    # add.l #5, er6 (patch[0x42/43/44/46]!)
    env2_call.bsr16("ENV_PADR_SUB")                       # Env 2 Peak + Atk + Dec + Rel!
    env2_call.emit(0x01, 0x00, 0x6D, 0x76)                # pop.l er6
    env2_call.bcc16(0x00, "ENV2_SUS_CONT")                # bra 0x00012FD6 (stock Env 2 Sustain + rts!)

    s6_e2c = H8Asm(STAGE6_ENV2_CAVE_ADDR, 172, "S6_Env2Cave_RateEnc")
    # 5a. Shared stock LFO free-rate converter (r0h = 0..127 -> er1 = Q23<<8 phase inc, 60 B)
    #     (s6b_enc relocated to S6b_Osc3Cave_Menu3 in v1.6.0a -> frees 97 B at 0x12F75..0x12FD5!)
    s6_e2c.mark("lfo_calc_rate")
    s6_e2c.emit(0xF8, 0x00, 0x6D, 0xF0, 0x11, 0x10)       # r0l=0; push.w r0; shlr.w r0
    s6_e2c.emit(0x79, 0x08, 0xAA, 0xAB, 0x52, 0x80)       # e0=0xAAAB; mulxu.w e0, er0
    s6_e2c.emit(0x0D, 0x80, 0x79, 0x10, 0x47, 0x00)       # r0=e0; r0+=0x4700
    s6_e2c.emit(0x6B, 0x28, 0x00, 0x01, 0x7A, 0x8E)       # e0=@0x17A8E (SR comp)
    s6_e2c.emit(0x79, 0x38, 0x44, 0x70, 0x09, 0x80)       # e0-=0x4470; r0+=e0
    s6_e2c.bsr16("EXP_LUT_FN")                            # er0 = exp(r0)
    s6_e2c.emit(0x6D, 0x72, 0xA2, 0x20)                   # pop.w r2; cmp.b #0x20, r2h
    s6_e2c.bcc8(0x43, "rc_ok")
    s6_e2c.emit(0xF2, 0x20)                               # r2h = 0x20
    s6_e2c.mark("rc_ok")
    s6_e2c.emit(0x10, 0x02, 0x10, 0x02, 0x0D, 0x81)       # shll.b r2h x2; r1=e0
    s6_e2c.emit(0x52, 0x21, 0x52, 0x20, 0x0D, 0x80)       # mulxu r2,er1; mulxu r2,er0; r0=e0
    s6_e2c.emit(0x19, 0x88, 0x0A, 0x81, 0x10, 0x31, 0x54, 0x70)  # e0=0; er1+=er0; shll.l er1; rts
    s6_e2c.mark("STR_L3_UNIP")
    s6_e2c.emit(*b"LFO 3 Unipolar\x00\x00")               # 15 B + 1 B even pad for mm_select_btn!

    # v1.6.0b Select Button Hook (0x0B51A, cid 0x87; 94 B cap in S6_Env2Cave tail!)
    # Synth Mode (@0x1D288==0x29): enter Matrix + blink Play/Synth LED, or cycle M1->M2->M3->M1!
    s6_e2c.mark("mm_select_btn")
    s6_e2c.emit(0x6A, 0x28, 0x00, 0x01, 0xD2, 0x88, 0xA8, 0x29)    # Synth Mode?
    s6_e2c.bcc8(0x47, "ms_syn")
    s6_e2c.jmp24("ORIG_7278")                                      # non-Synth -> 100% stock!
    s6_e2c.mark("ms_syn")
    s6_e2c.emit(0x01, 0x00, 0x6B, 0x20, 0x00, 0x01, 0x90, 0xD8)    # er0 = @0x190D8
    s6_e2c.emit(0x7A, 0x20)                                        # cmp.l #MM_DESC, er0
    s6_e2c.fixups.append((len(s6_e2c.buf), "MM_DESC", 4))
    s6_e2c.emit(0, 0, 0, 0)
    s6_e2c.bcc8(0x46, "ms_enter")                                  # outside Matrix -> enter!
    # Already inside Matrix: cycle mm_slot 0 -> 1 -> 2 -> 0 & redraw!
    s6_e2c.emit(0x6A, 0x08, 0xF4, 0x0C, 0x0A, 0x08, 0xA8, 0x03)    # r0l = @0xFFF40C + 1; cmp #3
    s6_e2c.bcc8(0x45, "ms_sok")
    s6_e2c.emit(0xF8, 0x00)
    s6_e2c.mark("ms_sok")
    s6_e2c.emit(0x6A, 0x88, 0xF4, 0x0C)                            # @0xFFF40C = r0l
    s6_e2c.bcc16(0x00, "mm_draw_menu")
    # Enter Matrix from outside: exit FX menu LED if open, latch @0x1F292 + save @0x1D28C, install MM_DESC + blink!
    s6_e2c.mark("ms_enter")
    s6_e2c.jsr24("mm_fx_exit")                                     # cleanly exit FX menu LED if open!
    s6_e2c.jsr24("ORIG_4836")                                      # clear @0x1D2D5 popup timer!
    s6_e2c.emit(0x6A, 0x28, 0x00, 0x01, 0xF2, 0x92)                # already in MenuBtn mode?
    s6_e2c.bcc8(0x46, "ms_mset")
    s6_e2c.emit(0x01, 0x00, 0x6B, 0x21, 0x00, 0x01, 0xD2, 0x8C)    # save @0x1D28C -> @0x1F29C for 0x0D986 exit!
    s6_e2c.emit(0x01, 0x00, 0x6B, 0xA1, 0x00, 0x01, 0xF2, 0x9C)
    s6_e2c.emit(0xF8, 0x01, 0x6A, 0xA8, 0x00, 0x01, 0xF2, 0x92)    # @0x1F292 = 1
    s6_e2c.mark("ms_mset")
    s6_e2c.jmp24("mm_sel_install")                                 # tail-call S5_ChorMega tail (install MM_DESC + blink!)

    # 6. Stock LFO 1/2 rate hook @ 0x1304C (8 B) + S6_RatePkt @ 0x13054 (52 B): s6_lfo_sel (42 / 52 B, +10 B spare!)
    rate_call = H8Asm(STAGE6_RATE_CALL_ADDR, 8, "S6_RateCall")
    rate_call.bsr16("lfo_calc_rate")
    rate_call.bcc16(0x00, "LFO_RATE_CONT")

    s6_sel = H8Asm(STAGE6_RATE_PKT_ADDR, 52, "S6_RatePkt_Sel")
    s6_sel.mark("s6_lfo_sel")
    s6_sel.emit(0x6A, 0x28, 0x00, 0x01, 0xD2, 0x88, 0xA8, 0x29)  # Synth Mode?
    s6_sel.bcc8(0x47, "sel_syn")
    s6_sel.jmp24("ORIG_B988")
    s6_sel.mark("sel_syn")
    s6_sel.emit(0x7A, 0x06, 0x00, 0x00, 0xB2, 0xA0)       # er6 = 0xB2A0 (cnt=3, LED 0x17A4D bits 0..2!)
    s6_sel.jsr24("ORIG_B86C")                             # inc mod 3 + update 3 LEDs! (clobbers r6l via 0xB8F2!)
    s6_sel.emit(0x6A, 0x28, 0x00, 0x00, 0xB2, 0xA0, 0xA8, 0x02)  # Reload @0xB2A0 directly! == 2 (LFO 3)?
    s6_sel.bcc8(0x47, "sel_l3")
    s6_sel.jmp24("ORIG_B992")                             # LFO 1 or 2 -> stock refresh!
    s6_sel.mark("sel_l3")
    s6_sel.jmp24("s6_show_dest")                          # LFO 3 -> show "LFO 3 Dest" + Dest name!

    # 7. LFO 1/2 2-pass HI08 Dedup Driver @ 0x13154 (46 B: 2 B rts + 44 B driver)
    lfo_drv = H8Asm(STAGE6_LFO_DRV_ADDR, 46, "S6_Lfo12Drv")
    lfo_drv.emit(0x54, 0x70)                              # 0x13154: rts (terminates 0x12FF6 subroutine!)
    lfo_drv.mark("lfo12_driver")                          # 0x13156
    lfo_drv.emit(0x79, 0x04, 0x00, 0x7E)                  # mov.w #0x007E, r4 (VX_LFO1_WAVE)
    lfo_drv.bsr16("HI08_VOICE_PTR")                       # set per-voice HI08 ptr
    lfo_drv.emit(0x01, 0x00, 0x6D, 0xF4, 0x01, 0x00, 0x6D, 0xF6)  # push.l er4; push.l er6
    lfo_drv.emit(0x0F, 0xE4)                              # mov.l er6, er4 (Pass 1: LFO 1)
    lfo_drv.bsr16("LFO1_BODY")
    lfo_drv.emit(0x0B, 0x06, 0x0B, 0x84, 0x0B, 0x04)      # adds #1, er6 (+1); adds #2, er4; adds #1, er4 (+3) -> LFO 2!
    lfo_drv.bsr16("LFO1_BODY")
    lfo_drv.emit(0x01, 0x00, 0x6D, 0x76, 0x01, 0x00, 0x6D, 0x74)  # pop.l er6; pop.l er4
    lfo_drv.bcc16(0x00, "PORTA_CONT")                     # bra 0x000132B2

    # 8. S6_LfoDedup @ 0x13182 (304 B cap): s6_lfo_btn + s6_lfo_knob (caller-clobbered ABI matching stock 0xB6E8/0xB704!)
    s6_main = H8Asm(STAGE6_LFO_CAVE_ADDR, 304, "S6_LfoDedup_UI")

    # 8a. s6_lfo_btn (Waveform ▲ wrap-around + Dest ▼ button; non-Synth -> stock 0x0B6E8)
    s6_main.mark("s6_lfo_btn")
    s6_main.emit(0x6A, 0x28, 0x00, 0x01, 0xD2, 0x88, 0xA8, 0x29)  # Synth Mode?
    s6_main.bcc8(0x47, "btn_syn")
    s6_main.jmp24("ORIG_B6E8")
    s6_main.mark("btn_syn")
    s6_main.emit(0x68, 0x6E, 0x8E, 0x4C)                  # r6l = @er6 (p0: 2 or 3) + 0x4C -> 0x4E or 0x4F
    s6_main.jsr24("GET_CTRL_PTR")                         # er6 = Template 41 ctrl struct
    s6_main.emit(0x6E, 0x68, 0x00, 0x14, 0x73, 0x48)      # btst #4, @(0x14, er6) (0=Up Wave, 1=Down Dest)
    s6_main.bcc8(0x47, "do_wave")
    # Dest ▼ (live regardless of LFO 1/2/3 selection; 0..7 where 7=OFF!)
    s6_main.emit(0x6A, 0x28, 0x00, 0x01, 0x86, 0x2A, 0x0A, 0x08, 0xA8, 0x08)  # r0l = patch[0xB4] + 1; cmp #8
    s6_main.bcc8(0x45, "dst_ok")
    s6_main.emit(0xF8, 0x00)
    s6_main.mark("dst_ok")
    s6_main.emit(0x6A, 0xA8, 0x00, 0x01, 0x86, 0x2A)      # patch[0xB4] = r0l
    s6_main.bsr16("s6_lfo3_send")
    s6_main.bcc16(0x00, "s6_show_dest")                   # tail-call show Dest + POPUP_ARM!
    # Waveform ▲ (wrap-around 0..31 -> 0 for active LFO 1, 2, or 3!)
    s6_main.mark("do_wave")
    s6_main.emit(0x6A, 0x29, 0x00, 0x00, 0xB2, 0xA0, 0xA9, 0x02)  # r1l = @0xB2A0 (0/1/2)
    s6_main.bcc8(0x47, "w_lfo3")
    s6_main.emit(0x17, 0x51, 0x17, 0x71, 0x7A, 0x00, 0x00, 0x01, 0x85, 0xF9, 0x0A, 0x90)  # er0 = 0x185F9 + r1l
    s6_main.bcc8(0x40, "w_inc")
    s6_main.mark("w_lfo3")
    s6_main.emit(0x7A, 0x00, 0x00, 0x01, 0x86, 0x24)      # er0 = 0x18624 (patch[0xAE])
    s6_main.mark("w_inc")
    s6_main.emit(0x68, 0x0E, 0x0A, 0x0E, 0xEE, 0x1F, 0x68, 0x8E)  # r6l = (@er0 + 1) & 0x1F -> @er0
    s6_main.emit(0xA9, 0x02)                              # LFO 3?
    s6_main.bcc8(0x47, "w_send3")
    # LFO 1/2: set dirty bit 6 (0x40) in @0x18777 & bump @0x18776 -> triggers 0x13A38 -> 0x12FEE!
    s6_main.emit(0x7A, 0x00, 0x00, 0x01, 0x87, 0x76)      # er0 = 0x18776
    s6_main.emit(0x68, 0x09, 0x0A, 0x09, 0x68, 0x89, 0x0B, 0x00, 0x7D, 0x00, 0x70, 0x60)  # inc @0x18776; bset #6,@0x18777
    s6_main.bcc8(0x40, "w_show")
    s6_main.mark("w_send3")
    s6_main.bsr16("s6_lfo3_send")
    s6_main.mark("w_show")
    s6_main.emit(0x6D, 0xF6)                              # push.w r6 (protect wave_idx across s6_ui_prep & LCD!)
    s6_main.bsr16("s6_ui_prep")
    s6_main.movl_imm(6, "STR_LFO_PFX")
    s6_main.jsr24("LCD_PRINT_L1")                         # "LFO "
    s6_main.emit(0x6A, 0x2E, 0x00, 0x00, 0xB2, 0xA0, 0x8E, 0x31)  # '1'/'2'/'3'
    s6_main.jsr24("LCD_PUTCH")
    s6_main.movl_imm(6, "STR_WAVE_SFX")
    s6_main.jsr24("LCD_PRINT_STR")                        # " Waveform"
    s6_main.emit(0x6D, 0x76)                              # pop.w r6 (wave_idx)
    s6_main.jsr24("LFO_WAVE_STR")                         # er6 = stock LFO wave name!
    s6_main.jsr24("LCD_PRINT_L2")
    s6_main.jmp24("POPUP_ARM")                            # tail-call!

    # 8b. s6_lfo_knob (Bank 2 Speed->LFO3 Rate, Delay->LFO3 Depth; non-Synth or LFO1/2 -> stock 0x0B704!)
    s6_main.mark("s6_lfo_knob")
    s6_main.emit(0x6A, 0x28, 0x00, 0x01, 0xD2, 0x88, 0xA8, 0x29)  # Synth Mode?
    s6_main.bcc8(0x46, "kn_pass")
    s6_main.emit(0x6A, 0x28, 0x00, 0x00, 0xB2, 0xA0, 0xA8, 0x02)  # Bank 2 (LFO 3)?
    s6_main.bcc8(0x47, "kn_l3")
    s6_main.mark("kn_pass")
    s6_main.jmp24("ORIG_B704")
    s6_main.mark("kn_l3")
    s6_main.emit(0x6A, 0x28, 0x00, 0x01, 0xD3, 0x04)      # Bank-select preview flag?
    s6_main.bcc8(0x47, "kn_go")
    s6_main.emit(0xF8, 0x00, 0x6A, 0xA8, 0x00, 0x01, 0xD3, 0x04, 0x54, 0x70)
    s6_main.mark("kn_go")
    s6_main.emit(0x0C, 0x49, 0xE9, 0x7F, 0x6D, 0xF1, 0x68, 0x68)  # r1l = r4h & 0x7F; push.w r1; r0l = @er6 (0=Speed, 1=Delay)
    s6_main.bcc8(0x46, "kn_dep")
    s6_main.emit(0x6A, 0xA9, 0x00, 0x01, 0x86, 0x23)      # patch[0xAD] = LFO 3 Rate
    s6_main.movl_imm(6, "STR_L3_RATE")
    s6_main.bcc8(0x40, "kn_disp")
    s6_main.mark("kn_dep")
    s6_main.emit(0x6A, 0xA9, 0x00, 0x01, 0x86, 0x25)      # patch[0xAF] = LFO 3 Depth
    s6_main.movl_imm(6, "STR_L3_DEPTH")
    s6_main.mark("kn_disp")
    s6_main.bsr16("s6_lfo3_send")                         # er6 untouched!
    s6_main.emit(0x01, 0x00, 0x6D, 0xF6)                  # push.l er6 (protect string ptr across s6_ui_prep!)
    s6_main.bsr16("s6_ui_prep")
    s6_main.emit(0x01, 0x00, 0x6D, 0x76)                  # pop.l er6
    s6_main.jsr24("LCD_PRINT_L1")
    s6_main.jsr24("LCD_CLR_L2")                           # Clear all 16 cols of Line 2 before printing U8!
    s6_main.jsr24("LCD_LINE2_POS")
    s6_main.emit(0x6D, 0x76)                              # pop.w r6 (r6l = saved knob val!)
    s6_main.jsr24("LCD_PRINT_U8")
    s6_main.jmp24("POPUP_ARM")                            # tail-call!

    # 9. S6_Dead1685A @ 0x1685A (32 B cap) -> s6_ui_prep (30 / 32 B, +2 B spare!)
    s6_e1c = H8Asm(STAGE6_DEAD1685A_ADDR, 32, "S6_Dead1685A_Prep")
    s6_e1c.mark("s6_ui_prep")
    s6_e1c.emit(0x6A, 0x28, 0x00, 0x00, 0xB2, 0x8E)       # mov.b @0xB28E, r0l (FX Menu LED ON?)
    s6_e1c.bcc8(0x47, "up_ok")
    s6_e1c.jsr24("ORIG_BAF6")                             # exit FX menu LED cleanly
    s6_e1c.mark("up_ok")
    s6_e1c.emit(0xF8, 0xFF, 0x6A, 0xA8, 0x00, 0x01, 0xD2, 0xB2)  # @0x1D2B2 = 0xFF
    s6_e1c.emit(0xF8, 0x01, 0x6A, 0xA8, 0x00, 0x01, 0xD2, 0x89)  # @0x1D289 = 0x01 (Synth popup mode)
    s6_e1c.emit(0x54, 0x70)                               # rts

    blocks = (
        osc1_sync_br,
        osc1_lin_hook,
        osc_drv,
        osc3_entry,
        s6b_send,
        s7_ft_str,
        ph_p2,
        mm_04fb0,
        mm_revp1,
        mm_revp1b,
        s7c_mod_br,
        s7c_mod_drv,
        s7c_mod_cave,
        s7c_pit_br,
        s7c_pit_drv,
        s7c_pit_cave,
        mm_cpop,
        mm_pret,
        mm_vel_pg,
        s6b_ui,
        s7d_dly_calc,
        s7d_dly_draw,
        env3_skip,
        s6_env3,
        env1_dr,
        s6_sel,
        env2_call,
        s6_e2c,
        rate_call,
        s6_rpkt,
        lfo_drv,
        s6_main,
        s6_e1c,
    )
    all_syms = dict(ext)
    for b in blocks:
        all_syms.update(b.labels)
    return {b.name: (b.base, b.limit, b.resolve(all_syms)) for b in blocks}, all_syms


def apply_stage6_lfo3(rom: bytearray, stage2_syms: dict[str, int]) -> dict[str, int]:
    """Apply Stage 6/6b (LFO 3) + v1.6.0a (Filter Menu P2/P3, 12 dB Notch button/LCD/graphic)."""
    # Strict stock-ROM assertions before touching a single byte
    assert bytes(rom[STAGE6_OSC1_SYNC_BR : STAGE6_OSC1_SYNC_BR + 12]) == bytes.fromhex(
        "5C00 294E 7860 6A21 0000 0080"
    ), "Unexpected stock bytes at Osc 1 sync/wave entry 0x12240"
    for unstr_off in (0x122B6, 0x12308, 0x123C2, 0x123D8, 0x123EE, 0x1243C, 0x12456, 0x12470):
        assert rom[unstr_off] == 0x78 and rom[unstr_off + 1] == 0x60 and rom[unstr_off + 2] == 0x6A, (
            f"Unexpected stock unstrided er6 load at 0x{unstr_off:05X}"
        )
    assert bytes(rom[0x122BE:0x122C0]) == bytes.fromhex("F000"), (
        "Unexpected stock shift count at Osc 1 range bitfield 0x122BE"
    )
    assert bytes(rom[STAGE6_OSC1_LIN_HOOK : STAGE6_OSC1_LIN_HOOK + 8]) == bytes.fromhex(
        "7830 6A21 0000 000E"
    ), "Unexpected stock bytes at Osc 1 lin-detune read 0x1248E"
    assert bytes(rom[STAGE6_OSC2_DRV_ADDR : STAGE6_OSC2_DRV_ADDR + 8]) == bytes.fromhex(
        "7860 6A21 0000 0081"
    ), "Unexpected stock bytes at Osc 2 body entry 0x124C2"
    assert bytes(rom[STAGE6_OSC3_ENTRY : STAGE6_OSC3_ENTRY + 8]) == bytes.fromhex(
        "7860 6A21 0000 0082"
    ), "Unexpected stock bytes at Osc 3 body entry 0x12740"
    assert bytes(rom[STAGE6_VEL_HOOK : STAGE6_VEL_HOOK + 8]) == bytes.fromhex("5C00 1410 7830 6A29"), (
        "Unexpected stock bytes at Note-On VX_ENV3_PEAK 0x13478"
    )
    assert bytes(rom[0x134B4:0x134B8]) == bytes.fromhex("5C00 13D4"), (
        "Unexpected stock bytes at Note-On VX_ENV1_PEAK 0x134B4"
    )
    assert bytes(rom[STAGE7B_MM_SEL_PTR : STAGE7B_MM_SEL_PTR + 4]) == bytes.fromhex("0000 7278"), (
        "Unexpected stock Select btn ptr at 0x0B51A"
    )
    assert bytes(rom[STAGE7B_MM_CTRL_PTR : STAGE7B_MM_CTRL_PTR + 4]) == bytes.fromhex("0000 7F98"), (
        "Unexpected stock Control knob ptr at 0x0B60A"
    )
    assert bytes(rom[STAGE7B_MM_POPUP_HOOK : STAGE7B_MM_POPUP_HOOK + 10]) == bytes.fromhex("6A2E 0001 F294 5A00 D95C"), (
        "Unexpected stock POPUP_ARM menu return at 0x080F6"
    )
    assert bytes(rom[STAGE7B_MM_REVP1_CAVE : STAGE7B_MM_REVP1_CAVE + 8]) == b"Rev Type", (
        "Unexpected stock bytes in unlinked Reverb_P1 cave 0x0A6AE"
    )
    assert bytes(rom[STAGE7B_MM_REVP1B_CV : STAGE7B_MM_REVP1B_CV + 8]) == bytes.fromhex("7A06 0000 A6D8 5800"), (
        "Unexpected stock bytes in unlinked Reverb_P1 part B cave 0x0A6EE"
    )
    assert bytes(rom[STAGE7B_MM_04FB0_CAVE : STAGE7B_MM_04FB0_CAVE + 8]) == bytes.fromhex("7A05 0000 4CBE F803"), (
        "Unexpected stock bytes in dead 0x04FB0 cave"
    )
    assert bytes(rom[0x087A2 : 0x087AA]) == bytes.fromhex("FEF0 5C00 FCEC FE7F"), (
        "Unexpected stock bytes in dead 0x087A2 cave (Phaser Page 2)"
    )
    assert bytes(rom[STAGE7B_MM_15EDA_CAVE : STAGE7B_MM_15EDA_CAVE + 8]) == bytes.fromhex("5C00 0880 7800 6A25"), (
        "Unexpected stock bytes in dead 0x15EDA cave"
    )
    assert bytes(rom[STAGE7B_MM_16A06_CAVE : STAGE7B_MM_16A06_CAVE + 8]) == bytes.fromhex("0100 6DF0 0100 6DF1"), (
        "Unexpected stock bytes in dead 0x16A06 cave"
    )
    assert bytes(rom[STAGE7C_MOD_BR_ADDR : STAGE7C_MOD_BR_ADDR + 8]) == bytes.fromhex("7860 6A29 0000 000A"), (
        "Unexpected stock bytes at Osc 1 PitchMod entry 0x11CD4"
    )
    assert bytes(rom[STAGE7C_MOD_DRV_ADDR : STAGE7C_MOD_DRV_ADDR + 8]) == bytes.fromhex("7904 0037 5C00 FF5E"), (
        "Unexpected stock bytes at Osc 1 PitchMod tail 0x11D56"
    )
    assert bytes(rom[STAGE7C_PIT_BR_ADDR : STAGE7C_PIT_BR_ADDR + 16]) == bytes.fromhex(
        "6B21 0001 7A86 7860 6A28 0000 0006 F000"
    ), "Unexpected stock bytes at Osc 1 Pitch entry 0x11F56"
    assert bytes(rom[0x11FAE:0x11FB6]) == bytes.fromhex("7860 6A2A 0000 0000"), (
        "Unexpected stock bytes at Osc 1 Pitch unstrided patch[0x00] load 0x11FAE"
    )
    assert bytes(rom[STAGE7C_PIT_DRV_ADDR : STAGE7C_PIT_DRV_ADDR + 8]) == bytes.fromhex("7904 0035 5C00 FC88"), (
        "Unexpected stock bytes at Osc 1 Pitch tail 0x1202C"
    )
    assert bytes(rom[STAGE7C_SEMI_POT_HOOK : STAGE7C_SEMI_POT_HOOK + 8]) == bytes.fromhex("7860 6A21 0000 0012"), (
        "Unexpected stock bytes at Pot Scaler max load 0x08AB8"
    )
    assert bytes(rom[STAGE7C_SEMI_ENC_HOOK : STAGE7C_SEMI_ENC_HOOK + 8]) == bytes.fromhex("7860 6A2D 0000 0011"), (
        "Unexpected stock bytes at Encoder min load 0x07F38"
    )
    assert bytes(rom[STAGE7D_LFO3DLY_CALC : STAGE7D_LFO3DLY_CALC + 8]) == bytes.fromhex("6DF6 0C0E 5C00 FEB0"), (
        "Unexpected stock bytes in dead 0x09BA6 cave"
    )
    assert bytes(rom[STAGE7D_LFO3DLY_DRAW : STAGE7D_LFO3DLY_DRAW + 8]) == bytes.fromhex("0100 6DF0 0100 6DF6"), (
        "Unexpected stock bytes in dead 0x09EC2 cave"
    )
    assert rom[STAGE6B_MB2_CNT_ADDR] == 0x02, "Unexpected stock MenuBtn 2 (Filter) page count at 0x0D85E"
    assert rom[STAGE6B_MB3_CNT_ADDR] == 0x0E, "Unexpected stock MenuBtn 3 page count at 0x0D85F"
    assert rom[STAGE7C_MB4_CNT_ADDR] == 0x07, "Unexpected stock MenuBtn 4 (Arp) page count at 0x0D860"
    assert bytes(rom[STAGE7_FT_MAX_HOOK : STAGE7_FT_MAX_HOOK + 8]) == bytes.fromhex("7860 6A21 0000 0012"), (
        "Unexpected stock opcode at Filter Type step-max site 0x073B2"
    )
    assert bytes(rom[STAGE7_FT_STR_PTR : STAGE7_FT_STR_PTR + 2]) == bytes.fromhex("98D0"), (
        "Unexpected stock Filter Type string formatter ptr at 0x0DAA6"
    )
    assert bytes(rom[STAGE6B_MB3_ENT_HOOK : STAGE6B_MB3_ENT_HOOK + 8]) == bytes.fromhex("5E00 4964 5A00 49B2"), (
        "Unexpected stock bytes at MenuBtn on_enter 0x0D954"
    )
    assert bytes(rom[STAGE6B_MB3_ENC_HOOK : STAGE6B_MB3_ENC_HOOK + 8]) == bytes.fromhex("F801 6AA8 0001 D303"), (
        "Unexpected stock bytes at MenuBtn on_encoder 0x0DA1A"
    )
    assert bytes(rom[STAGE6B_MB3_WRAP_HOOK : STAGE6B_MB3_WRAP_HOOK + 6]) == bytes.fromhex("4B14 0C6E 1A0E"), (
        "Unexpected stock bytes at MenuBtn page clamp 0x0DA60"
    )
    assert bytes(rom[STAGE6B_MB3_DISP_HOOK : STAGE6B_MB3_DISP_HOOK + 6]) == bytes.fromhex("5E00 49B2 5470"), (
        "Unexpected stock bytes at MenuBtn page draw 0x0DA72"
    )
    assert bytes(rom[STAGE6_ENV3_SKIP_ADDR : STAGE6_ENV3_SKIP_ADDR + 8]) == bytes.fromhex("5C00 1B1E 7830 6A29"), (
        "Unexpected stock bytes at Env 3 HI08 writer 0x12D6A"
    )
    assert bytes(rom[STAGE6_ENV1_DR_ADDR : STAGE6_ENV1_DR_ADDR + 8]) == bytes.fromhex("7860 6A28 0000 003F"), (
        "Unexpected stock bytes at Env 1 Decay HI08 writer 0x12E6A"
    )
    assert bytes(rom[STAGE6_ENV2_CALL_ADDR : STAGE6_ENV2_CALL_ADDR + 8]) == bytes.fromhex("5C00 1974 7830 6A29"), (
        "Unexpected stock bytes at Env 2 Peak HI08 writer 0x12F14"
    )
    assert bytes(rom[STAGE6_LFO1_ENTRY : STAGE6_LFO1_ENTRY + 8]) == bytes.fromhex("7904 007E 5C00 EC54"), (
        "Unexpected stock bytes at LFO 1 HI08 entry 0x12FEE"
    )
    assert bytes(rom[STAGE6_NOTEON_LFO_JMP : STAGE6_NOTEON_LFO_JMP + 4]) == bytes.fromhex("5800 0DEA"), (
        "Unexpected stock bytes at Note-On LFO tail branch 0x12208"
    )
    assert rom[0x1301E:0x13026] == bytes.fromhex("7860 6A2A 0000 0049"), "Unexpected stock LFO1 Sync at 0x1301E"
    assert rom[0x13044:0x1304C] == bytes.fromhex("7860 6A20 0000 0048"), "Unexpected stock LFO1 Rate at 0x13044"
    assert rom[0x130E8:0x130F0] == bytes.fromhex("7860 6A28 0000 004A"), "Unexpected stock LFO1 Delay at 0x130E8"
    assert bytes(rom[STAGE6_LFO_DRV_ADDR : STAGE6_LFO_DRV_ADDR + 8]) == bytes.fromhex("7860 6A21 0000 0084"), (
        "Unexpected stock bytes at LFO 2 HI08 copy 0x13154"
    )
    assert bytes(rom[STAGE6_DEAD1685A_ADDR : STAGE6_DEAD1685A_ADDR + 8]) == bytes.fromhex("0100 6DF0 0100 6DF1"), (
        "Unexpected stock bytes at dead 0-XREF cave 0x1685A"
    )
    assert bytes(rom[STAGE6_FX_TAIL_HOOK : STAGE6_FX_TAIL_HOOK + 4]) == bytes.fromhex("5470 5470"), (
        "Unexpected stock bytes at Pan Mod LFO tail 0x14248"
    )
    assert bytes(rom[STAGE6_BTN_A_PTR : STAGE6_BTN_A_PTR + 4]) == bytes.fromhex("0000 B6E8")
    assert bytes(rom[STAGE6_BTN_B_PTR : STAGE6_BTN_B_PTR + 4]) == bytes.fromhex("0000 B6E8")
    assert bytes(rom[STAGE6_LFO_SEL_PTR : STAGE6_LFO_SEL_PTR + 4]) == bytes.fromhex("0000 B988")
    assert bytes(rom[STAGE6_SPEED_KNOB_PTR : STAGE6_SPEED_KNOB_PTR + 4]) == bytes.fromhex("0000 B704")
    assert bytes(rom[STAGE6_DELAY_KNOB_PTR : STAGE6_DELAY_KNOB_PTR + 4]) == bytes.fromhex("0000 B704")

    caves, s6_syms = build_stage6_lfo3_caves(stage2_syms)

    # 1. Patch 3 base-register nibbles inside LFO 1 body (er6 -> er4 for +3 stride on LFO 2: 0x48/49/4A -> 0x4B/4C/4D)
    rom[0x1301F] = 0x40
    rom[0x13045] = 0x40
    rom[0x130E9] = 0x40

    # 2. Parameterize shared 630 B Osc 1/2/3 body (0x12244..0x124B9) + skip bypassed Note-On VX_ENV3_PEAK
    #    - 0x12244..0x1224B: mov.l er4, er2; add.l er3, er2; mov.b @(0x80:16, er2), r1h (patch[0x80 + osc_idx])
    rom[STAGE6_OSC1_BODY_ADDR : STAGE6_OSC1_BODY_ADDR + 8] = bytes.fromhex("0FC2 0AB2 6E21 0080")
    #    - 8 unstrided patch loads (0x06, 0x00, 0x22..0x24, 0x1F..0x21): redirect base er6 -> er4 (unmodified patch_base!)
    for unstr_off in (0x122B6, 0x12308, 0x123C2, 0x123D8, 0x123EE, 0x1243C, 0x12456, 0x12470):
        rom[unstr_off + 1] = 0x40
    #    - 0x122BE..0x122BF: shift count r0h = r3l (osc_idx 0/1/2)
    rom[0x122BE:0x122C0] = bytes.fromhex("0CB0")
    #    - (0x134B4..0x134EF stock VX_ENV1_PEAK restored; 0x13478..0x134B3 overwritten by S7b_VelFix_PageBtn below!)

    # 2b. v1.7.0 Parameterize shared Osc 1/2/3 Pitch body (0x11F5C..0x1202B):
    #     - Redirect 2 unstrided patch loads (0x06 @ 0x11F5C, 0x00 @ 0x11FAE) from er6 -> er4 (unmodified patch_base!)
    #     - Replace mov.b #0, r0h (0x11F64..0x11F65) with mov.b r0h, r0h (0C 00: sets Z=(osc_idx==0) for 0x11F66 beq!)
    rom[0x11F5D] = 0x40
    rom[0x11F64:0x11F66] = bytes([0x0C, 0x00])
    rom[0x11FAF] = 0x40

    # 3. Patch 0x12FEE & Note-On tail 0x12208 -> bra lfo12_driver (0x13156)
    drv_disp = s6_syms["lfo12_driver"] - (STAGE6_LFO1_ENTRY + 4)
    rom[STAGE6_LFO1_ENTRY : STAGE6_LFO1_ENTRY + 4] = bytes([0x58, 0x00]) + drv_disp.to_bytes(2, "big", signed=True)
    noteon_disp = s6_syms["lfo12_driver"] - (STAGE6_NOTEON_LFO_JMP + 4)
    rom[STAGE6_NOTEON_LFO_JMP : STAGE6_NOTEON_LFO_JMP + 4] = bytes([0x58, 0x00]) + noteon_disp.to_bytes(2, "big", signed=True)

    # 4. Write all assembled Stage 6 + Stage 6b H8/300H cave payloads
    for name, (base, limit, payload) in caves.items():
        rom[base : base + len(payload)] = payload

    # 5. Patch 0x14248 (tail of Pan Mod LFO 0x141B0) -> jmp @s6_lfo3_from_fx
    rom[STAGE6_FX_TAIL_HOOK : STAGE6_FX_TAIL_HOOK + 4] = bytes([0x5A]) + s6_syms["s6_lfo3_from_fx"].to_bytes(3, "big")

    # 6. Patch 5 32-bit front-panel LFO dispatch pointers (all pass through stock outside Synth Mode != 0x29!)
    rom[STAGE6_BTN_A_PTR : STAGE6_BTN_A_PTR + 4] = s6_syms["s6_lfo_btn"].to_bytes(4, "big")
    rom[STAGE6_BTN_B_PTR : STAGE6_BTN_B_PTR + 4] = s6_syms["s6_lfo_btn"].to_bytes(4, "big")
    rom[STAGE6_LFO_SEL_PTR : STAGE6_LFO_SEL_PTR + 4] = s6_syms["s6_lfo_sel"].to_bytes(4, "big")
    rom[STAGE6_SPEED_KNOB_PTR : STAGE6_SPEED_KNOB_PTR + 4] = s6_syms["s6_lfo_knob"].to_bytes(4, "big")
    rom[STAGE6_DELAY_KNOB_PTR : STAGE6_DELAY_KNOB_PTR + 4] = s6_syms["s6_lfo_knob"].to_bytes(4, "big")

    # 7. Stage 6b + v1.6.0a + v1.7.0 + v1.7.1 MenuBtn 2 (Filter P2/P3), MenuBtn 3 (LFO 3 P14/P15/P16), MenuBtn 4 (Arp P7) + Notch/Phaser hooks
    rom[STAGE6B_MB2_CNT_ADDR] = 0x04
    rom[STAGE6B_MB3_CNT_ADDR] = 0x11
    rom[STAGE7C_MB4_CNT_ADDR] = 0x08
    rom[STAGE6B_MB3_ENT_HOOK : STAGE6B_MB3_ENT_HOOK + 4] = bytes([0x5A]) + s6_syms["s6b_enter_disp"].to_bytes(3, "big")
    rom[STAGE6B_MB3_ENC_HOOK : STAGE6B_MB3_ENC_HOOK + 8] = (
        bytes([0x5A]) + s6_syms["s6b_enc"].to_bytes(3, "big") + bytes([0x00, 0x00, 0x00, 0x00])
    )
    rom[STAGE6B_MB3_WRAP_HOOK : STAGE6B_MB3_WRAP_HOOK + 6] = (
        bytes([0x5A]) + s6_syms["s6b_page_wrap"].to_bytes(3, "big") + bytes([0x00, 0x00])
    )
    rom[STAGE6B_MB3_DISP_HOOK : STAGE6B_MB3_DISP_HOOK + 4] = bytes([0x5E]) + s6_syms["s6b_disp"].to_bytes(3, "big")
    # Notch & Phaser: 0x073B2 button max=4 hook, 0x0DAA6 <0x10000 string ptr, C13 flp -> s7_filt_notch
    rom[STAGE7_FT_MAX_HOOK : STAGE7_FT_MAX_HOOK + 8] = (
        bytes([0x5E]) + s6_syms["s7_filt_type_max"].to_bytes(3, "big") + bytes([0x00, 0x00, 0x00, 0x00])
    )
    rom[STAGE7_FT_STR_PTR : STAGE7_FT_STR_PTR + 2] = s6_syms["s7_filt_type_str"].to_bytes(2, "big")
    flp_addr = stage2_syms["flp"]
    rom[flp_addr : flp_addr + 4] = bytes([0x5A]) + s6_syms["s7_filt_notch"].to_bytes(3, "big")

    # 8. v1.6.0b 3-Slot Mod Matrix front-panel hooks (Select 0x0B51A, Control 0x0B60A, PopupRet 0x080F6)
    rom[STAGE7B_MM_SEL_PTR : STAGE7B_MM_SEL_PTR + 4] = s6_syms["mm_select_btn"].to_bytes(4, "big")
    rom[STAGE7B_MM_CTRL_PTR : STAGE7B_MM_CTRL_PTR + 4] = s6_syms["mm_control_knob"].to_bytes(4, "big")
    rom[STAGE7B_MM_POPUP_HOOK : STAGE7B_MM_POPUP_HOOK + 10] = (
        bytes([0x5A]) + s6_syms["mm_popup_ret"].to_bytes(3, "big") + bytes(6)
    )

    # 9. v1.7.0 Osc Semitone -24..+24 hooks (Pot Scaler 0x08AB8 & Encoder 0x07F38; Synth Mode CC 40/48/56 only!)
    rom[STAGE7C_SEMI_POT_HOOK : STAGE7C_SEMI_POT_HOOK + 8] = (
        bytes([0x5E]) + s6_syms["osc_semi_pot"].to_bytes(3, "big") + bytes([0x00, 0x00, 0x00, 0x00])
    )
    rom[STAGE7C_SEMI_ENC_HOOK : STAGE7C_SEMI_ENC_HOOK + 8] = (
        bytes([0x5E]) + s6_syms["osc_semi_enc"].to_bytes(3, "big") + bytes([0x00, 0x00, 0x00, 0x00])
    )

    # 10. v2.0.0 Link FX Block 2 Chor_Level.next_page (0x0A74E) -> PHASER_P1_DESC (< 0x10000)
    rom[0x0A74E:0x0A750] = s6_syms["phaser_p1_desc"].to_bytes(2, "big")

    summary = ", ".join(f"{n}@0x{b:05X}[{len(p)}/{l}B]" for n, (b, l, p) in caves.items())
    print(
        f"Applied Stage 6+6b LFO 3 (Sel@0x{s6_syms['s6_lfo_sel']:05X}, Btn@0x{s6_syms['s6_lfo_btn']:05X}, "
        f"Knob@0x{s6_syms['s6_lfo_knob']:05X}, HI08@0x{s6_syms['s6_lfo3_send']:05X}, "
        f"MB3@0x{s6_syms['s6b_enter_disp']:05X}/0x{s6_syms['s6b_enc']:05X}): {summary}"
    )
    return s6_syms


def verify_with_ghidra(le24_bin: Path, out_asm: Path, ghidra_bat: Path) -> None:
    if not ghidra_bat.exists():
        raise FileNotFoundError(f"Ghidra analyzeHeadless not found at {ghidra_bat}")
    proj_dir = le24_bin.parent / "ghidra_verify_proj"
    proj_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(ghidra_bat),
        str(proj_dir),
        "verify_helloworld",
        "-import",
        str(le24_bin),
        "-overwrite",
        "-processor",
        "DSP56300:LE:24:default",
        "-scriptPath",
        str(SCRIPT_DIR / "ghidra_scripts"),
        "-postScript",
        "DumpDSP56367.java",
        str(out_asm),
    ]
    print(f"Running Ghidra verification disassembly on {le24_bin.name}...")
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        print(res.stdout[-3000:])
        print(res.stderr[-3000:])
        raise RuntimeError(f"Ghidra verification failed (rc={res.returncode})")
    print(f"  Verified disassembly written to {out_asm}")


def apply_stage3_dsp_overlay(
    rom: bytearray,
    stock_rom: bytes,
    dsp_payload: bytes,
    word_count: int,
) -> dict[str, int]:
    """
    Install Option A2 Single-Header Split-Feed Stage 3 DSP Boot Overlay (Tier 1: +232w -> 3,892w).
      - Reclaims 4 verified dead/legacy Tier 1 Flash pockets (698 B = 232w), keeping native 0x42 SysEx,
        Stage 1 OMR (0x0DFEE), Bootloader (0x00000..0x03FFF), and Tier 2 FX menus 100% untouched.
      - Places the 68 B Option A2 loader strictly in >= 0x10000 free caves (Dead15892 + Stage 6 tails),
        reusing stock 0x14A58 TXDE-polled HI08 24-bit word streamer verbatim (0w DSP overhead!).
    """
    # Strict stock-ROM assertions before touching a single byte
    assert bytes(rom[0x149AA:0x149B4]) == bytes.fromhex("7A04 0000 E00C 5C00 0098"), (
        "Unexpected stock bytes at DSP_BOOT Stage 2 call site 0x149AA..0x149B3"
    )
    assert bytes(rom[0x14A58:0x14A60]) == bytes.fromhex("7850 6A28 0000 0004"), (
        "Unexpected stock bytes at HI08 TXDE word loop 0x14A58"
    )
    assert bytes(rom[0x15926:0x1593A]) == bytes.fromhex("1C90 5870 00F2 A040 5870 00AC A041 5870 00A6 4008"), (
        "Unexpected stock bytes at SysEx product-ID dispatcher 0x15926..0x15939"
    )
    assert bytes(rom[0x15C5C:0x15C64]) == bytes.fromhex("7A05 0001 7E70 5C00"), (
        "Unexpected stock bytes at T1_P1_KStatMain 0x15C5C"
    )
    assert bytes(rom[0x159DC:0x159E6]) == bytes.fromhex("5470 6848 5C00 FF6C 7920"), (
        "Unexpected stock bytes at 0x159DC rts / T1_P2_KStatDisp 0x159DE"
    )
    assert bytes(rom[0x10D0A:0x10D12]) == bytes.fromhex("0202 0300 0000 0000"), (
        "Unexpected stock bytes at T1_P3_KStatTbl 0x10D0A"
    )
    assert bytes(rom[0x0DD5E:0x0DD6E]) == b"TESTING CPU RAM\x00", (
        "Unexpected stock bytes at T1_P4_RamTest 0x0DD5E"
    )
    assert bytes(rom[0x0DD95:0x0DDA4]) == b"\xffSEND MIDI OS ?", (
        "Unexpected stock bytes at live SEND MIDI OS string 0x0DD95"
    )
    assert bytes(rom[STAGE3_LOOP_CAVE_ADDR : STAGE3_LOOP_CAVE_ADDR + 8]) == bytes.fromhex("6840 6E48 0001 A020"), (
        "Unexpected stock bytes in Dead15892 cave 0x15892"
    )
    # Verify Stage 6 tails reserved for Option A2 loader are still completely untouched
    for tail_name, t_start, t_len in (
        ("S6_LfoDedup_UI tail", STAGE3_ENTRY_CAVE_ADDR, 12),
        ("S6_RatePkt_Sel tail", STAGE3_SETUP_CAVE_ADDR, 10),
        ("S6b_Osc2Cave_Send tail", STAGE3_TBL_CAVE_ADDR, 18),
    ):
        assert bytes(rom[t_start : t_start + t_len]) == stock_rom[t_start : t_start + t_len], (
            f"Stage 6 overflowed into {tail_name} @ 0x{t_start:05X}..0x{t_start + t_len - 1:05X}"
        )

    # 1. Cleanly disable legacy A-Station (0x40) & K-Station (0x41) SysEx branches; native 0x42 (0x15928 -> 0x15A1E) untouched!
    rom[0x1592E:0x15932] = bytes([0x00, 0x00, 0x00, 0x00])  # nop; nop (0x40 falls through to 0x15938: bra 0x15942 -> rts)
    rom[0x15934:0x15938] = bytes([0x00, 0x00, 0x00, 0x00])  # nop; nop (0x41 falls through to 0x15938: bra 0x15942 -> rts)

    # 2. Slice Stage 3 DSP payload [3660 : word_count] across active Tier 1 pockets (skipping unused pockets!)
    s2_words = min(word_count, DSP_STAGE2_MAX_WORDS)
    s3_words = max(0, word_count - DSP_STAGE2_MAX_WORDS)
    if s3_words > DSP_STAGE3_MAX_WORDS:
        raise RuntimeError(
            f"Stage 3 DSP overflow ({s3_words} words > {DSP_STAGE3_MAX_WORDS}w Tier 1 capacity)"
        )

    s3_bytes = dsp_payload[DSP_STAGE2_MAX_WORDS * 3 :]
    assert len(s3_bytes) == s3_words * 3
    active_entries: list[tuple[str, int, int]] = []  # (name, rom_addr, words)
    word_cursor = 0
    for p_name, p_start, p_end in DSP_STAGE3_POCKETS:
        cap_w = (p_end - p_start) // 3
        take_w = min(s3_words - word_cursor, cap_w)
        if take_w > 0:
            chunk = s3_bytes[word_cursor * 3 : (word_cursor + take_w) * 3]
            rom[p_start : p_start + len(chunk)] = chunk
            active_entries.append((p_name, p_start, take_w))
            word_cursor += take_w
    assert word_cursor == s3_words

    # 3. Assemble Option A2 Single-Header Split-Feed H8S Loader (<= 68 B, all >= 0x10000!)
    #    Hook 0x149B0: bsr s3_entry (er4 = 0x0000E00C, er5 = 0x00600000 from stock 0x14982/0x149AA)
    ext = {
        "HI08_TXDE_LOOP": 0x00014A58,  # Stock TXDE-polled 24-bit word streamer: (er4=src, e3=count, er5=0x600000) -> rts
        "S3_TBL": STAGE3_TBL_CAVE_ADDR,
    }
    s2_stream_words = 2 + s2_words  # 2-word HI08 header @ 0x0E00C (total_words, 0x000000) + Stage 2 words

    # 3a. S3_Entry @ 0x132A6 (12 / 12 B): stream 2-word header + Stage 2 words, then branch to s3_setup
    s3_entry = H8Asm(STAGE3_ENTRY_CAVE_ADDR, 12, "S3_Entry")
    s3_entry.mark("s3_entry")
    s3_entry.emit(0x79, 0x0B, (s2_stream_words >> 8) & 0xFF, s2_stream_words & 0xFF)  # mov.w #(2+s2_words), e3
    s3_entry.bsr16("HI08_TXDE_LOOP")                                                  # bsr 0x00014A58
    s3_entry.bcc16(0x00, "s3_setup")                                                  # bra 0x0001307E

    # 3b. S3_Setup @ 0x1307E (10 / 10 B): load S3_TBL ptr into er2, branch to s3_loop_go
    s3_setup = H8Asm(STAGE3_SETUP_CAVE_ADDR, 10, "S3_Setup")
    s3_setup.mark("s3_setup")
    s3_setup.movl_imm(2, "S3_TBL")                                                    # mov.l #0x00012726, er2
    s3_setup.bcc16(0x00, "s3_loop_go")                                                # bra 0x00015892

    # 3c. S3_Loop @ 0x15892 (30 / 30 B in Dead15892): walk 4-byte packed (cnt8<<24 | addr24) table -> bsr 0x14A58
    s3_loop = H8Asm(STAGE3_LOOP_CAVE_ADDR, 30, "S3_Loop")
    s3_loop.mark("s3_loop_go")
    s3_loop.emit(0xF9, len(active_entries))                                           # mov.b #N_ACTIVE, r1l (sets Z if 0)
    s3_loop.bcc8(0x47, "s3_done")                                                     # beq s3_done
    s3_loop.mark("s3_loop")
    s3_loop.emit(0x01, 0x00, 0x6D, 0x24)                                              # mov.l @er2+, er4 (even-aligned!)
    s3_loop.emit(0x0D, 0xC0)                                                          # mov.w e4, r0 (r0h=cnt8, r0l=addr_hi)
    s3_loop.emit(0x0C, 0x08)                                                          # mov.b r0h, r0l (r0l=cnt8)
    s3_loop.emit(0x18, 0x00)                                                          # sub.b r0h, r0h (r0=cnt8)
    s3_loop.emit(0x0D, 0x0B)                                                          # mov.w r0, e3 (e3=cnt8)
    s3_loop.emit(0x79, 0x6C, 0x00, 0xFF)                                              # and.w #0x00FF, e4 (er4=0x00xxxxxx)
    s3_loop.bsr16("HI08_TXDE_LOOP")                                                   # bsr 0x00014A58
    s3_loop.emit(0x1A, 0x09)                                                          # dec.b r1l
    s3_loop.bcc8(0x46, "s3_loop")                                                     # bne s3_loop
    s3_loop.mark("s3_done")
    s3_loop.emit(0x54, 0x70)                                                          # rts -> 0x149B4!

    # 3d. S3_Tbl @ 0x12726 (4*N / 18 B, even-aligned in S6b_Osc2Cave_Send tail)
    s3_tbl = H8Asm(STAGE3_TBL_CAVE_ADDR, 18, "S3_Tbl")
    s3_tbl.mark("s3_tbl")
    for _, p_start, take_w in active_entries:
        assert 1 <= take_w <= 255 and 0 <= p_start <= 0xFFFFFF
        packed = (take_w << 24) | p_start
        s3_tbl.emit(*packed.to_bytes(4, "big"))

    blocks = (s3_entry, s3_setup, s3_loop, s3_tbl)
    all_syms = dict(ext)
    for b in blocks:
        all_syms.update(b.labels)
    for b in blocks:
        payload = b.resolve(all_syms)
        rom[b.base : b.base + len(payload)] = payload

    # 4. Patch 0x149B0..0x149B3: bsr s3_entry
    hook_disp = all_syms["s3_entry"] - (STAGE3_BOOT_HOOK_ADDR + 4)
    assert -32768 <= hook_disp <= 32767
    rom[STAGE3_BOOT_HOOK_ADDR : STAGE3_BOOT_HOOK_ADDR + 4] = (
        bytes([0x5C, 0x00]) + hook_disp.to_bytes(2, "big", signed=True)
    )

    pkt_summary = ", ".join(f"{n}@0x{a:05X}[{w}w]" for n, a, w in active_entries) or "none (Stage 2 only)"
    tbl_bytes = len(active_entries) * 4
    print(
        f"Applied Stage 3 Option A2 DSP Boot Overlay ({s3_words}/{DSP_STAGE3_MAX_WORDS}w -> total {word_count}/{DSP_TOTAL_MAX_WORDS}w; "
        f"H8S loader={12 + 10 + 30 + tbl_bytes}B >=0x10000): {pkt_summary}"
    )
    return all_syms


def build_patched_rom(
    stock_rom: bytes,
    dsp_payload: bytes,
    word_count: int,
    ver_str: str,
    version_tag: bytes,
    lcd_overrides_path: Path,
    *,
    preview_glyphs: bool = False,
) -> tuple[bytearray, int]:
    """
    Single-source-of-truth ROM patcher shared by CLI `build_and_pack.py` and GUI `patcher/xos_patcher.py`.
    Injects Stage 2 + Stage 3 DSP (up to 3,892w), VERSION, LCD overrides, Stages 2-6b H8S hooks,
    Option A2 split-feed DSP boot loader, and enforces the Bootloader Guardrail.
    """
    if word_count > DSP_TOTAL_MAX_WORDS:
        raise RuntimeError(
            f"Assembled DSP image ({word_count} words) exceeds Stage 2+3 limit ({DSP_TOTAL_MAX_WORDS} words)."
        )

    rom = bytearray(stock_rom)
    s2_words = min(word_count, DSP_STAGE2_MAX_WORDS)
    # Write total word_count into HI08 header @ 0x0E00C (Option A2 streams header + Stage 2 + Stage 3 contiguously!)
    hi08_header = word_count.to_bytes(3, "big") + (0x000000).to_bytes(3, "big")
    blob = hi08_header + dsp_payload[: s2_words * 3]
    slot_len = DSP_STAGE2_END_OFFSET - DSP_STAGE2_HEADER_OFFSET
    if len(blob) > slot_len:
        raise RuntimeError(f"DSP Stage 2 blob ({len(blob)} bytes) exceeds ROM slot ({slot_len} bytes).")

    rom[DSP_STAGE2_HEADER_OFFSET : DSP_STAGE2_HEADER_OFFSET + len(blob)] = blob
    rom[DSP_STAGE2_HEADER_OFFSET + len(blob) : DSP_STAGE2_END_OFFSET] = b"\x00" * (slot_len - len(blob))
    print(
        f"Injected DSP Stage 2 at ROM 0x{DSP_STAGE2_HEADER_OFFSET:05X} "
        f"(header total={word_count}w, Stage2={s2_words}w, {len(blob)} bytes, zero-padded {slot_len - len(blob)} bytes)"
    )

    apply_rom_version_bytes(rom, ver_str, version_tag)
    n_overrides = apply_lcd_overrides(rom, lcd_overrides_path, version_str=ver_str)
    if n_overrides:
        print(f"Applied {n_overrides} safe in-place LCD string override(s) from {lcd_overrides_path}")
    stage2_syms = apply_wave_glyph_lcd_hook(rom)
    apply_distortion_menu_page2(rom)
    apply_stage4_and_stage5(rom, stage2_syms, ver_str)
    apply_stage6_lfo3(rom, stage2_syms)
    apply_stage3_dsp_overlay(rom, stock_rom, dsp_payload, word_count)
    if preview_glyphs:
        print(format_wave_glyph_preview())

    verify_bootloader_protection(rom, stock_rom, version_tag[1:3])
    return rom, n_overrides


def main() -> None:
    parser = argparse.ArgumentParser(description="Build clean-room DSP56367 firmware and pack into X-Station .syx")
    parser.add_argument("--src", type=Path, default=Path("src/main.asm"))
    parser.add_argument("--stock-syx", type=Path, default=Path("XS3003 OS.syx"))
    parser.add_argument("--lcd-overrides", type=Path, default=Path("config/lcd_overrides.json"))
    parser.add_argument("--version-file", type=Path, default=Path("VERSION"))
    parser.add_argument("-o", "--output", type=Path, default=Path("dist/xstation_helloworld.syx"))
    parser.add_argument("--verify-ghidra", action="store_true", help="Run Ghidra Headless round-trip disassembly check")
    parser.add_argument("--preview-glyphs", action="store_true", help="Print ASCII preview of all 20 10x8 CGRAM wave glyphs")
    args = parser.parse_args()

    build_dir = Path("build")
    build_dir.mkdir(parents=True, exist_ok=True)
    stock_rom_path = build_dir / "stock_rom.bin"
    stock_meta_path = build_dir / "stock_rom.meta.json"

    if not stock_rom_path.exists() or not stock_meta_path.exists():
        unpack_syx.unpack_syx(args.stock_syx, stock_rom_path, stock_meta_path)

    # 1. Assemble DSP56367 source (with recursive `include` support)
    out_dsp_bin = build_dir / "helloworld.bin"
    out_dsp_lod = build_dir / "helloworld.lod"
    out_dsp_le24 = build_dir / "helloworld_le24.bin"

    mem, syms, mod_words = asm56367.assemble_source(src_path=args.src)
    word_count = asm56367.write_outputs(mem, out_dsp_bin, out_dsp_lod, out_dsp_le24)
    actual_used_words = len(mem)
    s2_used = sum(1 for a in mem if a < DSP_STAGE2_MAX_WORDS)
    s3_used = sum(1 for a in mem if a >= DSP_STAGE2_MAX_WORDS)
    pct = 100.0 * actual_used_words / DSP_TOTAL_MAX_WORDS
    print(
        f"Assembled {args.src} -> {out_dsp_bin} "
        f"(used={actual_used_words} / {DSP_TOTAL_MAX_WORDS} words [{pct:.1f}%], "
        f"span={word_count}w [Stage2={s2_used}/{DSP_STAGE2_MAX_WORDS}w, Stage3={s3_used}/{DSP_STAGE3_MAX_WORDS}w], "
        f"{word_count * 3} bytes, {len(syms)} symbols)"
    )
    for mod, cnt in mod_words.items():
        print(f"  P-budget {mod}: {cnt} words")

    if word_count > DSP_TOTAL_MAX_WORDS:
        raise SystemExit(
            f"FAIL: Assembled DSP image span ({word_count} words) exceeds Stage 2+3 limit ({DSP_TOTAL_MAX_WORDS} words)"
        )

    # 2. Inject DSP Stage 2, VERSION, LCD overrides & all verified H8S caves via unified builder
    stock_rom = stock_rom_path.read_bytes()
    ver_str, major, minor, patch, version_tag = load_version(args.version_file)
    print(f"Firmware VERSION: {ver_str} (SysEx tag={version_tag.hex(' ')}, flash screen='RCVE {major}.{minor}.{patch:02d}')")
    rom, _ = build_patched_rom(
        stock_rom,
        out_dsp_bin.read_bytes(),
        word_count,
        ver_str,
        version_tag,
        args.lcd_overrides,
        preview_glyphs=args.preview_glyphs,
    )

    patched_rom_path = build_dir / "xstation_helloworld_rom.bin"
    patched_rom_path.write_bytes(rom)

    # 4. Repack into valid .syx with version-encoded tag & freshly computed packet/grand checksums
    repack_syx.repack_syx(patched_rom_path, args.output, tag=version_tag)

    # 5. Sanity-verify the generated .syx unpacks cleanly with valid checksums!
    verify_bin = build_dir / "verify_roundtrip_rom.bin"
    unpacked = unpack_syx.unpack_syx(args.output, verify_bin, meta_path=None, extract_dsp=False)
    assert unpacked == bytes(rom), "Round-trip verification of generated .syx failed!"
    verify_bootloader_protection(unpacked, stock_rom, version_tag[1:3])
    print(f"PASS: {args.output} verified via unpack_syx.py checksum & vector check!")

    # 6. Optional Ghidra round-trip disassembly check
    if args.verify_ghidra:
        verify_with_ghidra(out_dsp_le24, build_dir / "ghidra_out" / "helloworld_verified.asm", DEFAULT_GHIDRA)


if __name__ == "__main__":
    main()
