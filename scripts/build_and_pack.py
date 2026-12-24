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


# Hardware-verified V12 display-only H8S LCD hook for '  0-Spread Mode-'
# Occupies only dead unreferenced KS4/KS5 string pockets (0x10C02, 0x10C44, 0x10C79).
SPREAD_LCD_STR = b"  0-Spread Mode-\x00"
H8S_HOOK_04B6A = bytes([0x5A, 0x01, 0x0C, 0x02])  # jmp @0x00010C02
H8S_POCKET1_10C02 = bytes([
    0x6A, 0x28, 0x00, 0x01, 0xD2, 0x88,  # mov.b @0x0001D288, r0l   (Template idx)
    0xA8, 0x29,                          # cmp.b #0x29, r0l         (Synth Mode)
    0x46, 0x12,                          # bne   0x10C1E
    0x6E, 0x68, 0x00, 0x10,              # mov.b @(0x10, er6), r0l  (Control type)
    0xA8, 0x01,                          # cmp.b #0x01, r0l         (CC)
    0x46, 0x0A,                          # bne   0x10C1E
    0x6E, 0x68, 0x00, 0x17,              # mov.b @(0x17, er6), r0l  (CC num)
    0xA8, 0x0C,                          # cmp.b #0x0C, r0l         (CC 12 PAN Mod Rate)
    0x46, 0x02,                          # bne   0x10C1E
    0x40, 0x26,                          # bra   0x10C44
    0x5E, 0x00, 0x89, 0xEE,              # jsr   @0x000089EE        (stock formatter)
    0x5A, 0x00, 0x4B, 0x6E,              # jmp   @0x00004B6E        (resume stock flow)
])
H8S_POCKET2_10C44 = bytes([
    0x6D, 0xF5,                          # push.w r5
    0x5E, 0x00, 0x6E, 0x4C,              # jsr   @0x00006E4C        (clear Line 2)
    0x6D, 0x75,                          # pop.w  r5
    0xAD, 0x00,                          # cmp.b #0x00, r5l         (Rate == 0?)
    0x46, 0xCE,                          # bne   0x10C1E
    0x6A, 0x28, 0x00, 0x01, 0x85, 0xED,  # mov.b @0x000185ED, r0l   (SYNC Pan Rate)
    0x46, 0xC6,                          # bne   0x10C1E
    0x7A, 0x06, 0x00, 0x01, 0x0C, 0x79,  # mov.l #0x00010C79, er6   ("  0-Spread Mode-")
    0x5A, 0x00, 0x4B, 0x8E,              # jmp   @0x00004B8E        (print @er6 directly)
])


def apply_spread_lcd_hook(rom: bytearray) -> None:
    """Apply hardware-verified V12 display-only H8S '-Spread Mode-' LCD hook."""
    assert bytes(rom[0x04B6A:0x04B6E]) == bytes([0x5C, 0x00, 0x3E, 0x80]), "Unexpected opcode at 0x04B6A"
    assert bytes(rom[0x10C02:0x10C13]) == b"\xffDUMPING PROGRAM\x00"
    assert bytes(rom[0x10C33:0x10C43]) == b"\xffSOUND RECEIVED\x00"
    assert bytes(rom[0x10C43:0x10C58]) == b"\xffPERF SOUND RECEIVED\x00"
    assert bytes(rom[0x10C6A:0x10C79]) == b"\xffRECD PROGRAM \x00"
    assert bytes(rom[0x10C79:0x10C8A]) == b"\xffRECEIVED PERF \x00\x00"

    rom[0x04B6A : 0x04B6E] = H8S_HOOK_04B6A
    rom[0x10C02 : 0x10C02 + len(H8S_POCKET1_10C02)] = H8S_POCKET1_10C02
    rom[0x10C44 : 0x10C44 + len(H8S_POCKET2_10C44)] = H8S_POCKET2_10C44
    rom[0x10C79 : 0x10C79 + len(SPREAD_LCD_STR)] = SPREAD_LCD_STR

    # Guardrail: adjacent live strings strictly untouched
    assert bytes(rom[0x10C33:0x10C43]) == b"\xffSOUND RECEIVED\x00"
    assert bytes(rom[0x10C6A:0x10C79]) == b"\xffRECD PROGRAM \x00"
    print("Applied V12 display-only H8S '-Spread Mode-' LCD hook (0x04B6A -> 0x10C02/10C44/10C79)")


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
STAGE2_REVTBL_ADDR = 0x0DEF6      # Compact 6x4B Reverb Type table (24 B: 0x0DEF6..0x0DF0D)
STAGE2_CAVE9_ADDR = 0x0DF0E       # C9+: Freed Reverb/Delay tables (do_adsr, 144/148 B)
STAGE2_CAVE13_ADDR = 0x1389C      # C13: Dead 0-XREF fn (do_filter, 168/172 B)
STAGE2_REV2_ADDR = 0x13F42        # Compact 2-word exact 0x4C4+0x4D0 sender (92/94 B)
WAVE_GLYPH_CODE_ADDR = 0x13F9E    # C2+: Main 0x04B8E dispatcher + Dist + unpack_10x8 + proc_enter/finish (530/530 B)
WAVE_GLYPH_CAVE2_END = 0x141B0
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


