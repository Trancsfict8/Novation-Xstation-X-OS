; =============================================================================
; Block-Rate (fs/16 = 3 kHz) Voice Control Engine (src/inc/voice_ctrl.inc)
; =============================================================================
; Runs ONCE per 16-sample ping-pong block (exact stock H8S fs/16 timing for
; ADSR times, LFO BPM sync, and Portamento speeds!):
;   1. Smooth all 7 global hardware pots / MIDI mods (X:$0021..$27 -> Y:$62..$68)
;      and compute 16-sample linear ramp steps for Main & Phones Volume.
;   2. Optional CPU Guard hook (`vc_cpu_guard`): if previous block load exceeds
;      BLK_GUARD_THR (~88%), gently accelerates the quietest releasing voice.
;   3. Update voices v = 0..7 with fast idle-voice early exit (`!trig && !gate
;      && env1 == 0 && amp_cur == 0`), click-free envelope pickup on retrigger /
;      voice steal, accurate H8S readbacks (Y:$7E / $85 / $87), VS_FLAGS
;      bitmask, and conditional Osc 2/3 control skip when muted.
; =============================================================================

ctrl_update_block:
        ; --- 1. Smooth 7 Global Pots & MIDI Mod Controllers (fs/16 = 3 kHz) ---
        move    #>X_MAIN_VOL,r1
        move    #>Y_SM_MAIN_VOL,r4
        move    #>$004000,x1            ; ~170 ms full-scale slew @ 3 kHz
        nop
        do      #$07,cub_pots_end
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
cub_pots_end:

        ; Compute 16-sample linear ramp steps for Main & Phones Volume
        move    y:>Y_SM_MAIN_VOL,a
        move    y:>Y_VOL_MAIN_CUR,x0
        sub     x0,a
        asr     #$04,a,a
        move    a,y:>Y_VOL_MAIN_STEP

        move    y:>Y_SM_PHONES_VOL,a
        move    y:>Y_VOL_PH_CUR,x0
        sub     x0,a
        asr     #$04,a,a
        move    a,y:>Y_VOL_PH_STEP

        ; --- 2. Optional CPU Guard Hook (active only when prev block > ~88%) ---
        clr     a
        move    y:>Y_CPU_LOAD_LAST,a1
        cmp     #>BLK_GUARD_THR,a
        jle     <cub_voices_go
        jsr     <vc_cpu_guard

        ; --- 3. Update All 8 Voices (v = 0..7, fast early-exit on idle voices) ---
cub_voices_go:
        clr     a
        move    a,y:<Y_TMP4             ; v = 0

cub_voice_loop:
        clr     a
        move    y:<Y_TMP4,a1
        cmp     #$08,a
        jge     <cub_done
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

        ; r5 = X_VSTATE_BASE + (v << 6)  [stride $40 = 64 words/voice]
        clr     b
        move    x0,b1
        lsl     #$06,b
        add     #>X_VSTATE_BASE,b
        move    b1,r5
        nop
        nop

        ; --- Fast Idle-Voice Early Exit (!trig && !gate && env1==0 && amp==0) ---
        jset    #$07,x:(r0),vc_active
        jset    #$03,y:(r3),vc_active
        move    y:(r4+VY_ENV1_LVL),a
        move    x:(r5+VS_AMP_CUR),x0
        or      x0,a
        move    x:(r5+VS_AMP_TGT),x0
        or      x0,a
        jeq     <cub_next_voice

vc_active:
        ; --- 3a. Latch Note-On Trigger (VX_FLAGS bit 7) with Envelope Pickup ---
        ; VY_ENV1_LVL & VY_ENV2_LVL are NEVER snapped to 0 on retrigger/steal!
        ; Phases remain free-running unless H8S requests non-zero phase reset.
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
        jeq     <vc_no_trig
        lsl     #$08,a
        move    a1,x:(r5+VS_PH1)
        move    a1,x:(r5+VS_PH2)
        move    a1,x:(r5+VS_PH3)
vc_no_trig:

        ; --- 3b. Portamento Update (Exact Stock Linear + Exp Glide) ---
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

        ; --- 3c. Amp Envelope (Env 1: Gate=bit3, Atk=bit0 -> Y:$0087 + v*$15) ---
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
        jmp     <vc_env1_store
vc_env1_rel:
        ; Release: a = a - a * rel (with denormal floor snap to exact 0)
        move    a,x0
        move    x:(r0+VX_ENV1_REL),y1
        mac     -x0,y1,a
        cmp     #>$000040,a
        jge     <vc_env1_store
        sub     #$01,a
        jmp     <vc_env1_store
