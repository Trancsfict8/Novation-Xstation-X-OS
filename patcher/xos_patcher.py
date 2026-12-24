#!/usr/bin/env python3
"""
Novation X-Station X-OS — Clean-Room Firmware Patcher & MIDI/USB Flasher (Tkinter GUI)

Supports running directly from Python source (`python patcher/xos_patcher.py`) OR as a
self-contained PyInstaller `--onefile` Windows executable (`X-Station-XOS-Patcher.exe`).

Allows end-users to:
  1. Select their own legally obtained factory `XS3003 OS.syx` (OS 3.0.03) file
  2. Assemble & patch it locally with the clean-room X-OS DSP56367 engine,
     single-source VERSION tags, LCD overrides, and full round-trip checksum verification
  3. Transmit the patched `.syx` directly to the X-Station over USB MIDI or a 5-pin DIN
     MIDI interface (zero external pip dependencies on Windows)
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import queue
import sys
import tempfile
import threading
import time
import tkinter as tk
from dataclasses import dataclass
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk

# ---------------------------------------------------------------------------
# Resource & Path Resolution (Source Mode vs PyInstaller --onefile Frozen Mode)
# ---------------------------------------------------------------------------

IS_FROZEN = bool(getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"))

if IS_FROZEN:
    RESOURCE_ROOT = Path(sys._MEIPASS)  # type: ignore[attr-defined]
    USER_WORK_DIR = Path(sys.executable).resolve().parent
else:
    PATCHER_DIR = Path(__file__).resolve().parent
    RESOURCE_ROOT = PATCHER_DIR.parent  # Cleanroom/
    USER_WORK_DIR = RESOURCE_ROOT
    for _p in (PATCHER_DIR, RESOURCE_ROOT / "scripts"):
        if str(_p) not in sys.path:
            sys.path.insert(0, str(_p))

import asm56367
import build_and_pack
import midi_sysex
import repack_syx
import unpack_syx


STOCK_ROM_SIZE = 95872
STOCK_TAG = bytes([0x00, 0x18, 0x03, 0x00, 0x00])
START_PACKET_DELAY_MS = 500

# Target default window size: 3x wider (2640) and 2x taller (1580) than 880x790,
# automatically clamped to fit comfortably on smaller monitors.
TARGET_WIN_WIDTH = 2640
TARGET_WIN_HEIGHT = 1580

SPEED_PRESETS: list[tuple[str, int]] = [
    ("Standard — 200 ms/packet (Recommended for USB & 5-pin DIN, ~44s)", 200),
    ("Fast USB — 80 ms/packet (Direct X-Station USB MIDI, ~18s)", 80),
    ("Extra Safe — 300 ms/packet (Slow DIN MIDI interfaces / recovery retry, ~65s)", 300),
]


# ---------------------------------------------------------------------------
# Data models & Pure Patching / Inspection Engine
# ---------------------------------------------------------------------------

@dataclass
class SyxInspection:
    path: Path
    file_size: int
    rom_size: int
    packet_count: int  # total SysEx messages (Start + Data + End)
    data_packets: int
    tag: bytes
    rcve_label: str
    grand_checksum: int
    is_stock_xs3003: bool
    is_xos_build: bool
    summary: str
    error_detail: str | None = None


@dataclass
class PatchResult:
    output_path: Path
    syx_bytes: bytes
    messages: list[bytes]
    version_str: str
    rcve_label: str
    word_count: int
    max_words: int
    n_overrides: int
    grand_checksum: int
    sha256: str
    mod_words: dict[str, int]
    build_log: str


def decode_tag_rcve(tag: bytes) -> str:
    """Format a 5-byte Novation SysEx tag into its hardware LCD label (e.g. 'RCVE 3.0.03')."""
    if len(tag) != 5:
        return tag.hex(" ")
    major = tag[1] >> 3
    minor = tag[1] & 0x07
    patch = tag[2]
    return f"RCVE {major}.{minor}.{patch:02d}"


def inspect_syx_file(syx_path: Path) -> SyxInspection:
    """Validate any Novation X-Station OS .syx file and check if it is stock XS3003 OS 3.0.03."""
    if not syx_path.exists():
        raise FileNotFoundError(f"File not found: {syx_path}")

    raw = syx_path.read_bytes()
    msgs = midi_sysex.split_and_validate_sysex(raw)

    with tempfile.TemporaryDirectory(prefix="xos_inspect_") as tmp:
        tmp_bin = Path(tmp) / "rom.bin"
        sink = io.StringIO()
        with contextlib.redirect_stdout(sink):
            rom = unpack_syx.unpack_syx(syx_path, tmp_bin, meta_path=None, extract_dsp=False)

    start_msg = msgs[0]
    end_msg = msgs[-1]
    tag = start_msg[8:13]
    grand_cs = unpack_syx.decode_le7(end_msg[13:18])
    rcve_label = decode_tag_rcve(tag)

    boot_ver_bytes = rom[build_and_pack.ROM_VERSION_BYTES_OFFSET : build_and_pack.ROM_VERSION_BYTES_OFFSET + 2]
    splash_line1 = rom[0x03502:0x0350E]
    spread_site = rom[0x04B6A:0x04B6E]

    is_xos = splash_line1.startswith(b"XStation XOS")
    is_stock = (
        len(rom) == STOCK_ROM_SIZE
        and tag == STOCK_TAG
        and boot_ver_bytes == bytes([0x18, 0x03])
        and splash_line1 == b"    XStation"
        and spread_site == bytes([0x5C, 0x00, 0x3E, 0x80])
    )

    if is_stock:
        summary = (
            f"Valid Factory XS3003 OS 3.0.03 ({len(msgs)} SysEx packets, "
            f"{len(rom):,} B ROM, Grand Checksum 0x{grand_cs:09X})"
        )
        err = None
    elif is_xos:
        summary = f"Already-patched X-OS firmware ({rcve_label}, {len(msgs)} packets)"
        err = (
            f"This file is already a patched X-OS image ({rcve_label}). "
            "Please select your original factory XS3003 OS.syx (OS 3.0.03) as the input."
        )
    else:
        summary = f"Unrecognized X-Station OS image ({rcve_label}, {len(rom):,} B)"
        err = (
            f"File is a valid SysEx image ({rcve_label}), but does not match factory "
            "Novation X-Station OS 3.0.03 (XS3003 OS.syx)."
        )

    return SyxInspection(
        path=syx_path,
        file_size=len(raw),
        rom_size=len(rom),
        packet_count=len(msgs),
        data_packets=len(msgs) - 2,
        tag=tag,
        rcve_label=rcve_label,
        grand_checksum=grand_cs,
        is_stock_xs3003=is_stock,
        is_xos_build=is_xos,
        summary=summary,
        error_detail=err,
    )


def patch_factory_firmware(
    factory_syx: Path,
    output_syx: Path,
    *,
    resource_root: Path = RESOURCE_ROOT,
) -> PatchResult:
    """
    Assemble clean-room X-OS DSP56367 firmware from `src/main.asm`, inject into
    the user-supplied factory `XS3003 OS.syx`, apply VERSION + LCD overrides +
    all verified H8S UI/LFO3 hooks, enforce the bootloader protection guardrail,
    repack to `output_syx`, and verify round-trip.
    """
    src_asm = resource_root / "src" / "main.asm"
    lcd_cfg = resource_root / "config" / "lcd_overrides.json"
    ver_file = resource_root / "VERSION"

    for req, desc in ((src_asm, "DSP source"), (lcd_cfg, "LCD overrides"), (ver_file, "VERSION file")):
        if not req.exists():
            raise FileNotFoundError(f"Missing required clean-room {desc}: {req}")

    insp = inspect_syx_file(factory_syx)
    if not insp.is_stock_xs3003:
        raise ValueError(insp.error_detail or "Selected file is not stock XS3003 OS 3.0.03.")

    log_buf = io.StringIO()
    with contextlib.redirect_stdout(log_buf):
        with tempfile.TemporaryDirectory(prefix="xos_patch_") as tmp:
            tmp_dir = Path(tmp)
            stock_rom_path = tmp_dir / "stock_rom.bin"
            dsp_bin_path = tmp_dir / "xos_dsp.bin"
            patched_rom_path = tmp_dir / "xos_patched_rom.bin"
            verify_rom_path = tmp_dir / "verify_roundtrip_rom.bin"

            # 1. Unpack factory .syx
            stock_rom = unpack_syx.unpack_syx(factory_syx, stock_rom_path, meta_path=None, extract_dsp=False)
            rom = bytearray(stock_rom)

            # 2. Assemble clean-room DSP56367 source
            mem, syms, mod_words = asm56367.assemble_source(src_path=src_asm)
            word_count = asm56367.write_outputs(mem, dsp_bin_path)
            max_words = build_and_pack.DSP_STAGE2_MAX_WORDS
            pct = 100.0 * word_count / max_words
            print(
                f"Assembled {src_asm.name}: {word_count} / {max_words} P-words "
                f"({pct:.1f}%, {max_words - word_count}w free, {len(syms)} symbols)"
            )
            if word_count > max_words:
                raise RuntimeError(
                    f"Assembled DSP image ({word_count} words) exceeds hardware slot limit ({max_words} words)."
                )

            # 3. Inject Stage 2 DSP payload into ROM slot (0x0E00C..0x10AF6)
            dsp_payload = dsp_bin_path.read_bytes()
            hi08_header = word_count.to_bytes(3, "big") + (0x000000).to_bytes(3, "big")
            blob = hi08_header + dsp_payload
            slot_len = build_and_pack.DSP_STAGE2_END_OFFSET - build_and_pack.DSP_STAGE2_HEADER_OFFSET
            if len(blob) > slot_len:
                raise RuntimeError(f"DSP blob ({len(blob)} bytes) exceeds ROM slot ({slot_len} bytes).")

            rom[build_and_pack.DSP_STAGE2_HEADER_OFFSET : build_and_pack.DSP_STAGE2_HEADER_OFFSET + len(blob)] = blob
            rom[
                build_and_pack.DSP_STAGE2_HEADER_OFFSET + len(blob) : build_and_pack.DSP_STAGE2_END_OFFSET
            ] = b"\x00" * (slot_len - len(blob))
            print(
                f"Injected Stage 2 DSP at ROM 0x{build_and_pack.DSP_STAGE2_HEADER_OFFSET:05X} "
                f"({len(blob)} bytes, zero-padded {slot_len - len(blob)} bytes)"
            )

            # 4. Sync VERSION, LCD overrides, and verified H8S UI/FX/Telemetry/LFO3 hooks
            ver_str, major, minor, patch, version_tag = build_and_pack.load_version(ver_file)
            rcve_label = f"RCVE {major}.{minor}.{patch:02d}"
            print(f"Firmware VERSION: {ver_str} (SysEx tag={version_tag.hex(' ')}, LCD='{rcve_label}')")
            build_and_pack.apply_rom_version_bytes(rom, ver_str, version_tag)
            n_overrides = build_and_pack.apply_lcd_overrides(rom, lcd_cfg, version_str=ver_str)
            print(f"Applied {n_overrides} safe in-place LCD string overrides")
            stage2_syms = build_and_pack.apply_wave_glyph_lcd_hook(rom)
            build_and_pack.apply_distortion_menu_page2(rom)
            build_and_pack.apply_stage4_and_stage5(rom, stage2_syms, ver_str)
            build_and_pack.apply_stage6_lfo3(rom)

            # Hard bootloader protection guardrail before writing or repacking .syx
            build_and_pack.verify_bootloader_protection(rom, stock_rom, version_tag[1:3])

            patched_rom_path.write_bytes(rom)

            # 5. Repack into valid .syx with freshly calculated packet & grand checksums
            syx_bytes = repack_syx.repack_syx(patched_rom_path, output_syx, tag=version_tag)

            # 6. Mandatory full round-trip checksum & bootloader guardrail verification
            unpacked = unpack_syx.unpack_syx(output_syx, verify_rom_path, meta_path=None, extract_dsp=False)
            if unpacked != bytes(rom):
                raise RuntimeError("Round-trip verification failed: unpacked ROM does not match patched image!")
            build_and_pack.verify_bootloader_protection(unpacked, stock_rom, version_tag[1:3])
            print(f"PASS: {output_syx.name} verified via full unpack round-trip & checksum check!")

    messages = midi_sysex.split_and_validate_sysex(syx_bytes)
    grand_cs = unpack_syx.decode_le7(messages[-1][13:18])
    sha256 = hashlib.sha256(syx_bytes).hexdigest().upper()

    return PatchResult(
        output_path=output_syx,
        syx_bytes=syx_bytes,
        messages=messages,
        version_str=ver_str,
        rcve_label=rcve_label,
        word_count=word_count,
        max_words=max_words,
        n_overrides=n_overrides,
        grand_checksum=grand_cs,
        sha256=sha256,
        mod_words=mod_words,
        build_log=log_buf.getvalue(),
    )


# ---------------------------------------------------------------------------
# Full Disclaimers & Flashing Guide Text
# ---------------------------------------------------------------------------

def build_full_guide_text(version_str: str, rcve_label: str) -> str:
    return f"""NOVATION X-STATION X-OS (v{version_str}) — IMPORTANT WARNINGS & FLASHING GUIDE
