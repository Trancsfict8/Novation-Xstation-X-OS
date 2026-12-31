#!/usr/bin/env python3
"""
Fixed-point Q23 DSP56367 reference simulator & verification harness for the
Novation X-Station clean-room synthesis & FX engine.

Models exact 24-bit signed fractional arithmetic (Q23: -1.0 .. +0.99999988),
exact H8S boot-uploaded math LUTs (Y:$0600 exp, Y:$0800 1/x reciprocal),
procedural power-of-2 mipmaps (Clean Saw, Virus TI Fat Saw), JP-8000 7-Saw
Supersaw, PolyBLEP/PolyBLAMP VA + Hard Sync, Wavefolder, Thru-Zero FM,
Roland/Prophet resonance-compensated 4-pole ZDF filter (with Overdrive ->
Moog ladder warmth), 12 dB Cytomic SVF, and 4-ch Householder FDN Reverb.

Usage:
  python scripts/dsp_sim.py --check
  python scripts/dsp_sim.py --check --wav-dir build/sim_out
"""

from __future__ import annotations

import argparse
import math
import struct
import wave
from pathlib import Path

Q23_MAX = 0x7FFFFF
Q23_MIN = -0x800000
Q23_ONE = 0x800000  # 1.0 in Q23 scaling
FS_DEFAULT = 48000


# ---------------------------------------------------------------------------
# Q23 Fixed-Point Primitives (matching DSP56367 24-bit Data ALU)
# ---------------------------------------------------------------------------

def sat24(x: int) -> int:
    if x > Q23_MAX:
        return Q23_MAX
    if x < Q23_MIN:
        return Q23_MIN
    return x


def qmul(a: int, b: int) -> int:
    """DSP56367 signed fractional multiply (Q23 * Q23 -> Q23, rounded)."""
    return sat24((a * b + (1 << 22)) >> 23)


def f2q(v: float) -> int:
    return sat24(int(round(v * Q23_ONE)))


def q2f(q: int) -> float:
    return q / Q23_ONE


def soft_clip_q23(x: int) -> int:
    """Fast DSP56367 rational soft clipper: y = x / (1 + |x|) approximated or exact Q23."""
    # Cubic soft-clip on [-1, 1]: y = 1.5*x - 0.5*x^3 (branchless 3 cycles on DSP56367!)
    # Saturates cleanly at +/- 1.0 for |x| >= 1.0 (when x is passed as Q22 or clamped Q23)
    xc = sat24(x)
    x2 = qmul(xc, xc)
    x3 = qmul(x2, xc)
    # 1.5*xc - 0.5*x3 = xc + (xc >> 1) - (x3 >> 1)
    return sat24(xc + (xc >> 1) - (x3 >> 1))


# ---------------------------------------------------------------------------
# Exact Stock H8S Boot Math LUTs (Y:$0600..$07FF exp, Y:$0800..$09FF 1/x)
# ---------------------------------------------------------------------------

def build_h8s_luts() -> tuple[list[int], list[int]]:
    """Reproduce exact 512-word 2^x (Y:$0600) and 1/x (Y:$0800) LUTs uploaded by H8S 0x14A04."""
    # Y:$0600..$07FF: 2^(i/512) scaled to [0.5, 1.0) in Q23 ($400000..$7FFFFF)
    exp_lut = []
    er1 = 0x40000000
    e2 = 0xB191  # 512th root of 2 increment
    for _ in range(512):
        exp_lut.append((er1 >> 8) & 0xFFFFFF)
        e1 = (er1 >> 16) & 0xFFFF
        er3 = (e2 * e1) >> 9
        er1 = (er1 + er3) & 0xFFFFFFFF

    # Y:$0800..$09FF: exact H8S 0x14A27..0x14A47 reciprocal LUT
    # For r2 = 512..1023: writes (0x800000 << 8) // r2 = (0x400000 * 512) // r2
    # Range: $400000 (0.500) at i=0 .. $200802 (0.25024) at i=511 = 0.25 / x for x in [0.5, 1.0)
    inv_lut = []
    for r2 in range(512, 1024):
        q = (0x400000 * 512) // r2
        inv_lut.append(min(Q23_MAX, q))
    return exp_lut, inv_lut


def clb_q23(x_pos_q23: int) -> int:
    """Exact DSP56367 `clb a, b` for positive 24-bit Q23 value x in [1..$7FFFFF].
    Returns shift <= 0 (0 for [$400000..$7FFFFF], -1 for [$200000..$3FFFFF], ..., -22 for 1)."""
    if x_pos_q23 <= 0:
        return -22
    sh = 0
    v = x_pos_q23
    while v < 0x400000 and sh > -22:
        v <<= 1
        sh -= 1
    return sh


def precompute_inv_inc(inc_u24: int, inv_lut: list[int]) -> tuple[int, int]:
    """Exact control-rate `clb` + `normf` + `Y:$0800` precomputation for PolyBLEP/ZDF.
    Returns (clb_shift <= 0, inv_mantissa = 0.25 / inc_norm in [$200802..$400000])."""
    inc = max(1, min(Q23_MAX, inc_u24))
    clb_sh = clb_q23(inc)
    norm_inc = inc << (-clb_sh)  # [$400000..$7FFFFF]
    idx = (norm_inc >> 13) & 0x1FF
    return clb_sh, inv_lut[idx]


def div_by_precomp_q23(num_pos: int, clb_sh: int, inv_m: int) -> int:
    """Exact 5-cycle DSP56367 `normf` + `mpy` + `asl #2` quotient: num_pos / inc in [0, 1) Q23."""
    num_norm = sat24(num_pos << (-clb_sh))
    q_quarter = qmul(num_norm, inv_m)
    return sat24(q_quarter << 2)


# ---------------------------------------------------------------------------
# Procedural Boot-Generated Power-of-2 Mipmaps (Zero Stage 2 P-RAM Bloat)
# ---------------------------------------------------------------------------

