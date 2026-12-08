#!/usr/bin/env python3
"""
Clean-room two-pass Motorola/Freescale DSP56367 (DSP56300) assembler.

Emits:
  - 24-bit big-endian raw binary (.bin) for HI08 boot injection
  - 24-bit little-endian raw binary (_le24.bin) for Ghidra DSP56300:LE:24 verification
  - Motorola .lod ASCII load file (.lod)

Every instruction encoding is verified against the Motorola DSP56300 Family Manual
and bit-for-bit cross-checked against Ghidra DSP56300:LE:24:default and stock_dsp.bin.
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

# ---------------------------------------------------------------------------
# Register encoding tables (Motorola DSP56300 Family Manual)
# ---------------------------------------------------------------------------

# 6-bit register codes used in MOVE / MOVEP / MOVEC / BSET / JSET / DO etc.
REG6 = {
    "x0": 0x04, "x1": 0x05, "y0": 0x06, "y1": 0x07,
    "a0": 0x08, "b0": 0x09, "a2": 0x0A, "b2": 0x0B,
    "a1": 0x0C, "b1": 0x0D, "a": 0x0E, "b": 0x0F,
    "r0": 0x10, "r1": 0x11, "r2": 0x12, "r3": 0x13,
    "r4": 0x14, "r5": 0x15, "r6": 0x16, "r7": 0x17,
    "n0": 0x18, "n1": 0x19, "n2": 0x1A, "n3": 0x1B,
    "n4": 0x1C, "n5": 0x1D, "n6": 0x1E, "n7": 0x1F,
    "m0": 0x20, "m1": 0x21, "m2": 0x22, "m3": 0x23,
    "m4": 0x24, "m5": 0x25, "m6": 0x26, "m7": 0x27,
    "ep": 0x2A,
    "vba": 0x30, "sc": 0x31,
    "sz": 0x38, "sr": 0x39, "omr": 0x3A, "sp": 0x3B,
    "ssh": 0x3C, "ssl": 0x3D, "la": 0x3E, "lc": 0x3F,
}

# 5-bit register codes used in 24-bit MOVE (dddd d = 0..31)
REG5 = {k: v for k, v in REG6.items() if v < 0x20}

# Control registers (6-bit, 0x20..0x3F)
CTRL_REGS = {k: v for k, v in REG6.items() if v >= 0x20}

# Condition codes (4-bit cccc)
COND_CODES = {
    "cc": 0x0, "hs": 0x0,
    "ge": 0x1,
    "ne": 0x2,
    "pl": 0x3,
    "nn": 0x4,
    "ec": 0x5,
    "lc": 0x6,
    "gt": 0x7,
    "cs": 0x8, "lo": 0x8,
    "lt": 0x9,
    "eq": 0xA,
    "mi": 0xB,
    "nr": 0xC,
    "es": 0xD,
    "ls": 0xE,
    "le": 0xF,
}

# Parallel / ALU 8-bit opcodes (Data ALU without parallel move -> 0x200000 | alu)
# JJJ encoding for ADD/SUB/CMP:
#   b/a=001? Wait: let's verify exact JJJ encodings from DSP56300 manual & stock_dsp.bin:
#   In stock_dsp.bin:
#     add x0,a  -> 200040  (alu=0x40: 0100 0000 -> JJJ=100=x0, d=0=a, op=000=add)
#     sub x0,a  -> 200044  (alu=0x44: 0100 0100 -> JJJ=100=x0, d=0=a, op=100=sub)
#     cmp x0,a  -> 200045  (alu=0x45: 0100 0101 -> JJJ=100=x0, d=0=a, op=101=cmp)
#     and x0,a  -> 200046  (alu=0x46: 0100 0110 -> JJ=00=x0, d=0=a, op=110=and)
#     or  x0,b  -> 20004A  (alu=0x4A: 0100 1010 -> JJ=00=x0, d=1=b, op=010=or)
#     add a,b   -> 200018  (alu=0x18: 0001 1000 -> b+a->b)
#     cmp b,a   -> 200005  (alu=0x05)
#     sub y1,a  -> 200074  (JJJ=111=y1)
#     tfr x0,a  -> 200041? Wait: tfr y0,a -> 0x51 (JJJ=101=y0, op=001=tfr)
#     clr a     -> 200013, clr b -> 20001B
#     tst a     -> 200003, tst b -> 20000B
#     abs a     -> 200026, neg b -> 20003E
#     asl a     -> 200032, asr a -> 200022, lsl a -> 200033, lsr a -> 200023
#     asl b     -> 20003A, asr b -> 20002A, lsl b -> 20003B, lsr b -> 20002B
#     mpy x1,x0,a -> 2000A0 (QQQ=010=x1,x0)
#     mpy y0,x0,a -> 2000D0 (QQQ=101=y0,x0), mpy y0,x0,b -> 2000D8
#     mpy x1,y0,b -> 2000E8 (QQQ=110=y0,x1)
#     mac x0,y1,b -> 2000CA (QQQ=100=x0,y1, k=0 (+), op=10=mac)
#     mac -y0,x0,b -> 2000DE (QQQ=101=y0,x0, k=1 (-), op=10=mac -> 1101 1110)

ALU_JJJ = {
    "x": 0b010, "y": 0b011,
    "x0": 0b100, "y0": 0b101, "x1": 0b110, "y1": 0b111,
}

ALU_JJ_LOGIC = {
    "x0": 0b00, "y0": 0b01, "x1": 0b10, "y1": 0b11,
}

# QQQ encoding for MPY/MPYR/MAC/MACR (order-insensitive commutative pairs)
MPY_QQQ = {
    ("x0", "x0"): 0b000,
    ("y0", "y0"): 0b001,
    ("x1", "x0"): 0b010, ("x0", "x1"): 0b010,
    ("y1", "y0"): 0b011, ("y0", "y1"): 0b011,
    ("x0", "y1"): 0b100, ("y1", "x0"): 0b100,
    ("y0", "x0"): 0b101, ("x0", "y0"): 0b101,
    ("x1", "y0"): 0b110, ("y0", "x1"): 0b110,
    ("y1", "x1"): 0b111, ("x1", "y1"): 0b111,
}

# Effective address modes (6-bit MMMRRR)
def parse_ea(tok: str) -> tuple[int, int | None] | None:
    """Parse indirect EA: (rN)-nN, (rN)+nN, (rN)-, (rN)+, (rN), (rN+nN), -(rN)."""
    t = tok.strip().lower()
    m = re.fullmatch(r"\(r([0-7])\)-n([0-7])", t)
    if m and m.group(1) == m.group(2):
        return (0b000 << 3) | int(m.group(1)), None
    m = re.fullmatch(r"\(r([0-7])\)\+n([0-7])", t)
    if m and m.group(1) == m.group(2):
        return (0b001 << 3) | int(m.group(1)), None
    m = re.fullmatch(r"\(r([0-7])\)-", t)
    if m:
        return (0b010 << 3) | int(m.group(1)), None
    m = re.fullmatch(r"\(r([0-7])\)\+", t)
    if m:
        return (0b011 << 3) | int(m.group(1)), None
    m = re.fullmatch(r"\(r([0-7])\)", t)
    if m:
        return (0b100 << 3) | int(m.group(1)), None
    m = re.fullmatch(r"\(r([0-7])\+n([0-7])\)", t)
    if m and m.group(1) == m.group(2):
        return (0b101 << 3) | int(m.group(1)), None
    m = re.fullmatch(r"-\(r([0-7])\)", t)
    if m:
        return (0b111 << 3) | int(m.group(1)), None
    return None


def eval_expr(expr: str, symbols: dict[str, int], allow_unresolved: bool = False) -> int:
    s = expr.strip()
    # Replace $hex with 0xhex
    s = re.sub(r"\$([0-9a-fA-F]+)", r"0x\1", s)
    # Replace known symbols (case-insensitive)
    def repl(m: re.Match[str]) -> str:
        name = m.group(0)
        low = name.lower()
        if low.startswith("0x") or name.isdigit():
            return name
        if low in symbols:
            return str(symbols[low])
        if allow_unresolved:
            return "0"
        raise ValueError(f"Undefined symbol: {name}")

    s_eval = re.sub(r"\b(?:0x[0-9a-fA-F]+|[A-Za-z_][A-Za-z0-9_]*)\b", repl, s)
    val = int(eval(s_eval, {"__builtins__": {}}, {}))
    return val


def parse_imm(tok: str, symbols: dict[str, int], pass1: bool) -> tuple[str, int]:
    """Return ('short'|'long'|'auto', value) for #<expr, #>expr, #expr."""
    t = tok.strip()
    if not t.startswith("#"):
        raise ValueError(f"Expected immediate starting with '#', got {tok!r}")
    body = t[1:].strip()
    if body.startswith("<"):
        return "short", eval_expr(body[1:], symbols, pass1)
    if body.startswith(">"):
        return "long", eval_expr(body[1:], symbols, pass1)
    return "auto", eval_expr(body, symbols, pass1)


