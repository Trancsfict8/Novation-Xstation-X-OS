#!/usr/bin/env python3
"""
Bit-for-bit regression tests for scripts/asm56367.py against stock_dsp.bin.
Verifies parallel ALU + single move, dual X:Y move, conditional ALU (ifcc),
indexed (rN+disp) moves, bit ops, hardware loops, and `include` directives.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import asm56367


def check_exact(cases: list[tuple[str, list[int]]]) -> None:
    for ins_line, expected in cases:
        mem, _, _ = asm56367.assemble_source(f"org P:$0000\n{ins_line}\n")
        got = [mem[i] for i in range(len(expected))]
        assert got == expected, (
            f"MISMATCH for `{ins_line}`: "
            f"got {[f'0x{w:06X}' for w in got]} != expected {[f'0x{w:06X}' for w in expected]}"
        )


def main() -> None:
    # 1. Exact bit-for-bit checks lifted straight from Ghidra disassembly of stock_dsp.bin
    cases = [
        # Parallel ALU + single memory / immediate / register / EA moves
        ("clr a #>$008000,x1", [0x45F413, 0x008000]),
        ("sub x0,a a,y:>$0043", [0x5E7044, 0x000043]),
        ("abs a a,y:(r5)+", [0x5E5D26]),
        ("tfr y0,a y:>$019e,x0", [0x4CF051, 0x00019E]),
        ("mac -y0,x0,a y0,b", [0x20CFD6]),
        ("and x0,a a,b", [0x21CF46]),
        ("asr b (r3)+n3", [0x204B2A]),
        ("sub x0,a a,x:(r1)+n1", [0x564944]),
        ("sub x0,b b,x:(r1)+n1", [0x57494C]),
        ("macr -y0,x0,a y:(r4)+,y1", [0x4FDCD7]),
        ("tfr x0,a a0,x:(r2)+", [0x505A41]),
        ("rol a b,x:(r2)+", [0x575A37]),
        ("move (r0)+n0", [0x204800]),
        ("move (r0)+", [0x205800]),
        # Parallel dual X:Y moves (standalone and with ALU)
        ("move x:(r1)+,x0 y:(r4),a", [0xC29900]),
        ("move x:(r0)+,x0 y:(r4)-,y0", [0xE09800]),
        ("move x:(r0)+,x0 y:(r6)+,y0", [0xF0D800]),
        ("move x:(r0)+,x1 y:(r6)+,y1", [0xF5D800]),
        ("move x0,x:(r0) y0,y:(r4)", [0x800000]),
        ("mpy x1,y0,a x:(r1)-,x0 y:(r4)+,y0", [0xF091E0]),
        ("mac -y0,x0,a x:(r1)-,x0 y:(r4)+,y0", [0xF091D6]),
        ("mpy y1,x1,b x:(r1)-,x0 y:(r4)+,y0", [0xF091F8]),
        ("mac -y0,x0,b x:(r1)-,x0 y:(r4)+,y0", [0xF091DE]),
        # Conditional ALU (ifcc)
        ("add x1,a ifmi", [0x202B60]),
        ("sub x1,a ifpl", [0x202364]),
        ("clr a ifle", [0x202F13]),
        ("tfr x0,a ifcs", [0x202841]),
        ("neg b ifmi", [0x202B3E]),
        ("add y0,a ifcc", [0x202050]),
        ("add y1,b ifcc", [0x202078]),
        ("add x0,a ifcs", [0x202840]),
        ("add x1,b ifcs", [0x202868]),
        # Indexed struct moves (1-word 7-bit short & 2-word 24-bit long)
        ("move x:(r0+$34),x0", [0x02D094]),
        ("move x0,y:(r4+$06)", [0x021CA4]),
        ("move r0,y:(r3+$1cb)", [0x0B7390, 0x0001CB]),
        ("move a,y:(r3+$1ce)", [0x0B738E, 0x0001CE]),
        # Extra ALU, bit ops on EA, indirect jump, rep
        ("max a,b", [0x20001D]),
        ("clb a,b", [0x0C1E01]),
        ("normf b1,a", [0x0C1E26]),
        ("normf a1,b", [0x0C1E25]),
        ("normf x1,a", [0x0C1E2C]),
        ("asr b1,a,a", [0x0C1E66]),
        ("eor x0,a ifcs", [0x202843]),
        ("jmp (r1)", [0x0AE180]),
        ("bclr #$07,x:(r0)", [0x0A6007]),
        ("rep #$07", [0x0607A0]),
        # Barrel-shift MPY and variable ASL (used in exact H8S exp-LUT pitch conversion)
        ("mpy x1,#$0a,b", [0x010AF8]),
        ("mpy x1,#$13,a", [0x0113F0]),
        ("mpy x0,#$0a,b", [0x010AD8]),
        ("asl a1,b,a", [0x0C1E54]),
    ]
    check_exact(cases)
    print(f"PASS: All {len(cases)} parallel/indexed/ALU opcode encodings match stock_dsp.bin bit-for-bit!")

    # 2. Verify against real stock_dsp.bin if present
    stock_path = Path("build/stock_dsp.bin")
    if stock_path.exists():
        stock = stock_path.read_bytes()
        def sw(a: int) -> int:
            return int.from_bytes(stock[a * 3 : a * 3 + 3], "big")

        # Verify P:$044A..$0452 (stock smoother loop with dual move + ifmi/ifpl/ifle!)
        smoother = """
            org P:$044A
            move x:(r1)+,x0 y:(r4),a
            sub x0,a
            add x1,a ifmi
            sub x1,a ifpl
            cmpm x1,a
            clr a ifle
            add x0,a
            nop
            move a,y:(r4)+
        """
        mem, _, _ = asm56367.assemble_source(smoother)
        for addr in range(0x044A, 0x0453):
            assert mem[addr] == sw(addr), f"Smoother mismatch P:${addr:04X}: {mem[addr]:06X} != {sw(addr):06X}"
        print("PASS: Stock smoother loop P:$044A..$0452 matched 100% bit-for-bit!")

    # 3. Verify recursive `include` and per-module P-word reporting
    with tempfile.TemporaryDirectory() as td:
        tdir = Path(td)
        (tdir / "sub.inc").write_text("sub_fn:\n  nop\n  rts\n", encoding="utf-8")
        main_f = tdir / "main.asm"
        main_f.write_text('org P:$0000\njsr >sub_fn\ninclude "sub.inc"\n', encoding="utf-8")
        mem, syms, mods = asm56367.assemble_source(src_path=main_f)
        assert syms["sub_fn"] == 2
        assert len(mods) == 2 and sum(mods.values()) == 4
        print("PASS: Recursive `include` & per-module P-word accounting verified!")


if __name__ == "__main__":
    main()
