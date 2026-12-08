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
DEFAULT_GHIDRA = Path(r"E:\User\Documents\ghidra_12.1.4_PUBLIC\support\analyzeHeadless.bat")


def apply_lcd_overrides(rom: bytearray, overrides_path: Path) -> int:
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
    parser.add_argument("-o", "--output", type=Path, default=Path("dist/xstation_helloworld.syx"))
    parser.add_argument("--verify-ghidra", action="store_true", help="Run Ghidra Headless round-trip disassembly check")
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
    rom = bytearray(stock_rom_path.read_bytes())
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

    # 3. Apply optional safe in-place LCD string overrides
    n_overrides = apply_lcd_overrides(rom, args.lcd_overrides)
    if n_overrides:
        print(f"Applied {n_overrides} safe in-place LCD string override(s) from {args.lcd_overrides}")

    patched_rom_path = build_dir / "xstation_helloworld_rom.bin"
    patched_rom_path.write_bytes(rom)

    # 4. Repack into valid .syx with freshly computed packet & grand checksums
    meta = json.loads(stock_meta_path.read_text(encoding="utf-8"))
    tag = bytes.fromhex(meta["tag_hex"])
    repack_syx.repack_syx(patched_rom_path, args.output, tag=tag)

    # 5. Sanity-verify the generated .syx unpacks cleanly with valid checksums!
    verify_bin = build_dir / "verify_roundtrip_rom.bin"
    unpacked = unpack_syx.unpack_syx(args.output, verify_bin, meta_path=None, extract_dsp=False)
    assert unpacked == bytes(rom), "Round-trip verification of generated .syx failed!"
    print(f"PASS: {args.output} verified via unpack_syx.py checksum & vector check!")

    # 6. Optional Ghidra round-trip disassembly check
    if args.verify_ghidra:
        verify_with_ghidra(out_dsp_le24, build_dir / "ghidra_out" / "helloworld_verified.asm", DEFAULT_GHIDRA)


if __name__ == "__main__":
    main()
