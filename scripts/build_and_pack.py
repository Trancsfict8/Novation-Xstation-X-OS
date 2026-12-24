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


# Display-only H8S/2320 UI hook (v1.4.1 -> v1.4.3): Dynamic 10x8 CGRAM wave-shape glyph for ALL 17 Osc Waveforms (0..16)
# Uses lossless 5-bit CGRAM packing (10 bytes per 10x8 frame; 85 frames = 850 bytes total) across 4 verified
# permanently-bypassed ROM caves (0 external callers; Reverb active params, Dist, EQ, Pan Mod, and 0x00000..0x03FFF
# bootloader 100% untouched):
#   - Cave 1 (0x13D8A..0x13F2B, Bypassed Chorus/Phaser, 414 B usable): Waves 0..7  (40 frames x 10 B = 400 B, 14 B spare)
#   - Cave 3 (0x13AE2..0x13C1B, Bypassed Compressor,    310 B usable): Waves 8..13 (30 frames x 10 B = 300 B, 10 B spare)
#   - Cave 5 (0x11B4C..0x11BED, Bypassed 9-Blk WT Boot, 158 B usable): Waves 14..16(15 frames x 10 B = 150 B,  8 B spare)
#   - Cave 2 (0x1405C..0x141AF, Bypassed RevOut+Delay,  336 B usable): H8/300H Trampoline + 5-bit Unpacker
WAVE_GLYPH_HOOK_ADDR = 0x04B8E
WAVE_GLYPH_CAVE1_SKIP = 0x13D8A
WAVE_GLYPH_CAVE1_END = 0x13F2C
WAVE_GLYPH_BANK0_ADDR = 0x13D8E   # Waves 0..7  (400 B: 0x13D8E..0x13F1D)
WAVE_GLYPH_CAVE3_SKIP = 0x13AE2
WAVE_GLYPH_CAVE3_END = 0x13C1C
WAVE_GLYPH_BANK1_ADDR = 0x13AE6   # Waves 8..13 (300 B: 0x13AE6..0x13C11)
WAVE_GLYPH_CAVE5_SKIP = 0x11B4C
WAVE_GLYPH_CAVE5_END = 0x11BEE
WAVE_GLYPH_BANK2_ADDR = 0x11B50   # Waves 14..16 (150 B: 0x11B50..0x11BE5)
WAVE_GLYPH_CAVE2_SKIP = 0x1405C
WAVE_GLYPH_CAVE2_END = 0x141B0
WAVE_GLYPH_CODE_ADDR = 0x14060    # H8/300H trampoline (max 336 B: 0x14060..0x141AF)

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


def encode_wave_glyph_table() -> bytes:
    """Lossless 5-bit pack all 85 10x8 frames into 850 bytes (10 B/frame: 5 B left + 5 B right)."""
    assert len(WAVE_GLYPH_FRAMES) == 85
    out = bytearray()
    for wave_name, stage_name, rows in WAVE_GLYPH_FRAMES:
        assert len(rows) == 8, f"{wave_name} {stage_name}: expected 8 rows"
        left40 = 0
        right40 = 0
        for r_idx, row in enumerate(rows):
            assert len(row) == 10 and set(row) <= {"#", "."}, f"{wave_name} {stage_name}: invalid row {row!r}"
            lb = 0
            rb = 0
            for c in range(5):
                lb = (lb << 1) | (1 if row[c] == "#" else 0)
                rb = (rb << 1) | (1 if row[c + 5] == "#" else 0)
            left40 |= lb << (5 * r_idx)
            right40 |= rb << (5 * r_idx)
        out.extend(left40.to_bytes(5, "big"))
        out.extend(right40.to_bytes(5, "big"))
    assert len(out) == 850
    return bytes(out)


def format_wave_glyph_preview() -> str:
    """Render an ASCII preview grid of all 85 10x8 CGRAM wave glyphs (Waves 0..16)."""
    lines: list[str] = []
    for w_idx in range(17):
        chunk = WAVE_GLYPH_FRAMES[w_idx * 5 : (w_idx + 1) * 5]
        lines.append(f"=== {chunk[0][0]} ===")
        lines.append("  ".join(f"{stage[:13]:<13}" for _, stage, _ in chunk))
        for r in range(8):
            lines.append("  ".join(f"{rows[r][:5]}|{rows[r][5:]}  " for _, _, rows in chunk))
        lines.append("")
    return "\n".join(lines)