def encode_wave_glyph_table() -> bytes:
    """Lossless 5-bit pack all 85 10x8 Osc frames into 850 bytes."""
    assert len(WAVE_GLYPH_FRAMES) == 85
    out = encode_packed_10x8_frames(WAVE_GLYPH_FRAMES)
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
    lines: list[str] = []
    for w_idx in range(17):
        chunk = WAVE_GLYPH_FRAMES[w_idx * 5 : (w_idx + 1) * 5]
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
    }

    # 0. Rev2Dist @ 0x13F42 (92 / 94 B): Bit-exact 2-word X_DIST_DECAY (0x4C4) + X_DIST_TYPE (0x4D0) HI08 sender
    rev2 = H8Asm(STAGE2_REV2_ADDR, 0x5E, "Rev2Dist")
    rev2.emit(0x78, 0x60, 0x6A, 0x28, 0x00, 0x00, 0x00, 0x0B, 0xA8, 0x05)  # r0l = min(RevType, 5)
    rev2.bcc8(0x43, "r_ok")
    rev2.emit(0xF8, 0x05)
    rev2.mark("r_ok")
    rev2.emit(0x10, 0x08, 0x10, 0x08, 0x17, 0x50, 0x17, 0x70)              # er0 = type * 4
    rev2.emit(0x7A, 0x10, 0x00, 0x00, 0xDE, 0xF6, 0x0F, 0x82)              # er2 = 0x0DEF6 + type * 4
    rev2.emit(0x78, 0x60, 0x6A, 0x20, 0x00, 0x00, 0x00, 0x0C)              # r0h = RevDecay (0..127)
    rev2.emit(0x6E, 0x28, 0x00, 0x01, 0x50, 0x00, 0x68, 0x21, 0x08, 0x10)  # r0 = (t1 * decay) + (t0 << 8)
    rev2.emit(0x0D, 0x09, 0x18, 0x11, 0x79, 0x04, 0x04, 0xC4)              # e1 = r0, r1h = 0, r4 = 0x04C4
    rev2.bsr16("HI08_PART_WR")
    rev2.emit(0x6F, 0x21, 0x00, 0x02, 0x10, 0x11)                          # r1 = w7 << 1
    rev2.emit(0x6B, 0x28, 0x00, 0x01, 0x7A, 0x84, 0x52, 0x81)              # er1 = (w7<<1) * sample_rate
    rev2.emit(0x79, 0x01, 0x01, 0x00, 0x52, 0x91, 0x79, 0x04, 0x04, 0xD0)  # er1 = e1 << 8, r4 = 0x04D0
    rev2.bsr16("HI08_PART_WR")
    rev2.bcc16(0x00, "PAN_MOD_START")

    assert (rev2.pc() + 1) & ~1 == WAVE_GLYPH_CODE_ADDR

    # 1. C2+ @ 0x13F9E (530 / 530 B): Main 0x04B8E dispatcher + Osc 0..16 + Dist(BYP) + unpack_10x8 + proc_enter/finish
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
    c2.bcc8(0x47, "do_dist")
    c2.emit(0xA8, 0x19)                                                    # CC 25 = Dst Level
    c2.bcc8(0x46, "s2_pass")

    # Distortion handler (r0l = CC, r0h = live_val): BYP matches fx_dist.inc true-bypass
    c2.mark("do_dist")
    c2.emit(0xF9, 0x01, 0x0C, 0x00)                                        # r1l = 1 (BYP); live_val == 0?
    c2.bcc8(0x47, "d_byp")
    c2.emit(0xA8, 0x5B)                                                    # Turning Dist Mix (>0)?
    c2.bcc8(0x46, "d_cmix")
    c2.emit(0x6A, 0x28, 0x00, 0x01, 0x85, 0xD7)                            # Distort Level > 0 -> active
    c2.bcc8(0x46, "d_act")
    c2.emit(0x6A, 0x28, 0x00, 0x01, 0x85, 0xE3)                            # Dst Level == 0 -> BYP
    c2.bcc8(0x47, "d_byp")
    c2.bcc8(0x40, "d_act")
    c2.mark("d_cmix")
    c2.emit(0x6A, 0x28, 0x00, 0x01, 0x85, 0xE1)                            # Turning drive (>0): Dist Mix == 0 -> BYP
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
    c2.bcc16(0x70, "append_2c_tag")
    c2.movl_imm(0, "STR_BYP")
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

    # Shared procedural epilogue: streams r1l bytes from @er5+ to CGRAM 0x02.., restores DDRAM & stack
    c2.mark("proc_finish")
    c2.emit(0x01, 0x00, 0x6D, 0xF6, 0xFE, 0x10, 0x5E, 0x00, 0x07, 0x4A)
    c2.mark("pf_lp")
    c2.emit(0x6C, 0x5E, 0x5E, 0x00, 0x07, 0x52, 0x1A, 0x09)
    c2.bcc8(0x46, "pf_lp")
    c2.emit(0x5E, 0x00, 0x6E, 0x60, 0x01, 0x00, 0x6D, 0x76)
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

    # 5. C9+ @ 0x0DF0E (144 / 148 B): Live 15x8 Procedural ADSR Contour (Env 1 & Env 2, CGRAM 0x02..0x04)
    c9 = H8Asm(STAGE2_CAVE9_ADDR, 148, "C9+_ADSR")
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
    return {b.name: (b.base, b.limit, b.resolve(all_syms)) for b in blocks}


