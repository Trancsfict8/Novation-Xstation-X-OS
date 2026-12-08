; =============================================================================
; Novation X-Station Clean-Room DSP56367 Firmware ("Hello World")
; =============================================================================
; Milestones implemented:
;   - Milestone 1: Verbatim hardware init (PLL 174 MHz, SRAM/AAR, HI08, DMA0-5,
;                  ESAI, bit-banged AKM CODEC SPI unmute, Timer 1, DAX S/PDIF),
;                  mandatory H8S boot handshake (HF3, Y:$0FFF, Y:$002C, Y:$002B,
;                  Y:$0044), and clean 440.00 Hz phase-accumulator sine wave
;                  (auto-compensated for both 44.1 kHz and 48 kHz).
;   - Milestone 2: Verbatim polled HI08 X/Y RAM bridge (HRX/HTX) wired to
;                  physical front-panel knobs:
;                    * Reverb Level (X:$04C2)  - ALWAYS LIVE on boot (440..1120 Hz)
;                    * Filter Cutoff (X:$006B) - LIVE after pressing any key
;                    * Main Volume (X:$0021)   - Controls Main Analog Out level
;                    * Phones Volume (X:$0022) - Controls Headphones Out level
; =============================================================================

; --- Peripheral Register Equates (DSP56367 Internal I/O) ---
M_IPRP          equ     $fffffe     ; Peripheral Interrupt Priority Register
M_PCTL          equ     $fffffd     ; PLL Control Register
M_BCR           equ     $fffffb     ; Bus Control Register
M_AAR0          equ     $fffff9     ; Address Attribute Register 0 (External SRAM)
M_AAR1          equ     $fffff8     ; Address Attribute Register 1 (Preamp Latch)

M_DSR0          equ     $ffffef     ; DMA0 Source (ESAI RX0)
M_DDR0          equ     $ffffee     ; DMA0 Dest   (Y:$0054)
M_DCO0          equ     $ffffed     ; DMA0 Count  (2)
M_DCR0          equ     $ffffec     ; DMA0 Control

M_DSR1          equ     $ffffeb     ; DMA1 Source (Y:$0058)
M_DDR1          equ     $ffffea     ; DMA1 Dest   (ESAI TX0)
M_DCO1          equ     $ffffe9     ; DMA1 Count  (2)
M_DCR1          equ     $ffffe8     ; DMA1 Control

M_DSR2          equ     $ffffe7     ; DMA2 Source (Y:$005A)
M_DDR2          equ     $ffffe6     ; DMA2 Dest   (ESAI TX1 - Main Out)
M_DCO2          equ     $ffffe5     ; DMA2 Count  (2)
M_DCR2          equ     $ffffe4     ; DMA2 Control

M_DSR3          equ     $ffffe3     ; DMA3 Source (Y:$005C)
M_DDR3          equ     $ffffe2     ; DMA3 Dest   (ESAI TX2 - Headphones)
M_DCO3          equ     $ffffe1     ; DMA3 Count  (2)
M_DCR3          equ     $ffffe0     ; DMA3 Control

M_DSR4          equ     $ffffdf     ; DMA4 Source (ESAI RX1)
M_DDR4          equ     $ffffde     ; DMA4 Dest   (Y:$0056)
M_DCO4          equ     $ffffdd     ; DMA4 Count  (2)
M_DCR4          equ     $ffffdc     ; DMA4 Control

M_DSR5          equ     $ffffdb     ; DMA5 Source (HI08 HRX)
M_DDR5          equ     $ffffda     ; DMA5 Dest
M_DCO5          equ     $ffffd9     ; DMA5 Count
M_DCR5          equ     $ffffd8     ; DMA5 Control

M_PCRD          equ     $ffffd7     ; Port D Control (DAX)
M_PRRD          equ     $ffffd6     ; Port D Direction (DAX)
M_XSTR          equ     $ffffd4     ; DAX Status Register
M_XDAT1         equ     $ffffd3     ; DAX Audio Data Right
M_XDAT0         equ     $ffffd2     ; DAX Audio Data Left
M_XCS           equ     $ffffd1     ; DAX Non-Audio / Channel Status
M_XCTR          equ     $ffffd0     ; DAX Control Register

