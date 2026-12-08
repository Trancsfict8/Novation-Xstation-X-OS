; =============================================================================
; Novation X-Station Clean-Room DSP56367 Firmware — Stage 1 (8-Voice Poly Core)
; =============================================================================
; Modular clean-room DSP56367 firmware built from scratch:
;   - src/inc/defs.inc       : Hardware registers, H8S X/Y contract, private RAM
;   - src/inc/hw_init.inc    : Verbatim hardware init (PLL, SRAM, DMA, ESAI, CODEC)
;   - src/inc/hi08.inc       : Mandatory H8S boot handshake & polled HI08 bridge
;   - src/inc/voice_ctrl.inc : 16-slot fs/16 scheduler (Voices 0..7, Pots, ADSR,
;                              LFO1/2, Portamento, <0.1c Concert Pitch via Y:$0600)
;   - src/inc/voice_audio.inc: 8-voice x 3-osc audio render, click-free amp ramp,
;                              cubic soft-clip limiter, ESAI TX0/1/2 routing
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
; Boot Entry & Modular Engine Includes (P:$0100 ..)
; =============================================================================
        org     P:$0100
start:
        include "inc/hw_init.inc"
        include "inc/hi08.inc"
        include "inc/voice_ctrl.inc"
        include "inc/voice_audio.inc"

; =============================================================================
; Real-Time Audio ISR (ESAI Transmit Last Slot @ 44.1 kHz / 48 kHz)
; =============================================================================
audio_isr:
        bset    #$08,x:<<M_PDRC         ; Debug / CPU-load measurement pin high

        ; --- Save full register context (Y:$0570 .. Y:$0588) ---
        move    x0,y:>Y_ISR_SAVE_X0
        movec   m0,x0
        move    x0,y:>Y_ISR_SAVE_M0
        movec   #>$00ffff,m0
        move    r0,y:>Y_ISR_SAVE_R0
        move    #>Y_ISR_SAVE_BASE,r0
        nop
        nop
        move    r1,y:(r0)+
        move    r2,y:(r0)+
        move    r3,y:(r0)+
        move    r4,y:(r0)+
        move    r5,y:(r0)+
        move    r6,y:(r0)+
        move    r7,y:(r0)+
        move    n0,y:(r0)+
        move    n1,y:(r0)+
        move    n2,y:(r0)+
        move    n3,y:(r0)+
        move    n4,y:(r0)+
        move    n5,y:(r0)+
        move    x1,y:(r0)+
        move    y0,y:(r0)+
        move    y1,y:(r0)+
        move    a0,y:(r0)+
        move    a1,y:(r0)+
        move    a2,y:(r0)+
        move    b0,y:(r0)+
        move    b1,y:(r0)+
        move    b2,y:(r0)

        ; --- 1. Sample-Rate Measurement via Timer 1 (Mandatory for H8S Y:$0044) ---
        movep   x:<<M_TCR1,a
        move    y:>Y_TMR_PREV,x0
        move    a,y:>Y_TMR_PREV
        sub     x0,a
        move    a1,y:>Y_TMR_PERIOD

        ; --- 2. Service HI08 Host Read/Write Bridge (Always Active) ---
        jsr     >hi08_poll

        ; --- 3. Reload ESAI Audio DMA0..4 Pointers for Next Stereo Frame ---
        movep   #>$000054,x:<<M_DDR0
        movep   #>$000056,x:<<M_DDR4
        movep   #>$000058,x:<<M_DSR1
        movep   #>$00005a,x:<<M_DSR2
        movep   #>$00005c,x:<<M_DSR3

        ; --- 4. Gate Synth Engine Until H8S Boot & LUT Upload Complete ---
        move    y:<Y_BOOT_READY,a
        tst     a
        jeq     >isr_boot_mute

        ; --- 5. Run 16-Slot Voice Control Scheduler (fs/16) ---
        jsr     >sched_tick

        ; --- 6. Render 8 Polyphonic Voices -> ESAI TX0/1/2 + Synth Bus ---
        jsr     >render_8_voices
        jmp     >isr_dax_out

