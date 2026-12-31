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
; v1.7.0 Zero-Page Constant/Pointer Pool & Promoted DSP-Private Scalars (X:$0008..$0020)
; Verified 0 H8S/2320 HI08 writes across entire stock_rom.bin! Enables 1w/1c `x:<...` loads.
X_P_ONE         equ     $0008       ; $7FFFFF (Q23 +1.0)
X_P_MIXL        equ     $0009       ; Y_MIX_BUF_L
X_P_SINE        equ     $000a       ; X_SINE_LUT
X_P_OSCBUF      equ     $000b       ; X_OSC_BUF
X_P_PHBUF       equ     $000c       ; X_PH_BUF
X_P_VMIX        equ     $000d       ; Y_VOICE_MIX
X_P_OSC2BUF     equ     $000e       ; X_OSC2_BUF
X_P_SSACC       equ     $000f       ; Y_SS_ACC
X_P_MIXR        equ     $0010       ; Y_MIX_BUF_R
X_P_VSTATE      equ     $0011       ; X_VSTATE_BASE
X_P_11EB85      equ     $0012       ; $11EB85 (0.14 / 0.070 cyc)
X_P_0100        equ     $0013       ; $000100 (256 / LED hold)
X_P_WTBASE      equ     $0014       ; X_WT_BASE ($040000)
X_P_EQL         equ     $0015       ; Y_FX_EQ_L
X_P_EQC         equ     $0016       ; X_EQ_CONSTS
X_P_INVLUT      equ     $0017       ; Y_INV_LUT
X_P_FBSM        equ     $0018       ; Y_FILT_BASE_SM
X_P_555555      equ     $0019       ; $555555 (2/3 Q23)
X_P_FFFFFF      equ     $001a       ; $FFFFFF (-1)
X_P_7FC000      equ     $001b       ; $7FC000 (DC blocker R / cutoff clamp)
X_P_MIPCLN      equ     $001c       ; X_MIP_CLEAN
X_LIM_GAIN      equ     $001d       ; Master output brickwall safety limiter gain (init $7FFFFF)
X_FX_DIST_WAS   equ     $001e       ; Non-zero if Distortion was active last block (for clean clear)
X_VOL_PH_STEP   equ     $001f       ; Phones Vol per-sample delta
X_PAN_LFO_PH    equ     $0020       ; Global Pan Mod LFO 24-bit phase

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
VX_SYNC_MODE    equ     $02         ; $06 = sync off, $03 = sync on (verified H8S 0x12228)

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
VX_MIX_O3_MOD   equ     $27         ; patch[0x8f] Osc 3 Level Mod depth (Env 2)
VX_MIX_O2       equ     $28         ; patch[0x26] Osc 2 Level  (0..$1FC000)
VX_MIX_O2_MOD   equ     $29         ; patch[0x8e] Osc 2 Level Mod depth (LFO 2)
VX_MIX_O1       equ     $2a         ; patch[0x25] Osc 1 Level  (0..$1FC000)
VX_MIX_O1_M1    equ     $2b         ; patch[0x8d] Osc 1 Level Mod depth 1 (LFO 1)
VX_MIX_O1_M2    equ     $2c         ; patch[0xab] Osc 1 Level Mod depth 2 (LFO 2)
VX_MIX_NOISE    equ     $2d         ; patch[0x28] Noise Level  (0..$1FC000) — verified P:$0C4A..$0C4C
VX_MIX_N_MOD    equ     $2e         ; patch[0x90] Noise Level Mod depth (LFO 1)
VX_MIX_RING     equ     $2f         ; patch[0x29] Ring / X-Mod (0..$1FC000) — verified P:$0C4C..$0C4D
VX_MIX_R_MOD    equ     $30         ; patch[0x91] Ring Level Mod depth (LFO 1)

VX_FILT_DRIVE   equ     $31         ; Filter Overdrive (0..$7FFFFF)
VX_FILT_QNORM   equ     $32         ; Filter Q-Normalized input gain (1 - QNorm*Res)
VX_FILT_RES     equ     $33         ; Filter Resonance inverted damping ((127-Res)^2; 0=max Q)
VX_FILT_CUTOFF  equ     $34         ; Filter Cutoff base (log $080000/oct + base Keytrack)
VX_FILT_ENV2    equ     $35         ; Filter Cutoff Mod: Mod Env (Env 2, w/ Filter Velocity)
VX_FILT_LFO2    equ     $36         ; Filter Cutoff Mod: LFO 2
VX_FILT_MW      equ     $37         ; Filter Cutoff Mod: Mod Wheel
VX_FILT_AT      equ     $38         ; Filter Cutoff Mod: Aftertouch
VX_FILT_BR      equ     $39         ; Filter Cutoff Mod: Breath
VX_FILT_KEYTRK  equ     $3a         ; Filter Cutoff Mod: Portamento Keytrack (VY_PORTA_DELTA)
VX_FILT_TYPE    equ     $3b         ; Filter Type: 0=LP, 1=BP, 2=HP
VX_FILT_SLOPE   equ     $3c         ; Filter Slope: $03=12 dB/oct SVF, $00..$02=24 dB/oct Ladder

