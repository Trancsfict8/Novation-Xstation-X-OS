; =============================================================================
; 16-Slot Voice Control Engine & Smoother (src/inc/voice_ctrl.inc)
; =============================================================================
; Runs at fs/16 (~3,000 Hz @ 48 kHz, 2,756 Hz @ 44.1 kHz) — exact stock H8S
; timing so ADSR times, LFO BPM sync, and Portamento speeds match 100%.
;
;   Slot 0..7 : Voice v = slot (Triggers, Portamento, Env1, Env2, LFO1/2,
;               Osc 1..3 Pitch/PW/Wave/Level)
;   Slot 8    : Global Pot & Mod Controller Smoother (X:$0021..$27 -> Y:$62..$68)
;   Slot 9..15: Reserved for Stage 4 FX control & LEDs
; =============================================================================

sched_tick:
        clr     a
        move    y:>Y_SCHED_CNT,a1
        move    a1,x0
        add     #$01,a
        move    a1,y:>Y_SCHED_CNT

        clr     a
        move    x0,a1
        and     #>$00000f,a
        cmp     #$08,a
        jlt     >sched_voice
        jeq     >sched_pots
        rts

; -----------------------------------------------------------------------------
; Slot 8: Global Hardware Pot & MIDI Mod Smoother (X:$0021..$27 -> Y:$62..$68)
; Uses stock deadband slew algorithm (P:$0444..$0453) scaled for fs/16 rate.
; -----------------------------------------------------------------------------
sched_pots:
        move    #>X_MAIN_VOL,r1
        move    #>Y_SM_MAIN_VOL,r4
        move    #>$004000,x1            ; ~170 ms full-scale slew @ 3 kHz (zipper-free)
        do      #$07,sched_pots_end
        move    x:(r1)+,x0      y:(r4),a
        sub     x0,a
        add     x1,a ifmi
        sub     x1,a ifpl
        cmpm    x1,a
        clr     a ifle
        add     x0,a
        nop
        move    a,y:(r4)+
        nop
sched_pots_end:
        rts

; -----------------------------------------------------------------------------
; Slots 0..7: Per-Voice Control Update (a1 = voice index v in 0..7)
; -----------------------------------------------------------------------------
sched_voice:
        move    a1,x0                   ; x0 = v (0..7)

        ; r0 = X_VOICE_BASE + v * $64
        move    #>$000064,y0
        mpy     x0,y0,b
        asr     b
        clr     a
        move    b0,a1
        add     #>X_VOICE_BASE,a
        move    a1,r0

        ; r4 = Y_VOICE_BASE + v * $15, r3 = r4 + VY_GATE_FLAGS
        move    #>$000015,y0
        mpy     x0,y0,b
        asr     b
        clr     a
        move    b0,a1
        add     #>Y_VOICE_BASE,a
        move    a1,r4
        add     #>VY_GATE_FLAGS,a
        move    a1,r3

        ; r5 = X_VSTATE_BASE + (v << 5)
        clr     b
        move    x0,b1
        lsl     #$05,b
        add     #>X_VSTATE_BASE,b
        move    b1,r5
        nop
        nop

        ; --- 1. Latch Note-On Trigger (VX_FLAGS bit 7) ---
        jclr    #$07,x:(r0),vc_no_trig
        bclr    #$07,x:(r0)
        move    x:(r0),a
        move    a1,y:(r3)               ; Latch Gate/Attack flags -> Y:$007E + v*$15

        ; Bit 6: load portamento start note into VY_PORTA_CUR (Y:$0085 + v*$15)
        jclr    #$06,a1,vc_chk_phrst
        move    x:(r0+VX_PORTA_START),x0
        move    x0,y:(r4+VY_PORTA_CUR)
vc_chk_phrst:
        ; Bits 15..8: oscillator phase start (0 = free-run, non-zero = reset phases)
        and     #>$00ff00,a
        jeq     >vc_no_trig
        lsl     #$08,a
        move    a1,x:(r5+VS_PH1)
        move    a1,x:(r5+VS_PH2)
        move    a1,x:(r5+VS_PH3)