M_HDR           equ     $ffffc9     ; HI08 GPIO Data Register
M_HDDR          equ     $ffffc8     ; HI08 GPIO Direction Register
M_HTX           equ     $ffffc7     ; HI08 Host Transmit Register (DSP -> H8S)
M_HRX           equ     $ffffc6     ; HI08 Host Receive Register  (H8S -> DSP)
M_HPCR          equ     $ffffc4     ; HI08 Host Port Control Register
M_HSR           equ     $ffffc3     ; HI08 Host Status Register
M_HCR           equ     $ffffc2     ; HI08 Host Control Register (bit 4 = HF3)

M_PCRC          equ     $ffffbf     ; Port C Control Register (ESAI + LEDs)
M_PRRC          equ     $ffffbe     ; Port C Direction Register
M_PDRC          equ     $ffffbd     ; Port C Data Register (bit 8 = ISR debug)
M_RCCR          equ     $ffffb8     ; ESAI Receive Clock Control
M_RCR           equ     $ffffb7     ; ESAI Receive Control
M_TCCR          equ     $ffffb6     ; ESAI Transmit Clock Control
M_TCR           equ     $ffffb5     ; ESAI Transmit Control
M_SAICR         equ     $ffffb4     ; ESAI Common Control
M_RX1           equ     $ffffa9     ; ESAI Receive Data 1
M_RX0           equ     $ffffa8     ; ESAI Receive Data 0
M_TX2           equ     $ffffa2     ; ESAI Transmit Data 2
M_TX1           equ     $ffffa1     ; ESAI Transmit Data 1
M_TX0           equ     $ffffa0     ; ESAI Transmit Data 0

M_PCRE          equ     $ffff9f     ; Port E Control (Y space - CODEC SPI)
M_PRRE          equ     $ffff9e     ; Port E Direction (Y space)
M_PDRE          equ     $ffff9d     ; Port E Data (Y space)

M_TCSR0         equ     $ffff8f     ; Timer 0 Control/Status
M_TCSR1         equ     $ffff8b     ; Timer 1 Control/Status
M_TCR1          equ     $ffff88     ; Timer 1 Count Register (sample-rate measure)

; --- Clean-Room X/Y RAM Contract (Matched to Stock H8S/2320) ---
X_HI08_PTR      equ     $0000       ; Current auto-increment HI08 address
X_HI08_CMD      equ     $0001       ; Last HI08 command word (bit 15: 0=X, 1=Y)
X_MAIN_VOL      equ     $0021       ; Physical Main Volume pot (0..$7E0200)
X_PHONES_VOL    equ     $0022       ; Physical Headphones Volume pot (0..$7E0200)
X_CUTOFF_V0     equ     $006b       ; Filter Cutoff Voice 0 (live after keypress)
X_REVERB_LVL    equ     $04c2       ; Reverb Level knob (ALWAYS live on boot!)
X_SINE_LUT      equ     $1000       ; 1024-word -12 dBFS sine LUT (X:$1000..$13FF)

Y_BOOT_READY    equ     $002b       ; DSP -> H8S: write $000001 when boot complete
Y_WT_HANDSHAKE  equ     $002c       ; H8S <-> DSP: $800000 ready/ack, $FFFFFF done
Y_TMR_PREV      equ     $0043       ; Previous TCR1 value
Y_TMR_PERIOD    equ     $0044       ; Live sample period (<= $0763 = 48k, > = 44.1k)
Y_DMA_RX0       equ     $0054       ; ESAI RX0 stereo buffer (Y:$54..$55)
Y_DMA_RX1       equ     $0056       ; ESAI RX1 stereo buffer (Y:$56..$57)
Y_DMA_TX0_L     equ     $0058       ; ESAI TX0 (USB/Send) slot 0
Y_DMA_TX0_R     equ     $0059       ; ESAI TX0 (USB/Send) slot 1
Y_DMA_TX1_L     equ     $005a       ; ESAI TX1 (Main Out) slot 0
Y_DMA_TX1_R     equ     $005b       ; ESAI TX1 (Main Out) slot 1
Y_DMA_TX2_L     equ     $005c       ; ESAI TX2 (Headphones) slot 0
Y_DMA_TX2_R     equ     $005d       ; ESAI TX2 (Headphones) slot 1

Y_PHASE_ACC     equ     $0500       ; 24-bit unsigned sine phase accumulator
Y_DAX_FRAME     equ     $0519       ; DAX 192-frame S/PDIF block counter
Y_ISR_SAVE_X0   equ     $057d       ; ISR context save area (Y:$057D..$058A)
Y_ISR_SAVE_M0   equ     $057e
Y_ISR_SAVE_R0   equ     $057f
Y_ISR_SAVE_BASE equ     $0580
Y_ISR_SAVE_TOP  equ     $058a
Y_H8S_LUT_DONE  equ     $0fff       ; Last word written by H8S initial LUT upload