VX_FM_BASE      equ     $3d         ; FM Level Osc 2 -> Osc 3 base (Q23)
VX_FM_ENV2      equ     $3e         ; FM Level Mod Env (Env 2) depth
VX_FM_LFO2      equ     $3f         ; FM Level LFO 2 depth
VX_VEL          equ     $40         ; v1.6.0b Raw Note-On MIDI Velocity (0..$7F0000, was bypassed VX_ENV3_PEAK)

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

VX_LFO1_WAVE    equ     $50         ; $0499 + shape_idx * 4 (shape_idx = 0..31)
VX_LFO1_PHOFF   equ     $51
VX_LFO1_RATE    equ     $52
VX_LFO1_SYNC    equ     $53
VX_LFO1_MODE    equ     $54
VX_LFO1_DELAY   equ     $55
VX_LFO1_DSYNC   equ     $56
VX_LFO1_SCALE   equ     $57
VX_LFO2_WAVE    equ     $58
VX_LFO2_PHOFF   equ     $59
VX_LFO2_RATE    equ     $5a
VX_LFO2_SYNC    equ     $5b
VX_LFO2_MODE    equ     $5c
VX_LFO2_DELAY   equ     $5d
VX_LFO2_DSYNC   equ     $5e
VX_LFO2_SCALE   equ     $5f

; Stock Part 1 Synth FX Distortion, Phaser, EQ, Pan Mod & Balance (X:$04E2..$051D = Part0+$3C)
; Verified from stock H8S 0x13C2E..0x13D82 & DSP P:$0B4A..$0D37 (Part 0=Audio In, Part 1=Synth!)
X_DIST_LVL      equ     $04eb       ; Synth Distortion Level (0..$7FFFFF, 0=True Bypass)
X_DIST_MW       equ     $04ec       ; Synth Distortion Mod Wheel depth (signed Q23)
X_DIST_COMP     equ     $04ed       ; Synth Distortion Output Compensation ($400000..$7F0000)
X_DIST_OUTLVL   equ     $04f1       ; Synth Distortion/FX Output Level ($080A00=-12dB, $1FF600=0dB, $7F6600=+12dB)
X_EQ_BASS       equ     $04f2       ; Synth EQ Bass Level ($C00000..$7E0000, 0=0 dB, 200 Hz)
X_EQ_TREBLE     equ     $04f3       ; Synth EQ Treble Level ($C00000..$7E0000, 0=0 dB, 5.6 kHz)
X_EQ_MID        equ     $04f4       ; Synth EQ Mid Range ($C00000..$7E0000, 0=0 dB, 2.0 kHz)
; v2.0.0 Global Stereo 4-Stage FX Phaser (Contiguous Bypassed Part 1 Chorus X-RAM X:$04F5..$04F9)
X_PH_RATE       equ     $04f5       ; Phaser LFO Rate (FX+0x16 / patch[0x70] via H8S lfo_calc_rate)
X_PH_MIX        equ     $04f6       ; Phaser Level / Mix (FX+0x14 / patch[0x6E], 0..$7FFE00, 0=True Bypass)
X_PH_SPREAD     equ     $04f7       ; Phaser Stereo Spread (FX+0x17 / patch[0x73], 0..$7FFE00 -> 0..180 deg)
X_PH_FB         equ     $04f8       ; Phaser Bipolar Feedback (FX+0x19 / patch[0x72], signed -1..+1 -> ±0.85)
X_PH_CENTER     equ     $04f9       ; Phaser Sweep Center (FX+0x18 / patch[0x74], signed -1..+1 -> ±2 oct)
X_DIST_MIX      equ     $04fe       ; Repurposed Part 1 Rev Level ($04C2+$3C) -> Parallel Dist Dry/Wet Mix (0..$7F0000)
; Stage 6 Global LFO 3 Parameter Block in Bypassed Part 1 Reverb X-RAM (X:$0500..$0508)
; Matches exact 8-word vc_lfo_step layout (+$00..+$07) + Dest (+$08); Stage 6b PHOFF/MODE ready!
X_LFO3_WAVE     equ     $0500       ; $0499 + (patch[0xAE] & 31) * 4 (H8S Part 1 offset $04C4+$3C)
X_LFO3_PHOFF    equ     $0501       ; Phase offset (0; reserved for Stage 6b Init Phase)
X_LFO3_RATE     equ     $0502       ; Free rate (patch[0xAD] via H8S exp LUT, offset $04C6+$3C)
X_LFO3_SYNC     equ     $0503       ; Tempo sync rate (0)
X_LFO3_MODE     equ     $0504       ; 0=Bipolar, $400000=Unipolar (reserved for Stage 6b Mode)
X_LFO3_DELAY    equ     $0505       ; Delay rate (0; Y_LFO3_DLY boot-init $7FFFFF = instant 1.0)
X_LFO3_DSYNC    equ     $0506       ; Delay sync rate (0)
X_LFO3_DEPTH    equ     $0507       ; Scale / Depth 0..$7FFE00 (patch[0xAF], offset $04CB+$3C)
X_LFO3_DEST     equ     $0508       ; Destination 0..6 (patch[0xB4], offset $04CC+$3C)
X_FILT_CHAR     equ     $0509       ; v1.6.0a Filter Character (patch[0xB2]: b0=Model 0Analog/1Digital, b1..2=OD 0Tube/1Hard/2Wrap)
X_DIST_TYPE     equ     $050c       ; Repurposed Part 1 Rev Type (ws[7], $0002A0..$000E4E) -> 4-Mode Dist Selector!
; v1.6.0b 3-Slot Mod Matrix HI08 Parameter Block in Bypassed Part 1 Reverb/Delay X-RAM (X:$050D..$0516)
X_MM_ANY        equ     $050d       ; Non-zero iff any of Slots 1..3 has Depth != 0 (H8S precomputed fast-skip!)
X_MM_SLOTS      equ     $050e       ; 3 slots x 3 words ($050E..$0516): [src_off(0..8), dst_id(0..10), depth_q23]
X_PAN_SPREAD    equ     $0519       ; Repurposed Part 1 Delay Width ($04DD+$3C; H8S FX+0x20/patch[0xD8], Init=0) -> Pan Spread (0..$7FFE00)
X_PAN_RATE      equ     $051a       ; Synth Pan Mod Rate (free; 0 when Rate==0 or Sync!=Off)
X_PAN_SYNC      equ     $051b       ; Synth Pan Mod Sync Rate mult (0 when Sync==Off)
X_PAN_DEPTH     equ     $051c       ; Synth Pan Mod Depth (0..$7FFF9C)
X_PAN_BAL       equ     $051d       ; Synth Pan / Balance (signed Q23)

