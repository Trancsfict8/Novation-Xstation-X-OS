#!/usr/bin/env python3
"""
Cross-platform, zero-dependency MIDI SysEx output helper for Novation X-Station X-OS.

Backends (selected automatically):
  - Windows: native `winmm.dll` via ctypes (zero pip dependencies)
  - Cross-platform fallback: `mido` + `python-rtmidi` if installed
  - Linux fallback: `amidi` (alsa-utils) CLI if available
"""

from __future__ import annotations

import ctypes
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable


ProgressCallback = Callable[[int, int, int, int], None]
# progress_cb(packet_index_1based, total_packets, bytes_sent, total_bytes)


SOFTWARE_SYNTH_HINTS = (
    "microsoft gs wavetable",
    "microsoft midi mapper",
    "midi through",
    "iac driver",
)

XSTATION_HINTS = (
    "xstation",
    "x-station",
    "novation",
)


@dataclass(frozen=True)
class MidiDevice:
    """Represents a discoverable MIDI output port."""

    device_id: int | str
    name: str
    backend: str

    @property
    def is_software_synth(self) -> bool:
        low = self.name.lower()
        return any(hint in low for hint in SOFTWARE_SYNTH_HINTS)

    @property
    def is_xstation_candidate(self) -> bool:
        low = self.name.lower()
        return any(hint in low for hint in XSTATION_HINTS)


class MidiError(RuntimeError):
    """Raised when MIDI device enumeration or SysEx transmission fails."""


class MidiCancelled(MidiError):
    """Raised when SysEx transmission is cancelled by the user."""


def split_and_validate_sysex(data: bytes) -> list[bytes]:
    """Split a raw .syx payload into individual F0..F7 SysEx messages and validate framing."""
    msgs: list[bytes] = []
    i = 0
    n = len(data)
    while i < n:
        if data[i] != 0xF0:
            raise ValueError(f"Expected SysEx start byte 0xF0 at offset {i}, found 0x{data[i]:02X}")
        end = data.find(b"\xF7", i + 1)
        if end == -1:
            raise ValueError(f"Unterminated SysEx message starting at offset {i}")
        msg = data[i : end + 1]
        for rel, b in enumerate(msg[1:-1], 1):
            if b & 0x80:
                raise ValueError(
                    f"Invalid non-7-bit byte 0x{b:02X} inside SysEx message #{len(msgs)} at byte {rel}"
                )
        msgs.append(msg)
        i = end + 1
    if not msgs:
        raise ValueError("SysEx data contains zero messages")
    return msgs


def _interruptible_sleep(seconds: float, cancel_event: threading.Event | None) -> None:
    """Sleep for `seconds` while remaining responsive to `cancel_event`."""
    if seconds <= 0:
        return
    if cancel_event is None:
        time.sleep(seconds)
        return
    if cancel_event.wait(timeout=seconds):
        raise MidiCancelled("Transmission cancelled by user.")


# ---------------------------------------------------------------------------
# Backend 1: Native Windows Multimedia API (winmm.dll) — Zero Dependencies
# ---------------------------------------------------------------------------

