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
        jset    #$04,x0,fz_byp_seed     ; Wide-open LP bypass (fc=127, res=0, drv=0)!
        move    x0,y:<Y_TMP3            ; b0..1=Type(0LP/1BP/2HP), b2=12dB, b3=NL
        move    x:<X_P_VMIX,r4
        move    x:<X_P_OSCBUF,r0        ; Signed 24-bit scratch (u0/lp1..3 or v3/v1/v2)
        jset    #$02,y:<Y_TMP3,fz_12db_entry

        ; =====================================================================
        ; 24 dB ROLAND / PROPHET 4-POLE ZDF LADDER (DO #$10 on Y_VOICE_MIX)
        ; =====================================================================
        move    x:(r5+VS_FILT_CUR),x0
        move    x0,y:<Y_TMP0            ; Running G = g / (1 + g)
        move    x:(r5+VS_FILT_STEP),x0
        move    x0,y:<Y_TMP2            ; Hoisted G step (1-cycle inside loop)
        move    x:(r5+VS_FILT_K),x0
        move    x0,y:<Y_TMP5            ; Hoisted k/4 (1-cycle inside loop)
        ; Copy s1..s4 (VS_FILT_S1..S4) -> zero-page Y_TMP6..Y_TMP9
        move    r5,a
        add     #<VS_FILT_S1,a
        move    a1,r1
        move    #<Y_TMP6,r2
        move    #<$04,n2                ; Stride to rewind r2 -> Y_TMP6 in 1 cyc
        move    #<$05,n0                ; Stride to rewind r0 -> X_OSC_BUF in 1 cyc
        do      #$04,fz_ld_s
        move    x:(r1)+,x0
        move    x0,y:(r2)+
fz_ld_s:
        move    (r2)-n2                 ; r2 = Y_TMP6
        jset    #$09,y:<Y_TMP3,fz_phaser_loop ; Type 4: Per-Voice 4-Stage Phaser (shares ld/st!)

        do      #$20,fz_24_end
        ; 1. Ramp G by hoisted Y_TMP2 (0 when static!)
        move    y:<Y_TMP0,a
        move    y:<Y_TMP2,x0
        add     x0,a
        move    a,y:<Y_TMP0
        move    a,y1                    ; y1 = current G (in [0.002, 0.80])

        ; 2. Input gain: pre-multiplied (Q-Normalize * Analog comp / Digital flat * drive) << 1
        move    y:(r4),x0
        move    x:(r5+VS_FILT_COMP),y0
        mpy     x0,y0,a
        asl     a
        jclr    #$08,y:<Y_TMP3,fz_24_x_ok
        jsr     <fz_od_shape            ; Pre-filter Hard / Digital Wrap / Digital-Model Tube (preserves y1,r0,r2,r4,r5)
fz_24_x_ok:
        move    a,y:<Y_TMP1             ; Save driven input x_in

        ; 3. Exact ZDF 4-pole feedback sum (parallel MACs via r2=Y_TMP6..9):
        ;    lp4 = G^4*u + (1 - G) * (G^3*s1 + G^2*s2 + G*s3 + s4)
        move    y:(r2)+,x0              ; s1
        move    y:(r2)+,a               ; s2
        mac     x0,y1,a   y:(r2)+,b     ; a = G*s1 + s2; b = s3
        move    a,x0
        mac     x0,y1,b   y:(r2)+,a     ; b = G^2*s1 + G*s2 + s3; a = s4
        move    b,x0
        mac     x0,y1,a                 ; raw S = G^3*s1 + G^2*s2 + G*s3 + s4
        move    (r2)-n2                 ; rewind r2 -> Y_TMP6 (1 cyc!)
        move    a,x0
        move    x:<X_P_ONE,b            ; 1.0
        sub     y1,b                    ; 1 - G
        move    b,y0
        mpy     x0,y0,a                 ; S_exact = (1 - G) * S

        ; Solve u = 4 * (0.25*x_in - (k/4)*(S_exact - c*x_in)) * inv_den (Q21 headroom)
        ; Analog (b5==0): Roland/Prophet c = 0.50 bass comp -> DC gain (1 + 0.5*k)/(1 + k) (+9.6 dB @ k=4!)
        ; Digital (b5==1): flat uncompensated c = 0.00
        move    y:<Y_TMP1,b             ; b = x_in
        asr     b                       ; 0.5 * x_in
        jset    #$05,y:<Y_TMP3,fz_24_nc ; Digital skips bass comp
        sub     b,a                     ; a = S_exact - 0.5 * x_in (56-bit!)
fz_24_nc:
        move    a,x0                    ; S_adj
        move    y:<Y_TMP5,y0            ; Hoisted k / 4
        asr     b                       ; 0.25 * x_in (reuses b!)
        mac     -x0,y0,b                ; 0.25*x_in - (k/4)*S_adj
        move    b,x0
        move    x:(r5+VS_FILT_DEN),y0   ; Hoisted 1 / (1 + k * G^4)
        mpy     x0,y0,a
        asl     #$02,a,a                ; u0 = (x_in - k*S_adj) * inv_den!
        ; Single-point inlined unity-gain soft-clipper on feedback node u:
        jclr    #$03,y:<Y_TMP3,fz_24_st1
        move    a,x0
        mpy     x0,x0,b
        move    b,x1
        mpy     x1,x0,b
        asr     #$02,b,b
        sub     b,a

fz_24_st1:
        move    a,x:(r0)+               ; X_OSC_BUF[0] = u0 (r0 already = X_OSC_BUF!)
        ; 4. Cascade 4 Trapezoidal TPT 1-Pole Integrators via compact DO #$04!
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
        move    (r2)-n2                 ; rewind r2 -> Y_TMP6
        move    (r0)-n0                 ; rewind r0 -> X_OSC_BUF

        ; 5. Select 24 dB Filter Type (0=LP, 1=BP, 2=HP)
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
        move    x:(r0)+,b               ; lp4 (total 5 post-inc -> rewind via -n0!)
        asr     #$02,b,b
        add     b,a
        asl     #$02,a,a
        move    (r0)-n0                 ; rewind r0 -> X_OSC_BUF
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
        move    a,y:(r4)+               ; Store output sample (target <= LA-2!)
        nop
        nop
fz_24_end:
fz_24_commit:
        ; Commit final G & s1..s4 back to X_VSTATE (shared by 24 dB Ladder & 4-Stage Phaser!)
        move    y:<Y_TMP0,x0
        move    x0,x:(r5+VS_FILT_CUR)
        move    r5,a
        add     #<VS_FILT_S1,a
        move    a1,r1
        nop
        nop
        do      #$04,fz_st_s
        move    y:(r2)+,x0
        move    x0,x:(r1)+
fz_st_s:
fz_bypass_rts:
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

        do      #$20,fz_12_end
        move    y:(r4),x0
        move    x:(r5+VS_FILT_GAIN),y0  ; Q-Normalize * moderate drive
        mpy     x0,y0,a
        jclr    #$08,y:<Y_TMP3,fz_12_x_ok
        jsr     <fz_od_shape            ; Pre-filter Hard / Digital Wrap / Digital-Model Tube
fz_12_x_ok:
        move    a,y:<Y_TMP8             ; Save x_in for HP/Notch tap
        ; v3 = x_in - ic2eq
        move    y:<Y_TMP7,b             ; ic2eq
        sub     b,a
        move    a,x1                    ; x1 = v3
        move    x1,y:<Y_TMP9            ; Save v3 (1-word zero-page, only needed if NL)

        ; v1 = a1 * ic1eq + a2 * v3 (Band-Pass)
        move    y:<Y_TMP6,x0            ; x0 = old ic1eq
        move    y:<Y_TMP0,y0            ; a1
        mpy     x0,y0,a
        move    y:<Y_TMP1,y1            ; y1 = a2
        mac     x1,y1,a
        jclr    #$03,y:<Y_TMP3,fz_12_v1_ok
        ; Unity-gain cubic limiter: v1 = v1 - 0.25*v1^3 (zero DC latch, smooth self-osc!)
        move    a,x0
        mpy     x0,x0,b
        move    b,x1
        mpy     x1,x0,b
        asr     #$02,b,b
        sub     b,a
        move    y:<Y_TMP6,x0            ; Restore old ic1eq
        move    y:<Y_TMP9,x1            ; Restore v3
fz_12_v1_ok:
        move    a,y:<Y_TMP5             ; Save v1 (BP, 1-word zero-page)
        asl     a                       ; 2 * v1 (computed directly from a!)
        sub     x0,a                    ; ic1eq_new = 2*v1 - old_ic1eq
        move    a,y:<Y_TMP6

        ; v2 = ic2eq + a2 * old_ic1eq + a3 * v3 (Low-Pass; x0=old_ic1eq, y1=a2, x1=v3!)
        move    y:<Y_TMP7,a             ; old ic2eq
        tfr     a,b                     ; b = old ic2eq
        mac     x0,y1,a                 ; + a2 * old_ic1eq
        move    y:<Y_TMP2,y0            ; a3
        mac     x1,y0,a                 ; a = v2 (LP)
        move    a,x0                    ; x0 = v2 (LP)
        asl     a                       ; 2 * v2 (computed directly from a!)
        sub     b,a                     ; ic2eq_new = 2*v2 - old_ic2eq
        move    a,y:<Y_TMP7

        ; Select 12 dB Filter Type (0=LP, 1=BP, 2=HP)
        move    y:<Y_TMP3,b
        and     #$03,b
        tfr     x0,a                    ; Default: a = v2 (LP)!
        jeq     <fz_12_st
        cmp     #$01,b
        jne     <fz_12_hp
        move    y:<Y_TMP5,a             ; 1=BP: a = v1
        jmp     <fz_12_st
fz_12_hp:
        ; 12 dB Notch (Type 3) = x_in - (2R)*v1 (== LP + HP, exact zero-phase Cytomic TPT!)
        ; 12 dB HP    (Type 2) = x_in - (2R)*v1 - v2 (VS_FILT_K = 2R/4 -> <<2)
        move    y:<Y_TMP5,x1            ; v1
        move    x:(r5+VS_FILT_K),y0
        mpy     x1,y0,b
        asl     #$02,b,b
        move    y:<Y_TMP8,a             ; x_in
        sub     b,a                     ; Exact 12 dB Notch!
        jset    #$00,y:<Y_TMP3,fz_12_st ; Type 3 (b0=1) -> Notch done!
        sub     x0,a                    ; Type 2 (b0=0) -> - v2 (still in x0!)
fz_12_st:
        move    a,y:(r4)+               ; Store output sample (target <= LA-2!)
        nop
        nop
fz_12_end:
        ; Commit ic1eq, ic2eq, and advance smoothed VS_FILT_CUR
        move    y:<Y_TMP6,x0
        move    x0,x:(r5+VS_FILT_S1)
        move    y:<Y_TMP7,x0
        move    x0,x:(r5+VS_FILT_S2)
        move    x:(r5+VS_FILT_STEP),a
        asl     #$05,a,a
        move    x:(r5+VS_FILT_CUR),x0
        add     x0,a
        move    a,x:(r5+VS_FILT_CUR)
        rts

        ; Branchless DC-equilibrium state seeding during Wide-Open LP Bypass:
        ;   24 dB Ladder: s1..s4 = Y_VOICE_MIX[31]
        ;   12 dB SVF   : s1 (ic1eq BP) = 0, s2 (ic2eq LP) = Y_VOICE_MIX[31]
        ; Prevents single-sample zero-drop pops whenever Bypass transitions 1 -> 0!
fz_byp_seed:
        move    r5,a
        add     #<VS_FILT_S1,a
        move    a1,r1
        move    y:>Y_VOICE_MIX+$1f,y0   ; Last audio sample x[31] (preserves x0 = VS_FILT_MODE)
        btst    #$02,x0                 ; C = 1 if 12 dB SVF, 0 if 24 dB Ladder
        tfr     y0,a                    ; 24 dB default: s1 = x[15]
        clr     a       ifcs            ; 12 dB SVF: ic1eq (BP) = 0
        move    a,x:(r1)+               ; s1
        rep     #$03
        move    y0,x:(r1)+              ; s2..s4 = x[15]
        rts

        ; Shared Pre-Filter Overdrive Shaper (called ONLY when VS_FILT_MODE b8 == 1):
        ;   b6..7 = 01: Hard Rail Clamp (±0.375), 10: Digital Integer Wrap-Around (±0.50),
        ;   11: Tube Cubic Soft-Clip (fz_sat, for Digital Model + Tube OD).
        ; Preserves y1, r0, r2, r4, r5! Runs outside ZDF feedback loop -> 100% stable!
fz_od_shape:
        move    a,x0
        move    x:(r5+VS_FILT_DRIVE),y0 ; Progressive 56-bit extra drive (1x..3x, 0 jump @ drv=0)
        mac     x0,y0,a
        mac     x0,y0,a
        jclr    #$06,y:<Y_TMP3,fz_od_wrap ; b6=0,b7=1 -> Digital Wrap!
        jset    #$07,y:<Y_TMP3,fz_od_tube ; b6=1,b7=1 -> Digital Model Tube (level-matched ±0.50!)
        ; b6=1,b7=0 -> Tight symmetric hard rail clamp at ±0.375 (±$300000)
        move    #<$30,x0
        cmp     x0,a
        tfr     x0,a    ifgt
        move    #<$d0,x0
        cmp     x0,a
        tfr     x0,a    iflt
        rts
fz_od_tube:
        jsr     <fz_sat
        asr     a                       ; Match Analog+Tube ±0.50 headroom (0 dB jump Analog<->Digital!)
        rts
fz_od_wrap:
        ; b6=0,b7=1 -> True 24-bit integer-overflow wrap-around at ±0.50 (unity below threshold!)
        asl     a
        move    a1,a                    ; Raw 24-bit sign-extend (bypasses hardware limiter!)
        asr     a
        rts

        ; =====================================================================
        ; v1.7.0 Per-Voice 4-Stage TPT All-Pass Phaser (Type 4, DO #$20)
        ; Reuses VS_FILT_S1..S4 (Y_TMP6..9) + VS_FILT_DEN (ap4_prev), shares
        ; 24 dB Ladder prologue (fz_ld_s) & epilogue (fz_24_commit)!
        ; =====================================================================
fz_phaser_loop:
        do      #$20,fz_ph_end
        ; 1. Ramp G by hoisted Y_TMP2
        move    y:<Y_TMP0,a
        move    y:<Y_TMP2,x0
        add     x0,a
        move    a,y:<Y_TMP0
        move    a,y1                    ; y1 = current G in [0.002, 0.78]

        ; 2. Input gain + optional pre-filter Overdrive
        move    y:(r4),x0
        move    x:(r5+VS_FILT_COMP),y0
        mpy     x0,y0,a
        asl     a
        jclr    #$08,y:<Y_TMP3,fz_ph_x_ok
        jsr     <fz_od_shape
fz_ph_x_ok:
        move    a,y:<Y_TMP1             ; Save dry x_in

        ; 3. Feedback injection: u = x_in + fb * ap4_prev (+ Analog cubic warmth when b3==1)
        move    x:(r5+VS_FILT_DEN),x0   ; ap4_prev
        move    y:<Y_TMP5,y0            ; fb in [0, 0.85]
        mac     x0,y0,a
        jclr    #$03,y:<Y_TMP3,fz_ph_st1
        move    a,x0
        mpy     x0,x0,b
        move    b,x1
        mpy     x1,x0,b
        asr     #$02,b,b
        sub     b,a
fz_ph_st1:
        ; 4. Cascade 4 x 1st-Order TPT All-Pass stages (2 deep notches @ 0.414*fc & 2.414*fc!)
        do      #$04,fz_ap4_end
        move    a,x1                    ; Save stage input u
        move    y:(r2),b                ; s_j
        sub     b,a                     ; u - s_j
        move    a,x0
        mpy     x0,y1,a                 ; v = (u - s_j) * G
        add     b,a                     ; lp = v + s_j
        asl     a                       ; 2 * lp (56-bit)
        sub     b,a                     ; s_new = 2*lp - s_j
        move    a,y:(r2)+               ; Store s_new
        add     b,a                     ; Restore exact 2*lp
        sub     x1,a                    ; ap = 2*lp - u (unit-magnitude all-pass!)
fz_ap4_end:
        move    (r2)-n2                 ; Rewind r2 -> Y_TMP6
        move    a,x:(r5+VS_FILT_DEN)    ; Save ap4_prev for next sample's feedback

        ; 5. Classic 50/50 Phaser Mix: y = 0.5 * (x_in + ap4)
        move    y:<Y_TMP1,b
        add     b,a
        asr     a
        move    a,y:(r4)+
fz_ph_end:
        jmp     <fz_24_commit