def apply_wave_glyph_lcd_hook(rom: bytearray) -> None:
    """Apply Stage 2 (v1.4.4) display-only H8S Line 1 + Line 2 CGRAM UI hooks across verified ROM caves."""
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

    # Extract 6x4B compact Reverb Type table [t0, t1, w7_hi, w7_lo] from stock 0x0DEF6..0x0DF6D BEFORE overwriting
    rev_compact = bytearray()
    for t in range(6):
        row = rom[STAGE2_REVTBL_ADDR + t * 20 : STAGE2_REVTBL_ADDR + (t + 1) * 20]
        rev_compact.extend([row[0], row[1], row[14], row[15]])
    assert len(rev_compact) == 24
    assert bytes(rev_compact) == bytes.fromhex("1E6E01F4207302BC208203E8208C04E2209B06D620AA09C4")

    table = encode_wave_glyph_table()
    bank0 = table[0:400]      # Waves 0..7   (40 frames x 10 B)
    bank1 = table[400:700]    # Waves 8..13  (30 frames x 10 B)
    bank2 = table[700:850]    # Waves 14..16 (15 frames x 10 B)
    dist_tbl = encode_dist_curve_table()  # 4 frames x 10 B = 40 B
    caves = build_stage2_ui_caves()

    # C1 (0x13D8A): bra 0x00013F2C + Bank 0 (400 B) + Stage 2 literals (14 B) = 414/414 B
    c1_disp = WAVE_GLYPH_CAVE1_END - (WAVE_GLYPH_CAVE1_SKIP + 4)
    rom[WAVE_GLYPH_CAVE1_SKIP : WAVE_GLYPH_CAVE1_SKIP + 4] = bytes([0x58, 0x00]) + c1_disp.to_bytes(2, "big")
    rom[WAVE_GLYPH_BANK0_ADDR : WAVE_GLYPH_BANK0_ADDR + 400] = bank0
    c1_lits = b" OPEN\x00     \x00\x04\x00"
    assert len(c1_lits) == 14 and 0x13F1E + len(c1_lits) == WAVE_GLYPH_CAVE1_END
    rom[0x13F1E : 0x13F1E + len(c1_lits)] = c1_lits

    # C3 (0x13AE2): bra 0x00013C1C + Bank 1 (300/310 B)
    c3_disp = WAVE_GLYPH_CAVE3_END - (WAVE_GLYPH_CAVE3_SKIP + 4)
    rom[WAVE_GLYPH_CAVE3_SKIP : WAVE_GLYPH_CAVE3_SKIP + 4] = bytes([0x58, 0x00]) + c3_disp.to_bytes(2, "big")
    rom[WAVE_GLYPH_BANK1_ADDR : WAVE_GLYPH_BANK1_ADDR + 300] = bank1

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

    # Compact Reverb Type table (0x0DEF6..0x0DF0D, 24 B) + C11b ("Osc  Character ", 15/26 B)
    rom[STAGE2_REVTBL_ADDR : STAGE2_REVTBL_ADDR + 24] = rev_compact
    osc_char_str = b"Osc  Character "
    assert len(osc_char_str) == 15
    rom[STAGE2_CAVE11B_ADDR : STAGE2_CAVE11B_ADDR + 15] = osc_char_str

    # Write all assembled Stage 2 H8/300H code caves
    for name, (base, limit, payload) in caves.items():
        rom[base : base + len(payload)] = payload

    # Hook Line 1 (0x049E6 -> jsr @0x00014310) & Line 2 (0x04B8E -> jsr @0x00013F9E)
    rom[LINE1_CHAR_HOOK_ADDR : LINE1_CHAR_HOOK_ADDR + 4] = bytes([0x5E]) + STAGE2_CAVE12_ADDR.to_bytes(3, "big")
    rom[WAVE_GLYPH_HOOK_ADDR : WAVE_GLYPH_HOOK_ADDR + 4] = bytes([0x5E]) + WAVE_GLYPH_CODE_ADDR.to_bytes(3, "big")

    summary = ", ".join(f"{n}@0x{b:05X}[{len(p)}/{l}B]" for n, (b, l, p) in caves.items())
    print(f"Applied Stage 2 display-only H8S UI hooks (Line1 0x{LINE1_CHAR_HOOK_ADDR:05X}, Line2 0x{WAVE_GLYPH_HOOK_ADDR:05X}): {summary}")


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