if sys.platform == "win32":
    from ctypes import wintypes

    MMSYSERR_NOERROR = 0
    MIDIERR_STILLPLAYING = 65
    MHDR_DONE = 0x00000001
    MHDR_PREPARED = 0x00000002
    CALLBACK_NULL = 0x00000000

    # Per Windows SDK <mmsystem.h> (#include <pshpack1.h>), multimedia structs
    # use 1-byte packing on both 32-bit and 64-bit Windows.
    class _MIDIOUTCAPSW(ctypes.Structure):
        _pack_ = 1
        _fields_ = [
            ("wMid", wintypes.WORD),
            ("wPid", wintypes.WORD),
            ("vDriverVersion", wintypes.UINT),
            ("szPname", wintypes.WCHAR * 32),
            ("wTechnology", wintypes.WORD),
            ("wVoices", wintypes.WORD),
            ("wNotes", wintypes.WORD),
            ("wChannelMask", wintypes.WORD),
            ("dwSupport", wintypes.DWORD),
        ]

    class _MIDIHDR(ctypes.Structure):
        _pack_ = 1
        _fields_ = [
            ("lpData", ctypes.c_char_p),
            ("dwBufferLength", wintypes.DWORD),
            ("dwBytesRecorded", wintypes.DWORD),
            ("dwUser", ctypes.c_size_t),
            ("dwFlags", wintypes.DWORD),
            ("lpNext", ctypes.c_void_p),
            ("reserved", ctypes.c_size_t),
            ("dwOffset", wintypes.DWORD),
            ("dwReserved", ctypes.c_size_t * 8),
        ]

    _winmm = ctypes.WinDLL("winmm")
    _winmm.midiOutGetNumDevs.argtypes = []
    _winmm.midiOutGetNumDevs.restype = wintypes.UINT

    _winmm.midiOutGetDevCapsW.argtypes = [ctypes.c_size_t, ctypes.POINTER(_MIDIOUTCAPSW), wintypes.UINT]
    _winmm.midiOutGetDevCapsW.restype = wintypes.UINT

    _winmm.midiOutGetErrorTextW.argtypes = [wintypes.UINT, wintypes.LPWSTR, wintypes.UINT]
    _winmm.midiOutGetErrorTextW.restype = wintypes.UINT

    _winmm.midiOutOpen.argtypes = [
        ctypes.POINTER(ctypes.c_void_p),
        wintypes.UINT,
        ctypes.c_size_t,
        ctypes.c_size_t,
        wintypes.DWORD,
    ]
    _winmm.midiOutOpen.restype = wintypes.UINT

    _winmm.midiOutClose.argtypes = [ctypes.c_void_p]
    _winmm.midiOutClose.restype = wintypes.UINT

    _winmm.midiOutReset.argtypes = [ctypes.c_void_p]
    _winmm.midiOutReset.restype = wintypes.UINT

    _winmm.midiOutPrepareHeader.argtypes = [ctypes.c_void_p, ctypes.POINTER(_MIDIHDR), wintypes.UINT]
    _winmm.midiOutPrepareHeader.restype = wintypes.UINT

    _winmm.midiOutUnprepareHeader.argtypes = [ctypes.c_void_p, ctypes.POINTER(_MIDIHDR), wintypes.UINT]
    _winmm.midiOutUnprepareHeader.restype = wintypes.UINT

    _winmm.midiOutLongMsg.argtypes = [ctypes.c_void_p, ctypes.POINTER(_MIDIHDR), wintypes.UINT]
    _winmm.midiOutLongMsg.restype = wintypes.UINT

    def _winmm_error_text(code: int) -> str:
        buf = ctypes.create_unicode_buffer(256)
        if _winmm.midiOutGetErrorTextW(code, buf, len(buf)) == MMSYSERR_NOERROR:
            return f"{buf.value} (code {code})"
        return f"WinMM error code {code}"

    def _winmm_list_outputs() -> list[MidiDevice]:
        count = _winmm.midiOutGetNumDevs()
        devices: list[MidiDevice] = []
        for idx in range(count):
            caps = _MIDIOUTCAPSW()
            rc = _winmm.midiOutGetDevCapsW(idx, ctypes.byref(caps), ctypes.sizeof(caps))
            if rc == MMSYSERR_NOERROR:
                devices.append(MidiDevice(device_id=idx, name=caps.szPname, backend="winmm"))
        return devices

    def _winmm_send_sysex(
        device: MidiDevice,
        messages: list[bytes],
        start_delay_ms: int,
        inter_packet_delay_ms: int,
        progress_cb: ProgressCallback | None,
        cancel_event: threading.Event | None,
    ) -> None:
        handle = ctypes.c_void_p()
        rc = _winmm.midiOutOpen(ctypes.byref(handle), int(device.device_id), 0, 0, CALLBACK_NULL)
        if rc != MMSYSERR_NOERROR:
            raise MidiError(
                f"Could not open MIDI device '{device.name}': {_winmm_error_text(rc)}.\n"
                "Make sure no other DAW or MIDI utility (e.g. MIDI-OX) is currently using this port."
            )

        total_packets = len(messages)
        total_bytes = sum(len(m) for m in messages)
        sent_bytes = 0

        try:
            for idx, msg in enumerate(messages):
                if cancel_event is not None and cancel_event.is_set():
                    raise MidiCancelled("Transmission cancelled by user.")

                buf = ctypes.create_string_buffer(msg, len(msg))
                hdr = _MIDIHDR()
                hdr.lpData = ctypes.cast(buf, ctypes.c_char_p)
                hdr.dwBufferLength = len(msg)
                hdr.dwBytesRecorded = len(msg)
                hdr.dwFlags = 0

                rc = _winmm.midiOutPrepareHeader(handle, ctypes.byref(hdr), ctypes.sizeof(hdr))
                if rc != MMSYSERR_NOERROR:
                    raise MidiError(f"Packet {idx + 1}/{total_packets}: midiOutPrepareHeader failed: {_winmm_error_text(rc)}")

                try:
                    rc = _winmm.midiOutLongMsg(handle, ctypes.byref(hdr), ctypes.sizeof(hdr))
                    if rc != MMSYSERR_NOERROR:
                        raise MidiError(f"Packet {idx + 1}/{total_packets}: midiOutLongMsg failed: {_winmm_error_text(rc)}")

                    deadline = time.monotonic() + 10.0
                    while not (hdr.dwFlags & MHDR_DONE):
                        if cancel_event is not None and cancel_event.is_set():
                            _winmm.midiOutReset(handle)
                            raise MidiCancelled("Transmission cancelled by user.")
                        if time.monotonic() > deadline:
                            _winmm.midiOutReset(handle)
                            raise MidiError(
                                f"Packet {idx + 1}/{total_packets}: Timed out waiting for MIDI device '{device.name}'."
                            )
                        time.sleep(0.001)
                finally:
                    for _ in range(50):
                        urc = _winmm.midiOutUnprepareHeader(handle, ctypes.byref(hdr), ctypes.sizeof(hdr))
                        if urc != MIDIERR_STILLPLAYING:
                            break
                        time.sleep(0.002)

                sent_bytes += len(msg)
                if progress_cb is not None:
                    progress_cb(idx + 1, total_packets, sent_bytes, total_bytes)

                if idx < total_packets - 1:
                    delay_ms = start_delay_ms if idx == 0 else inter_packet_delay_ms
                    _interruptible_sleep(delay_ms / 1000.0, cancel_event)
        finally:
            try:
                _winmm.midiOutReset(handle)
            finally:
                _winmm.midiOutClose(handle)


