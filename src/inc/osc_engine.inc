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
        dc      osc_w8_supersaw         ; 8:  Loop-Inverted 7-Saw Supersaw (DO #$07 x DO #$10)
        dc      osc_w9_fatsaw           ; 9:  Virus TI-Style Fat Saw (DO #16)
        dc      osc_w10_wavefold        ; 10: West-Coast Wavefolder (DO #16)
        dc      osc_w11_tzfm            ; 11: Thru-Zero Linear FM (2-op, DO #16)
        dc      osc_w12_wt              ; 12: Morphing Wavetable 0 (WT:SYNC)
        dc      osc_w13_wt              ; 13: Morphing Wavetable 1 (WT:GROWL)
        dc      osc_w14_wt              ; 14: Morphing Wavetable 2 (WT:METAL)
        dc      osc_w15_wt              ; 15: Morphing Wavetable 3 (WT:MONST)
        dc      osc_w16_wt              ; 16: Morphing Wavetable 4 (WT:ACID)

; Asymmetric 7-Saw JP-8000 Supersaw Detune Ratios (Q23 signed, Adam Szabo JP-8000 curve)
; Index 0 = center (0.0); indices 1..6 = 3 asymmetric outer/mid/inner detune pairs
p_ss_ratios:
        dc      $000000                 ;  0.00000000 (center)
        dc      $f1eac3                 ; -0.11002313 (outer -)
        dc      $f7f368                 ; -0.06288439 (mid -)
        dc      $fd8041                 ; -0.01952356 (inner -)
        dc      $028c7c                 ; +0.01991221 (inner +)
        dc      $07f509                 ; +0.06216538 (mid +)
        dc      $0dc100                 ; +0.10745242 (outer +)

; 5 Intense Morphing Spectral Wavetable Banks x 4 Frames (v1.6.0a Option W2):
;   Term word: (k << 16) | amp16 (k >= 1); k == 0 terminates frame & selects boot-only post-pass:
;   $000000 = plain additive, $000001 = 3x wavefold+sat, $000002 = FOF sync window+DC, $000003 = asymmetric growl+DC
p_wt_recipes:
        ; Bank 0 (Wave 12: WT:SYNC — Sync-Formant Screamer)
        dc      $022d00,$031e00,$000002
        dc      $052c00,$062000,$000002
        dc      $092a00,$0b2400,$000002
        dc      $0f2200,$121c00,$171400,$000002
        ; Bank 1 (Wave 13: WT:GROWL — Hollow Vowel Growl)
        dc      $012800,$021600,$041c00,$000000
        dc      $012600,$052a00,$062200,$000003
        dc      $012200,$082a00,$092800,$000003
        dc      $012200,$0c2c00,$0e2800,$000001
        ; Bank 2 (Wave 14: WT:METAL — Nasal FM-Metal)
        dc      $012600,$032000,$051400,$000000
        dc      $011600,$041600,$071600,$0b1000,$000000
        dc      $012200,$062800,$0b2600,$000001
        dc      $011e00,$072a00,$0d2a00,$000001
        ; Bank 3 (Wave 15: WT:MONST — Sub-Heavy Monster Bass)
        dc      $013000,$021800,$030c00,$000000
        dc      $013600,$022200,$051c00,$000003
        dc      $013c00,$032600,$072200,$000001
        dc      $014200,$022a00,$0b2800,$000001
        ; Bank 4 (Wave 16: WT:ACID — Resonant Acid / Wavefold)
        dc      $012200,$021800,$031200,$000000
        dc      $012400,$062c00,$072600,$000003
        dc      $012800,$092e00,$0b2600,$000001
        dc      $013000,$0d2e00,$102800,$000001

; =============================================================================
; Wave 0: Linear-Interpolated Sine + Character Wavefold (DO #16, m2 = $03FF)
;   - PW == 0: 100% bit-exact pure Sine in [-0.5, +0.5] Q23
;   - |PW| > 0: drives s*(1 + 2*|pw|) (±0.5 -> ±1.40) into shared owf_fold_1
; =============================================================================
osc_w0_sine:
        movec   #>$0003ff,m2            ; Hardware modulo 1024 on X:$1000..$13FF
        move    y1,a                    ; Signed OSC_PW (±0.90)
        abs     a                       ; |pw| in [0, 0.90] Q23
        move    a,y:<Y_TMP8             ; Hoist |pw| for 16-sample block
        move    #<$40,x1                ; Hoist +0.5 fold threshold (preserved in loop!)
        move    #<$c0,y1                ; Hoist -0.5 fold threshold (preserved in loop!)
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
        move    x:(r2)+,b               ; s0 (4 insns after r2, preserves x1=+0.5!)
        move    x:(r2),a                ; s1 (hw modulo wrap 1023 -> 0)
        sub     b,a
        move    a,x0
        mac     x0,y0,b                 ; b = pure linear-interp sine s in ±0.5
        move    b,x0
        tfr     b,a
        move    y:<Y_TMP8,y0            ; y0 = |pw|
        mac     x0,y0,a                 ; s * (1 + |pw|)
        mac     x0,y0,a                 ; s * (1 + 2*|pw|) in ±1.40 (bit-exact s @ pw=0!)
        jsr     <owf_fold_1             ; Smooth crest/trough fold into ±0.5 (LA - 3!)
        nop                             ; Keep jsr <= LA - 3 (DSP56367 DO-loop rule!)
        nop                             ; LA - 1
        move    a,x:(r3)+               ; LA
ow0_end:
        movec   m0,m2                   ; Restore linear addressing (m0 == $FFFF, 1w!)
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
; Wave 2: PolyBLEP Clean Digisaw + Parabolic Ramp Bend Character (DO #16)
;   - PW == 0: 100% bit-exact pure PolyBLEP Saw in [-0.5, +0.5] Q23
;   - PW != 0: y = x + 2*y1*(0.25 - x^2), pinning reset edges at ±0.5 with
;              bowed/sharkfin curvature and zero clipping!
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
        jsr     <osc_polyblep           ; b = PolyBLEP residual (preserves y1 = OSC_PW!)
        move    y:<Y_TMP8,a
        sub     b,a                     ; a = x in [-0.5, +0.5]
        move    a,x0                    ; x0 = x
        move    #<$20,b                 ; b = 0.25 Q23
        mac     -x0,x0,b                ; b = 0.25 - x^2 in [0, 0.25]
        move    b,x1                    ; x1 = 0.25 - x^2
        mac     x1,y1,a                 ; a = x + y1 * (0.25 - x^2)
        mac     x1,y1,a                 ; a = x + 2*y1 * (0.25 - x^2)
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
        move    #<$40,y0                ; +0.5
        jlt     <ow3_naive_ok
        move    #<$c0,y0                ; -0.5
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
        move    #<$e1,x1                ; Maximal-period Galois feedback mask
        do      #$10,ow4_end
        lsr     a
        eor     x1,a ifcs
        move    a1,b                    ; Sign-extend [-1, +1) into b
        asr     b                       ; ±0.5 Q23
        move    b,x:(r3)+
ow4_end:
        move    a1,y:<Y_LFSR_STATE
        rts

; Wave 5: High-Pass Colored Noise (hoisted c & z1 across all 16 samples, ~5.7 oct sweep!)
osc_w5_hp:
        jsr     <ow_noise_pre
        add     #>$3e0000,b             ; c in [0.034..0.934] (~260 Hz .. ~14 kHz)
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

; Wave 6: Band-Pass Colored Noise (1-pole LP -> 1-pole HP, ~5.5 oct sweep!)
osc_w6_bp:
        jsr     <ow_noise_pre
        add     #>$420000,b             ; c in [0.066..0.966]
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
ow6_done:
        move    b,x:(r5+VS_NOISE_Z1)
        move    y:<Y_TMP8,x0
        move    x0,x:(r5+VS_NOISE_Z2)
        rts

; Wave 7: High-Band-Pass / Air Noise (2-pole cascaded HPF, ~5.5 oct sweep!)
osc_w7_hbp:
        jsr     <ow_noise_pre
        add     #>$440000,b             ; c in [0.081..0.981]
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
        jmp     <ow6_done

; =============================================================================
; Wave 8: Loop-Inverted 7-Saw Supersaw (SSAW7: DO #$07 x Pipelined DO #$10)
;   - Outer hardware DO #$07 over 7 saws (1 center + 6 JP-8000 sidebands)
;     accumulating directly into destination X:(r3)[16] (X_OSC_BUF / X_OSC2_BUF).
;   - Fixed Equal JP-8000 High-Mix Law (all 7 saws always full-strength across
;     the entire PW/Detune sweep -> lush subtle detune, zero mid-sweep dip, and
;     +1.3 dB stacked unison at 0% detune with non-uniform phases!):
;       gain = 0.28 ($23D70A) on ±0.5 mipmap / 0.14 ($11EB85) on ±1.0 naive saw
;       -> worst-case coherent peak 7 * 0.5 * 0.28 = 0.980 < 1.0 (0-clip!).
;   - inc < $010000 (< 187.5 Hz @ 48k): 4-cyc/sample naive-saw bypass (full 24k bite).
;   - inc >= $010000: 6-cyc/sample pipelined DO #$0F + epilogue reading X_MIP_CLEAN.
;   - In-place 1-pole sub-fundamental HPF directly on X:(r3)[16].
; =============================================================================
osc_w8_supersaw:
        ; Pointer setup (ONCE per 16-sample block!):
        ;   offset = v*$10 + (r6 - r5)  [0 for Osc 1, 8 for Osc 2]
        ;   r4 = Y_SS_INC_BASE + offset [7 detuned increments]
        ;   r0 = X_SS_PH_BASE  + offset [7 phases, +7 = SS*_HPF]
        move    r6,b
        move    r5,x0
        sub     x0,b                    ; b1 = 0 (Osc 1) or 8 (Osc 2)
        move    y:<Y_TMP4,a             ; Voice index v (0..7)
        lsl     #$04,a
        add     b,a
        tfr     a,b
        add     #>Y_SS_INC_BASE,a
        move    a1,r4
        add     #>X_SS_PH_BASE,b
        move    b1,r0

        ; Clear 16-sample destination accumulator X:(r3)[0..15] (X_OSC_BUF or X_OSC2_BUF)
        move    r3,r1
        move    #<0,x0
        nop
        do      #$10,oss_clr_end
        move    x0,x:(r1)+
oss_clr_end:

        ; Low-register (< 187.5 Hz @ 48k / < 172 Hz @ 44.1k) naive-saw bypass!
        move    x:(r6+OSC_INC),a
        cmp     #>$010000,a
        jlt     <oss_naive_path

        ; --- Mipmap Path (inc >= $010000): Loop-Inverted DO #$07 x 6-Cyc DO #$0F ---
        move    x:(r6+OSC_MIP),r2
        move    #>$23d70a,x1               ; Fixed equal JP-8000 mix gain = 0.28 (±0.5 mipmap)
        do      #$07,oss_mip_end
        move    r3,r1
        move    x:(r0),b        y:(r4)+,y0 ; b = PH[s], y0 = INC[s]
        add     y0,b                       ; b = ph[0]
        tfr     b,a
        lsr     #$10,a
        move    a1,n2                      ; n2 = idx[0]
        add     y0,b                       ; b = ph[1] (AGU slot 1!)
        nop                                ; AGU slot 2!
        do      #$0f,oss_s_end
        tfr     b,a     x:(r2+n2),x0       ; 1c: a = ph[k+1], x0 = tbl[idx[k]]
        lsr     #$10,a                     ; 1c: a1 = idx[k+1]
        move    a1,n2                      ; 1c: n2 = idx[k+1]
        move    x:(r1),a                   ; 1c: (AGU slot 1) acc[k]
        mac     x0,x1,a                    ; 1c: (AGU slot 2) += gain * tbl[idx[k]]
        add     y0,b    a,x:(r1)+          ; 1c: (AGU slot 3) b = ph[k+2], store acc[k]
oss_s_end:
        sub     y0,b    x:(r2+n2),x0       ; 1c: b1 = ph[15], x0 = tbl[idx[15]]
        move    b1,x:(r0)+                 ; 1c: commit ph[15] (after saw 6: r0 -> HPF!)
        move    x:(r1),a                   ; 1c: acc[15]
        mac     x0,x1,a                    ; 1c: += gain * tbl[idx[15]]
        move    a,x:(r1)+                  ; 1c: store acc[15]
oss_mip_end:
        jmp     <oss_hpf

        ; --- Low-Register Naive-Saw Bypass (inc < $010000: DO #$07 x 4-Cyc DO #$10) ---
        ; Raw 24-bit phase b1 is a [-1, +1) rising naive saw; halve fixed equal gain
        ; (0.14 = 0.28/2) to match ±0.5 X_MIP_CLEAN amplitude identically!
oss_naive_path:
        move    #>$11eb85,x1               ; Fixed equal JP-8000 mix gain = 0.14 (±1.0 naive)
        do      #$07,oss_nv_end
        move    r3,r1
        move    x:(r0),b        y:(r4)+,y0 ; b = PH[s], y0 = INC[s]
        nop
        do      #$10,oss_nvin_end
        add     y0,b    x:(r1),a           ; 1c: advance ph AND load acc[k]!
        move    b1,x0                      ; 1c: raw rising naive saw in [-1, +1)
        mac     x0,x1,a                    ; 1c: += 0.14 * naive
        move    a,x:(r1)+                  ; 1c: store acc[k]
oss_nvin_end:
        move    b1,x:(r0)+                 ; commit ph[15] (after saw 6: r0 -> HPF!)
        nop                                ; Keep inner DO end <= LA_outer - 2!
oss_nv_end:

        ; --- Gentle 1-Pole Sub-Fundamental HPF (in-place on X:(r3)[0..15]) ---
        ; r0 ALREADY points to X_SS_PH_BASE + v*$10 + 7 (Osc 1) or + 15 (Osc 2)!
oss_hpf:
        move    x:(r6+OSC_INC),a
        asr     #$02,a,a                   ; c = base_inc >> 2 (fc = f0/12.6, clean sub-HPF)
        move    a,x1                       ; x1 = c
        move    x:(r0),a                   ; a = lp_z1
        nop
        do      #$10,oss_hpf_end
        move    x:(r3),b                   ; b = raw[k]
        sub     a,b                        ; b = y = raw - lp_z1
        move    b,x0                       ; x0 = HPF output
        mac     x0,x1,a                    ; lp_z1 += c * y
        move    x0,x:(r3)+                 ; Write in-place to X_OSC_BUF / X_OSC2_BUF!
oss_hpf_end:
        move    a,x:(r0)                   ; Store updated lp_z1 ONCE
        rts

; =============================================================================
; Wave 9: Virus TI-Style Fat Saw (Always-On 2-Saw Slow Beat + Low-Reg Bypass)
; Uses dedicated contiguous phase pairs VS_FS1_PH0..1 / VS_FS2_PH0..1 / VS_FS3_PH0..1
; with constant slow beat offset inc_b = inc_a + ($000030 + (u >> 16)):
;   ~0.15 Hz (PW min) -> ~0.32 Hz (PW center) -> ~0.48 Hz (PW max) @ 48 kHz.
; Rendered via low-register naive-saw bypass (< 187.5 Hz) or linear-interp
; shared X_MIP_CLEAN (>= 187.5 Hz), plus subtle DC-compensated parabolic warmth
; y = x + 0.14*(x^2 - 1/24) for authentic analog 2nd-harmonic ramp curvature!
; =============================================================================
osc_w9_fatsaw:
        ; Branchless 2-saw phase ptr: r0 = r5 + VS_FS1_PH0 + ((r6 - r5) >> 2)
        ;   (Osc1: r6-r5=0 -> +$20, Osc2: 8 -> +$22, Osc3: 16 -> +$24)
        move    r6,a
        move    r5,x0
        sub     x0,a
        lsr     #$02,a
        add     x0,a
        add     #<VS_FS1_PH0,a
        move    a1,r0                      ; r0 -> phase_a, r0+1 -> phase_b

        ; Compute always-on slow beat increment inc_b = inc_a + ($000030 + (u>>16))
        move    y1,a
        asr     a
        add     #>$400000,a                ; u in [0.05..0.95] Q23
        lsr     #$10,a                     ; [$06..$79]
        add     #$30,a                     ; [$000036..$0000A9] (~0.15..0.48 Hz @ 48k)
        clr     b
        move    x:(r6+OSC_INC),b1          ; b = inc_a
        move    b1,y:<Y_TMP9               ; Y_TMP9 = inc_a (pass 0)
        add     b,a
        move    a1,y:<Y_TMP8               ; Y_TMP8 = inc_b (pass 1)

        ; Clear 16-sample accumulator Y_SS_ACC[0..15]
        move    #>Y_SS_ACC,r1
        move    #<0,x0
        do      #$10,ow9_clr_end
        move    x0,y:(r1)+
ow9_clr_end:

        cmp     #>$010000,b                ; inc_a < 187.5 Hz @ 48k?
        jlt     <ow9_naive_loop

        ; --- High-Register Path (inc >= $010000): Shared X_MIP_CLEAN Linear Interp ---
        move    x:(r6+OSC_MIP),r4          ; 256-aligned X_MIP_CLEAN band base in r4
        movec   #<$ff,m2                   ; Hardware modulo 256 (set ONCE per block!)

        do      #$02,ow9_mip_outer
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
        move    b1,x:(r0)+                 ; Commit phase, advance r0 -> ph_b (LA_outer-2!)
        move    y:<Y_TMP8,x0               ; LA_outer-1
        move    x0,y:<Y_TMP9               ; Load inc_b for pass 1 (LA_outer)
ow9_mip_outer:
        movec   m0,m2                   ; Restore linear addressing (m0 == $FFFF, 1w!)
        jmp     <ow9_tilt

        ; --- Low-Register Naive-Saw Bypass (inc < $010000: full 24 kHz bite!) ---
ow9_naive_loop:
        move    #<$20,x1                   ; 0.25 of ±1.0 = 0.5 of ±0.5 (hoisted!)
        do      #$02,ow9_nv_outer
        move    #>Y_SS_ACC,r1
        move    x:(r0),b                   ; b = ph_a or ph_b
        move    y:<Y_TMP9,y0               ; Current saw increment
        do      #$10,ow9_nv_end
        add     y0,b
        move    b1,x0                      ; Rising naive saw in [-1.0, +1.0)
        move    y:(r1),a
        mac     x0,x1,a                    ; += 0.25 * naive
        move    a,y:(r1)+
ow9_nv_end:
        move    b1,x:(r0)+                 ; Commit phase, advance r0 -> ph_b (LA_outer-2!)
        move    y:<Y_TMP8,x0               ; LA_outer-1
        move    x0,y:<Y_TMP9               ; Load inc_b for pass 1 (LA_outer)
ow9_nv_outer:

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
        move    #<$40,x1                   ; +0.5
        move    #<$c0,y1                   ; -0.5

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
        move    #<$40,x1                   ; Restore +0.5 fold threshold (clobbered by fz_sat)
        move    a,x:(r3)+
ow10_end:
        rts

; (owf_fold_1 relocated to IVT Pocket 2 in fx_eq.inc!)

; =============================================================================
; Wave 11: Thru-Zero Linear FM (2-Op Self-Contained TZFM, DO #16, hoisted index)
; =============================================================================
osc_w11_tzfm:
        move    y1,b
        asr     b
        add     #>$400000,b                ; index I in [0.05..0.95] (ONCE!)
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
        move    #<$60,y0                   ; 0.75 Q23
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
        move    x0,y:<Y_LFO3_DLY        ; Stage 6 Global LFO 3 instant full-scale (1.0)

        ; 2. Copy 7 asymmetric JP-8000 Supersaw detune ratios (P -> Y_SS_RATIOS)
        ;    and 5 TPT EQ constants (P -> X_EQ_CONSTS)
        move    #>p_ss_ratios,r0
        move    #>Y_SS_RATIOS,r4
        do      #$07,bio_ss_rat_end
        movem   p:(r0)+,x0
        move    x0,y:(r4)+
bio_ss_rat_end:
        move    #<p_eq_consts,r1
        move    #>X_EQ_CONSTS,r2
        do      #$05,bio_eq_end
        movem   p:(r1)+,x0
        move    x0,x:(r2)+
bio_eq_end:

        ; 3. Initialize staggered deterministic 7-Saw Supersaw phases (X_SS_PH_BASE),
        ;    FatSaw 180-deg phase pairs, safe ptrs & LFO delay=1.0
        move    #>X_VSTATE_BASE,r5
        move    #<X_VSTATE_STRIDE,n5
        move    #<Y_VOICE_BASE,r4
        move    #<Y_VOICE_STRIDE,n4
        move    #>X_SS_PH_BASE,r0          ; Linear walk: 8 voices x 16 words ($2210..$228F)
        move    #<$09,n0                   ; Advance +$07 (HPF1) + 9 -> next voice +$10!
        move    #>$51eb85,x1               ; Non-uniform quadratic stagger delta (0.320 cyc)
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
        ; Non-uniform 7-saw phases [0.00, 0.07, 0.46, 0.17, 0.20, 0.55, 0.22] cyc:
        ; avoids uniform 1/7 cancellation and stacks +1.3 dB at true 0.00% unison!
        clr     a
        clr     b
        move    #>$11eb85,b1               ; Initial stagger step (0.070 cyc)
        do      #$07,bio_ss_ph_s_end
        move    a1,x:(r0+$08)              ; Osc 2 PH[s]
        move    a1,x:(r0)+                 ; Osc 1 PH[s]
        add     b,a
        add     x1,b
bio_ss_ph_s_end:
        move    (r0)+n0                    ; Skip HPF1/Osc2/HPF2 (already 0 from hw_init)
        ; Stagger Osc 1/2/3 Fat Saw phase B by 180 deg (phase A already 0 from hw_init!)
        move    #<$80,x0
        move    x0,x:(r5+VS_FS1_PH1)
        move    x0,x:(r5+VS_FS2_PH1)
        move    x0,x:(r5+VS_FS3_PH1)
        move    (r5)+n5
bio_ss_ph_v_end:

        ; 4. Procedurally generate shared 8-band Clean Saw Mipmap (X:$1400..$1BFF)
        ;    Shared by Wave 8 (Supersaw5) & Wave 9 (Virus Fat Saw) -> frees X:$2200..$29FF!
        move    #>X_MIP_CLEAN,r6
        jsr     <boot_gen_saw_8bands

        ; 6. Procedurally generate 5x4 Intense Spectral Wavetables in External SRAM (Option W2)
        move    #>p_wt_recipes,r1
        move    #>X_WT_BASE,r6
        movec   #>$0003ff,m2               ; Modulo 1024 on X_SINE_LUT
        do      #$14,bio_wt_frame_end
        jsr     <bio_clr_256
bio_wt_harm_loop:
        movem   p:(r1)+,a
        move    a1,b1
        lsr     #$10,a
        tst     a
        jeq     <bio_wt_frame_done         ; k == 0 -> terminator! b1 = post-pass mode (0..3)
        lsl     #$02,a
        move    a1,n2
        lsl     #$08,b
        move    b1,x0
        move    r6,r0
        move    #>X_SINE_LUT,r2
        do      #$100,bio_wt_add_end
        move    x:(r0),a
        move    x:(r2)+n2,y0
        mac     x0,y0,a
        mac     x0,y0,a
        move    a,x:(r0)+
bio_wt_add_end:
        jmp     <bio_wt_harm_loop
bio_wt_frame_done:
        jsr     <bio_wt_post_sub           ; Boot-only post-pass (0=plain,1=fold,2=FOF sync,3=growl); r0=r6+$100
        jsr     <hi08_poll                 ; Keep H8S boot poll responsive (LA - 3!)
        nop                                ; LA - 2 (DSP56367 DO-loop JSR/JEQ rule)
        nop                                ; LA - 1
        move    r0,r6                      ; LA (r0 already == r6 + $100!)
bio_wt_frame_end:
        movec   m0,m2
        rts

; Boot-only wavetable post-pass (Option W2; preserves r1, r6, m2; exits with r0 == r6 + $100)
; Input: b1 = mode (0=none, 1=3x fold+sat, 2=FOF sync window+DC, 3=asymmetric growl+DC)
bio_wt_post_sub:
        clr     a
        move    b1,a1
        tst     a
        jeq     <bwp_ret
        move    r6,r0
        move    a1,y:<Y_TMP9
        cmp     #$01,a
        jne     <bwp_m23
        ; Mode 1: 3x drive -> 2x owf_fold_1 -> 0.5*fz_sat(2*a) (exact ±0.50, 0 DC!)
        move    #<$40,x1                   ; +0.5 fold rail
        move    #<$c0,y1                   ; -0.5 fold rail
        do      #$100,bwp_m1_end
        move    x:(r0),a
        move    a,x0
        asl     a
        add     x0,a                       ; 3*a (56-bit!)
        jsr     <owf_fold_1
        jsr     <owf_fold_1
        asl     a
        jsr     <fz_sat                    ; <= LA - 3
        asr     a                          ; LA - 2: ±0.50 Q23!
        move    #<$40,x1                   ; LA - 1: restore +0.5 fold rail
        move    a,x:(r0)+                  ; LA
bwp_m1_end:
        rts
bwp_m23:
        ; Shared Mode 2 (FOF sync window) & Mode 3 (asymmetric growl) loop + exact DC removal!
        clr     b                          ; b = sum(v >> 1) for exact DC removal
        move    #>$7fffff,y0               ; Mode 2 window w = 1.0 -> 0.0
        do      #$100,bwp_m23_end
        move    x:(r0),a
        jset    #$00,y:<Y_TMP9,bwp_do3     ; Mode 3 (bit 0 = 1)?
        ; Mode 2: Hard-Sync / FOF Formant Window (1 - i/256)
        move    a,x0
        mpy     x0,y0,a
        move    a,x1
        move    y0,a
        sub     #>$008000,a                ; w -= 1/256
        move    a,y0
        move    x1,a
        jmp     <bwp_m23_nx
bwp_do3:
        ; Mode 3: Asymmetric Vowel/Monster Growl: fz_sat(2*x + |x|) >> 1
        abs     a
        move    x:(r0),x0
        add     x0,a
        add     x0,a
        jsr     <fz_sat                    ; Preserves b!
        asr     a
bwp_m23_nx:
        move    a,x:(r0)+                  ; LA - 2 (legal DO jump target, zero NOPs!)
        asr     a                          ; LA - 1
        add     a,b                        ; LA
bwp_m23_end:
        asr     #$07,b,b                   ; dc = sum(v >> 1) >> 7 == exact mean
        move    b,x0
        move    r6,r0
        nop
        do      #$100,bwp_dc_end
        move    x:(r0),a
        sub     x0,a
        move    a,x:(r0)+
bwp_dc_end:
bwp_ret:
        rts

; (bio_clr_256 relocated to IVT Pocket 1 in main.asm!)

; -----------------------------------------------------------------------------
; Procedural 8-Band Octave Sawtooth Mipmap Generator (256 samples/band)
; Rising polarity (-sum sin(k*x)/k), H1 = 1/pi = 0.3183 (exact match to ±0.5
; PolyBLEP & low-register naive saws!), Flat-Top (Top-20%) taper:
;   - w = 1.0 (completely flat!) for k <= 0.80 * nh (full 6..20 kHz shimmer!)
;   - w = 1 - (5*(u - 0.80))^2 smooth C1 roll-off on top 20% down to 0 at nh.
; -----------------------------------------------------------------------------
boot_gen_saw_8bands:
        move    #<$80,r0
        move    r0,y:<Y_TMP5               ; Band harmonics: 127, 64, 32, 16, 8, 4, 2, 1
        move    #<$10,r0
        move    r0,y:<Y_TMP6               ; Window shift: 16..23 -> exact 1/nh taper!
        movec   #>$0003ff,m2

        do      #$08,bgs_band_end
        jsr     <bio_clr_256
        move    y:<Y_TMP5,a
        btst    #$07,a1
        jcc     <bgs_nh_ok
        sub     #$01,a
bgs_nh_ok:
        move    a1,y:<Y_TMP7
        move    #<$01,r0
        move    r0,y:<Y_TMP8

bgs_k_loop:
        move    y:<Y_TMP8,a
        move    y:<Y_TMP7,b
        cmp     b,a
        jgt     <bgs_band_done

        ; a = (2/pi) / k via shared vc_div_q23(1, k) * (2/pi) (x 0.5 Sine LUT = (1/pi)/k!)
        move    #>$000001,b
        jsr     <vc_div_q23             ; a = 1 / k in Q23 (preserves r6, Y_TMP5..8!)
        move    a,x0
        move    #>$517cc1,y0            ; 2 / pi = 0.6366198 Q23
        mpy     x0,y0,a

        ; Flat-Top (Top-20%) taper: w = 1.0 for u <= 0.80 ($666666),
        ; smooth C1 roll-off w = 1 - (5*(u - 0.80))^2 on top 20% (0.80 < u < 1.0)!
        move    a,x0                       ; x0 = (2/pi) / k (preserved if flat!)
        move    y:<Y_TMP8,b                ; k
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
        move    a,x0                       ; x0 = tapered harmonic weight
bgs_flat_top:

        move    r6,r0
        move    #>X_SINE_LUT,r2
        move    y:<Y_TMP8,a
        lsl     #$02,a
        move    a1,n2
        do      #$100,bgs_inner_end
        move    x:(r0),a
        move    x:(r2)+n2,y0
        mac     -x0,y0,a                   ; Rising saw polarity (-sin(k*x)/k)!
        move    a,x:(r0)+
bgs_inner_end:
        move    y:<Y_TMP8,a
        add     #$01,a
        move    a1,y:<Y_TMP8
        jmp     <bgs_k_loop

bgs_band_done:
        jsr     <hi08_poll                 ; Keep H8S boot poll responsive (~200 us)
        move    r0,r6                      ; r0 already == r6 + $100 from inner DO #$100!
        move    y:<Y_TMP5,a
        lsr     a
        move    a1,y:<Y_TMP5
        move    y:<Y_TMP6,a
        add     #$01,a
        move    a1,y:<Y_TMP6
bgs_band_end:
        movec   m0,m2
        rts