# Stage 4 (v1.4.6): Live Idle-Screen Telemetry (CGRAM 0x06..0x08) + Synth-Mode FX Channel Lock (Part 1)
#   Task A — Live Idle-Screen Telemetry (12.5 Hz / 80 ms from 16 ms heartbeat @ 0x17134):
#     - Reads DSP Y_CPU_LOAD_LAST (Y:$053C) over HI08 via stock 0x00014BD2 (0 DSP changes).
#     - Procedural 8-level Virus-style 10x8 Battery CPU bar in CGRAM 0x06..0x07 (addr 0x30..0x3F).
#     - Pop-up Lightning Bolt (Option S1) Voice-Steal / Guard sprite in CGRAM 0x08 (slot 0 alias, addr 0x00)
#       with 5-tick (400 ms) sticky hold on H8S voice steal (0x14748) OR DSP vc_cpu_guard (> $005900).
#     - Drawn strictly on Synth Idle/Patch screen Line 1 Cols 9..11 (DDRAM 0x89..0x8B -> "X-OS     [BB][!] 000")
#       guarded by 4-way check (@0x1F293!=0, @0x190D8==0x4EC8, @0x19110==0, @0x1D2D5==0), invalidating cache
#       (@0xFFF40A = 0x00) whenever off-idle for instant repaint on return.
#     - Internal RAM (boot-zeroed 0xFFEC00..0xFFFBFF, 16-bit short abs): 0xFFF408 (div), 0xFFF409 (hold), 0xFFF40A (cache).
#   Task B — Boot-Default & Lock FX Channel to Synth (Part 1) in Synth Mode (@0x0001D288 == 0x29):
#     - In-place inside dead 0x0A414..0x0A427: forces @0x0001B2B0 = 1 in Synth Mode (lights Synth FX LED via 0x0A45E->0x0B368).
#     - Guards button table entries 0x0B406 (1/2 -> 0x0B9BC) & 0x0B40C (1+2 -> 0x0B9EE) to rts in Synth Mode while
#       preserving 100% normal Input 1/2/1+2 functionality in Audio Interface / Controller templates (!= 0x29).
STAGE4_BOOT_FX_ADDR = 0x0A414    # 20 B in-place dead init inside 0x0A3FE
STAGE4_DELAY_P2_ADDR = 0x0A61C   # 94 B (0x0A61C..0x0A679, bypassed Delay Menu P2, unlinked via 0x0A5CA & 0x0A43A)
STAGE4_CHOR_P2_ADDR = 0x0A812    # 52 B (0x0A812..0x0A845, bypassed Chorus Menu P2, unlinked via 0x0A798)
STAGE4_CHOR_P3_ADDR = 0x0A852    # 52 B (0x0A852..0x0A885, bypassed Chorus Menu P3, unlinked via 0x0A798)
STAGE4_COMP_P2_ADDR = 0x0A9A0    # 52 B (0x0A9A0..0x0A9D3, bypassed Comp Menu P2, unlinked via 0x0A952)
STAGE4_COMP_P2B_ADDR = 0x0A9E0   # 52 B (0x0A9E0..0x0AA13, bypassed Comp Menu P2b, unlinked via 0x0A952)
STAGE4_COMP3_ADDR = 0x0AA2C      # 52 B (0x0AA2C..0x0AA5F, orphaned 0-XREF Comp3)
STAGE4_COMP4_ADDR = 0x0AA88      # 36 B (0x0AA88..0x0AAAB, orphaned 0-XREF Comp4 tail)
STAGE4_NOTAVAIL_ADDR = 0x0AB70   # 10 B (0x0AB70..0x0AB79, orphaned 0-XREF NotAvail tail)
STAGE4_C5_TAIL_ADDR = 0x11BE6    #  8 B (0x11BE6..0x11BED, Stage 2 C5 spare tail -> 8 B Bolt sprite)
STAGE4_C8_ADDR = 0x14EFA         # 50 B (0x14EFA..0x14F2B, freed via 0x14EB8 -> nop; dead Delay table 0x17C06)
STAGE4_STEAL_HOOK_ADDR = 0x14748 # Stock: bsr 0x00011C62 (5C 00 D5 16)
STAGE4_TICK_HOOK_ADDR = 0x17134  # Stock: bsr 0x00014266 (5C 00 D1 2E, 16 ms = 62.5 Hz heartbeat)
STAGE4_BOLT_SPRITE = bytes([0x06, 0x0C, 0x1E, 0x06, 0x0C, 0x18, 0x10, 0x00])  # Option S1: Lightning Bolt