================================================================================

1. PRESET COMPATIBILITY WARNING (PLEASE READ!)
--------------------------------------------------------------------------------
• ALL OLD / STOCK FACTORY PRESETS WILL NOT SOUND THE SAME ON X-OS.
• X-OS replaces the entire 3,660-word DSP56367 audio engine from scratch:
    - Modern oscillators (PolyBLEP VA, 7-Saw JP-8000 Supersaw SSAW7,
      Virus Fat Saw, Wavefolder, Thru-Zero FM, 5 Morphing Wavetables)
    - Zero-Delay Feedback (ZDF) 24 dB Ladder & 12 dB SVF nonlinear filters
    - +12 dB pre-FX synth bus gain staging & -3 dBFS brickwall safety limiter
    - Focused Synth FX: 4-Mode 96 kHz 2x Oversampled Stereo Distortion +
      3-Band Stereo TPT EQ (Delay, Chorus/Phaser, Reverb, Compressor, and
      Audio Input 2 FX are intentionally bypassed to dedicate DSP resources
      to 8-voice polyphony, ZDF filters, and 96 kHz oversampled distortion).
• BEST PRACTICE:
    - Do NOT expect stock patches or old custom patches to translate accurately.
    - Starting fresh from an INIT PATCH or loading PREMADE X-OS COMPATIBLE
      PRESETS is strongly recommended!
    - Init Patch FX Tip: Distortion has a dedicated 2-page FX menu
      (Page 1: "Dst Type:" / "Dist Mix    :", Page 2: "Compensation:" /
      "Output Level:"). Init patches default "Dist Mix    :" to 0, so raise
      "Dist Mix    :" > 0 on Distortion Page 1 to engage the 4-mode
      Distortion (Tube / H-Clip / Rectif / SRR).

2. TWO WAYS TO PUT THE X-STATION INTO OS FLASH MODE (IMPORTANT!)
--------------------------------------------------------------------------------
• METHOD A — USB MIDI UPDATE (Synth Powered On Normally):
    1. Power ON your X-Station normally and connect it via USB.
    2. Press the [GLOBAL] button on the X-Station.
    3. Scroll through the Global menu until the LCD says:
           "New OS from USB..."
       and engage it to wait for the USB OS update.
    4. In Step 3 of this app, select "XStation" in the MIDI Output dropdown
       and click "Send Firmware to X-Station".

• METHOD B — HARDWARE BOOTLOADER / EMERGENCY RECOVERY MODE (5-PIN DIN MIDI ONLY!):
    1. Power OFF your X-Station.
    2. Connect a 5-pin DIN MIDI cable from your external MIDI interface's
       MIDI OUT to the X-Station's 5-pin DIN MIDI IN.
    3. Hold down the [STEREO] + [INPUT] + [PHANTOM] buttons simultaneously
       while powering ON the X-Station.
    4. In Step 3 of this app, select your external MIDI interface in the
       MIDI Output dropdown (use Standard 200 ms/pkt or Extra Safe 300 ms/pkt)
       and click "Send Firmware to X-Station".
    ** IMPORTANT: The [STEREO] + [INPUT] + [PHANTOM] power-on combo ONLY works
       over the 5-pin DIN MIDI port — it does NOT work over USB MIDI! **