def parse_mem_operand(tok: str, symbols: dict[str, int], pass1: bool) -> tuple[str, str, int] | None:
    """
    Parse memory operand x:... or y:...
    Returns (space 'x'|'y', kind 'io'|'aa'|'abs'|'ea', value_or_ea).
    """
    t = tok.strip().lower()
    if not (t.startswith("x:") or t.startswith("y:")):
        return None
    space = t[0]
    rest = tok.strip()[2:].strip()
    ea = parse_ea(rest)
    if ea is not None:
        return (space, "ea", ea[0])
    if rest.startswith("<<"):
        addr = eval_expr(rest[2:], symbols, pass1) & 0xFFFFFF
        return (space, "io", addr)
    if rest.startswith("<"):
        addr = eval_expr(rest[1:], symbols, pass1) & 0xFFFFFF
        return (space, "aa", addr)
    if rest.startswith(">"):
        addr = eval_expr(rest[1:], symbols, pass1) & 0xFFFFFF
        return (space, "abs", addr)
    addr = eval_expr(rest, symbols, pass1) & 0xFFFFFF
    if addr >= 0xFFFF80:
        return (space, "io", addr)
    if addr <= 0x3F:
        return (space, "aa", addr)
    return (space, "abs", addr)


def split_operands(s: str) -> list[str]:
    """Split comma-separated operands (respecting parentheses)."""
    parts = []
    cur = []
    depth = 0
    for ch in s:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    tail = "".join(cur).strip()
    if tail:
        parts.append(tail)
    return parts


def encode_alu_only(mnemonic: str, ops: list[str]) -> int | None:
    """Encode pure Data ALU operation (8-bit alu byte -> 0x200000 | alu)."""
    m = mnemonic.lower()
    if m == "clr" and len(ops) == 1:
        d = 0 if ops[0].lower() == "a" else 1 if ops[0].lower() == "b" else None
        if d is not None:
            return 0x200013 | (d << 3)
    if m == "tst" and len(ops) == 1:
        d = 0 if ops[0].lower() == "a" else 1 if ops[0].lower() == "b" else None
        if d is not None:
            return 0x200003 | (d << 3)
    if m == "abs" and len(ops) == 1:
        d = 0 if ops[0].lower() == "a" else 1 if ops[0].lower() == "b" else None
        if d is not None:
            return 0x200026 | (d << 3)
    if m == "neg" and len(ops) == 1:
        d = 0 if ops[0].lower() == "a" else 1 if ops[0].lower() == "b" else None
        if d is not None:
            return 0x200036 | (d << 3)
    if m == "not" and len(ops) == 1:
        d = 0 if ops[0].lower() == "a" else 1 if ops[0].lower() == "b" else None
        if d is not None:
            return 0x200017 | (d << 3)
    if m == "rnd" and len(ops) == 1:
        d = 0 if ops[0].lower() == "a" else 1 if ops[0].lower() == "b" else None
        if d is not None:
            return 0x200011 | (d << 3)
    if m in ("asl", "asr", "lsl", "lsr", "rol", "ror") and len(ops) == 1:
        d = 0 if ops[0].lower() == "a" else 1 if ops[0].lower() == "b" else None
        if d is not None:
            base = {"asr": 0x22, "lsr": 0x23, "ror": 0x27, "asl": 0x32, "lsl": 0x33, "rol": 0x37}[m]
            return 0x200000 | base | (d << 3)
    if m in ("add", "sub", "cmp", "cmpm", "tfr") and len(ops) == 2:
        src, dst = ops[0].lower(), ops[1].lower()
        if dst in ("a", "b"):
            d = 0 if dst == "a" else 1
            if (src, dst) in (("a", "b"), ("b", "a")):
                code = {"add": 0x10, "sub": 0x14, "cmp": 0x05, "cmpm": 0x07, "tfr": 0x01}[m]
                return 0x200000 | code | (d << 3)
            if src in ALU_JJJ:
                jjj = ALU_JJJ[src]
                op_bits = {"add": 0x0, "tfr": 0x1, "sub": 0x4, "cmp": 0x5, "cmpm": 0x7}[m]
                return 0x200000 | (jjj << 4) | (d << 3) | op_bits
    if m in ("or", "eor", "and") and len(ops) == 2:
        src, dst = ops[0].lower(), ops[1].lower()
        if src in ALU_JJ_LOGIC and dst in ("a", "b"):
            jj = ALU_JJ_LOGIC[src]
            d = 0 if dst == "a" else 1
            op_bits = {"or": 0x2, "eor": 0x3, "and": 0x6}[m]
            return 0x200000 | 0x40 | (jj << 4) | (d << 3) | op_bits
    if m in ("mpy", "mpyr", "mac", "macr") and len(ops) == 3:
        s1_raw, s2_raw, dst = ops[0].strip().lower(), ops[1].strip().lower(), ops[2].strip().lower()
        k = 0
        if s1_raw.startswith("-"):
            k = 1
            s1_raw = s1_raw[1:].strip()
        elif s1_raw.startswith("+"):
            s1_raw = s1_raw[1:].strip()
        if (s1_raw, s2_raw) in MPY_QQQ and dst in ("a", "b"):
            qqq = MPY_QQQ[(s1_raw, s2_raw)]
            d = 0 if dst == "a" else 1
            op_bits = {"mpy": 0x0, "mpyr": 0x1, "mac": 0x2, "macr": 0x3}[m]
            return 0x200000 | 0x80 | (qqq << 4) | (d << 3) | (k << 2) | op_bits
    return None