def build_stage4_caves() -> dict[str, tuple[int, int, bytes]]:
    """Assemble and cross-link all Stage 4 (v1.4.6) H8/300H telemetry & FX-lock caves."""
    ext = {
        "ORIG_14266":     0x00014266,
        "ORIG_11C62":     0x00011C62,
        "ORIG_B9BC":      0x0000B9BC,
        "ORIG_B9EE":      0x0000B9EE,
        "FX_CH_APPLY":    0x0000A428,
        "HI08_READ_Y":    0x00014BD2,
        "LCD_CGRAM_ADDR": 0x0000074A,
        "LCD_CGRAM_DATA": 0x00000752,
        "LCD_WRITE":      0x00000760,
        "SPRITE_BOLT":    STAGE4_C5_TAIL_ADDR,
    }

    # 1. Task B Boot/Template-Switch Synth FX Default (0x0A414..0x0A427, 20 B in-place)
    boot_fx = H8Asm(STAGE4_BOOT_FX_ADDR, 20, "S4_BootFX")
    boot_fx.emit(0x6A, 0x28, 0x00, 0x01, 0xD2, 0x88)      # mov.b @0x0001D288, r0l
    boot_fx.emit(0xA8, 0x29)                              # cmp.b #0x29, r0l (Synth Mode?)
    boot_fx.bcc8(0x46, "FX_CH_APPLY")                     # bne   0x0A428
    boot_fx.emit(0xF8, 0x01, 0x68, 0x98)                  # mov.b #0x1, r0l; mov.b r0l, @er1 (@0x1B2B0 = 1)
    while len(boot_fx.buf) < 20:
        boot_fx.emit(0x00, 0x00)                          # nop pad to 0x0A428

    # 2. NotAvail tail (0x0AB70..0x0AB79, 10 / 10 B): Voice-Steal Latch Stub (hooked at 0x14748)
    steal = H8Asm(STAGE4_NOTAVAIL_ADDR, 10, "S4_StealLatch")
    steal.mark("steal_latch")
    steal.emit(0xF8, 0x05)                                # mov.b #0x5, r0l (5 x 80ms = 400 ms sticky hold)
    steal.emit(0x6A, 0x88, 0xF4, 0x09)                    # mov.b r0l, @0xFFF409:16
    steal.jmp24("ORIG_11C62")                             # jmp   @0x00011C62 (clobbers r0 immediately)

    # 3. Comp4 tail (0x0AA88..0x0AAAB, 36 / 36 B): Task B FX Button Guards (26 B) + Shared Exit Tail (10 B)
    comp4 = H8Asm(STAGE4_COMP4_ADDR, 36, "S4_BtnGuard_Exit")
    comp4.mark("fx_btn12_guard")                          # @ 0x0AA88 (dispatched from 0x0B406)
    comp4.bcc8(0x55, "fx_chk_synth")                      # bsr   fx_chk_synth
    comp4.bcc8(0x47, "fx_btn_rts")                        # beq   fx_btn_rts (Synth Mode -> no-op)
    comp4.jmp24("ORIG_B9BC")                              # jmp   @0x0000B9BC (non-Synth -> normal 1/2)
    comp4.mark("fx_btn_both_guard")                       # @ 0x0AA90 (dispatched from 0x0B40C)
    comp4.bcc8(0x55, "fx_chk_synth")                      # bsr   fx_chk_synth
    comp4.bcc8(0x47, "fx_btn_rts")                        # beq   fx_btn_rts (Synth Mode -> no-op)
    comp4.jmp24("ORIG_B9EE")                              # jmp   @0x0000B9EE (non-Synth -> normal 1+2)
    comp4.mark("fx_chk_synth")
    comp4.emit(0x6A, 0x28, 0x00, 0x01, 0xD2, 0x88)        # mov.b @0x0001D288, r0l
    comp4.emit(0xA8, 0x29)                                # cmp.b #0x29, r0l
    comp4.mark("fx_btn_rts")
    comp4.emit(0x54, 0x70)                                # rts (preserves CCR Z flag)
    comp4.mark("pop_tail")                                # @ 0x0AAA2 (10 B: pop er1; pop er0; rts)
    comp4.emit(0x01, 0x00, 0x6D, 0x71)                    # pop.l er1
    comp4.mark("c3_exit")                                 # @ 0x0AAA6
    comp4.emit(0x01, 0x00, 0x6D, 0x70, 0x54, 0x70)        # pop.l er0; rts

    # 4. C8 (0x14EFA..0x14F2B, 48 / 50 B): Telemetry Tick Entry (hooked at 0x17134) + Idle Guard Checks 1..3
    c8 = H8Asm(STAGE4_C8_ADDR, 50, "S4_C8_Guard")
    c8.mark("telem_entry")
    c8.jsr24("ORIG_14266")                                # jsr   @0x00014266
    c8.emit(0x01, 0x00, 0x6D, 0xF0)                       # push.l er0
    c8.emit(0x6A, 0x28, 0x00, 0x01, 0xF2, 0x93)           # (1) @0x0001F293 != 0 (Synth Mode)
    c8.bcc8(0x47, "c8_not_idle")
    c8.emit(0x01, 0x00, 0x6B, 0x20, 0x00, 0x01, 0x90, 0xD8)  # (2) @0x000190D8 == 0x00004EC8 (Idle Screen)
    c8.emit(0x7A, 0x20, 0x00, 0x00, 0x4E, 0xC8)
    c8.bcc8(0x46, "c8_not_idle")
    c8.emit(0x6A, 0x28, 0x00, 0x01, 0x91, 0x10)           # (3) @0x00019110 == 0 (no redraw pending)
    c8.bcc8(0x46, "c8_not_idle")
    c8.jmp24("telem_guard2")
    c8.mark("c8_not_idle")
    c8.jmp24("telem_not_idle")

    # 5. Comp3 (0x0AA2C..0x0AA5F, 52 / 52 B): Guard Check 4 (@0x1D2D5) + 12.5 Hz Dispatch + 8 B Bolt Uploader
    comp3 = H8Asm(STAGE4_COMP3_ADDR, 52, "S4_Comp3_DivBolt")
    comp3.mark("telem_guard2")
    comp3.emit(0x6A, 0x28, 0x00, 0x01, 0xD2, 0xD5)        # (4) @0x0001D2D5 == 0 (no timed popup msg)
    comp3.bcc16(0x60, "telem_not_idle")
    comp3.emit(0x6A, 0x08, 0xF4, 0x0A)                    # cache == 0x00 (boot or returned from popup)?
    comp3.bcc8(0x47, "c3_imm")                            # beq -> immediate repaint!
    comp3.bsr16("dec_div")                                # 12.5 Hz (80 ms) divider -> Z=1 when elapsed
    comp3.bcc8(0x46, "c3_exit")                           # bne c3_exit (+0x62 in Comp4!)
    comp3.mark("c3_imm")
    comp3.emit(0xF8, 0x05, 0x6A, 0x88, 0xF4, 0x08)        # reload div = 5 (80 ms)
    comp3.bcc16(0x00, "poll_draw")
    comp3.mark("bolt_upload")                             # 20 B subroutine: streams 8 B S1 Bolt -> CGRAM 0x00
    comp3.movl_imm(1, "SPRITE_BOLT")
    comp3.emit(0xFA, 0x08)
    comp3.mark("s_lp")
    comp3.emit(0x6C, 0x1E)                                # mov.b @er1+, r6l
    comp3.jsr24("LCD_CGRAM_DATA")
    comp3.emit(0x1A, 0x0A)
    comp3.bcc8(0x46, "s_lp")
    comp3.emit(0x54, 0x70)                                # rts

    # 6. Delay_P2 (0x0A61C..0x0A679, 94 / 94 B): HI08 Y:$053C Poll + Guard >$5900 + Level (0..7) + Cache Check
    dp2 = H8Asm(STAGE4_DELAY_P2_ADDR, 94, "S4_DelayP2_Poll")
    dp2.mark("poll_draw")
    dp2.emit(0x01, 0x00, 0x6D, 0xF1, 0x6D, 0xF2)          # push.l er1; push.w r2
    dp2.emit(0x6D, 0xF4, 0x01, 0x00, 0x6D, 0xF5, 0x6D, 0xF6)  # push.w r4; push.l er5; push.w r6
    dp2.emit(0x79, 0x04, 0x85, 0x3C)                      # mov.w #0x853C, r4 (Y_CPU_LOAD_LAST)
    dp2.jsr24("HI08_READ_Y")                              # jsr @0x00014BD2 -> r4h:r4l:r0l (clobbers r0,e0,r4,er5)
    dp2.emit(0x0C, 0xC0, 0x0C, 0x44)                      # r0h = r4l; tst r4h
    dp2.bcc8(0x47, "no_hi24")
    dp2.emit(0x79, 0x00, 0xFF, 0xFF)                      # saturate r0 = 0xFFFF
    dp2.mark("no_hi24")
    dp2.emit(0x79, 0x20, 0x59, 0x00)                      # cmp.w #0x5900, r0 (BLK_GUARD_T1)
    dp2.bcc8(0x43, "no_guard")                            # bls no_guard (<= $5900)
    dp2.emit(0xF9, 0x05, 0x6A, 0x89, 0xF4, 0x09)          # steal_hold = 5 (400 ms)
    dp2.mark("no_guard")
    dp2.emit(0x0C, 0x08, 0x17, 0x50)                      # r0 = r0h (0..255)
    dp2.emit(0xF9, 0x0E, 0x51, 0x90)                      # divxu.b #14, r0 -> r0l = level
    dp2.emit(0xA8, 0x07)                                  # clamp level <= 7
    dp2.bcc8(0x43, "lvl_ok")
    dp2.emit(0xF8, 0x07)
    dp2.mark("lvl_ok")
    dp2.emit(0x0A, 0x08)                                  # cache_key = level + 1 (1..8; 0 = dirty!)
    dp2.emit(0x6A, 0x09, 0xF4, 0x0A, 0x1C, 0x89)          # r1l = old_cache; cmp r0l, r1l
    dp2.bcc16(0x70, "ddram_only")                         # beq -> CGRAM already up to date!
    dp2.emit(0x6A, 0x88, 0xF4, 0x0A)                      # store cache_key (1..8)
    dp2.emit(0x1A, 0x08)                                  # restore r0l = level (0..7)
    dp2.emit(0x0C, 0x99)                                  # was old_cache == 0 (boot / return)?
    dp2.bcc8(0x46, "go_bat")                              # bne -> Bolt already in CGRAM 0x00!
    dp2.emit(0xFE, 0x00)                                  # CGRAM slot 0 (DDRAM alias 0x08)
    dp2.jsr24("LCD_CGRAM_ADDR")
    dp2.bsr16("bolt_upload")
    dp2.mark("go_bat")
    dp2.bcc16(0x00, "bat_cgram")

    # 7. Chor_P2 (0x0A812..0x0A845, 44 / 52 B): Procedural Virus Battery Masks + Shared cg1/cg_rep Helper
    cp2 = H8Asm(STAGE4_CHOR_P2_ADDR, 52, "S4_ChorP2_Bat")
    cp2.mark("bat_cgram")
    cp2.emit(0xFA, 0x80, 0x0C, 0x88)                      # r2l = 0x80; tst level
    cp2.bcc8(0x47, "sh_dn")
    cp2.mark("sh_lp")
    cp2.emit(0x11, 0x8A, 0x1A, 0x08)                      # shar.b r2l; dec.b r0l
    cp2.bcc8(0x46, "sh_lp")
    cp2.mark("sh_dn")
    cp2.emit(0x0C, 0xA2, 0x11, 0x02, 0x11, 0x02, 0x11, 0x02)  # r2h = L_mid = r2l >> 3
    cp2.emit(0xEA, 0x07, 0x10, 0x0A, 0x10, 0x0A, 0xCA, 0x02)  # r2l = R_base = ((r2l & 7) << 2) | 2
    cp2.emit(0xFE, 0x30)                                      # CGRAM slot 6 (0x30..0x3F)
    cp2.bcc8(0x40, "bat_stream")
    cp2.mark("cg1")
    cp2.emit(0xF9, 0x01)                                      # r1l = 1
    cp2.mark("cg_rep")
    cp2.jsr24("LCD_CGRAM_DATA")
    cp2.emit(0x1A, 0x09)
    cp2.bcc8(0x46, "cg_rep")
    cp2.emit(0x54, 0x70)

    # 8. Chor_P3 (0x0A852..0x0A885, 46 / 52 B): Stream 16 B Battery CGRAM (0x06..0x07) via 2-byte bsr8 cg1/cg_rep
    cp3 = H8Asm(STAGE4_CHOR_P3_ADDR, 52, "S4_ChorP3_Stream")
    cp3.mark("bat_stream")
    cp3.jsr24("LCD_CGRAM_ADDR")
    cp3.emit(0xFE, 0x0F)                                      # Left Row 0: .####
    cp3.bcc8(0x55, "cg1")
    cp3.emit(0xF9, 0x06, 0x0C, 0x2E)                          # Left Rows 1..6: r2h x6
    cp3.bcc8(0x55, "cg_rep")
    cp3.emit(0xFE, 0x0F)                                      # Left Row 7: .####
    cp3.bcc8(0x55, "cg1")
    cp3.emit(0xFE, 0x1E)                                      # Right Row 0: ####.
    cp3.bcc8(0x55, "cg1")
    cp3.emit(0x0C, 0xAE)                                      # Right Row 1: r2l
    cp3.bcc8(0x55, "cg1")
    cp3.emit(0xF9, 0x04, 0x0C, 0xAE, 0xCE, 0x01)              # Right Rows 2..5 (nub): (r2l | 1) x4
    cp3.bcc8(0x55, "cg_rep")
    cp3.emit(0x0C, 0xAE)                                      # Right Row 6: r2l
    cp3.bcc8(0x55, "cg1")
    cp3.emit(0xFE, 0x1E)                                      # Right Row 7: ####.
    cp3.bcc8(0x55, "cg1")
    cp3.bcc16(0x00, "ddram_only")

    # 9. Comp_P2 (0x0A9A0..0x0A9D3, 50 / 52 B): Shared 12.5 Hz Divider (24 B) + Off-Idle Invalidate & Decay (26 B)
    cmp2 = H8Asm(STAGE4_COMP_P2_ADDR, 52, "S4_CompP2_Util")
    cmp2.mark("dec_div")                                      # Returns Z=1 iff 80 ms tick fired (reloads 5)
    cmp2.emit(0x6A, 0x08, 0xF4, 0x08)
    cmp2.bcc8(0x47, "dd_fire")
    cmp2.emit(0x1A, 0x08, 0x6A, 0x88, 0xF4, 0x08)
    cmp2.bcc8(0x46, "dd_ret")
    cmp2.mark("dd_fire")
    cmp2.emit(0xF8, 0x05, 0x6A, 0x88, 0xF4, 0x08)
    cmp2.emit(0x18, 0x88)                                     # sub.b r0l, r0l -> Z=1
    cmp2.mark("dd_ret")
    cmp2.emit(0x54, 0x70)
    cmp2.mark("telem_not_idle")
    cmp2.emit(0xF8, 0x00, 0x6A, 0x88, 0xF4, 0x0A)             # invalidate cache = 0x00 (instant repaint on return!)
    cmp2.bcc8(0x55, "dec_div")                                # bsr dec_div
    cmp2.bcc8(0x46, "oid_exit")
    cmp2.emit(0x6A, 0x08, 0xF4, 0x09)                         # dec steal_hold if > 0
    cmp2.bcc8(0x47, "oid_exit")
    cmp2.emit(0x1A, 0x08, 0x6A, 0x88, 0xF4, 0x09)
    cmp2.mark("oid_exit")
    cmp2.bcc16(0x00, "c3_exit")

    # 10. Comp_P2b (0x0A9E0..0x0AA13, 50 / 52 B): DDRAM 0x89..0x8B + Post-Draw Hold Decay + pop r6/er5/r4/r2 -> pop_tail
    cmp2b = H8Asm(STAGE4_COMP_P2B_ADDR, 52, "S4_CompP2b_DDRAM")
    cmp2b.mark("ddram_only")
    cmp2b.emit(0xFE, 0x89)                                    # Line 1 Col 9 (DDRAM 0x89)
    cmp2b.jsr24("LCD_WRITE")
    cmp2b.emit(0xFE, 0x06)                                    # Battery Left
    cmp2b.jsr24("LCD_WRITE")
    cmp2b.emit(0xFE, 0x07)                                    # Battery Right
    cmp2b.jsr24("LCD_WRITE")
    cmp2b.emit(0xFE, 0x20)                                    # ' ' when idle
    cmp2b.emit(0x6A, 0x08, 0xF4, 0x09)                        # steal_hold > 0?
    cmp2b.bcc8(0x47, "wr_st")
    cmp2b.emit(0x1A, 0x08, 0x6A, 0x88, 0xF4, 0x09)            # post-draw decrement (exact 5 ticks = 400 ms!)
    cmp2b.emit(0xFE, 0x08)                                    # Option S1 Lightning Bolt
    cmp2b.mark("wr_st")
    cmp2b.jsr24("LCD_WRITE")
    cmp2b.emit(0x6D, 0x76, 0x01, 0x00, 0x6D, 0x75, 0x6D, 0x74, 0x6D, 0x72)  # pop.w r6; pop.l er5; pop.w r4; pop.w r2
    cmp2b.bcc16(0x00, "pop_tail")                             # bra pop_tail (in Comp4)

    blocks = (boot_fx, steal, comp4, c8, comp3, dp2, cp2, cp3, cmp2, cmp2b)
    all_syms = dict(ext)
    for b in blocks:
        all_syms.update(b.labels)
    return {b.name: (b.base, b.limit, b.resolve(all_syms)) for b in blocks}


