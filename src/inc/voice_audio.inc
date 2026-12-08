; =============================================================================
; 8-Voice Polyphonic Audio Render Engine (src/inc/voice_audio.inc)
; =============================================================================
; Stage 1 Core: 8 polyphonic voices x 3 oscillators (Sine, Tri, Saw, Pulse/PWM),
; per-sample click-free amplitude ramping, polyphonic bus summing, cubic
; soft-clip limiter (1.5*x - 0.5*x^3), and ESAI TX0/1/2 + DAX output routing.
;
; Designed for clean drop-in replacement of rv_render_osc in Stage 2 (custom
; PolyBLEP/Supersaw/FatSaw/Wavefolder/FM/Wavetable engine) and post-mix ZDF
; filter insertion in Stage 3.
; =============================================================================

render_8_voices:
        clr     a
        move    a,y:>Y_SYNTH_BUS_L
        move    a,y:>Y_SYNTH_BUS_R

        move    #>X_VSTATE_BASE,r5
        move    #>X_VSTATE_STRIDE,n5
        nop
        nop

        do      #$08,rv_voice_loop_end

        ; --- Fast skip for completely silent voices ---
        move    x:(r5+VS_AMP_CUR),a
        move    x:(r5+VS_AMP_TGT),x0
        or      x0,a
        jeq     >rv_next_voice

        ; --- Per-sample click-free amplitude ramp ---
        move    x:(r5+VS_AMP_CUR),a
        move    x:(r5+VS_AMP_STEP),x0
        add     x0,a
        clr     a ifmi
        move    a,x:(r5+VS_AMP_CUR)

        ; --- Render Osc 1 + Osc 2 + Osc 3 and mix into Y_TMP0 ---
        clr     a
        move    a,y:>Y_TMP0

        ; Osc 1 (r6 = r5 + VS_PH1)
        move    r5,r6
        move    x:(r5+VS_PW1),y1
        nop
        nop
        jsr     >rv_render_osc
        move    x:(r5+VS_LVL1),y0
        move    y:>Y_TMP0,a
        mac     x0,y0,a
        nop
        move    a,y:>Y_TMP0

        ; Osc 2 (r6 = r5 + VS_PH2)
        move    r5,a
        add     #>VS_PH2,a
        move    a1,r6
        move    x:(r5+VS_PW2),y1
        nop
        nop
        jsr     >rv_render_osc
        move    x:(r5+VS_LVL2),y0
        move    y:>Y_TMP0,a
        mac     x0,y0,a
        nop
        move    a,y:>Y_TMP0

        ; Osc 3 (r6 = r5 + VS_PH3)
        move    r5,a
        add     #>VS_PH3,a
        move    a1,r6
        move    x:(r5+VS_PW3),y1
        nop
        nop
        jsr     >rv_render_osc
        move    x:(r5+VS_LVL3),y0
        move    y:>Y_TMP0,a
        mac     x0,y0,a

        ; Multiply Osc 1+2+3 mix (H8S pre-scales mixer levels to 0..0.25 Q23)
        ; by smoothed voice amplitude and sum into stereo synth bus
        move    a,x0
        move    x:(r5+VS_AMP_CUR),y0
        mpy     x0,y0,a
        move    y:>Y_SYNTH_BUS_L,b
        add     b,a
        nop
        move    a,y:>Y_SYNTH_BUS_L

rv_next_voice:
        move    (r5)+n5
        nop
rv_voice_loop_end:

        ; --- Master Cubic Soft-Clip Limiter: y = 1.5*x - 0.5*x^3 ---
        move    y:>Y_SYNTH_BUS_L,x0
        mpy     x0,x0,a                 ; a = x^2
        nop
        move    a,x1
        mpy     -x1,x0,a                ; a = -x^3
        asr     a                       ; a = -0.5 * x^3
        move    #>$600000,y0            ; 0.75 Q23
        mac     x0,y0,a                 ; +0.75 * x
        mac     x0,y0,a                 ; +0.75 * x = 1.5*x - 0.5*x^3
        nop
        move    a,x0                    ; x0 = soft-clipped master synth sample
        move    x0,y:>Y_SYNTH_BUS_L
        move    x0,y:>Y_SYNTH_BUS_R

        ; --- Route Stereo Outputs (ESAI TX0/1/2 + Smoothed Main/Phones Pots) ---
        ; ESAI TX0 (USB / Send): pre-fader stereo synth
        move    x0,y:>Y_DMA_TX0_L
        move    x0,y:>Y_DMA_TX0_R

        ; ESAI TX1 (Main Analog Out L/R): scaled by smoothed Main Volume pot
        move    y:>Y_SM_MAIN_VOL,y0
        mpy     x0,y0,a
        nop
        move    a,y:>Y_DMA_TX1_L
        move    a,y:>Y_DMA_TX1_R

        ; ESAI TX2 (Headphones Out L/R): scaled by smoothed Phones Volume pot
        move    y:>Y_SM_PHONES_VOL,y0
        mpy     x0,y0,a
        nop
        move    a,y:>Y_DMA_TX2_L
        move    a,y:>Y_DMA_TX2_R

        rts

; -----------------------------------------------------------------------------
; Shared Single-Oscillator Phase Advance & Stage 1 Waveform Renderer
; Inputs:  r6 = X-RAM osc struct (+0=PH, +1=INC, +2=WAVE, +3=LVL)
;          y1 = Modulated PW (signed Q23)
; Output:  x0 = Signed Q23 sample (nominal ±0.5 = -$400000..+$400000)
; Clobbers: a, b, x0, r2, n2 (preserves r5, r6, n5!)
; -----------------------------------------------------------------------------
rv_render_osc:
        ; Always advance 24-bit unsigned phase accumulator (keeps phase continuous)
        clr     a
        move    x:(r6+$00),a1
        clr     b
        move    x:(r6+$01),b1
        add     b,a
        move    a1,x:(r6+$00)

        ; Fast skip waveform synthesis if mixer level == 0
        move    x:(r6+$03),b
        tst     b
        jne     >rv_osc_active
        move    #<0,x0
        rts

rv_osc_active:
        move    x:(r6+$02),b            ; b = decoded waveform index (0..16)
        tst     b
        jeq     >rv_wave_sine
        cmp     #$01,b
        jeq     >rv_wave_tri
        cmp     #$02,b
        jeq     >rv_wave_saw

        ; Wave 3+ (Stage 1): Variable PWM Square/Pulse
        move    #>$400000,x0
        move    a1,a
        cmp     y1,a
        jge     >rv_osc_done
        move    #>$c00000,x0
rv_osc_done:
        rts

rv_wave_sine:
        lsr     #$0e,a                  ; 10-bit index (0..1023)
        move    #>X_SINE_LUT,r2
        move    a1,n2
        nop
        nop
        move    x:(r2+n2),x0
        rts

rv_wave_tri:
        move    a1,a                    ; sign-extend 24-bit phase (-1..+1)
        abs     a                       ; 0 .. +$7FFFFF
        sub     #>$400000,a             ; -$400000 .. +$3FFFFF (±0.5 Q23)
        move    a,x0
        rts

rv_wave_saw:
        move    a1,a                    ; sign-extend 24-bit phase (-1..+1)
        asr     a                       ; -$400000 .. +$3FFFFF (±0.5 Q23)
        move    a,x0
        rts