; --- Phase Increments for exact 440.00 Hz (24-bit phase accumulator) ---
; 44.1 kHz: round(440 / 44100 * 2^24) = 167387 = $028DDB
; 48.0 kHz: round(440 / 48000 * 2^24) = 153791 = $0258BF
PHASE_INC_44K1  equ     $028ddb
PHASE_INC_48K   equ     $0258bf
SR_THRESHOLD    equ     $000763     ; Stock midpoint between 48k ($0714) and 44.1k ($07B4)

; =============================================================================
; Interrupt Vector Table (P:$0000 .. P:$00FF)
; =============================================================================
        org     P:$0000
        bset    #$04,x:<<M_HCR      ; Set HF3 = 1 immediately on reset (boot busy)
        jmp     <start              ; Jump to P:$0100

        org     P:$003e
        jsr     >audio_isr          ; ESAI Transmit Last Slot Interrupt (TLIE)

; =============================================================================
; Hardware Initialization (P:$0100 - Lifted Verbatim from Stock DSP56367)
; =============================================================================
        org     P:$0100
start:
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

        ; Clear 4 words at external SRAM base (matches stock P:$010D..P:$0115)
        move    #<0,x0
        move    #>$040000,r0
        movec   #>$00ffff,m0
        move    #<4,x1
        do      x1,clr_ext_end
        move    x0,x:(r0)+
clr_ext_end:

        ; --- Generate 1024-sample -12 dBFS Sine LUT at X:$1000..X:$13FF ---
        ; Uses the stock symplectic quadrature oscillator (max error < -82 dB)
        move    #>X_SINE_LUT,r0
        move    #<0,y0              ; sin(0) = 0
        move    #>$200000,y1        ; cos(0) = +0.25 (-12 dBFS)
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

        ; --- HI08 Host Port & GPIO ---
        bclr    #$04,x:<<M_HPCR
        bset    #$00,x:<<M_HPCR
        movep   #>$00c000,x:<<M_HDDR
        movep   #>$000000,x:<<M_HDR

        ; --- DMA Channels 0..4 (ESAI Stereo Audio I/O) & DMA5 ---
        movep   #>$285ac4,x:<<M_DCR0
        movep   #>$000002,x:<<M_DCO0
        movep   #>$ffffa8,x:<<M_DSR0
        movep   #>$000054,x:<<M_DDR0

        movep   #>$285ac4,x:<<M_DCR4
        movep   #>$000002,x:<<M_DCO4
        movep   #>$ffffa9,x:<<M_DSR4
        movep   #>$000056,x:<<M_DDR4

        movep   #>$286251,x:<<M_DCR1
        movep   #>$000002,x:<<M_DCO1
        movep   #>$ffffa0,x:<<M_DDR1
        movep   #>$000058,x:<<M_DSR1

        movep   #>$286251,x:<<M_DCR2
        movep   #>$000002,x:<<M_DCO2
        movep   #>$ffffa1,x:<<M_DDR2
        movep   #>$00005a,x:<<M_DSR2

        movep   #>$286251,x:<<M_DCR3
        movep   #>$000002,x:<<M_DCO3
        movep   #>$ffffa2,x:<<M_DDR3
        movep   #>$00005c,x:<<M_DSR3

        bset    #$17,x:<<M_DCR0
        bset    #$17,x:<<M_DCR1
        bset    #$17,x:<<M_DCR2
        bset    #$17,x:<<M_DCR3
        bset    #$17,x:<<M_DCR4

        movep   #>$2882c4,x:<<M_DCR5
        movep   #>$0003e8,x:<<M_DCO5
        movep   #>$ffffc6,x:<<M_DSR5
        movep   #>$000000,x:<<M_DDR5

        ; --- ESAI & Port C Configuration ---
        movep   #>$0cc306,x:<<M_TCCR
        movep   #>$817d00,x:<<M_TCR
        movep   #>$0cc306,x:<<M_RCCR
        movep   #>$017d00,x:<<M_RCR
        movep   #>$000040,x:<<M_SAICR
        movep   #>$000ed8,x:<<M_PCRC
        movep   #>$000fff,x:<<M_PRRC
        movep   #>$000000,x:<<M_TX0
        movep   #>$000000,x:<<M_TX1
        movep   #>$000000,x:<<M_TX2
        movep   #>$817d07,x:<<M_TCR     ; Enable TX0/1/2 + TLIE (fires P:$003E)
        movep   #>$017d03,x:<<M_RCR     ; Enable RX0/1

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

        ; --- Enable Timer 1 (Sample-Rate Counter), ESAI IPL 0, Unmask IRQs ---
        movep   #>$000001,x:<<M_TCSR1
        movep   #>$000001,x:<<M_IPRP
        andi    #$7c,mr                 ; Unmask interrupts (ESAI ISR starts!)
        bclr    #$04,x:<<M_HCR          ; Clear HF3 = 0 -> H8S Boot Ready!
        jmp     >boot_handshake

