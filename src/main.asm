; =============================================================================
; Novation X-Station Clean-Room DSP56367 Firmware — Stage 2 (16-Sample Block)
; =============================================================================
; 16-Sample Ping-Pong ESAI DMA Block Architecture (0.33 ms latency @ 48 kHz):
;   - src/inc/defs.inc       : Hardware registers, H8S X/Y contract, ping-pong RAM
;   - src/inc/hw_init.inc    : Verbatim hardware init (PLL, SRAM, DMA, ESAI, CODEC)
;   - src/inc/hi08.inc       : Mandatory H8S boot handshake & main-loop HI08 bridge
;   - src/inc/audio_io.inc   : Minimal ESAI TLIE ISR (< 2% CPU) & TX0/1/2 block out
;   - src/inc/voice_ctrl.inc : Block-rate (fs/16) voice control, envelope pickup, pots
;   - src/inc/osc_engine.inc : 17-wave DO #16 block oscillator engine + boot tables
;   - src/inc/voice_audio.inc: 8-voice 16-sample block render (Sync, Ring, TZFM, Noise)
; =============================================================================

        include "inc/defs.inc"

; =============================================================================
; Interrupt Vector Table (P:$0000 .. P:$00FF)
; =============================================================================
        org     P:$0000
        bset    #$04,x:<<M_HCR          ; Set HF3 = 1 immediately on reset (boot busy)
        jmp     <start                  ; Jump to P:$0100

; =============================================================================
; Master Output Brickwall Safety Limiter in Unused IVT Pocket (P:$0002 .. P:$003D)
; Stereo-linked peak detector on Y_MIX_BUF_L/R[16], -3 dBFS ($5A8279) ceiling,
; instant attack (0 overshoot), ~21 ms smooth release. Preserves r1, r2, r3!
; =============================================================================
        org     P:$0002
awb_master_limiter:
        clr     b         x:<X_P_MIXL,r4 ; b = max(|L|, |R|) across 64 words | load Y_MIX_BUF_L
        do      #$40,aml_pk_end
        move    y:(r4)+,a
        abs     a
        max     a,b
aml_pk_end:
        move    x:<X_P_ONE,a            ; Default g_tgt = 1.0 (transparent!)
        cmp     #>$5a8279,b             ; Peak > -3 dBFS ($5A8279 = 0.7071)?
        jle     <aml_env
        tfr     b,a       #>$5a8279,b   ; a = blk_peak, b = ceiling (-3 dBFS)
        move    r2,y:<Y_TMP8            ; Preserve r2 (TX1 ptr clobbered by vc_div_q23!)
        jsr     <vc_div_q23             ; a = 0.7071 / blk_peak in (0.707, 1.0)
        move    y:<Y_TMP8,r2
aml_env:
        move    x:<X_LIM_GAIN,x0        ; Current limiter gain
        cmp     x0,a                    ; g_tgt < cur? (Attack!)
        jlt     <aml_st
        sub     x0,a                    ; Release: cur += (g_tgt - cur) >> 5 (~21 ms @ 1.5 kHz)
        asr     #$05,a,a
        add     x0,a
        cmp     #>$7ff800,a
        jlt     <aml_st
        move    x:<X_P_ONE,a
aml_st:
        move    a,x:<X_LIM_GAIN
        cmp     #>$7fffff,a
        jeq     <aml_done               ; Unity gain -> 0 audio-rate cycles!
        move    x:<X_P_MIXL,r4
        move    a,y0                    ; Hides r4 AGU latency (with DO below)!
        do      #$40,aml_app_end
        move    y:(r4),x0
        mpy     x0,y0,a
        move    a,y:(r4)+
aml_app_end:
aml_done:
        rts