def apply_stage4_telemetry_and_fx_lock(rom: bytearray) -> None:
    """Apply Stage 4 (v1.4.6): Live Idle-Screen Telemetry (CGRAM 0x06..0x08) + Synth-Mode FX Lock (Part 1)."""
    # Strict stock-ROM assertions before touching a single byte
    assert bytes(rom[STAGE4_BOOT_FX_ADDR : STAGE4_BOOT_FX_ADDR + 20]) == bytes.fromhex(
        "F900 0F81 7A11 0000 0038 0100 6BA1 0001 7A54 F900"
    ), "Unexpected stock bytes at FX boot init 0x0A414..0x0A427"
    assert bytes(rom[0x0A438:0x0A43E]) == bytes.fromhex("7A00 0000 A61C"), "Unexpected stock Delay_P2 init at 0x0A438"
    assert bytes(rom[0x0A5CA:0x0A5CC]) == bytes.fromhex("A61C"), "Unexpected stock Delay_P1 next_page at 0x0A5CA"
    assert bytes(rom[0x0A798:0x0A79A]) == bytes.fromhex("A812"), "Unexpected stock Chor_P1 next_page at 0x0A798"
    assert bytes(rom[0x0A952:0x0A954]) == bytes.fromhex("A9A0"), "Unexpected stock Comp_P1 next_page at 0x0A952"
    assert bytes(rom[0x0B406:0x0B40A]) == bytes.fromhex("0000 B9BC"), "Unexpected stock FX 1/2 button entry at 0x0B406"
    assert bytes(rom[0x0B40C:0x0B410]) == bytes.fromhex("0000 B9EE"), "Unexpected stock FX 1+2 button entry at 0x0B40C"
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

    caves = build_stage4_caves()

    # Unlink permanently-bypassed FX Menu sub-pages (Delay_P2, Chor_P2+P3, Comp_P2+P2b) & C8 dead Delay table
    rom[0x0A43A:0x0A43E] = bytes(4)     # Delay init @0x17C98 = 0x00000000 (no bypassed Delay Menu P2)
    rom[0x0A5CA:0x0A5CC] = bytes(2)     # Delay_P1.next_page = 0x0000
    rom[0x0A798:0x0A79A] = bytes(2)     # Chor_P1.next_page  = 0x0000
    rom[0x0A952:0x0A954] = bytes(2)     # Comp_P1.next_page  = 0x0000
    rom[0x14EB8:0x14EBA] = bytes(2)     # nop (skip dead Delay table builder C8 @ 0x14EFA)

    # Write Option S1 Lightning Bolt sprite (8 B) in C5 spare tail (0x11BE6..0x11BED)
    rom[STAGE4_C5_TAIL_ADDR : STAGE4_C5_TAIL_ADDR + 8] = STAGE4_BOLT_SPRITE

    # Write all assembled Stage 4 H8/300H cave payloads
    for name, (base, limit, payload) in caves.items():
        rom[base : base + len(payload)] = payload

    # Patch Task B button table entries (0x0B406 -> fx_btn12_guard, 0x0B40C -> fx_btn_both_guard)
    rom[0x0B406:0x0B40A] = STAGE4_COMP4_ADDR.to_bytes(4, "big")
    rom[0x0B40C:0x0B410] = (STAGE4_COMP4_ADDR + 8).to_bytes(4, "big")

    # Patch Task A hooks: voice-steal latch (0x14748 -> jsr @0x0000AB70) & 16ms tick (0x17134 -> jmp @0x00014EFA)
    rom[STAGE4_STEAL_HOOK_ADDR : STAGE4_STEAL_HOOK_ADDR + 4] = bytes([0x5E]) + STAGE4_NOTAVAIL_ADDR.to_bytes(3, "big")
    rom[STAGE4_TICK_HOOK_ADDR : STAGE4_TICK_HOOK_ADDR + 4] = bytes([0x5A]) + STAGE4_C8_ADDR.to_bytes(3, "big")

    summary = ", ".join(f"{n}@0x{b:05X}[{len(p)}/{l}B]" for n, (b, l, p) in caves.items())
    print(f"Applied Stage 4 Live Idle Telemetry + Synth FX Lock (Bolt@0x{STAGE4_C5_TAIL_ADDR:05X}[8/8B]): {summary}")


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
    pct = 100.0 * word_count / DSP_STAGE2_MAX_WORDS
    print(
        f"Assembled {args.src} -> {out_dsp_bin} "
        f"({word_count} / {DSP_STAGE2_MAX_WORDS} words [{pct:.1f}%], {word_count * 3} bytes, {len(syms)} symbols)"
    )
    for mod, cnt in mod_words.items():
        print(f"  P-budget {mod}: {cnt} words")

    if word_count > DSP_STAGE2_MAX_WORDS:
        raise SystemExit(
            f"FAIL: Assembled DSP image ({word_count} words) exceeds stock slot limit ({DSP_STAGE2_MAX_WORDS} words)"
        )

    # 2. Inject into stock H8S ROM (leaving Stage 1 stub at 0x0DFEE and all H8S code untouched!)
    stock_rom = stock_rom_path.read_bytes()
    rom = bytearray(stock_rom)
    dsp_payload = out_dsp_bin.read_bytes()
    hi08_header = word_count.to_bytes(3, "big") + (0x000000).to_bytes(3, "big")
    blob = hi08_header + dsp_payload
    slot_len = DSP_STAGE2_END_OFFSET - DSP_STAGE2_HEADER_OFFSET
    assert len(blob) <= slot_len

    rom[DSP_STAGE2_HEADER_OFFSET : DSP_STAGE2_HEADER_OFFSET + len(blob)] = blob
    # Zero-pad remainder of DSP Stage 2 slot
    rom[DSP_STAGE2_HEADER_OFFSET + len(blob) : DSP_STAGE2_END_OFFSET] = b"\x00" * (slot_len - len(blob))
    print(
        f"Injected DSP Stage 2 at ROM 0x{DSP_STAGE2_HEADER_OFFSET:05X} "
        f"(header+payload={len(blob)} bytes, zero-padded {slot_len - len(blob)} bytes)"
    )

    # 3. Inject single-source-of-truth VERSION (ROM header + Global LCD + SysEx tag) & LCD overrides
    ver_str, major, minor, patch, version_tag = load_version(args.version_file)
    print(f"Firmware VERSION: {ver_str} (SysEx tag={version_tag.hex(' ')}, flash screen='RCVE {major}.{minor}.{patch:02d}')")
    apply_rom_version_bytes(rom, ver_str, version_tag)

    n_overrides = apply_lcd_overrides(rom, args.lcd_overrides, version_str=ver_str)
    if n_overrides:
        print(f"Applied {n_overrides} safe in-place LCD string override(s) from {args.lcd_overrides}")
    apply_spread_lcd_hook(rom)
    apply_wave_glyph_lcd_hook(rom)
    apply_distortion_menu_page2(rom)
    apply_stage4_telemetry_and_fx_lock(rom)
    if args.preview_glyphs:
        print(format_wave_glyph_preview())

    # Hard bootloader protection guardrail before writing or repacking .syx
    verify_bootloader_protection(rom, stock_rom, version_tag[1:3])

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
