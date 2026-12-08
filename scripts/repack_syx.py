#!/usr/bin/env python3
"""
Repack a flat Novation X-Station H8S/2320 binary image into a valid .syx update file.
"""

import argparse
import json
import struct
from pathlib import Path

SYSEX_PREFIX = bytes([0xF0, 0x00, 0x20, 0x29, 0x02, 0x01, 0x7F])
DEFAULT_TAG = bytes([0x00, 0x18, 0x03, 0x00, 0x00])
CHUNK_BYTES = 448
CHUNK_WORDS = CHUNK_BYTES // 2
ENCODED_CHUNK_LEN = 512


def encode_le7(value: int, num_bytes: int) -> bytes:
    if value < 0 or value >= (1 << (7 * num_bytes)):
        raise ValueError(f"Value 0x{value:X} out of range for {num_bytes}-byte LE7")
    return bytes((value >> (7 * i)) & 0x7F for i in range(num_bytes))


def pack_be16_to_7bit(chunk: bytes) -> bytes:
    """Encode 448 big-endian bytes (224 BE16 words) into 512 7-bit LSB-first stream bytes."""
    if len(chunk) != CHUNK_BYTES:
        raise ValueError(f"Expected {CHUNK_BYTES} bytes, got {len(chunk)}")
    raw_le = bytearray(CHUNK_BYTES)
    raw_le[0::2] = chunk[1::2]
    raw_le[1::2] = chunk[0::2]

    bits = 0
    nbits = 0
    out = bytearray()
    for b in raw_le:
        bits |= b << nbits
        nbits += 8
        while nbits >= 7:
            out.append(bits & 0x7F)
            bits >>= 7
            nbits -= 7
    assert nbits == 0 and len(out) == ENCODED_CHUNK_LEN
    return bytes(out)


def repack_syx(in_bin: Path, out_syx: Path, tag: bytes = DEFAULT_TAG) -> bytes:
    rom = in_bin.read_bytes()
    if len(rom) % CHUNK_BYTES != 0:
        raise ValueError(f"ROM length {len(rom)} is not a multiple of {CHUNK_BYTES}")
    if len(tag) != 5:
        raise ValueError(f"Tag must be 5 bytes, got {len(tag)}")

    num_packets = len(rom) // CHUNK_BYTES
    out = bytearray()

    # Start packet (31 bytes)
    out.extend(SYSEX_PREFIX)
    out.append(0x7F)
    out.extend(tag)
    out.extend(encode_le7(num_packets, 2))
    out.extend(encode_le7(len(rom), 3))
    out.extend(b"\x00" * 12)
    out.append(0xF7)

    # Data packets (540 bytes each)
    grand_sum = 0
    for idx in range(num_packets):
        chunk = rom[idx * CHUNK_BYTES : (idx + 1) * CHUNK_BYTES]
        pkt_sum = sum(struct.unpack(f">{CHUNK_WORDS}H", chunk))
        grand_sum += pkt_sum

        out.extend(SYSEX_PREFIX)
        out.append(0x7E)
        out.extend(tag)
        out.extend(encode_le7(idx, 2))
        out.extend(b"\x20\x00")
        out.extend(pack_be16_to_7bit(chunk))
        out.extend(encode_le7(pkt_sum, 4))
        out.extend(b"\x00" * 6)
        out.append(0xF7)

    # End packet (29 bytes)
    out.extend(SYSEX_PREFIX)
    out.append(0x7D)
    out.extend(tag)
    out.extend(encode_le7(grand_sum, 5))
    out.extend(b"\x00" * 10)
    out.append(0xF7)

    out_syx.parent.mkdir(parents=True, exist_ok=True)
    out_syx.write_bytes(out)
    print(f"Repacked {in_bin} -> {out_syx} ({len(out)} bytes, {num_packets} packets, grand checksum 0x{grand_sum:09X})")
    return bytes(out)


def main() -> None:
    parser = argparse.ArgumentParser(description="Repack flat X-Station ROM binary into .syx")
    parser.add_argument("input_bin", nargs="?", default=Path("build/stock_rom.bin"), type=Path)
    parser.add_argument("-o", "--output", default=Path("build/roundtrip.syx"), type=Path)
    parser.add_argument("--meta", default=None, type=Path, help="Optional metadata JSON to read tag from")
    parser.add_argument("--verify-against", default=None, type=Path, help="Verify byte-identical match against reference .syx")
    args = parser.parse_args()

    tag = DEFAULT_TAG
    if args.meta and args.meta.exists():
        meta = json.loads(args.meta.read_text(encoding="utf-8"))
        tag = bytes.fromhex(meta["tag_hex"])

    repacked = repack_syx(args.input_bin, args.output, tag=tag)

    if args.verify_against is not None:
        ref = args.verify_against.read_bytes()
        if repacked == ref:
            print(f"PASS: Byte-for-byte identical to {args.verify_against} ({len(ref)} bytes)")
        else:
            diffs = [i for i, (a, b) in enumerate(zip(repacked, ref)) if a != b]
            raise SystemExit(
                f"FAIL: Mismatch vs {args.verify_against} (len {len(repacked)} vs {len(ref)}, "
                f"{len(diffs)} differing bytes, first at {diffs[0] if diffs else 'EOF'})"
            )


if __name__ == "__main__":
    main()