VX_PORTA_TGT    equ     $60         ; Target note (midi - 60) << 16
VX_PORTA_LIN    equ     $61         ; Linear glide step
VX_PORTA_EXP    equ     $62         ; Exponential glide coeff
VX_PORTA_START  equ     $63         ; Start note (when VX_FLAGS bit 6 = 1)

; --- Stock H8S <-> DSP Y-RAM Contract (Y:$0000 .. Y:$0FFF) ---
Y_BOOT_READY    equ     $002b       ; DSP -> H8S: write $000001 when boot done
Y_WT_HANDSHAKE  equ     $002c       ; H8S <-> DSP: $800000 ready, $FFFFFF done
Y_TMR_PREV      equ     $002d       ; Previous TCR1 value (promoted to free ZP $002D!)
; Note: Y:$002E is LIVE H8S HI08 traffic (0x1455A) — never use!
Y_FX_PH_WAS     equ     $002f       ; v2.0.0 Phaser active flag (verified 0 H8S ROM hits in Y:$002F!)
Y_TMR_PERIOD    equ     $0044       ; Live sample period (<= $0763 = 48k, > = 44.1k)
Y_AUDIO_ROUTE   equ     $0045       ; Audio routing switches
Y_IN1_PREAMP    equ     $0046       ; Analog input 1 hardware preamp gain
Y_IN2_PREAMP    equ     $0047       ; Analog input 2 hardware preamp gain

; Clean-Room 32-Sample Ping-Pong ESAI DMA Buffers in Internal Y-RAM (Y:$1000..$127F)
; Verified 0 H8S hits in Y:$1000..$1BFF! Each half = 32 stereo frames = 64 words ($40).
Y_DMA_RX0_H0    equ     $1000       ; ESAI RX0 Half 0 (Y:$1000..$103F)
Y_DMA_RX0_H1    equ     $1040       ; ESAI RX0 Half 1 (Y:$1040..$107F)
Y_DMA_RX1_H0    equ     $1080       ; ESAI RX1 Half 0 (Y:$1080..$10BF)
Y_DMA_RX1_H1    equ     $10c0       ; ESAI RX1 Half 1 (Y:$10C0..$10FF)
Y_DMA_TX0_H0    equ     $1100       ; ESAI TX0 (USB/Send) Half 0 (Y:$1100..$113F)
Y_DMA_TX0_H1    equ     $1140       ; ESAI TX0 (USB/Send) Half 1 (Y:$1140..$117F)
Y_DMA_TX1_H0    equ     $1180       ; ESAI TX1 (Main Out) Half 0 (Y:$1180..$11BF)
Y_DMA_TX1_H1    equ     $11c0       ; ESAI TX1 (Main Out) Half 1 (Y:$11C0..$11FF)
Y_DMA_TX2_H0    equ     $1200       ; ESAI TX2 (Phones)   Half 0 (Y:$1200..$123F)
Y_DMA_TX2_H1    equ     $1240       ; ESAI TX2 (Phones)   Half 1 (Y:$1240..$127F)

