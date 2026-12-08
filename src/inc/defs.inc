; =============================================================================
; Novation X-Station Clean-Room DSP56367 Equates & Memory Map (src/inc/defs.inc)
; =============================================================================

; --- DSP56367 On-Chip Peripheral Registers ---
M_IPRP          equ     $fffffe     ; Peripheral Interrupt Priority Register
M_PCTL          equ     $fffffd     ; PLL Control Register
M_BCR           equ     $fffffb     ; Bus Control Register
M_AAR0          equ     $fffff9     ; Address Attribute Register 0 (256K Ext SRAM)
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
M_XCS           equ     $ffffd1     ; DAX Channel Status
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
M_TCR1          equ     $ffff88     ; Timer 1 Count Register

; --- Stock H8S <-> DSP X-RAM Contract (X:$0000 .. X:$051D) ---
X_HI08_PTR      equ     $0000       ; Current auto-increment HI08 address
X_HI08_CMD      equ     $0001       ; Last HI08 command word (bit 15: 0=X, 1=Y)
X_VOICE_CNT     equ     $0002       ; H8S sets = 8
X_FX_CNT        equ     $0003       ; H8S sets = 2
X_TEMPO_RATE    equ     $0004       ; Global MIDI clock tempo phase rate
X_TEMPO_PER     equ     $0005       ; Global MIDI clock period
X_IN1_GAIN      equ     $0006       ; Audio Input 1 digital gain
X_IN2_GAIN      equ     $0007       ; Audio Input 2 digital gain

X_MAIN_VOL      equ     $0021       ; Physical Main Volume pot (0..$7E0200)
X_PHONES_VOL    equ     $0022       ; Physical Headphones Volume pot (0..$7E0200)
X_MON_MIX_A     equ     $0023       ; Direct Monitor / USB crossfade A
X_MON_MIX_B     equ     $0024       ; Direct Monitor / USB crossfade B
X_MOD_WHEEL     equ     $0025       ; Part 0 Mod Wheel
X_AFTERTOUCH    equ     $0026       ; Part 0 Aftertouch
X_BREATH        equ     $0027       ; Part 0 Breath / Ctrl 3

X_VOICE_BASE    equ     $002e       ; Voice 0..7 H8S param base (stride $64)
X_VOICE_STRIDE  equ     $0064

; Per-voice X-RAM field offsets relative to (X_VOICE_BASE + v * $64)
VX_FLAGS        equ     $00         ; Bit7=TRIG, Bit6=GLIDE_START, Bit4/3=Gates, Bit2..0=Atk
VX_MOD_PTR      equ     $01         ; Pointer to smoothed controllers ($66)
VX_SYNC_MODE    equ     $02         ; $03 = sync off, $06 = sync on (Osc2->1)

VX_O1_WAVE      equ     $03         ; $0400 + wave_idx * 9
VX_O1_PW        equ     $04
VX_O1_PW_ENV2   equ     $05
VX_O1_PW_LFO2   equ     $06
VX_O1_PITCH     equ     $07         ; 16-octave Q23 ($080000/oct, SR-compensated)
VX_O1_P_ENV2    equ     $08
VX_O1_P_LFO1    equ     $09
VX_O1_P_MW      equ     $0a
VX_O1_P_AT      equ     $0b
VX_O1_P_BR      equ     $0c
VX_O1_P_LIN     equ     $0d

VX_O2_WAVE      equ     $0e
VX_O2_PW        equ     $0f
VX_O2_PW_ENV2   equ     $10
VX_O2_PW_LFO2   equ     $11
VX_O2_PITCH     equ     $12
VX_O2_P_ENV2    equ     $13
VX_O2_P_LFO1    equ     $14
VX_O2_P_MW      equ     $15
VX_O2_P_AT      equ     $16
VX_O2_P_BR      equ     $17
VX_O2_P_LIN     equ     $18

VX_O3_WAVE      equ     $19
VX_O3_PW        equ     $1a
VX_O3_PW_ENV2   equ     $1b
VX_O3_PW_LFO2   equ     $1c
VX_O3_PITCH     equ     $1d
VX_O3_P_ENV2    equ     $1e
VX_O3_P_LFO1    equ     $1f
VX_O3_P_MW      equ     $20
VX_O3_P_AT      equ     $21
VX_O3_P_BR      equ     $22
VX_O3_P_LIN     equ     $23