def build_wave_glyph_trampoline(
    base_addr: int, bank0_addr: int, bank1_addr: int, bank2_addr: int
) -> bytes:
    """Assemble the H8/300H 17-wave 5-bit-unpacked LCD display trampoline at base_addr."""
    buf = bytearray()
    labels: dict[str, int] = {}
    fixups: list[tuple[int, str, int]] = []  # (offset, label, width: 1=d:8, 2=d:16)

    def emit(*bs: int) -> None:
        buf.extend(bs)

    def mark(name: str) -> None:
        labels[name] = len(buf)

    def bcc16(cond_hi: int, target: str) -> None:
        emit(0x58, cond_hi)
        fixups.append((len(buf), target, 2))
        emit(0x00, 0x00)

    def bcc8(op: int, target: str) -> None:
        emit(op)
        fixups.append((len(buf), target, 1))
        emit(0x00)

    # Fast pass-through guard: Synth Mode (@0x0001D288 == 0x29)
    emit(0x01, 0x00, 0x6D, 0xF0)                          # push.l er0
    emit(0x6A, 0x28, 0x00, 0x01, 0xD2, 0x88)              # mov.b  @0x0001D288, r0l
    emit(0xA8, 0x29)                                      # cmp.b  #0x29, r0l
    bcc16(0x60, "pass0")                                  # bne    pass0

    # Defensive RAM buffer guard (er6 == 0x0001904D from 0x06CD2) & MIDI CC control check
    emit(0x01, 0x00, 0x6D, 0xF1)                          # push.l er1
    emit(0x7A, 0x26, 0x00, 0x01, 0x90, 0x4D)              # cmp.l  #0x0001904D, er6
    bcc16(0x60, "pass1")                                  # bne    pass1
    emit(0x01, 0x00, 0x6B, 0x21, 0x00, 0x01, 0xD2, 0x8C)  # mov.l  @0x0001D28C, er1
    emit(0x6E, 0x18, 0x00, 0x10)                          # mov.b  @(0x10, er1), r0l
    emit(0xA8, 0x01)                                      # cmp.b  #0x01, r0l (MIDI CC)
    bcc16(0x60, "pass1")                                  # bne    pass1

    # Exact Osc 1/2/3 Character (PW) filter: CC in {45=0x2D, 53=0x35, 61=0x3D} -> osc_idx in {0,1,2}
    emit(0x6E, 0x18, 0x00, 0x17)                          # mov.b  @(0x17, er1), r0l
    emit(0x88, 0xD3)                                      # add.b  #0xD3, r0l  (CC - 0x2D)
    emit(0x0C, 0x80)                                      # mov.b  r0l, r0h
    emit(0xE0, 0x07)                                      # and.b  #0x07, r0h
    bcc16(0x60, "pass1")                                  # bne    pass1
    emit(0x11, 0x08)                                      # shlr.b r0l
    emit(0x11, 0x08)                                      # shlr.b r0l
    emit(0x11, 0x08)                                      # shlr.b r0l
    emit(0xA8, 0x02)                                      # cmp.b  #0x02, r0l
    bcc16(0x20, "pass1")                                  # bhi    pass1

    # Load active oscillator waveform from Synth Patch RAM 0x000185F6[osc_idx] (0..16)
    emit(0x17, 0x50)                                      # extu.w r0
    emit(0x17, 0x70)                                      # extu.l er0
    emit(0x78, 0x00, 0x6A, 0x20, 0x00, 0x01, 0x85, 0xF6)  # mov.b  @(0x000185F6, er0), r0h
    emit(0xA0, 0x10)                                      # cmp.b  #0x10, r0h  (0..16 valid)
    bcc16(0x20, "pass1")                                  # bhi    pass1

    # Map raw Character value @(0x19, er1) (0..127) -> 5 stages: (val + 16) >> 5 in 0..4
    emit(0x6E, 0x18, 0x00, 0x19)                          # mov.b  @(0x19, er1), r0l
    emit(0xE8, 0x7F)                                      # and.b  #0x7F, r0l
    emit(0x88, 0x10)                                      # add.b  #0x10, r0l
    emit(0x11, 0x08)                                      # shlr.b r0l
    emit(0x11, 0x08)                                      # shlr.b r0l
    emit(0x11, 0x08)                                      # shlr.b r0l
    emit(0x11, 0x08)                                      # shlr.b r0l
    emit(0x11, 0x08)                                      # shlr.b r0l

    # 3-bank ROM cave lookup: Bank0 (W0..7), Bank1 (W8..13), Bank2 (W14..16) -> er1 = base, r0h = local_wave
    emit(0xA0, 0x08)                                      # cmp.b  #0x08, r0h
    bcc8(0x44, "chk_b1")                                  # bcc    chk_b1 (wave >= 8)
    emit(0x7A, 0x01, *bank0_addr.to_bytes(4, "big"))      # mov.l  #bank0_addr, er1
    bcc8(0x40, "calc_ptr")                                # bra    calc_ptr
    mark("chk_b1")
    emit(0xA0, 0x0E)                                      # cmp.b  #0x0E, r0h
    bcc8(0x44, "use_b2")                                  # bcc    use_b2 (wave >= 14)
    emit(0x80, 0xF8)                                      # add.b  #0xF8, r0h (wave - 8)
    emit(0x7A, 0x01, *bank1_addr.to_bytes(4, "big"))      # mov.l  #bank1_addr, er1
    bcc8(0x40, "calc_ptr")                                # bra    calc_ptr
    mark("use_b2")
    emit(0x80, 0xF2)                                      # add.b  #0xF2, r0h (wave - 14)
    emit(0x7A, 0x01, *bank2_addr.to_bytes(4, "big"))      # mov.l  #bank2_addr, er1

    # Save work regs & compute er0 = bank_base + (local_wave * 5 + stage) * 10
    mark("calc_ptr")
    emit(0x01, 0x00, 0x6D, 0xF2)                          # push.l er2
    emit(0x01, 0x00, 0x6D, 0xF3)                          # push.l er3
    emit(0x01, 0x00, 0x6D, 0xF6)                          # push.l er6
    emit(0x0C, 0x0A)                                      # mov.b  r0h, r2l
    emit(0xF2, 0x05)                                      # mov.b  #0x05, r2h
    emit(0x50, 0x22)                                      # mulxu.b r2h, r2    (local_wave * 5)
    emit(0x08, 0x8A)                                      # add.b  r0l, r2l    (+ stage)
    emit(0xF2, 0x0A)                                      # mov.b  #0x0A, r2h
    emit(0x50, 0x22)                                      # mulxu.b r2h, r2    (* 10 bytes/frame)
    emit(0x17, 0x72)                                      # extu.l er2
    emit(0x0F, 0x90)                                      # mov.l  er1, er0
    emit(0x0A, 0xA0)                                      # add.l  er2, er0

    # Unpack 2 x 5-byte (40-bit) glyphs -> 16 rows in HD44780 CGRAM slots 0x02 & 0x03 (offset 0x10..0x1F)
    emit(0xFE, 0x10)                                      # mov.b  #0x10, r6l  (CGRAM slot 0x02)
    emit(0x5E, 0x00, 0x07, 0x4A)                          # jsr    @0x0000074A (lcd_set_cgram_addr)
    emit(0xF1, 0x02)                                      # mov.b  #0x02, r1h  (2 chars: 0x02, 0x03)
    mark("char_loop")
    # Byte-wise alignment-safe load of 40-bit big-endian glyph into (r3l : er2)
    emit(0x6C, 0x0B)                                      # mov.b  @er0+, r3l  (bits 39..32)
    emit(0x6C, 0x02)                                      # mov.b  @er0+, r2h  (bits 31..24)
    emit(0x6C, 0x0A)                                      # mov.b  @er0+, r2l  (bits 23..16)
    emit(0x0D, 0x2A)                                      # mov.w  r2, e2      (e2 = bits 31..16)
    emit(0x6C, 0x02)                                      # mov.b  @er0+, r2h  (bits 15..8)
    emit(0x6C, 0x0A)                                      # mov.b  @er0+, r2l  (bits 7..0)
    emit(0xF9, 0x08)                                      # mov.b  #0x08, r1l  (8 rows)
    mark("row_loop")
    emit(0x0C, 0xAE)                                      # mov.b  r2l, r6l
    emit(0xEE, 0x1F)                                      # and.b  #0x1F, r6l
    emit(0x5E, 0x00, 0x07, 0x52)                          # jsr    @0x00000752 (lcd_write_cgram_data)
    emit(0xF3, 0x05)                                      # mov.b  #0x05, r3h  (shift right 5 bits)
    mark("sh_loop")
    emit(0x11, 0x0B)                                      # shlr.b r3l
    emit(0x13, 0x32)                                      # rotxr.l er2
    emit(0x1A, 0x03)                                      # dec.b  r3h
    bcc8(0x46, "sh_loop")                                 # bne    sh_loop
    emit(0x1A, 0x09)                                      # dec.b  r1l
    bcc8(0x46, "row_loop")                                # bne    row_loop
    emit(0x1A, 0x01)                                      # dec.b  r1h
    bcc8(0x46, "char_loop")                               # bne    char_loop
    emit(0x5E, 0x00, 0x6E, 0x60)                          # jsr    @0x00006E60 (restore DDRAM Line 2 Col 0)
    emit(0x01, 0x00, 0x6D, 0x76)                          # pop.l  er6
    emit(0x01, 0x00, 0x6D, 0x73)                          # pop.l  er3
    emit(0x01, 0x00, 0x6D, 0x72)                          # pop.l  er2

    # Append "  \x02\x03\x00" to 0x0001904D[3..7] (immediately after 3-char right-justified number)
    emit(0xF8, 0x20)                                      # mov.b  #0x20, r0l
    emit(0x6E, 0xE8, 0x00, 0x03)                          # mov.b  r0l, @(0x03, er6)
    emit(0x6E, 0xE8, 0x00, 0x04)                          # mov.b  r0l, @(0x04, er6)
    emit(0xF8, 0x02)                                      # mov.b  #0x02, r0l
    emit(0x6E, 0xE8, 0x00, 0x05)                          # mov.b  r0l, @(0x05, er6)
    emit(0xF8, 0x03)                                      # mov.b  #0x03, r0l
    emit(0x6E, 0xE8, 0x00, 0x06)                          # mov.b  r0l, @(0x06, er6)
    emit(0xF8, 0x00)                                      # mov.b  #0x00, r0l
    emit(0x6E, 0xE8, 0x00, 0x07)                          # mov.b  r0l, @(0x07, er6)

    mark("pass1")
    emit(0x01, 0x00, 0x6D, 0x71)                          # pop.l  er1
    mark("pass0")
    emit(0x01, 0x00, 0x6D, 0x70)                          # pop.l  er0
    emit(0x5A, 0x00, 0x7B, 0x6C)                          # jmp    @0x00007B6C

    # Resolve branch displacements
    for off, name, width in fixups:
        disp = labels[name] - (off + width)
        if width == 1:
            assert -128 <= disp <= 127 and (disp & 1) == 0, f"d:8 overflow for {name}: {disp}"
            buf[off] = disp & 0xFF
        else:
            assert -32768 <= disp <= 32767 and (disp & 1) == 0, f"d:16 overflow for {name}: {disp}"
            buf[off : off + 2] = disp.to_bytes(2, "big", signed=True)

    assert base_addr >= BOOTLOADER_SECTOR_END
    return bytes(buf)