; 32-Sample Block Audio Mix & Accumulator Buffers in Internal Y-RAM (0-wait!)
Y_MIX_BUF_L     equ     $1280       ; Stereo Synth Bus L (32 words: Y:$1280..$129F)
Y_MIX_BUF_R     equ     $12a0       ; Stereo Synth Bus R (32 words: Y:$12A0..$12BF)
Y_VOICE_MIX     equ     $12c0       ; Per-voice oscillator sum (32 words: Y:$12C0..$12DF)
Y_SS_ACC        equ     $12e0       ; Virus FatSaw 2-saw accumulator (32 words: Y:$12E0..$12FF)
; Stage 4 Stereo Distortion + 3-Band TPT EQ State in 0-Wait Internal Y-RAM (Y:$1300..$1325)
; Distortion 4-word hardware modulo ring buffers (strictly 4-aligned: addr & 3 == 0 for m=3!)
; Contiguous $1300..$131D (30 words incl. L/R SRR, R = L + $10) cleared in one `rep #$1e`!
Y_FX_DIST_L_UP  equ     $1300       ; L 4-tap upsample ring buffer (Y:$1300..$1303, 4-aligned)
Y_FX_DIST_L_DO  equ     $1304       ; L 4-tap downsample odd ring  (Y:$1304..$1307, 4-aligned)
Y_FX_DIST_L_ST  equ     $1308       ; L state [we1,we2,dc_x1,dc_y1](Y:$1308..$130B)
Y_FX_DIST_L_SRR equ     $130c       ; Distortion Mode 3 (SRR) Left state  [srr_ph, srr_hold] ($130C..$130D; $130E..$130F pad)
Y_FX_DIST_R_UP  equ     $1310       ; R 4-tap upsample ring buffer (Y:$1310..$1313, 4-aligned)
Y_FX_DIST_R_DO  equ     $1314       ; R 4-tap downsample odd ring  (Y:$1314..$1317, 4-aligned)
Y_FX_DIST_R_ST  equ     $1318       ; R state [we1,we2,dc_x1,dc_y1](Y:$1318..$131B)
Y_FX_DIST_R_SRR equ     $131c       ; Distortion Mode 3 (SRR) Right state [srr_ph, srr_hold] ($131C..$131D)

; 3-Band TPT EQ per-channel state (4 words/ch: s_lo, s_hi, ic1_mid, ic2_mid)
Y_FX_EQ_L       equ     $131e       ; Left channel EQ state  (Y:$131E..$1321)
Y_FX_EQ_R       equ     $1322       ; Right channel EQ state (Y:$1322..$1325)
; v2.0.0 Global Stereo 4-Stage FX Phaser state (12 contiguous words + LFO phase)
Y_FX_PH_L       equ     $1326       ; Left Phaser state  [fb_lp, dc_est, s1, s2, s3, s4] (Y:$1326..$132B)
Y_FX_PH_R       equ     $132c       ; Right Phaser state [fb_lp, dc_est, s1, s2, s3, s4] (Y:$132C..$1331)
Y_FX_PH_LFO     equ     $1332       ; Global Stereo Phaser LFO 24-bit phase accumulator
; Y:$1333..$1BFF (2,253 words) free internal Y-RAM!

Y_SM_MAIN_VOL   equ     $0062       ; Smoothed X:$0021..$0027 (7 words)
Y_SM_PHONES_VOL equ     $0063
Y_SM_MON_A      equ     $0064
Y_SM_MON_B      equ     $0065
Y_SM_MOD_WHEEL  equ     $0066
Y_SM_AFTERTOUCH equ     $0067
Y_SM_BREATH     equ     $0068
; v1.6.0b Mod Matrix Zero-Copy Source Bus (Y:$0066..$006E; $68 Breath untouched, $69..$6E verified 0 H8S hits!)
;   +0($66)=MW, +1($67)=AT, [+2($68)=Breath], +3($69)=LFO3(raw), +4..$7($6A..$6D)=Env1/Env2/LFO1/LFO2, +8($6E)=Vel
Y_MM_SRCS       equ     $0066
Y_MM_LFO3       equ     $0069       ; Global raw pre-depth LFO 3 output (±0.5 Q23)
Y_MM_VSRCS      equ     $006a       ; Per-voice source staging ($6A..$6E)

Y_VOICE_BASE    equ     $0077       ; Voice 0..7 Y-RAM state (stride $15)
Y_VOICE_STRIDE  equ     $0015

