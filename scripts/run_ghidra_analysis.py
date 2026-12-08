#!/usr/bin/env python3
"""
Automate Ghidra Headless import and disassembly of:
  1. build/stock_dsp_stage1_le24.bin (DSP56300:LE:24:default) -> build/ghidra_out/dsp_stage1.asm
  2. build/stock_dsp_le24.bin        (DSP56300:LE:24:default) -> build/ghidra_out/dsp_stage2.asm
  3. build/stock_rom.bin             (H8:BE:32:H8300)        -> build/ghidra_out/h8s_loader.asm
"""

import argparse
import os
import shutil
import subprocess
from pathlib import Path

DEFAULT_GHIDRA = Path(r"E:\User\Documents\ghidra_12.1.4_PUBLIC\support\analyzeHeadless.bat")


def run_headless(
    headless_bat: Path,
    proj_dir: Path,
    proj_name: str,
    input_bin: Path,
    processor: str,
    script_dir: Path,
    post_script: str,
    script_args: list[str],
) -> None:
    proj_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(headless_bat),
        str(proj_dir),
        proj_name,
        "-import",
        str(input_bin),
        "-overwrite",
        "-processor",
        processor,
        "-scriptPath",
        str(script_dir),
        "-postScript",
        post_script,
        *script_args,
    ]
    print(f"Running Ghidra Headless on {input_bin.name} ({processor})...")
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        print(res.stdout[-4000:])
        print(res.stderr[-4000:])
        raise RuntimeError(f"analyzeHeadless failed (rc={res.returncode}) on {input_bin}")
    # Print any script output lines
    for line in res.stdout.splitlines():
        if "INFO  Dump" in line or "ERROR" in line or "Wrote " in line:
            print(" ", line)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run headless Ghidra analysis for X-Station cleanroom")
    parser.add_argument("--ghidra", type=Path, default=Path(os.environ.get("GHIDRA_HEADLESS", str(DEFAULT_GHIDRA))))
    parser.add_argument("--only", choices=["all", "dsp1", "dsp2", "h8s"], default="all")
    parser.add_argument("--h8s-ranges", nargs="*", default=["00292", "00420", "14700", "15200"])
    args = parser.parse_args()

    root = Path.cwd()
    proj_dir = root / "build" / "ghidra_proj"
    out_dir = root / "build" / "ghidra_out"
    script_dir = root / "scripts" / "ghidra_scripts"
    out_dir.mkdir(parents=True, exist_ok=True)

    if not args.ghidra.exists():
        raise SystemExit(f"Ghidra analyzeHeadless not found at {args.ghidra}")

    if args.only in ("all", "dsp1"):
        run_headless(
            args.ghidra,
            proj_dir,
            "xstation_cleanroom",
            root / "build" / "stock_dsp_stage1_le24.bin",
            "DSP56300:LE:24:default",
            script_dir,
            "DumpDSP56367.java",
            [str(out_dir / "dsp_stage1.asm")],
        )

    if args.only in ("all", "dsp2"):
        run_headless(
            args.ghidra,
            proj_dir,
            "xstation_cleanroom",
            root / "build" / "stock_dsp_le24.bin",
            "DSP56300:LE:24:default",
            script_dir,
            "DumpDSP56367.java",
            [str(out_dir / "dsp_stage2.asm")],
        )

    if args.only in ("all", "h8s"):
        run_headless(
            args.ghidra,
            proj_dir,
            "xstation_cleanroom",
            root / "build" / "stock_rom.bin",
            "H8:BE:32:H8300",
            script_dir,
            "DumpH8SLoader.java",
            [str(out_dir / "h8s_loader.asm"), *args.h8s_ranges],
        )

    print("Ghidra headless dumps complete.")


if __name__ == "__main__":
    main()