vc_env1_atk:
        ; Envelope Pickup Attack: ramps from existing VY_ENV1_LVL up to peak!
        move    x:(r0+VX_ENV1_ATK),x0
        mac     y0,x0,a
        cmp     y0,a
        jmi     <vc_env1_store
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

        ; Snap completely silent voices to exact 0 so audio block skips them cleanly
        move    x:(r5+VS_AMP_TGT),a
        tst     a
        jne     <vc_env2
        move    x:(r5+VS_AMP_CUR),a
        cmp     #>$000020,a
        jge     <vc_env2
        clr     a
        move    a,x:(r5+VS_AMP_CUR)
        move    a,x:(r5+VS_AMP_STEP)

        ; --- 3d. Mod Envelope (Env 2: Gate=bit4, Atk=bit1 -> Y:$0088 + v*$15) ---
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
        jmp     <vc_env2_store
vc_env2_rel:
        move    a,x0
        move    x:(r0+VX_ENV2_REL),y1
        mac     -x0,y1,a
        cmp     #>$000040,a
        jge     <vc_env2_store
        sub     #$01,a
        jmp     <vc_env2_store
vc_env2_atk:
        move    x:(r0+VX_ENV2_ATK),x0
        mac     y0,x0,a
        cmp     y0,a
        jmi     <vc_env2_store
        move    y0,a
        bclr    #$01,y:(r3)
vc_env2_store:
        tst     a
        clr     a ifmi
        move    a,y:(r4+VY_ENV2_LVL)

        ; --- 3e. LFO 1 & LFO 2 (Free Rate + MIDI Tempo Sync -> Sine LUT) ---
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

        ; --- 3f. Mixer Levels, Hard Sync, TZFM & VS_FLAGS Bitmask ---
        ;   b0=O1, b1=O2, b2=O3, b3=Ring, b4=Noise, b5=Sync, b6=FM
        clr     b
        move    x:(r0+VX_MIX_O1),a
        tst     a
        clr     a ifmi
        move    a,x:(r5+VS_LVL1)
        tst     a
        jeq     <vc_f_o2
        bset    #$00,b1

vc_f_o2:
        move    x:(r0+VX_MIX_O2),a
        tst     a
        clr     a ifmi
        move    a,x:(r5+VS_LVL2)
        tst     a
        jeq     <vc_f_o3
        bset    #$01,b1

vc_f_o3:
        move    x:(r0+VX_MIX_O3),a
        tst     a
        clr     a ifmi
        move    a,x:(r5+VS_LVL3)
        tst     a
        jeq     <vc_f_ring
        bset    #$02,b1

vc_f_ring:
        move    x:(r0+VX_MIX_RING),a
        tst     a
        clr     a ifmi
        move    a,x:(r5+VS_MIX_RING)
        tst     a
        jeq     <vc_f_noise
        bset    #$03,b1
        bset    #$00,b1
        bset    #$01,b1

vc_f_noise:
        move    x:(r0+VX_MIX_NOISE),a
        tst     a
        clr     a ifmi
        move    a,x:(r5+VS_MIX_NOISE)
        tst     a
        jeq     <vc_f_sync
        bset    #$04,b1

vc_f_sync:
        move    x:(r0+VX_SYNC_MODE),a
        cmp     #$03,a                  ; Stock H8S 0x12228: $03 = Sync ON, $06 = Sync OFF!
        jne     <vc_f_fm
        bset    #$05,b1

vc_f_fm:
        move    x:(r0+VX_FM_BASE),a
        move    x:(r0+VX_FM_ENV2),x0
        move    y:(r4+VY_ENV2_LVL),y0
        mac     x0,y0,a
        move    x:(r0+VX_FM_LFO2),x0
        move    y:(r4+VY_LFO2_OUT),y0
        mac     x0,y0,a
        tst     a
        clr     a ifmi
        move    a,x:(r5+VS_FM_LVL)
        tst     a
        jeq     <vc_f_store
        bset    #$06,b1
        bset    #$01,b1