; Per-voice Y-RAM offsets relative to (Y_VOICE_BASE + v * $15)
VY_GATE_FLAGS   equ     $07         ; Y:$007E + v*$15 (H8S writes 0 on Note Off!)
VY_LFO1_PH      equ     $08         ; LFO 1 phase accumulator
VY_LFO1_PREV    equ     $09         ; LFO 1 Smooth Random prev_rand (DSP-private, untouched by H8S!)
VY_LFO1_DLY     equ     $0a         ; LFO 1 delay/fade accumulator ($000000/$800000 -> $7FFFFF)
VY_LFO2_PH      equ     $0b         ; LFO 2 phase accumulator
VY_LFO2_PREV    equ     $0c         ; LFO 2 Smooth Random prev_rand (DSP-private, untouched by H8S!)
VY_LFO2_DLY     equ     $0d         ; LFO 2 delay/fade accumulator ($000000/$800000 -> $7FFFFF)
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
; Internal X-RAM (Hard hardware ceiling: X:$2BFF; X:$2C00+ unmapped on silicon!)
X_SINE_LUT      equ     $1000       ; 1024-word sine LUT (X:$1000..$13FF, ±0.5 Q23)
X_MIP_CLEAN     equ     $1400       ; 8-band Clean Saw mipmap (8x256 = $0800: X:$1400..$1BFF)
; 32-Sample Block Oscillator Scratch Buffers in Internal X-RAM (0-wait, 128 words!)
X_OSC_BUF       equ     $1c00       ; Current osc rendered block (32 words: X:$1C00..$1C1F)
X_OSC2_BUF      equ     $1c20       ; Osc 2 rendered block for Ring/TZFM (X:$1C20..$1C3F)
X_SYNC_TM       equ     $1c40       ; Hard Sync sub-sample t_m block (<0 = no wrap; X:$1C40..$1C5F)
X_PH_BUF        equ     $1c60       ; Effective 24-bit phase block (32 words: X:$1C60..$1C7F)
; X:$1C80..$1FFF (896 words) free internal X-RAM

; Clean-room per-voice hot audio state in X-RAM: X:$2000 + v * $40 (12 voices = 768w: $2000..$22FF)
;   v = 0..7 H8S-owned voices ($2000..$21FF); v = 8..11 DSP Ghost Release slots ($2200..$22FF)
; Unified 8-word per-oscillator blocks (+0=PH,+1=INC,+2=WAVE,+3=LVL,+4=PW,+5=CLB,+6=INV,+7=MIP)
X_VSTATE_BASE   equ     $2000
X_VSTATE_STRIDE equ     $0040

; Osc 1 block (r6 = r5 + $00)
VS_PH1          equ     $00         ; Osc 1 24-bit unsigned phase
VS_INC1         equ     $01         ; Osc 1 phase increment
VS_WAVE1        equ     $02         ; Osc 1 decoded waveform (0..16)
VS_LVL1         equ     $03         ; Osc 1 mixer level (Q23)
VS_PW1          equ     $04         ; Osc 1 modulated PW (signed Q23, ±0.90)
VS_CLB_INC1     equ     $05         ; Osc 1 precomputed clb(inc1) <= 0
VS_INV_INC1     equ     $06         ; Osc 1 precomputed 0.25 / norm(inc1) from Y:$0800
VS_MIP_PTR1     equ     $07         ; Osc 1 precomputed mipmap band base ptr

; Osc 2 block (r6 = r5 + $08)
VS_PH2          equ     $08
VS_INC2         equ     $09
VS_WAVE2        equ     $0a
VS_LVL2         equ     $0b
VS_PW2          equ     $0c
VS_CLB_INC2     equ     $0d
VS_INV_INC2     equ     $0e
VS_MIP_PTR2     equ     $0f

; Osc 3 block (r6 = r5 + $10)
VS_PH3          equ     $10
VS_INC3         equ     $11
VS_WAVE3        equ     $12
VS_LVL3         equ     $13
VS_PW3          equ     $14
VS_CLB_INC3     equ     $15
VS_INV_INC3     equ     $16
VS_MIP_PTR3     equ     $17

; Relative offsets inside any 8-word osc block (pointed to by r6)
OSC_PH          equ     $00
OSC_INC         equ     $01
OSC_WAVE        equ     $02
OSC_LVL         equ     $03
OSC_PW          equ     $04
OSC_CLB         equ     $05
OSC_INV         equ     $06
OSC_MIP         equ     $07

; Voice amplitude, cross-osc modulation, noise, supersaw & Stage 3 ZDF state
VS_AMP_CUR      equ     $18         ; Smoothed per-sample voice amplitude
VS_AMP_STEP     equ     $19         ; Per-sample amplitude ramp step (target - cur) >> 4
VS_AMP_TGT      equ     $1a         ; Target voice amplitude (Env1 * VoiceLvl)
VS_MIX_RING     equ     $1b         ; Ring Mod (Osc1 x Osc2) mixer level (0..$1FC000)
VS_MIX_NOISE    equ     $1c         ; Dedicated Noise mixer level (0..$1FC000)
VS_FM_LVL       equ     $1d         ; Modulated TZFM depth (Osc 2 -> Osc 3, 0..$7FFFFF)
VS_FLAGS        equ     $1e         ; Active bitmask (MSB-aligned): b16=O1,b17=O2,b18=O3,b19=Ring,b20=Noise,b21=Sync,b22=FM
VS_NOISE_Z1     equ     $1f         ; Colored noise 1-pole state z1

