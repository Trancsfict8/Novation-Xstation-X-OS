; =============================================================================
; 8-Voice 16-Sample Block Audio Render Engine (src/inc/voice_audio.inc)
; =============================================================================
; Stage 2 Block-Mode Core: renders 8 polyphonic voices x 16 samples into
; Y_MIX_BUF_L[16] (ready for Stage 3 ZDF Filter per-voice insertion right on
; Y_VOICE_MIX[16] and Stage 4 Stereo FX on Y_MIX_BUF_L/R[16]!).
;
; Per active voice (v = 0..7):
;   0. Poll hi08_poll once per voice (24 kHz guaranteed drain floor!).
;   1. Osc 2 -> X_OSC2_BUF[16] (+ X_SYNC_TM[16] if Hard Sync ON), mix into Y_VOICE_MIX
;   2. Osc 1 -> X_OSC_BUF[16] (with sub-sample Hard Sync if wrapped), mix + Ring Mod
;   3. Osc 3 -> X_OSC_BUF[16] (with Osc 2->3 TZFM if FM active), mix into Y_VOICE_MIX
;   4. Dedicated LFSR Noise -> X_OSC_BUF[16], mix into Y_VOICE_MIX
;   5. [Stage 3 ZDF Nonlinear Filter hook on Y_VOICE_MIX[16]]
;   6. 16-sample linear Amp Env ramp -> accumulate into Y_MIX_BUF_L[16]
; =============================================================================

render_block_8_voices:
        ; Clear 16-sample stereo synth bus accumulators Y_MIX_BUF_L & Y_MIX_BUF_R ($1140..$115F)
        move    #>Y_MIX_BUF_L,r4
        move    #<0,x0
        nop
        nop
        do      #$20,rb_clr_bus_end
        move    x0,y:(r4)+
rb_clr_bus_end:

        clr     a
        move    a,y:<Y_TMP4             ; Voice index v = 0..7
        move    #>X_VSTATE_BASE,r5
        move    #>X_VSTATE_STRIDE,n5

rb_voice_loop:
        jsr     <hi08_poll              ; Drain HI08 every voice (>= 24 kHz floor!)

        ; --- Fast skip for completely silent voices ---
        move    x:(r5+VS_AMP_CUR),a
        move    x:(r5+VS_AMP_R_CUR),x0
        or      x0,a
        move    x:(r5+VS_AMP_TGT),x0
        or      x0,a
        jeq     <rb_next_voice

        ; Load VS_FLAGS bitmask (b0=O1,b1=O2,b2=O3,b3=Ring,b4=Noise,b5=Sync,b6=FM)
        move    x:(r5+VS_FLAGS),x0
        move    x0,y:<Y_TMP5
        clr     a
        move    a,y:<Y_TMP3             ; Hard Sync wrapped-this-block flag = 0

        ; Clear per-voice 16-sample mix buffer Y_VOICE_MIX[16]
        move    #>Y_VOICE_MIX,r4
        move    #<0,x0
        nop
        nop
        do      #$10,rb_clr_vm_end
        move    x0,y:(r4)+
rb_clr_vm_end:

        ; =====================================================================
        ; 1. OSC 2 (Hard Sync Master, Ring Mod Source, TZFM Modulator)
        ; =====================================================================
        jset    #$05,y:<Y_TMP5,rb_o2_sync_path
        jclr    #$01,y:<Y_TMP5,rb_osc1  ; Fast skip if Sync OFF & Osc 2 muted!

        ; Normal no-sync Osc 2 -> X_OSC2_BUF[16]
        move    r5,a
        add     #>VS_PH2,a
        move    a1,r6
        nop
        nop
        jsr     <va_gen_phases          ; Fills X_PH_BUF[16] (skips if Wave 8!)
        move    #>X_PH_BUF,r0
        move    #>X_OSC2_BUF,r3
        move    x:(r6+OSC_WAVE),r1
        move    x:(r6+OSC_PW),y1
        nop
        jsr     (r1)                    ; Render 16 samples -> X_OSC2_BUF[16]
        jmp     <rb_o2_mix

rb_o2_sync_path:
        ; Hard Sync ON: advance Osc 2 for 16 samples, recording X_PH_BUF & X_SYNC_TM!
        move    r5,a
        add     #>VS_PH2,a
        move    a1,r6
        move    #>X_PH_BUF,r0
        move    #>X_SYNC_TM,r3
        nop
        clr     a
        move    x:(r6+OSC_PH),a1        ; a = 00 : ph2 : 000000
        clr     b
        move    x:(r6+OSC_INC),b1       ; b = 00 : inc2 : 000000
        move    a1,y:<Y_TMP6            ; Running ph2 across DO #16

        do      #$10,rb_o2_sync_end
        clr     a
        move    y:<Y_TMP6,a1
        clr     b
        move    x:(r6+OSC_INC),b1
        add     b,a
        move    a1,y:<Y_TMP6
        move    a1,x:(r0)+              ; X_PH_BUF[i] = new_ph2
        move    a1,x1
        clr     a
        move    x1,a1                   ; Unsigned new_ph2
        cmp     b,a
        jge     <rb_o2_no_wrap
        ; Master wrapped! Compute sub-sample t_m = new_ph2 / inc2 in 5 cycles
        move    x:(r5+VS_CLB_INC2),x1
        move    x:(r5+VS_INV_INC2),x0
        normf   x1,a
        nop
        move    a,y0
        mpy     y0,x0,a
        asl     #$02,a,a                ; t_m in [0, 1) Q23 (>= 0)
        move    #>$000001,x0
        move    x0,y:<Y_TMP3            ; sync_wrapped = 1
        jmp     <rb_o2_tm_st
