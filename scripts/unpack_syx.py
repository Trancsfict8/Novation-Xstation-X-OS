#!/usr/bin/env python3
"""
Unpack Novation X-Station OS .syx firmware into a flat H8S/2320 binary image.

Format verified against stock XS3003 OS.syx:
  - Start packet (type 0x7F, 31 bytes): packet count (14-bit LE7) + total byte size (21-bit LE7)
  - Data packets (type 0x7E, 540 bytes each):
      [0:13]    Header: F0 00 20 29 02 01 7F 7E 00 18 03 00 00
      [13:15]   Packet index (14-bit LE7)
      [15:17]   Block count = 0x20 0x00 (32 blocks * 14 bytes = 448 bytes = 224 BE16 words)
      [17:529]  512 7-bit bytes packing 224 16-bit words (each BE16 word packed LSB-first)
      [529:533] 28-bit LE7 packet checksum = sum of 224 unsigned BE16 words
      [533:539] 6 zero padding bytes
      [539]     F7
  - End packet (type 0x7D, 29 bytes):
      [0:13]    Header: F0 00 20 29 02 01 7F 7D 00 18 03 00 00
      [13:18]   35-bit LE7 grand checksum = sum of all unsigned BE16 words in image
      [18:28]   10 zero padding bytes
      [28]      F7
"""

import argparse
import json
import struct
from pathlib import Path

SYSEX_PREFIX = bytes([0xF0, 0x00, 0x20, 0x29, 0x02, 0x01, 0x7F])
CHUNK_BYTES = 448
CHUNK_WORDS = CHUNK_BYTES // 2
ENCODED_CHUNK_LEN = 512

# Verified embedded DSP56367 HI08 boot blobs in XS3003 OS.syx (referenced by H8S loader at 0x1498A / 0x149AC)
DSP_STAGE1_HEADER_OFFSET = 0x0DFEE  # 6-byte HI08 header (count=8, start=0x000000) + 8*3 = 24 bytes
DSP_STAGE2_HEADER_OFFSET = 0x0E00C  # 6-byte HI08 header (count=0x0E4C=3660, start=0x000000) + 3660*3 = 10980 bytes


def swap_be24_to_le24(data: bytes) -> bytes:
    """Convert packed 24-bit big-endian words to 24-bit little-endian words (for Ghidra DSP56300:LE:24)."""
    if len(data) % 3 != 0:
        raise ValueError(f"DSP word stream length {len(data)} is not a multiple of 3")
    out = bytearray(len(data))
    out[0::3] = data[2::3]
    out[1::3] = data[1::3]
    out[2::3] = data[0::3]
    return bytes(out)


def extract_hi08_blob(rom: bytes, header_offset: int) -> tuple[int, int, bytes]:
    """Parse a 6-byte HI08 boot header (24-bit BE word count + 24-bit BE start addr) and return payload."""
    word_count = int.from_bytes(rom[header_offset : header_offset + 3], "big")
    start_addr = int.from_bytes(rom[header_offset + 3 : header_offset + 6], "big")
    payload_start = header_offset + 6
    payload_end = payload_start + word_count * 3
    if payload_end > len(rom):
        raise ValueError(
            f"HI08 blob at 0x{header_offset:X} overflows ROM (count={word_count}, end=0x{payload_end:X})"
        )
    return word_count, start_addr, rom[payload_start:payload_end]


def decode_le7(buf: bytes) -> int:
    val = 0
    for idx, b in enumerate(buf):
        if b & 0x80:
            raise ValueError(f"Non-7-bit byte 0x{b:02X} in LE7 field")
        val |= b << (7 * idx)
    return val


def unpack_7bit_to_be16(buf: bytes) -> bytes:
    """Decode 512 7-bit bytes (LSB-first bitstream of 16-bit words) into 448 big-endian bytes."""
    if len(buf) != ENCODED_CHUNK_LEN:
        raise ValueError(f"Expected {ENCODED_CHUNK_LEN} encoded bytes, got {len(buf)}")
    bits = 0
    nbits = 0
    raw_le = bytearray()
    for b in buf:
        if b & 0x80:
            raise ValueError(f"Invalid 7-bit data byte: 0x{b:02X}")
        bits |= b << nbits
        nbits += 7
        while nbits >= 8:
            raw_le.append(bits & 0xFF)
            bits >>= 8
            nbits -= 8
    assert nbits == 0 and len(raw_le) == CHUNK_BYTES
    # Swap each 16-bit pair from little-endian stream order to H8S big-endian ROM order
    out = bytearray(CHUNK_BYTES)
    out[0::2] = raw_le[1::2]
    out[1::2] = raw_le[0::2]
    return bytes(out)