VS_FS1_PH0      equ     $20         ; Osc 1 Virus FatSaw phase A ($20) & phase B ($21)
VS_FS1_PH1      equ     $21
VS_FS2_PH0      equ     $22         ; Osc 2 Virus FatSaw phase A ($22) & phase B ($23)
VS_FS2_PH1      equ     $23
VS_FS3_PH0      equ     $24         ; Osc 3 Virus FatSaw phase A ($24) & phase B ($25)
VS_FS3_PH1      equ     $25
VS_MM_REL       equ     $26         ; v1.6.3 Mod Matrix per-voice Amp Env 1 Release mod (1-block latency)
VS_MM_LFO1R     equ     $27         ; v1.6.1 Mod Matrix per-voice LFO 1 Rate mod (1-block latency)
VS_MM_LFO2R     equ     $28         ; v1.6.1 Mod Matrix per-voice LFO 2 Rate mod (1-block latency)
VS_MM_LFOA      equ     $29         ; v1.6.1 Mod Matrix per-voice LFO 1+2 Amount mod (1-block latency)
VS_MM_DEC       equ     $2a         ; v1.6.3 Mod Matrix per-voice Amp Env 1 Decay mod (1-block latency)
VS_MM_FLTD      equ     $2b         ; v1.7.0 Mod Matrix per-voice Filter Env 2 Decay mod (1-block latency)
VS_MM_FLTS      equ     $2c         ; v1.7.0 Mod Matrix per-voice Filter Env 2 Sustain mod (1-block latency)
; +$2D (1 word/voice) free inside X_VSTATE!
VS_AMP_R_CUR    equ     $2e         ; Right-ch smoothed voice amplitude (VS_AMP_CUR = Left)
VS_AMP_R_STEP   equ     $2f         ; Right-ch 16-sample amplitude ramp step
VS_NOISE_Z2     equ     $30         ; Colored noise 2nd-pole state z2
VS_FILT_CUR     equ     $31         ; Stage 3 ZDF smoothed cutoff g (current)
VS_FILT_STEP    equ     $32         ; Stage 3 ZDF smoothed cutoff g step ((tgt-cur)>>4)
VS_FILT_S1      equ     $33         ; ZDF integrator state 1 (LP1 / SVF ic1eq)
VS_FILT_S2      equ     $34         ; ZDF integrator state 2 (LP2 / SVF ic2eq)
VS_FILT_S3      equ     $35         ; ZDF integrator state 3 (24 dB Ladder pole 3)
VS_FILT_S4      equ     $36         ; ZDF integrator state 4 (24 dB Ladder pole 4)
VS_FILT_K       equ     $37         ; ZDF resonance: 24dB k/4 [0..0.995] or 12dB R [0.02..1.0]
VS_FILT_GAIN    equ     $38         ; Pre-filter input gain (Q-Normalize x Drive)
VS_FILT_DRIVE   equ     $39         ; Nonlinear overdrive curve amount (0..$7FFFFF)
VS_FILT_COMP    equ     $3a         ; Roland/Prophet resonance passband makeup / comp
VS_FILT_MODE    equ     $3b         ; b0..1=Type(0LP/1BP/2HP/3Notch), b2=12dB, b3=NL_FB, b4=Byp, b5=DigModel, b6..7=ODType, b8=ODActive
VS_FILT_G1      equ     $3c         ; Hoisted G=g/(1+g) [24dB] or a1=1/(1+g*(g+2R)) [12dB]
VS_FILT_DEN     equ     $3d         ; Hoisted 1/(1+k*G^4) [24dB] or a2=g*a1 [12dB]
VS_LFO1_SH      equ     $3e         ; Per-voice LFO 1 latched S&H value
VS_LFO2_SH      equ     $3f         ; Per-voice LFO 2 latched S&H value

; X:$2300..$2307: Boot-initialized 3-Band TPT EQ constants & Global LFO 3 / MM anchors
X_EQ_CONSTS     equ     $2300       ; [G_lo, G_hi, a1, a2, a3] (X:$2300..$2304)
X_LFO3_SH       equ     $2305       ; Global LFO 3 latched S&H value (0-wait X-RAM)
X_MM_ZERO       equ     $2306       ; Permanently-zero 2-word anchor (X:$2306..$2307) for LFO 3 r5+VS_MM_LFOR/A!
; Dedicated 7-Saw Supersaw phase + HPF state: X:$2310 + v*$10 (12 voices x 16 = 192w: $2310..$23CF)
;   +$00..+$06 = Osc 1 PH0..6, +$07 = Osc 1 HPF; +$08..+$0E = Osc 2 PH0..6, +$0F = Osc 2 HPF
X_SS_PH_BASE    equ     $2310
X_SS_PH_STRIDE  equ     $0010
; Phase 2 (v1.7.3) 12-Voice Ghost Release Shadow & Snapshot Buffers (0-wait internal X-RAM)
X_OLD_PITCH     equ     $23d0       ; 8 H8S voices x 3 words [O1/O2/O3_PITCH] shadow ($23D0..$23E7)
X_GHOST_VX      equ     $2400       ; 4 Ghost Release VX_* snapshots x $64 = 400w ($2400..$258F)
; X:$2590..$2BFF (1,648 words) free internal X-RAM (+ 896w at $1C80..$1FFF)

