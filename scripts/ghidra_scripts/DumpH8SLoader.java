// Ghidra headless post-script to disassemble H8S/2320 firmware regions
// @category Cleanroom

import java.io.File;
import java.io.PrintWriter;

import ghidra.app.cmd.disassemble.DisassembleCommand;
import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.*;
import ghidra.program.model.listing.*;
import ghidra.program.model.mem.*;

public class DumpH8SLoader extends GhidraScript {

    @Override
    protected void run() throws Exception {
        String[] args = getScriptArgs();
        if (args.length < 1) {
            printerr("Usage: DumpH8SLoader.java <output_asm_path> [startHex endHex ...]");
            return;
        }
        File outFile = new File(args[0]);
        outFile.getParentFile().mkdirs();

        AddressSpace space = currentProgram.getAddressFactory().getDefaultAddressSpace();
        Listing listing = currentProgram.getListing();
        Memory mem = currentProgram.getMemory();

        // Default ranges: bootloader reset (0x0292..0x0400) + DSP loader/HI08 area (0x14000..0x15000)
        long[][] ranges;
        if (args.length >= 3 && (args.length - 1) % 2 == 0) {
            int n = (args.length - 1) / 2;
            ranges = new long[n][2];
            for (int i = 0; i < n; i++) {
                ranges[i][0] = Long.parseLong(args[1 + 2 * i], 16);
                ranges[i][1] = Long.parseLong(args[2 + 2 * i], 16);
            }
        } else {
            ranges = new long[][] {
                { 0x00292, 0x00400 },
                { 0x14800, 0x15000 }
            };
        }

        try (PrintWriter pw = new PrintWriter(outFile, "UTF-8")) {
            for (long[] r : ranges) {
                pw.printf("; === Range 0x%05X .. 0x%05X ===%n", r[0], r[1]);
                for (long off = r[0]; off < r[1]; off += 2) {
                    Address a = space.getAddress(off);
                    if (listing.getInstructionContaining(a) == null) {
                        new DisassembleCommand(a, null, true).applyTo(currentProgram, monitor);
                    }
                }
                long off = r[0];
                while (off < r[1]) {
                    Address a = space.getAddress(off);
                    Instruction ins = listing.getInstructionAt(a);
                    if (ins != null) {
                        byte[] bytes = ins.getBytes();
                        StringBuilder hx = new StringBuilder();
                        for (byte b : bytes) hx.append(String.format("%02X ", b & 0xFF));
                        pw.printf("0x%05X  %-24s  %s%n", off, hx.toString().trim(), ins.toString());
                        off += bytes.length;
                    } else {
                        int b0 = mem.getByte(a) & 0xFF;
                        pw.printf("0x%05X  %02X                        db 0x%02X%n", off, b0, b0);
                        off += 1;
                    }
                }
                pw.println();
            }
        }
        println("Wrote H8S disassembly to " + outFile.getAbsolutePath());
    }
}
