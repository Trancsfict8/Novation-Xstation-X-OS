// Ghidra headless post-script to disassemble and dump DSP56367 firmware
// @category Cleanroom

import java.io.File;
import java.io.PrintWriter;
import java.util.*;

import ghidra.app.cmd.disassemble.DisassembleCommand;
import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.*;
import ghidra.program.model.listing.*;
import ghidra.program.model.mem.*;

public class DumpDSP56367 extends GhidraScript {

    @Override
    protected void run() throws Exception {
        String[] args = getScriptArgs();
        if (args.length < 1) {
            printerr("Usage: DumpDSP56367.java <output_asm_path>");
            return;
        }
        File outFile = new File(args[0]);
        outFile.getParentFile().mkdirs();

        Memory mem = currentProgram.getMemory();
        AddressSpace pSpace = currentProgram.getAddressFactory().getDefaultAddressSpace();
        MemoryBlock block = mem.getBlocks()[0];
        long startOff = block.getStart().getAddressableWordOffset();
        long endOff = block.getEnd().getAddressableWordOffset();

        // Seed disassembly at reset vector and all standard DSP56367 interrupt vectors (even word addresses 0x00..0xFE)
        // Only seed non-zero words or vector table entries
        for (long w = startOff; w <= Math.min(endOff, 0xFE); w += 2) {
            Address addr = pSpace.getAddress(w, true);
            int wordVal = readWord24LE(mem, addr);
            if (wordVal != 0 || w == 0) {
                DisassembleCommand cmd = new DisassembleCommand(addr, null, true);
                cmd.applyTo(currentProgram, monitor);
            }
        }

        // Sweep remaining un-disassembled regions (skip pure zero padding runs >= 4 words)
        Listing listing = currentProgram.getListing();
        for (long w = startOff; w <= endOff; w++) {
            Address addr = pSpace.getAddress(w, true);
            if (listing.getInstructionAt(addr) == null && listing.getInstructionContaining(addr) == null) {
                int wordVal = readWord24LE(mem, addr);
                if (wordVal != 0) {
                    DisassembleCommand cmd = new DisassembleCommand(addr, null, true);
                    cmd.applyTo(currentProgram, monitor);
                }
            }
        }

        try (PrintWriter pw = new PrintWriter(outFile, "UTF-8")) {
            pw.printf("; Program: %s (%s)%n", currentProgram.getName(), currentProgram.getLanguageID());
            pw.printf("; Range: P:$%04X .. P:$%04X (%d words)%n%n", startOff, endOff, (endOff - startOff + 1));

            long w = startOff;
            while (w <= endOff) {
                Address addr = pSpace.getAddress(w, true);
                Instruction ins = listing.getInstructionAt(addr);
                if (ins != null) {
                    int nWords = ins.getLength() / 3;
                    StringBuilder hexWords = new StringBuilder();
                    for (int k = 0; k < nWords; k++) {
                        int val = readWord24LE(mem, pSpace.getAddress(w + k, true));
                        if (k > 0) hexWords.append(' ');
                        hexWords.append(String.format("%06X", val));
                    }
                    pw.printf("P:$%04X  %-15s  %s%n", w, hexWords.toString(), ins.toString());
                    w += nWords;
                } else {
                    int val = readWord24LE(mem, addr);
                    pw.printf("P:$%04X  %06X           dc $%06X%n", w, val, val);
                    w += 1;
                }
            }
        }
        println("Wrote DSP56367 disassembly to " + outFile.getAbsolutePath());
    }

    private int readWord24LE(Memory mem, Address addr) throws MemoryAccessException {
        byte[] b = new byte[3];
        mem.getBytes(addr, b);
        return (b[0] & 0xFF) | ((b[1] & 0xFF) << 8) | ((b[2] & 0xFF) << 16);
    }
}