; External 256K SRAM (X:$040000..$07FFFF):
X_WT_BASE       equ     $040000     ; 5 Morphing Spectral Wavetables x 4 frames x 256 ($040000..$0413FF)
; X:$041400..$07FFFF (257,024 words) reserved for Stage 4 stereo FX delay/reverb/chorus!

; Clean-room private Y-RAM (untouched by H8S!)
; Precomputed Supersaw detuned increments: Y:$0400 + v*$10 (12 voices x 16 words: $0400..$04BF)
;   +$00..+$06 = Osc 1 7 detuned increments, +$08..+$0E = Osc 2 7 detuned increments
Y_SS_INC_BASE   equ     $0400
Y_SS_INC_STRIDE equ     $0010
Y_FILT_BASE_SM  equ     $04c0       ; Per-voice smoothed VX_FILT_CUTOFF (12 words: Y:$04C0..$04CB)

; v1.6.1 Zero-Page Mod Matrix Destination Bus (Y:$0000..$000A — verified 0 H8S/DSP hits in Y:$0000..$000F!)
; Enables 1-word / 1-cycle short-address `y:<Y_MM_...` taps across all 11 destinations!
Y_MM_DST        equ     $0000       ; Dest 0: Off (dummy sink)
Y_MM_CUT        equ     $0001       ; Dest 1: Filter Cutoff
Y_MM_RES        equ     $0002       ; Dest 2: Filter Resonance
Y_MM_DRV        equ     $0003       ; Dest 3: Filter Overdrive
Y_MM_PW         equ     $0004       ; Dest 4: Osc Character (OSC_PW across Osc 1-3)
Y_MM_PITCH      equ     $0005       ; Dest 5: All-Osc Pitch (±2 oct Env/Vel/MW, ±1 oct LFO)
Y_MM_AMPR       equ     $0006       ; Dest 6: Amp Env 1 Release (exponential full 0..127 sweep)
Y_MM_LFO1R      equ     $0007       ; Dest 7: LFO 1 Rate (exponential ±5.4 oct @ LFO ±0.5)
Y_MM_LFO2R      equ     $0008       ; Dest 8: LFO 2 Rate (exponential ±5.4 oct @ LFO ±0.5)
Y_MM_LFOAMT     equ     $0009       ; Dest 9: Combined LFO 1+2 Amount
Y_MM_DEC        equ     $000a       ; Dest 10: Amp Env 1 Decay (exponential full 0..127 sweep)
Y_MM_FLTD       equ     $000b       ; Dest 11: Filter Env 2 Decay (exponential full 0..127 sweep)
Y_MM_FLTS       equ     $000c       ; Dest 12: Filter Env 2 Sustain
Y_MM_M2AM       equ     $000d       ; Dest 13: Cross-Mod -> Mod Matrix Slot 2 Depth
Y_MM_M3AM       equ     $000e       ; Dest 14: Cross-Mod -> Mod Matrix Slot 3 Depth
Y_GLFO_VBASE    equ     $000f       ; v1.7.1 Last active voice &VX_LFO1_WAVE ptr (0 before first note; 0 H8S hits!)

; Clean-room zero-page hot scratch (Y:$0010 .. Y:$002A — verified untouched by H8S!)
; Enables 1-word / 1-cycle short-address moves (`y:<...`) across all ISR & block loops!
Y_DMA_FRAME_CNT equ     $0010       ; ESAI frame counter 0..15 inside ping-pong half
Y_DMA_HALF      equ     $0011       ; Active DMA half (0 or 1); main renders into (1 - half)
Y_BLOCK_READY   equ     $0012       ; Set to 1 by audio_isr every 16 frames; cleared by main
Y_LFSR_STATE    equ     $0013       ; 24-bit Galois LFSR state (init $ACE123)
Y_TMP0          equ     $0014       ; Block scratch
Y_TMP1          equ     $0015       ; Block scratch
Y_TMP2          equ     $0016       ; Block scratch
Y_TMP3          equ     $0017       ; Block scratch (Hard Sync block wrap count / flag)
Y_TMP4          equ     $0018       ; Current voice index v (0..7)
Y_TMP5          equ     $0019       ; Current voice VS_FLAGS bitmask
Y_TMP6          equ     $001a       ; Scratch (osc / block)
Y_TMP7          equ     $001b       ; Scratch (osc / block)
Y_TMP8          equ     $001c       ; Scratch (osc / block)
Y_TMP9          equ     $001d       ; Scratch (osc / block)
Y_DAX_FRAME     equ     $001e       ; DAX 192-frame S/PDIF block counter
Y_LED_CPU80     equ     $001f       ; ~85 ms sticky hold counter (256 blocks) for >80% CPU LED
Y_LED_CPU95     equ     $0020       ; ~85 ms sticky hold counter (256 blocks) for >95% CPU LED
Y_BLK_TCR1_S    equ     $0021       ; M_TCR1 captured at start of main-loop 16-sample block
; Minimal 7-word audio_isr register save area (zero-page: 1-word / 1-cycle saves!)
Y_ISR_SAVE_X0   equ     $0022
Y_ISR_SAVE_Y0   equ     $0023
Y_ISR_SAVE_A0   equ     $0024
Y_ISR_SAVE_A1   equ     $0025
Y_ISR_SAVE_A2   equ     $0026
Y_ISR_SAVE_R0   equ     $0027
Y_ISR_SAVE_M0   equ     $0028
Y_DAX_PTR       equ     $0029       ; Running Y-RAM ptr into active TX1 half for DAX S/PDIF
Y_BLK_PEAK      equ     $002a       ; Peak |sample| in current 16-sample block (for LEDs)