; --- Bit-Banged CODEC SPI Helpers (Verbatim from Stock P:$018D..P:$01A5) ---
codec_delay:
        do      #$64,codec_delay_end
        nop
codec_delay_end:
        rts

codec_spi_send:
        movep   #>$000042,y:<<M_PDRE    ; CS low, SCLK high
        bsr     codec_delay
        do      #$10,codec_spi_loop_end
        brset   #$0f,a1,codec_spi_hi
        bclr    #$07,y:<<M_PDRE         ; SDATA = 0
        bra     codec_spi_clk
codec_spi_hi:
        bset    #$07,y:<<M_PDRE         ; SDATA = 1
codec_spi_clk:
        bclr    #$06,y:<<M_PDRE         ; SCLK low
        bsr     codec_delay
        bset    #$06,y:<<M_PDRE         ; SCLK high (latches bit)
        bsr     codec_delay
        lsl     a
        nop
codec_spi_loop_end:
        movep   #>$000043,y:<<M_PDRE    ; CS high
        bsr     codec_delay
        rts

; =============================================================================
; Mandatory H8S Boot Handshake & Main Idle Loop
; =============================================================================
; H8S Boot Protocol (verified from stock ROM 0x149FC & 0x11B14..0x11C1A):
;   1. H8S writes LUTs to Y:$0600..$09FF and Y:$0C00..$0FFF (sets Y:$0FFF != 0).
;   2. H8S polls Y:$002C until MSB == $80 (DSP writes $800000).
;   3. For each wavetable block, H8S writes a command to Y:$002C and polls
;      until DSP restores $800000.
;   4. H8S writes $FFFFFF to Y:$002C, then polls Y:$002B until LSB != 0.
; =============================================================================
boot_handshake:
wait_lut_upload:
        move    y:>Y_H8S_LUT_DONE,a
        tst     a
        jeq     >wait_lut_upload
        nop

wt_ack_ready:
        move    #<0x80,x0               ; Loads $800000 into x0 (MSB = $80!)
        move    x0,y:<Y_WT_HANDSHAKE
wt_wait_cmd:
        move    y:<Y_WT_HANDSHAKE,a
        cmp     x0,a
        jeq     >wt_wait_cmd            ; Wait until H8S writes command or $FFFFFF
        cmp     #>$ffffff,a
        jne     >wt_ack_ready           ; Acknowledge any wavetable block immediately

        ; Signal H8S that DSP boot is 100% complete!
        move    #>$000001,x0
        move    x0,y:<Y_BOOT_READY

main_idle_loop:
        nop
        jmp     >main_idle_loop

; =============================================================================
; Polled HI08 Host Bridge (Verbatim from Stock P:$081F..P:$083A)
; =============================================================================
; Called once per stereo audio sample from audio_isr.
;   HF0 = 1, bit23 = 0 -> Set X/Y write pointer (bit15: 0=X, 1=Y; bits14..0=addr)
;   HF0 = 1, bit23 = 1 -> Read Y:(addr) and reply immediately via HTX
;   HF0 = 0            -> Auto-incrementing write to X:(ptr)+ or Y:(ptr)+
; =============================================================================
hi08_poll:
        jclr    #$00,x:<<M_HSR,hi08_done
        movep   x:<<M_HRX,x0
        jclr    #$03,x:<<M_HSR,hi08_data
        move    x0,a
        and     #>$007fff,a
        jset    #$17,x0,hi08_read
        move    x0,x:<X_HI08_CMD
        move    a1,x:<X_HI08_PTR
        jmp     >hi08_done
hi08_read:
        move    a1,r4
        nop
        nop
        nop
        move    y:(r4),x0
        movep   x0,x:<<M_HTX
        jmp     >hi08_done
hi08_data:
        move    x:<X_HI08_PTR,r4
        jclr    #$0f,x:<X_HI08_CMD,hi08_write_x
        move    x0,y:(r4)+
        jmp     >hi08_save_ptr
