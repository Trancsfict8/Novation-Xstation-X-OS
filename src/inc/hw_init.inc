; =============================================================================
; Hardware Initialization (src/inc/hw_init.inc)
; Lifted verbatim from verified stock DSP56367 boot sequence (docs/hw_init.md).
; =============================================================================

hw_init:
        ; --- Core PLL (174 MHz) & External SRAM Bus ---
        movep   #>$0d001c,x:<<M_PCTL
        movep   #>$000082,x:<<M_BCR
        movep   #>$040631,x:<<M_AAR0
        movep   #>$020731,x:<<M_AAR1
        movec   #<0,sp
        movec   #<0,sc
        nop

        ; --- Linear Addressing (M0..M7 = $FFFF) & Clear Internal X/Y RAM ---
        movec   #>$00ffff,m0
        movec   m0,m1
        movec   m0,m2
        movec   m0,m3
        movec   m0,m4
        movec   m0,m5
        movec   m0,m6
        movec   m0,m7

        move    #<0,r0
        move    #<0,x0
        move    #>$001c00,x1
        do      x1,clr_xy_end
        move    x0,x:(r0)
        move    x0,y:(r0)+
clr_xy_end:
        move    #>$001800,x1
        do      x1,clr_x_hi_end
        move    x0,x:(r0)+
clr_x_hi_end:

        ; Clear 4 words at external SRAM base (x0=0 and m0=$FFFF already set above!)
        move    #>$040000,r0
        move    #<4,x1
        do      x1,clr_ext_end
        move    x0,x:(r0)+
clr_ext_end:

        ; --- Generate 1024-sample Sine LUT at X:$1000..X:$13FF (peak 0.5 Q23) ---
        ; Symplectic quadrature oscillator (max error < -82 dB, zero P-RAM table bloat)
        move    #>X_SINE_LUT,r0
        move    #<0,y0              ; sin(0) = 0
        move    #>$400000,y1        ; cos(0) = +0.5 (6 dB headroom)
        move    #>$00c910,x0        ; 2*pi/1024 in Q23
        do      #$400,gen_sine_end
        move    y0,x:(r0)+
        move    y0,b
        mac     x0,y1,b
        nop
        move    b,y0
        move    y1,b
        mac     -y0,x0,b
        nop
        move    b,y1
gen_sine_end:

        ; --- HI08 Host Port & GPIO (keep y0 = 0 across peripheral zero-inits!) ---
        move    #<0,y0
        bclr    #$04,x:<<M_HPCR
        bset    #$00,x:<<M_HPCR
        movep   #>$00c000,x:<<M_HDDR
        movep   y0,x:<<M_HDR

        ; --- DMA Channels 0..4 (16-Sample Ping-Pong ESAI Audio I/O) & DMA5 ---
        ; Hardware starts on Half 0 (Y:$1000..$111F); audio_isr swaps halves every 16 frames.
        move    #>$000002,x1
        movep   #>$285ac4,x:<<M_DCR0
        movep   x1,x:<<M_DCO0
        movep   #>$ffffa8,x:<<M_DSR0
        movep   #>Y_DMA_RX0_H0,x:<<M_DDR0

        movep   #>$285ac4,x:<<M_DCR4
        movep   x1,x:<<M_DCO4
        movep   #>$ffffa9,x:<<M_DSR4
        movep   #>Y_DMA_RX1_H0,x:<<M_DDR4

        move    #>$286251,x0
        movep   x0,x:<<M_DCR1
        movep   x1,x:<<M_DCO1
        movep   #>$ffffa0,x:<<M_DDR1
        movep   #>Y_DMA_TX0_H0,x:<<M_DSR1

        movep   x0,x:<<M_DCR2
        movep   x1,x:<<M_DCO2
        movep   #>$ffffa1,x:<<M_DDR2
        movep   #>Y_DMA_TX1_H0,x:<<M_DSR2

        movep   x0,x:<<M_DCR3
        movep   x1,x:<<M_DCO3
        movep   #>$ffffa2,x:<<M_DDR3
        movep   #>Y_DMA_TX2_H0,x:<<M_DSR3

        move    #>Y_DMA_TX1_H0,x0
        move    x0,y:<Y_DAX_PTR

        bset    #$17,x:<<M_DCR0
        bset    #$17,x:<<M_DCR1
        bset    #$17,x:<<M_DCR2
        bset    #$17,x:<<M_DCR3
        bset    #$17,x:<<M_DCR4

        movep   #>$2882c4,x:<<M_DCR5
        movep   #>$0003e8,x:<<M_DCO5
        movep   #>$ffffc6,x:<<M_DSR5
        movep   y0,x:<<M_DDR5

        ; --- ESAI & Port C Configuration ---
        movep   #>$0cc306,x:<<M_TCCR
        movep   #>$817d00,x:<<M_TCR
        movep   #>$0cc306,x:<<M_RCCR
        movep   #>$017d00,x:<<M_RCR
        movep   #>$000040,x:<<M_SAICR
        movep   #>$000ed8,x:<<M_PCRC
        movep   #>$000fd8,x:<<M_PRRC    ; ESAI + bit8 debug out; bits 0,1,2,5 LEDs OFF
        movep   #>$000000,x:<<M_TX0
        movep   #>$000000,x:<<M_TX1
        movep   #>$000000,x:<<M_TX2
        movep   #>$817d07,x:<<M_TCR
        movep   #>$017d03,x:<<M_RCR

        ; --- Port E Bit-Banged AKM CODEC SPI Init & Timers ---
        movep   #>$000000,y:<<M_PCRE
        movep   #>$0000db,y:<<M_PRRE
        move    #>$002800,x0
        move    x0,x:>M_TCSR0
        movep   #>$000000,x:<<M_PDRC
        movep   #>$000043,y:<<M_PDRE
        bsr     codec_delay
        move    #>$00a260,a
        bsr     codec_spi_send
        move    #>$00a30d,a
        bsr     codec_spi_send
        move    #>$00a103,a
        bsr     codec_spi_send

        ; --- Enable Timer 1, ESAI IPL 0, Unmask IRQs, Clear HF3 (Boot Ready) ---
        movep   #>$000001,x:<<M_TCSR1
        movep   #>$000001,x:<<M_IPRP
        andi    #$7c,mr
        bclr    #$04,x:<<M_HCR
        jmp     >boot_handshake

codec_delay:
        do      #$64,codec_delay_end
        nop
codec_delay_end:
        rts

codec_spi_send:
        movep   #>$000042,y:<<M_PDRE
        bsr     codec_delay
        do      #$10,codec_spi_loop_end
        brset   #$0f,a1,codec_spi_hi
        bclr    #$07,y:<<M_PDRE
        bra     codec_spi_clk
codec_spi_hi:
        bset    #$07,y:<<M_PDRE
codec_spi_clk:
        bclr    #$06,y:<<M_PDRE
        bsr     codec_delay
        bset    #$06,y:<<M_PDRE
        bsr     codec_delay
        lsl     a
        nop
codec_spi_loop_end:
        movep   #>$000043,y:<<M_PDRE
        bsr     codec_delay
        rts
