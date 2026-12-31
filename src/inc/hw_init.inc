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
        move    #<0,y0
        move    #>$001c00,x1
        do      x1,clr_xy_end
        move    y0,x:(r0)
        move    y0,y:(r0)+
clr_xy_end:
        move    #>$001800,x1
        rep     x1
        move    y0,x:(r0)+

        ; Populate zero-page constant/pointer pool X:$0008..$001C (21 words; preserves y0=0!)
        jsr     <boot_init_zp_pool

        ; Clear entire 256K external SRAM ($040000..$07FFFF: #<4 loads MSB $040000 = 262,144w!)
        move    x:<X_P_WTBASE,r0
        move    #<4,x1
        rep     x1
        move    y0,x:(r0)+

        ; --- Generate 1024-sample Sine LUT at X:$1000..X:$13FF (peak 0.5 Q23) ---
        ; Symplectic quadrature oscillator (max error < -82 dB, zero P-RAM table bloat)
        move    x:<X_P_SINE,r0
        move    #<0,y0              ; sin(0) = 0
        move    #<$40,y1            ; cos(0) = +0.5 (6 dB headroom, 1w!)
        move    #>$00c910,x0        ; 2*pi/1024 in Q23
        do      #$400,gen_sine_end
        tfr     y0,b      y0,x:(r0)+
        mac     x0,y1,b
        move    b,y0
        move    y1,b
        mac     -y0,x0,b
        move    b,y1
gen_sine_end:

        ; --- HI08 Host Port & GPIO (keep y0 = 0 across peripheral zero-inits!) ---
        move    #<0,y0
        bclr    #$04,x:<<M_HPCR
        bset    #$00,x:<<M_HPCR
        movep   #>$00c000,x:<<M_HDDR
        movep   y0,x:<<M_HDR

        ; --- DMA Channels 0..4 (Ping-Pong ESAI Audio I/O) & DMA5 ---
        ; Hardware starts on Half 0; ESAI TE/RE disabled until below so DE=1 inline is safe!
        move    #<$02,r1
        movep   r1,x:<<M_DCO0
        movep   #>$ffffa8,x:<<M_DSR0
        movep   #>Y_DMA_RX0_H0,x:<<M_DDR0
        movep   #>$a85ac4,x:<<M_DCR0

        movep   r1,x:<<M_DCO4
        movep   #>$ffffa9,x:<<M_DSR4
        movep   #>Y_DMA_RX1_H0,x:<<M_DDR4
        movep   #>$a85ac4,x:<<M_DCR4

        ; Contiguous descending DMA1..3 setup (M_DSR1=$FFFFEB .. M_DCR3=$FFFFE0)
        move    #>M_DSR1,r0
        move    #>$a86251,x0
        move    #>Y_DMA_TX0_H0,a
        move    #>$ffffa0,b
        do      #$03,init_dma_tx_end
        move    a1,x:(r0)-          ; M_DSR1/2/3
        move    b1,x:(r0)-          ; M_DDR1/2/3 ($FFFFA0..$FFFFA2 = M_TX0..2)
        move    r1,x:(r0)-          ; M_DCO1/2/3 (2)
        move    x0,x:(r0)-          ; M_DCR1/2/3 ($A86251, DE=1!)
        add     #>$000080,a         ; DSR += $80 (32 stereo frames x 2 halves)
        add     #$01,b              ; DDR += 1
init_dma_tx_end:

        move    #>Y_DMA_TX1_H0,x0
        move    x0,y:<Y_DAX_PTR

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
        move    #>$ffffa0,r0            ; Zero M_TX0..M_TX2 ($FFFFA0..$FFFFA2, saves 2w!)
        rep     #$03
        move    y0,x:(r0)+
        movep   #>$817d07,x:<<M_TCR
        movep   #>$017d03,x:<<M_RCR

        ; --- Port E Bit-Banged AKM CODEC SPI Init & Timers ---
        movep   #>$000000,y:<<M_PCRE
        movep   #>$0000db,y:<<M_PRRE
        movep   #>$002800,x:<<M_TCSR0
        movep   #>$000000,x:<<M_PDRC
        movep   #>$000043,y:<<M_PDRE
        jsr     <codec_delay
        move    #>$00a260,a
        jsr     <codec_spi_send
        move    #>$00a30d,a
        jsr     <codec_spi_send
        move    #>$00a103,a
        jsr     <codec_spi_send

        ; --- Enable Timer 1, ESAI IPL 0, Unmask IRQs, Clear HF3 (Boot Ready) ---
        move    #<$01,a1
        movep   a1,x:<<M_TCSR1
        movep   a1,x:<<M_IPRP
        andi    #$7c,mr
        bclr    #$04,x:<<M_HCR
        jmp     <boot_handshake

boot_init_zp_pool:
        move    #>p_zp_pool,r0
        move    #<X_P_ONE,r1
        do      #$15,bio_zp_end
        movem   p:(r0)+,x0
        move    x0,x:(r1)+
bio_zp_end:
        rts

p_zp_pool:
        dc      $7fffff                 ; X_P_ONE
        dc      Y_MIX_BUF_L             ; X_P_MIXL
        dc      X_SINE_LUT              ; X_P_SINE
        dc      X_OSC_BUF               ; X_P_OSCBUF
        dc      X_PH_BUF                ; X_P_PHBUF
        dc      Y_VOICE_MIX             ; X_P_VMIX
        dc      X_OSC2_BUF              ; X_P_OSC2BUF
        dc      Y_SS_ACC                ; X_P_SSACC
        dc      Y_MIX_BUF_R             ; X_P_MIXR
        dc      X_VSTATE_BASE           ; X_P_VSTATE
        dc      $11eb85                 ; X_P_11EB85
        dc      $000100                 ; X_P_0100
        dc      X_WT_BASE               ; X_P_WTBASE
        dc      Y_FX_EQ_L               ; X_P_EQL
        dc      X_EQ_CONSTS             ; X_P_EQC
        dc      Y_INV_LUT               ; X_P_INVLUT
        dc      Y_FILT_BASE_SM          ; X_P_FBSM
        dc      $555555                 ; X_P_555555
        dc      $ffffff                 ; X_P_FFFFFF
        dc      $7fc000                 ; X_P_7FC000
        dc      X_MIP_CLEAN             ; X_P_MIPCLN

codec_delay:
        rep     #$64
        nop
        rts

codec_spi_send:
        bclr    #$00,y:<<M_PDRE
        jsr     <codec_delay
        do      #$10,codec_spi_loop_end
        brset   #$0f,a1,codec_spi_hi
        bclr    #$07,y:<<M_PDRE
        jmp     <codec_spi_clk
codec_spi_hi:
        bset    #$07,y:<<M_PDRE
codec_spi_clk:
        bclr    #$06,y:<<M_PDRE
        jsr     <codec_delay
        bset    #$06,y:<<M_PDRE
        jsr     <codec_delay
        lsl     a
codec_spi_loop_end:
        bset    #$00,y:<<M_PDRE
        jmp     <codec_delay