rb_o2_no_wrap:
        move    #>$ffffff,a             ; -1 (no wrap on this sample)
rb_o2_tm_st:
        nop                             ; Keep target <= LA-2!
        move    a,x:(r3)+
        nop
rb_o2_sync_end:
        move    y:<Y_TMP6,x0
        move    x0,x:(r6+OSC_PH)        ; Commit final ph2!

        jclr    #$01,y:<Y_TMP5,rb_osc1
        move    #>X_PH_BUF,r0
        move    #>X_OSC2_BUF,r3
        move    x:(r6+OSC_WAVE),r1
        move    x:(r6+OSC_PW),y1
        nop
        jsr     (r1)

rb_o2_mix:
        move    x:(r5+VS_LVL2),a
        tst     a
        jeq     <rb_osc1
        move    a,y0
        move    #>X_OSC2_BUF,r0
        jsr     <va_mix_osc_block

        ; =====================================================================
        ; 2. OSC 1 (Hard Sync Slave + Ring Modulator Osc 1 x Osc 2)
        ; =====================================================================
rb_osc1:
        jclr    #$00,y:<Y_TMP5,rb_osc3  ; Fast skip if Osc 1 & Ring muted!
        move    r5,r6                   ; r6 = r5 + VS_PH1 ($00)
        jset    #$00,y:<Y_TMP3,rb_o1_sync_ph
        jsr     <va_gen_phases
        jmp     <rb_o1_render

rb_o1_sync_ph:
        ; Build 16-sample Hard-Synced X_PH_BUF[16] from X_SYNC_TM[16]!
        move    #>X_SYNC_TM,r1
        move    #>X_PH_BUF,r0
        move    x:(r6+OSC_PH),a
        move    x:(r6+OSC_INC),y0
        nop
        do      #$10,rb_o1_sp_end
        move    x:(r1)+,b               ; t_m (>= 0 if master wrapped, < 0 if not)
        tst     b
        jmi     <rb_o1_sp_free
        move    b,x0
        mpy     x0,y0,a                 ; ph1 = t_m * inc1!
        jmp     <rb_o1_sp_st
rb_o1_sp_free:
        add     y0,a                    ; Normal advance: ph1 += inc1
rb_o1_sp_st:
        nop                             ; Keep target <= LA-2!
        move    a1,x:(r0)+
        nop
rb_o1_sp_end:
        move    a1,x:(r6+OSC_PH)

rb_o1_render:
        move    #>X_PH_BUF,r0
        move    #>X_OSC_BUF,r3
        move    x:(r6+OSC_WAVE),r1
        move    x:(r6+OSC_PW),y1
        nop
        jsr     (r1)

        move    x:(r5+VS_LVL1),a
        tst     a
        jeq     <rb_ring_chk
        move    a,y0
        move    #>X_OSC_BUF,r0
        jsr     <va_mix_osc_block

rb_ring_chk:
        jclr    #$03,y:<Y_TMP5,rb_osc3
        ; Ring Modulator block: Y_VOICE_MIX[i] += ((X_OSC_BUF[i]*X_OSC2_BUF[i])<<1) * VS_MIX_RING
        move    #>X_OSC_BUF,r0
        move    #>X_OSC2_BUF,r1
        move    #>Y_VOICE_MIX,r4
        move    x:(r5+VS_MIX_RING),y1
        nop
        do      #$10,rb_ring_end
        move    x:(r0)+,x0
        move    x:(r1)+,y0
        mpy     x0,y0,b
        asl     b
        move    b,x1
        move    y:(r4),a
        mac     x1,y1,a
        move    a,y:(r4)+
rb_ring_end:

        ; =====================================================================
        ; 3. OSC 3 (Carrier for Osc 2 -> Osc 3 Thru-Zero Linear FM)
        ; =====================================================================
