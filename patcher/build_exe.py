#!/usr/bin/env python3
"""
Build a self-contained single-file Windows executable (--onefile --windowed) for
the Novation X-Station X-OS Firmware Patcher & MIDI Flasher using PyInstaller.

Bundles ONLY 100% clean-room assets:
  - VERSION
  - config/lcd_overrides.json
  - src/main.asm + src/inc/*.inc
  - patcher/ + scripts/ Python modules

Output:
  patcher/dist/X-Station-XOS-Patcher_v<VERSION>.exe
All PyInstaller build clutter (.spec, work files) stays inside patcher/build/ (git-ignored).
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

PATCHER_DIR = Path(__file__).resolve().parent
CLEANROOM_ROOT = PATCHER_DIR.parent
SCRIPTS_DIR = CLEANROOM_ROOT / "scripts"


def main() -> None:
    version_file = CLEANROOM_ROOT / "VERSION"
    ver_str = version_file.read_text(encoding="utf-8").strip()
    exe_name = f"X-Station-XOS-Patcher_v{ver_str}"

    dist_dir = PATCHER_DIR / "dist"
    work_dir = PATCHER_DIR / "build"
    dist_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    # Verify required clean-room inputs exist before invoking PyInstaller
    required = [
        version_file,
        CLEANROOM_ROOT / "config" / "lcd_overrides.json",
        CLEANROOM_ROOT / "src" / "main.asm",
        CLEANROOM_ROOT / "src" / "inc",
        PATCHER_DIR / "xos_patcher.py",
        PATCHER_DIR / "midi_sysex.py",
    ]
    for p in required:
        if not p.exists():
            raise SystemExit(f"ERROR: Missing required clean-room file/directory: {p}")

    sep = ";" if os.name == "nt" else ":"
    add_data = [
        f"{version_file}{sep}.",
        f"{CLEANROOM_ROOT / 'config' / 'lcd_overrides.json'}{sep}config",
        f"{CLEANROOM_ROOT / 'src' / 'main.asm'}{sep}src",
        f"{CLEANROOM_ROOT / 'src' / 'inc'}{sep}src/inc",
    ]

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--onefile",
        "--windowed",
        "--clean",
        "--noconfirm",
        "--name",
        exe_name,
        "--distpath",
        str(dist_dir),
        "--workpath",
        str(work_dir),
        "--specpath",
        str(work_dir),
        "--paths",
        str(PATCHER_DIR),
        "--paths",
        str(SCRIPTS_DIR),
        "--hidden-import",
        "asm56367",
        "--hidden-import",
        "build_and_pack",
        "--hidden-import",
        "repack_syx",
        "--hidden-import",
        "unpack_syx",
        "--hidden-import",
        "midi_sysex",
    ]
    for entry in add_data:
        cmd.extend(["--add-data", entry])

    cmd.append(str(PATCHER_DIR / "xos_patcher.py"))

    print(f"Building standalone executable: {exe_name}.exe (bundling clean-room X-OS v{ver_str}) ...")
    res = subprocess.run(cmd, cwd=str(CLEANROOM_ROOT))
    if res.returncode != 0:
        raise SystemExit(f"PyInstaller build failed with exit code {res.returncode}")

    out_exe = dist_dir / (f"{exe_name}.exe" if os.name == "nt" else exe_name)
    if not out_exe.exists():
        raise SystemExit(f"Expected output executable not found: {out_exe}")

    size_mb = out_exe.stat().st_size / (1024 * 1024)
    print(f"\nPASS: Built self-contained executable -> {out_exe} ({size_mb:.2f} MB)")
    print("Note: Zero copyrighted Novation firmware files were bundled.")


if __name__ == "__main__":
    main()