3. CRITICAL RECOVERY WARNING (FAILED FLASH OR FAILED BOOT)
--------------------------------------------------------------------------------
• If a firmware flash fails mid-transfer, is interrupted, or results in a
  failed boot, the X-Station UI (including GLOBAL -> "New OS from USB...")
  WILL NOT BE ACCESSIBLE.
• In that event, holding [STEREO] + [INPUT] + [PHANTOM] during power-on is
  the ONLY way to enter the hardware bootloader and re-flash firmware.
• Because that power-on bootloader ONLY accepts firmware via the 5-pin DIN
  MIDI port (NOT USB), you MUST have a 5-pin DIN MIDI interface and cable
  to recover from a failed flash or bad boot.

4. DISCLAIMERS & SAFETY RULES
--------------------------------------------------------------------------------
• NO AFFILIATION: This is an independent, unofficial community project and is
  in NO WAY affiliated with, endorsed by, or supported by Novation or Focusrite
  Audio Engineering Ltd. Do NOT contact Novation/Focusrite support regarding
  this firmware.
• UNOFFICIAL COMMUNITY FIRMWARE — PROVIDED "AS IS", WITHOUT WARRANTY OF ANY
  KIND. YOU ASSUME ALL RISKS WHEN PATCHING OR FLASHING YOUR HARDWARE.
• BACK UP ALL USER PATCHES & TEMPLATES via MIDI SysEx before updating.
• KEEP YOUR ORIGINAL FACTORY `XS3003 OS.syx` SAFE! You can revert to stock
  Novation OS 3.0.03 at any time using either Method A (USB) or Method B
  (5-pin DIN bootloader) via "Choose Other .syx..." in Step 3.
• CLEAN-ROOM LEGAL NOTICE: This patcher contains ZERO copyrighted Novation
  firmware bytes. It assembles open-source clean-room DSP56367 code and
  patches the legally obtained `XS3003 OS.syx` file you supply locally.
• POWER & CABLE SAFETY:
    - Use a reliable AC power adapter or stable USB power (avoid low batteries).
    - NEVER power off the X-Station, unplug USB/MIDI cables, or close this
      app while a SysEx transfer is running.
    - Close all DAWs and MIDI utilities (MIDI-OX, Ableton, etc.) before
      flashing so they cannot lock the port or send MIDI clock/notes.
• WHAT TO WATCH ON THE LCD:
    - During transfer, the X-Station LCD should display "{rcve_label}" while
      receiving packets, then verify and reboot into "XStation XOS" / "{version_str}".

5. TROUBLESHOOTING
--------------------------------------------------------------------------------
• "Could not open MIDI device": Another app (DAW, MIDI-OX, browser WebMIDI)
  is holding the MIDI port. Close it and click Refresh.
• Transfer fails or checksum error: Switch Transfer Speed to "Extra Safe
  (300 ms/packet)", verify no MIDI clock/active sensing is routed to the
  X-Station, and retry. If the unit will not boot afterward, recover via
  [STEREO] + [INPUT] + [PHANTOM] at power-on over 5-pin DIN MIDI.
