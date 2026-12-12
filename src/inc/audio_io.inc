; =============================================================================
; 16-Sample Ping-Pong ESAI DMA Audio I/O & Minimal ISR (src/inc/audio_io.inc)
; =============================================================================
; Architecture:
;   - ESAI DMA0..4 transfer 1 stereo frame (2 words) per 48/44.1 kHz sample,
;     auto-incrementing through a 32-word (16 stereo frame) Y-RAM half-buffer.
;   - `audio_isr` (P:$003E ESAI TLIE) stays minimal (~42 cyc on frames 1..15,
;     ~65 cyc on frame 0 boundary -> ~1.2% total CPU @ 48 kHz!):
;       * Saves only 7 zero-page registers (x0, y0, a0..a2, r0, m0).
;       * Feeds DAX S/PDIF (M_XDAT0/1 + M_XCS) directly from active TX1 half.
;       * Every 16th frame: computes exact 1-sample Y_TMR_PERIOD = (dt >> 4),
;         toggles Y_DMA_HALF (0 <-> 1), reloads DMA0..4 & Y_DAX_PTR to the new
;         half, and sets Y_BLOCK_READY = 1 for main_block_loop.
;   - `audio_write_block` runs in main_block_loop (once per 16 samples):
;       * Cubic soft-clip limiter (1.5*x - 0.5*x^3) on Y_MIX_BUF_L/R[16].
;       * Writes pre-fader TX0, linear-ramped Main Vol TX1, Phones Vol TX2
;         into the INACTIVE ping-pong half (1 - Y_DMA_HALF).
;       * Updates front-panel activity & 16-sample M_TCR1 CPU-load LEDs.
; =============================================================================

audio_isr:
        ; --- Minimal 7-word zero-page register save (~10 cyc) ---
        move    x0,y:<Y_ISR_SAVE_X0
        move    y0,y:<Y_ISR_SAVE_Y0
        move    a0,y:<Y_ISR_SAVE_A0
        move    a1,y:<Y_ISR_SAVE_A1
        move    a2,y:<Y_ISR_SAVE_A2
        move    r0,y:<Y_ISR_SAVE_R0
        movec   m0,x0
        move    x0,y:<Y_ISR_SAVE_M0
        movec   #>$00ffff,m0

        ; --- Feed DAX S/PDIF L/R from active TX1 half + channel status ---
        move    y:<Y_DAX_PTR,r0
        move    x:>M_XSTR,y0            ; Hides r0 AGU latency!
        nop
        move    y:(r0)+,x0
        move    x0,x:>M_XDAT0
        move    y:(r0)+,x0
        move    x0,x:>M_XDAT1
        move    r0,y:<Y_DAX_PTR

        move    y:<Y_DAX_FRAME,a
        btst    #$02,y0
        jcc     <isr_dax_inc
        move    #>$0000be,a
isr_dax_inc:
        add     #$01,a
        cmp     #>$0000c0,a
        jne     <isr_dax_st
        clr     a
isr_dax_st:
        move    a,y:<Y_DAX_FRAME
        move    #<0,x0
        cmp     #$18,a
        jne     <isr_dax_cs
        move    y:>Y_TMR_PERIOD,a
        cmp     #>SR_THRESHOLD,a
        jgt     <isr_dax_cs
        move    #>$009000,x0