def apply_wave_glyph_lcd_hook(rom: bytearray) -> None:
    """Apply display-only H8S 10x8 CGRAM wave-shape glyph hook for ALL 17 Osc Waveforms (0..16)."""
    # Strict stock-ROM assertions before touching a single byte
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
    assert bytes(rom[WAVE_GLYPH_CAVE2_SKIP : WAVE_GLYPH_CAVE2_SKIP + 8]) == bytes(
        [0x1A, 0x91, 0x6A, 0x21, 0x00, 0x01, 0x7A, 0xB4]
    ), "Unexpected stock bytes at bypassed ReverbOut+Delay cave 0x1405C"

    table = encode_wave_glyph_table()
    bank0 = table[0:400]      # Waves 0..7   (40 frames x 10 B)
    bank1 = table[400:700]    # Waves 8..13  (30 frames x 10 B)
    bank2 = table[700:850]    # Waves 14..16 (15 frames x 10 B)
    trampoline = build_wave_glyph_trampoline(
        WAVE_GLYPH_CODE_ADDR, WAVE_GLYPH_BANK0_ADDR, WAVE_GLYPH_BANK1_ADDR, WAVE_GLYPH_BANK2_ADDR
    )

    assert WAVE_GLYPH_BANK0_ADDR + len(bank0) <= WAVE_GLYPH_CAVE1_END, "Bank 0 overflows Cave 1 (Chorus)"
    assert WAVE_GLYPH_BANK1_ADDR + len(bank1) <= WAVE_GLYPH_CAVE3_END, "Bank 1 overflows Cave 3 (Compressor)"
    assert WAVE_GLYPH_BANK2_ADDR + len(bank2) <= WAVE_GLYPH_CAVE5_END, "Bank 2 overflows Cave 5 (WT boot)"
    assert WAVE_GLYPH_CODE_ADDR + len(trampoline) <= WAVE_GLYPH_CAVE2_END, "Trampoline overflows Cave 2 (RevOut+Delay)"

    # Cave 1 (0x13D8A): bra 0x00013F2C + Bank 0 (Waves 0..7, 400 B)
    c1_disp = WAVE_GLYPH_CAVE1_END - (WAVE_GLYPH_CAVE1_SKIP + 4)
    rom[WAVE_GLYPH_CAVE1_SKIP : WAVE_GLYPH_CAVE1_SKIP + 4] = bytes([0x58, 0x00]) + c1_disp.to_bytes(2, "big")
    rom[WAVE_GLYPH_BANK0_ADDR : WAVE_GLYPH_BANK0_ADDR + len(bank0)] = bank0

    # Cave 3 (0x13AE2): bra 0x00013C1C + Bank 1 (Waves 8..13, 300 B)
    c3_disp = WAVE_GLYPH_CAVE3_END - (WAVE_GLYPH_CAVE3_SKIP + 4)
    rom[WAVE_GLYPH_CAVE3_SKIP : WAVE_GLYPH_CAVE3_SKIP + 4] = bytes([0x58, 0x00]) + c3_disp.to_bytes(2, "big")
    rom[WAVE_GLYPH_BANK1_ADDR : WAVE_GLYPH_BANK1_ADDR + len(bank1)] = bank1

    # Cave 5 (0x11B4C): bra 0x00011BEE + Bank 2 (Waves 14..16, 150 B)
    c5_disp = WAVE_GLYPH_CAVE5_END - (WAVE_GLYPH_CAVE5_SKIP + 4)
    rom[WAVE_GLYPH_CAVE5_SKIP : WAVE_GLYPH_CAVE5_SKIP + 4] = bytes([0x58, 0x00]) + c5_disp.to_bytes(2, "big")
    rom[WAVE_GLYPH_BANK2_ADDR : WAVE_GLYPH_BANK2_ADDR + len(bank2)] = bank2

    # Cave 2 (0x1405C): bra 0x000141B0 + H8/300H trampoline
    c2_disp = WAVE_GLYPH_CAVE2_END - (WAVE_GLYPH_CAVE2_SKIP + 4)
    rom[WAVE_GLYPH_CAVE2_SKIP : WAVE_GLYPH_CAVE2_SKIP + 4] = bytes([0x58, 0x00]) + c2_disp.to_bytes(2, "big")
    rom[WAVE_GLYPH_CODE_ADDR : WAVE_GLYPH_CODE_ADDR + len(trampoline)] = trampoline

    # Hook site (0x04B8E): jsr @0x00014060 (tail-calls 0x00007B6C)
    rom[WAVE_GLYPH_HOOK_ADDR : WAVE_GLYPH_HOOK_ADDR + 4] = bytes([0x5E]) + WAVE_GLYPH_CODE_ADDR.to_bytes(3, "big")

    print(
        f"Applied display-only H8S 17-wave 10x8 CGRAM wave-glyph hook "
        f"(0x{WAVE_GLYPH_HOOK_ADDR:05X} -> code 0x{WAVE_GLYPH_CODE_ADDR:05X} [{len(trampoline)}/336 B], "
        f"packed 5b banks: W0..7@0x{WAVE_GLYPH_BANK0_ADDR:05X} [400/414 B], "
        f"W8..13@0x{WAVE_GLYPH_BANK1_ADDR:05X} [300/310 B], "
        f"W14..16@0x{WAVE_GLYPH_BANK2_ADDR:05X} [150/158 B])"
    )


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