vc_no_trig:

        ; --- 2. Portamento Update (Exact Stock Linear + Exp Glide) ---
        move    x:(r0+VX_PORTA_TGT),x0
        move    y:(r4+VY_PORTA_CUR),a
        sub     x0,a
        move    x:(r0+VX_PORTA_LIN),x1
        add     x1,a ifmi
        sub     x1,a ifpl
        cmpm    x1,a
        clr     a ifle
        move    x:(r0+VX_PORTA_EXP),y1
        move    a,x1
        add     x0,a
        mac     -y1,x1,a
        nop
        move    a,y:(r4+VY_PORTA_CUR)   ; H8S reads Y:$0085 + v*$15 for legato glide
        move    a,x0
        move    #>$555555,y0            ; 2/3: 12 semitones ($0C0000) -> 1 oct ($080000)
        mpy     y0,x0,b
        nop
        move    b,y:(r4+VY_PORTA_DELTA)

        ; --- 3. Amp Envelope (Env 1: Gate=bit3, Atk=bit0 -> Y:$0087 + v*$15) ---
        move    x:(r0+VX_ENV1_PEAK),y0
        move    y:(r4+VY_ENV1_LVL),a
        jclr    #$03,y:(r3),vc_env1_rel
        jset    #$00,y:(r3),vc_env1_atk
        ; Decay -> Sustain: a = peak*sus + (a - peak*sus) * (1 - dec)
        move    x:(r0+VX_ENV1_SUS),x0
        move    x:(r0+VX_ENV1_DEC),x1
        mac     -y0,x0,a
        nop
        move    a,y1
        mac     -y1,x1,a
        mac     y0,x0,a
        jmp     >vc_env1_store
vc_env1_rel:
        ; Release: a = a - a * rel (with denormal floor snap to exact 0)
        move    a,x0
        move    x:(r0+VX_ENV1_REL),y1
        mac     -x0,y1,a
        cmp     #>$000040,a
        jge     >vc_env1_store
        sub     #$01,a
        jmp     >vc_env1_store
vc_env1_atk:
        ; Attack: a = a + peak * atk (linear up to peak, then clear Atk bit 0)
        move    x:(r0+VX_ENV1_ATK),x0
        mac     y0,x0,a
        cmp     y0,a
        jmi     >vc_env1_store
        move    y0,a
        bclr    #$00,y:(r3)
vc_env1_store:
        tst     a
        clr     a ifmi
        move    a,y:(r4+VY_ENV1_LVL)    ; H8S reads Y:$0087 + v*$15 for voice stealing!

        ; Compute Voice Output Amp Target & 16-sample Linear Ramp Step
        move    a,x0
        move    x:(r0+VX_VOICE_LVL),y0
        mpy     y0,x0,a
        nop
        move    a,x:(r5+VS_AMP_TGT)
        move    x:(r5+VS_AMP_CUR),x0
        sub     x0,a
        asr     #$04,a,a
        move    a,x:(r5+VS_AMP_STEP)

        ; Snap completely silent voices to exact 0 so audio loop can fast-skip
        move    x:(r5+VS_AMP_TGT),a
        tst     a
        jne     >vc_env2
        move    x:(r5+VS_AMP_CUR),a
        cmp     #>$000020,a
        jge     >vc_env2
        clr     a
        move    a,x:(r5+VS_AMP_CUR)
        move    a,x:(r5+VS_AMP_STEP)

        ; --- 4. Mod Envelope (Env 2: Gate=bit4, Atk=bit1 -> Y:$0088 + v*$15) ---
vc_env2:
        move    x:(r0+VX_ENV2_PEAK),y0
        move    y:(r4+VY_ENV2_LVL),a
        jclr    #$04,y:(r3),vc_env2_rel
        jset    #$01,y:(r3),vc_env2_atk
        move    x:(r0+VX_ENV2_SUS),x0
        move    x:(r0+VX_ENV2_DEC),x1
        mac     -y0,x0,a
        nop
        move    a,y1
        mac     -y1,x1,a
        mac     y0,x0,a
        jmp     >vc_env2_store