isr_boot_mute:
        clr     a
        move    a,y:>Y_SYNTH_BUS_L
        move    a,y:>Y_SYNTH_BUS_R
        move    a,y:>Y_DMA_TX0_L
        move    a,y:>Y_DMA_TX0_R
        move    a,y:>Y_DMA_TX1_L
        move    a,y:>Y_DMA_TX1_R
        move    a,y:>Y_DMA_TX2_L
        move    a,y:>Y_DMA_TX2_R

        ; --- 7. DAX (S/PDIF Digital Audio Out) & Lazy Init (Verbatim Stock) ---
isr_dax_out:
        move    x:>M_XSTR,y0
        move    y:>Y_SYNTH_BUS_L,x0
        move    x0,x:>M_XDAT0
        move    y:>Y_SYNTH_BUS_R,x0
        move    x0,x:>M_XDAT1

        move    y:>Y_DAX_FRAME,a
        btst    #$02,y0
        jcc     >dax_inc_frame
        move    #>$0000be,a
dax_inc_frame:
        add     #$01,a
        cmp     #>$0000c0,a
        jne     >dax_store_frame
        clr     a
dax_store_frame:
        move    a,y:>Y_DAX_FRAME
        clr     b
        cmp     #$18,a
        jne     >dax_write_cs
        move    y:>Y_TMR_PERIOD,a
        cmp     #>SR_THRESHOLD,a
        jgt     >dax_write_cs
        move    #>$009000,b
dax_write_cs:
        movep   b,x:<<M_XCS

        movep   x:<<M_PCRD,a
        and     #$03,a
        nop
        move    a1,a
        cmp     #$03,a
        jeq     >dax_ready
        movep   #>$000008,x:<<M_XCTR
        movep   #>$000003,x:<<M_PRRD
        movep   #>$000003,x:<<M_PCRD
dax_ready:

        ; --- 8. Clean Front-Panel Activity LEDs (PRRC bits 0,1,2,5; off at idle) ---
        ;   PRRC bit 0 (In1 Sig)  = Active synth audio (|Y_SYNTH_BUS_L| > $000400)
        ;   PRRC bit 5 (In2 Clip) = Master bus hot/soft-clipping (|Y_SYNTH_BUS_L| > $680000)
        bclr    #$00,x:<<M_PRRC
        bclr    #$01,x:<<M_PRRC
        bclr    #$02,x:<<M_PRRC
        bclr    #$05,x:<<M_PRRC
        move    y:>Y_SYNTH_BUS_L,a
        abs     a
        cmp     #>$000400,a
        jle     >led_done
        bset    #$00,x:<<M_PRRC
        cmp     #>$680000,a
        jle     >led_done
        bset    #$05,x:<<M_PRRC
led_done:

        ; --- Restore full register context and return from interrupt ---
        move    #>Y_ISR_SAVE_TOP,r0
        nop
        nop
        move    y:(r0)-,b2
        move    y:(r0)-,b1
        move    y:(r0)-,b0
        move    y:(r0)-,a2
        move    y:(r0)-,a1
        move    y:(r0)-,a0
        move    y:(r0)-,y1
        move    y:(r0)-,y0
        move    y:(r0)-,x1
        move    y:(r0)-,n5
        move    y:(r0)-,n4
        move    y:(r0)-,n3
        move    y:(r0)-,n2
        move    y:(r0)-,n1
        move    y:(r0)-,n0
        move    y:(r0)-,r7
        move    y:(r0)-,r6
        move    y:(r0)-,r5
        move    y:(r0)-,r4
        move    y:(r0)-,r3
        move    y:(r0)-,r2
        move    y:(r0)-,r1
        move    y:>Y_ISR_SAVE_R0,r0
        move    y:>Y_ISR_SAVE_M0,x0
        movec   x0,m0
        move    y:>Y_ISR_SAVE_X0,x0
        nop
        bclr    #$08,x:<<M_PDRC         ; Debug / CPU-load measurement pin low
        rti