"""


# ---------------------------------------------------------------------------
# Tkinter GUI Application
# ---------------------------------------------------------------------------

class XOSPatcherApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.ui_queue: queue.Queue[tuple] = queue.Queue()

        # State
        self.version_str = "?.?.?"
        self.rcve_label = "RCVE ?.?.??"
        self.source_ok = False
        self.source_err = ""
        self._load_repo_metadata()

        self.factory_inspection: SyxInspection | None = None
        self.ready_syx_path: Path | None = None
        self.ready_syx_messages: list[bytes] = []
        self.ready_syx_label: str = ""
        self.ready_syx_rcve: str = ""
        self.midi_devices: list[midi_sysex.MidiDevice] = []

        self.is_patching = False
        self.is_sending = False
        self._closing = False
        self._poll_after_id: str | None = None
        self.cancel_event = threading.Event()
        self.send_start_time = 0.0

        # Tkinter variables
        self.var_factory_path = tk.StringVar()
        self.var_output_path = tk.StringVar()
        self.var_factory_status = tk.StringVar(value="Select your factory XS3003 OS.syx file to begin.")
        self.var_patch_status = tk.StringVar(value="Not patched yet.")
        self.var_send_file = tk.StringVar(value="No patched firmware ready yet — complete Step 2 first.")
        self.var_midi_device = tk.StringVar()
        self.var_midi_hint = tk.StringVar(value="")
        self.var_speed = tk.StringVar(value=SPEED_PRESETS[0][0])
        self.var_ack = tk.BooleanVar(value=False)
        self.var_progress_text = tk.StringVar(value="Idle — 0 / 0 packets")

        self._configure_window()
        self._build_styles()
        self._build_ui()

        # Initial checks
        self._refresh_midi_devices(initial=True)
        self._auto_detect_local_factory_syx()
        self._update_button_states()

        # Start UI event queue poller
        self._poll_after_id = self.root.after(40, self._poll_ui_queue)

    def _load_repo_metadata(self) -> None:
        try:
            ver_str, major, minor, patch, _tag = build_and_pack.load_version(RESOURCE_ROOT / "VERSION")
            self.version_str = ver_str
            self.rcve_label = f"RCVE {major}.{minor}.{patch:02d}"
            missing = [
                p.name
                for p in (RESOURCE_ROOT / "src" / "main.asm", RESOURCE_ROOT / "config" / "lcd_overrides.json")
                if not p.exists()
            ]
            if missing:
                self.source_ok = False
                self.source_err = f"Missing clean-room files: {', '.join(missing)}"
            else:
                self.source_ok = True
        except Exception as exc:
            self.source_ok = False
            self.source_err = str(exc)

    def _configure_window(self) -> None:
        self.root.title(f"Novation X-Station X-OS v{self.version_str} — Firmware Patcher & MIDI Flasher")

        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        win_w = min(TARGET_WIN_WIDTH, int(sw * 0.92))
        win_h = min(TARGET_WIN_HEIGHT, int(sh * 0.90))
        pos_x = max(0, (sw - win_w) // 2)
        pos_y = max(0, (sh - win_h) // 2)

        self.root.geometry(f"{win_w}x{win_h}+{pos_x}+{pos_y}")
        self.root.minsize(min(1000, int(sw * 0.70)), min(760, int(sh * 0.75)))
        self.root.configure(bg="#EEF2F6")
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_styles(self) -> None:
        style = ttk.Style(self.root)
        available = style.theme_names()
        if "clam" in available:
            style.theme_use("clam")

        bg_main = "#EEF2F6"
        bg_card = "#FFFFFF"
        fg_dark = "#0F172A"
        fg_muted = "#475569"
        accent = "#0284C7"
        accent_hover = "#0369A1"
        send_bg = "#059669"
        send_hover = "#047857"
        danger_bg = "#DC2626"
        danger_hover = "#B91C1C"

        style.configure("TFrame", background=bg_main)
        style.configure("Card.TFrame", background=bg_card)
        style.configure("Card.TLabelframe", background=bg_card, bordercolor="#CBD5E1", relief="solid")
        style.configure(
            "Card.TLabelframe.Label",
            background=bg_card,
            foreground="#0F172A",
            font=("Segoe UI", 11, "bold"),
        )
        style.configure("TLabel", background=bg_card, foreground=fg_dark, font=("Segoe UI", 10))
        style.configure("Muted.TLabel", background=bg_card, foreground=fg_muted, font=("Segoe UI", 10))
        style.configure("Ok.TLabel", background=bg_card, foreground="#15803D", font=("Segoe UI", 10, "bold"))
        style.configure("Warn.TLabel", background=bg_card, foreground="#B45309", font=("Segoe UI", 10, "bold"))
        style.configure("Err.TLabel", background=bg_card, foreground="#B91C1C", font=("Segoe UI", 10, "bold"))
        style.configure("Card.TCheckbutton", background=bg_card, foreground=fg_dark, font=("Segoe UI", 10))
        style.map("Card.TCheckbutton", background=[("active", bg_card)])
        style.configure("TEntry", font=("Segoe UI", 10), padding=(6, 4))
        style.configure("TCombobox", font=("Segoe UI", 10), padding=(6, 4), arrowsize=24)

        style.configure("TButton", font=("Segoe UI", 10), padding=(12, 6))
        style.configure(
            "Primary.TButton",
            font=("Segoe UI", 10, "bold"),
            padding=(18, 8),
            background=accent,
            foreground="#FFFFFF",
            bordercolor=accent,
        )
        style.map(
            "Primary.TButton",
            background=[("disabled", "#94A3B8"), ("active", accent_hover), ("pressed", accent_hover)],
            foreground=[("disabled", "#E2E8F0")],
        )

        style.configure(
            "Send.TButton",
            font=("Segoe UI", 11, "bold"),
            padding=(20, 9),
            background=send_bg,
            foreground="#FFFFFF",
            bordercolor=send_bg,
        )
        style.map(
            "Send.TButton",
            background=[("disabled", "#94A3B8"), ("active", send_hover), ("pressed", send_hover)],
            foreground=[("disabled", "#E2E8F0")],
        )

        style.configure(
            "Danger.TButton",
            font=("Segoe UI", 10, "bold"),
            padding=(14, 9),
            background=danger_bg,
            foreground="#FFFFFF",
            bordercolor=danger_bg,
        )
        style.map(
            "Danger.TButton",
            background=[("disabled", "#CBD5E1"), ("active", danger_hover), ("pressed", danger_hover)],
            foreground=[("disabled", "#64748B")],
        )

        style.configure(
            "XOS.Horizontal.TProgressbar",
            troughcolor="#E2E8F0",
            background=send_bg,
            bordercolor="#CBD5E1",
            thickness=24,
        )

    def _build_ui(self) -> None:
        # ---- Top Header Banner ----
        header = tk.Frame(self.root, bg="#1E293B", padx=24, pady=16)
        header.pack(fill="x")

        left_hdr = tk.Frame(header, bg="#1E293B")
        left_hdr.pack(side="left", fill="x", expand=True)
        tk.Label(
            left_hdr,
            text="Novation X-Station X-OS  —  Firmware Patcher & MIDI Flasher",
            bg="#1E293B",
            fg="#F8FAFC",
            font=("Segoe UI", 15, "bold"),
            anchor="w",
        ).pack(anchor="w")
        tk.Label(
            left_hdr,
            text="Clean-room DSP56367 patcher: supply your factory XS3003 OS.syx, patch locally, and transmit over USB MIDI or a 5-pin DIN MIDI interface.",
            bg="#1E293B",
            fg="#CBD5E1",
            font=("Segoe UI", 10),
            anchor="w",
        ).pack(anchor="w", pady=(3, 0))

        badge_bg = "#0369A1" if self.source_ok else "#B91C1C"
        mode_tag = "Standalone EXE" if IS_FROZEN else "Python Source"
        badge_txt = f"X-OS v{self.version_str}  |  {self.rcve_label}  |  {mode_tag}" if self.source_ok else "Source Missing!"
        tk.Label(
            header,
            text=badge_txt,
            bg=badge_bg,
            fg="#FFFFFF",
            font=("Segoe UI", 10, "bold"),
            padx=14,
            pady=7,
        ).pack(side="right", padx=(14, 0))

        # ---- Main Content Container ----
        body = ttk.Frame(self.root, padding=(20, 14, 20, 14))
        body.pack(fill="both", expand=True)

        # ---- Prominent Warnings, Disclaimers & Flash Mode Callout ----
        warn_outer = tk.Frame(body, bg="#F59E0B", padx=2, pady=2)
        warn_outer.pack(fill="x", pady=(0, 12))
        warn_box = tk.Frame(warn_outer, bg="#FFFBEB", padx=16, pady=12)
        warn_box.pack(fill="both")

        warn_hdr_row = tk.Frame(warn_box, bg="#FFFBEB")
        warn_hdr_row.pack(fill="x")
        tk.Label(
            warn_hdr_row,
            text="IMPORTANT WARNINGS, PRESET COMPATIBILITY & FLASHING / RECOVERY INSTRUCTIONS",
            bg="#FFFBEB",
            fg="#92400E",
            font=("Segoe UI", 10, "bold"),
            anchor="w",
        ).pack(side="left")
        ttk.Button(
            warn_hdr_row,
            text="Full Disclaimers & Flashing Guide...",
            command=self._show_full_guide,
        ).pack(side="right")

        warn_text = (
            "• OLD PRESETS WILL NOT SOUND THE SAME: X-OS replaces the entire DSP56367 engine (new oscillators, ZDF filter, "
            "+12 dB gain staging, and remapped FX — Delay, Chorus, Reverb, Compressor & Input 2 FX are bypassed). "
            "Starting fresh from INIT PATCHES or using PREMADE X-OS COMPATIBLE PRESETS is strongly recommended.\n"
            "• HOW TO ENTER FLASH MODE:  (1) Via USB MIDI (synth powered ON): press [GLOBAL] and scroll to 'New OS from USB...'.  "
            "(2) Via 5-Pin DIN MIDI Bootloader (power-on combo): hold [STEREO] + [INPUT] + [PHANTOM] while powering ON "
            "(5-pin DIN MIDI port ONLY — does NOT work over USB MIDI!).\n"
            "• EMERGENCY RECOVERY WARNING: If a flash failure occurs or the X-Station fails to boot, the GLOBAL menu will be "
            "inaccessible — holding [STEREO] + [INPUT] + [PHANTOM] at power-on is the ONLY way to re-flash firmware, and it "
            "REQUIRES a 5-pin DIN MIDI interface/cable.\n"
            "• USE AT YOUR OWN RISK (AS-IS) / NO AFFILIATION: Independent unofficial community firmware — in NO WAY affiliated with, "
            "endorsed by, or supported by Novation/Focusrite. Provided AS-IS with no warranty; you assume all risks. Back up your "
            "user patches first, keep your original factory XS3003 OS.syx safe to revert anytime, close all DAWs/MIDI apps, and NEVER power off or unplug cables while flashing."
        )
        self.lbl_warn_text = tk.Label(
            warn_box,
            text=warn_text,
            bg="#FFFBEB",
            fg="#451A03",
            font=("Segoe UI", 10),
            justify="left",
            anchor="w",
            wraplength=2400,
        )
        self.lbl_warn_text.pack(fill="x", pady=(6, 0))
        warn_box.bind(
            "<Configure>",
            lambda e: self.lbl_warn_text.configure(wraplength=max(500, e.width - 36)),
        )

        # ---- Step 1: Select Factory Firmware ----
        step1 = ttk.LabelFrame(
            body,
            text="  Step 1 — Select Your Factory Firmware (XS3003 OS.syx)  ",
            style="Card.TLabelframe",
            padding=(16, 12),
        )
        step1.pack(fill="x", pady=(0, 12))

        row1 = ttk.Frame(step1, style="Card.TFrame")
        row1.pack(fill="x")
        ttk.Label(row1, text="Factory .syx:", width=15).pack(side="left")
        self.ent_factory = ttk.Entry(row1, textvariable=self.var_factory_path, font=("Segoe UI", 10))
        self.ent_factory.pack(side="left", fill="x", expand=True, padx=(0, 10))
        self.ent_factory.bind("<Return>", lambda _e: self._validate_typed_factory_path())
        self.ent_factory.bind("<FocusOut>", lambda _e: self._validate_typed_factory_path())
        self.btn_browse_factory = ttk.Button(row1, text="Browse...", command=self._browse_factory_syx)
        self.btn_browse_factory.pack(side="left")

        self.lbl_factory_status = ttk.Label(step1, textvariable=self.var_factory_status, style="Muted.TLabel")
        self.lbl_factory_status.pack(anchor="w", pady=(6, 0))

        # ---- Step 2: Patch Firmware ----
        step2 = ttk.LabelFrame(
            body,
            text=f"  Step 2 — Patch Factory Firmware to X-OS v{self.version_str}  ",
            style="Card.TLabelframe",
            padding=(16, 12),
        )
        step2.pack(fill="x", pady=(0, 12))

        row2a = ttk.Frame(step2, style="Card.TFrame")
        row2a.pack(fill="x")
        ttk.Label(row2a, text="Output .syx:", width=15).pack(side="left")
        self.ent_output = ttk.Entry(row2a, textvariable=self.var_output_path, font=("Segoe UI", 10))
        self.ent_output.pack(side="left", fill="x", expand=True, padx=(0, 10))
        self.btn_browse_output = ttk.Button(row2a, text="Save As...", command=self._browse_output_syx)
        self.btn_browse_output.pack(side="left")

        row2b = ttk.Frame(step2, style="Card.TFrame")
        row2b.pack(fill="x", pady=(10, 0))
        self.btn_patch = ttk.Button(
            row2b,
            text=f"Patch Firmware  →  X-OS v{self.version_str}",
            style="Primary.TButton",
            command=self._start_patch,
        )
        self.btn_patch.pack(side="left")
        self.lbl_patch_status = ttk.Label(row2b, textvariable=self.var_patch_status, style="Muted.TLabel")
        self.lbl_patch_status.pack(side="left", padx=(16, 0), fill="x", expand=True)

        # ---- Step 3: Send via MIDI / USB ----
        step3 = ttk.LabelFrame(
            body,
            text="  Step 3 — Send Firmware to X-Station via USB MIDI or 5-Pin DIN MIDI Interface  ",
            style="Card.TLabelframe",
            padding=(16, 12),
        )
        step3.pack(fill="x", pady=(0, 12))

        row3_file = ttk.Frame(step3, style="Card.TFrame")
        row3_file.pack(fill="x", pady=(0, 8))
        ttk.Label(row3_file, text="File to send:", width=15).pack(side="left")
        self.lbl_send_file = ttk.Label(row3_file, textvariable=self.var_send_file, style="Muted.TLabel")
        self.lbl_send_file.pack(side="left", fill="x", expand=True)
        self.btn_choose_other = ttk.Button(
            row3_file,
            text="Choose Other .syx (e.g. Restore Stock)...",
            command=self._choose_other_syx_to_send,
        )
        self.btn_choose_other.pack(side="right")

        row3_midi = ttk.Frame(step3, style="Card.TFrame")
        row3_midi.pack(fill="x", pady=(0, 5))
        ttk.Label(row3_midi, text="MIDI Output:", width=15).pack(side="left")
        self.cmb_midi = ttk.Combobox(row3_midi, textvariable=self.var_midi_device, state="readonly", font=("Segoe UI", 10))
        self.cmb_midi.pack(side="left", fill="x", expand=True, padx=(0, 10))
        self.cmb_midi.bind("<<ComboboxSelected>>", lambda _e: self._on_midi_device_changed())
        self.btn_refresh_midi = ttk.Button(row3_midi, text="Refresh Devices", command=self._refresh_midi_devices)
        self.btn_refresh_midi.pack(side="left")

        self.lbl_midi_hint = ttk.Label(step3, textvariable=self.var_midi_hint, style="Muted.TLabel")
        self.lbl_midi_hint.pack(anchor="w", padx=(120, 0), pady=(0, 8))

        row3_spd = ttk.Frame(step3, style="Card.TFrame")
        row3_spd.pack(fill="x", pady=(0, 10))
        ttk.Label(row3_spd, text="Transfer Speed:", width=15).pack(side="left")
        self.cmb_speed = ttk.Combobox(
            row3_spd,
            textvariable=self.var_speed,
            values=[label for label, _ms in SPEED_PRESETS],
            state="readonly",
            font=("Segoe UI", 10),
        )
        self.cmb_speed.pack(side="left", fill="x", expand=True)

        # Large, high-DPI-friendly custom checkbox for the safety acknowledgement
        self.ack_enabled = True
        self.ack_frame = tk.Frame(
            step3,
            bg="#F8FAFC",
            highlightbackground="#CBD5E1",
            highlightthickness=2,
            padx=14,
            pady=10,
            cursor="hand2",
        )
        self.ack_frame.pack(fill="x", pady=(2, 12))

        self.ack_box_size = 38
        self.ack_canvas = tk.Canvas(
            self.ack_frame,
            width=self.ack_box_size,
            height=self.ack_box_size,
            bg="#F8FAFC",
            highlightthickness=0,
            bd=0,
            cursor="hand2",
            takefocus=1,
        )
        self.ack_canvas.pack(side="left", anchor="n", padx=(0, 14), pady=(2, 0))

        self.ack_label = tk.Label(
            self.ack_frame,
            text=(
                "I understand old presets will NOT sound the same (use Init or X-OS presets), I have backed up my patches, "
                "my X-Station is ready to receive OS (USB: GLOBAL → 'New OS from USB...' OR 5-pin DIN only: hold STEREO + INPUT + PHANTOM at power-on), "
                "I understand failed flashes/boots can ONLY be recovered via 5-pin DIN MIDI, and I flash at my own risk."
            ),
            bg="#F8FAFC",
            fg="#0F172A",
            font=("Segoe UI", 10, "bold"),
            justify="left",
            anchor="w",
            wraplength=2200,
            cursor="hand2",
        )
        self.ack_label.pack(side="left", fill="x", expand=True)
        self.ack_frame.bind(
            "<Configure>",
            lambda e: self.ack_label.configure(wraplength=max(450, e.width - self.ack_box_size - 48)),
        )

        for w in (self.ack_frame, self.ack_canvas, self.ack_label):
            w.bind("<Button-1>", lambda _e: self._toggle_ack())
        self.ack_canvas.bind("<space>", lambda _e: self._toggle_ack())
        self.ack_canvas.bind("<Return>", lambda _e: self._toggle_ack())
        self._redraw_ack_box()

        row3_act = ttk.Frame(step3, style="Card.TFrame")
        row3_act.pack(fill="x")
        self.btn_send = ttk.Button(
            row3_act,
            text="Send Firmware to X-Station",
            style="Send.TButton",
            command=self._start_send,
        )
        self.btn_send.pack(side="left")
        self.btn_cancel = ttk.Button(
            row3_act,
            text="Cancel",
            style="Danger.TButton",
            command=self._cancel_send,
        )
        self.btn_cancel.pack(side="left", padx=(10, 16))

        prog_wrap = ttk.Frame(row3_act, style="Card.TFrame")
        prog_wrap.pack(side="left", fill="x", expand=True)
        self.progress_bar = ttk.Progressbar(
            prog_wrap,
            orient="horizontal",
            mode="determinate",
            maximum=100.0,
            style="XOS.Horizontal.TProgressbar",
        )
        self.progress_bar.pack(fill="x")
        ttk.Label(prog_wrap, textvariable=self.var_progress_text, style="Muted.TLabel").pack(anchor="w", pady=(3, 0))

        # ---- Activity & Verification Log ----
        log_frame = ttk.LabelFrame(body, text="  Activity & Verification Log  ", style="Card.TLabelframe", padding=(10, 8))
        log_frame.pack(fill="both", expand=True)

        self.txt_log = scrolledtext.ScrolledText(
            log_frame,
            height=12,
            font=("Consolas", 10),
            bg="#0F172A",
            fg="#E2E8F0",
            insertbackground="#E2E8F0",
            relief="flat",
            state="disabled",
            wrap="word",
        )
        self.txt_log.pack(fill="both", expand=True)

        backend_key, backend_desc = midi_sysex.get_active_backend()
        self._log(f"X-Station X-OS Patcher ready — Target: v{self.version_str} ({self.rcve_label}) [{mode_tag}]")
        self._log(f"MIDI Backend: {backend_desc} [{backend_key}]")
        if not self.source_ok:
            self._log(f"ERROR: {self.source_err}")

    # ------------------------------------------------------------------
    # Logging & Helper Dialogs
    # ------------------------------------------------------------------

    def _log(self, msg: str) -> None:
        ts = time.strftime("%H:%M:%S")
        self.txt_log.configure(state="normal")
        for line in msg.rstrip().splitlines():
            self.txt_log.insert("end", f"[{ts}] {line}\n")
        self.txt_log.see("end")
        self.txt_log.configure(state="disabled")

    def _show_full_guide(self) -> None:
        win = tk.Toplevel(self.root)
        win.title(f"X-Station X-OS v{self.version_str} — Full Disclaimers, Flashing & Recovery Guide")
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        gw = min(1650, int(sw * 0.82))
        gh = min(1200, int(sh * 0.82))
        gx = max(0, (sw - gw) // 2)
        gy = max(0, (sh - gh) // 2)
        win.geometry(f"{gw}x{gh}+{gx}+{gy}")
        win.transient(self.root)
        win.grab_set()
        win.configure(bg="#FFFFFF")

        txt = scrolledtext.ScrolledText(
            win,
            font=("Consolas", 10),
            bg="#FFFFFF",
            fg="#0F172A",
            padx=16,
            pady=14,
            wrap="word",
        )
        txt.pack(fill="both", expand=True, padx=14, pady=(14, 8))
        txt.insert("1.0", build_full_guide_text(self.version_str, self.rcve_label))
        txt.configure(state="disabled")

        btn_bar = tk.Frame(win, bg="#FFFFFF", pady=10)
        btn_bar.pack(fill="x")
        ttk.Button(btn_bar, text="Close", style="Primary.TButton", command=win.destroy).pack()

    # ------------------------------------------------------------------
    # Step 1: Factory .syx Selection & Validation
    # ------------------------------------------------------------------

    def _auto_detect_local_factory_syx(self) -> None:
        default_stock = USER_WORK_DIR / "XS3003 OS.syx"
        if default_stock.exists():
            self._set_factory_syx(default_stock, auto_detected=True)

    def _validate_typed_factory_path(self) -> None:
        raw = self.var_factory_path.get().strip().strip('"')
        if not raw:
            return
        p = Path(raw)
        if self.factory_inspection is not None and self.factory_inspection.path == p:
            return
        self._set_factory_syx(p, auto_detected=False)

    def _browse_factory_syx(self) -> None:
        initial_dir = str(Path(self.var_factory_path.get()).parent) if self.var_factory_path.get() else str(USER_WORK_DIR)
        path_str = filedialog.askopenfilename(
            parent=self.root,
            title="Select Factory Novation X-Station Firmware (XS3003 OS.syx)",
            initialdir=initial_dir,
            filetypes=[("MIDI SysEx Firmware (*.syx)", "*.syx"), ("All Files (*.*)", "*.*")],
        )
        if path_str:
            self._set_factory_syx(Path(path_str), auto_detected=False)

    def _set_factory_syx(self, path: Path, *, auto_detected: bool) -> None:
        self.var_factory_path.set(str(path))
        try:
            insp = inspect_syx_file(path)
        except Exception as exc:
            self.factory_inspection = None
            self.var_factory_status.set(f"Invalid firmware file: {exc}")
            self.lbl_factory_status.configure(style="Err.TLabel")
            self._log(f"Factory file rejected ({path.name}): {exc}")
            self._update_button_states()
            return

        self.factory_inspection = insp
        if insp.is_stock_xs3003:
            prefix = "Auto-detected: " if auto_detected else "Verified: "
            self.var_factory_status.set(f"✔  {prefix}{insp.summary}")
            self.lbl_factory_status.configure(style="Ok.TLabel")
            self._log(f"Factory firmware validated: {path} — {insp.summary}")

            if not self.var_output_path.get().strip():
                suggested = path.parent / f"xstation_xos_v{self.version_str}.syx"
                self.var_output_path.set(str(suggested))
        else:
            self.var_factory_status.set(f"✖  {insp.error_detail or insp.summary}")
            self.lbl_factory_status.configure(style="Err.TLabel")
            self._log(f"Factory firmware check failed ({path.name}): {insp.error_detail or insp.summary}")

        self._update_button_states()

    def _browse_output_syx(self) -> None:
        cur = self.var_output_path.get().strip()
        initial_dir = str(Path(cur).parent) if cur else str(USER_WORK_DIR)
        initial_file = Path(cur).name if cur else f"xstation_xos_v{self.version_str}.syx"
        path_str = filedialog.asksaveasfilename(
            parent=self.root,
            title="Save Patched X-OS Firmware As...",
            initialdir=initial_dir,
            initialfile=initial_file,
            defaultextension=".syx",
            filetypes=[("MIDI SysEx Firmware (*.syx)", "*.syx"), ("All Files (*.*)", "*.*")],
        )
        if path_str:
            self.var_output_path.set(path_str)
            self._update_button_states()

    # ------------------------------------------------------------------
    # Step 2: Patch Firmware Worker Thread
    # ------------------------------------------------------------------

    def _start_patch(self) -> None:
        if not self.source_ok:
            messagebox.showerror("Missing Clean-Room Source", self.source_err, parent=self.root)
            return
        if self.factory_inspection is None or not self.factory_inspection.is_stock_xs3003:
            messagebox.showerror(
                "Invalid Factory Firmware",
                "Please select a valid factory XS3003 OS.syx (OS 3.0.03) file first.",
                parent=self.root,
            )
            return

        out_str = self.var_output_path.get().strip()
        if not out_str:
            out_path = self.factory_inspection.path.parent / f"xstation_xos_v{self.version_str}.syx"
            self.var_output_path.set(str(out_path))
        else:
            out_path = Path(out_str)

        try:
            if out_path.resolve() == self.factory_inspection.path.resolve():
                messagebox.showerror(
                    "Protect Factory Backup",
                    "The output file path is the same as your factory XS3003 OS.syx!\n\n"
                    "Please choose a different output filename so your original factory firmware stays untouched.",
                    parent=self.root,
                )
                return
        except Exception:
            pass

        self.is_patching = True
        self.var_patch_status.set("Assembling clean-room DSP56367 & patching firmware...")
        self.lbl_patch_status.configure(style="Muted.TLabel")
        self._update_button_states()
        self._log(f"Starting X-OS v{self.version_str} build & patch -> {out_path}")

        factory_path = self.factory_inspection.path

        def worker() -> None:
            try:
                res = patch_factory_firmware(factory_path, out_path, resource_root=RESOURCE_ROOT)
                self.ui_queue.put(("patch_ok", res))
            except Exception as exc:
                self.ui_queue.put(("patch_err", str(exc)))

        threading.Thread(target=worker, daemon=True).start()

    # ------------------------------------------------------------------
    # Step 3: MIDI Device Enumeration & SysEx Transmission
    # ------------------------------------------------------------------

    def _refresh_midi_devices(self, *, initial: bool = False) -> None:
        prev_name = self.var_midi_device.get()
        devices = midi_sysex.list_midi_outputs()
        self.midi_devices = devices

        if not devices:
            self.cmb_midi.configure(values=["(No MIDI output devices found)"])
            self.cmb_midi.current(0)
            backend_key, backend_desc = midi_sysex.get_active_backend()
            if backend_key == "none":
                self.var_midi_hint.set(backend_desc)
                self.lbl_midi_hint.configure(style="Err.TLabel")
            else:
                self.var_midi_hint.set(
                    "Connect your X-Station via USB or plug in a 5-pin DIN MIDI interface, then click Refresh Devices."
                )
                self.lbl_midi_hint.configure(style="Warn.TLabel")
            if not initial:
                self._log("MIDI refresh: no MIDI output devices detected.")
        else:
            names = [d.name for d in devices]
            self.cmb_midi.configure(values=names)
            if prev_name in names:
                self.cmb_midi.current(names.index(prev_name))
            else:
                pref = midi_sysex.pick_preferred_device_index(devices)
                self.cmb_midi.current(max(0, pref))
            self._on_midi_device_changed()
            if not initial:
                self._log(f"MIDI refresh: found {len(devices)} output(s): {', '.join(names)}")

        self._update_button_states()

    def _get_selected_midi_device(self) -> midi_sysex.MidiDevice | None:
        if not self.midi_devices:
            return None
        idx = self.cmb_midi.current()
        if 0 <= idx < len(self.midi_devices):
            return self.midi_devices[idx]
        return None

    def _on_midi_device_changed(self) -> None:
        dev = self._get_selected_midi_device()
        if dev is None:
            self.var_midi_hint.set("No MIDI output device selected.")
            self.lbl_midi_hint.configure(style="Warn.TLabel")
        elif dev.is_xstation_candidate:
            self.var_midi_hint.set(
                f"✔  X-Station USB MIDI selected ({dev.name}) — On the powered-on synth, press GLOBAL and scroll to 'New OS from USB...' "
                "(NOTE: the STEREO+INPUT+PHANTOM power-on combo does NOT work over USB)."
            )
            self.lbl_midi_hint.configure(style="Ok.TLabel")
        elif dev.is_software_synth:
            self.var_midi_hint.set(
                f"⚠  '{dev.name}' is a software synth, NOT hardware! Choose X-Station USB MIDI or a 5-pin DIN MIDI interface."
            )
            self.lbl_midi_hint.configure(style="Warn.TLabel")
        else:
            self.var_midi_hint.set(
                f"External MIDI interface selected ({dev.name}) — Connect MIDI OUT → X-Station 5-pin DIN MIDI IN, "
                "and hold STEREO + INPUT + PHANTOM while powering ON."
            )
            self.lbl_midi_hint.configure(style="Muted.TLabel")
        self._update_button_states()

    def _choose_other_syx_to_send(self) -> None:
        path_str = filedialog.askopenfilename(
            parent=self.root,
            title="Choose an X-Station OS .syx File to Transmit (Patched X-OS or Factory Backup)",
            initialdir=str(USER_WORK_DIR),
            filetypes=[("MIDI SysEx Firmware (*.syx)", "*.syx"), ("All Files (*.*)", "*.*")],
        )
        if not path_str:
            return
        path = Path(path_str)
        try:
            insp = inspect_syx_file(path)
            raw = path.read_bytes()
            msgs = midi_sysex.split_and_validate_sysex(raw)
        except Exception as exc:
            messagebox.showerror("Invalid SysEx File", f"Could not load {path.name}:\n\n{exc}", parent=self.root)
            return

        self.ready_syx_path = path
        self.ready_syx_messages = msgs
        self.ready_syx_rcve = insp.rcve_label
        kind = "Factory XS3003 OS" if insp.is_stock_xs3003 else ("X-OS Firmware" if insp.is_xos_build else "X-Station OS")
        self.ready_syx_label = f"{path.name}  [{kind} — {insp.rcve_label}, {len(msgs)} packets, {len(raw):,} B]"
        self.var_send_file.set(f"✔  {self.ready_syx_label}")
        self.lbl_send_file.configure(style="Ok.TLabel")
        self._log(f"Loaded .syx for transmission: {path} ({kind}, {insp.rcve_label}, Grand CS 0x{insp.grand_checksum:09X})")
        self._update_button_states()

    def _get_selected_delay_ms(self) -> int:
        chosen = self.var_speed.get()
        for label, ms in SPEED_PRESETS:
            if label == chosen:
                return ms
        return SPEED_PRESETS[0][1]

    def _start_send(self) -> None:
        dev = self._get_selected_midi_device()
        if dev is None:
            messagebox.showerror("No MIDI Device", "Please select a MIDI output device first.", parent=self.root)
            return
        if not self.ready_syx_messages or self.ready_syx_path is None:
            messagebox.showerror("No Firmware Ready", "Please patch the firmware in Step 2 first.", parent=self.root)
            return

        delay_ms = self._get_selected_delay_ms()
        est_sec = int(round((START_PACKET_DELAY_MS + max(0, len(self.ready_syx_messages) - 2) * delay_ms) / 1000.0))

        extra_sw_warn = ""
        if dev.is_software_synth:
            extra_sw_warn = (
                f"\n⚠ WARNING: '{dev.name}' appears to be a built-in software synthesizer, "
                "not a physical X-Station or MIDI interface!\n"
            )

        if dev.is_xstation_candidate:
            mode_line = "• USB MIDI mode: synth powered ON → press GLOBAL → scroll to 'New OS from USB...'"
        else:
            mode_line = "• 5-Pin DIN Bootloader mode: hold STEREO + INPUT + PHANTOM while powering ON (DIN MIDI IN)"

        confirm = messagebox.askyesno(
            "Confirm Firmware Transmission",
            f"Ready to transmit firmware over MIDI:\n\n"
            f"  File:     {self.ready_syx_path.name}\n"
            f"  LCD Tag:  {self.ready_syx_rcve}\n"
            f"  Packets:  {len(self.ready_syx_messages)} SysEx messages\n"
            f"  Device:   {dev.name}\n"
            f"  Pacing:   {delay_ms} ms/packet (est. ~{est_sec} seconds)\n"
            f"{extra_sw_warn}\n"
            "Before clicking Yes:\n"
            f"  {mode_line}\n"
            "  • Confirm all other DAWs / MIDI apps are closed\n"
            "  • Do NOT power off or disconnect cables during transmission\n"
            "  • Remember: if a flash fails or the unit won't boot, recovery is ONLY possible via "
            "STEREO + INPUT + PHANTOM at power-on over 5-pin DIN MIDI\n\n"
            "Start sending firmware now?",
            icon="warning",
            parent=self.root,
        )
        if not confirm:
            return

        self.is_sending = True
        self.cancel_event.clear()
        self.send_start_time = time.monotonic()
        self.progress_bar["value"] = 0.0
        self.var_progress_text.set(f"Sending packet 0 / {len(self.ready_syx_messages)} (0%)...")
        self._update_button_states()

        msgs = list(self.ready_syx_messages)
        target_name = self.ready_syx_path.name
        rcve = self.ready_syx_rcve
        self._log(
            f"Transmitting {target_name} ({rcve}, {len(msgs)} packets) -> '{dev.name}' "
            f"[start={START_PACKET_DELAY_MS}ms, gap={delay_ms}ms]"
        )

        def progress_cb(pkt: int, total: int, sent_b: int, total_b: int) -> None:
            self.ui_queue.put(("send_progress", pkt, total, sent_b, total_b))

        def worker() -> None:
            try:
                midi_sysex.send_sysex_messages(
                    dev,
                    msgs,
                    start_delay_ms=START_PACKET_DELAY_MS,
                    inter_packet_delay_ms=delay_ms,
                    progress_cb=progress_cb,
                    cancel_event=self.cancel_event,
                )
                self.ui_queue.put(("send_ok", target_name, dev.name, len(msgs), rcve))
            except midi_sysex.MidiCancelled as exc:
                self.ui_queue.put(("send_cancelled", str(exc)))
            except Exception as exc:
                self.ui_queue.put(("send_err", str(exc)))

        threading.Thread(target=worker, daemon=True).start()

    def _cancel_send(self) -> None:
        if not self.is_sending:
            return
        if messagebox.askyesno(
            "Cancel Firmware Transfer?",
            "A firmware transmission is currently in progress!\n\n"
            "Cancelling mid-transfer can leave the X-Station OS incomplete. If the unit fails to boot "
            "afterward, you will ONLY be able to recover by holding STEREO + INPUT + PHANTOM during "
            "power-on and flashing over a 5-pin DIN MIDI interface.\n\n"
            "Are you sure you want to cancel?",
            icon="warning",
            parent=self.root,
        ):
            self.cancel_event.set()
            self.var_progress_text.set("Cancelling transmission...")
            self._log("User requested cancellation of MIDI transfer...")

    # ------------------------------------------------------------------
    # UI Queue & State Management
    # ------------------------------------------------------------------

    def _poll_ui_queue(self) -> None:
        if self._closing:
            return
        try:
            while True:
                item = self.ui_queue.get_nowait()
                kind = item[0]

                if kind == "patch_ok":
                    res: PatchResult = item[1]
                    self.is_patching = False
                    self.ready_syx_path = res.output_path
                    self.ready_syx_messages = res.messages
                    self.ready_syx_rcve = res.rcve_label
                    self.ready_syx_label = (
                        f"{res.output_path.name}  [X-OS v{res.version_str} — {res.rcve_label}, "
                        f"{len(res.messages)} packets, {len(res.syx_bytes):,} B]"
                    )
                    self.var_patch_status.set(
                        f"✔  PASS — {res.word_count:,}/{res.max_words:,} P-words | "
                        f"{res.n_overrides} LCD overrides | Checksum 0x{res.grand_checksum:09X}"
                    )
                    self.lbl_patch_status.configure(style="Ok.TLabel")
                    self.var_send_file.set(f"✔  {self.ready_syx_label}")
                    self.lbl_send_file.configure(style="Ok.TLabel")

                    self._log(res.build_log)
                    self._log(f"SHA-256: {res.sha256}")
                    self._log(f"Saved verified firmware to: {res.output_path}")
                    self._update_button_states()

                elif kind == "patch_err":
                    err_msg = item[1]
                    self.is_patching = False
                    self.var_patch_status.set(f"✖  Patch failed: {err_msg}")
                    self.lbl_patch_status.configure(style="Err.TLabel")
                    self._log(f"PATCH ERROR: {err_msg}")
                    self._update_button_states()
                    messagebox.showerror("Patch Failed", f"Could not patch firmware:\n\n{err_msg}", parent=self.root)

                elif kind == "send_progress":
                    _, pkt, total, sent_b, total_b = item
                    pct = (100.0 * pkt / total) if total else 0.0
                    elapsed = max(0.001, time.monotonic() - self.send_start_time)
                    eta = (elapsed / pkt) * (total - pkt) if pkt > 0 else 0.0
                    self.progress_bar["value"] = pct
                    self.var_progress_text.set(
                        f"Packet {pkt} / {total} ({pct:.0f}%)  •  {sent_b:,} / {total_b:,} B  •  ETA ~{eta:.0f}s"
                    )

                elif kind == "send_ok":
                    _, fname, dev_name, total_pkts, rcve = item
                    elapsed = time.monotonic() - self.send_start_time
                    self.is_sending = False
                    self.progress_bar["value"] = 100.0
                    self.var_progress_text.set(f"✔  Complete! Sent {total_pkts} packets in {elapsed:.1f}s.")
                    self._log(f"SUCCESS: Sent {fname} ({total_pkts} packets) to '{dev_name}' in {elapsed:.1f}s.")
                    self._update_button_states()
                    messagebox.showinfo(
                        "Transmission Complete",
                        f"Successfully sent {fname} ({total_pkts} packets) to '{dev_name}'!\n\n"
                        "Next steps:\n"
                        "  1. Wait for the X-Station LCD to finish verifying and rebooting into 'XStation XOS'.\n"
                        "  2. Remember: old presets will NOT sound the same — start from an Init patch "
                        "or load premade X-OS compatible presets for best results!\n"
                        "  3. Tip: on Init patches, raise 'Dist Mix    :' > 0 on Distortion Page 1 to hear Distortion.",
                        parent=self.root,
                    )

                elif kind == "send_cancelled":
                    msg = item[1]
                    self.is_sending = False
                    self.var_progress_text.set("Cancelled by user.")
                    self._log(f"CANCELLED: {msg}")
                    self._update_button_states()

                elif kind == "send_err":
                    err_msg = item[1]
                    self.is_sending = False
                    self.var_progress_text.set("Transfer failed — see log.")
                    self._log(f"MIDI SEND ERROR: {err_msg}")
                    self._update_button_states()
                    messagebox.showerror(
                        "MIDI Transmission Failed",
                        f"Firmware transmission failed:\n\n{err_msg}\n\n"
                        "Tip: Close other MIDI/DAW apps, verify your update mode (USB: GLOBAL → 'New OS from USB...'; "
                        "5-pin DIN: STEREO + INPUT + PHANTOM at power-on), or try 'Extra Safe (300 ms/packet)' pacing.\n\n"
                        "If the synth fails to boot after an interrupted transfer, recover using STEREO + INPUT + PHANTOM "
                        "at power-on via a 5-pin DIN MIDI interface.",
                        parent=self.root,
                    )
        except queue.Empty:
            pass
        finally:
            if not self._closing:
                try:
                    self._poll_after_id = self.root.after(40, self._poll_ui_queue)
                except tk.TclError:
                    pass

    # ------------------------------------------------------------------
    # Large High-DPI Safety Acknowledgement Checkbox Helpers
    # ------------------------------------------------------------------

    def _toggle_ack(self) -> None:
        if not self.ack_enabled:
            return
        self.var_ack.set(not self.var_ack.get())
        self._redraw_ack_box()
        self._update_button_states()

    def _redraw_ack_box(self) -> None:
        checked = self.var_ack.get()
        enabled = self.ack_enabled
        s = self.ack_box_size

        if not enabled:
            card_bg = "#F1F5F9"
            card_border = "#CBD5E1"
            txt_fg = "#64748B"
            box_fill = "#94A3B8" if checked else "#E2E8F0"
            box_outline = "#94A3B8"
        elif checked:
            card_bg = "#ECFDF5"
            card_border = "#059669"
            txt_fg = "#064E3B"
            box_fill = "#059669"
            box_outline = "#047857"
        else:
            card_bg = "#FFFBEB"
            card_border = "#D97706"
            txt_fg = "#0F172A"
            box_fill = "#FFFFFF"
            box_outline = "#B45309"

        cursor = "hand2" if enabled else "arrow"
        self.ack_frame.configure(bg=card_bg, highlightbackground=card_border, cursor=cursor)
        self.ack_canvas.configure(bg=card_bg, cursor=cursor)
        self.ack_label.configure(bg=card_bg, fg=txt_fg, cursor=cursor)

        self.ack_canvas.delete("all")
        self.ack_canvas.create_rectangle(3, 3, s - 3, s - 3, fill=box_fill, outline=box_outline, width=3)
        if checked:
            self.ack_canvas.create_line(
                int(s * 0.24),
                int(s * 0.52),
                int(s * 0.43),
                int(s * 0.72),
                int(s * 0.78),
                int(s * 0.28),
                fill="#FFFFFF",
                width=5,
                capstyle="round",
                joinstyle="round",
            )

    def _update_button_states(self) -> None:
        busy = self.is_patching or self.is_sending
        can_patch = (
            not busy
            and self.source_ok
            and self.factory_inspection is not None
            and self.factory_inspection.is_stock_xs3003
        )
        can_send = (
            not busy
            and bool(self.ready_syx_messages)
            and self._get_selected_midi_device() is not None
            and self.var_ack.get()
        )

        self.btn_browse_factory.configure(state="disabled" if busy else "normal")
        self.btn_browse_output.configure(state="disabled" if busy else "normal")
        self.ent_factory.configure(state="disabled" if busy else "normal")
        self.ent_output.configure(state="disabled" if busy else "normal")
        self.btn_patch.configure(state="normal" if can_patch else "disabled")

        self.btn_choose_other.configure(state="disabled" if busy else "normal")
        self.btn_refresh_midi.configure(state="disabled" if busy else "normal")
        self.cmb_midi.configure(state="disabled" if busy else "readonly")
        self.cmb_speed.configure(state="disabled" if busy else "readonly")
        self.ack_enabled = not self.is_sending
        self._redraw_ack_box()

        self.btn_send.configure(state="normal" if can_send else "disabled")
        self.btn_cancel.configure(state="normal" if self.is_sending else "disabled")

    def _on_close(self) -> None:
        if self.is_sending:
            if not messagebox.askyesno(
                "Transmission In Progress",
                "Firmware is currently being sent to the X-Station!\n\n"
                "Closing now will abort the transfer mid-flash. If the unit fails to boot afterward, "
                "recovery is ONLY possible via STEREO + INPUT + PHANTOM at power-on over 5-pin DIN MIDI.\n\n"
                "Are you sure you want to exit?",
                icon="warning",
                parent=self.root,
            ):
                return
            self.cancel_event.set()
        self._closing = True
        if self._poll_after_id is not None:
            try:
                self.root.after_cancel(self._poll_after_id)
            except tk.TclError:
                pass
            self._poll_after_id = None
        self.root.quit()
        self.root.destroy()


def _enable_windows_dpi_awareness() -> None:
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            try:
                import ctypes

                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass


def _run_self_test(factory_syx: Path, output_syx: Path) -> int:
    """Headless verification hook (used to test frozen --onefile .exe builds in isolation)."""
    res = patch_factory_firmware(factory_syx, output_syx, resource_root=RESOURCE_ROOT)
    devs = midi_sysex.list_midi_outputs()
    result_file = output_syx.with_suffix(".selftest.txt")
    result_file.write_text(
        f"PASS\n"
        f"frozen={IS_FROZEN}\n"
        f"version={res.version_str}\n"
        f"rcve={res.rcve_label}\n"
        f"words={res.word_count}/{res.max_words}\n"
        f"overrides={res.n_overrides}\n"
        f"grand_checksum=0x{res.grand_checksum:09X}\n"
        f"sha256={res.sha256}\n"
        f"midi_devices={len(devs)}:{','.join(d.name for d in devs)}\n",
        encoding="utf-8",
    )
    return 0


def main() -> None:
    if len(sys.argv) == 4 and sys.argv[1] == "--self-test":
        raise SystemExit(_run_self_test(Path(sys.argv[2]), Path(sys.argv[3])))

    _enable_windows_dpi_awareness()
    root = tk.Tk()
    XOSPatcherApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