hi08_write_x:
        move    x0,x:(r4)+
hi08_save_ptr:
        move    r4,x:<X_HI08_PTR
hi08_done:
        rts

; =============================================================================
; Real-Time Audio ISR (ESAI Transmit Last Slot @ 44.1 kHz / 48 kHz)
; =============================================================================
audio_isr:
        bset    #$08,x:<<M_PDRC         ; Debug/CPU-load pin high

        ; --- Save full register context to private Y-RAM ($057D..$058A) ---
        move    x0,y:>Y_ISR_SAVE_X0
        movec   m0,x0
        move    x0,y:>Y_ISR_SAVE_M0
        movec   #>$00ffff,m0
        move    r0,y:>Y_ISR_SAVE_R0
        move    #>Y_ISR_SAVE_BASE,r0
        nop
        nop
        move    r4,y:(r0)+
        move    n0,y:(r0)+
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

        ; --- 2. Service HI08 Host Read/Write Bridge ---
        jsr     >hi08_poll

        ; --- 3. Reload ESAI Audio DMA0..4 Pointers for Next Stereo Frame ---
        movep   #>$000054,x:<<M_DDR0
        movep   #>$000056,x:<<M_DDR4
        movep   #>$000058,x:<<M_DSR1
        movep   #>$00005a,x:<<M_DSR2
        movep   #>$00005c,x:<<M_DSR3

        ; --- 4. Compute Phase Increment: Exact 440 Hz + Knob Pitch Control ---
        ; Select exact 440.00 Hz base increment from live Timer 1 period (Y:$0044)
        move    y:>Y_TMR_PERIOD,a
        cmp     #>SR_THRESHOLD,a
        jgt     >use_44k1
        clr     b
        move    #>PHASE_INC_48K,b1
        jmp     >add_knob_mod
use_44k1:
        clr     b
        move    #>PHASE_INC_44K1,b1
add_knob_mod:
        ; Primary knob: Reverb Level (X:$04C2, ALWAYS live on boot, $000000..$7F0000)
        ; Shift right by 5 -> adds $000000..$03F800 (sweeps 440 Hz -> ~1123 Hz)
        clr     a
        move    x:>X_REVERB_LVL,a1
        lsr     #$05,a
        add     a,b

        ; Secondary knob: Filter Cutoff Voice 0 (X:$006B, live after any keypress)
        clr     a
        move    x:>X_CUTOFF_V0,a1
        lsr     #$05,a
        add     a,b

        ; Advance 24-bit unsigned phase accumulator (wraps cleanly mod 2^24)
        clr     a
        move    y:>Y_PHASE_ACC,a1
        add     b,a
        move    a1,y:>Y_PHASE_ACC

        ; Lookup 1024-sample -12 dBFS sine wave at X:$1000 + (phase >> 14)
        lsr     #$0e,a
        move    #>X_SINE_LUT,r0
        move    a1,n0
        nop
        nop
        move    x:(r0+n0),x0            ; x0 = signed 24-bit sine sample (-12 dBFS)

        ; --- 5. Route Stereo Audio Outputs ---
        ; ESAI TX0 (USB / Send): direct -12 dBFS sine
        move    x0,y:>Y_DMA_TX0_L
        move    x0,y:>Y_DMA_TX0_R

        ; ESAI TX1 (Main Analog Out L/R): scaled by physical Main Volume pot (X:$0021)
        move    x:>X_MAIN_VOL,y0
        mpy     x0,y0,a
        nop
        move    a,y:>Y_DMA_TX1_L
        move    a,y:>Y_DMA_TX1_R

        ; ESAI TX2 (Headphones Out L/R): scaled by physical Phones Volume pot (X:$0022)
        move    x:>X_PHONES_VOL,y0
        mpy     x0,y0,a
        nop
        move    a,y:>Y_DMA_TX2_L
        move    a,y:>Y_DMA_TX2_R

        ; --- 6. DAX (S/PDIF Digital Audio Out) & Lazy Init (Verbatim Stock P:$08D8..$0902) ---
        move    x:>M_XSTR,y0
        move    x0,x:>M_XDAT0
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
        move    y:(r0)-,n0
        move    y:(r0)-,r4
        move    y:>Y_ISR_SAVE_R0,r0
        move    y:>Y_ISR_SAVE_M0,x0
        movec   x0,m0
        move    y:>Y_ISR_SAVE_X0,x0
        nop
        bclr    #$08,x:<<M_PDRC         ; Debug/CPU-load pin low
        rti