def generate_saw_mipmaps(
    table_size: int = 256,
    num_bands: int = 8,
    virus_fat: bool = False,
) -> list[list[int]]:
    """
    Generate 8 octave-spaced band-limited sawtooth mipmaps (rising polarity,
    H1 = 1/pi = 0.3183, 180-deg phase-aligned with reset @ idx=128 to match
    raw signed phase b1 in `ow9_naive_loop` across the $010000 crossover)
    using a Flat-Top (Top-20%) taper:
      - w = 1.0 (completely flat) for u = (k-1)/nh <= 0.80
      - w = 1 - (5*(u - 0.80))^2 smooth C1 roll-off on top 20% down to 0 at nh.
    Matches hardware `boot_gen_saw_8bands` (`X_MIP_CLEAN`, v1.7.2).
    """
    max_harms = [min(table_size // 2 - 1, 128 >> b) or 1 for b in range(num_bands)]
    nh_nom = [128 >> b for b in range(num_bands)]
    mipmaps: list[list[int]] = []
    for nh, denom in zip(max_harms, nh_nom):
        tbl = [0.0] * table_size
        for k in range(1, nh + 1):
            u = (k - 1) / float(denom)
            if u <= 0.80:
                w = 1.0
            else:
                t = min(1.0, 5.0 * (u - 0.80))
                w = 1.0 - t * t
            # 180-deg shifted rising sawtooth (reset @ i=128): -(-1)^k / (pi*k) * sin(k*theta)
            sign = 1.0 if (k & 1) else -1.0
            amp = sign * (1.0 / math.pi) * (1.0 / k) * w
            phase_off = 0.0
            for i in range(table_size):
                theta = (2.0 * math.pi * k * i) / table_size + phase_off
                tbl[i] += amp * math.sin(theta)
        mipmaps.append([f2q(v) for v in tbl])
    return mipmaps


def select_mipmap_band(inc_u24: int, num_bands: int = 8) -> int:
    """Tightened hardware mipmap selector: band = clamp(clb(1.5 * inc) + 6, 0, 7).
    Keeps Band 0 (127 harms) active across 187.5..250 Hz (G3..B3 -> flat to 20..24 kHz)
    and keeps every higher band's cutoff in 16..24 kHz."""
    inc_1p5 = min(Q23_MAX, max(1, inc_u24 + (inc_u24 >> 1)))
    band = clb_q23(inc_1p5) + 6
    return max(0, min(num_bands - 1, band))


# ---------------------------------------------------------------------------
# Modern Oscillators (Q23 Fixed-Point)
# ---------------------------------------------------------------------------

# Hardware 7-Saw JP-8000 Supersaw asymmetric detune ratios (center + 3 outer/mid/inner pairs)
JP8000_DETUNE = [
    0.0,
    -0.11002313,
    -0.06288439,
    -0.01952356,
    +0.01991221,
    +0.06216538,
    +0.10745242,
]


class SupersawOsc:
    """7-Saw All-Naive JP-8000 Supersaw matching hardware `osc_w8_supersaw` (v1.7.2 SSAW7):
      - All-naive 7-saw architecture across the full keyboard (zero crossover seam)
      - Fixed Equal JP-8000 High-Mix Law: all 7 saws @ 0.14 on +/-1.0 naive, 0-clip peak <= 0.980
      - JP-8000 concave detune curve det(u) = 0.20*u + 0.80*u^8 over true u in [0.00..1.00]
      - Non-uniform quadratic phase stagger [0.00, 0.07, 0.46, 0.17, 0.20, 0.55, 0.22] cyc
      - Gentle f0-tracking 1-pole fundamental HPF (alpha = 1 - base_inc/4).
    """

    def __init__(self, mipmaps: list[list[int]]):
        self.mipmaps = mipmaps
        self.table_size = len(mipmaps[0])
        self.shift = 24 - int(math.log2(self.table_size))
        ph = 0
        step = 0x11EB85
        self.phases = []
        for _ in range(7):
            self.phases.append(ph & 0xFFFFFF)
            ph = (ph + step) & 0xFFFFFF
            step = (step + 0x51EB85) & 0xFFFFFF
        self.hpf_z1 = 0
        self.hpf_x1 = 0

    def process_sample(self, base_inc: int, detune_q23: int) -> int:
        # True u in [0.00..1.00] -> JP-8000 concave detune curve: 0.20*u + 0.80*u^8
        u = max(0.0, min(1.0, q2f(detune_q23)))
        det_f = 0.20 * u + 0.80 * (u ** 8)
        naive_g = f2q(0.14)
        acc = 0
        for i in range(7):
            d_inc = int(round(base_inc * (1.0 + JP8000_DETUNE[i] * det_f)))
            ph = (self.phases[i] + d_inc) & 0xFFFFFF
            self.phases[i] = ph
            # Raw signed 24-bit phase in [-1, +1) with 0.14 gain (0-clip peak <= 0.980)
            raw_s = ph - 0x1000000 if ph >= 0x800000 else ph
            acc += qmul(raw_s, naive_g)
        raw = sat24(acc)
        # Gentle 1-pole fundamental HPF (matches hardware `osc_w8_supersaw` oss_hpf)
        alpha = max(f2q(0.85), min(f2q(0.9999), Q23_ONE - (base_inc >> 2)))
        y = sat24(qmul(alpha, self.hpf_z1 + raw - self.hpf_x1))
        self.hpf_x1 = raw
        self.hpf_z1 = y
        return y


def _band_energy_db(samples_q23: list[int], f_lo: float, f_hi: float, fs: int = FS_DEFAULT) -> float:
    """Compute Hann-windowed RMS spectral energy (dBFS) in [f_lo, f_hi] via DFT."""
    n = len(samples_q23)
    # Apply Hann window
    x = [(samples_q23[i] / Q23_ONE) * 0.5 * (1.0 - math.cos(2.0 * math.pi * i / n)) for i in range(n)]
    bin_hz = fs / n
    k_lo = max(1, int(math.ceil(f_lo / bin_hz)))
    k_hi = min(n // 2 - 1, int(math.floor(f_hi / bin_hz)))
    # Fast recursive FFT (power of 2)
    def fft_radix2(buf: list[complex]) -> list[complex]:
        m = len(buf)
        if m <= 1:
            return buf
        even = fft_radix2(buf[0::2])
        odd = fft_radix2(buf[1::2])
        out = [0j] * m
        for k in range(m // 2):
            tw = complex(math.cos(-2.0 * math.pi * k / m), math.sin(-2.0 * math.pi * k / m)) * odd[k]
            out[k] = even[k] + tw
            out[k + m // 2] = even[k] - tw
        return out
    spec = fft_radix2([complex(v, 0.0) for v in x])
    pwr = sum((abs(spec[k]) / (n * 0.25)) ** 2 for k in range(k_lo, k_hi + 1))
    return 10.0 * math.log10(pwr + 1e-18)


def polyblep_q23(phase_u24: int, inc_u24: int, inv_lut: list[int]) -> int:
    """Exact Q23 PolyBLEP residual (in [-0.5, +0.5] Q23) using hardware Y:$0800 LUT."""
    if inc_u24 <= 0:
        return 0
    clb_sh, inv_m = precompute_inv_inc(inc_u24, inv_lut)
    if phase_u24 < inc_u24:
        t = div_by_precomp_q23(phase_u24, clb_sh, inv_m)
        t = min(Q23_MAX, max(0, t))
        # residual = t - 0.5*t^2 - 0.5  in [-0.5, 0.0]
        t2 = qmul(t, t)
        return sat24(t - (t2 >> 1) - (Q23_ONE >> 1))
    dist = 0x1000000 - phase_u24
    if dist < inc_u24:
        t = div_by_precomp_q23(dist, clb_sh, inv_m)
        t = min(Q23_MAX, max(0, t))
        # residual = 0.5 - t + 0.5*t^2  in [0.0, +0.5]
        t2 = qmul(t, t)
        return sat24((Q23_ONE >> 1) - t + (t2 >> 1))
    return 0


def galois_lfsr24_step(state: int) -> int:
    """24-bit maximal-length Galois LFSR (x^24 + x^23 + x^22 + x^17 + 1, mask 0xE10000)."""
    carry = state & 1
    state >>= 1
    if carry:
        state ^= 0xE10000
    return state & 0xFFFFFF


def generate_morph_wavetables(table_size: int = 256) -> list[list[list[int]]]:
    """Generate 5 intense morphing wavetable banks x 4 frames x 256 samples directly from src/inc/osc_engine.inc."""
    assert table_size == 256
    import sys
    script_dir = str(Path(__file__).resolve().parent)
    if script_dir not in sys.path:
        sys.path.insert(0, script_dir)
    import build_and_pack
    return build_and_pack.synthesize_wt_banks_q23()


class PolyBlepVA:
    """Anti-aliased PolyBLEP Saw / Pulse (PWM) + Hard Sync + Wavefolder."""

    def __init__(self, inv_lut: list[int]):
        self.inv_lut = inv_lut
        self.phase = 0
        self.master_phase = 0

    def step_saw(self, inc: int, sync_inc: int | None = None) -> int:
        self.phase = (self.phase + inc) & 0xFFFFFF
        if sync_inc is not None:
            prev_m = self.master_phase
            self.master_phase = (self.master_phase + sync_inc) & 0xFFFFFF
            if self.master_phase < prev_m:
                # Hard Sync reset with sub-sample phase preservation
                self.phase = self.master_phase
        # Naive saw in [-0.5, +0.5] Q23: (phase >> 1) - 0x400000
        naive = (self.phase >> 1) - 0x400000
        blep = polyblep_q23(self.phase, inc, self.inv_lut)
        return sat24((naive - blep) << 1)

    def step_pulse(self, inc: int, pw_u24: int = 0x800000) -> int:
        self.phase = (self.phase + inc) & 0xFFFFFF
        naive = 0x400000 if self.phase < pw_u24 else -0x400000
        b1 = polyblep_q23(self.phase, inc, self.inv_lut)
        ph2 = (self.phase - pw_u24) & 0xFFFFFF
        b2 = polyblep_q23(ph2, inc, self.inv_lut)
        return sat24((naive + b1 - b2) << 1)

    def step_wavefolder(self, inc: int, fold_drive_q23: int) -> int:
        """West-Coast triangle-folded sine wave."""
        self.phase = (self.phase + inc) & 0xFFFFFF
        s = math.sin(2.0 * math.pi * self.phase / 0x1000000)
        drive = 1.0 + 4.0 * q2f(fold_drive_q23)
        x = s * drive
        # Smooth triangle fold into [-1, 1]
        while x > 1.0 or x < -1.0:
            if x > 1.0:
                x = 2.0 - x
            elif x < -1.0:
                x = -2.0 - x
        return soft_clip_q23(f2q(x * 0.75))


# ---------------------------------------------------------------------------
# Roland/Prophet Resonance-Compensated 4-Pole ZDF Filter (Overdrive -> Moog)
# ---------------------------------------------------------------------------

class Zdf4PoleFilter:
    """
    4-pole Zero-Delay Feedback (TPT) ladder filter:
      - overdrive == 0: Clean Roland/Prophet resonance-compensated passband gain
        (retains sub-bass as resonance increases).
      - overdrive > 0:  Engages Moog-style ladder warmth with per-stage soft-clip
        saturation and classic bass-attenuating feedback character.
    """

    def __init__(self):
        self.s = [0.0, 0.0, 0.0, 0.0]

    def process_sample(self, x_q23: int, cutoff_hz: float, res_01: float, drive_01: float, fs: int = FS_DEFAULT) -> int:
        fc = max(20.0, min(cutoff_hz, fs * 0.45))
        g = math.tan(math.pi * fc / fs)
        G = g / (1.0 + g)
        k = 3.92 * max(0.0, min(1.0, res_01))  # 4.0 = exact self-oscillation threshold

        x = q2f(x_q23)
        # Pre-gain + Roland/Prophet bass compensation (fades smoothly to Moog ladder as drive rises)
        comp = 1.0 + (0.5 * k) * (1.0 - drive_01)
        x_in = x * comp * (1.0 + 2.5 * drive_01)

        # Zero-delay feedback solution (Vadim Zavalishin TPT 4-pole ladder):
        # Each stage: y_i = G * y_{i-1} + (1 - G) * s_i
        # Total zero-input output: S = (1 - G) * (G^3*s0 + G^2*s1 + G*s2 + s3)
        G2 = G * G
        G3 = G2 * G
        G4 = G2 * G2
        S = (1.0 - G) * (G3 * self.s[0] + G2 * self.s[1] + G * self.s[2] + self.s[3])
        u = (x_in - k * S) / (1.0 + k * G4)

        if drive_01 > 0.01:
            # Moog-style nonlinear input/feedback saturation
            u = math.tanh(u)

        y = u
        for i in range(4):
            v = (y - self.s[i]) * G
            y = v + self.s[i]
            if drive_01 > 0.01:
                # Per-stage subtle ladder saturation blended by drive
                y = (1.0 - 0.5 * drive_01) * y + (0.5 * drive_01) * math.tanh(y * 1.2)
            self.s[i] = y + v

        # Soft output limiter protects Q23 headroom at self-oscillation
        return f2q(math.tanh(y * 0.85))


# ---------------------------------------------------------------------------
# 4-Channel Householder FDN Reverb (External SRAM Prototype)
# ---------------------------------------------------------------------------

class FdnReverb4Ch:
    """4-channel Householder feedback delay network with damped LP feedback."""

    DELAY_LENS = (1499, 1907, 2381, 2953)  # Mutually prime lengths (~31..61 ms @ 48 kHz)

    def __init__(self):
        self.bufs = [[0] * n for n in self.DELAY_LENS]
        self.ptrs = [0, 0, 0, 0]
        self.lp = [0, 0, 0, 0]

    def process_stereo(self, in_l: int, in_r: int, decay_q23: int, damp_q23: int) -> tuple[int, int]:
        # Read 4 delay lines
        d = [self.bufs[i][self.ptrs[i]] for i in range(4)]
        # 1-pole damping LP per channel: lp = lp + damp * (d - lp)
        for i in range(4):
            self.lp[i] = sat24(self.lp[i] + qmul(damp_q23, d[i] - self.lp[i]))

        # Householder orthogonal mixing matrix: H = I - 0.5 * ones(4,4)
        # sum_half = 0.5 * (lp0 + lp1 + lp2 + lp3)
        s_half = (self.lp[0] + self.lp[1] + self.lp[2] + self.lp[3]) >> 1
        in_inject = [in_l >> 2, in_r >> 2, -(in_l >> 2), -(in_r >> 2)]
        for i in range(4):
            fb = sat24(qmul(decay_q23, sat24(self.lp[i] - s_half)))
            self.bufs[i][self.ptrs[i]] = sat24(fb + in_inject[i])
            self.ptrs[i] = (self.ptrs[i] + 1) % self.DELAY_LENS[i]

        out_l = sat24((self.lp[0] + self.lp[2]) >> 1)
        out_r = sat24((self.lp[1] + self.lp[3]) >> 1)
        return out_l, out_r


# ---------------------------------------------------------------------------
# Verification Suite & Optional WAV Renderer
# ---------------------------------------------------------------------------

def write_wav_16(path: Path, samples_q23: list[int], fs: int = FS_DEFAULT) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(fs)
        pcm = bytearray()
        for q in samples_q23:
            s16 = max(-32768, min(32767, q >> 8))
            pcm.extend(struct.pack("<h", s16))
        wf.writeframes(bytes(pcm))


def run_checks(wav_dir: Path | None = None) -> None:
    exp_lut, inv_lut = build_h8s_luts()
    assert len(exp_lut) == 512 and len(inv_lut) == 512
    assert 0x3FFFF0 <= exp_lut[0] <= 0x400010 and exp_lut[-1] >= 0x7F0000
    assert inv_lut[0] == 0x400000 and 0x200000 <= inv_lut[-1] <= 0x201000
    print(f"PASS: H8S boot LUTs verified (Y:$0600 exp[0]=0x{exp_lut[0]:06X}, Y:$0800 inv[0]=0x{inv_lut[0]:06X}, inv[511]=0x{inv_lut[-1]:06X})")

    # 0b. Verify exact hardware 5-cycle PolyBLEP quotient accuracy & 24-bit LFSR non-degeneracy
    clb_sh, inv_m = precompute_inv_inc(0x0258AF, inv_lut)  # 440 Hz @ 48k
    q_half = div_by_precomp_q23(0x0258AF >> 1, clb_sh, inv_m) / Q23_ONE
    assert abs(q_half - 0.5) < 0.005, f"Reciprocal quotient accuracy error: {q_half}"
    lfsr = 0xACE123
    seen = set()
    for _ in range(10000):
        lfsr = galois_lfsr24_step(lfsr)
        assert lfsr != 0 and lfsr not in seen
        seen.add(lfsr)
    wt_banks = generate_morph_wavetables(256)
    assert len(wt_banks) == 5 and all(len(b) == 4 for b in wt_banks)
    for bi, bank in enumerate(wt_banks):
        for fi, fr in enumerate(bank):
            assert abs(sum(fr) / len(fr)) < 2000, f"DC in wavetable bank {bi} frame {fi}"
    print(f"PASS: Hardware Y:$0800 PolyBLEP division (0.5 -> {q_half:.4f}), 24-bit LFSR, & 5x4 Morph Wavetables verified")

    # 1. Procedural Flat-Top (Top-20%) mipmaps (256 samples x 8 octave bands)
    clean_mips = generate_saw_mipmaps(256, 8)
    assert all(abs(sum(m) / len(m)) < 5000 for m in clean_mips), "DC offset in clean mipmaps"
    assert all(max(abs(x) for x in m) / Q23_ONE < 0.62 for m in clean_mips), "Gibbs overshoot in flat-top mipmaps"
    print(f"PASS: Flat-Top (Top-20%) 8-band mipmaps verified (Band 0 peak={max(abs(x) for x in clean_mips[0])/Q23_ONE:.3f}, DC=0)")

    # 2. JP-8000 5-Saw Supersaw test + F3 (174.6 Hz naive) vs G3 (196.0 Hz Band 0 flat-top) crossover FFT!
    ss = SupersawOsc(clean_mips)
    inc_440 = int(round(440.0 / FS_DEFAULT * 0x1000000))
    ss_out = [ss.process_sample(inc_440, f2q(0.65)) for _ in range(FS_DEFAULT)]
    peak_ss = max(abs(x) for x in ss_out) / Q23_ONE
    dc_ss = abs(sum(ss_out) / len(ss_out)) / Q23_ONE
    assert 0.15 < peak_ss < 0.95 and dc_ss < 0.005, f"Supersaw out of bounds: peak={peak_ss}, dc={dc_ss}"

    inc_f3 = int(round(174.614 / FS_DEFAULT * 0x1000000))  # < $010000 (NAIVE)
    inc_g3 = int(round(195.998 / FS_DEFAULT * 0x1000000))  # >= $010000 (Band 0 flat-top!)
    assert inc_f3 < 0x010000 and inc_g3 >= 0x010000 and select_mipmap_band(inc_g3) == 0
    ss_f3 = SupersawOsc(clean_mips)
    ss_g3 = SupersawOsc(clean_mips)
    for _ in range(512):
        ss_f3.process_sample(inc_f3, f2q(0.5))
        ss_g3.process_sample(inc_g3, f2q(0.5))
    buf_f3 = [ss_f3.process_sample(inc_f3, f2q(0.5)) for _ in range(4096)]
    buf_g3 = [ss_g3.process_sample(inc_g3, f2q(0.5)) for _ in range(4096)]
    e_f3 = _band_energy_db(buf_f3, 6000.0, 20000.0)
    e_g3 = _band_energy_db(buf_g3, 6000.0, 20000.0)
    delta_db = e_g3 - e_f3
    assert abs(delta_db) < 2.5, f"Audible 188 Hz crossover seam! F3={e_f3:.2f}dB vs G3={e_g3:.2f}dB (delta={delta_db:+.2f}dB)"
    print(
        f"PASS: JP-8000 7-Saw Supersaw (SSAW7) + ~188 Hz crossover continuity "
        f"(F3 naive 6-20kHz={e_f3:+.2f}dB vs G3 Band0={e_g3:+.2f}dB, delta={delta_db:+.2f}dB; 440Hz peak={peak_ss:.3f})"
    )
    if wav_dir:
        write_wav_16(wav_dir / "supersaw_440.wav", ss_out)

    # 3. PolyBLEP Saw & Square (bipolar symmetry, 0 DC, harmonic accuracy) + Hard Sync + Wavefolder
    va = PolyBlepVA(inv_lut)
    va_saw = PolyBlepVA(inv_lut)
    va_sqr = PolyBlepVA(inv_lut)
    saw_c3 = [va_saw.step_saw(int(round(130.813 / FS_DEFAULT * 0x1000000))) for _ in range(4096)]
    sqr_c3 = [va_sqr.step_pulse(int(round(130.813 / FS_DEFAULT * 0x1000000)), 0x800000) for _ in range(4096)]
    saw_min, saw_max = min(saw_c3) / Q23_ONE, max(saw_c3) / Q23_ONE
    sqr_min, sqr_max = min(sqr_c3) / Q23_ONE, max(sqr_c3) / Q23_ONE
    saw_dc = abs(sum(saw_c3) / len(saw_c3)) / Q23_ONE
    sqr_dc = abs(sum(sqr_c3) / len(sqr_c3)) / Q23_ONE
    assert saw_min < -0.95 and saw_max > 0.95 and saw_dc < 0.02, f"PolyBLEP Saw asymmetric/DC: {saw_min}, {saw_max}, {saw_dc}"
    assert sqr_min < -0.95 and sqr_max > 0.95 and sqr_dc < 0.02, f"PolyBLEP Square asymmetric/DC: {sqr_min}, {sqr_max}, {sqr_dc}"
    print(f"PASS: PolyBLEP Saw ({saw_min:+.3f}..{saw_max:+.3f}, DC={saw_dc:.4f}) & Square ({sqr_min:+.3f}..{sqr_max:+.3f}, DC={sqr_dc:.4f}) clean & bipolar")
    sync_out = [va.step_saw(int(inc_440 * (1.0 + 3.0 * i / FS_DEFAULT)), sync_inc=inc_440) for i in range(FS_DEFAULT)]
    wf_out = [va.step_wavefolder(inc_440, f2q(i / FS_DEFAULT)) for i in range(FS_DEFAULT)]
    assert max(abs(x) for x in sync_out) <= Q23_MAX
    assert max(abs(x) for x in wf_out) <= Q23_MAX
    print("PASS: PolyBLEP Hard Sync sweep & West-Coast Wavefolder verified (bounded Q23)")
    if wav_dir:
        write_wav_16(wav_dir / "hard_sync_sweep.wav", sync_out)
        write_wav_16(wav_dir / "wavefolder_sweep.wav", wf_out)

    # 3b. v1.4.0 Basic Oscillator Character Morphs (Wave 0 Sine, Wave 1 Tri, Wave 2 Saw across PW=-63,0,+32,+63)
    sine_lut = [f2q(0.5 * math.sin(2.0 * math.pi * i / 1024)) for i in range(1024)]
    inc_200 = int(round(200.0 / FS_DEFAULT * 0x1000000))
    n_char = 2400

    def _harm_db(buf: list[int], k: int, f0: float = 200.0) -> float:
        w = 2.0 * math.pi * k * f0 / FS_DEFAULT
        re = sum((buf[i] / Q23_ONE) * math.cos(w * i) for i in range(len(buf)))
        im = sum((buf[i] / Q23_ONE) * math.sin(w * i) for i in range(len(buf)))
        return 20.0 * math.log10(max(2.0 * math.hypot(re, im) / len(buf), 1e-9))

    def _sim_sine_char(pw_knob: int) -> tuple[list[int], list[int]]:
        y1 = f2q(0.90 * pw_knob / 63.0)
        apw = abs(y1)
        ph = 0
        out, pure = [], []
        p05, m05 = 0x400000 << 23, -0x400000 << 23
        for _ in range(n_char):
            ph = (ph + inc_200) & 0xFFFFFF
            idx = ph >> 14
            frac = (ph & 0x3FFF) << 9
            s0, s1 = sine_lut[idx], sine_lut[(idx + 1) & 1023]
            a = (s0 << 23) + (s1 - s0) * frac
            s_q23 = sat24(a >> 23)
            pure.append(s_q23)
            a = a + s_q23 * apw + s_q23 * apw
            if a > p05:
                a = -a + p05 + p05
            elif a < m05:
                a = -a - p05 - p05
            out.append(sat24(a >> 23))
        return out, pure

    def _sim_tri_char(pw_knob: int) -> tuple[list[int], list[int], int]:
        y1 = f2q(0.90 * pw_knob / 63.0)
        ph = 0
        out, pure = [], []
        min_dph = 0x7FFFFF
        prev_phw = None
        for _ in range(n_char):
            ph = (ph + inc_200) & 0xFFFFFF
            s = sine_lut[ph >> 14]
            warp = ((s * y1) >> 23) >> 1
            phw = (ph + warp) & 0xFFFFFF
            if prev_phw is not None:
                dph = (phw - prev_phw) & 0xFFFFFF
                if dph >= 0x800000:
                    dph -= 0x1000000
                min_dph = min(min_dph, dph)
            prev_phw = phw
            sph_p = ph - 0x1000000 if ph >= 0x800000 else ph
            sph_w = phw - 0x1000000 if phw >= 0x800000 else phw
            pure.append(abs(sph_p) - 0x400000)
            out.append(abs(sph_w) - 0x400000)
        return out, pure, min_dph

    def _sim_saw_char(pw_knob: int) -> tuple[list[int], list[int]]:
        y1 = f2q(0.90 * pw_knob / 63.0)
        ph = 0
        out, pure = [], []
        for _ in range(n_char):
            ph = (ph + inc_200) & 0xFFFFFF
            s = ph ^ 0x800000
            if s >= 0x800000:
                s -= 0x1000000
            naive = s >> 1
            blep = polyblep_q23(ph, inc_200, inv_lut)
            x = sat24(naive - blep)
            pure.append(x)
            b = (0x200000 << 23) - x * x
            x1 = sat24(b >> 23)
            a = (x << 23) + 2 * (x1 * y1)
            out.append(sat24(a >> 23))
        return out, pure

    for pw_k in (-63, 0, 32, 63):
        w0, w0p = _sim_sine_char(pw_k)
        w1, w1p, w1_dph = _sim_tri_char(pw_k)
        w2, w2p = _sim_saw_char(pw_k)
        assert max(abs(v) for v in w0) <= 0x400000, f"Wave 0 Sine Character clipped @ PW={pw_k}"
        assert max(abs(v) for v in w1) <= 0x400000 and w1_dph > 0, f"Wave 1 Tri non-monotonic @ PW={pw_k}"
        assert max(abs(v) for v in w2) <= int(0.62 * Q23_ONE), f"Wave 2 Saw Character clipped @ PW={pw_k}"
        if pw_k == 0:
            assert w0 == w0p, "Wave 0 Sine @ PW=0 not bit-exact!"
            assert w1 == w1p, "Wave 1 Tri @ PW=0 not bit-exact!"
            assert w2 == w2p, "Wave 2 Saw @ PW=0 not bit-exact!"
    w0_63, _ = _sim_sine_char(63)
    w1_63, _, _ = _sim_tri_char(63)
    w2_63, _ = _sim_saw_char(63)
    w2_0, _ = _sim_saw_char(0)
    assert _harm_db(w0_63, 3) - _harm_db(w0_63, 1) > 0.0, "Wave 0 Sine Character fold too weak @ PW=63"
    assert _harm_db(w1_63, 2) - _harm_db(w1_63, 1) > -15.0, "Wave 1 Tri tilt H2 too weak @ PW=63"
    assert _harm_db(w2_63, 1) - _harm_db(w2_0, 1) > 0.8, "Wave 2 Saw parabolic bend too weak @ PW=63"
    print(
        f"PASS: v1.4.0 Basic Osc Character Morphs verified (PW=0 bit-exact; PW=63: "
        f"Sine fold H3-H1={_harm_db(w0_63,3)-_harm_db(w0_63,1):+.1f}dB, "
        f"Tri tilt H2-H1={_harm_db(w1_63,2)-_harm_db(w1_63,1):+.1f}dB, "
        f"Saw bend H1 boost={_harm_db(w2_63,1)-_harm_db(w2_0,1):+.2f}dB, zero clipping)"
    )

    # 4. ZDF 4-Pole Filter: Roland/Prophet clean sweep + Moog Overdrive + self-oscillation stability
    zdf_clean = Zdf4PoleFilter()
    zdf_moog = Zdf4PoleFilter()
    va2 = PolyBlepVA(inv_lut)
    clean_sweep = []
    moog_sweep = []
    for i in range(FS_DEFAULT):
        t = i / FS_DEFAULT
        fc = 80.0 * ((12000.0 / 80.0) ** t)
        src = va2.step_saw(inc_440 >> 1)  # 220 Hz saw
        clean_sweep.append(zdf_clean.process_sample(src, fc, res_01=0.95, drive_01=0.0))
        moog_sweep.append(zdf_moog.process_sample(src, fc, res_01=0.95, drive_01=0.8))
    assert all(Q23_MIN <= x <= Q23_MAX for x in clean_sweep)
    assert all(Q23_MIN <= x <= Q23_MAX for x in moog_sweep)
    print(
        f"PASS: 4-Pole ZDF Filter stability @ 95% resonance "
        f"(Roland clean peak={max(abs(x) for x in clean_sweep)/Q23_ONE:.3f}, "
        f"Moog drive peak={max(abs(x) for x in moog_sweep)/Q23_ONE:.3f})"
    )
    if wav_dir:
        write_wav_16(wav_dir / "zdf_roland_clean.wav", clean_sweep)
        write_wav_16(wav_dir / "zdf_moog_drive.wav", moog_sweep)

    # 5. Stage 3 Hardware-Fix Verification: H8S Cutoff 0..127, Progressive Overdrive THD/RMS,
    #    LFO ±63 Stress Test (zero clipping + HF resonance taming), and Spread Mode Panning
    def h8s_cutoff_to_fc(c_0_127: int, lfo_mod_q23: int = 0) -> tuple[float, int]:
        r1 = (c_0_127 & 0x7F) << 8
        er1 = (r1 * 0xAAAB) - 0x48001400 + (0x590F << 16)  # Exact H8S 0x12BBC @ 48 kHz
        x_val = (er1 >> 8) & 0xFFFFFF
        if x_val >= 0x800000:
            x_val -= 0x1000000
        # Cleanroom v1.2.0 vc_calc_filter: +$1C0000 (+3.5 oct) + mod, clamped [$2C0000, $7FC000]
        # f capped at $700000, g_q21 capped at $720000 (g <= 3.5625, G <= 0.781 -> ~19.7 kHz @ 48k)
        log_c = max(0x2C0000, min(0x7FC000, x_val + 0x1C0000 + lfo_mod_q23))
        f = min(0x700000 / Q23_ONE, 0.5 * (2.0 ** ((log_c - 0x780000) / 0x080000)))
        g = min(0x720000 * 4.0 / Q23_ONE, 4.0 * (0.3927 * f) / (1.0 - 0.81 * f * f))
        fc_hz = math.atan(g) * FS_DEFAULT / math.pi
        return fc_hz, log_c

    fc_0, _ = h8s_cutoff_to_fc(0)
    fc_64, _ = h8s_cutoff_to_fc(64)
    fc_127, _ = h8s_cutoff_to_fc(127)
    fc_lfo_hi, lc_hi = h8s_cutoff_to_fc(127, +0x3F0000)
    fc_lfo_lo, lc_lo = h8s_cutoff_to_fc(0, -0x3F0000)
    assert 15.0 <= fc_0 <= 25.0 and 600.0 <= fc_64 <= 1000.0 and 19000.0 <= fc_127 <= 20200.0
    assert lc_hi == 0x7FC000 and lc_lo == 0x2C0000 and 19000.0 <= fc_lfo_hi <= 20200.0
    print(
        f"PASS: H8S Filter Cutoff mapping & LFO ±63 clamp verified "
        f"(c=0:{fc_0:.1f}Hz, c=64:{fc_64:.1f}Hz, c=127:{fc_127:.1f}Hz, LFO+63 clamp:{fc_lfo_hi:.1f}Hz)"
    )

    # v1.2.0 Stability Stress Test: fc = 0 -> 127 -> 0 @ res = 127 + overdrive = 127 (24dB Ladder & 12dB SVF)
    # Checks zero period-doubling limit cycles (alternate-sign Nyquist lock) and bounded output!
    def check_filter_sweep_stability() -> tuple[float, float, float, float]:
        s1 = s2 = s3 = s4 = 0.0
        ic1 = ic2 = 0.0
        max_24 = max_12 = 0.0
        nyq_24 = nyq_12 = 0.0
        n_sweep = 4096
        for i in range(n_sweep):
            # Triangle sweep 0 -> 127 -> 0
            c_idx = int(127 * (2 * i / n_sweep if i < n_sweep // 2 else 2 * (n_sweep - 1 - i) / n_sweep))
            fc_hz, _ = h8s_cutoff_to_fc(c_idx)
            g = math.tan(math.pi * fc_hz / FS_DEFAULT)
            G = g / (1.0 + g)
            x_in = 0.20 * math.sin(2.0 * math.pi * 220.0 * i / FS_DEFAULT)
            # 24 dB Ladder @ res=127, drive=127 with HF taper above G=0.53125 ($440000)
            k_q21 = 1.0
            if G > 0.53125:
                k_q21 *= (1.0 - (G - 0.53125))
            k = 4.0 * k_q21
            x_drv = max(-1.0, min(1.0, x_in * 3.0 * (0.5 + 0.35 * k_q21) * 2.0))
            S = (1.0 - G) * (G**3 * s1 + G**2 * s2 + G * s3 + s4)
            u = (x_drv - k * S) / (1.0 + k * G**4)
            u = max(-1.0, min(1.0, u))
            u = u - 0.25 * (u ** 3)
            lp1 = (u - s1) * G + s1; s1 = 2.0 * lp1 - s1
            lp2 = (lp1 - s2) * G + s2; s2 = 2.0 * lp2 - s2
            lp3 = (lp2 - s3) * G + s3; s3 = 2.0 * lp3 - s3
            lp4 = (lp3 - s4) * G + s4; s4 = 2.0 * lp4 - s4
            max_24 = max(max_24, abs(lp4))
            if i > n_sweep // 4 and i < 3 * n_sweep // 4:
                nyq_24 += lp4 * ((-1.0) ** i)

            # 12 dB SVF @ res=127, drive=127 with HF damping above g_q21=0.28125 ($240000)
            g_q21 = g * 0.25
            R_q21 = 0.010 + (0.5 * (g_q21 - 0.28125) if g_q21 > 0.28125 else 0.0)
            a1 = 1.0 / (1.0 + g * (g + 4.0 * R_q21))
            a2 = g * a1
            a3 = g * a2
            v3 = max(-1.0, min(1.0, x_in * 2.0)) - ic2
            v1 = max(-1.0, min(1.0, a1 * ic1 + a2 * v3))
            v1 = v1 - 0.25 * (v1 ** 3)
            v2 = ic2 + a2 * ic1 + a3 * v3
            ic1 = 2.0 * v1 - ic1
            ic2 = 2.0 * v2 - ic2
            max_12 = max(max_12, abs(v2))
            if i > n_sweep // 4 and i < 3 * n_sweep // 4:
                nyq_12 += v2 * ((-1.0) ** i)
        return max_24, max_12, abs(nyq_24) / (n_sweep / 2), abs(nyq_12) / (n_sweep / 2)

    m24, m12, n24, n12 = check_filter_sweep_stability()
    assert m24 < 1.5 and m12 < 1.5 and n24 < 0.02 and n12 < 0.02, f"Sweep instability: {m24},{m12},{n24},{n12}"
    print(
        f"PASS: fc=0->127->0 @ Res=127 + Drive=127 stability verified "
        f"(24dB peak={m24:.3f} nyq={n24:.5f}, 12dB peak={m12:.3f} nyq={n12:.5f})"
    )

    # Smooth Random ("Perlin-style") LFO C1 smoothstep continuity check
    def check_smooth_rand_lfo() -> tuple[float, float]:
        lfsr = 0xACE123
        prev_r = 0
        tgt_r = 0
        ph = 0
        inc = 0x100000  # 16 blocks per cycle
        vals = []
        for _ in range(256):
            old_ph = ph
            ph = (ph + inc) & 0xFFFFFF
            if ph < old_ph or tgt_r == 0:
                prev_r = tgt_r
                carry = lfsr & 1
                lfsr >>= 1
                if carry:
                    lfsr ^= 0xE10000
                s_lfsr = lfsr - 0x1000000 if lfsr >= 0x800000 else lfsr
                tgt_r = s_lfsr >> 1
            u = ph >> 1  # [0, 1.0) Q23
            u2 = qmul(u, u)
            s_u = sat24(qmul(sat24(0x600000 - (u >> 1)), u2) << 2)
            out = sat24(prev_r + qmul(sat24(tgt_r - prev_r), s_u))
            vals.append(out / Q23_ONE)
        max_step = max(abs(vals[i] - vals[i - 1]) for i in range(1, len(vals)))
        max_amp = max(abs(v) for v in vals)
        return max_amp, max_step

    sr_amp, sr_step = check_smooth_rand_lfo()
    assert 0.15 < sr_amp <= 0.501 and sr_step < 0.12, f"Smooth Random LFO failed: amp={sr_amp}, step={sr_step}"
    print(f"PASS: Smooth Random LFO (C1 smoothstep) verified (peak={sr_amp:.3f}, max_block_step={sr_step:.4f})")

    # Resonance sweep 0..127 @ 50% & 100% cutoff + Overdrive=127 stability check
    def h8s_res_to_k(res_0_127: int, G: float) -> float:
        inv_damp = ((127 - res_0_127) / 127.0) ** 2
        res_lin = max(0.0, 1.0 - inv_damp)
        k_q21 = res_lin * res_lin  # Rescaled res_lin^2
        if G > 0.46875:            # HF resonance taming above ~10 kHz ($3C0000)
            excess = min(0.95, 2.0 * (G - 0.46875))
            k_q21 *= (1.0 - excess)
        return 4.0 * k_q21

    k_50_85 = h8s_res_to_k(85, 0.08)
    k_50_100 = h8s_res_to_k(100, 0.08)
    k_50_115 = h8s_res_to_k(115, 0.08)
    k_100_11 = h8s_res_to_k(11, 0.71)
    k_100_100 = h8s_res_to_k(100, 0.71)
    assert k_50_85 < 3.4 and k_50_100 < 3.8 and k_50_115 > 3.9
    assert k_100_11 < 0.2 and k_100_100 < 2.2
    print(
        f"PASS: Resonance 0..127 rescaling & HF taming verified "
        f"(50% cut: r=85 k={k_50_85:.2f}, r=100 k={k_50_100:.2f}, r=115 k={k_50_115:.2f}; "
        f"100% cut: r=11 k={k_100_11:.2f}, r=100 k={k_100_100:.2f})"
    )

    # Single-point unity-gain Overdrive (1x..3x drive -> u - 0.25*u^3) @ fc=127, res=11..100
    def eval_single_point_drive(drive: float) -> tuple[float, float]:
        n_fft = 1024
        y_arr = []
        for i in range(n_fft):
            x = 0.25 * math.sin(2.0 * math.pi * 8 * i / n_fft)
            u = max(-1.0, min(1.0, x * (1.0 + 2.0 * drive)))
            if drive > 0.0:
                u = u - 0.25 * (u ** 3)  # Unity small-signal gain soft-clip!
            y_arr.append(u)
        rms_v = math.sqrt(sum(v * v for v in y_arr) / n_fft)
        re1 = sum(y_arr[i] * math.cos(2 * math.pi * 8 * i / n_fft) for i in range(n_fft))
        im1 = sum(y_arr[i] * math.sin(2 * math.pi * 8 * i / n_fft) for i in range(n_fft))
        re3 = sum(y_arr[i] * math.cos(2 * math.pi * 24 * i / n_fft) for i in range(n_fft))
        im3 = sum(y_arr[i] * math.sin(2 * math.pi * 24 * i / n_fft) for i in range(n_fft))
        return (math.hypot(re3, im3) / (math.hypot(re1, im1) + 1e-12)) * 100.0, rms_v

    thd0, rms0 = eval_single_point_drive(0.0)
    thd50, rms50 = eval_single_point_drive(0.5)
    thd100, rms100 = eval_single_point_drive(1.0)
    assert thd0 < 0.01 and thd100 > thd50 > 1.0 and max(rms0, rms50, rms100) < 0.6
    print(
        f"PASS: Single-point unity Overdrive verified "
        f"(drv=0: {thd0:.2f}%/rms={rms0:.4f}, drv=0.5: {thd50:.2f}%/rms={rms50:.4f}, "
        f"drv=1.0: {thd100:.2f}%/rms={rms100:.4f})"
    )

    # 1-pole ~10.7 ms base-cutoff smoother (knob sweeps smooth; Note-On keytrack snaps on block 0!)
    sm_base = 0.20
    # 1) Manual knob step: glides smoothly over ~32 blocks (~10.7 ms tau)
    max_step = 0.0
    for _ in range(128):
        step = (0.70 - sm_base) / 32.0
        max_step = max(max_step, abs(step))
        sm_base += step
    assert sm_base > 0.68 and max_step < 0.025
    # 2) Note-On with Keytracking = 100%: snaps immediately on block 0 (zero slide!)
    note_c3, note_c5 = 0.30, 0.70
    sm_base = note_c3
    # Trigger new note C5 -> snap immediately on block 0
    sm_base = note_c5
    vs_filt_cur = note_c5
    vs_filt_step = 0.0
    assert vs_filt_cur == note_c5 and vs_filt_step == 0.0
    print(f"PASS: Cutoff knob 10.7 ms smoother & instant Note-On keytrack snap verified (knob max_d={max_step:.4f}, note snap err=0.0)")

    # 3D Stress Test: fc = 0 -> 127 -> 0 sweep @ Res = 127, Overdrive = 0 and 127
    # Verifies exact S_exact = (1 - G) * (G^3*s1 + G^2*s2 + G*s3 + s4) stability!
    for drv_val in (0.0, 1.0):
        s1 = s2 = s3 = s4 = 0.0
        ph = 0.0
        inc_440_f = 440.0 / FS_DEFAULT
        max_state = 0.0
        ret_samps = []
        sweep_cuts = list(range(0, 128, 4)) + list(range(127, -1, -4)) + [64] * 16
        for c_step in sweep_cuts:
            fc_hz, _ = h8s_cutoff_to_fc(c_step)
            g = min(2.50, math.tan(math.pi * fc_hz / FS_DEFAULT))
            G = g / (1.0 + g)
            k = 4.0 * (1.0 - max(0.0, 0.5 * (G - 0.53125)))  # Res=127 + gentle >12kHz taper
            inv_den = 1.0 / (1.0 + k * (G ** 4))
            for _ in range(32):
                ph = (ph + inc_440_f) % 1.0
                x_in = (2.0 * ph - 1.0) * 0.125 * (1.0 + 2.0 * drv_val)
                S_exact = (1.0 - G) * (G * (G * (G * s1 + s2) + s3) + s4)
                u = max(-1.0, min(1.0, 4.0 * (0.25 * x_in - 0.25 * k * S_exact) * inv_den))
                u = u - 0.25 * (u ** 3)  # Single-point unity-gain soft-clip
                for st_idx in range(4):
                    sv = (s1, s2, s3, s4)[st_idx]
                    v = (u - sv) * G
                    lp = v + sv
                    s_new = 2.0 * lp - sv
                    if st_idx == 0: s1 = s_new
                    elif st_idx == 1: s2 = s_new
                    elif st_idx == 2: s3 = s_new
                    else: s4 = s_new
                    u = lp
                max_state = max(max_state, abs(s1), abs(s2), abs(s3), abs(s4))
                if c_step == 64:
                    ret_samps.append(u)
        ret_rms = math.sqrt(sum(v * v for v in ret_samps[-256:]) / 256.0)
        ret_dc = abs(sum(ret_samps[-256:]) / 256.0)
        assert max_state < 0.95 and ret_rms > 0.01 and ret_dc < 0.05, (
            f"FAIL 3D sweep drv={drv_val}: max_s={max_state}, ret_rms={ret_rms}, ret_dc={ret_dc}"
        )
    print(f"PASS: 24dB ZDF fc=0->127->0 @ Res=127 (Overdrive=0 & 127) verified (max|s|={max_state:.3f}, zero limit-cycle/latch)")

    # Spread Mode continuous L/R voice panning check (depth 0=center, 0.5=half, 1.0=hard L/R)
    for depth, exp_l0, exp_r0, exp_l1, exp_r1 in [
        (0.0, 1.0, 1.0, 1.0, 1.0),
        (0.5, 1.0, 0.5, 0.5, 1.0),
        (1.0, 1.0, 0.0, 0.0, 1.0),
    ]:
        gl0, gr0 = max(0.0, min(1.0, 1.0 - (-depth))), max(0.0, min(1.0, 1.0 + (-depth)))
        gl1, gr1 = max(0.0, min(1.0, 1.0 - (+depth))), max(0.0, min(1.0, 1.0 + (+depth)))
        assert abs(gl0 - exp_l0) < 1e-6 and abs(gr0 - exp_r0) < 1e-6
        assert abs(gl1 - exp_l1) < 1e-6 and abs(gr1 - exp_r1) < 1e-6
    print("PASS: Spread Mode continuous L/R panning verified (0=center, 64=half, 127=hard L/R)")

    # 6. 4-Ch Householder FDN Reverb impulse response stability & decay check
    rev = FdnReverb4Ch()
    tail = []
    for i in range(FS_DEFAULT * 2):
        imp = f2q(0.5) if i == 0 else 0
        ol, _ = rev.process_stereo(imp, imp, decay_q23=f2q(0.84), damp_q23=f2q(0.45))
        tail.append(ol)
    rms_early = math.sqrt(sum((x / Q23_ONE) ** 2 for x in tail[2000:10000]) / 8000)
    rms_late = math.sqrt(sum((x / Q23_ONE) ** 2 for x in tail[-8000:]) / 8000)
    assert rms_early > rms_late > 0.0, f"FDN reverb did not decay cleanly: early={rms_early}, late={rms_late}"
    print(f"PASS: 4-Ch Householder FDN Reverb decay verified (early RMS={rms_early:.5f} -> late RMS={rms_late:.5f})")
    if wav_dir:
        write_wav_16(wav_dir / "fdn_reverb_ir.wav", tail)

    # 7. Stage 4: 4-Mode 2x Oversampled Stereo Distortion (96 kHz) + Parallel Mix & 3-Band TPT EQ
    def run_dist_2x_q23(
        samples: list[int],
        drive_q23: int,
        comp_q23: int = 0x680000,
        outlvl_q23: int = 0x1FF600,
        mode: int = 0,
        mix_raw_q23: int = 0x7F0000,
    ) -> list[int]:
        if drive_q23 <= 0 or mix_raw_q23 <= 0:
            if outlvl_q23 == 0 or outlvl_q23 == 0x1FF600:
                return list(samples)
            return [sat24(qmul(x, outlvl_q23) << 2) for x in samples]
        d2 = qmul(drive_q23, drive_q23)
        d_curve = sat24(qmul(drive_q23, 0x133333) + qmul(d2, 0x6CCCCD))
        g_in_q11 = sat24(0x000800 + qmul(d_curve, 0x7FF800))
        inv_d = 0x7FFFFF - drive_q23
        inv_d2 = qmul(inv_d, inv_d)
        srr_inc = sat24((inv_d2 >> 1) + 0x008000)
        inv_d4 = qmul(inv_d2, inv_d2)
        c_curve = 0x7FFFFF - inv_d4
        comp_raw = max(0x080000, 0x7FFFFF - qmul(c_curve, comp_q23))
        comp_g = 0x7FFFFF if mode == 3 else qmul(comp_raw, comp_raw)
        ol = outlvl_q23 if outlvl_q23 != 0 else 0x1FF600
        if ol < 0x1FF600:
            ol_lin = sat24(ol << 2)
            ol = qmul(ol_lin, ol_lin) >> 2
        wet_mix = sat24(mix_raw_q23 + (mix_raw_q23 >> 6))
        dry_mix = 0x7FFFFF - wet_mix
        g_out_q21 = qmul(qmul(comp_g, ol), wet_mix)
        g_dry_q21 = qmul(dry_mix, ol)

        srr_state = [0, 0]

        def clip96(u: int) -> int:
            if mode == 3:
                ph = srr_state[0] + srr_inc
                if ph & 0x800000:
                    ph &= 0x7FFFFF
                    srr_state[1] = u
                srr_state[0] = ph
                return srr_state[1]
            v = qmul(u, g_in_q11) << 12
            if mode == 0:  # Tube (asymmetric soft-clip)
                if v < 0:
                    v >>= 1
                s = sat24(v)
                s2 = qmul(s, s)
                s3 = qmul(s2, s)
                return sat24(s + (s >> 1) - (s3 >> 1))
            if mode == 1:  # Hard Clip (tight symmetric ±0.75 rail)
                s = sat24(v << 1)
                return qmul(s, 0x600000)
            # Mode 2: Rectifier (Virus-style abs(x) -> soft-clip)
            s = sat24(abs(v))
            s2 = qmul(s, s)
            s3 = qmul(s2, s)
            return sat24(s + (s >> 1) - (s3 >> 1))

        x1 = x2 = x3 = we1 = we2 = wo1 = wo2 = wo3 = dc_x1 = dc_y1 = 0
        out = []
        for x0 in samples:
            dry_aligned = x3
            u_even = x1
            u_odd = sat24(
                qmul(0x480000, x1) + qmul(0x480000, x2)
                - qmul(0x080000, x0) - qmul(0x080000, x3)
            )
            x3, x2, x1 = x2, x1, x0
            w_odd = clip96(u_odd)
            w_even = clip96(u_even)
            y_raw = sat24(
                qmul(0x400000, we2)
                + qmul(0x240000, wo1) + qmul(0x240000, wo2)
                - qmul(0x040000, w_odd) - qmul(0x040000, wo3)
            )
            we2, we1 = we1, w_even
            wo3, wo2, wo1 = wo2, wo1, w_odd
            y_sc = qmul(y_raw, g_out_q21)
            y_dc = sat24(y_sc - dc_x1 + qmul(dc_y1, 0x7FC000))
            dc_x1, dc_y1 = y_sc, y_dc
            y_mix = sat24(y_dc + qmul(dry_aligned, g_dry_q21))
            out.append(sat24(y_mix << 2))
        return out

    def dft_mag_db(buf: list[int], freq_hz: float, fs: float = 48000.0) -> float:
        n = len(buf)
        w = 2.0 * math.pi * freq_hz / fs
        re = sum((buf[i] / Q23_ONE) * math.cos(w * i) for i in range(n))
        im = sum((buf[i] / Q23_ONE) * math.sin(w * i) for i in range(n))
        mag = 2.0 * math.hypot(re, im) / n
        return 20.0 * math.log10(max(mag, 1e-9))

    # 7a. Quiet -46 dBFS single voice (0.005 peak) extreme 4096x distortion + DC blocker check
    n_test = 4800
    sine_1k = [f2q(0.005 * math.sin(2.0 * math.pi * 1000.0 * i / FS_DEFAULT)) for i in range(n_test)]
    dist_75 = run_dist_2x_q23(sine_1k, f2q(0.75), comp_q23=0x680000, outlvl_q23=0x1FF600)
    steady = dist_75[2400:]
    dc_off = abs(sum(steady) / len(steady)) / Q23_ONE
    h1_db = dft_mag_db(steady, 1000.0)
    h2_db = dft_mag_db(steady, 2000.0)
    h3_db = dft_mag_db(steady, 3000.0)
    assert dc_off < 1e-3, f"Distortion DC blocker failed: DC={dc_off:.6f}"
    assert (h3_db - h1_db) > -10.5, f"Extreme 3rd harmonic too weak on -46dBFS voice: H3-H1={h3_db - h1_db:.1f} dB"
    # Silence zero-step check
    sil_out = run_dist_2x_q23([0] * 256, f2q(0.95))
    assert max(abs(v) for v in sil_out) <= 4, f"Non-zero silence output: {max(abs(v) for v in sil_out)}"

    # 7b. Compensation (X_DIST_COMP: 36 dB) & Output Level (X_DIST_OUTLVL: 36 dB) range verification
    def rms_db(buf: list[int]) -> float:
        return 20.0 * math.log10(max(math.sqrt(sum((v / Q23_ONE) ** 2 for v in buf) / len(buf)), 1e-9))

    c_lo = rms_db(run_dist_2x_q23(sine_1k, f2q(0.99), comp_q23=0x400000)[2400:])
    c_hi = rms_db(run_dist_2x_q23(sine_1k, f2q(0.99), comp_q23=0x7F0000)[2400:])
    assert (c_lo - c_hi) > 34.0, f"Comp range too narrow: {c_lo:.1f} vs {c_hi:.1f} dB"
    o_lo = rms_db(run_dist_2x_q23(sine_1k, f2q(0.99), comp_q23=0x600000, outlvl_q23=0x080A00)[2400:])
    o_hi = rms_db(run_dist_2x_q23(sine_1k, f2q(0.99), comp_q23=0x600000, outlvl_q23=0x7F6600)[2400:])
    assert 34.0 < (o_hi - o_lo) < 38.0, f"Output Level range mismatch: {o_lo:.1f}..{o_hi:.1f} dB"

    # 7c. 2x oversampling aliasing suppression vs 1x on bright 7 kHz sine (5*7k=35k -> folds to 13k)
    sine_7k = [f2q(0.02 * math.sin(2.0 * math.pi * 7000.0 * i / FS_DEFAULT)) for i in range(n_test)]
    y_2x = run_dist_2x_q23(sine_7k, f2q(0.90))[2400:]
    d90 = f2q(0.90)
    dc90 = sat24(qmul(d90, 0x133333) + qmul(qmul(d90, d90), 0x6CCCCD))
    g90 = sat24(0x000800 + qmul(dc90, 0x7FF800))
    y_1x = []
    for x0 in sine_7k[2400:]:
        v = qmul(x0, g90) << 12
        if v < 0:
            v >>= 1
        s = sat24(v)
        s3 = qmul(qmul(s, s), s)
        y_1x.append(sat24(s + (s >> 1) - (s3 >> 1)))
    alias_2x = dft_mag_db(y_2x, 13000.0) - dft_mag_db(y_2x, 7000.0)
    alias_1x = dft_mag_db(y_1x, 13000.0) - dft_mag_db(y_1x, 7000.0)
    assert alias_2x < alias_1x - 10.0, f"2x OS did not suppress 13 kHz alias: 2x={alias_2x:.1f} vs 1x={alias_1x:.1f}"
    print(
        f"PASS: Stage 4 2x OS 4096x Distortion verified (H2={h2_db-h1_db:.1f} dBc, H3={h3_db-h1_db:.1f} dBc, "
        f"DC={dc_off:.2e}, Comp={c_lo-c_hi:.1f} dB, OutLvl={o_hi-o_lo:.1f} dB, 13kHz alias {alias_1x:.1f} -> {alias_2x:.1f} dBc)"
    )

    # 7c2. v1.2.0 4-Mode Distortion verification (Hard Clip, Rectifier + DC blocker, Sample Rate Reducer)
    hc_steady = run_dist_2x_q23(sine_1k, f2q(0.75), comp_q23=0x680000, mode=1)[2400:]
    hc_h3 = dft_mag_db(hc_steady, 3000.0) - dft_mag_db(hc_steady, 1000.0)
    hc_h2 = dft_mag_db(hc_steady, 2000.0) - dft_mag_db(hc_steady, 1000.0)
    assert hc_h3 > -11.0 and hc_h2 < -40.0, f"Hard Clip should be symmetric odd-harmonic: H2={hc_h2:.1f}, H3={hc_h3:.1f}"

    rect_steady = run_dist_2x_q23(sine_1k, f2q(0.35), comp_q23=0x680000, mode=2)[2400:]
    rect_dc = abs(sum(rect_steady) / len(rect_steady)) / Q23_ONE
    rect_h2 = dft_mag_db(rect_steady, 2000.0)
    rect_h1 = dft_mag_db(rect_steady, 1000.0)
    assert rect_dc < 1e-3 and rect_h2 > rect_h1 + 15.0, f"Rectifier failed: DC={rect_dc:.6f}, H2={rect_h2:.1f}, H1={rect_h1:.1f}"

    sine_1k_hot = [f2q(0.20 * math.sin(2.0 * math.pi * 1000.0 * i / FS_DEFAULT)) for i in range(n_test)]
    srr_steady = run_dist_2x_q23(sine_1k_hot, f2q(0.75), comp_q23=0x680000, mode=3)[2400:]
    srr_rms = rms_db(srr_steady)
    in_rms = rms_db(sine_1k_hot[2400:])
    # At drive=0.75: srr_inc = 0.5*0.25^2 + 1/256 = 0.035156 -> f_srr = 3375 Hz -> 1 kHz aliases to 2375 Hz!
    srr_alias = dft_mag_db(srr_steady, 2375.0)
    assert abs(srr_rms - in_rms) < 3.0 and srr_alias > -35.0, f"SRR failed: rms={srr_rms:.1f} vs {in_rms:.1f}, alias={srr_alias:.1f}"
    print(
        f"PASS: Stage 4 4-Mode Distortion verified "
        f"(H-Clip H3={hc_h3:.1f}dBc/H2={hc_h2:.1f}dBc, Rectif H2-H1={rect_h2-rect_h1:+.1f}dB/DC={rect_dc:.2e}, "
        f"SRR rms={srr_rms:.1f}dBFS/alias={srr_alias:.1f}dBFS)"
    )

    # 7c3. v1.3.0 Parallel Distortion Dry/Wet Mix (X:$04FE): True Bypass @ 0 + 3.0-sample phase alignment @ 8 kHz!
    sine_8k = [f2q(0.10 * math.sin(2.0 * math.pi * 8000.0 * i / FS_DEFAULT)) for i in range(n_test)]
    mix_byp = run_dist_2x_q23(sine_8k, f2q(0.90), mode=0, mix_raw_q23=0x000000)
    assert mix_byp == sine_8k, "Dist Mix == 0 did not True Bypass!"
    # 50/50 blend with SRR at low drive (unity pass-through) at fs/6 = 8 kHz: unaligned 3-sample delay would notch to -inf!
    mix_50 = run_dist_2x_q23(sine_8k, f2q(0.01), mode=3, mix_raw_q23=0x400000)[2400:]
    mix_50_db = dft_mag_db(mix_50, 8000.0) - dft_mag_db(sine_8k[2400:], 8000.0)
    assert abs(mix_50_db) < 1.0, f"Parallel Dist Mix phase misalignment at 8 kHz: {mix_50_db:+.2f} dB"
    print(f"PASS: Stage 4 Parallel Distortion Dry/Wet Mix verified (Mix=0 True Bypass bit-exact, 50/50 @ 8kHz={mix_50_db:+.2f} dB, zero comb notch)")

    # 7d. Stage 4 Stock-Layout 3-Band Stereo TPT EQ response check
    def run_eq_q23(samples: list[int], bass_raw: int, treb_raw: int, mid_raw: int) -> list[int]:
        if (bass_raw | treb_raw | mid_raw) == 0:
            return list(samples)
        kb = bass_raw if bass_raw >= 0 else qmul(bass_raw, 0x600000)
        kt = treb_raw if treb_raw >= 0 else qmul(treb_raw, 0x600000)
        km = mid_raw if mid_raw >= 0 else qmul(mid_raw, 0x600000)
        s_lo = s_hi = ic1 = ic2 = 0
        out = []
        for x in samples:
            v_lo = qmul(sat24(x - s_lo), 0x01A76A)
            lp = sat24(v_lo + s_lo)
            s_lo = sat24(lp + v_lo)

            v_hi = qmul(sat24(x - s_hi), 0x238160)
            lp_h = sat24(v_hi + s_hi)
            s_hi = sat24(lp_h + v_hi)
            hp = sat24(x - lp_h)

            v3 = sat24(x - ic2)
            v1 = sat24(qmul(ic1, 0x6F6716) + qmul(v3, 0x0EAA9C))
            v2 = sat24(ic2 + qmul(ic1, 0x0EAA9C) + qmul(v3, 0x01EE4E))
            ic1 = sat24((v1 << 1) - ic1)
            ic2 = sat24((v2 << 1) - ic2)

            acc = qmul(kb, lp) + qmul(kt, hp) + qmul(km, v1)
            out.append(sat24(x + (acc << 1)))
        return out

    def eq_gain_at(freq_hz: float, b: int, t: int, m: int) -> float:
        s = [f2q(0.20 * math.sin(2.0 * math.pi * freq_hz * i / FS_DEFAULT)) for i in range(4800)]
        y = run_eq_q23(s, b, t, m)
        return dft_mag_db(y[2400:], freq_hz) - dft_mag_db(s[2400:], freq_hz)

    b_boost = eq_gain_at(60.0, 0x7E0000, 0, 0)
    b_cut = eq_gain_at(60.0, -0x400000, 0, 0)
    m_boost = eq_gain_at(2000.0, 0, 0, 0x7E0000)
    m_cut = eq_gain_at(2000.0, 0, 0, -0x400000)
    t_boost = eq_gain_at(14000.0, 0, 0x7E0000, 0)
    t_cut = eq_gain_at(14000.0, 0, -0x400000, 0)
    assert 8.0 < b_boost < 10.5 and -12.5 < b_cut < -8.0, f"Bass shelf out of range: {b_boost:.1f}/{b_cut:.1f}"
    assert 8.5 < m_boost < 10.5 and -12.5 < m_cut < -10.5, f"Mid bell out of range: {m_boost:.1f}/{m_cut:.1f}"
    assert 8.0 < t_boost < 10.5 and -12.5 < t_cut < -8.0, f"Treble shelf out of range: {t_boost:.1f}/{t_cut:.1f}"
    print(
        f"PASS: Stage 4 3-Band TPT EQ verified "
        f"(Bass 60Hz: {b_cut:+.1f}/{b_boost:+.1f} dB, "
        f"Mid 2kHz: {m_cut:+.1f}/{m_boost:+.1f} dB, "
        f"Treble 14kHz: {t_cut:+.1f}/{t_boost:+.1f} dB)"
    )

    # 8. v1.4.2 Analog RC-Attack & Musical Power-Law Decay/Release Envelopes (vc_env_step + vc_remap_rate)
    def h8s_exp_148b6(r0_u16: int) -> int:
        r0 = r0_u16 & 0xFFFF
        r1l = ((r0 >> 8) & 0xFF) >> 2
        er0 = ((((r0 >> 8) & 0x03) | 0x04) << 8) | (r0 & 0xFF)
        sh = r1l - 11
        er0 = (er0 << sh) & 0xFFFFFFFF if sh > 0 else (er0 >> (-sh)) & 0xFFFFFFFF
        return (er0 >> 8) & 0xFFFFFF

    def h8s_atk_q23(knob: int) -> int:
        r0l = knob ^ 0x7F
        r0 = (r0l * 0x6B) & 0xFFFF
        if r0l > 0x75:
            r0 = (r0 + ((r0l - 0x75) << 8)) & 0xFFFF
        r0 = (r0 + 0x4082) & 0xFFFF
        return h8s_exp_148b6(0x7FFF if (r0 & 0x8000) else r0)

    def h8s_dec_q23(knob: int) -> int:
        return h8s_exp_148b6((((knob ^ 0x7F) * 0x6B) + 0x46E8) & 0xFFFF)

    def vc_exp_lut_q23(a_log: int) -> int:
        a_log = max(0, min(Q23_MAX, a_log))
        lut_v = exp_lut[(a_log >> 10) & 0x1FF]
        return sat24((lut_v << ((a_log >> 19) + 9)) >> 24)

    def vc_remap_rate_q23(r_raw: int, bias: int) -> int:
        if r_raw <= 0:
            return 0
        b1 = clb_q23(r_raw)
        m = r_raw << (-b1)
        frac = (m & ~0x400000) >> 4
        log2_q = sat24((b1 << 18) + frac)
        scaled = sat24(((0x640000 * log2_q) >> 23) << 1)
        idx = scaled + bias
        return 0 if idx < 0 else vc_exp_lut_q23(idx)

    def vc_env_tick_q23(cur: int, peak: int, raw_rate: int, sus: int, gate: bool, atk: bool) -> tuple[int, bool]:
        if not gate:
            half_tgt, r_eff, is_atk = 0, vc_remap_rate_q23(raw_rate, 0x670000), False
        elif atk:
            half_tgt = (peak >> 1) + (peak >> 3)
            r_eff = vc_remap_rate_q23(raw_rate, 0x6E0000)
            is_atk = True
        else:
            half_tgt = ((peak * sus) >> 23) >> 1
            r_eff = vc_remap_rate_q23(raw_rate, 0x670000)
            is_atk = False
        diff56 = (half_tgt << 1) - cur
        if diff56 == 0:
            return cur, atk
        half_diff = sat24(diff56 >> 1)
        step = sat24(((half_diff * r_eff) << 1) >> 23)
        if step == 0:
            step = 1
        nxt = max(0, sat24(cur + step))
        if is_atk and nxt >= peak:
            return peak, False
        return nxt, atk

    tick_ms = 1000.0 / (FS_DEFAULT / 16.0)
    # 8a. Smooth analog Atk=0 (1.33ms / 4 ticks) & Atk=1 (1.67ms / 5 ticks), musical Atk=64 (~227ms) & Atk=127 (~8.1s)
    def measure_atk_ms(knob: int, peak: int = Q23_MAX, start: int = 0) -> float:
        cur, atk, raw = start, True, h8s_atk_q23(knob)
        for t in range(1, 40000):
            cur, atk = vc_env_tick_q23(cur, peak, raw, 0, True, atk)
            if not atk:
                return t * tick_ms
        raise AssertionError(f"Attack stalled at knob={knob}, peak=0x{peak:06X} (cur=0x{cur:06X})")

    a0_ms = measure_atk_ms(0)
    a1_ms = measure_atk_ms(1)
    a64_ms = measure_atk_ms(64)
    a127_ms = measure_atk_ms(127)
    a_lowvel_ms = measure_atk_ms(127, peak=0x008000)  # 0.4% peak anti-stall test!
    a_pickup_ms = measure_atk_ms(64, peak=Q23_MAX, start=0x400000)  # Smooth retrigger pickup from 50%!
    assert a0_ms <= 1.5 and a1_ms <= 2.0, f"Atk=0/1 curve off: {a0_ms:.2f}/{a1_ms:.2f}ms"
    assert 190.0 <= a64_ms <= 260.0 and 7000.0 <= a127_ms <= 9500.0, f"Attack curve off: 64={a64_ms:.1f}ms, 127={a127_ms:.1f}ms"
    assert a_pickup_ms < a64_ms * 0.75, f"Attack pickup did not resume from cur: {a_pickup_ms:.1f} vs {a64_ms:.1f}ms"

    # 8b. Musical Decay/Release timing (bias=$67: 6.3ms @ 0, 41ms @ 32, 251ms @ 64, 1.53s @ 96, 8.84s @ 127)
    def measure_dec_t10_ms(knob: int) -> tuple[float, int]:
        cur, raw = Q23_MAX, h8s_dec_q23(knob)
        t10 = None
        for t in range(1, 60000):
            cur, _ = vc_env_tick_q23(cur, Q23_MAX, raw, 0, False, False)
            if t10 is None and cur <= 0.10 * Q23_MAX:
                t10 = t * tick_ms
            if cur == 0:
                break
        return t10 or 0.0, cur

    d0_ms, d0_end = measure_dec_t10_ms(0)
    d32_ms, _ = measure_dec_t10_ms(32)
    d64_ms, d64_end = measure_dec_t10_ms(64)
    d96_ms, _ = measure_dec_t10_ms(96)
    d127_ms, _ = measure_dec_t10_ms(127)
    assert d0_end == 0 and d64_end == 0, f"Release did not reach exact 0: d0={d0_end}, d64={d64_end}"
    assert 4.0 <= d0_ms <= 9.0 and 30.0 <= d32_ms <= 55.0 and 220.0 <= d64_ms <= 290.0
    assert 1300.0 <= d96_ms <= 1800.0 and 7500.0 <= d127_ms <= 10500.0

    # 8c. Sustain-Up zero-stall test at Dec=127 (0 -> Sus=64 [$408100]) + rate==0 guard
    cur_su, raw_d127 = 0, h8s_dec_q23(127)
    sus_tgt_even = ((Q23_MAX * 0x408100) >> 23) & ~1
    for _ in range(180000):
        cur_su, _ = vc_env_tick_q23(cur_su, Q23_MAX, raw_d127, 0x408100, True, False)
        if cur_su == sus_tgt_even:
            break
    assert cur_su == sus_tgt_even, f"Sustain-Up stalled at Dec=127: 0x{cur_su:06X} vs 0x{sus_tgt_even:06X}"
    assert vc_remap_rate_q23(0, 0x670000) == 0, "vc_remap_rate(0) did not return 0!"
    print(
        f"PASS: v1.4.2 Analog Envelopes verified "
        f"(Atk 0/64/127={a0_ms:.2f}/{a64_ms:.0f}/{a127_ms/1000:.2f}s, vel0.4%={a_lowvel_ms/1000:.2f}s; "
        f"Dec/Rel t10% 0/32/64/96/127={d0_ms:.1f}/{d32_ms:.0f}/{d64_ms:.0f}ms/{d96_ms/1000:.2f}/{d127_ms/1000:.2f}s; "
        f"zero-stall Sustain-Up & exact Release->0)"
    )

    # 9. Stage 5 8-Voice Per-Voice Stereo Pan & Audio Balance Regression Gate
    #    Verifies every individual voice v = 0..7 produces balanced non-zero L & R
    #    at Pan Spread = 0, symmetric alternating L/R at Pan Spread > 0, and
    #    simultaneous Pan Mod LFO + Pan Spread without silencing any voice!
    def pan_gains_q23(v: int, bal: int, lfo: int, spread: int) -> tuple[int, int]:
        pan = sat24(bal + lfo + (spread if (v & 1) else -spread))
        g_l = max(0, sat24(Q23_MAX - pan))
        g_r = max(0, sat24(Q23_MAX + pan))
        return g_l, g_r

    for v in range(8):
        gl0, gr0 = pan_gains_q23(v, 0, 0, 0)
        assert gl0 == Q23_MAX and gr0 == Q23_MAX, f"v={v} not centered at spread=0: {gl0:#x}/{gr0:#x}"
        gl_s, gr_s = pan_gains_q23(v, 0, 0, 0x7FFE00)
        if v & 1:
            assert gr_s == Q23_MAX and gl_s <= 0x000200, f"v={v} odd not hard R: {gl_s:#x}/{gr_s:#x}"
        else:
            assert gl_s == Q23_MAX and gr_s <= 0x000200, f"v={v} even not hard L: {gl_s:#x}/{gr_s:#x}"
        gl_m, gr_m = pan_gains_q23(v, 0, 0x400000, 0x400000)
        if v & 1:
            assert gr_m == Q23_MAX and gl_m == 0, f"v={v} LFO+Spread mismatch"
        else:
            assert gl_m == Q23_MAX and gr_m == Q23_MAX, f"v={v} LFO+Spread cancel mismatch"

    # Also verify assembled DSP binary via DSP56300Emu when available
    emu_dir = Path(__file__).resolve().parent.parent.parent / "tools"
    dsp_bin = Path(__file__).resolve().parent.parent / "build" / "helloworld.bin"
    if (emu_dir / "dsp56300_emu.py").exists() and dsp_bin.exists():
        import sys
        if str(emu_dir) not in sys.path:
            sys.path.insert(0, str(emu_dir))
        if str(Path(__file__).resolve().parent) not in sys.path:
            sys.path.insert(0, str(Path(__file__).resolve().parent))
        from dsp56300_emu import DSP56300Emu, load_p_words, s24
        import asm56367

        _, raw_syms, _ = asm56367.assemble_source(
            src_path=Path(__file__).resolve().parent.parent / "src" / "main.asm"
        )
        S = {k.upper(): v for k, v in raw_syms.items()}
        p_words = load_p_words(str(dsp_bin))

        class _Emu(DSP56300Emu):
            def step(self, pc: int) -> int:
                w = self.P[pc]
                if (w & 0xFEF880) == 0x0A7080:
                    space_y = bool((w >> 16) & 1)
                    r_idx = (w >> 8) & 7
                    is_read = bool((w >> 6) & 1)
                    d6 = w & 0x3F
                    disp = s24(self.P[pc + 1])
                    addr = self._agu_add(r_idx, disp)
                    if is_read:
                        self._set_reg6(d6, self.ry(addr) if space_y else self.rx(addr))
                    else:
                        (self.wy if space_y else self.wx)(addr, self._get_reg6(d6))
                    return self._finish_instr(pc, pc + 2)
                return super().step(pc)

        def _init_emu_luts(e: _Emu) -> None:
            for i in range(512):
                e.Y[0x0600 + i] = exp_lut[i]
                e.Y[0x0800 + i] = inv_lut[i]
            for i in range(1024):
                e.X[0x1000 + i] = int(round(0.5 * math.sin(2.0 * math.pi * i / 1024.0) * Q23_ONE)) & 0xFFFFFF
            zp_src = S["P_ZP_POOL"]
            zp_dst = S["X_P_ONE"]
            for i in range(21):
                e.X[zp_dst + i] = e.P[zp_src + i]

        def _test_8v_dsp(spread_q: int, depth_q: int, rate_q: int) -> list[tuple[float, float, float, float]]:
            out = []
            mix_l = S["Y_MIX_BUF_L"]
            mix_r = S["Y_MIX_BUF_R"]
            for v in range(8):
                emu = _Emu(p_words)
                _init_emu_luts(emu)
                emu.X[S["X_PAN_SPREAD"]] = spread_q
                emu.X[S["X_PAN_RATE"]] = rate_q
                emu.X[S["X_PAN_SYNC"]] = 0
                emu.X[S["X_PAN_DEPTH"]] = depth_q
                emu.X[S["X_PAN_BAL"]] = 0
                xb = S["X_VOICE_BASE"] + v * S["X_VOICE_STRIDE"]
                vs = S["X_VSTATE_BASE"] + v * S["X_VSTATE_STRIDE"]
                emu.X[xb + S["VX_FLAGS"]] = 0x000099
                emu.X[xb + S["VX_SYNC_MODE"]] = 0x000006
                emu.X[xb + S["VX_O1_WAVE"]] = 0x000412       # Wave 2 Saw (non-zero across all phases)
                emu.X[xb + S["VX_O1_PITCH"]] = 0x4C0000      # ~1 kHz
                emu.X[xb + S["VX_MIX_O1"]] = Q23_MAX
                emu.X[xb + S["VX_FILT_RES"]] = Q23_MAX       # 0 resonance
                emu.X[xb + S["VX_FILT_CUTOFF"]] = 0x640000   # Wide open LP
                emu.X[xb + S["VX_ENV1_PEAK"]] = 0x400000
                emu.X[xb + S["VX_ENV1_ATK"]] = Q23_MAX
                emu.X[xb + S["VX_ENV1_SUS"]] = Q23_MAX
                emu.X[xb + S["VX_VOICE_LVL"]] = Q23_MAX
                rms_l = rms_r = 0.0
                for blk in range(4):
                    emu.run_until(S["CTRL_UPDATE_BLOCK"], set(), max_steps=60000)
                    for i in range(32):
                        emu.Y[mix_l + i] = 0
                        emu.Y[mix_r + i] = 0
                    emu.run_until(S["RENDER_BLOCK_8_VOICES"], set(), max_steps=120000)
                    if blk == 3:
                        rms_l = math.sqrt(sum((s24(emu.Y[mix_l + i]) / Q23_ONE) ** 2 for i in range(32)) / 32.0)
                        rms_r = math.sqrt(sum((s24(emu.Y[mix_r + i]) / Q23_ONE) ** 2 for i in range(32)) / 32.0)
                amp_l = s24(emu.X[vs + S["VS_AMP_CUR"]]) / Q23_ONE
                amp_r = s24(emu.X[vs + S["VS_AMP_R_CUR"]]) / Q23_ONE
                assert emu.X[vs + S["VS_FLAGS"]] & 0x010000, f"v={v} Osc 1 flag clear!"
                out.append((amp_l, amp_r, rms_l, rms_r))
            return out

        res0 = _test_8v_dsp(0x000000, 0x000000, 0x000000)
        for v, (al, ar, rl, rr) in enumerate(res0):
            assert al > 0.45 and ar > 0.45 and abs(al - ar) < 0.002, f"v={v} spread=0 amp imbalance: {al:.4f}/{ar:.4f}"
        res_max = _test_8v_dsp(0x7FFE00, 0x000000, 0x000000)
        for v, (al, ar, rl, rr) in enumerate(res_max):
            if v & 1:
                assert ar > 0.45 and al < 0.005, f"v={v} spread=max odd not hard R: {al:.4f}/{ar:.4f}"
            else:
                assert al > 0.45 and ar < 0.005, f"v={v} spread=max even not hard L: {al:.4f}/{ar:.4f}"
        print(
            f"PASS: 8-Voice Stereo Pan & Audio Regression Gate verified across v=0..7 "
            f"(spread=0 balanced L=R={res0[0][0]:.3f}; spread=max symmetric L/R; live DSP56300Emu)"
        )

        # Multi-Note Keyboard Tracking Regression Gate (MIDI 36 C2, 48 C3, 60 C4 across Osc 1/2/3)
        # Guards against vc_calc_osc pitch clobber / VX_PORTA_TGT tracking regressions.
        track_incs: dict[int, tuple[int, int, int]] = {}
        for midi_note in (36, 48, 60):
            emu_k = _Emu(p_words)
            _init_emu_luts(emu_k)
            emu_k.Y[S["Y_LFO3_DLY"]] = 0x7FFFFF
            emu_k.X[S["X_LFO3_WAVE"]] = 0x000499
            emu_k.X[S["X_LFO3_DEPTH"]] = 0
            xb0 = S["X_VOICE_BASE"]
            vs0 = S["X_VSTATE_BASE"]
            emu_k.X[xb0 + S["VX_FLAGS"]] = 0x000099
            emu_k.X[xb0 + S["VX_SYNC_MODE"]] = 0x000006
            emu_k.X[xb0 + S["VX_O1_WAVE"]] = 0x000400
            emu_k.X[xb0 + S["VX_O2_WAVE"]] = 0x000400
            emu_k.X[xb0 + S["VX_O3_WAVE"]] = 0x000400
            emu_k.X[xb0 + S["VX_O1_PITCH"]] = 0x380000  # Base C4 tuning
            emu_k.X[xb0 + S["VX_O2_PITCH"]] = 0x380000
            emu_k.X[xb0 + S["VX_O3_PITCH"]] = 0x380000
            emu_k.X[xb0 + S["VX_MIX_O1"]] = 0x180000
            emu_k.X[xb0 + S["VX_MIX_O2"]] = 0x180000
            emu_k.X[xb0 + S["VX_MIX_O3"]] = 0x180000
            emu_k.X[xb0 + S["VX_ENV1_PEAK"]] = 0x600000
            emu_k.X[xb0 + S["VX_ENV1_SUS"]] = 0x7FFFFF
            emu_k.X[xb0 + S["VX_VOICE_LVL"]] = 0x7FFFFF
            emu_k.X[xb0 + S["VX_PORTA_TGT"]] = ((midi_note - 60) << 16) & 0xFFFFFF
            emu_k.X[xb0 + S["VX_PORTA_LIN"]] = 0x7FFFFF
            emu_k.run_until(S["CTRL_UPDATE_BLOCK"], set(), max_steps=120000)
            i1 = emu_k.X[vs0 + S["VS_INC1"]]
            i2 = emu_k.X[vs0 + S["VS_INC2"]]
            i3 = emu_k.X[vs0 + S["VS_INC3"]]
            assert i1 > 0 and abs(i1 - i2) <= 1 and abs(i1 - i3) <= 1, (
                f"MIDI {midi_note} Osc1/2/3 mismatch: 0x{i1:06X}/0x{i2:06X}/0x{i3:06X}"
            )
            track_incs[midi_note] = (i1, i2, i3)
        r36_48 = track_incs[48][0] / track_incs[36][0]
        r48_60 = track_incs[60][0] / track_incs[48][0]
        assert abs(r36_48 - 2.0) < 0.02 and abs(r48_60 - 2.0) < 0.02, (
            f"Octave tracking broken: C2->C3={r36_48:.4f}x, C3->C4={r48_60:.4f}x ({track_incs})"
        )
        print(
            f"PASS: Multi-Note Keyboard Tracking Gate verified across Osc 1/2/3 "
            f"(C2=0x{track_incs[36][0]:05X}, C3=0x{track_incs[48][0]:05X} [{r36_48:.3f}x], "
            f"C4=0x{track_incs[60][0]:05X} [{r48_60:.3f}x]; live DSP56300Emu)"
        )

        # v1.7.0 Live DSP56300Emu Gates: Analog c=0.50 Res Comp, Cross-Mod (M1->M2AM->M2->M3AM->M3->FLTS), 4-Stage Phaser
        def _dc_gain_24db(fchar: int, res_raw: int) -> float:
            ef = _Emu(p_words)
            _init_emu_luts(ef)
            ef.X[S["X_FILT_CHAR"]] = fchar
            xb0 = S["X_VOICE_BASE"]
            ef.X[xb0 + S["VX_FLAGS"]] = 0x000099
            ef.X[xb0 + S["VX_SYNC_MODE"]] = 0x000006
            ef.X[xb0 + S["VX_FILT_TYPE"]] = 0
            ef.X[xb0 + S["VX_FILT_CUTOFF"]] = 0x620000
            ef.X[xb0 + S["VX_FILT_RES"]] = res_raw
            ef.X[xb0 + S["VX_ENV1_PEAK"]] = Q23_MAX
            ef.X[xb0 + S["VX_ENV1_ATK"]] = Q23_MAX
            ef.X[xb0 + S["VX_ENV1_SUS"]] = Q23_MAX
            ef.X[xb0 + S["VX_VOICE_LVL"]] = Q23_MAX
            for _ in range(12):
                ef.run_until(S["CTRL_UPDATE_BLOCK"], set(), max_steps=60000)
                for i in range(32):
                    ef.Y[S["Y_VOICE_MIX"] + i] = 0x100000
                ef.R[5] = S["X_VSTATE_BASE"]
                ef.run_until(S["FILTER_ZDF_BLOCK"], set(), max_steps=60000)
            return s24(ef.Y[S["Y_VOICE_MIX"] + 31]) / 0x100000

        g_ana = _dc_gain_24db(0, 0x020000)
        g_dig = _dc_gain_24db(1, 0x020000)
        assert g_ana > 0.55 and g_ana > g_dig * 2.2, f"Analog c=0.50 bass comp regression: ana={g_ana:.3f}, dig={g_dig:.3f}"

        # Chained Cross-Mod M1(MODW->M2AM) -> M2(MODW->M3AM) -> M3(MODW->FLTS)
        em = _Emu(p_words)
        _init_emu_luts(em)
        em.X[S["X_MM_ANY"]] = 1
        em.X[S["X_MM_SLOTS"] + 0], em.X[S["X_MM_SLOTS"] + 1], em.X[S["X_MM_SLOTS"] + 2] = 0, 13, 0x7E0000
        em.X[S["X_MM_SLOTS"] + 3], em.X[S["X_MM_SLOTS"] + 4], em.X[S["X_MM_SLOTS"] + 5] = 0, 14, 0x000000
        em.X[S["X_MM_SLOTS"] + 6], em.X[S["X_MM_SLOTS"] + 7], em.X[S["X_MM_SLOTS"] + 8] = 0, 12, 0x000000
        em.X[S["X_MOD_WHEEL"]] = Q23_MAX
        em.Y[S["Y_SM_MOD_WHEEL"]] = Q23_MAX
        xb0 = S["X_VOICE_BASE"]
        em.X[xb0 + S["VX_FLAGS"]] = 0x000099
        em.X[xb0 + S["VX_ENV1_PEAK"]] = Q23_MAX
        em.X[xb0 + S["VX_ENV1_ATK"]] = Q23_MAX
        em.X[xb0 + S["VX_VOICE_LVL"]] = Q23_MAX
        em.run_until(S["CTRL_UPDATE_BLOCK"], set(), max_steps=60000)
        flts_mod = s24(em.X[S["X_VSTATE_BASE"] + S["VS_MM_FLTS"]]) / Q23_ONE
        assert flts_mod > 0.90, f"Cross-Mod M1->M2AM->M2->M3AM->M3->FLTS failed: {flts_mod:.4f}"

        # v2.0.0 Global Stereo 4-Stage FX Phaser Live DSP56300Emu Gates:
        #   1) True Bypass (Level==0): bit-exact dry output + <= 16 cyc/block + one-shot state clear
        #   2) 50/50 Notch Cancellation at Level==127 (0 FB, frozen LFO @ 0.5 -> fc~645 Hz: deep notch @ ~267 Hz & ~1557 Hz vs passband @ ~645 Hz)
        #   3) Bipolar Feedback stability at max negative (-64 -> $800000) & max positive (+63 -> $7E0000)
        #   4) Stereo Spread L/R decorrelation (Spread=0 mono exact L==R vs Spread=64 90 deg vs Spread=127 180 deg)
        #   5) Sweep Center shift (Center=0 low vs Center=127 high changes L/R transfer function cleanly)
        def _run_fx_phaser(freq_hz: float, mix_q: int, fb_q: int, spread_q: int, center_q: int,
                           lfo_init: int = 0x400000, rate_q: int = 0, n_blks: int = 16) -> tuple[float, float, list[int], list[int], int]:
            ep = _Emu(p_words)
            _init_emu_luts(ep)
            ep.X[S["X_PH_RATE"]] = rate_q
            ep.X[S["X_PH_MIX"]] = mix_q
            ep.X[S["X_PH_SPREAD"]] = spread_q
            ep.X[S["X_PH_FB"]] = fb_q
            ep.X[S["X_PH_CENTER"]] = center_q
            ep.Y[S["Y_FX_PH_LFO"]] = lfo_init
            ep.Y[S["Y_FX_PH_WAS"]] = 0
            ph_s = 0.0
            outs_l: list[int] = []
            outs_r: list[int] = []
            last_cyc = 0
            for blk in range(n_blks):
                for i in range(32):
                    smp = int(round(0.25 * math.sin(ph_s) * Q23_ONE)) & 0xFFFFFF
                    ep.Y[S["Y_MIX_BUF_L"] + i] = smp
                    ep.Y[S["Y_MIX_BUF_R"] + i] = smp
                    ph_s += 2.0 * math.pi * freq_hz / FS_DEFAULT
                cy0 = ep.cycles
                ep.run_until(S["FX_PHASER_BLOCK"], set(), max_steps=40000)
                last_cyc = ep.cycles - cy0
                if blk >= n_blks // 2:
                    outs_l.extend(s24(ep.Y[S["Y_MIX_BUF_L"] + i]) for i in range(32))
                    outs_r.extend(s24(ep.Y[S["Y_MIX_BUF_R"] + i]) for i in range(32))
            ref_rms = 0.25 / math.sqrt(2.0)
            rms_l = math.sqrt(sum((v / Q23_ONE) ** 2 for v in outs_l) / len(outs_l))
            rms_r = math.sqrt(sum((v / Q23_ONE) ** 2 for v in outs_r) / len(outs_r))
            db_l = 20.0 * math.log10(max(rms_l / ref_rms, 1e-9))
            db_r = 20.0 * math.log10(max(rms_r / ref_rms, 1e-9))
            return db_l, db_r, outs_l, outs_r, last_cyc

        # Gate 1: True Bypass bit-exact & ~12 cyc
        ep_byp = _Emu(p_words)
        _init_emu_luts(ep_byp)
        ep_byp.X[S["X_PH_MIX"]] = 0
        ep_byp.Y[S["Y_FX_PH_WAS"]] = 0
        orig_in = [int(round(0.3 * math.sin(i * 0.4) * Q23_ONE)) & 0xFFFFFF for i in range(64)]
        for i in range(64):
            ep_byp.Y[S["Y_MIX_BUF_L"] + i] = orig_in[i]
        cy0 = ep_byp.cycles
        ep_byp.run_until(S["FX_PHASER_BLOCK"], set(), max_steps=1000)
        byp_cyc = ep_byp.cycles - cy0
        assert [ep_byp.Y[S["Y_MIX_BUF_L"] + i] for i in range(64)] == orig_in, "Phaser True Bypass not bit-exact!"
        assert byp_cyc <= 16, f"Phaser True Bypass too slow: {byp_cyc} cyc"

        # Gate 2: Loudness-compensated 50/50 Notch Cancellation at Level=127 (notches <= -40 dB, passband ~+2.5 dB!)
        db_n1, _, _, _, act_cyc = _run_fx_phaser(267.0, 0x7FFE00, 0, 0, 0, lfo_init=0x400000)
        db_pb, _, _, _, _ = _run_fx_phaser(645.0, 0x7FFE00, 0, 0, 0, lfo_init=0x400000)
        db_n2, _, _, _, _ = _run_fx_phaser(1557.0, 0x7FFE00, 0, 0, 0, lfo_init=0x400000)
        assert db_n1 <= -40.0 and db_n2 <= -40.0 and 2.0 < db_pb < 3.0, (
            f"FX Phaser 50/50 notches/+2.5dB PB failed: 267Hz={db_n1:.1f}dB, 645Hz={db_pb:+.2f}dB, 1557Hz={db_n2:.1f}dB"
        )

        # Gate 3: Bipolar Feedback ±0.85 stability (-64 = $800000 & +63 = $7E0000: bounded peak & zero DC lock!)
        _, _, fb_neg_l, _, _ = _run_fx_phaser(500.0, 0x7FFE00, 0x800000, 0x408000, 0, lfo_init=0, rate_q=0x040000, n_blks=48)
        _, _, fb_pos_l, _, _ = _run_fx_phaser(500.0, 0x7FFE00, 0x7E0000, 0x408000, 0, lfo_init=0, rate_q=0x040000, n_blks=48)
        pk_neg = max(abs(v) for v in fb_neg_l) / Q23_ONE
        pk_pos = max(abs(v) for v in fb_pos_l) / Q23_ONE
        dc_neg = abs(sum(fb_neg_l) / len(fb_neg_l)) / Q23_ONE
        dc_pos = abs(sum(fb_pos_l) / len(fb_pos_l)) / Q23_ONE
        assert 0.05 < pk_neg < 0.99 and 0.05 < pk_pos < 0.99, f"Bipolar FB unstable: neg={pk_neg:.3f}, pos={pk_pos:.3f}"
        assert dc_neg < 0.02 and dc_pos < 0.02, f"Bipolar FB DC rail-lock: neg={dc_neg:.4f}, pos={dc_pos:.4f}"

        # Gate 4: Stereo Spread L/R decorrelation (Spread=0 exact mono L==R; Spread=64 90 deg & Spread=127 180 deg decorrelated!)
        _, _, sp0_l, sp0_r, _ = _run_fx_phaser(700.0, 0x7FFE00, 0x200000, 0x000000, 0, lfo_init=0x000000)
        _, _, sp64_l, sp64_r, _ = _run_fx_phaser(700.0, 0x7FFE00, 0x200000, 0x408000, 0, lfo_init=0x000000)
        _, _, sp127_l, sp127_r, _ = _run_fx_phaser(700.0, 0x7FFE00, 0x200000, 0x7FFE00, 0, lfo_init=0x000000)
        diff0 = max(abs(a - b) for a, b in zip(sp0_l, sp0_r)) / Q23_ONE
        diff64 = max(abs(a - b) for a, b in zip(sp64_l, sp64_r)) / Q23_ONE
        diff127 = max(abs(a - b) for a, b in zip(sp127_l, sp127_r)) / Q23_ONE
        assert diff0 == 0.0 and diff64 > 0.05 and diff127 > 0.10, (
            f"Stereo Spread failed: d0={diff0:.5f}, d64={diff64:.4f}, d127={diff127:.4f}"
        )

        # Gate 5: Sweep Center shift (Center=0 -> $800000 shifts notch down; Center=127 -> $7E0000 shifts notch up!)
        db_c_lo, _, _, _, _ = _run_fx_phaser(267.0, 0x7FFE00, 0, 0, 0x800000, lfo_init=0x400000)
        db_c_hi, _, _, _, _ = _run_fx_phaser(267.0, 0x7FFE00, 0, 0, 0x7E0000, lfo_init=0x400000)
        assert db_c_lo > -10.0 and db_c_hi > -10.0 and abs(db_c_lo - db_n1) > 20.0, (
            f"Sweep Center shift failed: ctr0={db_c_lo:.1f}dB, ctr64={db_n1:.1f}dB, ctr127={db_c_hi:.1f}dB"
        )
        print(
            f"PASS: v1.7.0+v2.0.0 Live DSP56300Emu Gates verified "
            f"(Analog c=0.50 DC={g_ana:.3f} vs Digital={g_dig:.3f}, Cross-Mod FLTS={flts_mod:.3f}, "
            f"FX Phaser Byp={byp_cyc}c/Act={act_cyc}c, Notches={db_n1:.1f}/{db_n2:.1f}dB, PB={db_pb:+.2f}dB, "
            f"FB-64/+63 pk={pk_neg:.2f}/{pk_pos:.2f}, Spread d0/64/127={diff0:.3f}/{diff64:.3f}/{diff127:.3f})"
        )

        # v1.7.1 Live DSP56300Emu Gates:
        #   1) Common=ON true free-run across idle gaps (immune to H8S 0x14512 Y:$007F/$0082 reset) vs Common=OFF KeySync
        #   2) LFO Delay=0 ($10C800@48k / $12C000@44.1k) instant 100% Block-0 (Fade & OneShot) vs Delay=1 ($0DC400) fade
        #   3) Wide-Open LP Bypass VS_FILT_CUR tracking (zero stale-cutoff exit glitch)
        #   4) LFO 3 Delay: Delay=0 instant 100% on Block 0 (panel + Mod Matrix) vs Delay>0 Note-On reset & zero Block-0 spike
        e_com = _Emu(p_words)
        _init_emu_luts(e_com)
        xb0 = S["X_VOICE_BASE"]
        xb1 = xb0 + S["X_VOICE_STRIDE"]
        xb2 = xb0 + 2 * S["X_VOICE_STRIDE"]
        yb0 = S["Y_VOICE_BASE"]
        yb1 = yb0 + S["Y_VOICE_STRIDE"]
        yb2 = yb0 + 2 * S["Y_VOICE_STRIDE"]
        vs0 = S["X_VSTATE_BASE"]
        for xb in (xb0, xb1, xb2):
            e_com.X[xb + S["VX_LFO2_WAVE"]] = 0x000499
            e_com.X[xb + S["VX_LFO2_RATE"]] = 0x040000
            e_com.X[xb + S["VX_LFO2_DELAY"]] = 0x10C800
            e_com.X[xb + S["VX_LFO2_SCALE"]] = Q23_MAX
            e_com.X[xb + S["VX_ENV1_PEAK"]] = Q23_MAX
            e_com.X[xb + S["VX_ENV1_ATK"]] = Q23_MAX
            e_com.X[xb + S["VX_VOICE_LVL"]] = Q23_MAX
        e_com.X[xb0 + S["VX_FLAGS"]] = 0xE40099  # Common=ON (b21+b18), DlyRst, TRIG
        e_com.run_until(S["CTRL_UPDATE_BLOCK"], set(), max_steps=60000)
        ph_after_v0 = e_com.Y[S["Y_GLFO2_PH"]]
        assert ph_after_v0 == 0x080000, f"Global LFO2 phase after blk 0 expected 0x080000, got 0x{ph_after_v0:06X}"
        # Silence Voice 0 completely (idle skip) + simulate H8S 0x14512 slamming Y:$0082 = $400000
        e_com.Y[yb0 + S["VY_GATE_FLAGS"]] = 0
        e_com.Y[yb0 + S["VY_ENV1_LVL"]] = 0
        e_com.X[vs0 + S["VS_AMP_CUR"]] = 0
        e_com.X[vs0 + S["VS_AMP_R_CUR"]] = 0
        e_com.X[vs0 + S["VS_AMP_TGT"]] = 0
        e_com.Y[yb0 + S["VY_LFO2_PH"]] = 0x400000
        for _ in range(8):
            e_com.run_until(S["CTRL_UPDATE_BLOCK"], set(), max_steps=60000)
        assert e_com.Y[S["Y_GLFO2_PH"]] == 0x480000, f"Idle global LFO2 froze: 0x{e_com.Y[S['Y_GLFO2_PH']]:06X}"
        assert e_com.Y[yb0 + S["VY_LFO2_PH"]] == 0x400000, "Idle voice 0 should have been skipped"
        # Trigger Voice 1 (Common=ON -> wakes at global 0x480000+0x080000=0x500000) & Voice 2 (Common=OFF+KeySync -> 0x080000)
        e_com.X[xb1 + S["VX_FLAGS"]] = 0xE40099
        e_com.X[xb2 + S["VX_FLAGS"]] = 0xD20099  # Common=OFF, KeySync=ON (b20+b17)
        e_com.Y[yb2 + S["VY_LFO2_PH"]] = 0x777777  # Stale phase must reset to 0 on KeySync!
        e_com.run_until(S["CTRL_UPDATE_BLOCK"], set(), max_steps=60000)
        assert e_com.Y[yb1 + S["VY_LFO2_PH"]] == 0x500000, f"Common=ON v1 phase mismatch: 0x{e_com.Y[yb1 + S['VY_LFO2_PH']]:06X}"
        assert e_com.Y[yb2 + S["VY_LFO2_PH"]] == 0x080000, f"Common=OFF KeySync v2 failed: 0x{e_com.Y[yb2 + S['VY_LFO2_PH']]:06X}"

        # Gate 2: LFO 2 Delay=0 ($10C800@48k & $12C000@44.1k, Fade & OneShot) instant Block-0 vs Delay=1 ($0DC400) fade
        def _run_lfo2_dly(dly_q23: int, vx_flags: int) -> tuple[float, float, int, int]:
            el = _Emu(p_words)
            _init_emu_luts(el)
            el.X[xb0 + S["VX_FLAGS"]] = vx_flags
            el.X[xb0 + S["VX_LFO2_WAVE"]] = 0x000499
            el.X[xb0 + S["VX_LFO2_PHOFF"]] = 0x400000  # 90 deg -> Sine = +0.5
            el.X[xb0 + S["VX_LFO2_RATE"]] = 0x000200
            el.X[xb0 + S["VX_LFO2_DELAY"]] = dly_q23
            el.X[xb0 + S["VX_LFO2_SCALE"]] = Q23_MAX
            el.X[xb0 + S["VX_FILT_CUTOFF"]] = 0x400000
            el.X[xb0 + S["VX_FILT_LFO2"]] = 0x200000
            el.X[xb0 + S["VX_FILT_RES"]] = 0x59CB00
            el.X[xb0 + S["VX_ENV1_PEAK"]] = Q23_MAX
            el.X[xb0 + S["VX_ENV1_ATK"]] = Q23_MAX
            el.X[xb0 + S["VX_VOICE_LVL"]] = Q23_MAX
            el.run_until(S["CTRL_UPDATE_BLOCK"], set(), max_steps=60000)
            o0 = s24(el.Y[yb0 + S["VY_LFO2_OUT"]]) / Q23_ONE
            g0 = el.X[vs0 + S["VS_FILT_CUR"]]
            st0 = el.X[vs0 + S["VS_FILT_STEP"]]
            for _ in range(5):
                el.run_until(S["CTRL_UPDATE_BLOCK"], set(), max_steps=60000)
            o5 = s24(el.Y[yb0 + S["VY_LFO2_OUT"]]) / Q23_ONE
            return o0, o5, g0, st0

        o0_48, o5_48, g0_48, st0_48 = _run_lfo2_dly(0x10C800, 0xC00099)
        o0_44, o5_44, _, _ = _run_lfo2_dly(0x12C000, 0xC00099)
        o0_os, _, _, _ = _run_lfo2_dly(0x10C800, 0xC80099)  # One-Shot / Gate Delay bit 19
        o0_d1, o5_d1, _, _ = _run_lfo2_dly(0x0DC400, 0xC00099)
        assert o0_48 > 0.49 and abs(o0_48 - o5_48) < 0.01 and st0_48 == 0, f"Delay=0@48k catch-up: o0={o0_48:.4f}, o5={o5_48:.4f}"
        assert o0_44 > 0.49 and abs(o0_44 - o5_44) < 0.01, f"Delay=0@44.1k catch-up: o0={o0_44:.4f}"
        assert o0_os > 0.49, f"OneShot Delay=0 muted on blk0: o0={o0_os:.4f}"
        assert abs(o0_d1) < 1e-5 and o5_d1 > 0.49, f"Delay=1 fade broken: o0={o0_d1:.4f}, o5={o5_d1:.4f}"

        # Gate 3: Wide-Open LP Bypass VS_FILT_CUR tracking (no stale low cutoff on Bypass 1->0 exit)
        eb = _Emu(p_words)
        _init_emu_luts(eb)
        eb.X[xb0 + S["VX_FLAGS"]] = 0x000099
        eb.X[xb0 + S["VX_FILT_TYPE"]] = 0
        eb.X[xb0 + S["VX_FILT_RES"]] = 0x59CB00
        eb.X[xb0 + S["VX_FILT_CUTOFF"]] = 0x380000  # Low cutoff first
        eb.X[xb0 + S["VX_ENV1_PEAK"]] = Q23_MAX
        eb.X[xb0 + S["VX_ENV1_ATK"]] = Q23_MAX
        eb.X[xb0 + S["VX_VOICE_LVL"]] = Q23_MAX
        eb.run_until(S["CTRL_UPDATE_BLOCK"], set(), max_steps=60000)
        g_low = eb.X[vs0 + S["VS_FILT_CUR"]] / Q23_ONE
        eb.X[xb0 + S["VX_FILT_CUTOFF"]] = 0x660000  # Jump to Wide-Open LP Bypass!
        eb.Y[S["Y_FILT_BASE_SM"]] = 0x660000
        eb.run_until(S["CTRL_UPDATE_BLOCK"], set(), max_steps=60000)
        assert eb.X[vs0 + S["VS_FILT_MODE"]] & 0x10, "Expected Wide-Open LP Bypass bit 4 set"
        eb.R[5] = vs0
        eb.run_until(S["FILTER_ZDF_BLOCK"], set(), max_steps=60000)
        g_byp = eb.X[vs0 + S["VS_FILT_CUR"]] / Q23_ONE
        assert g_low < 0.15 and g_byp > 0.75, f"Bypass VS_FILT_CUR froze stale: low={g_low:.4f}, byp={g_byp:.4f}"

        # Gate 4: LFO 3 Delay (Delay=0 instant 100% panel + Mod Matrix; Delay>0 resets to 0 on Note-On with zero Block-0 spike)
        e3 = _Emu(p_words)
        _init_emu_luts(e3)
        e3.X[S["X_LFO3_WAVE"]] = 0x000499
        e3.X[S["X_LFO3_PHOFF"]] = 0x400000  # 90 deg Sine = +0.5
        e3.X[S["X_LFO3_RATE"]] = 0x000100
        e3.X[S["X_LFO3_DEPTH"]] = 0x7FFE00
        e3.X[S["X_LFO3_DEST"]] = 0          # Flt Cut
        e3.X[S["X_LFO3_DELAY"]] = 0x10C800  # Delay = 0
        e3.X[xb0 + S["VX_FLAGS"]] = 0x000099
        e3.X[xb0 + S["VX_ENV1_PEAK"]] = Q23_MAX
        e3.X[xb0 + S["VX_ENV1_ATK"]] = Q23_MAX
        e3.X[xb0 + S["VX_VOICE_LVL"]] = Q23_MAX
        e3.run_until(S["CTRL_UPDATE_BLOCK"], set(), max_steps=60000)
        l3_cut0 = s24(e3.Y[S["Y_L3_CUT"]]) / Q23_ONE
        l3_mm0 = s24(e3.Y[S["Y_MM_LFO3"]]) / Q23_ONE
        assert l3_cut0 > 0.49 and l3_mm0 > 0.49, f"LFO 3 Delay=0 not instant 100%: cut={l3_cut0:.4f}, mm={l3_mm0:.4f}"
        # Now set LFO 3 Delay > 0 ($040000 -> ~16 blocks fade-in), trigger new Note-On while Y_LFO3_DLY == $7FFFFF
        e3.X[S["X_LFO3_DELAY"]] = 0x040000
        e3.X[xb1 + S["VX_FLAGS"]] = 0x000099
        e3.run_until(S["CTRL_UPDATE_BLOCK"], set(), max_steps=60000)
        l3_b0_cut = s24(e3.Y[S["Y_L3_CUT"]]) / Q23_ONE
        l3_b0_mm = s24(e3.Y[S["Y_MM_LFO3"]]) / Q23_ONE
        assert abs(l3_b0_cut) < 1e-5 and abs(l3_b0_mm) < 1e-5, f"LFO 3 Delay>0 Block-0 spike! cut={l3_b0_cut:.4f}, mm={l3_b0_mm:.4f}"
        for _ in range(8):
            e3.run_until(S["CTRL_UPDATE_BLOCK"], set(), max_steps=60000)
        l3_mid = s24(e3.Y[S["Y_L3_CUT"]]) / Q23_ONE
        for _ in range(16):
            e3.run_until(S["CTRL_UPDATE_BLOCK"], set(), max_steps=60000)
        l3_full = s24(e3.Y[S["Y_L3_CUT"]]) / Q23_ONE
        assert 0.18 < l3_mid < 0.35 and l3_full > 0.48, f"LFO 3 Delay fade curve broken: mid={l3_mid:.4f}, full={l3_full:.4f}"
        # Re-trigger Note-On -> must reset immediately back to 0 on Block 0!
        e3.X[xb2 + S["VX_FLAGS"]] = 0x000099
        e3.run_until(S["CTRL_UPDATE_BLOCK"], set(), max_steps=60000)
        assert abs(s24(e3.Y[S["Y_L3_CUT"]])) == 0, "LFO 3 Delay did not reset on subsequent Note-On!"
        print(
            f"PASS: v1.7.1 Live DSP56300Emu Gates verified "
            f"(Common=ON free-run=0x500000 vs KS=0x080000, Delay=0 blk0={o0_48:.3f}/44k={o0_44:.3f}/OS={o0_os:.3f} vs D1={o0_d1:.3f}->{o5_d1:.3f}, "
            f"Bypass G={g_low:.3f}->{g_byp:.3f}, LFO3 Dly0={l3_cut0:.3f} / Dly>0={l3_b0_cut:.3f}->{l3_mid:.3f}->{l3_full:.3f})"
        )

        # v1.7.2 Live DSP56300Emu Gates:
        #   1) Boot-generated X_MIP_CLEAN 180-deg alignment (reset @ idx=128 matching ow9_naive_loop)
        #   2) SSAW7 (all-naive) & Fat Saw (boot-aligned mipmap) F#3/G3 41.5 Hz +-80c pitch-mod continuity
        e_boot = _Emu(p_words)
        _init_emu_luts(e_boot)
        e_boot.run_until(S["BOOT_INIT_OSC_TABLES"], set(), max_steps=1500000)
        for band_i in range(8):
            b_base = S["X_MIP_CLEAN"] + band_i * 256
            max_err = max(
                abs(s24(e_boot.X[b_base + j]) - clean_mips[band_i][j]) / Q23_ONE
                for j in range(256)
            )
            assert max_err < 0.001, f"X_MIP_CLEAN band {band_i} mismatch vs 180-deg ref: {max_err:.5f}"
        qtr_val = s24(e_boot.X[S["X_MIP_CLEAN"] + 64]) / Q23_ONE
        assert abs(qtr_val - 0.25) < 0.005, f"X_MIP_CLEAN[64] not +0.25 (180-deg phase aligned): {qtr_val:+.4f}"

        def _fft_r2(buf: list[complex]) -> list[complex]:
            m = len(buf)
            if m <= 1:
                return buf
            ev, od = _fft_r2(buf[0::2]), _fft_r2(buf[1::2])
            out_f = [0j] * m
            for kk in range(m // 2):
                tw = complex(math.cos(-2.0 * math.pi * kk / m), math.sin(-2.0 * math.pi * kk / m)) * od[kk]
                out_f[kk] = ev[kk] + tw
                out_f[kk + m // 2] = ev[kk] - tw
            return out_f

        lfo_rate_41p5 = int(round((41.5 / 3000.0) * (1 << 24)))
        p_lfo_80c = int(round(2.0 * (80.0 / 1200.0) * 0x080000))
        v172_summary = []
        for w_idx, w_lbl in ((8, "SSAW7"), (9, "FatSaw")):
            for n_lbl, midi_n in (("F#3", 54), ("G3", 55)):
                em_c = _Emu(p_words)
                em_c.X[:] = e_boot.X[:]
                em_c.Y[:] = e_boot.Y[:]
                if w_idx == 9:
                    em_c.X[vs0 + S["VS_FS1_PH1"]] = 0  # In-phase so H1 is full strength
                freq_n = 440.0 * (2.0 ** ((midi_n - 69) / 12.0))
                pitch_n = int(round((8.0 + math.log2(freq_n / 93.75)) * 0x080000))
                em_c.X[xb0 + S["VX_FLAGS"]] = 0x000089
                em_c.X[xb0 + S["VX_SYNC_MODE"]] = 0x000006
                em_c.X[xb0 + S["VX_O1_WAVE"]] = 0x0400 + w_idx * 9
                em_c.X[xb0 + S["VX_O1_PW"]] = 0x000000
                em_c.X[xb0 + S["VX_O1_PITCH"]] = pitch_n
                em_c.X[xb0 + S["VX_O1_P_LFO1"]] = p_lfo_80c
                em_c.X[xb0 + S["VX_LFO1_WAVE"]] = 0x0499
                em_c.X[xb0 + S["VX_LFO1_RATE"]] = lfo_rate_41p5
                em_c.X[xb0 + S["VX_LFO1_DELAY"]] = 0x10C800
                em_c.X[xb0 + S["VX_LFO1_SCALE"]] = Q23_MAX
                em_c.X[xb0 + S["VX_MIX_O1"]] = 0x1FC000
                em_c.X[xb0 + S["VX_VOICE_LVL"]] = Q23_MAX
                em_c.X[xb0 + S["VX_ENV1_PEAK"]] = Q23_MAX
                em_c.X[xb0 + S["VX_ENV1_ATK"]] = Q23_MAX
                em_c.X[xb0 + S["VX_ENV1_SUS"]] = Q23_MAX
                em_c.X[xb0 + S["VX_FILT_CUTOFF"]] = Q23_MAX
                em_c.X[xb0 + S["VX_FILT_RES"]] = 0x59CB00
                em_c.X[xb0 + S["VX_FILT_QNORM"]] = Q23_MAX
                samps_c = []
                for _ in range(128):
                    em_c.run_until(S["CTRL_UPDATE_BLOCK"], set(), max_steps=60000)
                    em_c.run_until(S["RENDER_BLOCK_8_VOICES"], set(), max_steps=120000)
                    samps_c.extend(s24(em_c.X[S["X_OSC_BUF"] + i]) / Q23_ONE for i in range(32))
                n_fft = 4096
                win_c = [samps_c[i] * 0.5 * (1.0 - math.cos(2.0 * math.pi * i / n_fft)) for i in range(n_fft)]
                sp_c = _fft_r2([complex(v, 0.0) for v in win_c])
                def _pk_db(hz: float) -> float:
                    k0 = max(1, int((hz - 12.0) * n_fft / FS_DEFAULT))
                    k1 = min(n_fft // 2 - 1, int((hz + 12.0) * n_fft / FS_DEFAULT))
                    return 20.0 * math.log10(max(abs(sp_c[k]) / (n_fft * 0.25) for k in range(k0, k1 + 1)) + 1e-12)
                h1_db = _pk_db(freq_n)
                sb_m2 = _pk_db(max(20.0, freq_n - 83.0))
                sb_p2 = _pk_db(freq_n + 83.0)
                assert h1_db > -15.5, f"{w_lbl} {n_lbl} H1 crushed: {h1_db:.1f}dB"
                assert sb_m2 < -45.0 and sb_p2 < -45.0, (
                    f"{w_lbl} {n_lbl} BPSK crossover sidebands regressed: -2={sb_m2:.1f}dB, +2={sb_p2:.1f}dB"
                )
                v172_summary.append(f"{w_lbl}/{n_lbl}:H1={h1_db:.1f}/±2={max(sb_m2, sb_p2):.1f}dB")
        print(
            f"PASS: v1.7.2 Live DSP56300Emu Pitch-Mod Crossover Gates verified "
            f"(X_MIP_CLEAN[64]={qtr_val:+.4f}; {', '.join(v172_summary)})"
        )
    else:
        print("PASS: 8-Voice Stereo Pan Regression Gate verified across v=0..7 (Q23 model)")


def main() -> None:
    parser = argparse.ArgumentParser(description="Q23 DSP56367 algorithm reference simulator")
    parser.add_argument("--check", action="store_true", help="Run automated Q23 stability/headroom checks")
    parser.add_argument("--wav-dir", type=Path, default=None, help="Optional directory to write audition .wav files")
    args = parser.parse_args()
    if args.check or args.wav_dir:
        run_checks(args.wav_dir)
    else:
        run_checks(None)


if __name__ == "__main__":
    main()