vc_f_store:
        move    b1,x:(r5+VS_FLAGS)
        move    b1,y:<Y_TMP7

        ; --- 3g. Update Active Oscillators (Osc 1, Osc 2, Osc 3) ---
        ; Osc 1 (skip if b0 == 0!)
        jclr    #$00,y:<Y_TMP7,vc_osc2
        move    r0,a
        add     #>VX_O1_WAVE,a
        move    a1,r1
        move    r5,r6
        nop
        nop
        jsr     <vc_calc_osc

        move    y:<Y_TMP8,a
        cmp     #$08,a
        jne     <vc_osc2
        move    x:(r5+VS_INC1),x1
        move    x:(r5+VS_PW1),y1
        clr     a
        move    y:<Y_TMP4,a1
        lsl     #$04,a
        add     #>Y_SS_INC_BASE,a
        move    a1,r1
        jsr     <vc_calc_ss_incs

vc_osc2:
        ; Osc 2 (run only if b1 active OR b5 Hard Sync ON!)
        jset    #$01,y:<Y_TMP7,vc_do_osc2
        jclr    #$05,y:<Y_TMP7,vc_osc3
vc_do_osc2:
        move    r0,a
        add     #>VX_O2_WAVE,a
        move    a1,r1
        move    r5,a
        add     #>VS_PH2,a
        move    a1,r6
        nop
        nop
        jsr     <vc_calc_osc

        move    y:<Y_TMP8,a
        cmp     #$08,a
        jne     <vc_osc3
        move    x:(r5+VS_INC2),x1
        move    x:(r5+VS_PW2),y1
        clr     a
        move    y:<Y_TMP4,a1
        lsl     #$04,a
        add     #>Y_SS_INC_BASE+8,a
        move    a1,r1
        jsr     <vc_calc_ss_incs

vc_osc3:
        ; Osc 3 (run only if b2 active!)
        jclr    #$02,y:<Y_TMP7,cub_next_voice
        move    r0,a
        add     #>VX_O3_WAVE,a
        move    a1,r1
        move    r5,a
        add     #>VS_PH3,a
        move    a1,r6
        nop
        nop
        jsr     <vc_calc_osc

        ; Osc 3 budget optimization: map Wave 8 (Supersaw) -> Wave 9 (Virus TI Fat Saw)
        ; Both Wave 8 and Wave 9 share X_MIP_CLEAN directly (zero pointer remap needed!)
        move    y:<Y_TMP8,a
        cmp     #$08,a
        jne     <cub_next_voice
        move    #>osc_w9_fatsaw,x0
        move    x0,x:(r5+VS_WAVE3)

cub_next_voice:
        clr     a
        move    y:<Y_TMP4,a1
        add     #$01,a
        move    a1,y:<Y_TMP4
        jmp     <cub_voice_loop
cub_done:
        rts

; -----------------------------------------------------------------------------
; Optional CPU Guard Hook: Fast ~2 ms Soft-Fade of Quietest Releasing Voice
; Invoked only when previous 16-sample block exceeded BLK_GUARD_THR (~88% CPU).
; -----------------------------------------------------------------------------
vc_cpu_guard:
        move    #>Y_VOICE_BASE,r4
        move    #>Y_VOICE_STRIDE,n4
        move    #>$7fffff,b             ; Best (quietest) releasing env level
        move    #<0,r2                  ; Pointer to quietest releasing VY_ENV1_LVL (0 = none)
        nop
        do      #$08,vcg_scan_end
        move    y:(r4+VY_GATE_FLAGS),a
        btst    #$03,a1                 ; Skip gated (held) notes!
        jcs     <vcg_next
        move    y:(r4+VY_ENV1_LVL),a
        tst     a
        jeq     <vcg_next               ; Skip already-silent voices
        cmp     b,a
        jge     <vcg_next
        tfr     a,b                     ; New quietest releasing voice!
        move    r4,r2
vcg_next:
        move    (r4)+n4
        nop
        nop                             ; Keep vcg_next at LA-2 (legal DSP56300 DO target!)
vcg_scan_end:
        move    r2,a
        tst     a
        jeq     <vcg_done
        ; Gently accelerate release by ~12.5%/block (~2.5 ms smooth fade -> zero click!)
        move    y:(r2+VY_ENV1_LVL),a
        move    a,b
        asr     #$03,b,b
        sub     b,a
        cmp     #>$000800,a
        jge     <vcg_store
        clr     a
vcg_store:
        move    a,y:(r2+VY_ENV1_LVL)
vcg_done:
        rts