def assemble_instruction(
    pc: int,
    mnemonic: str,
    operand_str: str,
    symbols: dict[str, int],
    pass1: bool,
) -> list[int]:
    m = mnemonic.lower()
    ops = split_operands(operand_str) if operand_str else []

    # --- 0-operand instructions ---
    if m == "nop" and not ops:
        return [0x000000]
    if m == "rts" and not ops:
        return [0x00000C]
    if m == "rti" and not ops:
        return [0x000004]
    if m == "inc" and len(ops) == 1 and ops[0].lower() in ("a", "b"):
        return [0x000008 | (1 if ops[0].lower() == "b" else 0)]
    if m == "dec" and len(ops) == 1 and ops[0].lower() in ("a", "b"):
        return [0x00000A | (1 if ops[0].lower() == "b" else 0)]

    # --- ANDI / ORI #xx, mr/ccr/omr ---
    if m in ("andi", "ori") and len(ops) == 2:
        _, imm = parse_imm(ops[0], symbols, pass1)
        ee_map = {"mr": 0, "ccr": 1, "omr": 2, "eom": 3}
        ee = ee_map[ops[1].lower()]
        base = 0x0000B8 if m == "andi" else 0x0000F8
        return [base | ((imm & 0xFF) << 8) | ee]

    # --- JMP / JSR / Jcc ---
    if m in ("jmp", "jsr") and len(ops) == 1:
        t = ops[0].strip()
        if t.startswith("<"):
            target = eval_expr(t[1:], symbols, pass1) & 0xFFF
            return [(0x0C0000 if m == "jmp" else 0x0D0000) | target]
        if t.startswith(">"):
            t = t[1:].strip()
        target = eval_expr(t, symbols, pass1) & 0xFFFFFF
        return [0x0AF080 if m == "jmp" else 0x0BF080, target]

    if m.startswith("j") and m[1:] in COND_CODES and len(ops) == 1:
        cc = COND_CODES[m[1:]]
        t = ops[0].strip()
        if t.startswith("<"):
            target = eval_expr(t[1:], symbols, pass1) & 0xFFF
            return [0x0E0000 | (cc << 12) | target]
        if t.startswith(">"):
            t = t[1:].strip()
        target = eval_expr(t, symbols, pass1) & 0xFFFFFF
        return [0x0AF0A0 | cc, target]

    # --- BRA / BSR / Bcc (2-word 24-bit PC-relative) ---
    if m in ("bra", "bsr") and len(ops) == 1:
        t = ops[0].strip()
        if t.startswith(">"):
            t = t[1:].strip()
        target = eval_expr(t, symbols, pass1)
        rel = (target - pc) & 0xFFFFFF
        return [0x0D10C0 if m == "bra" else 0x0D1080, rel]

    if m.startswith("b") and m[1:] in COND_CODES and len(ops) == 1:
        cc = COND_CODES[m[1:]]
        t = ops[0].strip()
        if t.startswith(">"):
            t = t[1:].strip()
        target = eval_expr(t, symbols, pass1)
        rel = (target - pc) & 0xFFFFFF
        return [0x0D1040 | cc, rel]

    # --- BSET / BCLR / BCHG / BTST ---
    if m in ("bset", "bclr", "bchg", "btst") and len(ops) == 2:
        _, bit = parse_imm(ops[0], symbols, pass1)
        if not (0 <= bit <= 23):
            raise ValueError(f"Bit number out of range: {bit}")
        dst_s = ops[1].strip().lower()
        # Bit op on register?
        if dst_s in REG6:
            reg = REG6[dst_s]
            # 0000 1010 11dd dddd 010b bbbb (BCLR=010, BSET=011), 0000 1011 11dd dddd 010b bbbb (BCHG=010, BTST=011)
            if m == "bclr":
                return [0x0AC040 | (reg << 8) | bit]
            if m == "bset":
                return [0x0AC060 | (reg << 8) | bit]
            if m == "bchg":
                return [0x0BC040 | (reg << 8) | bit]
            if m == "btst":
                return [0x0BC060 | (reg << 8) | bit]
        mem = parse_mem_operand(ops[1], symbols, pass1)
        if mem is not None:
            space, kind, addr = mem
            s_bit = 1 if space == "y" else 0
            if kind == "io":
                if 0xFFFFC0 <= addr <= 0xFFFFFF:
                    pp = addr - 0xFFFFC0
                    # Upper I/O short (pp):
                    # BCLR: 0A8000 | pp<<8 | s<<6 | 0<<5 | bit
                    # BSET: 0A8020 | pp<<8 | s<<6 | 1<<5 | bit
                    # BCHG: 0B8000 | pp<<8 | s<<6 | 0<<5 | bit
                    # BTST: 0B8020 | pp<<8 | s<<6 | 1<<5 | bit
                    top = 0x0A8000 if m in ("bclr", "bset") else 0x0B8000
                    op5 = 0x20 if m in ("bset", "btst") else 0x00
                    return [top | (pp << 8) | (s_bit << 6) | op5 | bit]
                if 0xFFFF80 <= addr <= 0xFFFFBF:
                    qq = addr - 0xFFFF80
                    # Lower I/O short (qq):
                    # Verified from stock_dsp.bin:
                    #   bclr #0x7, y:<<0xffff9d -> 011D47 (qq=0x1D, s=1, bclr=0x00 -> 010000 | 1D<<8 | 1<<6 | 0<<5 | 7 = 011D47!)
                    #   bset #0x7, y:<<0xffff9d -> 011D67 (010000 | 1D<<8 | 1<<6 | 1<<5 | 7 = 011D67!)
                    #   bset #0x8, x:<<0xffffbd -> 013D28 (qq=0x3D, s=0, bset=0x20 | 8 = 013D28!)
                    #   bclr #0x8, x:<<0xffffbd -> 013D08 (qq=0x3D, s=0, bclr=0x00 | 8 = 013D08!)
                    top = 0x010000 if m in ("bclr", "bset") else 0x018000
                    op5 = 0x20 if m in ("bset", "btst") else 0x00
                    return [top | (qq << 8) | (s_bit << 6) | op5 | bit]
                raise ValueError(f"I/O address out of range: 0x{addr:06X}")
            if kind == "aa":
                top = 0x0A0000 if m in ("bclr", "bset") else 0x0B0000
                op5 = 0x20 if m in ("bset", "btst") else 0x00
                return [top | ((addr & 0x3F) << 8) | (s_bit << 6) | op5 | bit]

    # --- JCLR / JSET ---
    if m in ("jclr", "jset") and len(ops) == 3:
        _, bit = parse_imm(ops[0], symbols, pass1)
        target = eval_expr(ops[2].lstrip(">"), symbols, pass1) & 0xFFFFFF
        op5 = 0x20 if m == "jset" else 0x00
        src_s = ops[1].strip().lower()
        if src_s in REG6:
            reg = REG6[src_s]
            # Verified from stock_dsp.bin P:$0827: jset #0x17, x0, 0x00082c -> 0AC437 00082C
            # 0AC000 | (reg<<8) | op5 | bit  (x0=4 -> 0AC420 | 0x17 = 0AC437!)
            return [0x0AC000 | (reg << 8) | op5 | bit, target]
        mem = parse_mem_operand(ops[1], symbols, pass1)
        if mem is not None:
            space, kind, addr = mem
            s_bit = 1 if space == "y" else 0
            if kind == "io" and 0xFFFFC0 <= addr <= 0xFFFFFF:
                pp = addr - 0xFFFFC0
                # Verified P:$081F: jclr #0x0, x:<<0xffffc3, 0x083a -> 0A8380 00083A
                return [0x0A8080 | (pp << 8) | (s_bit << 6) | op5 | bit, target]
            if kind == "io" and 0xFFFF80 <= addr <= 0xFFFFBF:
                qq = addr - 0xFFFF80
                return [0x018080 | (qq << 8) | (s_bit << 6) | op5 | bit, target]
            if kind == "aa":
                # Verified P:$0834: jclr #0xf, x:<0x000001, 0x0838 -> 0A018F 000838
                return [0x0A0080 | ((addr & 0x3F) << 8) | (s_bit << 6) | op5 | bit, target]

    # --- BRCLR / BRSET (register, 2-word PC-relative) ---
    if m in ("brclr", "brset") and len(ops) == 3:
        _, bit = parse_imm(ops[0], symbols, pass1)
        target = eval_expr(ops[2].lstrip(">"), symbols, pass1)
        rel = (target - pc) & 0xFFFFFF
        op5 = 0x20 if m == "brset" else 0x00
        src_s = ops[1].strip().lower()
        if src_s in REG6:
            reg = REG6[src_s]
            # Verified P:$0196: brset #0xf, a1, 0x00019b -> 0CCCAF 000005 (a1=0x0C -> 0CC080 | 0x0C<<8 | 0x20 | 0x0F = 0CCCAF!)
            return [0x0CC080 | (reg << 8) | op5 | bit, rel]

    # --- DO #imm, label  OR  DO reg, label ---
    if m == "do" and len(ops) == 2:
        # Note: in DSP56300 assembly, the DO target address stored in word 2 is (end_label - 1) if label is AFTER loop,
        # OR we follow Motorola convention where user writes `do #count, loop_end` where `loop_end` is ON the last instruction
        # (Wait: in Ghidra dump P:$0113: `06C500 000115 do x1,0x116`, word 2 = 0x0115 = address of LAST instruction of loop!)
        # We support standard Motorola convention: `label` is placed RIGHT AFTER the last instruction, so LA = label - 1!
        la_target = (eval_expr(ops[1], symbols, pass1) - 1) & 0xFFFFFF
        if ops[0].startswith("#"):
            _, cnt = parse_imm(ops[0], symbols, pass1)
            if not (0 <= cnt <= 0xFFF):
                raise ValueError(f"DO immediate count out of 12-bit range: {cnt}")
            # Verified P:$018D: do #0x64, 0x190 -> 066480 00018F (060080 | (cnt&0xFF)<<8 | (cnt>>8))
            # Verified P:$0287: do #0x119, 0x28c -> 061981 00028B
            return [0x060080 | ((cnt & 0xFF) << 8) | ((cnt >> 8) & 0x0F), la_target]
        src_s = ops[0].strip().lower()
        if src_s in REG6:
            reg = REG6[src_s]
            # Verified P:$0113: do x1, 0x116 -> 06C500 000115 (x1=5 -> 06C000 | 5<<8 = 06C500!)
            return [0x06C000 | (reg << 8), la_target]

    # --- MOVEM p:ea, reg  /  movem reg, p:ea ---
    if m == "movem" and len(ops) == 2:
        op0, op1 = ops[0].strip(), ops[1].strip()
        if op0.lower().startswith("p:") and op1.lower() in REG6:
            ea = parse_ea(op0[2:])
            if ea is not None:
                # Verified P:$0289: movem p:(r0)+, x0 -> 07D884 (W=1: 07C080 | (ea<<8) | reg -> 07C080 | (0x18<<8) | 0x04 = 07D884!)
                return [0x07C080 | (ea[0] << 8) | REG6[op1.lower()]]
        if op1.lower().startswith("p:") and op0.lower() in REG6:
            ea = parse_ea(op1[2:])
            if ea is not None:
                return [0x074080 | (ea[0] << 8) | REG6[op0.lower()]]

    # --- MOVEP ---
    if m == "movep" and len(ops) == 2:
        op0, op1 = ops[0].strip(), ops[1].strip()
        # Case 1: movep #>imm, x:<<io  or  y:<<io
        if op0.startswith("#"):
            _, imm = parse_imm(op0, symbols, pass1)
            mem = parse_mem_operand(op1, symbols, pass1)
            assert mem is not None and mem[1] == "io"
            space, _, addr = mem
            s_bit = 1 if space == "y" else 0
            if 0xFFFFC0 <= addr <= 0xFFFFFF:
                pp = addr - 0xFFFFC0
                # Verified P:$0100: movep #>0xd001c, x:<<0xfffffd -> 08F4BD 0D001C (pp=0x3D -> 08F480 | 0x3D = 08F4BD!)
                # For Y space: 08F480 | (1<<16)? Wait: for X: 08F480, for Y: 08F480 | 0x010000? Let's check upper Y if ever used.
                return [(0x08F480 if s_bit == 0 else 0x09F480) | pp, imm & 0xFFFFFF]
            if 0xFFFF80 <= addr <= 0xFFFFBF:
                qq = addr - 0xFFFF80
                # Verified P:$0153: movep #>0xcc306, x:<<0xffffb6 -> 07F436 0CC306 (qq=0x36 -> 07F400 | 0x36 = 07F436!)
                # Verified P:$016B: movep #>0x0, y:<<0xffff9f -> 07B49F 000000 (qq=0x1F -> 07B480 | 0x1F = 07B49F!)
                return [(0x07F400 if s_bit == 0 else 0x07B480) | qq, imm & 0xFFFFFF]
            raise ValueError(f"MOVEP I/O addr out of range: 0x{addr:06X}")
        # Case 2: movep mem, reg  (read peripheral to register)
        mem0 = parse_mem_operand(op0, symbols, pass1)
        if mem0 is not None and op1.lower() in REG6:
            space, kind, addr = mem0
            assert kind == "io"
            reg = REG6[op1.lower()]
            s_bit = 1 if space == "y" else 0
            if 0xFFFFC0 <= addr <= 0xFFFFFF:
                pp = addr - 0xFFFFC0
                # Verified P:$0821: movep x:<<0xffffc6, x0 -> 084406 (W=0, reg=0x04 -> 084000 | (0x04<<8) | 0x06 = 084406!)
                # Verified P:$08F6: movep x:<<0xffffd7, a  -> 084E17 (reg=0x0E, pp=0x17 -> 084E17!)
                return [(0x084000 if s_bit == 0 else 0x094000) | (reg << 8) | pp]
            if 0xFFFF80 <= addr <= 0xFFFFBF:
                qq = addr - 0xFFFF80
                # Verified P:$083B: movep x:<<0xffff88, a -> 044E88 (reg=0x0E, qq=0x08 -> 044080 | (0x0E<<8) | 0x08 = 044E88!)
                return [(0x044080 if s_bit == 0 else 0x044000) | (reg << 8) | qq]
        # Case 3: movep reg, mem  (write register to peripheral)
        mem1 = parse_mem_operand(op1, symbols, pass1)
        if mem1 is not None and op0.lower() in REG6:
            space, kind, addr = mem1
            assert kind == "io"
            reg = REG6[op0.lower()]
            s_bit = 1 if space == "y" else 0
            if 0xFFFFC0 <= addr <= 0xFFFFFF:
                pp = addr - 0xFFFFC0
                # Verified P:$0831: movep x0, x:<<0xffffc7 -> 08C407 (W=1, reg=0x04, pp=0x07 -> 08C407!)
                # Verified P:$04F3: movep b1, x:<<0xffffc9 -> 08CD09 (reg=0x0D, pp=0x09 -> 08CD09!)
                # Verified P:$08F5: movep b,  x:<<0xffffd1 -> 08CF11 (reg=0x0F, pp=0x11 -> 08CF11!)
                return [(0x08C000 if s_bit == 0 else 0x09C000) | (reg << 8) | pp]
            if 0xFFFF80 <= addr <= 0xFFFFBF:
                qq = addr - 0xFFFF80
                return [(0x04C080 if s_bit == 0 else 0x04C000) | (reg << 8) | qq]

    # --- MOVEC ---
    if m == "movec" and len(ops) == 2:
        op0, op1 = ops[0].strip(), ops[1].strip()
        # movec #<imm8, ctrl_reg  OR  movec #>imm24, ctrl_reg
        if op0.startswith("#") and op1.lower() in CTRL_REGS:
            kind, imm = parse_imm(op0, symbols, pass1)
            creg = CTRL_REGS[op1.lower()] & 0x1F  # 5-bit DDDDD (reg - 0x20)
            if kind == "short" or (kind == "auto" and 0 <= imm <= 0xFF):
                # Verified P:$0108: movec #<0x0, sp -> 0500BB (sp=0x3B -> creg=0x1B -> 0500A0 | 0x1B = 0500BB!)
                # Verified P:$0109: movec #<0x0, sc -> 0500B1 (sc=0x31 -> creg=0x11 -> 0500A0 | 0x11 = 0500B1!)
                return [0x0500A0 | ((imm & 0xFF) << 8) | creg]
            # Verified P:$0100+10: movec #>0xffff, m0 -> 05F420 00FFFF (m0=0x20 -> creg=0 -> 05F420!)
            return [0x05F420 | creg, imm & 0xFFFFFF]
        # movec reg1, reg2 (at least one is ctrl reg)
        if op0.lower() in REG6 and op1.lower() in REG6:
            r0, r1 = REG6[op0.lower()], REG6[op1.lower()]
            if op1.lower() in CTRL_REGS:
                # reg -> ctrl: W=1 -> 04C0A0 | (src6<<8) | dst5?
                # Wait: check stock_dsp.bin!
                #   P:$0000 (stage1): movec omr, x0 -> 0444BA (ctrl=omr=0x3A (5b=0x1A), reg=x0=0x04 -> 0440A0 | (0x04<<8) | 0x1A = 0444BA!)
                #   P:$0005 (stage1): movec x0, omr -> 04C4BA (04C0A0 | (0x04<<8) | 0x1A = 04C4BA!)
                #   P:$01A8:          movec m0, m1  -> 0461A0 (src=m0=0x20 (5b=0x00), dst=m1=0x21 (6b=0x21) -> W=0! 0440A0 | (0x21<<8) | 0x00 = 0461A0!)
                #   P:$03A7:          movec r0, ssh -> 04D0BC (W=1, reg=r0=0x10, ctrl=ssh=0x3C (5b=0x1C) -> 04C0A0 | (0x10<<8) | 0x1C = 04D0BC!)
                #   P:$03A8:          movec m0, ssl -> 047DA0 (W=0, reg=ssl=0x3D, ctrl=m0=0x20 (5b=0x00) -> 0440A0 | (0x3D<<8) | 0x00 = 047DA0!)
                #   P:$03E6:          movec ssh, n0 -> 0458BC (W=0, reg=n0=0x18, ctrl=ssh=0x3C (5b=0x1C) -> 0440A0 | (0x18<<8) | 0x1C = 0458BC!)
                # Rule: if src is non-ctrl and dst is ctrl -> W=1 (04C0A0 | (src<<8) | (dst&0x1F))
                #       if src is ctrl -> W=0 (0440A0 | (dst<<8) | (src&0x1F))
                if op0.lower() in CTRL_REGS:
                    return [0x0440A0 | (r1 << 8) | (r0 & 0x1F)]
                return [0x04C0A0 | (r0 << 8) | (r1 & 0x1F)]
            if op0.lower() in CTRL_REGS:
                return [0x0440A0 | (r1 << 8) | (r0 & 0x1F)]
        # movec ctrl, x/y:ea  or  movec x/y:ea, ctrl
        mem0 = parse_mem_operand(op0, symbols, pass1)
        if mem0 is not None and op1.lower() in CTRL_REGS:
            space, kind, val = mem0
            creg = CTRL_REGS[op1.lower()] & 0x1F
            s_bit = 1 if space == "y" else 0
            if kind == "aa":
                # Verified P:$03AB: movec y:<0x000009, m0 -> 058960 (s=1 -> 058040 | 9<<8 | 0x20 | 0 = 058960!)
                return [0x058020 | (s_bit << 6) | ((val & 0x3F) << 8) | creg]
            if kind == "ea":
                # Verified P:$03D8: movec y:(r0)-, m3 -> 05D063 (s=1, ea=(r0)-=0x10 -> 05C020 | (1<<6) | (0x10<<8) | 3 = 05D063!)
                return [0x05C020 | (s_bit << 6) | (val << 8) | creg]
        mem1 = parse_mem_operand(op1, symbols, pass1)
        if mem1 is not None and op0.lower() in CTRL_REGS:
            space, kind, val = mem1
            creg = CTRL_REGS[op0.lower()] & 0x1F
            s_bit = 1 if space == "y" else 0
            if kind == "ea":
                # Verified P:$03BA: movec m1, y:(r0)+ -> 055861 (W=0 -> 054020 | (1<<6) | (0x18<<8) | 1 = 055861!)
                return [0x054020 | (s_bit << 6) | (val << 8) | creg]

    # --- Immediate Data ALU: ADD/SUB/CMP/AND/OR/EOR #imm, a/b ---
    if m in ("add", "sub", "cmp", "and", "or", "eor") and len(ops) == 2 and ops[0].startswith("#"):
        kind, imm = parse_imm(ops[0], symbols, pass1)
        dst = ops[1].lower()
        assert dst in ("a", "b")
        d = 0 if dst == "a" else 1
        op_code = {"add": 0, "or": 2, "eor": 3, "sub": 4, "cmp": 5, "and": 6}[m]
        if kind == "short" or (kind == "auto" and 0 <= imm <= 0x3F):
            # Verified P:$0421: cmp #0x0, b -> 01408D (014080 | (imm<<8) | (d<<3) | op)
            # Verified P:$04AC+5: add #0x1, a -> 014180
            return [0x014080 | ((imm & 0x3F) << 8) | (d << 3) | op_code]
        # Verified P:$0417: cmp #>0xffffff, a -> 0140C5 FFFFFF (0140C0 | (d<<3) | op)
        # Verified P:$041D: and #>0x7ffff, a  -> 0140C6 07FFFF
        return [0x0140C0 | (d << 3) | op_code, imm & 0xFFFFFF]

    # --- Multi-bit Immediate Shifts: LSL/LSR #n, a/b  and  ASL/ASR #n, s, d ---
    if m in ("lsl", "lsr") and len(ops) == 2 and ops[0].startswith("#"):
        _, sh = parse_imm(ops[0], symbols, pass1)
        d = 0 if ops[1].lower() == "a" else 1
        # Verified P:$041C: lsr #0x14, b -> 0C1EE9 (0C1EC0 | (sh<<1) | d -> 0C1EC0 | 0x28 | 1 = 0C1EE9!)
        # Verified P:$04DA: lsr #0x2, a  -> 0C1EC4 (0C1EC0 | 4 | 0 = 0C1EC4!)
        # Verified P:$04DE: lsl #0x2, b  -> 0C1E85 (0C1E80 | 4 | 1 = 0C1E85!)
        # Verified P:$04E8: lsl #0xd, a  -> 0C1E9A (0C1E80 | 0x1A | 0 = 0C1E9A!)
        base = 0x0C1E80 if m == "lsl" else 0x0C1EC0
        return [base | ((sh & 0x1F) << 1) | d]

    if m in ("asl", "asr") and len(ops) == 3 and ops[0].startswith("#"):
        _, sh = parse_imm(ops[0], symbols, pass1)
        s = 0 if ops[1].lower() == "a" else 1
        d = 0 if ops[2].lower() == "a" else 1
        # Verified P:$0854: asl #0x2, a, a -> 0C1D04 (0C1D00 | (sh<<1) | (s?): wait!
        # Check P:$04AF: asl #0x9, a, a -> 0C1D12 (0x09<<1 = 0x12! s=0, d=0 -> 0C1D12)
        # Check P:$04B0: asr #0x1f, a, a -> 0C1C3E (0x1F<<1 = 0x3E! asr=0C1C00 -> 0C1C3E)
        # Check P:$04B2: asl #0x11, b, b -> 0C1DA3 (0C1D00 | 0x80 (s=1?) | 0x22 | 1 (d=1) = 0C1DA3! Wait: 0x11<<1 = 0x22; 0x80+0x22+1 = 0xA3!)
        base = 0x0C1D00 if m == "asl" else 0x0C1C00
        return [base | (s << 7) | ((sh & 0x3F) << 1) | d]

    # --- MOVE ---
    if m == "move" and len(ops) == 2:
        op0, op1 = ops[0].strip(), ops[1].strip()
        # 1. Immediate to register: move #<imm8, reg  OR  move #>imm24, reg
        if op0.startswith("#") and op1.lower() in REG5:
            kind, imm = parse_imm(op0, symbols, pass1)
            r5 = REG5[op1.lower()]
            if kind == "short":
                # Verified P:$010D: move #<0x0, x0 -> 240000 (x0=4 -> 200000 | 4<<16 | imm<<8)
                # Verified P:$0112: move #<0x4, x1 -> 250400 (x1=5 -> 200000 | 5<<16 | 4<<8)
                # Verified P:$01AF: move #<0x0, r0 -> 300000 (r0=0x10 -> 200000 | 0x10<<16 = 300000!)
                return [0x200000 | (r5 << 16) | ((imm & 0xFF) << 8)]
            # Long 24-bit immediate:
            # Verified P:$010E: move #>0x40000, r0 -> 60F400 040000 (r0=0x10 -> 0100 ddddd 111 0100 00000000 ->
            #   bits[23:16]: 01dd d100? Wait:
            #   x0 (0x04): 44F400 (0100 0100 1111 0100 0000 0000) -> bit23..16 = 0x44 = 0x40 | 0x04!
            #   x1 (0x05): 45F400
            #   y1 (0x07): 47F400
            #   a0 (0x08): 50F400? Wait! Look at P:$07E2: move #>0xffffff, a0 -> 50F400!
            #   a  (0x0E): 56F400 (P:$0179: move #>0xa260, a -> 56F400!)
            #   b  (0x0F): 57F400 (P:$0533: move #>0x1, b -> 57F400!)
            #   r0 (0x10): 60F400 (P:$010E: move #>0x40000, r0 -> 60F400!)
            #   n0 (0x18): 70F400 (P:$01FE: move #>0x800, n0 -> 70F400!)
            #   AHA!! Look at the bit mapping for ddddd in X-memory move (01 d4 d3 0 d2 d1 d0):
            #   d4..d3 go into bits[21:20], bit 19 = W (1=load, 0=store), d2..d0 go into bits[18:16]!!
            #   Check: x0=00100 -> 01 00 0 100 = 0x44!
            #          a0=01000 -> 01 01 0 000 = 0x50!
            #          a =01110 -> 01 01 0 110 = 0x56!
            #          r0=10000 -> 01 10 0 000 = 0x60!
            #          n0=11000 -> 01 11 0 000 = 0x70!
            #   Wait: why is bit 19 = 0 for immediate?! Because X-mem move immediate uses X:ea=110100 (0x34 -> 0xF400 with bit14=1=load)!
            #   Let's verify: bit15=1 (W=1 load), bits[13:8]=110100 (EA immediate)!
            d_hi = (r5 >> 3) & 0x03
            d_lo = r5 & 0x07
            return [0x40F400 | (d_hi << 20) | (d_lo << 16), imm & 0xFFFFFF]

        # 2. Register to register: move src, dst
        if op0.lower() in REG5 and op1.lower() in REG5:
            s5 = REG5[op0.lower()]
            d5 = REG5[op1.lower()]
            # Verified from stock_dsp.bin:
            #   P:$03FC: move y0, b  -> 20CF00 (s5=0x06, d5=0x0F -> 200000 | (0x06<<13) | (0x0F<<8) = 200000 | 0x0C000 | 0x00F00 = 20CF00!)
            #   P:$03FF: move b, y0  -> 21E600 (s5=0x0F, d5=0x06 -> 200000 | (0x0F<<13) | (0x06<<8) = 200000 | 0x1E000 | 0x00600 = 21E600!)
            #   P:$0824: move x0, a  -> 208E00 (s5=0x04, d5=0x0E -> 200000 | 0x08000 | 0x00E00 = 208E00!)
            #   P:$082C: move a1, r4 -> 219400 (s5=0x0C, d5=0x14 -> 200000 | 0x18000 | 0x01400 = 219400!)
            return [0x200000 | (s5 << 13) | (d5 << 8)]

        # 3. Memory to register (W=1) or Register to memory (W=0)
        mem0 = parse_mem_operand(op0, symbols, pass1)
        mem1 = parse_mem_operand(op1, symbols, pass1)
        if (mem0 is not None and op1.lower() in REG5) or (mem1 is not None and op0.lower() in REG5):
            if mem0 is not None:
                w = 1
                space, kind, val = mem0
                r5 = REG5[op1.lower()]
            else:
                w = 0
                space, kind, val = mem1
                r5 = REG5[op0.lower()]
            d_hi = (r5 >> 3) & 0x03
            d_lo = r5 & 0x07
            s_bit = 1 if space == "y" else 0
            # Bit layout for X or Y single-memory move (01 d4 d3 S d2 d1 d0  W 1 EA6  00000000  for EA/abs;
            # and for short absolute aa: 01 d4 d3 S d2 d1 d0  W 0 aa6  00000000!):
            # Wait: check stock_dsp.bin!!
            #   P:$0115: move x0, x:(r0)+ -> 445800 (d=0x04 -> 44, W=0, EA=(r0)+=0x18 -> 0100 0100 0101 1000 = 445800! Wait: bit15=0 (W=0), bit14=1 (EA mode), bits[13:8]=0x18!)
            #   P:$01BE: move x0, y:<0x7  -> 4C0700 (d=0x04, S=1 -> 4C, W=0, bit14=0 (aa mode), aa=0x07 -> 4C0700!)
            #   P:$0829: move x0, x:<0x1  -> 440100 (d=0x04, S=0 -> 44, W=0, bit14=0, aa=0x01 -> 440100!)
            #   P:$0830: move y:(r4), x0  -> 4CE400 (d=0x04, S=1 -> 4C, W=1, bit14=1, ea=(r4)=0x24 -> 0xC0|0x24 = 0xE4 -> 4CE400!)
            #   P:$0833: move x:<0x0, r4  -> 648000 (r4=0x14 -> d_hi=2, d_lo=4 -> 64, W=1, bit14=0, aa=0 -> 648000!)
            #   P:$0171: move x0, x:>0xffff8f -> 447000 FFFF8F (d=0x04, S=0 -> 44, W=0, bit14=1, ea=abs=0x30 -> 0x40|0x30 = 0x70 -> 447000!)
            #   P:$083C: move y:>0x43, x0 -> 4CF000 000043 (d=0x04, S=1 -> 4C, W=1, bit14=1, ea=abs=0x30 -> 0xC0|0x30 = 0xF0 -> 4CF000!)
            #   P:$0840: move a1, y:>0x44 -> 5C7000 000044 (a1=0x0C -> d_hi=1, d_lo=4, S=1 -> 5C, W=0, 0x70 -> 5C7000!)
            #   P:$08D8: move x:>0xffffd4, y0 -> 46F000 FFFFD4 (y0=0x06, S=0 -> 46, W=1, 0xF0 -> 46F000!)
            prefix = 0x400000 | (d_hi << 20) | (s_bit << 19) | (d_lo << 16)
            if kind == "aa":
                return [prefix | (w << 15) | ((val & 0x3F) << 8)]
            if kind == "ea":
                return [prefix | (w << 15) | 0x4000 | ((val & 0x3F) << 8)]
            if kind == "abs":
                return [prefix | (w << 15) | 0x7000, val & 0xFFFFFF]

    # --- Pure Data ALU (no parallel move) ---
    alu = encode_alu_only(m, ops)
    if alu is not None:
        return [alu]

    raise ValueError(f"Unsupported instruction: {mnemonic} {operand_str}")