rb_osc3:
        jclr    #$02,y:<Y_TMP5,rb_noise ; Fast skip if Osc 3 muted!
        move    r5,a
        add     #>VS_PH3,a
        move    a1,r6
        nop
        nop
        jsr     <va_gen_phases          ; Unmodulated carrier ph3 -> X_PH_BUF[16]

        ; Apply Osc 2 -> Osc 3 TZFM phase modulation across all 16 samples if active
        jclr    #$06,y:<Y_TMP5,rb_o3_render
        move    #>X_OSC2_BUF,r1
        move    #>X_PH_BUF,r0
        move    x:(r5+VS_FM_LVL),y0
        nop
        do      #$10,rb_o3_fm_end
        move    x:(r1)+,x0              ; osc2_out (±0.5)
        mpy     x0,y0,a
        asl     #$02,a,a                ; ±4*pi rad thru-zero wrap
        move    a1,x0
        clr     a
        move    x:(r0),a1               ; carrier ph3
        add     x0,a                    ; (ph3 + pm) mod 2^24
        move    a1,x:(r0)+
rb_o3_fm_end:

rb_o3_render:
        move    #>X_PH_BUF,r0
        move    #>X_OSC_BUF,r3
        move    x:(r6+OSC_WAVE),r1
        move    x:(r6+OSC_PW),y1
        nop
        jsr     (r1)

        move    x:(r5+VS_LVL3),y0
        move    #>X_OSC_BUF,r0
        jsr     <va_mix_osc_block

        ; =====================================================================
        ; 4. Dedicated Noise Mixer (VS_MIX_NOISE)
        ; =====================================================================
rb_noise:
        jclr    #$04,y:<Y_TMP5,rb_voice_amp
        move    #>X_OSC_BUF,r3
        jsr     <osc_w4_wht             ; Render 16 white noise samples -> X_OSC_BUF
        move    x:(r5+VS_MIX_NOISE),y0
        move    #>X_OSC_BUF,r0
        jsr     <va_mix_osc_block

        ; =====================================================================
        ; 5. Stage 3 Block-Based ZDF Nonlinear Filter on Y_VOICE_MIX[16]
        ; =====================================================================
rb_voice_amp:
        jsr     <filter_zdf_block

        ; 6. Linear-Ramped Stereo Voice Amplitude -> Y_MIX_BUF_L/R[16]
        move    #>Y_MIX_BUF_L,r4
        move    x:(r5+VS_AMP_CUR),b
        move    x:(r5+VS_AMP_STEP),y1
        jsr     <va_amp_mix_ch
        move    b,x:(r5+VS_AMP_CUR)

        move    #>Y_MIX_BUF_R,r4
        move    x:(r5+VS_AMP_R_CUR),b
        move    x:(r5+VS_AMP_R_STEP),y1
        jsr     <va_amp_mix_ch
        move    b,x:(r5+VS_AMP_R_CUR)

rb_next_voice:
        clr     a
        move    y:<Y_TMP4,a1
        add     #$01,a
        move    a1,y:<Y_TMP4
        move    (r5)+n5
        cmp     #$08,a
        jlt     <rb_voice_loop
        rts

; -----------------------------------------------------------------------------
; Shared 32-Cycle Block Phase Generator (X_PH_BUF[16] + Commit OSC_PH)
; Skips immediately for Wave 8 Supersaw (which owns its own 5 phase accumulators)!
; -----------------------------------------------------------------------------
va_gen_phases:
        move    x:(r6+OSC_WAVE),a
        cmp     #>osc_w8_supersaw,a
        jeq     <vgp_skip
        move    x:(r6+OSC_PH),a
        move    x:(r6+OSC_INC),x0
        move    #>X_PH_BUF,r0
        nop
        do      #$10,vgp_end
        add     x0,a
        move    a1,x:(r0)+
vgp_end:
        move    a1,x:(r6+OSC_PH)
vgp_skip:
        rts

; -----------------------------------------------------------------------------
; Shared 3-Cycle/Sample Dual-Move Block Mixer: Y_VOICE_MIX[i] += X:(r0)[i] * y0
; Inputs: r0 = X_OSC_BUF or X_OSC2_BUF (bank r0..3), y0 = mixer level (Q23)
; -----------------------------------------------------------------------------
va_mix_osc_block:
        move    #>Y_VOICE_MIX,r4        ; Bank r4..7 (opposite r0 for dual X:Y!)
        nop
        nop
        do      #$10,vmo_end
        move    x:(r0)+,x0      y:(r4),a
        mac     x0,y0,a
        move    a,y:(r4)+
vmo_end:
        rts

; -----------------------------------------------------------------------------
; Shared 16-Sample Linear-Ramped Voice Channel Accumulator (L or R)
; Inputs: r4 = Y_MIX_BUF_L or Y_MIX_BUF_R, b = amp_cur, y1 = amp_step
; Output: b  = updated amp_cur after 16 samples
; -----------------------------------------------------------------------------
va_amp_mix_ch:
        move    #>Y_VOICE_MIX,r0
        nop
        nop
        do      #$10,vam_end
        add     y1,b
        clr     b ifmi
        move    b,y0
        move    y:(r0)+,x0
        move    y:(r4),a
        mac     x0,y0,a
        move    a,y:(r4)+
vam_end:
        rts