VX_MIX_EXT      equ     $24         ; patch[0x2a] Ext/Audio In (0..$1FC000)
VX_MIX_O3       equ     $26         ; patch[0x27] Osc 3 Level  (0..$1FC000)
VX_MIX_O2       equ     $28         ; patch[0x26] Osc 2 Level  (0..$1FC000)
VX_MIX_O1       equ     $2a         ; patch[0x25] Osc 1 Level  (0..$1FC000)
VX_MIX_RING     equ     $2d         ; patch[0x28] Ring Mod     (0..$1FC000)
VX_MIX_NOISE    equ     $2f         ; patch[0x29] Noise Level  (0..$1FC000)

VX_FILT_DRIVE   equ     $31
VX_FILT_SLOPE   equ     $32
VX_FILT_RES     equ     $33
VX_FILT_CUTOFF  equ     $34

VX_ENV1_PEAK    equ     $43         ; Amp Env (Env 1) velocity-scaled target peak
VX_ENV1_ATK     equ     $44         ; Amp Env attack rate
VX_ENV1_DEC     equ     $45         ; Amp Env decay coeff
VX_ENV1_REL     equ     $46         ; Amp Env release coeff
VX_ENV1_SUS     equ     $47         ; Amp Env sustain level
VX_VOICE_LVL    equ     $48         ; Voice output gain multiplier

VX_ENV2_PEAK    equ     $4b         ; Mod Env (Env 2) peak
VX_ENV2_ATK     equ     $4c
VX_ENV2_DEC     equ     $4d
VX_ENV2_REL     equ     $4e
VX_ENV2_SUS     equ     $4f

VX_LFO1_WAVE    equ     $50
VX_LFO1_PHOFF   equ     $51
VX_LFO1_RATE    equ     $52
VX_LFO1_SYNC    equ     $53
VX_LFO1_SCALE   equ     $57
VX_LFO2_WAVE    equ     $58
VX_LFO2_PHOFF   equ     $59
VX_LFO2_RATE    equ     $5a
VX_LFO2_SYNC    equ     $5b
VX_LFO2_SCALE   equ     $5f

VX_PORTA_TGT    equ     $60         ; Target note (midi - 60) << 16
VX_PORTA_LIN    equ     $61         ; Linear glide step
VX_PORTA_EXP    equ     $62         ; Exponential glide coeff
VX_PORTA_START  equ     $63         ; Start note (when VX_FLAGS bit 6 = 1)

; --- Stock H8S <-> DSP Y-RAM Contract (Y:$0000 .. Y:$0FFF) ---
Y_BOOT_READY    equ     $002b       ; DSP -> H8S: write $000001 when boot done
Y_WT_HANDSHAKE  equ     $002c       ; H8S <-> DSP: $800000 ready, $FFFFFF done
Y_TMR_PREV      equ     $0043       ; Previous TCR1 value
Y_TMR_PERIOD    equ     $0044       ; Live sample period (<= $0763 = 48k, > = 44.1k)
Y_AUDIO_ROUTE   equ     $0045       ; Audio routing switches
Y_IN1_PREAMP    equ     $0046       ; Analog input 1 hardware preamp gain
Y_IN2_PREAMP    equ     $0047       ; Analog input 2 hardware preamp gain

Y_DMA_RX0_L     equ     $0054       ; ESAI RX0 stereo input
Y_DMA_RX0_R     equ     $0055
Y_DMA_RX1_L     equ     $0056       ; ESAI RX1 stereo input
Y_DMA_RX1_R     equ     $0057
Y_DMA_TX0_L     equ     $0058       ; ESAI TX0 (USB / Send)
Y_DMA_TX0_R     equ     $0059
Y_DMA_TX1_L     equ     $005a       ; ESAI TX1 (Main Analog Out)
Y_DMA_TX1_R     equ     $005b
Y_DMA_TX2_L     equ     $005c       ; ESAI TX2 (Headphones Out)
Y_DMA_TX2_R     equ     $005d

Y_SM_MAIN_VOL   equ     $0062       ; Smoothed X:$0021..$0027 (7 words)
Y_SM_PHONES_VOL equ     $0063
Y_SM_MON_A      equ     $0064
Y_SM_MON_B      equ     $0065
Y_SM_MOD_WHEEL  equ     $0066
Y_SM_AFTERTOUCH equ     $0067
Y_SM_BREATH     equ     $0068

Y_VOICE_BASE    equ     $0077       ; Voice 0..7 Y-RAM state (stride $15)
Y_VOICE_STRIDE  equ     $0015

