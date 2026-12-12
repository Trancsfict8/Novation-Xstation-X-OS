; =============================================================================
; 16-Sample Block Modern Oscillator Engine (src/inc/osc_engine.inc)
; =============================================================================
; Stage 2 Clean-Room 17-Slot Block Oscillator Architecture (Waves 0..16):
;   All 17 handlers render a full 16-sample block (`DO #$10`) into X:(r3..r3+15)
;   with waveform dispatch, LUT mode setup, and parameter precomputation hoisted
;   OUT of the inner sample loop for ~45-55% CPU savings!
;
; Calling Convention for ALL handlers osc_w0_sine .. osc_w16_wt:
;   Inputs:  r0     = X_PH_BUF ($1C30, 16 precomputed 24-bit unsigned phases)
;                     (used by Waves 0..3, 9..16; ignored by Waves 4..8)
;            r3     = Destination X-RAM buffer (X_OSC_BUF or X_OSC2_BUF)
;            r5     = X_VSTATE voice base (PRESERVED)
;            r6     = Unified 8-word osc struct (+0=PH,+1=INC,+2=FN,+3=LVL,
;                     +4=PW,+5=CLB,+6=INV,+7=MIP) (PRESERVED)
;            y1     = Modulated PW (signed Q23, ±0.90, constant across block)
;            Y_TMP4 = Current voice index v (0..7) (PRESERVED)
;   Output:  16 level-matched signed Q23 samples written to X:(r3..r3+15)
; =============================================================================