; Stage 6 Global LFO 3 State & Pre-Decoded 7-Slot Dest Router in Zero-Page Y-RAM (Y:$0030..$003A)
; Verified 0 H8S hits in Y:$0030..$003F! Enables 1-word/1-cycle `y:<...` across all 7 targets.
Y_LFO3_PH       equ     $0030       ; Global LFO 3 24-bit phase accumulator
Y_LFO3_PREV     equ     $0031       ; Global LFO 3 Smooth Random prev_rand
Y_LFO3_DLY      equ     $0032       ; Global LFO 3 delay/fade (boot-init $7FFFFF = instant 1.0)
Y_LFO3_GATE     equ     $0033       ; Always 0 (dummy VY_GATE_FLAGS ptr for vc_lfo_step)
Y_L3_CUT        equ     $0034       ; Dest 0: Flt Cut (+ Entropy +a>>3)
Y_L3_RES        equ     $0035       ; Dest 1: Flt Res (+ Entropy -a>>3)
Y_L3_FENV       equ     $0036       ; Dest 2: Flt Env 2 -> Cutoff Depth
Y_L3_DIST       equ     $0037       ; Dest 3: Distortion Drive
Y_L3_DETUNE     equ     $0038       ; Dest 4: Entropy opposing Osc 1 (+val) / Osc 2 (-val) drift
Y_L3_AMP        equ     $0039       ; Dest 5: Amp Tremolo (+ Entropy a>>4)
Y_L3_FM         equ     $003a       ; Dest 6: Cross-LFO FM (LFO 3 -> LFO 1 & 2 Rate)
; Hot global volume/pan/FX scalars promoted to verified-free zero-page Y:$003B..$003F (1w `y:<`)
Y_VOL_MAIN_CUR  equ     $003b       ; Main Vol current ramp value for 16-sample block
Y_VOL_MAIN_STEP equ     $003c       ; Main Vol per-sample delta ((Y_SM_MAIN_VOL - cur) >> 4)
Y_VOL_PH_CUR    equ     $003d       ; Phones Vol current ramp value for 16-sample block
Y_PAN_VAL       equ     $003e       ; Global Pan Mod LFO output (signed Q23, 0 when Rate==0 && Sync==0)
Y_FX_DIST_CUR   equ     $003f       ; Smoothed Distortion drive amount (0..$7FFFFF)

; Clean-room private Y-RAM tables & telemetry (Y:$0530 .. Y:$053F)
Y_SS_RATIOS     equ     $0530       ; 7 asymmetric JP-8000 Supersaw detune ratios (Y:$0530..$0536)
Y_GLFO1_PH      equ     $0538       ; v1.7.1 True free-running global LFO 1 phase (Common=ON, immune to H8S 0x14512!)
Y_GLFO2_PH      equ     $0539       ; v1.7.1 True free-running global LFO 2 phase (Common=ON, immune to H8S 0x14512!)
Y_CPU_LOAD_LAST equ     $053c       ; Last measured block TCR1 ticks (16-smp normalized; polled by H8S @ Y:$053C!)

SR_THRESHOLD    equ     $000763     ; Timer 1 midpoint between 48k ($0714) and 44.1k ($07B4)
BLK_CPU80_THR   equ     $005a00     ; ~80% of 16-sample 48kHz budget (16 * $0714 = $7140)
BLK_CPU95_THR   equ     $006c00     ; ~95% of 16-sample 48kHz budget (overrun threshold)
BLK_GUARD_GHOST equ     $005800     ; ~78% Ghost-only spawn gate & ghost-first CPU guard shed
BLK_GUARD_T1    equ     $005c00     ; ~81% Tier 1 CPU guard: fast-fade quietest releasing H8S voice
BLK_GUARD_T2    equ     $006500     ; ~89% Tier 2 emergency guard: fast-fade quietest held H8S voice