isr_dax_cs:
        movep   x0,x:<<M_XCS

        ; --- Advance 0..15 block frame counter; fast-exit on frames 1..15 ---
        clr     a
        move    y:<Y_DMA_FRAME_CNT,a1
        add     #$01,a
        and     #>$00000f,a
        move    a1,y:<Y_DMA_FRAME_CNT
        tst     a
        jne     <isr_exit

        ; --- Frame 0 Boundary (every 16 samples): Measure SR & Swap Ping-Pong Half ---
        movep   x:<<M_TCR1,a
        move    y:>Y_TMR_PREV,x0
        move    a,y:>Y_TMR_PREV
        sub     x0,a
        move    a1,x0
        clr     a
        move    x0,a1
        lsr     #$04,a                  ; Exact 1-sample period (~$0714 @ 48k, ~$07B4 @ 44.1k)
        move    a1,y:>Y_TMR_PERIOD

        ; Toggle active DMA half (0 <-> 1) and reload DMA0..4 + Y_DAX_PTR branchlessly
        ; (RX0=$1000, RX1=$1040, TX0=$1080, TX1=$10C0, TX2=$1100; H1 = H0 + $20)
        clr     a
        move    y:<Y_DMA_HALF,a1
        eor     #$01,a
        move    a1,y:<Y_DMA_HALF
        lsl     #$05,a                  ; $0000 (Half 0) or $0020 (Half 1)
        add     #>Y_DMA_RX0_H0,a
        move    #>$000040,x0
        movep   a1,x:<<M_DDR0           ; RX0
        add     x0,a
        movep   a1,x:<<M_DDR4           ; RX1
        add     x0,a
        movep   a1,x:<<M_DSR1           ; TX0
        add     x0,a
        movep   a1,x:<<M_DSR2           ; TX1
        move    a1,y:<Y_DAX_PTR         ; DAX feeds from active TX1 half
        add     x0,a
        movep   a1,x:<<M_DSR3           ; TX2
        move    #>$000001,x0
        move    x0,y:<Y_BLOCK_READY     ; Signal main_block_loop that 16-sample half is ready!

        ; Lazy DAX Port D init (checked once per 16 frames)
        movep   x:<<M_PCRD,a
        and     #$03,a
        nop
        move    a1,a
        cmp     #$03,a
        jeq     <isr_exit
        movep   #>$000008,x:<<M_XCTR
        movep   #>$000003,x:<<M_PRRD
        movep   #>$000003,x:<<M_PCRD

isr_exit:
        move    y:<Y_ISR_SAVE_M0,x0
        movec   x0,m0
        move    y:<Y_ISR_SAVE_R0,r0
        move    y:<Y_ISR_SAVE_A2,a2
        move    y:<Y_ISR_SAVE_A1,a1
        move    y:<Y_ISR_SAVE_A0,a0
        move    y:<Y_ISR_SAVE_Y0,y0
        move    y:<Y_ISR_SAVE_X0,x0
        rti

; =============================================================================
; Write 16-Sample Synth Bus -> Inactive Ping-Pong TX0/1/2 + Soft-Clip + LEDs
; =============================================================================
audio_write_block:
        ; Select INACTIVE ping-pong half (write Half 1 while DMA plays Half 0, and vice versa)
        clr     a
        move    y:<Y_DMA_HALF,a1
        eor     #$01,a
        lsl     #$05,a                  ; $0000 or $0020
        add     #>Y_DMA_TX0_H0,a
        move    #>$000040,x0
        move    a1,r1                   ; TX0
        add     x0,a
        move    a1,r2                   ; TX1
        add     x0,a
        move    a1,r3                   ; TX2

        ; Pass 0: Master Output Brickwall Safety Limiter (-6 dBFS ceiling, instant atk)
        jsr     <awb_master_limiter

        ; Pass 1: True Stereo Cubic Soft-Clip Limiter (shared fz_sat) on
        ; Y_MIX_BUF_L/R[16], track stereo peak in Y_BLK_PEAK, write TX0 L/R!
        move    #>Y_MIX_BUF_L,r4
        move    #>Y_MIX_BUF_R,r0
        clr     b                       ; b = running stereo block peak
        do      #$10,awb_tx0_end
        move    y:(r4),a
        jsr     <fz_sat
        move    a,y:(r4)+               ; Store clipped L back in Y_MIX_BUF_L
        move    a,y:(r1)+               ; TX0 L
        abs     a
        max     a,b
        move    y:(r0),a
        jsr     <fz_sat
        move    a,y:(r0)+               ; Store clipped R back in Y_MIX_BUF_R
        move    a,y:(r1)+               ; TX0 R
        abs     a
        max     a,b