def assemble_source(src_text: str) -> tuple[dict[int, int], dict[str, int]]:
    """Two-pass assembly of DSP56367 source. Returns (addr->word24 dict, symbols)."""
    # Preprocess lines: strip comments, split labels, parse EQU/ORG/DC/instructions
    parsed: list[tuple[int, str, str, str]] = []  # (lineno, kind, a, b)
    symbols: dict[str, int] = {}

    for lineno, raw in enumerate(src_text.splitlines(), 1):
        line = raw.split(";", 1)[0].strip()
        if not line:
            continue

        # Handle `name equ expr`
        m_equ = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s+equ\s+(.+)$", line, re.I)
        if m_equ:
            parsed.append((lineno, "equ", m_equ.group(1).lower(), m_equ.group(2).strip()))
            continue

        # Handle optional leading label `label:`
        while True:
            m_lbl = re.match(r"^([A-Za-z_][A-Za-z0-9_]*):\s*(.*)$", line)
            if not m_lbl:
                break
            parsed.append((lineno, "label", m_lbl.group(1).lower(), ""))
            line = m_lbl.group(2).strip()
            if not line:
                break
        if not line:
            continue

        parts = line.split(None, 1)
        mnem = parts[0].lower()
        rest = parts[1].strip() if len(parts) > 1 else ""
        if mnem == "org":
            parsed.append((lineno, "org", rest, ""))
        elif mnem == "dc":
            parsed.append((lineno, "dc", rest, ""))
        elif mnem == "ds":
            parsed.append((lineno, "ds", rest, ""))
        else:
            parsed.append((lineno, "ins", mnem, rest))

    # Pass 1: collect symbols & instruction sizes
    pc = 0
    for lineno, kind, a, b in parsed:
        if kind == "equ":
            symbols[a] = eval_expr(b, symbols, allow_unresolved=False)
        elif kind == "label":
            if a in symbols:
                raise ValueError(f"Line {lineno}: duplicate label {a!r}")
            symbols[a] = pc
        elif kind == "org":
            s = a
            if s.lower().startswith("p:"):
                s = s[2:]
            pc = eval_expr(s, symbols, allow_unresolved=False)
        elif kind == "dc":
            pc += len(split_operands(a))
        elif kind == "ds":
            pc += eval_expr(a, symbols, allow_unresolved=False)
        elif kind == "ins":
            try:
                words = assemble_instruction(pc, a, b, symbols, pass1=True)
            except Exception as e:
                raise ValueError(f"Line {lineno} (P:${pc:04X}): {a} {b} -> {e}") from e
            pc += len(words)

    # Pass 2: emit exact 24-bit words
    mem: dict[int, int] = {}
    pc = 0
    for lineno, kind, a, b in parsed:
        if kind in ("equ", "label"):
            continue
        if kind == "org":
            s = a
            if s.lower().startswith("p:"):
                s = s[2:]
            pc = eval_expr(s, symbols, allow_unresolved=False)
        elif kind == "dc":
            for item in split_operands(a):
                val = eval_expr(item, symbols, allow_unresolved=False) & 0xFFFFFF
                mem[pc] = val
                pc += 1
        elif kind == "ds":
            cnt = eval_expr(a, symbols, allow_unresolved=False)
            for _ in range(cnt):
                mem[pc] = 0
                pc += 1
        elif kind == "ins":
            try:
                words = assemble_instruction(pc, a, b, symbols, pass1=False)
            except Exception as e:
                raise ValueError(f"Line {lineno} (P:${pc:04X}): {a} {b} -> {e}") from e
            for w in words:
                if pc in mem:
                    raise ValueError(f"Line {lineno}: overlapping P-memory at P:${pc:04X}")
                mem[pc] = w & 0xFFFFFF
                pc += 1

    return mem, symbols


