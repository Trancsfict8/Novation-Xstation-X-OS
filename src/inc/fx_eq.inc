; =============================================================================
; Stage 4: Stock-Layout 3-Band Stereo TPT EQ (src/inc/fx_eq.inc)
; =============================================================================
; Placed in unused IVT pocket (P:$0040..$00FF, 192 words available).
; Wired to stock Part 1 Synth FX EQ parameters (verified H8S 0x13D46..0x13D82):
;   - X_EQ_BASS   (X:$04F2): Low Shelf @ 200 Hz  (1-pole TPT, G_lo=$01A76A)
;   - X_EQ_TREBLE (X:$04F3): High Shelf @ 5.6 kHz (1-pole TPT, G_hi=$238160)
;   - X_EQ_MID    (X:$04F4): Mid Bell @ 2.0 kHz  (Q=1.0 Cytomic TPT SVF)
;
; True Bypass: when (X_EQ_BASS | X_EQ_TREBLE | X_EQ_MID) == 0, clears EQ filter
; states (Y_FX_EQ_L/R) and skips completely (0 audio-rate cycles). Half-gains are
; computed at block rate (fs/16) into zero-page Y_TMP0..Y_TMP2. All state &
; constants live in 0-wait internal RAM.
; =============================================================================

fx_eq_block:
        ; --- True Bypass check: clear L/R EQ states & skip when all 3 bands are 0 dB ---
        move    x:>X_EQ_BASS,a
        move    x:>X_EQ_TREBLE,x0
        or      x0,a      x:>X_EQ_MID,x0
        or      x0,a
        jne     <fxeq_active
        move    x:<X_P_EQL,r4           ; a == 0: clear Y_FX_EQ_L/R (8w) against stale pops!
        rep     #$08
        move    a,y:(r4)+
        rts