; -----------------------------------------------------------------------------
; Shared 5-Cycle Cubic Soft-Clipper: a = 1.5*a - 0.5*a^3 (IVT Pocket 1)
; Used by audio_io.inc limiter, osc_w10_wavefold & fx_dist.inc! Preserves y1,r0..r5.
; -----------------------------------------------------------------------------
fz_sat:
        move    a,x0
        mpy     x0,x0,a                 ; x^2
        move    a,x1
        mpy     -x1,x0,a                ; -x^3
        asr     a         #<$60,y0      ; -0.5 * x^3 | load 0.75 Q23 (1w!)
        mac     x0,y0,a
        mac     x0,y0,a                 ; 1.5*x - 0.5*x^3
        rts

; Shared 256-word X-RAM zero helper for boot wavetable & mipmap generators (IVT1)
bio_clr_256:
        move    r6,r0
        move    #<0,x0
        rep     #$100
        move    x0,x:(r0)+
        rts

; Asymmetric 7-Saw JP-8000 Supersaw Detune Ratios (relocated into IVT1 tail!)
p_ss_ratios:
        dc      $000000                 ;  0.00000000 (center)
        dc      $f1eac3                 ; -0.11002313 (outer -)
        dc      $f7f368                 ; -0.06288439 (mid -)
        dc      $fd8041                 ; -0.01952356 (inner -)
        dc      $028c7c                 ; +0.01991221 (inner +)
        dc      $07f509                 ; +0.06216538 (mid +)
        dc      $0dc100                 ; +0.10745242 (outer +)

        org     P:$003e
        jsr     >audio_isr              ; ESAI Transmit Last Slot Interrupt (TLIE)

; =============================================================================
; Stage 4 Stereo EQ in Unused Flash-Backed IVT Pocket (P:$0040 .. P:$00FF)
; =============================================================================
        org     P:$0040
        include "inc/fx_eq.inc"

; =============================================================================
; Boot Entry & Modular Engine Includes (Stage 2: P:$0100 .. P:$0E4B)
; =============================================================================
        org     P:$0100
start:
        include "inc/hw_init.inc"
        include "inc/hi08.inc"
        include "inc/audio_io.inc"
        include "inc/voice_ctrl.inc"
        include "inc/osc_engine.inc"
        include "inc/filter_zdf.inc"
        include "inc/fx_dist.inc"
        include "inc/fx_phaser.inc"

; =============================================================================
; Stage 3 DSP Boot Overlay (Option A2 Split-Feed: P:$0E4C .. P:$0F33, 232w)
; Hosts voice_audio.inc (206w) + main_block_loop (17w) = 223w spanning ALL FOUR
; Tier 1 Flash pockets (162 + 21 + 31 + 9w) for end-to-end silicon proof!
; =============================================================================
        org     P:$0e4c
        include "inc/voice_audio.inc"

; =============================================================================
; Main 32-Sample Ping-Pong Audio & Continuous HI08 Dispatch Loop
; =============================================================================
main_block_loop:
        jsr     <hi08_poll              ; Drain HI08 continuously while awaiting next block!
        bclr    #$00,y:<Y_BLOCK_READY   ; Atomic test-and-clear of block ready flag!
        jcc     <main_block_loop

        ; Start hardware CPU-load timer + scope pin
        bset    #$08,x:<<M_PDRC         ; Scope debug pin high during block render
        movep   x:<<M_TCR1,a
        move    a1,y:<Y_BLK_TCR1_S

        ; 1. Block-rate (fs/32 = 1.5 kHz) voice control, pots & optional CPU guard
        jsr     <ctrl_update_block

        ; 2. Render 8 polyphonic voices (32 samples) into Y_MIX_BUF_L/R
        jsr     <render_block_8_voices

        ; 2b. Stage 4 Stereo FX: 2x Oversampled Distortion -> 3-Band TPT EQ (True Bypass)
        jsr     <hi08_poll              ; Extra drain ahead of FX (>= 24 kHz floor!)
        jsr     <fx_process_block

        ; 3. Soft-clip limiter, Main/Phones vol ramp -> inactive TX0/1/2 + LEDs
        jsr     <audio_write_block

        bclr    #$08,x:<<M_PDRC         ; Scope debug pin low
        jmp     <main_block_loop