vc_env2_rel:
        move    a,x0
        move    x:(r0+VX_ENV2_REL),y1
        mac     -x0,y1,a
        cmp     #>$000040,a
        jge     >vc_env2_store
        sub     #$01,a
        jmp     >vc_env2_store
vc_env2_atk:
        move    x:(r0+VX_ENV2_ATK),x0
        mac     y0,x0,a
        cmp     y0,a
        jmi     >vc_env2_store
        move    y0,a
        bclr    #$01,y:(r3)
vc_env2_store:
        tst     a
        clr     a ifmi
        move    a,y:(r4+VY_ENV2_LVL)

        ; --- 5. LFO 1 & LFO 2 (Free Rate + MIDI Tempo Sync -> Sine LUT) ---
        ; LFO 1
        clr     a
        move    x:(r0+VX_LFO1_RATE),a1
        move    x:(r0+VX_LFO1_SYNC),x0
        move    x:>X_TEMPO_RATE,y1
        mac     x0,y1,a
        clr     b
        move    y:(r4+VY_LFO1_PH),b1
        add     b,a
        move    a1,y:(r4+VY_LFO1_PH)
        clr     b
        move    x:(r0+VX_LFO1_PHOFF),b1
        add     b,a
        lsr     #$0e,a
        move    #>X_SINE_LUT,r2
        move    a1,n2
        nop
        nop
        move    x:(r2+n2),y0
        move    x:(r0+VX_LFO1_SCALE),x0
        mpy     y0,x0,a
        nop
        move    a,y:(r4+VY_LFO1_OUT)

        ; LFO 2
        clr     a
        move    x:(r0+VX_LFO2_RATE),a1
        move    x:(r0+VX_LFO2_SYNC),x0
        move    x:>X_TEMPO_RATE,y1
        mac     x0,y1,a
        clr     b
        move    y:(r4+VY_LFO2_PH),b1
        add     b,a
        move    a1,y:(r4+VY_LFO2_PH)
        clr     b
        move    x:(r0+VX_LFO2_PHOFF),b1
        add     b,a
        lsr     #$0e,a
        move    #>X_SINE_LUT,r2
        move    a1,n2
        nop
        nop
        move    x:(r2+n2),y0
        move    x:(r0+VX_LFO2_SCALE),x0
        mpy     y0,x0,a
        nop
        move    a,y:(r4+VY_LFO2_OUT)

        ; --- 6. Update Osc 1, Osc 2, Osc 3 (Wave, PW, Concert-Pitch Inc) ---
        move    r0,a
        add     #>VX_O1_WAVE,a
        move    a1,r1
        move    r5,r6
        move    r5,a
        add     #>VS_PW1,a
        move    a1,r7
        nop
        nop
        jsr     >vc_calc_osc            ; Osc 1 (r1 = +$03, r6 = +$00, r7 = VS_PW1)

        move    r0,a
        add     #>VX_O2_WAVE,a
        move    a1,r1
        move    r5,a
        add     #>VS_PH2,a
        move    a1,r6
        nop
        nop
        jsr     >vc_calc_osc            ; Osc 2 (r1 = +$0E, r6 = +$04, r7 = VS_PW2)

        move    r0,a
        add     #>VX_O3_WAVE,a
        move    a1,r1
        move    r5,a
        add     #>VS_PH3,a
        move    a1,r6
        nop
        nop
        jsr     >vc_calc_osc            ; Osc 3 (r1 = +$19, r6 = +$08, r7 = VS_PW3)

        ; --- 7. Copy Osc 1/2/3 Mixer Levels -> Hot State ---
        move    x:(r0+VX_MIX_O1),a
        tst     a
        clr     a ifmi
        move    a,x:(r5+VS_LVL1)

        move    x:(r0+VX_MIX_O2),a
        tst     a
        clr     a ifmi
        move    a,x:(r5+VS_LVL2)

        move    x:(r0+VX_MIX_O3),a
        tst     a
        clr     a ifmi
        move    a,x:(r5+VS_LVL3)

        rts