# ---------------------------------------------------------------------------
# Backend 2: Optional `mido` + `python-rtmidi` (Cross-Platform)
# ---------------------------------------------------------------------------

def _mido_rtmidi_available() -> bool:
    try:
        import mido  # type: ignore
        import rtmidi  # type: ignore # noqa: F401
        _ = mido.get_output_names()
        return True
    except Exception:
        return False


def _mido_list_outputs() -> list[MidiDevice]:
    import mido  # type: ignore

    return [MidiDevice(device_id=name, name=name, backend="mido") for name in mido.get_output_names()]


def _mido_send_sysex(
    device: MidiDevice,
    messages: list[bytes],
    start_delay_ms: int,
    inter_packet_delay_ms: int,
    progress_cb: ProgressCallback | None,
    cancel_event: threading.Event | None,
) -> None:
    import mido  # type: ignore

    total_packets = len(messages)
    total_bytes = sum(len(m) for m in messages)
    sent_bytes = 0

    try:
        port = mido.open_output(str(device.device_id))
    except Exception as exc:
        raise MidiError(f"Could not open MIDI device '{device.name}': {exc}") from exc

    with port:
        for idx, msg_bytes in enumerate(messages):
            if cancel_event is not None and cancel_event.is_set():
                raise MidiCancelled("Transmission cancelled by user.")
            syx_msg = mido.Message("sysex", data=list(msg_bytes[1:-1]))
            port.send(syx_msg)
            sent_bytes += len(msg_bytes)
            if progress_cb is not None:
                progress_cb(idx + 1, total_packets, sent_bytes, total_bytes)
            if idx < total_packets - 1:
                delay_ms = start_delay_ms if idx == 0 else inter_packet_delay_ms
                _interruptible_sleep(delay_ms / 1000.0, cancel_event)


# ---------------------------------------------------------------------------
# Backend 3: Linux `amidi` CLI fallback (alsa-utils)
# ---------------------------------------------------------------------------

def _amidi_available() -> bool:
    return sys.platform.startswith("linux") and shutil.which("amidi") is not None