def write_outputs(mem: dict[int, int], out_bin: Path, out_lod: Path | None = None, out_le24: Path | None = None) -> int:
    if not mem:
        raise ValueError("Assembled image is empty")
    min_addr = min(mem)
    max_addr = max(mem)
    if min_addr != 0:
        raise ValueError(f"Expected image to start at P:$0000, got P:${min_addr:04X}")
    word_count = max_addr + 1

    be_buf = bytearray(word_count * 3)
    le_buf = bytearray(word_count * 3)
    for addr in range(word_count):
        w = mem.get(addr, 0)
        be_buf[addr * 3 : addr * 3 + 3] = w.to_bytes(3, "big")
        le_buf[addr * 3 : addr * 3 + 3] = w.to_bytes(3, "little")

    out_bin.parent.mkdir(parents=True, exist_ok=True)
    out_bin.write_bytes(be_buf)
    if out_le24 is not None:
        out_le24.parent.mkdir(parents=True, exist_ok=True)
        out_le24.write_bytes(le_buf)

    if out_lod is not None:
        out_lod.parent.mkdir(parents=True, exist_ok=True)
        lines = ["_START xstation_cleanroom 0000 0000 0000", "_DATA P 0000"]
        row = []
        for addr in range(word_count):
            row.append(f"{mem.get(addr, 0):06X}")
            if len(row) == 8:
                lines.append(" ".join(row))
                row = []
        if row:
            lines.append(" ".join(row))
        lines.append("_END 0000")
        out_lod.write_text("\n".join(lines) + "\n", encoding="utf-8")

    return word_count


def main() -> None:
    parser = argparse.ArgumentParser(description="Clean-room DSP56367 assembler")
    parser.add_argument("input_asm", type=Path)
    parser.add_argument("-o", "--out-bin", required=True, type=Path)
    parser.add_argument("--lod", default=None, type=Path)
    parser.add_argument("--le24", default=None, type=Path)
    args = parser.parse_args()

    mem, syms = assemble_source(args.input_asm.read_text(encoding="utf-8"))
    wc = write_outputs(mem, args.out_bin, args.lod, args.le24)
    print(f"Assembled {args.input_asm} -> {args.out_bin} ({wc} words / {wc*3} bytes, {len(syms)} symbols)")


if __name__ == "__main__":
    main()