awb_tx0_end:
        move    b,y:<Y_BLK_PEAK

        ; Pass 2: Linear-ramped Main Volume -> TX1 L/R (r2) via shared helper
        move    y:>Y_VOL_MAIN_CUR,b
        move    y:>Y_VOL_MAIN_STEP,y1
        jsr     <awb_scale_stereo
        move    b,y:>Y_VOL_MAIN_CUR

        ; Pass 3: Linear-ramped Phones Volume -> TX2 L/R (r3) via shared helper
        move    r3,r2
        move    y:>Y_VOL_PH_CUR,b
        move    y:>Y_VOL_PH_STEP,y1
        jsr     <awb_scale_stereo
        move    b,y:>Y_VOL_PH_CUR

        ; --- Front-Panel Activity & 16-Sample Block M_TCR1 CPU-Load LEDs ---
        bclr    #$00,x:<<M_PRRC
        bclr    #$01,x:<<M_PRRC
        bclr    #$02,x:<<M_PRRC
        bclr    #$05,x:<<M_PRRC
        move    y:<Y_BLK_PEAK,a
        cmp     #>$000400,a
        jle     <awb_cpu_chk
        bset    #$00,x:<<M_PRRC         ; In1 Sig: active synth audio
        cmp     #>$680000,a
        jle     <awb_cpu_chk
        bset    #$05,x:<<M_PRRC         ; In2 Clip: master bus hot

awb_cpu_chk:
        ; Measure wall-clock 16-sample block TCR1 ticks (48k budget = 16*$0714 = $7140)
        movep   x:<<M_TCR1,a
        move    y:<Y_BLK_TCR1_S,x0
        sub     x0,a
        move    a1,x0
        clr     a
        move    x0,a1                   ; Wrap-safe unsigned 24-bit elapsed ticks
        move    a1,y:>Y_CPU_LOAD_LAST   ; Saved for optional CPU guard in voice_ctrl!
        cmp     #>BLK_CPU80_THR,a       ; > ~80% ($5A00)
        jle     <awb_chk_ovr
        move    #>$000100,x0            ; 256 blocks (~85 ms sticky hold @ 3 kHz)
        move    x0,y:<Y_LED_CPU80
        cmp     #>BLK_CPU95_THR,a       ; > ~95% ($6C00)
        jle     <awb_chk_ovr
        move    x0,y:<Y_LED_CPU95
awb_chk_ovr:
        ; If Y_BLOCK_READY already fired again while rendering, flag definite overrun!
        move    y:<Y_BLOCK_READY,a
        tst     a
        jeq     <awb_led_hold
        move    #>$000100,x0
        move    x0,y:<Y_LED_CPU80
        move    x0,y:<Y_LED_CPU95

awb_led_hold:
        clr     a
        move    y:<Y_LED_CPU80,a1
        tst     a
        jeq     <awb_led95
        sub     #$01,a
        move    a1,y:<Y_LED_CPU80
        bset    #$01,x:<<M_PRRC         ; In1 Clip: >80% block CPU
awb_led95:
        clr     a
        move    y:<Y_LED_CPU95,a1
        tst     a
        jeq     <awb_done
        sub     #$01,a
        move    a1,y:<Y_LED_CPU95
        bset    #$02,x:<<M_PRRC         ; In2 Sig: >95% / overrun
awb_done:
        rts

; -----------------------------------------------------------------------------
; Shared Stereo 16-Sample Volume-Ramp Output Helper (TX1 Main & TX2 Phones)
; Inputs: r2 = dest interleaved Y-RAM TX buffer, b = vol_cur, y1 = vol_step
; Output: b  = updated vol_cur after 16 samples
; -----------------------------------------------------------------------------
awb_scale_stereo:
        move    #>Y_MIX_BUF_L,r4
        move    #>Y_MIX_BUF_R,r0
        nop
        nop
        do      #$10,awb_ss_end
        add     y1,b
        move    b,y0
        move    y:(r4)+,x0
        mpy     x0,y0,a   y:(r0)+,x0
        move    a,y:(r2)+               ; Out L
        mpy     x0,y0,a
        move    a,y:(r2)+               ; Out R
awb_ss_end:
        rts