; Per-voice Y-RAM offsets relative to (Y_VOICE_BASE + v * $15)
VY_GATE_FLAGS   equ     $07         ; Y:$007E + v*$15 (H8S writes 0 on Note Off!)
VY_LFO1_PH      equ     $08         ; LFO 1 phase accumulator
VY_LFO2_PH      equ     $0b         ; LFO 2 phase accumulator
VY_PORTA_CUR    equ     $0e         ; Y:$0085 + v*$15 (H8S reads for glide!)
VY_ENV3_LVL     equ     $0f         ; Y:$0086 + v*$15
VY_ENV1_LVL     equ     $10         ; Y:$0087 + v*$15 (H8S reads for voice steal!)
VY_ENV2_LVL     equ     $11         ; Y:$0088 + v*$15
VY_LFO1_OUT     equ     $12         ; Y:$0089 + v*$15
VY_LFO2_OUT     equ     $13         ; Y:$008A + v*$15
VY_PORTA_DELTA  equ     $14         ; Y:$008B + v*$15 (VY_PORTA_CUR * 2/3)

; H8S Boot-Uploaded Math LUTs (Free Zero-P-Word ROM!)
Y_EXP_LUT       equ     $0600       ; 512-word 2^x LUT ($400000..$7FFFFF)
Y_INV_LUT       equ     $0800       ; 512-word 1/x LUT ($7FFFFF..$400000)
Y_H8S_LUT_DONE  equ     $0fff       ; Set non-zero by H8S after initial LUT upload

; --- Clean-Room Private Runtime RAM ---
; Internal X-RAM:
X_SINE_LUT      equ     $1000       ; 1024-word full-scale sine LUT (X:$1000..$13FF)

; Clean-room per-voice hot audio state in X-RAM: X:$2000 + v * $20 (8 voices = 256 words)
X_VSTATE_BASE   equ     $2000
X_VSTATE_STRIDE equ     $0020

VS_PH1          equ     $00         ; Osc 1 24-bit unsigned phase
VS_INC1         equ     $01         ; Osc 1 phase increment
VS_WAVE1        equ     $02         ; Osc 1 decoded waveform (0..16)
VS_LVL1         equ     $03         ; Osc 1 mixer level (Q23)

VS_PH2          equ     $04         ; Osc 2 24-bit unsigned phase
VS_INC2         equ     $05         ; Osc 2 phase increment
VS_WAVE2        equ     $06         ; Osc 2 decoded waveform (0..16)
VS_LVL2         equ     $07         ; Osc 2 mixer level (Q23)

VS_PH3          equ     $08         ; Osc 3 24-bit unsigned phase
VS_INC3         equ     $09         ; Osc 3 phase increment
VS_WAVE3        equ     $0a         ; Osc 3 decoded waveform (0..16)
VS_LVL3         equ     $0b         ; Osc 3 mixer level (Q23)

VS_AMP_CUR      equ     $0c         ; Smoothed per-sample voice amplitude
VS_AMP_STEP     equ     $0d         ; Per-sample amplitude ramp step (target - cur) >> 4
VS_AMP_TGT      equ     $0e         ; Target voice amplitude (Env1 * VoiceLvl)
VS_PW1          equ     $0f         ; Osc 1 modulated PW
VS_PW2          equ     $10         ; Osc 2 modulated PW
VS_PW3          equ     $11         ; Osc 3 modulated PW

; Clean-room private Y-RAM scratch (Y:$0500 .. Y:$059F — untouched by H8S!)
Y_SCHED_CNT     equ     $0500       ; 16-slot scheduler frame counter
Y_DAX_FRAME     equ     $0519       ; DAX 192-frame S/PDIF block counter
Y_SYNTH_BUS_L   equ     $0520       ; Stereo synth bus accumulator L
Y_SYNTH_BUS_R   equ     $0521       ; Stereo synth bus accumulator R
Y_TMP0          equ     $0522       ; Scratch slots for control/audio routines
Y_TMP1          equ     $0523
Y_TMP2          equ     $0524
Y_TMP3          equ     $0525

; Full ISR register context save area (Y:$0570 .. Y:$058F)
Y_ISR_SAVE_X0   equ     $0570
Y_ISR_SAVE_M0   equ     $0571
Y_ISR_SAVE_R0   equ     $0572
Y_ISR_SAVE_BASE equ     $0573
Y_ISR_SAVE_TOP  equ     $0588       ; 22 saved regs: r1..r7, n0..n5, x1,y0,y1, a0..a2, b0..b2

SR_THRESHOLD    equ     $000763     ; Timer 1 midpoint between 48k ($0714) and 44.1k ($07B4)