; -----------------------------------------------------------------------------
; Precompute 5 Asymmetric Detuned Phase Increments into Y:(r1..r1+4)
; Inputs:  x1 = base_inc, y1 = pw_signed (±0.90 Q23), r1 = Y_SS_INC dest ptr
; -----------------------------------------------------------------------------
vc_calc_ss_incs:
        move    y1,a
        asr     a
        add     #>$400000,a
        move    a,x0
        mpy     x1,x0,a                 ; a = base_inc * det_amt
        move    #>Y_SS_RATIOS,r2
        move    a,y0
        nop
        do      #$05,vc_ss_inc_end
        move    y:(r2)+,x0
        move    x1,a
        mac     x0,y0,a
        clr     a ifmi
        move    a,y:(r1)+
vc_ss_inc_end:
        rts

; -----------------------------------------------------------------------------
; Shared Oscillator Control Helper (Osc 1, 2, or 3)
; -----------------------------------------------------------------------------
vc_calc_osc:
        ; Decode waveform index 0..16 from ($0400 + idx * 9) branchlessly
        move    x:(r1+$00),a
        sub     #>$000400,a
        clr     a ifmi
        move    a1,x0
        move    #>$0e38e4,y0            ; ceil(2^23 / 9)
        mpy     x0,y0,a
        clr     b
        move    a1,b1
        cmp     #$10,b
        jle     <vco_idx_ok
        move    #>$000010,b
vco_idx_ok:
        move    b1,y:<Y_TMP8            ; Raw wave_idx (0..16)
        add     #>p_wave_jt,b
        move    b1,r2
        nop
        nop
        movem   p:(r2),x0
        move    x0,x:(r6+OSC_WAVE)      ; Direct P-RAM block handler ptr!

        ; Compute modulated PW = sat(2 * (PW + PW_Env2*Env2 + PW_LFO2*LFO2)) * 0.90
        move    x:(r1+$01),a
        move    x:(r1+$02),x0
        move    y:(r4+VY_ENV2_LVL),y0
        mac     x0,y0,a
        move    x:(r1+$03),x0
        move    y:(r4+VY_LFO2_OUT),y0
        mac     x0,y0,a
        asl     a
        move    a,x0
        move    #>$733333,y0            ; 0.90 Q23 -> 5%..95% PWM
        mpy     x0,y0,a
        nop
        move    a,x:(r6+OSC_PW)

        ; Compute modulated concert pitch ($080000 = 1 octave)
        move    x:(r1+$04),a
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
        clr     a ifmi

        ; Convert 16-octave pitch -> exact 24-bit phase increment (< 0.1 cent)
        move    a,x1
        mpy     x1,#$0a,b
        mpy     x1,#$13,a
        move    b1,x0
        lsl     b
        asr     b
        move    b0,y1
        clr     b
        move    x0,b1
        and     #>$0001ff,b
        move    #>Y_EXP_LUT,r2
        move    b1,n2
        add     #$09,a
        clr     b
        move    y:(r2+n2),b0
        asl     a1,b,a
        move    #>$002c64,x0
        mpy     x0,y1,b
        move    a,y1
        move    b,x0
        mac     x0,y1,a
        move    x:(r1+$0a),y0
        mac     x1,y0,a
        clr     a ifmi
        move    a,x:(r6+$01)

        ; Precompute exact 1/inc (clb + Y:$0800 LUT) & tightened Mipmap band ptr
        move    x:(r6+$01),a
        tst     a
        jne     <vc_inc_nz
        move    #>$000001,a
vc_inc_nz:
        move    a,y:<Y_TMP9             ; Save raw inc for tightened mipmap selector
        clb     a,b
        move    b1,x:(r6+OSC_CLB)
        normf   b1,a
        asr     #$0d,a,a
        and     #>$0001ff,a
        move    #>Y_INV_LUT,r2
        move    a1,n2
        nop
        nop
        move    y:(r2+n2),x0
        move    x0,x:(r6+OSC_INV)

        ; Tighten octave-switch thresholds: band = clamp(clb(1.5 * inc) + 6, 0, 7)
        ; Keeps Band 0 (127 harms) active across 187.5..250 Hz (G3..B3 -> 20..24 kHz!)
        ; and keeps every higher band's cutoff in 16..24 kHz (eliminates 188 Hz seam!)
        move    y:<Y_TMP9,a
        move    a,b
        asr     b
        add     b,a                     ; a = 1.5 * inc
        clb     a,b
        add     #$06,b
        clr     b ifmi
        cmp     #$07,b
        jle     <vc_mip_ok
        move    #>$000007,b
vc_mip_ok:
        lsl     #$08,b
        add     #>X_MIP_CLEAN,b
        move    b1,x:(r6+OSC_MIP)
        rts