def _amidi_list_outputs() -> list[MidiDevice]:
    res = subprocess.run(["amidi", "-l"], capture_output=True, text=True, check=False)
    if res.returncode != 0:
        return []
    devices: list[MidiDevice] = []
    for line in res.stdout.splitlines():
        m = re.match(r"^\s*([IO]{1,2})\s+(hw:[^\s]+)\s+(.+?)\s*$", line)
        if m and "O" in m.group(1):
            port_id, name = m.group(2), m.group(3)
            devices.append(MidiDevice(device_id=port_id, name=f"{name} ({port_id})", backend="amidi"))
    return devices


def _amidi_send_sysex(
    device: MidiDevice,
    messages: list[bytes],
    start_delay_ms: int,
    inter_packet_delay_ms: int,
    progress_cb: ProgressCallback | None,
    cancel_event: threading.Event | None,
) -> None:
    total_packets = len(messages)
    total_bytes = sum(len(m) for m in messages)
    sent_bytes = 0

    with tempfile.TemporaryDirectory(prefix="xos_amidi_") as tmp:
        pkt_path = Path(tmp) / "pkt.syx"
        for idx, msg in enumerate(messages):
            if cancel_event is not None and cancel_event.is_set():
                raise MidiCancelled("Transmission cancelled by user.")
            pkt_path.write_bytes(msg)
            res = subprocess.run(
                ["amidi", "-p", str(device.device_id), "-s", str(pkt_path)],
                capture_output=True,
                text=True,
                check=False,
            )
            if res.returncode != 0:
                err = (res.stderr or res.stdout).strip() or f"exit code {res.returncode}"
                raise MidiError(f"Packet {idx + 1}/{total_packets}: amidi failed: {err}")
            sent_bytes += len(msg)
            if progress_cb is not None:
                progress_cb(idx + 1, total_packets, sent_bytes, total_bytes)
            if idx < total_packets - 1:
                delay_ms = start_delay_ms if idx == 0 else inter_packet_delay_ms
                _interruptible_sleep(delay_ms / 1000.0, cancel_event)


# ---------------------------------------------------------------------------
# Public Unified API
# ---------------------------------------------------------------------------

def get_active_backend() -> tuple[str, str]:
    """Return (backend_key, human_readable_description)."""
    if sys.platform == "win32":
        return "winmm", "Windows Multimedia MIDI (winmm.dll, built-in)"
    if _mido_rtmidi_available():
        return "mido", "mido + python-rtmidi"
    if _amidi_available():
        return "amidi", "Linux ALSA (amidi CLI)"
    return (
        "none",
        "No MIDI output backend available (install `pip install mido python-rtmidi`, "
        "or save the patched .syx and send with SysEx Librarian / MIDI-OX)",
    )


def list_midi_outputs() -> list[MidiDevice]:
    """Discover all currently connected MIDI output devices."""
    backend, _ = get_active_backend()
    if backend == "winmm":
        return _winmm_list_outputs()
    if backend == "mido":
        return _mido_list_outputs()
    if backend == "amidi":
        return _amidi_list_outputs()
    return []


def pick_preferred_device_index(devices: list[MidiDevice]) -> int:
    """Choose the best default MIDI port index (X-Station first, then first hardware interface)."""
    if not devices:
        return -1
    for i, dev in enumerate(devices):
        if dev.is_xstation_candidate:
            return i
    for i, dev in enumerate(devices):
        if not dev.is_software_synth:
            return i
    return 0


def send_sysex_messages(
    device: MidiDevice,
    messages: list[bytes],
    *,
    start_delay_ms: int = 500,
    inter_packet_delay_ms: int = 200,
    progress_cb: ProgressCallback | None = None,
    cancel_event: threading.Event | None = None,
) -> None:
    """Transmit a list of validated F0..F7 SysEx messages sequentially to `device`."""
    if not messages:
        raise ValueError("No SysEx messages to transmit.")

    if device.backend == "winmm" and sys.platform == "win32":
        _winmm_send_sysex(
            device, messages, start_delay_ms, inter_packet_delay_ms, progress_cb, cancel_event
        )
    elif device.backend == "mido":
        _mido_send_sysex(
            device, messages, start_delay_ms, inter_packet_delay_ms, progress_cb, cancel_event
        )
    elif device.backend == "amidi":
        _amidi_send_sysex(
            device, messages, start_delay_ms, inter_packet_delay_ms, progress_cb, cancel_event
        )
    else:
        raise MidiError(
            f"Unsupported or unavailable MIDI backend {device.backend!r}. "
            "You can still save the patched .syx file and transmit it with MIDI-OX or SysEx Librarian."
        )