fxeq_active:
        ; Compute 3 half-gains directly into zero-page Y_TMP0..Y_TMP2 (compact DO #$03)
        move    #>X_EQ_BASS,r0
        move    #<Y_TMP0,r2
        do      #$03,fxeq_rc_end
        move    x:(r0)+,a
        jsr     <fxeq_scale_k
        move    a,y:(r2)+
fxeq_rc_end:

        ; Process Left channel (Y_MIX_BUF_L, state Y_FX_EQ_L[4])
        move    x:<X_P_MIXL,r4
        move    x:<X_P_EQL,r5
        jsr     <fx_eq_ch

        ; Process Right channel (r4 == Y_MIX_BUF_R, r6 == Y_FX_EQ_R after Left fx_eq_ch!)
        move    r6,r5
        jmp     <fx_eq_ch               ; Tail-call Right channel!

; -----------------------------------------------------------------------------
; Helper: scale signed H8S EQ gain a ([-0.50 .. +0.984]) -> half-gain k/2
;   Boost (>= 0): k/2 = a         -> 2*(k/2) in [0, +1.97]  (+9.5 dB max)
;   Cut   (<  0): k/2 = 0.75 * a  -> 2*(k/2) in [-0.75, 0]  (-12.0 dB max)
; -----------------------------------------------------------------------------
fxeq_scale_k:
        tst     a
        jge     <fxeq_sk_done
        move    a,x0
        move    #<$60,y0                ; 0.75 (1w!)
        mpy     x0,y0,a
fxeq_sk_done:
        rts

; 3-Band TPT EQ constants copied to X_EQ_CONSTS ($2200..$2204) at boot
p_eq_consts:
        dc      $01a76a                 ; G_lo (200 Hz 1-pole TPT)
        dc      $238160                 ; G_hi (5.6 kHz 1-pole TPT)
        dc      $6f6716                 ; a1   (2.0 kHz Q=1.0 SVF)
        dc      $0eaa9c                 ; a2
        dc      $01ee4e                 ; a3

; -----------------------------------------------------------------------------
; Shared mono 16-sample in-place 3-band TPT EQ kernel
;   In: r4 = Y_MIX_BUF_L/R, r5 = Y_FX_EQ_L/R (4 words: s_lo, s_hi, ic1, ic2)
;       Y_TMP0=k_lo/2, Y_TMP1=k_hi/2, Y_TMP2=k_mid/2
; -----------------------------------------------------------------------------
fx_eq_ch:
        move    r5,r6                   ; Save state base for writeback
        move    #<Y_TMP6,r2
        move    x:<X_P_EQC,r0           ; 0-wait X-RAM coeffs [G_lo,G_hi,a1,a2,a3]
        move    #<$05,n0                ; 1-cycle rewind stride
        do      #$04,fxeq_ld_st
        move    y:(r5)+,x0
        move    x0,y:(r2)+
fxeq_ld_st:

        do      #$20,fxeq_loop_end
        move    y:(r4),a                ; a = x
        move    a,y:<Y_TMP3             ; save x

        ; 1. Low Shelf @ 200 Hz (1-pole TPT, G_lo from X_EQ_CONSTS[0])
        move    y:<Y_TMP6,x1            ; s_lo
        sub     x1,a      x:(r0)+,y0    ; x - s_lo | parallel load G_lo!
        move    a,x0
        mpy     x0,y0,a                 ; v = (x - s_lo) * G_lo
        add     x1,a      a,x0          ; lp = v + s_lo | save v
        add     x0,a      a,y:<Y_TMP4   ; s_lo_new = lp + v | save lp
        move    a,y:<Y_TMP6

        ; 2. High Shelf @ 5.6 kHz (1-pole TPT, G_hi from X_EQ_CONSTS[1])
        move    y:<Y_TMP3,a             ; x
        move    y:<Y_TMP7,x1            ; s_hi
        sub     x1,a      x:(r0)+,y0    ; x - s_hi | parallel load G_hi!
        move    a,x0
        mpy     x0,y0,a                 ; v = (x - s_hi) * G_hi
        add     x1,a      a,x0          ; lp_h = v + s_hi | save v
        add     x0,a      a,y1          ; s_hi_new = lp_h + v | save lp_h
        move    a,y:<Y_TMP7
        move    y:<Y_TMP3,a             ; x
        sub     y1,a      x:(r0)+,y0    ; hp = x - lp_h | parallel load a1!
        move    a,y:<Y_TMP5             ; save hp

        ; 3. Mid Bell @ 2.0 kHz, Q=1.0 (Cytomic TPT SVF, a1/a2/a3 from X_EQ_CONSTS)
        move    y:<Y_TMP3,a             ; x
        move    y:<Y_TMP9,x1            ; ic2
        sub     x1,a      x:(r0)+,y1    ; v3 = x - ic2 | parallel load a2!
        move    a,x0                    ; x0 = v3
        move    y:<Y_TMP8,x1            ; x1 = ic1
        mpy     x1,y0,a                 ; a1 * ic1
        mac     x0,y1,a                 ; v1 = a1*ic1 + a2*v3 (unity BP)
        asl     a         a,y0          ; 2 * v1 | y0 = v1
        sub     x1,a                    ; ic1_new = 2*v1 - ic1
        move    a,y:<Y_TMP8

        move    y:<Y_TMP9,b             ; ic2
        mac     x1,y1,b   x:(r0)+,y1    ; ic2 + a2*ic1 | parallel load a3!
        mac     x0,y1,b                 ; v2 = ic2 + a2*ic1 + a3*v3
        asl     b         y:<Y_TMP9,x1  ; 2 * v2 | old ic2
        sub     x1,b                    ; ic2_new = 2*v2 - ic2
        move    b,y:<Y_TMP9
        move    (r0)-n0                 ; Rewind r0 -> X_EQ_CONSTS (1 cyc!)

        ; 4. Combine in 56-bit accumulator: y = x + 2*(k_lo/2*lp + k_hi/2*hp + k_mid/2*v1)
        move    y:<Y_TMP2,x1            ; k_mid/2 (y0 still = v1!)
        mpy     x1,y0,a   y:<Y_TMP4,x0  ; k_mid/2*v1 | lp
        move    y:<Y_TMP0,y0            ; k_lo/2
        mac     x0,y0,a   y:<Y_TMP5,x0  ; + k_lo/2*lp | hp
        move    y:<Y_TMP1,y0            ; k_hi/2
        mac     x0,y0,a
        asl     a         y:<Y_TMP3,x0  ; * 2 (56-bit headroom!) | x
        add     x0,a                    ; x + EQ delta
        move    a,y:(r4)+               ; Store saturated 24-bit result
fxeq_loop_end:

        ; Save updated filter states back to Y_FX_EQ_L/R
        move    #<Y_TMP6,r2
        do      #$04,fxeq_st_st
        move    y:(r2)+,x0
        move    x0,y:(r6)+
fxeq_st_st:
        rts

; -----------------------------------------------------------------------------
; +12 dB (x4) Pre-FX Synth Bus Make-Up Gain on Y_MIX_BUF_L/R (IVT pocket)
; Brings nominal single-voice level from -30 dBFS -> -18 dBFS (chords -6..-3 dBFS)
; -----------------------------------------------------------------------------
synth_bus_boost:
        move    x:<X_P_MIXL,r4
        do      #$40,sbb_end
        move    y:(r4),a
        asl     #$02,a,a                ; +12 dB (4x) w/ hardware saturation
        move    a,y:(r4)+
sbb_end:
        rts

; -----------------------------------------------------------------------------
; Exact Single-Lookup Q23 Division & Shared 1/x Reciprocal LUT Helper (IVT2)
; Uses H8S boot-uploaded Y_INV_LUT (Y:$0800: 0.25 / norm_den for norm in [0.5,1))
; vc_div_q23: b = num (>=0, <=a), a = den (>0) -> a = b / a (Q23)
; vc_inv_lut: a = val (>0) -> x1 = clb(a) <= 0, x0 = 0.25 / norm(a)
; -----------------------------------------------------------------------------
vc_div_q23:
        move    b,y:<Y_TMP9             ; Save numerator
        jsr     <vc_inv_lut
        move    y:<Y_TMP9,b
        normf   x1,b                    ; Scale num by same shift
        move    b,y0
        mpy     y0,x0,a                 ; a = 0.25 * (b / a)
        asl     #$02,a,a                ; a = b / a (hardware-saturated Q23!)
        rts

vc_inv_lut:
        clb     a,b                     ; b1 = shift <= 0 to normalize val
        move    b1,x1
        normf   x1,a                    ; a in [0.5, 1.0)
        asr     #$0d,a,a
        and     #>$0001ff,a
        move    x:<X_P_INVLUT,r2
        move    a1,n2
        nop
        nop
        move    y:(r2+n2),x0            ; x0 = 0.25 / norm(val)
        rts

; Compact Mixer Clamp + Flag Bitmask Helper (IVT Pocket 2: a=level, x0=mask -> b|=x0 if a>0)
vc_mix_chk:
        tst     a
        clr     a ifmi
        tst     a
        jeq     <vmc_ret
        or      x0,b
vmc_ret:
        rts

; -----------------------------------------------------------------------------
; Shared 16-Octave Log Pitch/Cutoff -> 24-Bit Frequency via H8S Y_EXP_LUT (IVT2)
; Input:  a = log pitch/cutoff ($080000/oct, >= 0)
; Output: a = base 2^x freq, y1 = 10-bit fractional sub-index (for osc interp)
; -----------------------------------------------------------------------------
vc_exp_lut:
        move    a,x1
        mpy     x1,#$0a,b
        mpy     x1,#$13,a
        lsl     b         b1,x0
        asr     b
        clr     b         b0,y1
        move    x0,b1
        and     #>$0001ff,b
        move    #>Y_EXP_LUT,r2
        move    b1,n2
        add     #$09,a
        clr     b
        move    y:(r2+n2),b0
        asl     a1,b,a
        rts

; Shared tail-call oscillator dispatcher in IVT2 (r6 = osc struct, r3 = dest buf)
va_run_osc:
        move    x:<X_P_OSCBUF,r3
va_run_osc_r3:
        move    x:<X_P_PHBUF,r0
        move    x:(r6+OSC_WAVE),r1
        move    x:(r6+OSC_PW),y1
        nop
        jmp     (r1)

; Shared preamble for Waves 5..7 colored noise in IVT2 (~5.5 oct sweep via b in [-0.45,+0.45])
ow_noise_pre:
        move    r3,y:<Y_TMP7
        jsr     <osc_w4_wht
        move    y:<Y_TMP7,r3
        move    y1,b
        asr     b
        rts

; Compact 1-pass triangle fold helper in IVT2 (preserves x1=+0.5, y1=-0.5, r0, r2, r3)
owf_fold_1:
        cmp     x1,a
        jle     <owf_chk_lo
        neg     a
        add     x1,a
        add     x1,a
        rts
owf_chk_lo:
        cmp     y1,a
        jge     <owf_f_ret
        neg     a
        sub     x1,a
        sub     x1,a
owf_f_ret:
        rts

; Shared 3-Cycle/Sample Dual-Move Block Mixer (IVT2): Y_VOICE_MIX[i] += X:(r0)[i] * y0
va_mix_osc_block:
        move    x:<X_P_VMIX,r4          ; Bank r4..7 (opposite r0 for dual X:Y!)
        do      #$20,vmo_end
        move    x:(r0)+,x0      y:(r4),a
        mac     x0,y0,a
        move    a,y:(r4)+
vmo_end:
        rts

; Shared Ghost Release block-copy helpers in freed IVT2 pocket (10w total; 2w free!)
; Inputs: r1 = src ptr, r2 = dst ptr, a1 = word count (clobbers x0; advances r1, r2)
vgh_copy_x:
        do      a1,vcx_end
        move    x:(r1)+,x0
        move    x0,x:(r2)+
vcx_end:
        rts

vgh_copy_y:
        do      a1,vcy_end
        move    y:(r1)+,x0
        move    x0,y:(r2)+
vcy_end:
        rts