; -----------------------------------------------------------------------------
; Shared Oscillator Control Helper (Osc 1, 2, or 3)
; Inputs:  r1 = X-RAM Osc block (+0=Wave, +1=PW, +2=PW_Env2, +3=PW_LFO2,
;               +4=Pitch, +5=P_Env2, +6=P_LFO1, +7=P_MW, +8=P_AT, +9=P_BR, +$A=P_Lin)
;          r6 = X-RAM hot osc state (+0=PH, +1=INC, +2=WAVE, +3=LVL)
;          r7 = X-RAM PW destination (auto-incremented: VS_PW1 -> VS_PW2 -> VS_PW3)
;          r4 = Y-RAM voice state base
; -----------------------------------------------------------------------------
vc_calc_osc:
        ; Decode waveform index 0..16 from ($0400 + idx * 9) branchlessly
        move    x:(r1+$00),a
        sub     #>$000400,a
        clr     a ifmi
        move    a1,x0
        move    #>$0e38e4,y0            ; ceil(2^23 / 9) -> a1 == idx exact for 0..16
        mpy     x0,y0,a
        nop
        move    a1,x:(r6+$02)           ; VS_WAVE*

        ; Compute modulated PW = sat(2 * (PW + PW_Env2*Env2 + PW_LFO2*LFO2)) * 0.90
        move    x:(r1+$01),a
        move    x:(r1+$02),x0
        move    y:(r4+VY_ENV2_LVL),y0
        mac     x0,y0,a
        move    x:(r1+$03),x0
        move    y:(r4+VY_LFO2_OUT),y0
        mac     x0,y0,a
        asl     a
        move    a,x0                    ; Saturate to [-1.0, +1.0)
        move    #>$733333,y0            ; 0.90 Q23 -> 5%..95% PWM (never vanishes to DC)
        mpy     x0,y0,a
        nop
        move    a,x:(r7)+               ; Store to VS_PW1/2/3

        ; Compute modulated concert pitch ($080000 = 1 octave)
        move    x:(r1+$04),a            ; Base pitch (SR-compensated by H8S!)
        move    y:(r4+VY_PORTA_DELTA),y0
        add     y0,a
        move    x:(r1+$05),x0
        move    y:(r4+VY_ENV2_LVL),y0
        mac     x0,y0,a
        move    x:(r1+$06),x0
        move    y:(r4+VY_LFO1_OUT),y0
        mac     x0,y0,a
        move    x:(r1+$07),x0
        move    y:>Y_SM_MOD_WHEEL,y0
        mac     x0,y0,a
        move    x:(r1+$08),x0
        move    y:>Y_SM_AFTERTOUCH,y0
        mac     x0,y0,a
        move    x:(r1+$09),x0
        move    y:>Y_SM_BREATH,y0
        mac     x0,y0,a
        clr     a ifmi                  ; Clamp pitch >= 0

        ; Convert 16-octave pitch -> exact 24-bit phase increment (< 0.1 cent)
        move    a,x1
        mpy     x1,#$0a,b               ; b1 = pitch >> 10, b0 = (pitch & $3FF) << 14
        mpy     x1,#$13,a               ; a1 = pitch >> 19 (octave 0..15)
        move    b1,x0
        lsl     b                       ; clear b1[0]
        asr     b                       ; unsigned b0 >> 1 -> positive Q23 sub-frac
        move    b0,y1
        clr     b
        move    x0,b1
        and     #>$0001ff,b             ; 9-bit LUT index (0..511, safe for M2=$FFFF)
        move    #>Y_EXP_LUT,r2
        move    b1,n2
        add     #$09,a                  ; shift = octave + 9
        clr     b
        move    y:(r2+n2),b0            ; b = 0 : 000000 : exp_lut[idx]
        asl     a1,b,a                  ; a1 = base phase increment
        move    #>$002c64,x0            ; (2^(1/512) - 1) in Q23
        mpy     x0,y1,b
        move    a,y1
        move    b,x0
        mac     x0,y1,a                 ; linear-interpolated phase increment
        move    x:(r1+$0a),y0           ; Linear pitch offset (VX_O*_P_LIN)
        mac     x1,y0,a
        clr     a ifmi
        move    a,x:(r6+$01)            ; VS_INC* (saturated safely <= $7FFFFF)
        rts
