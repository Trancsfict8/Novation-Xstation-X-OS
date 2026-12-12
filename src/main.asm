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

        org     P:$003e
        jsr     >audio_isr              ; ESAI Transmit Last Slot Interrupt (TLIE)

; =============================================================================
; Stage 4 Stereo EQ in Unused Flash-Backed IVT Pocket (P:$0040 .. P:$00FF)
; =============================================================================
        org     P:$0040
        include "inc/fx_eq.inc"

; =============================================================================
; Boot Entry & Modular Engine Includes (P:$0100 ..)
; =============================================================================
        org     P:$0100
start:
        include "inc/hw_init.inc"
        include "inc/hi08.inc"
        include "inc/audio_io.inc"
        include "inc/voice_ctrl.inc"
        include "inc/osc_engine.inc"
        include "inc/filter_zdf.inc"
        include "inc/voice_audio.inc"
        include "inc/fx_dist.inc"

; =============================================================================
; Main 16-Sample Ping-Pong Audio & Continuous HI08 Dispatch Loop
; =============================================================================
main_block_loop:
        jsr     <hi08_poll              ; Drain HI08 continuously while awaiting next block!
        move    y:<Y_BLOCK_READY,a
        tst     a
        jeq     <main_block_loop

        ; Acknowledge block boundary & start hardware CPU-load timer + scope pin
        clr     a
        move    a,y:<Y_BLOCK_READY
        bset    #$08,x:<<M_PDRC         ; Scope debug pin high during block render
        movep   x:<<M_TCR1,a
        move    a1,y:<Y_BLK_TCR1_S

        ; 1. Block-rate (fs/16 = 3 kHz) voice control, pots & optional CPU guard
        jsr     <ctrl_update_block

        ; 2. Render 8 polyphonic voices (16 samples) into Y_MIX_BUF_L/R
        jsr     <render_block_8_voices

        ; 2b. Stage 4 Stereo FX: 2x Oversampled Distortion -> 3-Band TPT EQ (True Bypass)
        jsr     <fx_process_block

        ; 3. Soft-clip limiter, Main/Phones vol ramp -> inactive TX0/1/2 + LEDs
        jsr     <audio_write_block

        bclr    #$08,x:<<M_PDRC         ; Scope debug pin low
        jmp     <main_block_loop