def split_sysex_messages(data: bytes) -> list[bytes]:
    msgs = []
    i = 0
    n = len(data)
    while i < n:
        if data[i] != 0xF0:
            raise ValueError(f"Expected 0xF0 at byte offset {i}, got 0x{data[i]:02X}")
        end = data.find(b"\xF7", i)
        if end == -1:
            raise ValueError(f"Unterminated SysEx message starting at offset {i}")
        msgs.append(data[i : end + 1])
        i = end + 1
    return msgs


def unpack_syx(
    syx_path: Path,
    out_bin: Path,
    meta_path: Path | None = None,
    extract_dsp: bool = True,
) -> bytes:
    raw = syx_path.read_bytes()
    msgs = split_sysex_messages(raw)
    if len(msgs) < 3:
        raise ValueError(f"Expected at least 3 SysEx messages, got {len(msgs)}")

    start_msg = msgs[0]
    data_msgs = msgs[1:-1]
    end_msg = msgs[-1]

    if not start_msg.startswith(SYSEX_PREFIX + b"\x7F"):
        raise ValueError("Invalid start packet header")
    if not end_msg.startswith(SYSEX_PREFIX + b"\x7D"):
        raise ValueError("Invalid end packet header")

    tag = start_msg[8:13]
    expected_packets = decode_le7(start_msg[13:15])
    expected_bytes = decode_le7(start_msg[15:18])

    if len(data_msgs) != expected_packets:
        raise ValueError(f"Packet count mismatch: header says {expected_packets}, file has {len(data_msgs)}")

    rom = bytearray()
    grand_sum = 0

    for idx, msg in enumerate(data_msgs):
        if len(msg) != 540:
            raise ValueError(f"Packet {idx}: unexpected length {len(msg)} (expected 540)")
        if not msg.startswith(SYSEX_PREFIX + b"\x7E" + tag):
            raise ValueError(f"Packet {idx}: header/tag mismatch")
        pkt_idx = decode_le7(msg[13:15])
        if pkt_idx != idx:
            raise ValueError(f"Packet {idx}: index field is {pkt_idx}")
        if msg[15:17] != b"\x20\x00":
            raise ValueError(f"Packet {idx}: unexpected block count {msg[15:17].hex()}")
        if msg[533:539] != b"\x00" * 6:
            raise ValueError(f"Packet {idx}: non-zero trailing padding {msg[533:539].hex()}")

        chunk = unpack_7bit_to_be16(msg[17:529])
        pkt_sum = sum(struct.unpack(f">{CHUNK_WORDS}H", chunk))
        stored_cs = decode_le7(msg[529:533])
        if pkt_sum != stored_cs:
            raise ValueError(f"Packet {idx}: checksum mismatch (computed 0x{pkt_sum:X}, stored 0x{stored_cs:X})")

        rom.extend(chunk)
        grand_sum += pkt_sum

    if len(rom) != expected_bytes:
        raise ValueError(f"Decoded byte length {len(rom)} != header length {expected_bytes}")

    if end_msg[8:13] != tag:
        raise ValueError("End packet tag mismatch")
    stored_grand = decode_le7(end_msg[13:18])
    if grand_sum != stored_grand:
        raise ValueError(f"Grand checksum mismatch (computed 0x{grand_sum:X}, stored 0x{stored_grand:X})")

    # Validate H8S/2320 exception vector table at 0x000000
    reset_vec, vec1 = struct.unpack(">II", rom[0:8])
    if (reset_vec & 1) or reset_vec == 0 or reset_vec >= len(rom):
        raise ValueError(f"Unexpected H8S reset vector 0x{reset_vec:08X}")

    out_bin.parent.mkdir(parents=True, exist_ok=True)
    out_bin.write_bytes(rom)

    # Extract embedded DSP56367 Stage 1 (8-word HI08 bootstrap) and Stage 2 (main DSP firmware)
    s1_count, s1_addr, s1_payload = extract_hi08_blob(rom, DSP_STAGE1_HEADER_OFFSET)
    s2_count, s2_addr, s2_payload = extract_hi08_blob(rom, DSP_STAGE2_HEADER_OFFSET)
    if s1_count != 8 or s1_addr != 0:
        raise ValueError(f"Unexpected Stage 1 DSP header: count={s1_count}, addr=0x{s1_addr:06X}")
    if DSP_STAGE1_HEADER_OFFSET + 6 + len(s1_payload) != DSP_STAGE2_HEADER_OFFSET:
        raise ValueError("Stage 1 DSP blob does not end cleanly at Stage 2 header")

    dsp_out = out_bin.parent / "stock_dsp.bin"
    dsp_le_out = out_bin.parent / "stock_dsp_le24.bin"
    s1_out = out_bin.parent / "stock_dsp_stage1.bin"
    s1_le_out = out_bin.parent / "stock_dsp_stage1_le24.bin"

    if extract_dsp:
        dsp_out.write_bytes(s2_payload)
        dsp_le_out.write_bytes(swap_be24_to_le24(s2_payload))
        s1_out.write_bytes(s1_payload)
        s1_le_out.write_bytes(swap_be24_to_le24(s1_payload))

    if meta_path is not None:
        meta = {
            "source_syx": syx_path.name,
            "tag_hex": tag.hex(),
            "packet_count": expected_packets,
            "rom_size_bytes": len(rom),
            "grand_checksum": f"0x{grand_sum:X}",
            "h8s_reset_vector": f"0x{reset_vec:08X}",
            "h8s_default_vector": f"0x{vec1:08X}",
            "dsp_stage1": {
                "header_offset": f"0x{DSP_STAGE1_HEADER_OFFSET:05X}",
                "payload_offset": f"0x{DSP_STAGE1_HEADER_OFFSET + 6:05X}",
                "word_count": s1_count,
                "start_addr": f"0x{s1_addr:06X}",
                "total_bytes": 6 + len(s1_payload),
            },
            "dsp_stage2": {
                "header_offset": f"0x{DSP_STAGE2_HEADER_OFFSET:05X}",
                "payload_offset": f"0x{DSP_STAGE2_HEADER_OFFSET + 6:05X}",
                "end_offset": f"0x{DSP_STAGE2_HEADER_OFFSET + 6 + len(s2_payload):05X}",
                "word_count": s2_count,
                "start_addr": f"0x{s2_addr:06X}",
                "payload_bytes": len(s2_payload),
                "total_bytes": 6 + len(s2_payload),
            },
        }
        meta_path.parent.mkdir(parents=True, exist_ok=True)
        meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")

    print(f"Unpacked {syx_path} -> {out_bin} ({len(rom)} bytes, {expected_packets} packets)")
    print(f"  Tag: {tag.hex(' ')} | Grand checksum: 0x{grand_sum:09X}")
    print(f"  H8S/2320 Reset Vector: 0x{reset_vec:08X} | Default Handler: 0x{vec1:08X}")
    print(
        f"  DSP Stage 1: ROM 0x{DSP_STAGE1_HEADER_OFFSET:05X}..0x{DSP_STAGE2_HEADER_OFFSET:05X} "
        f"({s1_count} words @ P:${s1_addr:06X}) -> {s1_out}"
    )
    print(
        f"  DSP Stage 2: ROM 0x{DSP_STAGE2_HEADER_OFFSET:05X}..0x{DSP_STAGE2_HEADER_OFFSET + 6 + len(s2_payload):05X} "
        f"({s2_count} words @ P:${s2_addr:06X}, {len(s2_payload)} bytes) -> {dsp_out}"
    )
    return bytes(rom)


def main() -> None:
    parser = argparse.ArgumentParser(description="Unpack Novation X-Station OS .syx firmware")
    parser.add_argument("input_syx", nargs="?", default="XS3003 OS.syx", type=Path)
    parser.add_argument("-o", "--output", default=Path("build/stock_rom.bin"), type=Path)
    parser.add_argument("--meta", default=Path("build/stock_rom.meta.json"), type=Path)
    args = parser.parse_args()
    unpack_syx(args.input_syx, args.output, args.meta)


if __name__ == "__main__":
    main()