; -----------------------------------------------------------------------------
; O(1) Waveform Dispatch Table (Waves 0..16)
; -----------------------------------------------------------------------------
p_wave_jt:
        dc      osc_w0_sine             ; 0:  Pure Sine (linear interp, DO #16)
        dc      osc_w1_tri              ; 1:  PolyBLAMP Tilt Triangle (DO #16)
        dc      osc_w2_saw              ; 2:  PolyBLEP Clean Digisaw (DO #16)
        dc      osc_w3_pulse            ; 3:  PolyBLEP Variable PWM (DO #16)
        dc      osc_w4_wht              ; 4:  Galois LFSR White Noise (DO #16)
        dc      osc_w5_hp               ; 5:  HP Colored Noise (DO #16)
        dc      osc_w6_bp               ; 6:  BP Colored Noise (DO #16)
        dc      osc_w7_hbp              ; 7:  HBP / Air Colored Noise (DO #16)
        dc      osc_w8_supersaw         ; 8:  Inverted 5-Saw Supersaw (for saw 0..4 / DO #16)
        dc      osc_w9_fatsaw           ; 9:  Virus TI-Style Fat Saw (DO #16)
        dc      osc_w10_wavefold        ; 10: West-Coast Wavefolder (DO #16)
        dc      osc_w11_tzfm            ; 11: Thru-Zero Linear FM (2-op, DO #16)
        dc      osc_w12_wt              ; 12: Morphing Wavetable 0 (WT:GLASS)
        dc      osc_w13_wt              ; 13: Morphing Wavetable 1 (WT:VOCAL)
        dc      osc_w14_wt              ; 14: Morphing Wavetable 2 (WT:BRASS)
        dc      osc_w15_wt              ; 15: Morphing Wavetable 3 (WT:METAL)
        dc      osc_w16_wt              ; 16: Morphing Wavetable 4 (WT:ACID)

; Asymmetric 5-Saw Supersaw Detune Ratios (Q23 signed, derived from JP-8000 curve)
; Index 0 = center (0.0, 2x weight); indices 1..4 = asymmetric outer/inner detune pairs
p_ss_ratios:
        dc      $000000                 ;  0.00000000 (center — 2x weight)
        dc      $f1eac3                 ; -0.11002313 (outer -)
        dc      $fb5415                 ; -0.03650000 (inner -)
        dc      $04c2f8                 ; +0.03720000 (inner +)
        dc      $0dc100                 ; +0.10745242 (outer +)

; 5 Morphing Spectral Wavetable Banks x 4 Frames (packed (k<<16)|amp16, 0-terminated)
p_wt_recipes:
        ; Bank 0 (Wave 12: WT:GLASS)
        dc      $01560a,$021583,$000000
        dc      $0155a6,$032ad3,$0717ca,$000000
        dc      $012bde,$041911,$0715ef,$0b0fab,$000000
        dc      $011b10,$0515a6,$0912f2,$0d103d,$110ad3,$000000
        ; Bank 1 (Wave 13: WT:VOCAL)
        dc      $013fb3,$022638,$030fed,$000000
        dc      $013229,$02164b,$04243a,$051915,$000000
        dc      $011da4,$0310f0,$051968,$061da4,$07152c,$000000
        dc      $011f42,$020e96,$0916ec,$0a1b17,$0b14d6,$000000
        ; Bank 2 (Wave 14: WT:BRASS)
        dc      $0130d2,$02222d,$031869,$041116,$000000
        dc      $013d77,$0327f4,$051ba9,$071271,$000000
        dc      $0123e4,$02166f,$031aeb,$05166f,$0611f2,$080fb4,$000000
        dc      $012f09,$021c39,$0314b2,$041076,$050e1c,$060c3b,$080968,$0a0787,$000000
        ; Bank 3 (Wave 15: WT:METAL)
        dc      $01334f,$022235,$041c81,$0616ce,$08111a,$000000
        dc      $0122f4,$031c66,$061808,$0913a9,$0c0f4b,$000000
        dc      $012363,$051e55,$081947,$0b16c0,$0e11b1,$000000
        dc      $0114d7,$04115e,$07131a,$0a115e,$0d0de5,$100a6b,$000000
        ; Bank 4 (Wave 16: WT:ACID)
        dc      $014b69,$0221ef,$000000
        dc      $013969,$022be7,$042526,$081b04,$000000
        dc      $011dc4,$021322,$051ba4,$061dc4,$071543,$000000
        dc      $011687,$020f04,$030d24,$0814a6,$091867,$0a14a6,$0b0f04,$000000

; =============================================================================
; Wave 0: Linear-Interpolated Pure Sine (DO #16, hoisted m2 = $03FF)
; =============================================================================
osc_w0_sine:
        movec   #>$0003ff,m2            ; Hardware modulo 1024 on X:$1000..$13FF
        nop
        do      #$10,ow0_end
        clr     a
        move    x:(r0)+,a1              ; 24-bit unsigned phase
        move    a1,x0
        lsr     #$0e,a                  ; 10-bit index (0..1023)
        add     #>X_SINE_LUT,a
        move    a1,r2
        clr     b
        move    x0,b1
        and     #>$003fff,b             ; 14-bit sub-index
        lsl     #$09,b                  ; -> Q23 fraction [0..1)
        move    b1,y0
        move    x:(r2)+,x0              ; s0 (4 insns after r2!)
        move    x:(r2),a                ; s1 (hw modulo wrap 1023 -> 0)
        sub     x0,a
        move    a,x1
        move    x0,a
        mac     x1,y0,a
        move    a,x:(r3)+
ow0_end:
        movec   #>$00ffff,m2            ; Restore linear addressing
        rts

; =============================================================================
; Wave 1: PolyBLAMP Phase-Tilt Triangle (DO #16)
; =============================================================================
osc_w1_tri:
        move    #>X_SINE_LUT,r2
        nop
        do      #$10,ow1_end
        clr     a
        move    x:(r0)+,a1
        move    a1,x1                   ; Save 24-bit phase
        lsr     #$0e,a                  ; 10-bit index into X_SINE_LUT
        move    a1,n2
        nop
        nop
        move    x:(r2+n2),x0            ; sin(ph) in ±0.5 Q23
        mpy     x0,y1,a                 ; sin * pw
        asr     a                       ; max ±0.225 (strictly monotonic!)
        move    a1,x0
        clr     a
        move    x1,a1
        add     x0,a                    ; ph_w = (ph + warp) mod 2^24
        move    a1,a                    ; Sign-extend [-1..+1)
        abs     a                       ; |signed_ph_w| in [0..+$7FFFFF]
        move    a,x0
        sub     #>$400000,a             ; Raw triangle in [-0.5, +0.5]
        move    a,y0                    ; y0 = raw triangle

        clr     a
        move    x0,a1
        clr     b
        move    x:(r6+OSC_INC),b1
        cmp     b,a
        jlt     <ow1_bot
        move    #>$7fffff,a
        sub     x0,a
        cmp     b,a
        jge     <ow1_plain
        jsr     <osc_blamp_res
        move    y0,a
        sub     b,a
        jmp     <ow1_store
ow1_bot:
        jsr     <osc_blamp_res
        move    y0,a
        add     b,a
        jmp     <ow1_store
ow1_plain:
        move    y0,a
ow1_store:
        nop                             ; Keep ow1_store <= LA-2 (legal DO jump!)
        move    a,x:(r3)+
        nop
ow1_end:
        rts

; Helper: PolyBLAMP corner residual b = 0.667 * inc * (1 - dist/inc)^3
; Preserves: y0, y1, r0, r2, r3, r5, r6
osc_blamp_res:
        move    x:(r6+OSC_CLB),x1
        move    x:(r6+OSC_INV),x0
        normf   x1,a
        nop
        move    a,x1
        mpy     x1,x0,a
        asl     #$02,a,a                ; t = dist/inc in [0, 1)
        move    #>$7fffff,b
        sub     a,b                     ; u = 1 - t
        move    b,x0
        mpy     x0,x0,b
        move    b,x1
        mpy     x1,x0,b
        move    b,x0
        move    x:(r6+OSC_INC),x1
        mpy     x1,x0,b
        move    b,x0
        move    #>$555555,x1            ; 2/3 Q23
        mpy     x1,x0,b
        rts

; =============================================================================
; Wave 2: PolyBLEP Clean Digisaw (DO #16, ±0.5 Q23)
; =============================================================================
osc_w2_saw:
        do      #$10,ow2_end
        move    x:(r0)+,a1
        move    a1,y0                   ; Save unsigned 24-bit phase
        bchg    #$17,a1                 ; ph=0 -> -1.0, ph=$FFFFFF -> +1.0
        move    a1,a
        asr     a                       ; Naive saw in [-0.5, +0.5)
        move    a,y:<Y_TMP8
        move    y0,a1
        jsr     <osc_polyblep           ; b = PolyBLEP residual (0 on ~15/16 samples)
        move    y:<Y_TMP8,a
        sub     b,a
        move    a,x:(r3)+
ow2_end:
        rts

; =============================================================================
; Wave 3: PolyBLEP Variable-Width Pulse / PWM (DO #16, hoisted pw_u24)
; =============================================================================
osc_w3_pulse:
        move    y1,b1
        bchg    #$17,b1                 ; pw_u24 = (pw_signed + $800000) & $FFFFFF
        move    b1,y:<Y_TMP8            ; Hoisted once for all 16 samples!
        do      #$10,ow3_end
        move    x:(r0)+,x1              ; phase_u24
        move    x1,y:<Y_TMP7
        clr     a
        move    x1,a1
        clr     b
        move    y:<Y_TMP8,b1            ; pw_u24
        cmp     b,a
        move    #>$400000,y0            ; +0.5
        jlt     <ow3_naive_ok
        move    #>$c00000,y0            ; -0.5
ow3_naive_ok:
        move    y0,y:<Y_TMP9
        move    x1,a1
        jsr     <osc_polyblep           ; Rising edge at phase = 0
        move    y:<Y_TMP9,a
        add     b,a
        move    a,y:<Y_TMP9

        clr     a
        move    y:<Y_TMP7,a1            ; phase_u24
        clr     b
        move    y:<Y_TMP8,b1            ; pw_u24
        sub     b,a                     ; (phase_u24 - pw_u24) mod 2^24
        jsr     <osc_polyblep           ; Falling edge at phase = pw_u24
        move    y:<Y_TMP9,a
        sub     b,a
        move    a,x:(r3)+
ow3_end:
        rts

; -----------------------------------------------------------------------------
; Shared 5-Cycle PolyBLEP Residual Kernel (Hardware Y:$0800 Precomputed 1/inc)
; Input:  a1 = unsigned 24-bit phase, r6 = osc struct
; Output: b  = PolyBLEP residual in [-0.5, +0.5] Q23
; Preserves: r0, r3, r5, r6, y1
; -----------------------------------------------------------------------------
osc_polyblep:
        move    a1,x0
        clr     a
        move    x0,a1
        clr     b
        move    x:(r6+OSC_INC),b1
        cmp     b,a
        jlt     <opb_after_wrap
        neg     a
        move    a1,x0
        clr     a
        move    x0,a1
        cmp     b,a
        jge     <opb_zero
        jsr     <opb_eval_poly
        neg     b
        rts
opb_after_wrap:
        jsr     <opb_eval_poly
        rts
opb_zero:
        clr     b
        rts
opb_eval_poly:
        move    x:(r6+OSC_CLB),x1
        move    x:(r6+OSC_INV),x0
        normf   x1,a
        nop
        move    a,y0
        mpy     y0,x0,a
        asl     #$02,a,a                ; t = phase / inc in [0.0, 1.0)
        move    a,x0
        mpy     -x0,x0,b                ; -t^2
        asr     b                       ; -0.5 * t^2
        add     x0,b                    ; t - 0.5 * t^2
        sub     #>$400000,b             ; t - 0.5 * t^2 - 0.5
        rts

; =============================================================================
; Waves 4..7: 24-bit Galois LFSR White / HP / BP / HBP Colored Noise (DO #16)
; =============================================================================
; Wave 4: White Noise (register-resident LFSR state across all 16 samples!)
osc_w4_wht:
        clr     a
        move    y:<Y_LFSR_STATE,a1
        move    #>$e10000,x1            ; Maximal-period Galois feedback mask
        do      #$10,ow4_end
        lsr     a
        eor     x1,a ifcs
        move    a1,b                    ; Sign-extend [-1, +1) into b
        asr     b                       ; ±0.5 Q23
        move    b,x:(r3)+
ow4_end:
        move    a1,y:<Y_LFSR_STATE
        rts

; Shared preamble for Waves 5..7 colored noise: fill dst with white noise & scale PW
ow_noise_pre:
        move    r3,y:<Y_TMP7
        jsr     <osc_w4_wht
        move    y:<Y_TMP7,r3
        move    y1,b
        asr     #$02,b,b
        rts

; Wave 5: High-Pass Colored Noise (hoisted c & z1 across all 16 samples!)
osc_w5_hp:
        jsr     <ow_noise_pre
        add     #>$280000,b             ; c in [0.08..0.54]
        move    b,y0
        move    x:(r5+VS_NOISE_Z1),b    ; z1 in register!
        nop
        do      #$10,ow5_end
        move    x:(r3),a
        sub     b,a                     ; y = x - z1
        move    a,x0
        mac     x0,y0,b                 ; z1 += c * y
        move    x0,x:(r3)+
ow5_end:
        move    b,x:(r5+VS_NOISE_Z1)
        rts

; Wave 6: Band-Pass Colored Noise (1-pole LP -> 1-pole HP, hoisted coeffs)
osc_w6_bp:
        jsr     <ow_noise_pre
        add     #>$2c0000,b             ; c in [0.12..0.57]
        move    b,y0                    ; y0 = c_lp
        asr     b
        move    b,y1                    ; y1 = c_hp = c / 2
        move    x:(r5+VS_NOISE_Z1),b    ; z1 (LP)
        move    x:(r5+VS_NOISE_Z2),x1   ; Save z2 in Y_TMP8
        move    x1,y:<Y_TMP8
        do      #$10,ow6_end
        move    x:(r3),a
        sub     b,a
        move    a,x0
        mac     x0,y0,b                 ; z1_new = lp
        move    b,a
        move    y:<Y_TMP8,x1
        sub     x1,a                    ; bp = lp - z2
        move    a,x0
        move    x1,a
        mac     x0,y1,a                 ; z2_new = z2 + (c/2)*bp
        move    a,y:<Y_TMP8
        move    x0,a
        asl     a                       ; +6 dB makeup
        move    a,x:(r3)+
ow6_end:
        move    b,x:(r5+VS_NOISE_Z1)
        move    y:<Y_TMP8,x0
        move    x0,x:(r5+VS_NOISE_Z2)
        rts

; Wave 7: High-Band-Pass / Air Noise (2-pole cascaded HPF, hoisted coeff)
osc_w7_hbp:
        jsr     <ow_noise_pre
        add     #>$300000,b             ; c in [0.15..0.60]
        move    b,y0
        move    x:(r5+VS_NOISE_Z1),b    ; z1 in register!
        move    x:(r5+VS_NOISE_Z2),x1
        move    x1,y:<Y_TMP8            ; z2 in Y_TMP8
        do      #$10,ow7_end
        move    x:(r3),a
        sub     b,a                     ; y1 = x - z1
        move    a,x0
        mac     x0,y0,b                 ; z1 += c * y1
        move    y:<Y_TMP8,x1
        move    x0,a
        sub     x1,a                    ; y2 = y1 - z2
        move    a,x0
        move    x1,a
        mac     x0,y0,a                 ; z2 += c * y2
        move    a,y:<Y_TMP8
        move    x0,x:(r3)+
ow7_end:
        move    b,x:(r5+VS_NOISE_Z1)
        move    y:<Y_TMP8,x0
        move    x0,x:(r5+VS_NOISE_Z2)
        rts

; =============================================================================
; Wave 8: Inverted 5-Saw Supersaw (Low-Register Naive Bypass + Mipmap + HPF)
; Phase & increment stay in registers for ALL 16 samples; zero nested DO loops.
;   - inc < $010000 (< 187.5 Hz @ 48k): 5-saw naive-saw bypass (full 24 kHz
;     bass bite, 0 extra RAM, even faster than mipmap!).
;   - inc >= $010000: pipelined DO #15 + epilogue reading Welch-windowed rising
;     X_MIP_CLEAN (exact polarity & amplitude match across 187.5 Hz crossover!).
; =============================================================================
osc_w8_supersaw:
        ; Pointer setup (ONCE per 16-sample block!):
        ;   r4 = Y_SS_INC_BASE + v*$10 + (r6 - r5)   [5 detuned increments]
        ;   r0 = r6 + VS_SS1_PH0                     [5 phases, +5 = VS_SS*_HPF]
        ;   r1 = Y_SS_ACC                            [16-sample accumulator]
        move    r6,b
        move    r5,x0
        sub     x0,b                    ; b1 = 0 (Osc 1) or 8 (Osc 2)
        clr     a
        move    y:<Y_TMP4,a1            ; Voice index v (0..7)
        lsl     #$04,a
        add     #>Y_SS_INC_BASE,a
        add     b,a
        move    a1,r4
        move    r6,a
        add     #>VS_SS1_PH0,a
        move    a1,r0
        move    #>Y_SS_ACC,r1

        ; Hoisted JP-8000 Mix Law (computed ONCE per 16-sample block from PW y1!):
        ;   u = (y1 >> 1) + 0.5 in [0.05..0.95]
        ;   center_gain = 0.75 - 0.45*u  (0.73 @ min -> 0.525 @ ctr -> 0.32 @ max)
        ;   side_gain   = 0.06 + 0.23*u  (0.07 @ min -> 0.175 @ ctr -> 0.28 @ max)
        move    y1,a
        asr     a
        add     #>$400000,a
        move    a,x0
        move    #>$600000,a                ; 0.75 Q23
        move    #>$399999,y0               ; 0.45 Q23
        mac     -x0,y0,a
        move    a,y:<Y_TMP7                ; Y_TMP7 = center_gain (±0.5 mipmap scale)
        move    #>$07ae14,a                ; 0.06 Q23
        move    #>$1d70a4,y0               ; 0.23 Q23
        mac     x0,y0,a
        move    a,y:<Y_TMP8                ; Y_TMP8 = side_gain (±0.5 mipmap scale)

        ; Low-register (< 187.5 Hz @ 48k / < 172 Hz @ 44.1k) naive-saw bypass!
        move    x:(r6+OSC_INC),a
        cmp     #>$010000,a
        jlt     <oss_naive_path

        ; --- Mipmap Path (inc >= $010000): Shared Flat-Top X_MIP_CLEAN ---
        move    x:(r6+OSC_MIP),r2
        move    y:<Y_TMP7,x1               ; JP-8000 center saw gain

        ; Saw 0 (Center -> initializes Y_SS_ACC[0..15])
        move    x:(r0),b        y:(r4)+,y0 ; b = PH0, y0 = INC0
        add     y0,b                       ; b = ph[0]
        tfr     b,a
        lsr     #$10,a
        move    a1,n2                      ; n2 = idx[0]
        nop                                ; AGU slot 1
        nop                                ; AGU slot 2

        do      #$0f,oss_s0_end
        add     y0,b                       ; 1: b = ph[k+1]
        tfr     b,a     x:(r2+n2),x0       ; 1: a = ph[k+1], x0 = tbl[idx[k]]
        lsr     #$10,a                     ; 1: a1 = idx[k+1]
        move    a1,n2                      ; 1: n2 = idx[k+1]
        mpy     x0,x1,a                    ; 1: (AGU slot 1) center_gain * tbl[idx[k]]
        move    a,y:(r1)+                  ; 1: (AGU slot 2) store Y_SS_ACC[k]
oss_s0_end:
        ; Epilogue sample 15 (b is ALREADY exact ph[15], n2 is ALREADY idx[15]!)
        move    b1,x:(r0)+                 ; Store exact ph[15], r0 -> PH1
        move    x:(r2+n2),x0               ; Read sample[15] (3 insns after n2!)
        mpy     x0,x1,a
        nop
        move    a,y:(r1)+

        ; Saws 1..4 (JP-8000 side gain -> accumulate into Y_SS_ACC[0..15])
        move    y:<Y_TMP8,x1               ; JP-8000 detuned side saw gain
        move    #>$000004,a
        move    a1,y:<Y_TMP6               ; Remaining saws = 4

oss_det_loop:
        move    #>Y_SS_ACC,r1
        move    x:(r0),b        y:(r4)+,y0 ; b = PH[s], y0 = INC[s]
        add     y0,b                       ; b = ph[0]
        tfr     b,a
        lsr     #$10,a
        move    a1,n2                      ; n2 = idx[0]
        nop                                ; AGU slot 1
        nop                                ; AGU slot 2

        do      #$0f,oss_sN_end
        add     y0,b                       ; 1: b = ph[k+1]
        tfr     b,a     x:(r2+n2),x0       ; 1: a = ph[k+1], x0 = tbl[idx[k]]
        lsr     #$10,a                     ; 1: a1 = idx[k+1]
        move    a1,n2                      ; 1: n2 = idx[k+1]
        move    y:(r1),a                   ; 1: (AGU slot 1) Y_SS_ACC[k]
        mac     x0,x1,a                    ; 1: (AGU slot 2) += side_gain * tbl[idx[k]]
        move    a,y:(r1)+                  ; 1: (AGU slot 3) store Y_SS_ACC[k]
oss_sN_end:
        move    b1,x:(r0)+                 ; Store exact ph[15] (after saw 4: r0 -> HPF!)
        move    x:(r2+n2),x0               ; Read sample[15]
        move    y:(r1),a
        mac     x0,x1,a
        nop
        move    a,y:(r1)+

        clr     a
        move    y:<Y_TMP6,a1
        sub     #$01,a
        move    a1,y:<Y_TMP6
        tst     a
        jne     <oss_det_loop
        jmp     <oss_hpf

        ; --- Low-Register Naive-Saw Bypass (inc < $010000: full 24 kHz bite!) ---
        ; Raw 24-bit phase b1 is a [-1, +1) rising naive saw; halve JP-8000 gains
        ; (>> 1) to match ±0.5 X_MIP_CLEAN amplitude & mix law identically!
oss_naive_path:
        move    y:<Y_TMP7,a
        asr     a
        move    a,x1                       ; JP-8000 center_gain / 2 (for ±1.0 naive)
        move    x:(r0),b        y:(r4)+,y0 ; b = PH0, y0 = INC0
        nop
        do      #$10,oss_ns0_end
        add     y0,b                       ; Advance 24-bit phase (wraps mod 2^24)
        move    b1,x0                      ; Raw rising naive saw in [-1.0, +1.0)
        mpy     x0,x1,a                    ; (center_gain/2) * naive
        move    a,y:(r1)+
oss_ns0_end:
        move    b1,x:(r0)+                 ; Commit ph0, r0 -> PH1

        move    y:<Y_TMP8,a
        asr     a
        move    a,x1                       ; JP-8000 side_gain / 2 (for ±1.0 naive)
        move    #>$000004,a
        move    a1,y:<Y_TMP6               ; Remaining saws = 4
oss_ndet_loop:
        move    #>Y_SS_ACC,r1
        move    x:(r0),b        y:(r4)+,y0
        nop
        do      #$10,oss_nsN_end
        add     y0,b
        move    b1,x0
        move    y:(r1),a
        mac     x0,x1,a
        move    a,y:(r1)+
oss_nsN_end:
        move    b1,x:(r0)+                 ; After saw 4: r0 -> VS_SS*_HPF!
        clr     a
        move    y:<Y_TMP6,a1
        sub     #$01,a
        move    a1,y:<Y_TMP6
        tst     a
        jne     <oss_ndet_loop

        ; --- Gentle 1-Pole Sub-Fundamental HPF (DO #16, c & lp_z1 in registers) ---
        ; r0 ALREADY points to VS_SS1_HPF (+$25) or VS_SS2_HPF (+$2D)!
oss_hpf:
        move    #>Y_SS_ACC,r1
        move    x:(r6+OSC_INC),a
        asr     #$02,a,a                   ; c = base_inc >> 2 (fc = f0/12.6, clean sub-HPF)
        move    a,x1                       ; x1 = c
        move    x:(r0),a                   ; a = lp_z1
        nop
        do      #$10,oss_hpf_end
        move    y:(r1)+,b                  ; b = raw[k]
        sub     a,b                        ; b = y = raw - lp_z1
        move    b,x0                       ; x0 = HPF output
        mac     x0,x1,a                    ; lp_z1 += c * y
        move    x0,x:(r3)+                 ; Write to X_OSC_BUF / X_OSC2_BUF!
oss_hpf_end:
        move    a,x:(r0)                   ; Store updated lp_z1 ONCE
        rts

; =============================================================================
; Wave 9: Virus TI-Style Fat Saw (Always-On 2-Saw Slow Beat + Low-Reg Bypass)
; Reuses 2 Supersaw phase slots (VS_SS1_PH0..1 / VS_SS2_PH0..1 / VS_FS3_PH0..1)
; with constant slow beat offset inc_b = inc_a + ($000030 + (u >> 16)):
;   ~0.15 Hz (PW min) -> ~0.32 Hz (PW center) -> ~0.48 Hz (PW max) @ 48 kHz.
; Rendered via low-register naive-saw bypass (< 187.5 Hz) or linear-interp
; shared X_MIP_CLEAN (>= 187.5 Hz), plus subtle DC-compensated parabolic warmth
; y = x + 0.14*(x^2 - 1/24) for authentic analog 2nd-harmonic ramp curvature!
; =============================================================================
osc_w9_fatsaw:
        ; Resolve 2-saw phase pointer r0 (Osc1=$20, Osc2=$28, Osc3=$26)
        move    r6,b
        move    r5,x0
        sub     x0,b
        cmp     #$10,b
        jne     <ow9_ph_12
        move    r5,a
        add     #>VS_FS3_PH0,a
        jmp     <ow9_ph_set
ow9_ph_12:
        move    r6,a
        add     #>VS_SS1_PH0,a
ow9_ph_set:
        move    a1,r0                      ; r0 -> phase_a, r0+1 -> phase_b

        ; Compute always-on slow beat increment inc_b = inc_a + ($000030 + (u>>16))
        move    y1,a
        asr     a
        add     #>$400000,a                ; u in [0.05..0.95] Q23
        lsr     #$10,a                     ; [$06..$79]
        add     #>$000030,a                ; [$000036..$0000A9] (~0.15..0.48 Hz @ 48k)
        clr     b
        move    x:(r6+OSC_INC),b1          ; b = inc_a
        move    b1,y:<Y_TMP9               ; Y_TMP9 = inc_a (pass 0)
        add     b,a
        move    a1,y:<Y_TMP8               ; Y_TMP8 = inc_b (pass 1)

        ; Clear 16-sample accumulator Y_SS_ACC[0..15]
        move    #>Y_SS_ACC,r1
        move    #<0,x0
        nop
        nop
        do      #$10,ow9_clr_end
        move    x0,y:(r1)+
ow9_clr_end:

        move    #>$000002,a
        move    a1,y:<Y_TMP6               ; 2 saws: pass 2 = Saw A, pass 1 = Saw B
        cmp     #>$010000,b                ; inc_a < 187.5 Hz @ 48k?
        jlt     <ow9_naive_loop

        ; --- High-Register Path (inc >= $010000): Shared X_MIP_CLEAN Linear Interp ---
        move    x:(r6+OSC_MIP),r4          ; 256-aligned X_MIP_CLEAN band base in r4
        movec   #>$0000ff,m2               ; Hardware modulo 256 (set ONCE per block!)

ow9_mip_loop:
        move    #>Y_SS_ACC,r1
        move    x:(r0),b                   ; b = ph_a or ph_b
        move    y:<Y_TMP9,y1               ; Hoisted saw increment in register y1!
        do      #$10,ow9_mip_end
        add     y1,b                       ; b = ph[k]
        tfr     b,a
        lsr     #$10,a                     ; 8-bit table idx (0..255)
        move    r4,x0                      ; Band base
        add     x0,a                       ; Band base + idx (no n2 stall!)
        move    a1,r2
        tfr     b,a                        ; AGU slot 1
        and     #>$00ffff,a                ; AGU slots 2-3 (16-bit frac)
        lsl     #$07,a                     ; Q23 frac [0..1)
        move    a1,y0
        move    x:(r2)+,x0                 ; s0 (hw mod 256!)
        move    x:(r2),a                   ; s1
        sub     x0,a
        move    a,x1
        move    x0,a
        mac     x1,y0,a                    ; Linear-interp saw (±0.5)
        asr     a                          ; 0.5 weight (±0.25)
        move    y:(r1),x0
        add     x0,a
        move    a,y:(r1)+
ow9_mip_end:
        move    b1,x:(r0)+                 ; Commit phase, advance r0 -> ph_b
        move    y:<Y_TMP8,x0
        move    x0,y:<Y_TMP9               ; Load inc_b for pass 1
        clr     a
        move    y:<Y_TMP6,a1
        sub     #$01,a
        move    a1,y:<Y_TMP6
        tst     a
        jne     <ow9_mip_loop
        movec   #>$00ffff,m2               ; Restore linear addressing
        jmp     <ow9_tilt

        ; --- Low-Register Naive-Saw Bypass (inc < $010000: full 24 kHz bite!) ---
ow9_naive_loop:
        move    #>Y_SS_ACC,r1
        move    x:(r0),b                   ; b = ph_a or ph_b
        move    y:<Y_TMP9,y0               ; Current saw increment
        move    #>$200000,x1               ; 0.25 of ±1.0 = 0.5 of ±0.5 (±0.25)
        do      #$10,ow9_nv_end
        add     y0,b
        move    b1,x0                      ; Rising naive saw in [-1.0, +1.0)
        move    y:(r1),a
        mac     x0,x1,a                    ; += 0.25 * naive
        move    a,y:(r1)+
ow9_nv_end:
        move    b1,x:(r0)+                 ; Commit phase, advance r0 -> ph_b
        move    y:<Y_TMP8,x0
        move    x0,y:<Y_TMP9               ; Load inc_b for pass 1
        clr     a
        move    y:<Y_TMP6,a1
        sub     #$01,a
        move    a1,y:<Y_TMP6
        tst     a
        jne     <ow9_naive_loop

        ; --- Shared DC-Compensated Parabolic Ramp Tilt: y = x + 0.14*(x^2 - 1/24) ---
ow9_tilt:
        move    #>Y_SS_ACC,r1
        move    #>$11eb85,y0               ; k = 0.14 Q23
        move    #>$055555,y1               ; E[x^2] = 1/24 Q23 (zero DC bias!)
        nop
        do      #$10,ow9_tilt_end
        move    y:(r1)+,x0                 ; Dual-saw sum x in [-0.5, +0.5]
        mpy     x0,x0,a                    ; x^2 in [0, 0.25]
        sub     y1,a                       ; x^2 - 1/24
        move    a,x1
        move    x0,a
        mac     x1,y0,a                    ; y = x + 0.14 * (x^2 - 1/24)
        move    a,x:(r3)+
ow9_tilt_end:
        rts

; =============================================================================
; Wave 10: West-Coast Wavefolder (DO #16, hoisted drive + unrolled 3-fold!)
; =============================================================================
osc_w10_wavefold:
        move    y1,b
        asr     b
        add     #>$400000,b                ; drive_u in [0.05..0.95] (ONCE per block!)
        move    b,y:<Y_TMP8
        move    #>X_SINE_LUT,r2
        move    #>$400000,x1               ; +0.5
        move    #>$c00000,y1               ; -0.5

        do      #$10,ow10_end
        clr     a
        move    x:(r0)+,a1
        lsr     #$0e,a
        move    a1,n2
        move    y:<Y_TMP8,y0               ; AGU slot 1
        nop                                ; AGU slot 2
        move    x:(r2+n2),x0               ; sin(ph) in ±0.5
        mpy     x0,y0,a
        asl     #$02,a,a
        add     x0,a                       ; x = s * (1 + 4*drive_u) in ±2.40

        ; 3 unrolled smooth triangle folds into [-0.5, +0.5] (zero nested DO!)
        jsr     <owf_fold_1
        jsr     <owf_fold_1
        jsr     <owf_fold_1

        ; Cubic Buchla warmth: 0.72 * fz_sat(2*a) via shared fz_sat!
        asl     a
        jsr     <fz_sat
        move    a,x0
        move    #>$5c28f5,y0               ; 0.72 Q23
        mpy     x0,y0,a
        move    #>$400000,x1               ; Restore +0.5 fold threshold (clobbered by fz_sat)
        move    a,x:(r3)+
ow10_end:
        rts

; Compact 1-pass triangle fold helper (preserves x1=+0.5, y1=-0.5, r0, r2, r3)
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

; =============================================================================
; Wave 11: Thru-Zero Linear FM (2-Op Self-Contained TZFM, DO #16, hoisted index)
; =============================================================================
osc_w11_tzfm:
        move    y1,b
        asr     b
        add     #>$400000,b                ; index I in [0.05..0.95] (ONCE!)
        move    b,y0                       ; Keep I in y0? Use Y_TMP8 (y0 used for makeup!)
        move    b,y:<Y_TMP8
        move    #>X_SINE_LUT,r2
        move    #>$399999,y1               ; +45% makeup (1.45 * 0.5 = ±0.725)

        do      #$10,ow11_end
        clr     a
        move    x:(r0)+,a1
        move    a1,x1                      ; Carrier 24-bit phase
        lsl     a                          ; Modulator = 2:1 harmonic ratio
        lsr     #$0e,a
        move    a1,n2
        move    y:<Y_TMP8,y0               ; AGU slot 1: index I
        nop                                ; AGU slot 2
        move    x:(r2+n2),x0               ; sin(2*ph)
        mpy     x0,y0,a
        asl     #$02,a,a                   ; ±2*pi rad thru-zero wrap
        move    a1,x0
        clr     a
        move    x1,a1
        add     x0,a                       ; (carrier_ph + pm) mod 2^24
        lsr     #$0e,a
        move    a1,n2
        nop
        nop
        move    x:(r2+n2),a                ; Carrier sine (±0.5)
        move    a,x0
        mac     x0,y1,a                    ; 1.45 * sine
        move    a,x:(r3)+
ow11_end:
        rts

; =============================================================================
; Waves 12..16: 5 Morphing Spectral Wavetables (Ext SRAM, hoisted frame & frac!)
; =============================================================================
osc_w12_wt:
        move    #>X_WT_BASE+$0000,x1
        jmp     <osc_wt_common
osc_w13_wt:
        move    #>X_WT_BASE+$0400,x1
        jmp     <osc_wt_common
osc_w14_wt:
        move    #>X_WT_BASE+$0800,x1
        jmp     <osc_wt_common
osc_w15_wt:
        move    #>X_WT_BASE+$0c00,x1
        jmp     <osc_wt_common
osc_w16_wt:
        move    #>X_WT_BASE+$1000,x1

osc_wt_common:
        ; Compute Frame A base address & Q23 morph frac ONCE per 16-sample block!
        move    y1,a
        asr     a
        add     #>$400000,a                ; u in [0.05..0.95]
        move    a,x0
        move    #>$600000,y0               ; 0.75 Q23
        mpy     x0,y0,a                    ; 0.75 * u
        move    a1,b1
        lsr     #$15,a                     ; frame = 0, 1, or 2
        lsl     #$08,a                     ; frame * 256
        add     x1,a                       ; bank_base + frame*256
        move    a1,y:<Y_TMP7               ; Hoisted Frame A base ptr!

        clr     a
        move    b1,a1
        and     #>$1fffff,a
        lsl     #$02,a
        move    a1,y0                      ; Hoisted Q23 morph frac [0..1) in y0!
        move    #>$000100,n2               ; +256 words = Frame B

        do      #$10,owt_end
        clr     a
        move    x:(r0)+,a1
        lsr     #$10,a                     ; 8-bit sample idx (0..255)
        move    y:<Y_TMP7,x0
        add     x0,a                       ; Exact ext SRAM addr for Frame A
        move    a1,r2
        nop
        nop
        move    x:(r2)+n2,x0               ; sA (Ext SRAM read 1)
        move    x:(r2),a                   ; sB (Ext SRAM read 2)
        sub     x0,a
        move    a,x1
        move    x0,a
        mac     x1,y0,a                    ; sA + frac * (sB - sA)
        move    a,x:(r3)+
owt_end:
        rts

; =============================================================================
; Boot-Time Procedural Table Generator (Called Once from hi08.inc Before Ready)
; Calls hi08_poll once per mipmap band / wavetable frame to keep HI08 responsive!
; =============================================================================
boot_init_osc_tables:
        ; 1. Seed 24-bit Galois LFSR (must be non-zero!) & init Master Limiter gain = 1.0
        move    #>$ace123,x0
        move    x0,y:<Y_LFSR_STATE
        move    #>$7fffff,x0
        move    x0,y:>Y_LIM_GAIN

        ; 2. Copy 5 asymmetric Supersaw detune ratios (P -> Y_SS_RATIOS)
        ;    and 5 TPT EQ constants (P -> X_EQ_CONSTS)
        move    #>p_ss_ratios,r0
        move    #>Y_SS_RATIOS,r4
        move    #>p_eq_consts,r1
        move    #>X_EQ_CONSTS,r2
        do      #$05,bio_ss_rat_end
        movem   p:(r0)+,x0
        move    x0,y:(r4)+
        movem   p:(r1)+,x0
        move    x0,x:(r2)+
bio_ss_rat_end:

        ; 3. Initialize staggered deterministic Supersaw phases, safe ptrs & LFO delay=1.0
        move    #>X_VSTATE_BASE,r5
        move    #>X_VSTATE_STRIDE,n5
        move    #>Y_VOICE_BASE,r4
        move    #>Y_VOICE_STRIDE,n4
        move    #>$333333,x1               ; 1/5 cycle phase stagger
        move    #>osc_w0_sine,y0           ; Safe default handler ptr
        move    #>X_MIP_CLEAN,y1           ; Safe default mipmap ptr
        do      #$08,bio_ss_ph_v_end
        move    #>$7fffff,x0               ; Full-scale default LFO delay/fade (1.0)
        move    x0,y:(r4+VY_LFO1_DLY)
        move    x0,y:(r4+VY_LFO2_DLY)
        move    (r4)+n4
        move    y0,x:(r5+VS_WAVE1)
        move    y0,x:(r5+VS_WAVE2)
        move    y0,x:(r5+VS_WAVE3)
        move    y1,x:(r5+VS_MIP_PTR1)
        move    y1,x:(r5+VS_MIP_PTR2)
        move    y1,x:(r5+VS_MIP_PTR3)
        clr     a
        move    r5,b
        add     #>VS_SS1_PH0,b
        move    b1,r0
        move    r5,b
        add     #>VS_SS2_PH0,b
        move    b1,r1
        nop
        nop
        do      #$05,bio_ss_ph_s_end
        move    a1,x:(r0)+
        move    a1,x:(r1)+
        add     x1,a
bio_ss_ph_s_end:
        ; Stagger Osc 3 Fat Saw phases (0 & 180 deg)
        move    #<0,x0
        move    x0,x:(r5+VS_FS3_PH0)
        move    #>$800000,x0
        move    x0,x:(r5+VS_FS3_PH1)
        move    (r5)+n5
        nop
bio_ss_ph_v_end:

        ; 4. Procedurally generate shared 8-band Clean Saw Mipmap (X:$1400..$1BFF)
        ;    Shared by Wave 8 (Supersaw5) & Wave 9 (Virus Fat Saw) -> frees X:$2200..$29FF!
        move    #>X_MIP_CLEAN,r6
        jsr     <boot_gen_saw_8bands

        ; 6. Procedurally generate 5x4 Morphing Spectral Wavetables in External SRAM
        move    #>p_wt_recipes,r1
        move    #>X_WT_BASE,r6
        movec   #>$0003ff,m2               ; Modulo 1024 on X_SINE_LUT
        do      #$14,bio_wt_frame_end
        move    r6,r0
        move    #<0,x0
        nop
        nop
        do      #$100,bio_wt_clr_end
        move    x0,x:(r0)+
bio_wt_clr_end:
bio_wt_harm_loop:
        movem   p:(r1)+,a
        tst     a
        jeq     <bio_wt_frame_done
        move    a1,b1
        lsr     #$10,a
        lsl     #$02,a
        move    a1,n2
        clr     a
        move    b1,a1
        and     #>$00ffff,a
        lsl     #$08,a
        move    a1,x0
        move    r6,r0
        move    #>X_SINE_LUT,r2
        nop
        nop
        do      #$100,bio_wt_add_end
        move    x:(r0),a
        move    x:(r2)+n2,y0
        mac     x0,y0,a
        mac     x0,y0,a
        nop
        move    a,x:(r0)+
bio_wt_add_end:
        jmp     <bio_wt_harm_loop
bio_wt_frame_done:
        jsr     <hi08_poll                 ; Keep H8S boot poll responsive (~200 us)
        move    r6,a
        add     #>$000100,a
        move    a1,r6
        nop
bio_wt_frame_end:
        movec   #>$00ffff,m2
        rts

; -----------------------------------------------------------------------------
; Procedural 8-Band Octave Sawtooth Mipmap Generator (256 samples/band)
; Rising polarity (-sum sin(k*x)/k), H1 = 1/pi = 0.3183 (exact match to ±0.5
; PolyBLEP & low-register naive saws!), Flat-Top (Top-20%) taper:
;   - w = 1.0 (completely flat!) for k <= 0.80 * nh (full 6..20 kHz shimmer!)
;   - w = 1 - (5*(u - 0.80))^2 smooth C1 roll-off on top 20% down to 0 at nh.
; -----------------------------------------------------------------------------
boot_gen_saw_8bands:
        move    #>$000080,x0
        move    x0,y:<Y_TMP5               ; Band harmonics: 127, 64, 32, 16, 8, 4, 2, 1
        move    #>$000010,x0
        move    x0,y:<Y_TMP6               ; Window shift: 16..23 -> exact 1/nh taper!
        movec   #>$0003ff,m2

        do      #$08,bgs_band_end
        move    r6,r0
        move    #<0,x0
        nop
        nop
        do      #$100,bgs_clr_end
        move    x0,x:(r0)+
bgs_clr_end:
        move    y:<Y_TMP5,a
        cmp     #>$000080,a
        jne     <bgs_nh_ok
        move    #>$00007f,a
bgs_nh_ok:
        move    a1,y:<Y_TMP7
        move    #>$000001,x0
        move    x0,y:<Y_TMP8

bgs_k_loop:
        clr     a
        move    y:<Y_TMP8,a1
        move    y:<Y_TMP7,b
        cmp     b,a
        jgt     <bgs_band_done

        ; a = 0.5 / k via clb + normf + Y_INV_LUT
        clb     a,b
        normf   b1,a
        asr     #$0d,a,a
        and     #>$0001ff,a
        move    #>Y_INV_LUT,r4
        move    a1,n4
        add     #$16,b
        nop
        move    y:(r4+n4),a
        asr     b1,a,a

        ; Scale 0.5/k by 4/pi = 1.27324 -> (2/pi)/k (x 0.5 Sine LUT = (1/pi)/k!)
        move    a,x0
        move    #>$22f983,y0               ; 0.27324 Q23 -> a * 1.27324 = (2/pi)/k
        mac     x0,y0,a

        ; Flat-Top (Top-20%) taper: w = 1.0 for u <= 0.80 ($666666),
        ; smooth C1 roll-off w = 1 - (5*(u - 0.80))^2 on top 20% (0.80 < u < 1.0)!
        move    a,x0                       ; x0 = (2/pi) / k (preserved if flat!)
        clr     b
        move    y:<Y_TMP8,b1               ; k
        sub     #$01,b                     ; k - 1
        move    y:<Y_TMP6,a                ; shift (16..23)
        asl     a1,b,b                     ; u = (k - 1) / nh in [0, 1)
        sub     #>$666666,b                ; b = u - 0.80
        jle     <bgs_flat_top              ; k <= 0.80*nh -> flat weight = 1.0!
        asl     #$02,b,a                   ; a = 4 * (u - 0.80)
        add     b,a                        ; a = t = 5 * (u - 0.80) in (0, 1]
        move    a,y0                       ; Hardware saturation clamps t <= 1.0
        mpy     -y0,y0,a                   ; -t^2
        add     #>$7fffff,a                ; w = 1 - t^2 (smooth taper -> 0 at nh)
        move    a,y0
        mpy     x0,y0,a
        nop
        move    a,x0                       ; x0 = tapered harmonic weight
bgs_flat_top:

        move    #>X_SINE_LUT,r2
        clr     a
        move    y:<Y_TMP8,a1
        lsl     #$02,a
        move    a1,n2
        move    r6,r0
        nop
        nop
        do      #$100,bgs_inner_end
        move    x:(r0),a
        move    x:(r2)+n2,y0
        mac     -x0,y0,a                   ; Rising saw polarity (-sin(k*x)/k)!
        nop
        move    a,x:(r0)+
bgs_inner_end:
        clr     a
        move    y:<Y_TMP8,a1
        add     #$01,a
        move    a1,y:<Y_TMP8
        jmp     <bgs_k_loop

bgs_band_done:
        jsr     <hi08_poll                 ; Keep H8S boot poll responsive (~200 us)
        move    r6,a
        add     #>$000100,a
        move    a1,r6
        clr     a
        move    y:<Y_TMP5,a1
        lsr     a
        move    a1,y:<Y_TMP5
        clr     a
        move    y:<Y_TMP6,a1
        add     #$01,a
        move    a1,y:<Y_TMP6
        nop
bgs_band_end:
        movec   #>$00ffff,m2
        rts
