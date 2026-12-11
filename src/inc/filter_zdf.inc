; =============================================================================
; Stage 3: Block-Based ZDF Nonlinear Filter (src/inc/filter_zdf.inc)
; =============================================================================
; In-place DO #$10 filter pass on Y_VOICE_MIX[16] for voice r5 (X_VSTATE_BASE+v*$40).
;   - 24 dB Roland/Prophet Resonance-Compensated 4-Pole ZDF Ladder (LP/BP/HP)
;     * Fast linear path when Overdrive == 0 && Resonance < 0.78
;     * Soft-clipped input & feedback warmth when Overdrive > 0 or high Q
;     * Per-sample G ramp (VS_FILT_CUR/STEP) + block-hoisted inv_den
;   - 12 dB Cytomic TPT ZDF State-Variable Filter (LP/BP/HP)
;     * Pure Q23 hoisted a1, a2, a3 (zero overflow up to ~20 kHz!)
;     * Fast linear path vs soft-clipped feedback nonlinear path
; =============================================================================

filter_zdf_block:
        move    x:(r5+VS_FILT_MODE),x0
        move    x0,y:<Y_TMP3            ; b0..1=Type(0LP/1BP/2HP), b2=12dB, b3=NL
        move    #>Y_VOICE_MIX,r4
        move    #>X_OSC_BUF,r0          ; Signed 24-bit scratch (u0/lp1..3 or v3/v1/v2)
        jset    #$02,y:<Y_TMP3,fz_12db_entry

        ; =====================================================================
        ; 24 dB ROLAND / PROPHET 4-POLE ZDF LADDER (DO #$10 on Y_VOICE_MIX)
        ; =====================================================================
        move    x:(r5+VS_FILT_CUR),x0
        move    x0,y:<Y_TMP0            ; Running G = g / (1 + g)
        ; Copy s1..s4 (VS_FILT_S1..S4) -> zero-page Y_TMP6..Y_TMP9
        move    r5,a
        add     #>VS_FILT_S1,a
        move    a1,r1
        move    #>Y_TMP6,r2
        nop
        nop
        do      #$04,fz_ld_s
        move    x:(r1)+,x0
        move    x0,y:(r2)+
fz_ld_s:

        do      #$10,fz_24_end
        ; 1. Ramp G by VS_FILT_STEP (0 when static!)
        move    y:<Y_TMP0,a
        move    x:(r5+VS_FILT_STEP),x0
        add     x0,a
        move    a,y:<Y_TMP0
        move    a,y1                    ; y1 = current G (in [0.002, 0.80])

        ; 2. Input gain: pre-multiplied (Q-Normalize * Roland/Prophet comp) << 1
        move    y:(r4),x0
        move    x:(r5+VS_FILT_COMP),y0
        mpy     x0,y0,a
        asl     a
        jclr    #$03,y:<Y_TMP3,fz_24_fb
        jsr     <fz_nl_drive
fz_24_fb:
        move    a,y:<Y_TMP1             ; Save compensated input x_in

        ; 3. ZDF 4-pole feedback sum S = G*(G*(G*s1 + s2) + s3) + s4 (3 MACs!)
        move    y:<Y_TMP6,x0            ; s1
        move    y:<Y_TMP7,a             ; s2
        mac     x0,y1,a
        move    a,x0
        move    y:<Y_TMP8,a             ; s3
        mac     x0,y1,a
        move    a,x0
        move    y:<Y_TMP9,a             ; s4
        mac     x0,y1,a                 ; S

        ; u = (x_in - 4 * k_q21 * S) * inv_den
        move    a,x0
        move    x:(r5+VS_FILT_K),y0     ; k / 4
        mpy     x0,y0,b
        asl     #$02,b,b                ; k * S
        move    y:<Y_TMP1,a             ; x_in
        sub     b,a
        move    a,x0
        move    x:(r5+VS_FILT_DEN),y0   ; Hoisted 1 / (1 + k * G^4)
        mpy     x0,y0,a                 ; u0
        jclr    #$03,y:<Y_TMP3,fz_24_st1
        jsr     <fz_sat                 ; Nonlinear feedback saturation

fz_24_st1:
        move    #>X_OSC_BUF,r0
        move    #>Y_TMP6,r2
        move    a,x:(r0)+               ; X_OSC_BUF[0] = u0
        ; 4. Cascade 4 Trapezoidal TPT 1-Pole Integrators via compact DO #$04!
        ;    Writes lp1..lp4 into X_OSC_BUF[1..4], updates s1..s4 in Y_TMP6..9
        do      #$04,fz_4p_end
        move    y:(r2),b                ; s_j
        sub     b,a                     ; u - s_j
        move    a,x0
        mpy     x0,y1,a                 ; v_j = (u - s_j) * G
        add     b,a                     ; lp_j = v_j + s_j
        move    a,x1                    ; Save lp_j
        asl     a
        sub     b,a                     ; s_j_new = 2*lp_j - s_j
        move    a,y:(r2)+
        tfr     x1,a                    ; Feed lp_j -> next stage
        move    x1,x:(r0)+              ; X_OSC_BUF[1..4] = lp1..lp4
fz_4p_end:

        ; 5. Select 24 dB Filter Type (0=LP, 1=BP, 2=HP)
        move    #>X_OSC_BUF,r0
        move    y:<Y_TMP3,b
        and     #$03,b
        jeq     <fz_24_st               ; 0=LP: a ALREADY holds lp4!
        cmp     #$01,b
        jeq     <fz_24_bp
        ; 24 dB HP: (0.25*u0 - lp1 + 1.5*lp2 - lp3 + 0.25*lp4) << 2
        move    x:(r0)+,a               ; u0
        asr     #$02,a,a
        move    x:(r0)+,b               ; lp1
        sub     b,a
        move    x:(r0)+,b               ; lp2
        add     b,a
        asr     b
        add     b,a
        move    x:(r0)+,b               ; lp3
        sub     b,a
        move    x:(r0),b                ; lp4
        asr     #$02,b,b
        add     b,a
        asl     #$02,a,a
        jmp     <fz_24_st
fz_24_bp:
        ; 24 dB BP (12/12 dB): (lp2 - 2*lp3 + lp4) << 1
        move    x:(r0+$02),a            ; lp2
        move    x:(r0+$03),b            ; lp3
        sub     b,a
        sub     b,a
        add     x1,a                    ; + lp4
        asl     a
fz_24_st:
        nop                             ; Keep target <= LA-2!
        move    a,y:(r4)+
        nop
fz_24_end:
        ; Commit final G & s1..s4 back to X_VSTATE
        move    y:<Y_TMP0,x0
        move    x0,x:(r5+VS_FILT_CUR)
        move    r5,a
        add     #>VS_FILT_S1,a
        move    a1,r1
        move    #>Y_TMP6,r2
        nop
        nop
        do      #$04,fz_st_s
        move    y:(r2)+,x0
        move    x0,x:(r1)+
fz_st_s:
        rts

        ; =====================================================================
        ; 12 dB CYTOMIC TPT ZDF STATE-VARIABLE FILTER (DO #$10 on Y_VOICE_MIX)
        ; =====================================================================
fz_12db_entry:
        move    x:(r5+VS_FILT_S1),x0
        move    x0,y:<Y_TMP6            ; ic1eq
        move    x:(r5+VS_FILT_S2),x0
        move    x0,y:<Y_TMP7            ; ic2eq
        move    x:(r5+VS_FILT_G1),x0
        move    x0,y:<Y_TMP0            ; a1 = 1 / (1 + g*(g + 2R))
        move    x:(r5+VS_FILT_DEN),x0
        move    x0,y:<Y_TMP1            ; a2 = g * a1
        move    x:(r5+VS_FILT_COMP),x0
        move    x0,y:<Y_TMP2            ; a3 = g * a2
        nop

        do      #$10,fz_12_end
        move    y:(r4),x0
        move    x:(r5+VS_FILT_GAIN),y0  ; Q-Normalize
        mpy     x0,y0,a
        jclr    #$03,y:<Y_TMP3,fz_12_core
        jsr     <fz_nl_drive
fz_12_core:
        move    a,y:<Y_TMP8             ; Save x_in for HP tap
        ; v3 = x_in - ic2eq
        move    y:<Y_TMP7,b             ; ic2eq
        sub     b,a
        move    a,x1
        move    x1,x:(r0+$00)           ; Save v3

        ; v1 = a1 * ic1eq + a2 * v3 (Band-Pass)
        move    y:<Y_TMP6,x0            ; ic1eq
        move    y:<Y_TMP0,y0            ; a1
        mpy     x0,y0,a
        move    y:<Y_TMP1,y1            ; a2
        mac     x1,y1,a
        jclr    #$03,y:<Y_TMP3,fz_12_v1_ok
        ; Unity-gain cubic limiter: v1 = v1 - 0.25*v1^3 (zero DC latch, smooth self-osc!)
        move    a,x0
        mpy     x0,x0,b
        move    b,x1
        mpy     x1,x0,b
        asr     #$02,b,b
        sub     b,a
fz_12_v1_ok:
        move    a,x:(r0+$01)            ; Save v1 (BP)

        ; v2 = ic2eq + a2 * ic1eq + a3 * v3 (Low-Pass)
        move    y:<Y_TMP7,a             ; ic2eq
        move    y:<Y_TMP6,x0            ; ic1eq
        mac     x0,y1,a                 ; + a2 * ic1eq
        move    x:(r0+$00),x1           ; Reload v3
        move    y:<Y_TMP2,y0            ; a3
        mac     x1,y0,a                 ; + a3 * v3
        move    a,x:(r0+$02)            ; Save v2 (LP)

        ; Update states: ic1eq = 2*v1 - ic1eq, ic2eq = 2*v2 - ic2eq
        move    x:(r0+$01),a
        asl     a
        sub     x0,a
        move    a,y:<Y_TMP6
        move    x:(r0+$02),a
        asl     a
        move    y:<Y_TMP7,b
        sub     b,a
        move    a,y:<Y_TMP7

        ; Select 12 dB Filter Type (0=LP, 1=BP, 2=HP)
        move    y:<Y_TMP3,b
        and     #$03,b
        jeq     <fz_12_lp
        cmp     #$01,b
        jeq     <fz_12_bp
        ; 12 dB HP: x_in - (2R)*v1 - v2 (VS_FILT_K = 2R/4 -> <<2)
        move    x:(r0+$01),x0
        move    x:(r5+VS_FILT_K),y0
        mpy     x0,y0,b
        asl     #$02,b,b
        move    y:<Y_TMP8,a
        sub     b,a
        move    x:(r0+$02),b
        sub     b,a
        jmp     <fz_12_st
fz_12_bp:
        move    x:(r0+$01),a
        jmp     <fz_12_st
fz_12_lp:
        move    x:(r0+$02),a
fz_12_st:
        nop                             ; Keep target <= LA-2!
        move    a,y:(r4)+
        nop
fz_12_end:
        ; Commit ic1eq, ic2eq, and advance smoothed VS_FILT_CUR
        move    y:<Y_TMP6,x0
        move    x0,x:(r5+VS_FILT_S1)
        move    y:<Y_TMP7,x0
        move    x0,x:(r5+VS_FILT_S2)
        move    x:(r5+VS_FILT_STEP),a
        asl     #$04,a,a
        move    x:(r5+VS_FILT_CUR),x0
        add     x0,a
        move    a,x:(r5+VS_FILT_CUR)
        rts

; -----------------------------------------------------------------------------
; Shared Progressive Nonlinear Overdrive (1x -> 8x drive) + Cubic Saturation
; + Proportional Post-Saturation Level Compensation (prevents huge volume jumps!)
; -----------------------------------------------------------------------------
fz_nl_drive:
        move    x:(r5+VS_FILT_DRIVE),b
        tst     b
        jeq     <fz_ip_ret
        ; Progressive pre-drive: a = in * (1 + 9 * drive) [1x .. 10x across knob!]
        ; Accounting for ~0.125 single-osc headroom, 10x drives fz_sat into thick saturation!
        move    b,x0                    ; drive (0..1)
        move    a,y0                    ; in
        mpy     x0,y0,b                 ; b = drive * in
        move    b,x1
        asl     #$03,b,b                ; 8 * drive * in
        add     x1,b                    ; 9 * drive * in
        add     b,a                     ; (1 + 9*drive) * in (hw saturated!)
        jsr     <fz_sat                 ; Cubic soft-clip saturation
        ; Proportional post-saturation compensation: a *= (1 - 0.78 * drive)
        ; Keeps perceived loudness musical (+0..+4.7 dB) while adding progressive grit!
        move    x:(r5+VS_FILT_DRIVE),x0
        move    #>$63d70a,y0            ; 0.78 Q23
        mpy     x0,y0,b                 ; 0.78 * drive
        move    b,x0
        move    a,y0
        mac     -x0,y0,a                ; a * (1 - 0.78 * drive)
        rts

; -----------------------------------------------------------------------------
; Shared 5-Cycle Cubic Soft-Clipper: a = 1.5*a - 0.5*a^3 (tanh warmth)
; Used by filter_zdf.inc AND audio_io.inc master bus limiter!
; Preserves y1, r0, r1, r2, r4, r5!
; -----------------------------------------------------------------------------
fz_sat:
        move    a,x0
        mpy     x0,x0,a                 ; x^2
        move    a,x1
        mpy     -x1,x0,a                ; -x^3
        asr     a                       ; -0.5 * x^3
        move    #>$600000,y0            ; 0.75 Q23
        mac     x0,y0,a
        mac     x0,y0,a                 ; 1.5*x - 0.5*x^3
fz_ip_ret:
        rts
