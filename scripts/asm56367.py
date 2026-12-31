#!/usr/bin/env python3
"""
Clean-room two-pass Motorola/Freescale DSP56367 (DSP56300) assembler.

Supports:
  - Modular `include "path"` directives with per-file P-word budget reporting
  - Full core / peripheral / memory moves (`move`, `movep`, `movec`, `movem`)
  - Single-word 7-bit and 2-word 24-bit indexed struct moves: `move x:(rN+off), reg`
  - Parallel ALU + single move, ALU + dual X:Y move, ALU + EA update, conditional ALU (`ifcc`)
  - Bit ops & bit branches (`bset`, `bclr`, `bchg`, `btst`, `jset`, `jclr`, `brset`, `brclr`)
  - Hardware loops (`do`, `rep`), branches (`jmp`, `jsr`, `jcc`, `bra`, `bsr`, `bcc`), `rts`, `rti`

Emits:
  - 24-bit big-endian raw binary (.bin) for HI08 boot injection
  - 24-bit little-endian raw binary (_le24.bin) for Ghidra DSP56300:LE:24 verification
  - Motorola .lod ASCII load file (.lod)
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

# ---------------------------------------------------------------------------
# Register & condition encoding tables (Motorola DSP56300 Family Manual)
# ---------------------------------------------------------------------------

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

REG5 = {k: v for k, v in REG6.items() if v < 0x20}
REG4_DATA = {k: v for k, v in REG6.items() if 0x04 <= v <= 0x0F}
CTRL_REGS = {k: v for k, v in REG6.items() if v >= 0x20}

# Dual X:Y parallel move register encodings
XY_X_REGS = {"x0": 0, "x1": 1, "a": 2, "b": 3}
XY_Y_REGS = {"y0": 0, "y1": 1, "a": 2, "b": 3}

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

ALU_JJJ = {
    "x": 0b010, "y": 0b011,
    "x0": 0b100, "y0": 0b101, "x1": 0b110, "y1": 0b111,
}

ALU_JJ_LOGIC = {
    "x0": 0b00, "y0": 0b01, "x1": 0b10, "y1": 0b11,
}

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

ALU_MNEMONICS = {
    "clr", "tst", "abs", "neg", "not", "rnd",
    "asl", "asr", "lsl", "lsr", "rol", "ror",
    "add", "sub", "cmp", "cmpm", "tfr", "or", "eor", "and",
    "mpy", "mpyr", "mac", "macr", "max", "maxm",
}

# ---------------------------------------------------------------------------
# Operand & expression parsers
# ---------------------------------------------------------------------------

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


def parse_xy_ea(tok: str) -> tuple[int, int] | None:
    """Parse 2-bit mm + 3-bit reg EA for dual X:Y parallel move: (rN), (rN)+nN, (rN)-, (rN)+."""
    t = tok.strip().lower()
    m = re.fullmatch(r"\(r([0-7])\)", t)
    if m:
        return 0b00, int(m.group(1))
    m = re.fullmatch(r"\(r([0-7])\)\+n([0-7])", t)
    if m and m.group(1) == m.group(2):
        return 0b01, int(m.group(1))
    m = re.fullmatch(r"\(r([0-7])\)-", t)
    if m:
        return 0b10, int(m.group(1))
    m = re.fullmatch(r"\(r([0-7])\)\+", t)
    if m:
        return 0b11, int(m.group(1))
    return None


def eval_expr(expr: str, symbols: dict[str, int], allow_unresolved: bool = False) -> int:
    s = expr.strip()
    s = re.sub(r"\$([0-9a-fA-F]+)", r"0x\1", s)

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
    return int(eval(s_eval, {"__builtins__": {}}, {}))


def parse_imm(tok: str, symbols: dict[str, int], pass1: bool) -> tuple[str, int]:
    t = tok.strip()
    if not t.startswith("#"):
        raise ValueError(f"Expected immediate starting with '#', got {tok!r}")
    body = t[1:].strip()
    if body.startswith("<"):
        return "short", eval_expr(body[1:], symbols, pass1)
    if body.startswith(">"):
        return "long", eval_expr(body[1:], symbols, pass1)
    return "auto", eval_expr(body, symbols, pass1)


def parse_indexed_mem(tok: str, symbols: dict[str, int], pass1: bool) -> tuple[str, int, int] | None:
    """Parse indexed memory x:(rN+expr) or y:(rN-expr) (excluding (rN+nN))."""
    t = tok.strip()
    if len(t) < 6 or t[1] != ":" or t[0].lower() not in ("x", "y"):
        return None
    space = t[0].lower()
    rest = t[2:].strip()
    m = re.fullmatch(r"\([rR]([0-7])\s*([+-])\s*(.+)\)", rest)
    if not m:
        return None
    rn = int(m.group(1))
    sign = 1 if m.group(2) == "+" else -1
    rhs = m.group(3).strip()
    if re.fullmatch(r"[nN][0-7]", rhs):
        return None  # That's (rN+nN), handled by parse_ea
    disp = sign * eval_expr(rhs, symbols, pass1)
    return space, rn, disp


def parse_mem_operand(tok: str, symbols: dict[str, int], pass1: bool) -> tuple[str, str, int] | None:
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
    # Reject indexed (rN+disp) here so caller handles it explicitly
    if rest.startswith("("):
        return None
    addr = eval_expr(rest, symbols, pass1) & 0xFFFFFF
    if addr >= 0xFFFF80:
        return (space, "io", addr)
    if addr <= 0x3F:
        return (space, "aa", addr)
    return (space, "abs", addr)


def split_operands(s: str) -> list[str]:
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


def split_parallel_clauses(operand_str: str) -> list[str]:
    """
    Split space-separated parallel clauses while preserving commas and parenthesized expressions.
    Example: 'x1,y0,a  x:(r1)-,x0  y:(r4)+,y0' -> ['x1,y0,a', 'x:(r1)-,x0', 'y:(r4)+,y0']
    """
    clauses: list[str] = []
    cur: list[str] = []
    depth = 0
    i = 0
    n = len(operand_str)
    while i < n:
        ch = operand_str[i]
        if ch == "(":
            depth += 1
            cur.append(ch)
        elif ch == ")":
            depth -= 1
            cur.append(ch)
        elif ch.isspace() and depth == 0:
            # Check if whitespace is immediately around a comma (e.g. "x0, a")
            prev_c = cur[-1] if cur else ""
            j = i
            while j < n and operand_str[j].isspace():
                j += 1
            next_c = operand_str[j] if j < n else ""
            if prev_c == "," or next_c == ",":
                i = j
                continue
            if cur:
                clauses.append("".join(cur))
                cur = []
            i = j
            continue
        else:
            cur.append(ch)
        i += 1
    if cur:
        clauses.append("".join(cur))
    return clauses


# ---------------------------------------------------------------------------
# Data ALU & Parallel Move encoders
# ---------------------------------------------------------------------------

def encode_alu_byte(mnemonic: str, ops: list[str]) -> int | None:
    """Return 8-bit Data ALU opcode byte (0x00..0xFF), or None if not a parallel-capable ALU op."""
    m = mnemonic.lower()
    if m == "clr" and len(ops) == 1:
        d = 0 if ops[0].lower() == "a" else 1 if ops[0].lower() == "b" else None
        return (0x13 | (d << 3)) if d is not None else None
    if m == "tst" and len(ops) == 1:
        d = 0 if ops[0].lower() == "a" else 1 if ops[0].lower() == "b" else None
        return (0x03 | (d << 3)) if d is not None else None
    if m == "abs" and len(ops) == 1:
        d = 0 if ops[0].lower() == "a" else 1 if ops[0].lower() == "b" else None
        return (0x26 | (d << 3)) if d is not None else None
    if m == "neg" and len(ops) == 1:
        d = 0 if ops[0].lower() == "a" else 1 if ops[0].lower() == "b" else None
        return (0x36 | (d << 3)) if d is not None else None
    if m == "not" and len(ops) == 1:
        d = 0 if ops[0].lower() == "a" else 1 if ops[0].lower() == "b" else None
        return (0x17 | (d << 3)) if d is not None else None
    if m == "rnd" and len(ops) == 1:
        d = 0 if ops[0].lower() == "a" else 1 if ops[0].lower() == "b" else None
        return (0x11 | (d << 3)) if d is not None else None
    if m in ("asl", "asr", "lsl", "lsr", "rol", "ror") and len(ops) == 1:
        d = 0 if ops[0].lower() == "a" else 1 if ops[0].lower() == "b" else None
        if d is not None:
            base = {"asr": 0x22, "lsr": 0x23, "ror": 0x27, "asl": 0x32, "lsl": 0x33, "rol": 0x37}[m]
            return base | (d << 3)
    if m == "max" and len(ops) == 2 and ops[0].lower() == "a" and ops[1].lower() == "b":
        return 0x1D
    if m == "maxm" and len(ops) == 2 and ops[0].lower() == "a" and ops[1].lower() == "b":
        return 0x15
    if m in ("add", "sub", "cmp", "cmpm", "tfr") and len(ops) == 2:
        src, dst = ops[0].lower(), ops[1].lower()
        if dst in ("a", "b"):
            d = 0 if dst == "a" else 1
            if (src, dst) in (("a", "b"), ("b", "a")):
                code = {"add": 0x10, "sub": 0x14, "cmp": 0x05, "cmpm": 0x07, "tfr": 0x01}[m]
                return code | (d << 3)
            if src in ALU_JJJ:
                jjj = ALU_JJJ[src]
                op_bits = {"add": 0x0, "tfr": 0x1, "sub": 0x4, "cmp": 0x5, "cmpm": 0x7}[m]
                return (jjj << 4) | (d << 3) | op_bits
    if m in ("or", "eor", "and") and len(ops) == 2:
        src, dst = ops[0].lower(), ops[1].lower()
        if src in ALU_JJ_LOGIC and dst in ("a", "b"):
            jj = ALU_JJ_LOGIC[src]
            d = 0 if dst == "a" else 1
            op_bits = {"or": 0x2, "eor": 0x3, "and": 0x6}[m]
            return 0x40 | (jj << 4) | (d << 3) | op_bits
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
            return 0x80 | (qqq << 4) | (d << 3) | (k << 2) | op_bits
    return None


def encode_single_move_word(ops: list[str], symbols: dict[str, int], pass1: bool) -> list[int] | None:
    """
    Encode a single parallel-capable move (with bits[7:0] = 0):
      - EA update: (rN)+, (rN)-, (rN)+nN, (rN)-nN
      - Immediate to reg: #<imm8, reg  or  #>imm24, reg
      - Reg to reg: reg5, reg5
      - Single X or Y memory move: mem, reg5  or  reg5, mem
    """
    if len(ops) == 1:
        ea = parse_ea(ops[0])
        if ea is not None and (ea[0] >> 3) in (0, 1, 2, 3):
            return [0x204000 | (ea[0] << 8)]
        return None
    if len(ops) != 2:
        return None

    op0, op1 = ops[0].strip(), ops[1].strip()
    if op0.startswith("#") and op1.lower() in REG5:
        kind, imm = parse_imm(op0, symbols, pass1)
        r5 = REG5[op1.lower()]
        if kind == "short":
            return [0x200000 | (r5 << 16) | ((imm & 0xFF) << 8)]
        d_hi = (r5 >> 3) & 0x03
        d_lo = r5 & 0x07
        return [0x40F400 | (d_hi << 20) | (d_lo << 16), imm & 0xFFFFFF]

    if op0.lower() in REG5 and op1.lower() in REG5:
        return [0x200000 | (REG5[op0.lower()] << 13) | (REG5[op1.lower()] << 8)]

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
        prefix = 0x400000 | (d_hi << 20) | (s_bit << 19) | (d_lo << 16)
        if kind == "aa":
            return [prefix | (w << 15) | ((val & 0x3F) << 8)]
        if kind == "ea":
            return [prefix | (w << 15) | 0x4000 | ((val & 0x3F) << 8)]
        if kind == "abs":
            return [prefix | (w << 15) | 0x7000, val & 0xFFFFFF]
    return None


def encode_dual_xy_move(clause_x: str, clause_y: str) -> int | None:
    """
    Encode DSP56300 dual X:Y parallel move (bits[23:8], with alu bits[7:0]=0).
    Supports X:(r0..3) paired with Y:(r4..7) or X:(r4..7) paired with Y:(r0..3).
    """
    x_ops = split_operands(clause_x)
    y_ops = split_operands(clause_y)
    if len(x_ops) != 2 or len(y_ops) != 2:
        return None

    # Parse X side
    x0, x1 = x_ops[0].strip().lower(), x_ops[1].strip().lower()
    if x0.startswith("x:") and x1 in XY_X_REGS:
        wx = 1
        x_ea = parse_xy_ea(x0[2:])
        ee = XY_X_REGS[x1]
    elif x1.startswith("x:") and x0 in XY_X_REGS:
        wx = 0
        x_ea = parse_xy_ea(x1[2:])
        ee = XY_X_REGS[x0]
    else:
        return None

    # Parse Y side
    y0, y1 = y_ops[0].strip().lower(), y_ops[1].strip().lower()
    if y0.startswith("y:") and y1 in XY_Y_REGS:
        wy = 1
        y_ea = parse_xy_ea(y0[2:])
        ff = XY_Y_REGS[y1]
    elif y1.startswith("y:") and y0 in XY_Y_REGS:
        wy = 0
        y_ea = parse_xy_ea(y1[2:])
        ff = XY_Y_REGS[y0]
    else:
        return None

    if x_ea is None or y_ea is None:
        return None

    mm_x, rx = x_ea
    mm_y, ry = y_ea
    # X and Y must use opposite address register banks (r0..3 vs r4..7)
    if (rx < 4) == (ry < 4):
        raise ValueError(f"Dual X:Y move requires opposite Rn banks (r0..3 vs r4..7), got r{rx} and r{ry}")
    yy = ry & 0x3

    return (
        0x800000
        | (wy << 22)
        | (mm_y << 20)
        | (ee << 18)
        | (ff << 16)
        | (wx << 15)
        | (yy << 13)
        | (mm_x << 11)
        | (rx << 8)
    )


# ---------------------------------------------------------------------------
# Main instruction encoder
# ---------------------------------------------------------------------------

def assemble_instruction(
    pc: int,
    mnemonic: str,
    operand_str: str,
    symbols: dict[str, int],
    pass1: bool,
) -> list[int]:
    m = mnemonic.lower()
    clauses = split_parallel_clauses(operand_str) if operand_str else []
    ops = split_operands(operand_str) if operand_str else []

    # --- 0-operand & simple core instructions ---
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
    if m == "clb" and len(ops) == 2:
        s = 0 if ops[0].lower() == "a" else 1
        d = 0 if ops[1].lower() == "a" else 1
        return [0x0C1E00 | (s << 1) | d]
    if m == "normf" and len(ops) == 2:
        # Verified against Ghidra dsp56300.sinc ACT3 & stock_dsp.bin:
        #   P:$04AE: normf b1,a -> 0C1E26 (b1=3, d=0)
        #   P:$0CF0: normf a1,b -> 0C1E25 (a1=2, d=1)
        act3_map = {"a1": 2, "b1": 3, "x0": 4, "y0": 5, "x1": 6, "y1": 7}
        if ops[0].lower() in act3_map and ops[1].lower() in ("a", "b"):
            d = 0 if ops[1].lower() == "a" else 1
            return [0x0C1E20 | (act3_map[ops[0].lower()] << 1) | d]

    # --- ANDI / ORI #xx, mr/ccr/omr ---
    if m in ("andi", "ori") and len(ops) == 2:
        _, imm = parse_imm(ops[0], symbols, pass1)
        ee = {"mr": 0, "ccr": 1, "omr": 2, "eom": 3}[ops[1].lower()]
        base = 0x0000B8 if m == "andi" else 0x0000F8
        return [base | ((imm & 0xFF) << 8) | ee]

    # --- JMP / JSR / Jcc ---
    if m in ("jmp", "jsr") and len(ops) == 1:
        t = ops[0].strip()
        if t.startswith("(") and t.endswith(")"):
            # Indirect jmp/jsr (rN): verified P:$094F: jmp (r1) -> 0AE180 (0AE080 | (rN<<8)!)
            ea = parse_ea(t)
            if ea is not None and (ea[0] >> 3) == 4:  # (rN)
                rn = ea[0] & 7
                return [(0x0AE080 if m == "jmp" else 0x0BE080) | (rn << 8)]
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

    # --- BRA / BSR / Bcc ---
    if m in ("bra", "bsr") and len(ops) == 1:
        t = ops[0].strip().lstrip(">")
        rel = (eval_expr(t, symbols, pass1) - pc) & 0xFFFFFF
        return [0x0D10C0 if m == "bra" else 0x0D1080, rel]

    if m.startswith("b") and m[1:] in COND_CODES and len(ops) == 1:
        cc = COND_CODES[m[1:]]
        t = ops[0].strip().lstrip(">")
        rel = (eval_expr(t, symbols, pass1) - pc) & 0xFFFFFF
        return [0x0D1040 | cc, rel]

    # --- BSET / BCLR / BCHG / BTST ---
    if m in ("bset", "bclr", "bchg", "btst") and len(ops) == 2:
        _, bit = parse_imm(ops[0], symbols, pass1)
        if not (0 <= bit <= 23):
            raise ValueError(f"Bit number out of range: {bit}")
        dst_s = ops[1].strip().lower()
        if dst_s in REG6:
            reg = REG6[dst_s]
            base = {"bclr": 0x0AC040, "bset": 0x0AC060, "bchg": 0x0BC040, "btst": 0x0BC060}[m]
            return [base | (reg << 8) | bit]
        mem = parse_mem_operand(ops[1], symbols, pass1)
        if mem is not None:
            space, kind, addr = mem
            s_bit = 1 if space == "y" else 0
            op5 = 0x20 if m in ("bset", "btst") else 0x00
            if kind == "io":
                if 0xFFFFC0 <= addr <= 0xFFFFFF:
                    pp = addr - 0xFFFFC0
                    top = 0x0A8000 if m in ("bclr", "bset") else 0x0B8000
                    return [top | (pp << 8) | (s_bit << 6) | op5 | bit]
                if 0xFFFF80 <= addr <= 0xFFFFBF:
                    qq = addr - 0xFFFF80
                    top = 0x010000 if m in ("bclr", "bset") else 0x018000
                    return [top | (qq << 8) | (s_bit << 6) | op5 | bit]
                raise ValueError(f"I/O address out of range: 0x{addr:06X}")
            if kind == "aa":
                top = 0x0A0000 if m in ("bclr", "bset") else 0x0B0000
                return [top | ((addr & 0x3F) << 8) | (s_bit << 6) | op5 | bit]
            if kind == "ea":
                # Verified P:$0959: bclr #0x7, x:(r0) -> 0A6007 (ea=(r0)=0x20 -> 0A4000 | (0x20<<8) | 0 | 7 = 0A6007!)
                top = 0x0A4000 if m in ("bclr", "bset") else 0x0B4000
                return [top | (addr << 8) | (s_bit << 6) | op5 | bit]

    # --- JCLR / JSET ---
    if m in ("jclr", "jset") and len(ops) == 3:
        _, bit = parse_imm(ops[0], symbols, pass1)
        target = eval_expr(ops[2].lstrip(">"), symbols, pass1) & 0xFFFFFF
        op5 = 0x20 if m == "jset" else 0x00
        src_s = ops[1].strip().lower()
        if src_s in REG6:
            return [0x0AC000 | (REG6[src_s] << 8) | op5 | bit, target]
        mem = parse_mem_operand(ops[1], symbols, pass1)
        if mem is not None:
            space, kind, addr = mem
            s_bit = 1 if space == "y" else 0
            if kind == "io" and 0xFFFFC0 <= addr <= 0xFFFFFF:
                return [0x0A8080 | ((addr - 0xFFFFC0) << 8) | (s_bit << 6) | op5 | bit, target]
            if kind == "io" and 0xFFFF80 <= addr <= 0xFFFFBF:
                return [0x018080 | ((addr - 0xFFFF80) << 8) | (s_bit << 6) | op5 | bit, target]
            if kind == "aa":
                return [0x0A0080 | ((addr & 0x3F) << 8) | (s_bit << 6) | op5 | bit, target]
            if kind == "ea":
                return [0x0A4080 | (addr << 8) | (s_bit << 6) | op5 | bit, target]

    # --- BRCLR / BRSET ---
    if m in ("brclr", "brset") and len(ops) == 3:
        _, bit = parse_imm(ops[0], symbols, pass1)
        rel = (eval_expr(ops[2].lstrip(">"), symbols, pass1) - pc) & 0xFFFFFF
        op5 = 0x20 if m == "brset" else 0x00
        src_s = ops[1].strip().lower()
        if src_s in REG6:
            return [0x0CC080 | (REG6[src_s] << 8) | op5 | bit, rel]

    # --- DO & REP ---
    if m == "do" and len(ops) == 2:
        la_target = (eval_expr(ops[1], symbols, pass1) - 1) & 0xFFFFFF
        if ops[0].startswith("#"):
            _, cnt = parse_imm(ops[0], symbols, pass1)
            if not (0 <= cnt <= 0xFFF):
                raise ValueError(f"DO immediate count out of 12-bit range: {cnt}")
            return [0x060080 | ((cnt & 0xFF) << 8) | ((cnt >> 8) & 0x0F), la_target]
        src_s = ops[0].strip().lower()
        if src_s in REG6:
            return [0x06C000 | (REG6[src_s] << 8), la_target]

    if m == "rep" and len(ops) == 1:
        if ops[0].startswith("#"):
            _, cnt = parse_imm(ops[0], symbols, pass1)
            if not (0 <= cnt <= 0xFFF):
                raise ValueError(f"REP immediate count out of 12-bit range: {cnt}")
            return [0x0600A0 | ((cnt & 0xFF) << 8) | ((cnt >> 8) & 0x0F)]
        src_s = ops[0].strip().lower()
        if src_s in REG6:
            return [0x06C020 | (REG6[src_s] << 8)]

    # --- MOVEM ---
    if m == "movem" and len(ops) == 2:
        op0, op1 = ops[0].strip(), ops[1].strip()
        if op0.lower().startswith("p:") and op1.lower() in REG6:
            ea = parse_ea(op0[2:])
            if ea is not None:
                return [0x07C080 | (ea[0] << 8) | REG6[op1.lower()]]
        if op1.lower().startswith("p:") and op0.lower() in REG6:
            ea = parse_ea(op1[2:])
            if ea is not None:
                return [0x074080 | (ea[0] << 8) | REG6[op0.lower()]]

    # --- MOVEP ---
    if m == "movep" and len(ops) == 2:
        op0, op1 = ops[0].strip(), ops[1].strip()
        if op0.startswith("#"):
            _, imm = parse_imm(op0, symbols, pass1)
            mem = parse_mem_operand(op1, symbols, pass1)
            assert mem is not None and mem[1] == "io"
            space, _, addr = mem
            s_bit = 1 if space == "y" else 0
            if 0xFFFFC0 <= addr <= 0xFFFFFF:
                return [(0x08F480 if s_bit == 0 else 0x09F480) | (addr - 0xFFFFC0), imm & 0xFFFFFF]
            if 0xFFFF80 <= addr <= 0xFFFFBF:
                return [(0x07F400 if s_bit == 0 else 0x07B480) | (addr - 0xFFFF80), imm & 0xFFFFFF]
            raise ValueError(f"MOVEP I/O addr out of range: 0x{addr:06X}")
        mem0 = parse_mem_operand(op0, symbols, pass1)
        if mem0 is not None and op1.lower() in REG6:
            space, kind, addr = mem0
            assert kind == "io"
            reg = REG6[op1.lower()]
            s_bit = 1 if space == "y" else 0
            if 0xFFFFC0 <= addr <= 0xFFFFFF:
                return [(0x084000 if s_bit == 0 else 0x094000) | (reg << 8) | (addr - 0xFFFFC0)]
            if s_bit == 0 and 0xFFFF80 <= addr <= 0xFFFF9F:
                return [0x044080 | (reg << 8) | (addr - 0xFFFF80)]
            raise ValueError(
                f"MOVEP {space}:<<0x{addr:06X}, {op1} has no 1-word DSP56367 encoding "
                f"(only X:$FFFF80..$FFFF9F or X/Y:$FFFFC0..$FFFFFF); use 'move {space}:>addr, reg'"
            )
        mem1 = parse_mem_operand(op1, symbols, pass1)
        if mem1 is not None and op0.lower() in REG6:
            space, kind, addr = mem1
            assert kind == "io"
            reg = REG6[op0.lower()]
            s_bit = 1 if space == "y" else 0
            if 0xFFFFC0 <= addr <= 0xFFFFFF:
                return [(0x08C000 if s_bit == 0 else 0x09C000) | (reg << 8) | (addr - 0xFFFFC0)]
            if s_bit == 0 and 0xFFFF80 <= addr <= 0xFFFF9F:
                return [0x04C080 | (reg << 8) | (addr - 0xFFFF80)]
            raise ValueError(
                f"MOVEP {op0}, {space}:<<0x{addr:06X} has no 1-word DSP56367 encoding "
                f"(only X:$FFFF80..$FFFF9F or X/Y:$FFFFC0..$FFFFFF); use 'movep #>imm' or 'move reg, {space}:>addr'"
            )

    # --- MOVEC ---
    if m == "movec" and len(ops) == 2:
        op0, op1 = ops[0].strip(), ops[1].strip()
        if op0.startswith("#") and op1.lower() in CTRL_REGS:
            kind, imm = parse_imm(op0, symbols, pass1)
            creg = CTRL_REGS[op1.lower()] & 0x1F
            if kind == "short" or (kind == "auto" and 0 <= imm <= 0xFF):
                return [0x0500A0 | ((imm & 0xFF) << 8) | creg]
            return [0x05F420 | creg, imm & 0xFFFFFF]
        if op0.lower() in REG6 and op1.lower() in REG6:
            r0, r1 = REG6[op0.lower()], REG6[op1.lower()]
            if op0.lower() in CTRL_REGS:
                return [0x0440A0 | (r1 << 8) | (r0 & 0x1F)]
            if op1.lower() in CTRL_REGS:
                return [0x04C0A0 | (r0 << 8) | (r1 & 0x1F)]
        mem0 = parse_mem_operand(op0, symbols, pass1)
        if mem0 is not None and op1.lower() in CTRL_REGS:
            space, kind, val = mem0
            creg = CTRL_REGS[op1.lower()] & 0x1F
            s_bit = 1 if space == "y" else 0
            if kind == "aa":
                return [0x058020 | (s_bit << 6) | ((val & 0x3F) << 8) | creg]
            if kind == "ea":
                return [0x05C020 | (s_bit << 6) | (val << 8) | creg]
        mem1 = parse_mem_operand(op1, symbols, pass1)
        if mem1 is not None and op0.lower() in CTRL_REGS:
            space, kind, val = mem1
            creg = CTRL_REGS[op0.lower()] & 0x1F
            s_bit = 1 if space == "y" else 0
            if kind == "ea":
                return [0x054020 | (s_bit << 6) | (val << 8) | creg]

    # --- Immediate Data ALU: ADD/SUB/CMP/AND/OR/EOR #imm, a/b ---
    if m in ("add", "sub", "cmp", "and", "or", "eor") and len(ops) == 2 and ops[0].startswith("#"):
        kind, imm = parse_imm(ops[0], symbols, pass1)
        dst = ops[1].lower()
        assert dst in ("a", "b")
        d = 0 if dst == "a" else 1
        op_code = {"add": 0, "or": 2, "eor": 3, "sub": 4, "cmp": 5, "and": 6}[m]
        if kind == "short" or (kind == "auto" and 0 <= imm <= 0x3F):
            return [0x014080 | ((imm & 0x3F) << 8) | (d << 3) | op_code]
        return [0x0140C0 | (d << 3) | op_code, imm & 0xFFFFFF]

    # --- Multi-bit Immediate Shifts ---
    if m in ("lsl", "lsr") and len(ops) == 2 and ops[0].startswith("#"):
        _, sh = parse_imm(ops[0], symbols, pass1)
        d = 0 if ops[1].lower() == "a" else 1
        base = 0x0C1E80 if m == "lsl" else 0x0C1EC0
        return [base | ((sh & 0x1F) << 1) | d]

    if m in ("asl", "asr") and len(ops) == 3 and ops[0].startswith("#"):
        _, sh = parse_imm(ops[0], symbols, pass1)
        s = 0 if ops[1].lower() == "a" else 1
        d = 0 if ops[2].lower() == "a" else 1
        base = 0x0C1D00 if m == "asl" else 0x0C1C00
        return [base | (s << 7) | ((sh & 0x3F) << 1) | d]

    # Variable register shift: asl/asr reg, s, d  (e.g., asl a1, b, a -> 0C1E54)
    if m in ("asl", "asr") and len(ops) == 3 and not ops[0].startswith("#"):
        act3_map = {"a1": 2, "b1": 3, "x0": 4, "y0": 5, "x1": 6, "y1": 7}
        r0 = ops[0].lower()
        if r0 in act3_map and ops[1].lower() in ("a", "b") and ops[2].lower() in ("a", "b"):
            s = 0 if ops[1].lower() == "a" else 1
            d = 0 if ops[2].lower() == "a" else 1
            base = 0x0C1E40 if m == "asl" else 0x0C1E60
            return [base | (s << 4) | (act3_map[r0] << 1) | d]

    # MPY by immediate power-of-2 shift: mpy s, #n, d (e.g., mpy x1, #0xa, b -> 010AF8)
    if m == "mpy" and len(ops) == 3 and ops[1].startswith("#"):
        s_raw = ops[0].strip().lower()
        neg = 0
        if s_raw.startswith("-"):
            neg = 1
            s_raw = s_raw[1:].strip()
        qq2_map = {"y0": 0, "x0": 1, "y1": 2, "x1": 3}
        if s_raw in qq2_map and ops[2].lower() in ("a", "b"):
            _, sh = parse_imm(ops[1], symbols, pass1)
            d = 0 if ops[2].lower() == "a" else 1
            return [0x0100C0 | ((sh & 0x1F) << 8) | (qq2_map[s_raw] << 4) | (d << 3) | (neg << 2)]

    # --- MOVE (including dual X:Y, indexed (rN+disp), and single moves) ---
    if m == "move":
        # Dual X:Y move: `move x:(r0)+,x0 y:(r4)+,y0`
        if len(clauses) == 2:
            dual = encode_dual_xy_move(clauses[0], clauses[1])
            if dual is not None:
                return [dual]
        # Indexed offset move: `move x:(rN+disp), reg` or `move reg, y:(rN+disp)`
        if len(clauses) == 1 and len(ops) == 2:
            idx0 = parse_indexed_mem(ops[0], symbols, pass1)
            idx1 = parse_indexed_mem(ops[1], symbols, pass1)
            if (idx0 is not None and ops[1].lower() in REG6) or (idx1 is not None and ops[0].lower() in REG6):
                if idx0 is not None:
                    w = 1
                    space, rn, disp = idx0
                    rname = ops[1].lower()
                else:
                    w = 0
                    space, rn, disp = idx1
                    rname = ops[0].lower()
                s_bit = 1 if space == "y" else 0
                # Use 1-word short 7-bit signed displacement when reg in x0..b and -64 <= disp <= 63
                # (Wait: deterministic size across pass 1 & pass 2 because disp is a constant EQU!)
                if rname in REG4_DATA and -64 <= disp <= 63:
                    d7 = disp & 0x7F
                    return [
                        0x020000
                        | ((d7 >> 1) << 11)
                        | (rn << 8)
                        | 0x80
                        | ((d7 & 1) << 6)
                        | (s_bit << 5)
                        | (w << 4)
                        | REG4_DATA[rname]
                    ]
                # 2-word 24-bit signed offset for any REG6 or wide offset
                top = 0x0B7000 if s_bit else 0x0A7000
                return [top | (rn << 8) | 0x80 | (w << 6) | REG6[rname], disp & 0xFFFFFF]

        # Standard single move (imm / reg-reg / X or Y mem / EA update)
        if len(clauses) == 1:
            mv = encode_single_move_word(ops, symbols, pass1)
            if mv is not None:
                return mv

    # --- Data ALU (standalone, conditional `ifcc`, or with parallel single / dual X:Y move) ---
    if m in ALU_MNEMONICS and clauses:
        alu_ops = split_operands(clauses[0])
        alu_byte = encode_alu_byte(m, alu_ops)
        if alu_byte is not None:
            if len(clauses) == 1:
                return [0x200000 | alu_byte]
            # Conditional ALU: `add x1,a ifmi` or `add x1,a ifmi.u`
            if len(clauses) == 2 and clauses[1].lower().startswith("if"):
                cond_tok = clauses[1].lower()[2:]
                upd = False
                if cond_tok.endswith(".u"):
                    upd = True
                    cond_tok = cond_tok[:-2]
                if cond_tok in COND_CODES:
                    base = 0x203000 if upd else 0x202000
                    return [base | (COND_CODES[cond_tok] << 8) | alu_byte]
            # ALU + single parallel move
            if len(clauses) == 2:
                mv = encode_single_move_word(split_operands(clauses[1]), symbols, pass1)
                if mv is not None:
                    mv[0] |= alu_byte
                    return mv
            # ALU + dual X:Y parallel move
            if len(clauses) == 3:
                dual = encode_dual_xy_move(clauses[1], clauses[2])
                if dual is not None:
                    return [dual | alu_byte]

    raise ValueError(f"Unsupported instruction: {mnemonic} {operand_str}")


# ---------------------------------------------------------------------------
# Preprocessor (`include`) & two-pass assembler
# ---------------------------------------------------------------------------

def load_source_lines(
    src_path: Path | None,
    src_text: str | None = None,
    _seen: tuple[Path, ...] = (),
) -> list[tuple[str, int, str]]:
    """Expand `include "path"` directives recursively into (filename, lineno, line_text) tuples."""
    if src_text is None:
        assert src_path is not None
        resolved = src_path.resolve()
        if resolved in _seen:
            raise ValueError(f"Circular include detected: {resolved}")
        _seen = _seen + (resolved,)
        src_text = resolved.read_text(encoding="utf-8")
        label_name = src_path.as_posix()
        base_dir = resolved.parent
    else:
        label_name = src_path.as_posix() if src_path is not None else "<string>"
        base_dir = src_path.resolve().parent if src_path is not None else Path.cwd()

    out: list[tuple[str, int, str]] = []
    for lineno, raw in enumerate(src_text.splitlines(), 1):
        code = raw.split(";", 1)[0].strip()
        m_inc = re.match(r'^include\s+["\']([^"\']+)["\']\s*$', code, re.I)
        if m_inc:
            inc_path = (base_dir / m_inc.group(1))
            if not inc_path.exists():
                raise FileNotFoundError(f"{label_name}:{lineno}: included file not found: {inc_path}")
            out.extend(load_source_lines(inc_path, None, _seen))
        else:
            out.append((label_name, lineno, raw))
    return out


def assemble_source(
    src_text: str | None = None,
    src_path: Path | None = None,
) -> tuple[dict[int, int], dict[str, int], dict[str, int]]:
    """
    Two-pass assembly of DSP56367 source (with `include` support).
    Returns (addr->word24 dict, symbols dict, module_word_counts dict).
    """
    lines = load_source_lines(src_path, src_text)
    parsed: list[tuple[str, int, str, str, str]] = []  # (file, lineno, kind, a, b)
    symbols: dict[str, int] = {}

    for fname, lineno, raw in lines:
        line = raw.split(";", 1)[0].strip()
        if not line:
            continue

        m_equ = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s+equ\s+(.+)$", line, re.I)
        if m_equ:
            parsed.append((fname, lineno, "equ", m_equ.group(1).lower(), m_equ.group(2).strip()))
            continue

        while True:
            m_lbl = re.match(r"^([A-Za-z_][A-Za-z0-9_]*):\s*(.*)$", line)
            if not m_lbl:
                break
            parsed.append((fname, lineno, "label", m_lbl.group(1).lower(), ""))
            line = m_lbl.group(2).strip()
            if not line:
                break
        if not line:
            continue

        parts = line.split(None, 1)
        mnem = parts[0].lower()
        rest = parts[1].strip() if len(parts) > 1 else ""
        if mnem in ("org", "dc", "ds"):
            parsed.append((fname, lineno, mnem, rest, ""))
        else:
            parsed.append((fname, lineno, "ins", mnem, rest))

    # Pass 1: collect symbols & instruction sizes
    pc = 0
    for fname, lineno, kind, a, b in parsed:
        if kind == "equ":
            symbols[a] = eval_expr(b, symbols, allow_unresolved=False)
        elif kind == "label":
            if a in symbols:
                raise ValueError(f"{fname}:{lineno}: duplicate label {a!r}")
            symbols[a] = pc
        elif kind == "org":
            s = a[2:] if a.lower().startswith("p:") else a
            pc = eval_expr(s, symbols, allow_unresolved=False)
        elif kind == "dc":
            pc += len(split_operands(a))
        elif kind == "ds":
            pc += eval_expr(a, symbols, allow_unresolved=False)
        elif kind == "ins":
            try:
                words = assemble_instruction(pc, a, b, symbols, pass1=True)
            except Exception as e:
                raise ValueError(f"{fname}:{lineno} (P:${pc:04X}): {a} {b} -> {e}") from e
            pc += len(words)

    # Pass 2: emit exact 24-bit words & track per-module P-word usage
    mem: dict[int, int] = {}
    mod_words: dict[str, int] = {}
    pc = 0
    for fname, lineno, kind, a, b in parsed:
        if kind in ("equ", "label"):
            continue
        if kind == "org":
            s = a[2:] if a.lower().startswith("p:") else a
            pc = eval_expr(s, symbols, allow_unresolved=False)
        elif kind == "dc":
            items = split_operands(a)
            for item in items:
                val = eval_expr(item, symbols, allow_unresolved=False) & 0xFFFFFF
                mem[pc] = val
                pc += 1
            mod_words[fname] = mod_words.get(fname, 0) + len(items)
        elif kind == "ds":
            cnt = eval_expr(a, symbols, allow_unresolved=False)
            for _ in range(cnt):
                mem[pc] = 0
                pc += 1
            mod_words[fname] = mod_words.get(fname, 0) + cnt
        elif kind == "ins":
            try:
                words = assemble_instruction(pc, a, b, symbols, pass1=False)
            except Exception as e:
                raise ValueError(f"{fname}:{lineno} (P:${pc:04X}): {a} {b} -> {e}") from e
            for w in words:
                if pc in mem:
                    raise ValueError(f"{fname}:{lineno}: overlapping P-memory at P:${pc:04X}")
                mem[pc] = w & 0xFFFFFF
                pc += 1
            mod_words[fname] = mod_words.get(fname, 0) + len(words)

    return mem, symbols, mod_words


# Stock DSP56367 OMR (MS=1, MSW[1:0]=10, CE=0) contiguous lower internal P-RAM ceiling: P:$0000..$0FFF (4,096w)
DSP_PRAM_LOWER_MAX_WORDS = 0x1000


def write_outputs(mem: dict[int, int], out_bin: Path, out_lod: Path | None = None, out_le24: Path | None = None) -> int:
    if not mem:
        raise ValueError("Assembled image is empty")
    min_addr = min(mem)
    max_addr = max(mem)
    if min_addr != 0:
        raise ValueError(f"Expected image to start at P:$0000, got P:${min_addr:04X}")
    word_count = max_addr + 1
    if word_count > DSP_PRAM_LOWER_MAX_WORDS:
        raise ValueError(
            f"Assembled image ({word_count} words, max P:${max_addr:04X}) exceeds contiguous lower "
            f"internal P-RAM ceiling P:$0FFF ({DSP_PRAM_LOWER_MAX_WORDS} words)"
        )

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

    mem, syms, mod_words = assemble_source(src_path=args.input_asm)
    wc = write_outputs(mem, args.out_bin, args.lod, args.le24)
    print(f"Assembled {args.input_asm} -> {args.out_bin} ({wc} words / {wc*3} bytes, {len(syms)} symbols)")
    for mod, cnt in mod_words.items():
        print(f"  module {mod}: {cnt} P-words")


if __name__ == "__main__":
    main()
