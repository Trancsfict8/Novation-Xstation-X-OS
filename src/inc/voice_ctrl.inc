; =============================================================================
; Block-Rate (fs/16 = 3 kHz) Voice Control Engine (src/inc/voice_ctrl.inc)
; =============================================================================
; Runs ONCE per 16-sample ping-pong block (exact stock H8S fs/16 timing for
; ADSR times, LFO BPM sync, and Portamento speeds!):
;   1. Smooth all 7 global hardware pots / MIDI mods (X:$0021..$27 -> Y:$62..$68)
;      and compute 16-sample linear ramp steps for Main & Phones Volume.
;   2. Stock Global Pan Mod LFO (X:$051A..$051C -> Y_PAN_VAL) + Independent
;      Per-Voice Pan Spread (X_PAN_SPREAD at X:$0519) — simultaneous!
;   3. Two-Tier Dynamic CPU Guard (`vc_cpu_guard`):
;        - Tier 1 (>83%): fast-fade quietest releasing voice (~3-5 ms)
;        - Tier 2 (>91%): emergency fast-fade quietest held voice
;   4. Update voices v = 0..7: shared ADSR helper, shared Factory LFO helper
;      (Sine/Tri/Saw/Sqr/S&H/Q-S&H/ExpDec/ExpAtk/Env/Steps + KeySync/Common/
;      OneShot), stereo pan ramps, ZDF filter control + hoisted coeffs, oscs.
; =============================================================================

ctrl_update_block:
        ; --- 1. Smooth 7 Global Pots & MIDI Mod Controllers (fs/32 = 1.5 kHz) ---
        move    #<X_MAIN_VOL,r1
        move    #<Y_SM_MAIN_VOL,r4
        move    #>$008000,x1            ; ~170 ms full-scale slew @ 1.5 kHz
        do      #$07,cub_pots_end
        move    x:(r1)+,x0      y:(r4),a
        sub     x0,a
        add     x1,a ifmi
        sub     x1,a ifpl
        cmpm    x1,a
        clr     a ifle
        add     x0,a
        move    a,y:(r4)+
cub_pots_end:

        ; Compute 32-sample linear ramp steps for Main & Phones Volume
        move    y:>Y_SM_MAIN_VOL,a
        move    y:<Y_VOL_MAIN_CUR,x0
        sub     x0,a
        asr     #$05,a,a
        move    a,y:<Y_VOL_MAIN_STEP

        move    y:>Y_SM_PHONES_VOL,a
        move    y:<Y_VOL_PH_CUR,x0
        sub     x0,a
        asr     #$05,a,a
        clr     a         a,x:<X_VOL_PH_STEP ; Clear a for Pan LFO | store Phones Vol step

        ; --- 2. Stock Global Pan Mod LFO (X:$051A..$051C -> Y_PAN_VAL; x2 for fs/32) ---
        move    x:>X_PAN_RATE,a1
        move    x:>X_PAN_SYNC,x0
        move    x:<X_TEMPO_RATE,y1
        mac     x0,y1,a
        jeq     <cub_pan_st             ; Rate==0 && Sync==0 -> a=0 (centered)
        asl     a                       ; Scale fs/16 H8S rate -> fs/32
        clr     b
        move    x:<X_PAN_LFO_PH,b1
        add     b,a
        move    a1,x:<X_PAN_LFO_PH
        lsr     #$0e,a
        move    x:<X_P_SINE,r2
        move    a1,n2
        nop
        nop
        move    x:(r2+n2),a             ; ±0.5 sine
        asl     a                       ; ±1.0 full-range sine
        move    a,x0
        move    x:>X_PAN_DEPTH,y0
        mpy     x0,y0,a
cub_pan_st:
        move    a,y:<Y_PAN_VAL

        ; --- 2b. Stage 6 Global LFO 3 & Pre-Decoded 7-Slot Router (Y:$0034..$003A) ---
        ; v1.7.1 LFO 3 Delay: scan all 8 voices' VX_FLAGS bit 7 BEFORE LFO 3 runs so any
        ; fresh Note-On resets Y_LFO3_DLY = 0 with zero Block-0 100% spike (Fix 2A forces
        ; instant $7FFFFF when LFO 3 Delay == 0 or uninitialized!).
        move    #<0,x1                  ; Hoisted: 0 for Y_LFO3_DLY reset & vc_lfo_step x1=0
        move    #<X_VOICE_BASE,r1
        move    #<X_VOICE_STRIDE,n1
        clr     a
        do      #$08,cub_l3t_end
        move    x:(r1)+n1,x0
        or      x0,a
cub_l3t_end:
        btst    #$07,a1
        jcc     <cub_l3_go
        move    x1,y:<Y_LFO3_DLY
cub_l3_go:
        ; Reuses vc_lfo_step unmodified (all 32 factory shapes; x1=0 guards Cross-LFO FM).
        ; Anchor r5 so r5+VS_MM_LFOA reads permanently-zero X_MM_ZERO during global LFO 3!
        move    #>X_MM_ZERO-VS_MM_LFOA,r5
        move    #>X_LFO3_WAVE,r1
        move    #<Y_LFO3_PH,r2
        move    #<Y_LFO3_GATE,r3
        move    #>X_LFO3_SH,r6
        jsr     <vc_lfo_step            ; a = ±0.5 * X_LFO3_DEPTH; y0 = raw pre-depth ±0.5!
        move    y0,y:>Y_MM_LFO3         ; v1.6.0b Mod Matrix raw LFO 3 source (active even if LFO3 Depth==0!)
        move    #<Y_L3_CUT,r2
        move    #<0,x0
        rep     #$07
        move    x0,y:(r2)+              ; Zero all 7 pre-decoded slots (0..6)
        move    #<Y_L3_CUT,r2
        move    x:>X_LFO3_DEST,b
        cmp     #$06,b
        jgt     <cub_lfo3_dn            ; Safety clamp: ignore dest > 6
        move    b1,n2
        cmp     #$05,b
        jne     <cub_l3_chk_ent
        ; Dest 5 (Amp Trem): symmetric unclipped a = lfo3 - (depth >> 1) in [-depth, 0]
        move    x:>X_LFO3_DEPTH,b
        asr     b
        sub     b,a
        jmp     <cub_l3_st
cub_l3_chk_ent:
        cmp     #$04,b
        jne     <cub_l3_st
        ; Dest 4 (Entropy): analog instability fan-out -> Cut, -Res, Amp sag, opposing Osc1/2 drift
        asr     #$03,a,a                ; +a >> 3 (±1 oct cutoff drift @ max)
        neg     a         a,y:<Y_L3_CUT ; -a >> 3 | store L3_CUT
        asr     a         a,y:<Y_L3_RES ; -a >> 4 | store L3_RES
        move    a,y:<Y_L3_AMP
        asr     #$03,a,a                ; a >> 7 (±75c/osc = ±150c opposing pitch drift @ max)
cub_l3_st:
        move    a,y:(r2+n2)
cub_lfo3_dn:

        ; --- 3. Ghost-First (~78%) & Two-Tier H8S Dynamic CPU Guard ---
cub_cpu_guard_chk:
        move    y:>Y_CPU_LOAD_LAST,a
        cmp     #>BLK_GUARD_GHOST,a     ; >= ~78% ($5800): shed ghosts first, then H8S >81%/89%
        jlt     <cub_voices_go
        jsr     <vc_cpu_guard

        ; --- 4. Update All 12 Voices (v = 0..7 H8S + v = 8..11 DSP Ghost Release) ---
cub_voices_go:
        clr     a
        move    a,y:<Y_TMP4             ; v = 0
        move    #<X_VOICE_BASE,r0
        move    #<X_VOICE_STRIDE,n0
        move    #<Y_VOICE_BASE,r4
        move    #<Y_VOICE_STRIDE,n4
        move    #<Y_VOICE_BASE+VY_GATE_FLAGS,r3
        move    #<Y_VOICE_STRIDE,n3
        move    x:<X_P_VSTATE,r5
        move    #<X_VSTATE_STRIDE,n5

cub_voice_loop:
        ; --- Fast Idle-Voice Early Exit (!trig && !gate && env1==0 && amp==0) ---
        jset    #$07,x:(r0),vc_active
        jset    #$03,y:(r3),vc_active
        move    y:(r4+VY_ENV1_LVL),a
        move    x:(r5+VS_AMP_CUR),x0
        or      x0,a
        move    x:(r5+VS_AMP_R_CUR),x0
        or      x0,a
        move    x:(r5+VS_AMP_TGT),x0
        or      x0,a
        jeq     <cub_next_voice

vc_active:
        ; --- 4a. Latch Note-On Trigger (VX_FLAGS bit 7) + Phase 2 Ghost Release Hand-Off ---
        jclr    #$07,x:(r0),vc_no_trig
        bclr    #$07,x:(r0)
        move    x:(r0),a
        ; Steal Interception (v < 8 only; ghosts always have VX_FLAGS == 0):
        ;   1) ATK1 (bit 0) == 1 filters out 100% of Mono Legato slides
        ;   2) VY_ENV1_LVL >= $010000 (-42 dBFS)
        ;   3) Y_CPU_LOAD_LAST < $5800 (~78% spawn gate)
        ;   4) Mono-Retrig guard (v==0 && voices 1..7 idle) inside vc_ghost_handoff
        jclr    #$00,a1,vc_no_ghost
        move    y:(r4+VY_ENV1_LVL),b
        move    #<$01,x0                ; $010000 (-42 dBFS)
        cmp     x0,b
        jlt     <vc_no_ghost
        move    y:>Y_CPU_LOAD_LAST,b
        cmp     #>BLK_GUARD_GHOST,b     ; >= ~78% -> skip spawning new ghost!
        jge     <vc_no_ghost
        jsr     <vc_ghost_handoff       ; Preserves r0, r3, r4, r5, n0/3/4/5, Y_TMP4, a1!
vc_no_ghost:
        ; Save new note's O1/O2/O3_PITCH -> X_OLD_PITCH + v*3 (for future ghost hand-off!)
        move    y:<Y_TMP4,b             ; v (0..7)
        move    b1,x0
        asl     b                       ; 2*v
        add     x0,b                    ; 3*v
        add     #>X_OLD_PITCH,b
        move    b1,r2
        move    x:(r0+VX_O1_PITCH),x0   ; AGU slot 1
        move    x:(r0+VX_O2_PITCH),y0   ; AGU slot 2
        move    x0,x:(r2)+
        move    y0,x:(r2)+
        move    x:(r0+VX_O3_PITCH),x0
        move    x0,x:(r2)

        move    a1,y:(r3)               ; Latch Gate/Attack/LFO flags -> Y:$007E + v*$15

        ; Snap per-voice base cutoff & VS_FILT_CUR on Note-On (instant keytracking, zero slide!)
        move    y:<Y_TMP4,n2            ; v (0..7)
        move    x:<X_P_FBSM,r2
        move    x:(r0+VX_FILT_CUTOFF),x0
        move    #<0,y0
        move    x0,y:(r2+n2)            ; Snap Y_FILT_BASE_SM[v] = new note's keytracked cutoff
        move    y0,x:(r5+VS_FILT_CUR)   ; Force vc_calc_filter to snap VS_FILT_CUR on block 0!

        ; Bit 6: load portamento start note into VY_PORTA_CUR (Y:$0085 + v*$15)
        jclr    #$06,a1,vc_chk_lfo1_rst
        move    x:(r0+VX_PORTA_START),x0
        move    x0,y:(r4+VY_PORTA_CUR)

vc_chk_lfo1_rst:
        ; Shared LFO 1 & LFO 2 Delay/Common/KeySync/OneShot reset on Note-On
        ; v1.7.1: Common=ON copies true free-running Y_GLFO1_PH / Y_GLFO2_PH (Y:$0538..$0539)!
        move    r4,b
        add     #<VY_LFO1_PH,b
        move    b1,r2
        move    #>Y_GLFO1_PH,r1
        move    #<$03,n2
        tfr     a,b                     ; LFO 1 flags: b22=DlyRst, b18=Common, b17=KS, b16=OneShot
        jsr     <vc_lfo_rst_sub
        move    (r2)+n2                 ; r2 -> VY_LFO2_PH
        move    (r1)+                   ; r1 -> Y_GLFO2_PH
        tfr     a,b
        lsr     #$03,b                  ; LFO 2 b19..21 -> b16..18
        bclr    #$16,b1                 ; Clear b22 before copying LFO 2 b23!
        jclr    #$17,a1,vc_lfo2_rst_go
        bset    #$16,b1
vc_lfo2_rst_go:
        jsr     <vc_lfo_rst_sub

vc_chk_phrst:
        ; Bits 15..8: oscillator phase start (0 = free-run, non-zero = reset phases
        ; + filter states, matching stock DSP P:$09BB..$09C9 — extended to SSAW7 & Virus Saw!)
        and     #>$00ff00,a
        jeq     <vc_no_trig
        lsl     #$08,a
        move    a1,x:(r5+VS_PH1)
        move    a1,x:(r5+VS_PH2)
        move    a1,x:(r5+VS_PH3)
        ; Phase-lock Virus Fat Saw 1/2/3 (+$20..+$25) & 7-Saw Supersaw 1/2 (X_SS_PH_BASE+v*$10)
        move    r5,b
        add     #<VS_FS1_PH0,b
        move    b1,r2
        move    a1,x0
        rep     #$06                    ; +$20..+$25 (FS1_PH0..1, FS2_PH0..1, FS3_PH0..1)
        move    x0,x:(r2)+
        move    y:<Y_TMP4,b
        lsl     #$04,b
        add     #>X_SS_PH_BASE,b
        move    b1,r2
        clr     a                       ; Hides r2 AGU latency & prepares zero for HPF clear!
        rep     #$10                    ; X_SS_PH_BASE+v*$10 +$00..+$0F (SS1/2 PH0..6 + HPF)
        move    x0,x:(r2)+
        ; Zero Supersaw HPF (+$07/+$0F); preserve active VS_FILT_S1..S4 on retrigger/steal
        ; to avoid single-sample zero-drop pops (fresh idle voices are already 0 from L384!)
        move    a,x:(r2-$09)            ; SS1_HPF (base + $07)
        move    a,x:(r2-$01)            ; SS2_HPF (base + $0F)
vc_no_trig:

        ; --- 4b. Portamento Update (fs/32 rescaled Linear + Exp Glide) ---
        move    x:(r0+VX_PORTA_TGT),x0
        move    y:(r4+VY_PORTA_CUR),a
        sub     x0,a
        move    x:(r0+VX_PORTA_LIN),b
        asl     b                       ; x2 for fs/32 control rate
        move    b,x1
        add     x1,a ifmi
        sub     x1,a ifpl
        cmpm    x1,a
        clr     a ifle
        move    x:(r0+VX_PORTA_EXP),b
        asl     b                       ; x2 for fs/32 control rate
        move    b,y1
        add     x0,a      a,x1
        mac     -y1,x1,a
        move    a,y:(r4+VY_PORTA_CUR)   ; H8S reads Y:$0085 + v*$15 for legato glide
        move    a,x0
        move    x:<X_P_555555,y0        ; 2/3: 12 semitones ($0C0000) -> 1 oct ($080000)
        mpy     y0,x0,b
        move    b,y:(r4+VY_PORTA_DELTA)

        ; --- 4c. Amp Env (Env 1) & Mod Env (Env 2) via Shared vc_env_step ---
        move    r0,a
        add     #>VX_ENV1_PEAK,a
        move    a1,r1
        move    y:(r4+VY_ENV1_LVL),a
        move    #>$000008,x1            ; Gate bit 3 (atk bit 0 = x1 >> 3)
        jsr     <vc_env_step
        move    a,y:(r4+VY_ENV1_LVL)    ; H8S reads Y:$0087 + v*$15 for voice stealing!

        ; Compute Mono Voice Output Amp Target (Env1 * VoiceLvl * Amp Tremolo)
        move    a,x0
        move    x:(r0+VX_VOICE_LVL),y0
        mpy     y0,x0,a
        move    a,x0
        move    x:<X_P_ONE,a
        move    y:<Y_L3_AMP,y0          ; 0 when inactive (exact unity), [-1..0] for Amp Trem / Entropy
        add     y0,a
        clr     a ifmi
        move    a,y0
        mpy     x0,y0,a
        move    a,x:(r5+VS_AMP_TGT)

        ; Compute Stereo Pan Position: Balance + Stock Pan LFO ± Independent Pan Spread
        ;   Even voices (0,2,4,6): -X_PAN_SPREAD (Left)
        ;   Odd  voices (1,3,5,7): +X_PAN_SPREAD (Right)
        move    x:>X_PAN_BAL,a          ; Static balance (-1..+1)
        move    y:<Y_PAN_VAL,x0         ; Stock Pan Mod LFO (-1..+1)
        add     x0,a      x:>X_PAN_SPREAD,x0 ; + Pan LFO | load Pan Spread
        jset    #$00,y:<Y_TMP4,vc_pan_add
        sub     x0,a                    ; Even voice: -spread (Left)
        jmp     <vc_pan_gains
vc_pan_add:
        add     x0,a                    ; Odd voice: +spread (Right)
vc_pan_gains:
        ; Constant-center stereo balance law:
        ;   gain_L = clamp(1.0 - pan, 0, 1.0), gain_R = clamp(1.0 + pan, 0, 1.0)
        ;   At depth=0 (center): L=1.0, R=1.0; at depth=127: hard L/R alternating!
        move    a,x1                    ; x1 = saturated pan in [-1, +1)
        move    x:<X_P_ONE,y1           ; Hoist 1.0 across L & R
        tfr     y1,a
        sub     x1,a
        clr     a ifmi
        move    a,x0                    ; x0 = gain_L (0..1)
        move    x:(r5+VS_AMP_TGT),y0
        mpy     x0,y0,a                 ; amp_L_tgt
        move    x:(r5+VS_AMP_CUR),x0
        sub     x0,a
        asr     #$05,a,a
        move    a,x:(r5+VS_AMP_STEP)

        tfr     y1,a
        add     x1,a
        clr     a ifmi
        move    a,x0                    ; x0 = gain_R (0..1)
        mpy     x0,y0,a                 ; amp_R_tgt
        move    x:(r5+VS_AMP_R_CUR),x0
        sub     x0,a
        asr     #$05,a,a
        move    a,x:(r5+VS_AMP_R_STEP)

        ; Snap completely silent voices to exact 0 so audio block skips them cleanly
        ; Test VY_ENV1_LVL (not VS_AMP_TGT) so 100% Amp Tremolo troughs never wipe Env2/Filter mid-note!
        move    y:(r4+VY_ENV1_LVL),a
        tst     a
        jne     <vc_env2
        move    x:(r5+VS_AMP_CUR),a
        move    x:(r5+VS_AMP_R_CUR),x0
        or      x0,a
        cmp     #$20,a
        jge     <vc_env2
        clr     a
        move    a,x:(r5+VS_AMP_CUR)
        move    a,x:(r5+VS_AMP_STEP)
        move    a,x:(r5+VS_AMP_R_CUR)
        move    a,x:(r5+VS_AMP_R_STEP)
        ; Also clear filter states & Mod Env (Env 2) when voice goes completely silent
        move    a,y:(r4+VY_ENV2_LVL)
        move    a,x:(r5+VS_FILT_S1)
        move    a,x:(r5+VS_FILT_S2)
        move    a,x:(r5+VS_FILT_S3)
        move    a,x:(r5+VS_FILT_S4)
        move    a,x:(r5+VS_FILT_DEN)    ; Clear Phaser ap4_prev feedback state on idle!

vc_env2:
        move    r0,a
        add     #>VX_ENV2_PEAK,a
        move    a1,r1
        move    y:(r4+VY_ENV2_LVL),a
        move    #>$000010,x1            ; Gate bit 4 (atk bit 1 = x1 >> 3)
        jsr     <vc_env_step
        move    a,y:(r4+VY_ENV2_LVL)

        ; --- 4d. LFO 1 & LFO 2 via Shared Factory-Shape vc_lfo_step ---
        move    r0,a
        add     #>VX_LFO1_WAVE,a
        move    y:<Y_TMP4,b
        cmp     #$08,b
        jge     <vc_glfo_skip           ; Ghost slots (v >= 8) never overwrite live H8S LFO rate ptr!
        move    a1,y:<Y_GLFO_VBASE      ; v1.7.1: Latch latest active H8S voice &VX_LFO1_WAVE!
vc_glfo_skip:
        move    a1,r1
        move    r4,a
        add     #<VY_LFO1_PH,a
        move    a1,r2
        move    r5,a
        add     #<VS_LFO1_SH,a
        move    a1,r6
        move    #<$01,x1                ; LFO 1 One-Shot bit 16 ($010000)
        jsr     <vc_lfo_step
        move    a,y:(r4+VY_LFO1_OUT)

        ; Advance r1 (+4 -> VX_LFO2_WAVE), r2 (+3 -> VY_LFO2_PH), r6 (+1 -> VS_LFO2_SH)
        move    #<$04,n1
        move    #<$03,n2
        move    (r1)+n1
        move    (r2)+n2
        move    (r6)+
        move    #<$08,x1                ; LFO 2 One-Shot bit 19 ($080000)
        jsr     <vc_lfo_step
        move    a,y:(r4+VY_LFO2_OUT)

        ; --- 4d2. v1.7.0 3-Slot Modulation Matrix (fs/32, 8 Sources -> 15 Destinations incl. M2AM/M3AM) ---
        ; Zero 15-word zero-page bus Y:$0000..$000E; fast-skip DO #$03 if X_MM_ANY == 0!
        move    #<Y_MM_DST,r2
        move    #<0,x0
        move    #>X_MM_ANY,r1
        rep     #$0f
        move    x0,y:(r2)+
        move    x:(r1)+,a               ; X_MM_ANY (r1 auto-inc -> X_MM_SLOTS!)
        tst     a
        jeq     <vc_mm_commit
        ; Stage 5 per-voice sources (Env1, Env2, LFO1, LFO2, Vel) -> Y:$006A..$006E
        move    r4,a
        add     #<VY_ENV1_LVL,a
        move    a1,r6
        move    #<Y_MM_VSRCS,r2         ; AGU hidden by 2-cyc DO!
        do      #$04,vc_mm_src_end
        move    y:(r6)+,x0
        move    x0,y:(r2)+
vc_mm_src_end:
        move    x:(r0+VX_VEL),x0
        move    x0,y:(r2)+
        ; 3-slot bipolar MAC loop with Cross-Mod (r7 reads $0C=0 on Slot 0, $0D=M2AM on Slot 1, $0E=M3AM on Slot 2!)
        move    #<Y_MM_SRCS,r6
        move    #<Y_MM_DST,r2
        move    #<Y_MM_FLTS,r7
        do      #$03,vc_mm_slot_end
        move    x:(r1)+,n6              ; src_off (0..8 -> Y:$0066..$006E)
        move    x:(r1)+,n2              ; dst_id  (0..14 -> Y:$0000..$000E)
        move    x:(r1)+,a               ; signed base depth_q23 (-1.0..+0.984, 0=Off)
        move    y:(r7)+,x0              ; Cross-Mod delta (0, M2AM, M3AM)
        add     x0,a                    ; eff_depth = sat(depth + cross_mod)
        move    a,x0
        move    y:(r6+n6),y0
        move    y:(r2+n2),a
        mac     x0,y0,a
        move    a,y:(r2+n2)
vc_mm_slot_end:
vc_mm_commit:
        ; Commit 1-block persistent destinations (AMPR, L1RT, L2RT, LFAM, AMPD, FLTD, FLTS) -> X_VSTATE+$26..$2C
        move    #<Y_MM_AMPR,r6          ; Hoisted before r1 calc -> hides AGU latency on r6 & r1!
        move    r5,a
        add     #<VS_MM_REL,a
        move    a1,r1
        do      #$07,vc_mm_cm_end
        move    y:(r6)+,x0
        move    x0,x:(r1)+
vc_mm_cm_end:

        ; --- 4e. Stage 3 ZDF Filter Control (Full Stock Menu Parity + Hoisting) ---
        jsr     <vc_calc_filter

        ; --- 4f. Mixer Levels (w/ Stock Mod Depths), Hard Sync, TZFM & VS_FLAGS ---
        ;   Sequential r1 walk over contiguous VX_MIX_O3..VX_MIX_R_MOD (+$26..+$30, 1w x:(r1)+!)
        ;   MSB-aligned (1w #<imm8,x0!): b16=O1, b17=O2, b18=O3, b19=Ring, b20=Noise, b21=Sync, b22=FM
        move    r0,a
        add     #<VX_MIX_O3,a
        move    a1,r1
        clr     b
        move    y:(r4+VY_LFO1_OUT),y0
        move    y:(r4+VY_LFO2_OUT),y1

        move    x:(r1)+,a               ; +$26: VX_MIX_O3
        move    x:(r1)+,x0              ; +$27: VX_MIX_O3_MOD
        move    y:(r4+VY_ENV2_LVL),x1
        mac     x0,x1,a   #<$04,x0      ; + Env 2 mod | b18 = O3 ($040000)
        jsr     <vc_mix_chk
        move    a,x:(r5+VS_LVL3)

        move    x:(r1)+,a               ; +$28: VX_MIX_O2
        move    x:(r1)+,x0              ; +$29: VX_MIX_O2_MOD
        mac     x0,y1,a   #<$02,x0      ; + LFO 2 mod | b17 = O2 ($020000)
        jsr     <vc_mix_chk
        move    a,x:(r5+VS_LVL2)

        move    x:(r1)+,a               ; +$2A: VX_MIX_O1
        move    x:(r1)+,x0              ; +$2B: VX_MIX_O1_M1
        mac     x0,y0,a   x:(r1)+,x0    ; + LFO 1 mod | +$2C: VX_MIX_O1_M2
        mac     x0,y1,a   #<$01,x0      ; + LFO 2 mod | b16 = O1 ($010000)
        jsr     <vc_mix_chk
        move    a,x:(r5+VS_LVL1)

        move    x:(r1)+,a               ; +$2D: VX_MIX_NOISE
        move    x:(r1)+,x0              ; +$2E: VX_MIX_N_MOD
        mac     x0,y0,a   #<$10,x0      ; + LFO 1 mod | b20 = Noise ($100000)
        jsr     <vc_mix_chk
        move    a,x:(r5+VS_MIX_NOISE)

        move    x:(r1)+,a               ; +$2F: VX_MIX_RING
        move    x:(r1)+,x0              ; +$30: VX_MIX_R_MOD
        mac     x0,y0,a   #<$0b,x0      ; + LFO 1 mod | Ring requires O1+O2+Ring
        jsr     <vc_mix_chk
        move    a,x:(r5+VS_MIX_RING)

        move    x:(r0+VX_SYNC_MODE),a
        cmp     #$03,a                  ; Stock H8S 0x12228: $03 = Sync ON, $06 = Sync OFF!
        jne     <vc_f_fm
        bset    #$15,b1                 ; b21 = Hard Sync

vc_f_fm:
        move    x:(r0+VX_FM_BASE),a
        move    x:(r0+VX_FM_ENV2),x0
        mac     x0,x1,a                 ; x1 still holds VY_ENV2_LVL!
        move    x:(r0+VX_FM_LFO2),x0
        mac     x0,y1,a   #<$42,x0      ; + LFO 2 | FM requires O2+FM ($420000)
        jsr     <vc_mix_chk
        move    a,x:(r5+VS_FM_LVL)

vc_f_store:
        move    b1,x:(r5+VS_FLAGS)
        move    b1,y:<Y_TMP7

        ; --- 4g. Update Active Oscillators (Osc 1, Osc 2, Osc 3) ---
        jclr    #$10,y:<Y_TMP7,vc_osc2
        move    r0,a
        add     #<VX_O1_WAVE,a
        move    a1,r1
        move    r5,r6
        jsr     <vc_calc_osc

        move    y:<Y_TMP8,a
        cmp     #$08,a
        jne     <vc_osc2
        jsr     <vc_calc_ss_incs

vc_osc2:
        jset    #$11,y:<Y_TMP7,vc_do_osc2
        jclr    #$15,y:<Y_TMP7,vc_osc3
vc_do_osc2:
        move    r0,a
        add     #<VX_O2_WAVE,a
        move    a1,r1
        move    r5,a
        add     #<VS_PH2,a
        move    a1,r6
        jsr     <vc_calc_osc

        move    y:<Y_TMP8,a
        cmp     #$08,a
        jne     <vc_osc3
        jsr     <vc_calc_ss_incs

vc_osc3:
        jclr    #$12,y:<Y_TMP7,cub_next_voice
        move    r0,a
        add     #<VX_O3_WAVE,a
        move    a1,r1
        move    r5,a
        add     #<VS_PH3,a
        move    a1,r6
        jsr     <vc_calc_osc

        ; Osc 3 budget optimization: map Wave 8 (Supersaw) -> Wave 9 (Virus TI Fat Saw)
        move    y:<Y_TMP8,a
        cmp     #$08,a
        jne     <cub_next_voice
        move    #>osc_w9_fatsaw,x0
        move    x0,x:(r5+VS_WAVE3)

cub_next_voice:
        move    (r0)+n0
        move    (r4)+n4
        move    (r3)+n3
        move    (r5)+n5
        move    y:<Y_TMP4,a
        add     #$01,a
        move    a1,y:<Y_TMP4
        cmp     #$08,a
        jne     <cub_nv_chk
        move    #>X_GHOST_VX,r0         ; v == 8: switch r0 to 4 contiguous Ghost VX_* ($2400..$258F)!
cub_nv_chk:
        cmp     #$0c,a
        jlt     <cub_voice_loop
cub_done:
        ; v1.7.1 Fix 1: Advance true free-running global LFO 1 & LFO 2 phases once per block
        ; (after cub_voice_loop -> exact 0-block skew between new & already-playing voices!)
        move    y:<Y_GLFO_VBASE,a
        tst     a
        jeq     <cub_glfo_rts
        add     #$02,a                  ; &VX_LFO1_WAVE + 2 -> &VX_LFO1_RATE
        move    a1,r1
        move    #<$06,n1                ; Stride from +$54 -> +$5A (&VX_LFO2_RATE)
        move    #>Y_GLFO1_PH,r2
        move    x:<X_TEMPO_RATE,y1
        do      #$02,cub_glfo_end
        clr     a
        move    x:(r1)+,a1              ; VX_LFOx_RATE
        move    x:(r1)+,x0              ; VX_LFOx_SYNC
        mac     x0,y1,a
        asl     a                       ; Scale fs/16 H8S rate -> fs/32
        clr     b
        move    y:(r2),b1
        add     b,a
        move    a1,y:(r2)+
        move    (r1)+n1
cub_glfo_end:
cub_glfo_rts:
        rts

; Shared Note-On LFO 1/2 Delay/Common/KeySync/OneShot reset (preserves a, r1, r2, r4, r5!)
; Inputs: r2 = &VY_LFOx_PH (r2+2 = DLY), r1 = &Y_VOICE_BASE+VY_LFOx_PH,
;         b1 = normalized flags (b22=DlyRst, b18=Common, b17=KeySync, b16=OneShot)
vc_lfo_rst_sub:
        jclr    #$16,b1,vlr_dly_ok
        move    #<0,x0
        jclr    #$10,b1,vlr_dly_st
        move    #<$80,x0
vlr_dly_st:
        move    x0,y:(r2+$02)
vlr_dly_ok:
        jclr    #$12,b1,vlr_ks
        move    y:(r1),x0
        move    x0,y:(r2)
        rts
vlr_ks:
        jset    #$11,b1,vlr_zero
        jclr    #$10,b1,vlr_ret
vlr_zero:
        move    #<0,x0
        move    x0,y:(r2)
vlr_ret:
        rts

; -----------------------------------------------------------------------------
; Unified Analog RC-Attack & Exponential Decay/Release Helper (Env 1 & Env 2)
;   - Analog RC-charge Attack toward 1.25*peak overshoot target (razor-sharp
;     0.33-0.67 ms bypass for Atk 0..2, smooth pickup on retrigger, 227 ms @ 64)
;   - Musical ~10.3-octave Decay/Release curve via shared `vc_remap_rate`
;     (p=0.78125, bias=$67 -> 6.3 ms @ 0, 41 ms @ 32, 251 ms @ 64, 1.53 s @ 96,
;      8.84 s @ 127 to -20 dB; generous sweet spot across 75% of knob travel!)
;   - Zero Q23 stalling in ALL phases (low-velocity Attack, Sustain-Up, Decay, Rel)
; Inputs:  r1 = &VX_ENVx_PEAK (+0=PEAK,+1=ATK,+2=DEC,+3=REL,+4=SUS)
;          r3 = &VY_GATE_FLAGS, a = cur_lvl, x1 = gate mask ($08 or $10)
; Output:  a  = new_lvl (>= 0), atk bit cleared in y:(r3) when peak reached
; -----------------------------------------------------------------------------
vc_env_step:
        move    a,y:<Y_TMP0             ; Y_TMP0 = cur_lvl
        move    x:(r1+$00),y0           ; y0 = peak
        move    y:(r3),b                ; b = gate/atk flags
        and     x1,b                    ; Gate active?
        jeq     <ves_rel
        move    x1,a                    ; Derive atk_mask = gate_mask >> 3 ($08->$01, $10->$02)
        asr     #$03,a,a
        move    a1,x0
        move    y:(r3),b
        and     x0,b                    ; Attack phase?
        jne     <ves_atk
        ; Decay -> Sustain: half_tgt = 0.5 * peak * clamp(sus + FLTS_mod), raw_rate = x:(r1+$02)
        move    x:(r1+$04),a            ; sus
        jclr    #$04,x1,ves_sus_ok      ; Env 1 (x1=$08) skips FLTS; Env 2 (x1=$10) adds VS_MM_FLTS
        move    x:(r5+VS_MM_FLTS),x0
        add     x0,a
        clr     a ifmi
ves_sus_ok:
        move    a,x0                    ; x0 = modulated sustain in [0, $7FFFFF]
        mpy     y0,x0,b
        asr     b                       ; 0.5 * sus_tgt
        move    b,y:<Y_TMP1             ; Y_TMP1 = half_tgt
        move    x:(r1+$02),a            ; raw H8S dec
        move    x:(r5+VS_MM_DEC),b      ; Dest 10: Amp Env 1 Decay mod (AMPD)
        jclr    #$04,x1,ves_dr_bias
        move    x:(r5+VS_MM_FLTD),b     ; Dest 11: Filter Env 2 Decay mod (FLTD)
        jmp     <ves_dr_bias
ves_rel:
        clr     b
        move    b,y:<Y_TMP1             ; Y_TMP1 = half_tgt = 0
        move    x:(r1+$03),a            ; raw H8S rel
        move    x:(r5+VS_MM_REL),b      ; Dest 6: Amp Env 1 Release mod (AMPR)
        jclr    #$04,x1,ves_dr_bias
        clr     b                       ; Env 2 Release unmodulated
ves_dr_bias:
        move    #<$6f,y1                ; Dec/Rel bias = $6F0000 (+1 oct for fs/32: 251 ms @ 64, 8.84 s @ 127)
        move    b,y:<Y_TMP3             ; Save Dec/Rel mod (AMPD/AMPR for Env 1, FLTD for Env 2!)
        move    #<0,x0                  ; Y_TMP2 = 0 (not attacking)
        move    x0,y:<Y_TMP2
        jmp     <ves_do_remap
ves_atk:
        ; Analog RC-charge Attack toward 1.25 * peak (half_tgt = 0.625 * peak)
        ; x0 still holds atk_mask ($01 or $02) -> non-zero flags Attack!
        tfr     y0,a
        asr     a                       ; 0.5 * peak
        tfr     a,b
        asr     #$02,b,b                ; 0.125 * peak
        add     b,a                     ; 0.625 * peak
        move    a,y:<Y_TMP1             ; Y_TMP1 = half_tgt
        move    x:(r1+$01),a            ; raw H8S atk
        clr     b         #<$76,y1      ; Attack never modulated | Atk bias = $760000
        move    b,y:<Y_TMP3             ; Attack never modulated by AMPD/AMPR!
        move    x0,y:<Y_TMP2            ; Save atk_mask
ves_do_remap:
        ; Power-Law Envelope Rate Remapper: a = 2^(y1 + 0.78125*log2(a) - 1.5*mod)
        ; Compresses H8S's 13.2-oct rate onto a musical ~10.3-oct analog knob curve;
        ; Env 1 Dec/Rel Mod Matrix sweeps full 0..127 range exponentially (±11.8 oct @ ±0.5, clamped [$14..$67])!
        tst     a
        jeq     <ves_have_rate          ; Guard uninitialized rate == 0
        clb     a,b                     ; b1 = -e in [-22..0]
        normf   b1,a                    ; a = mantissa in [$400000..$7FFFFF]
        move    #<$40,x0                ; 0.5 Q23 ($400000, 1w!)
        sub     x0,a                    ; a - 0.5 in [0..$3FFFFF]
        asr     #$04,a,a                ; frac in $040000/oct
        asl     #$12,b,b                ; int in $040000/oct
        add     b,a                     ; log2(r_h8s) in $040000/oct
        move    a,x1
        move    #<$64,x0                ; p = 0.78125 = $640000 (1w!)
        mpy     x0,x1,a
        asl     a                       ; p * log2(r_h8s) in $080000/oct
        add     y1,a                    ; + bias ($670000 Dec/Rel, $6E0000 Atk)
        clr     a ifmi
        move    y:<Y_TMP3,b             ; Env 1 Dec/Rel mod (0 for Atk / Env 2 / unmodulated)
        tst     b
        jeq     <ves_exp_call
        sub     b,a                     ; -1.0 * mod (pos mod -> slower rate = longer time!)
        asr     b
        sub     b,a                     ; -1.5 * mod (full 0..127 sweep for bipolar LFO ±0.5!)
        cmp     y1,a                    ; y1 == $6F0000 (~slider 0, 6.3 ms)
        tfr     y1,a ifgt
        move    #<$1c,x0                ; $1C0000 (~slider 127, 8.84 s @ fs/32, zero stall!)
        cmp     x0,a
        tfr     x0,a iflt
ves_exp_call:
        jsr     <vc_exp_lut             ; a = r_eff (preserves y0, r0, r1, r3, r4, r5, r6!)
ves_have_rate:
        move    a,x1                    ; x1 = r_eff
        move    y:<Y_TMP1,a             ; half_tgt
        asl     a         y:<Y_TMP0,b   ; Exact 56-bit target | cur_lvl
        sub     b,a                     ; Exact 56-bit diff = target - cur (exact to bit 0!)
        jeq     <ves_ret_cur
        asr     a                       ; 0.5 * diff (fits Q23 [-0.5..+0.625]; -1 >> 1 = -1!)
        move    a,x0
        mpy     x0,x1,b                 ; 0.5 * (target - cur) * r_eff
        asl     b                       ; step = (target - cur) * r_eff
        move    b,x0                    ; Hardware-saturated 24-bit step (clamps >1.0 to $7FFFFF!)
        move    x0,b                    ; Exact 24-bit step in b (zeroes b0, sign-extends b2)
        tst     b
        jne     <ves_apply              ; Non-zero (incl. -1 borrow when diff < 0!)
        move    #<$01,b1                ; +1 LSB anti-stall floor when diff > 0 (b==0 -> b2/b0==0)!
ves_apply:
        move    y:<Y_TMP0,a             ; cur_lvl
        add     b,a                     ; new_lvl = cur + step
        clr     a ifmi                  ; Clamp >= 0
        move    y:<Y_TMP2,b             ; Attacking? (atk_mask != 0)
        tst     b
        jeq     <ves_done
        cmp     y0,a                    ; Reached peak?
        jmi     <ves_done
        tfr     y0,a      b1,x0         ; Clamp exact peak | atk_mask
        move    y:(r3),b
        eor     x0,b                    ; Clear atk bit in Y_GATE_FLAGS
        move    b1,y:(r3)
        rts
ves_ret_cur:
        move    y:<Y_TMP0,a
ves_done:
        rts

; -----------------------------------------------------------------------------
; Shared Factory LFO Shape Evaluator (LFO 1 & LFO 2, fs/16 Block Rate)
; Inputs:  r1 = &VX_LFOx_WAVE (+0=WAVE,+1=PHOFF,+2=RATE,+3=SYNC,+4=MODE,+7=SCALE)
;          r2 = &VY_LFOx_PH, r3 = &VY_GATE_FLAGS, r6 = &VS_LFOx_SH, x1 = oneshot mask
; Output:  a  = scaled LFO output (nominal ±0.5 * SCALE, matching stock Sine depth)
; Shapes:  0=Sine, 1=Tri, 2=Saw, 3=Square, 4=Rand S&H, 5=Quant S&H,
;          6=Crossfade, 7..9=ExpDec, 10..12=ExpAtk, 13..19=EnvArch, 20..31=Steps
; -----------------------------------------------------------------------------
vc_lfo_step:
        ; 1. Advance 24-bit unsigned LFO phase (Free + Tempo Sync)
        move    x:(r1)+,a               ; +$00: VX_LFOx_WAVE
        sub     #>$000499,a
        clr     a ifmi
        asr     #$02,a,a
        move    a1,y:<Y_TMP2            ; shape_idx (0..31)
        move    x:(r1)+,x0              ; +$01: VX_LFOx_PHOFF
        clr     a         x0,y:<Y_TMP0
        move    x:(r1)+,a1              ; +$02: VX_LFOx_RATE
        move    x:(r1)+,x0              ; +$03: VX_LFOx_SYNC
        move    x:<X_TEMPO_RATE,y1
        mac     x0,y1,a
        asl     a         x1,b          ; Scale fs/16 -> fs/32 | check One-Shot mask
        ; Stage 6 Dest 6 (Cross-LFO FM) + v1.6.1 Dest 7/8 (L1RT/L2RT) Exponential Rate Mod
        ; Independent per-LFO routing (x1=$01: LFO 1, x1=$08: LFO 2, x1=0: LFO 3 bypass)
        ; Exponential 2^(11*mod) via vc_exp_lut (~±5.4 oct = 42.6x @ LFO ±0.5, drives 64->127, never stalls!)
        tst     b
        jeq     <vls_no_fm
        move    x:(r5+VS_MM_LFO1R),y0   ; Default: LFO 1 rate mod
        move    #<$01,x0                ; $010000 = LFO 1 mask (vs $080000 = LFO 2)
        cmp     x0,b
        jeq     <vls_fm_add
        move    x:(r5+VS_MM_LFO2R),y0   ; LFO 2 rate mod
vls_fm_add:
        move    y:<Y_L3_FM,b
        add     y0,b
        jeq     <vls_no_fm              ; 0 mod -> fast skip (0 cycles, bit-exact unity!)
        move    a,y:<Y_TMP6             ; Save base_rate
        move    r2,y:<Y_TMP1            ; Save &VY_LFOx_PH (vc_exp_lut clobbers r2)
        move    x1,y:<Y_TMP3            ; Save One-Shot mask (vc_exp_lut clobbers x1)
        move    b,x0
        move    #<$58,y0                ; 0.6875 Q23 = 11 oct/unit (±5.41 oct @ LFO ±0.492 -> 42.6x!)
        move    #<$50,a                 ; Center $500000 (oct 10 -> 1/64 Q23)
        mac     x0,y0,a
        clr     a ifmi
        move    #<$7f,x0                ; Cap <= $7F0000 (+5.875 oct = 58.7x)
        cmp     x0,a
        tfr     x0,a    ifgt
        jsr     <vc_exp_lut             ; a = 2^(delta_oct) / 64 in Q23
        move    y:<Y_TMP6,x0            ; Restore base_rate
        move    a,y0
        mpy     x0,y0,a                 ; 48-bit exact product in a1:a0
        asl     #$06,a,a                ; * 64 (full 56-bit headroom!)
        move    #>$155400,x0            ; Max LFO rate clamp (exact knob 127 = 125 Hz @ fs/32!)
        cmp     x0,a
        tfr     x0,a    ifgt
        move    y:<Y_TMP1,r2
        move    y:<Y_TMP3,x1
vls_no_fm:
        ; v1.7.1 Fix 2A: Instant 100% LFO 1/2/3 on Block 0 when LFO Delay == 0 ($10C800@48k /
        ; $12C000@44.1k -> >= $100000) or uninitialized LFO 3 (DELAY==0 && DSYNC==0).
        ; Keeps Delay >= 1 (<= $0EC000) & Tempo Delay Sync intact at both 44.1k & 48k!
        move    x:(r1+$01),b            ; VX_LFOx_DELAY
        move    #<$10,x0                ; $100000 MSB-aligned threshold
        cmp     x0,b
        jge     <vls_dly_one
        move    x:(r1+$02),x0           ; VX_LFOx_DSYNC
        or      x0,b                    ; 0 only for uninitialized LFO 3 (boot/legacy sim)
        jne     <vls_dly_ok
vls_dly_one:
        move    x:<X_P_ONE,x0           ; $7FFFFF (+1.0)
        move    x0,y:(r2+$02)           ; Force VY_LFOx_DLY = $7FFFFF (zero hold/fade lag!)
vls_dly_ok:
        ; Gate Delay hold: if VY_LFOx_DLY (r2+$02) < 0, freeze phase advance!
        move    y:(r2+$02),b
        tst     b
        clr     a ifmi
        clr     b
        move    y:(r2),b1               ; old_ph
        add     b,a       #<0,y0        ; new_ph | wrap = 0
        clr     a         a1,x0
        move    x0,a1
        cmp     b,a
        jge     <vls_no_wrap
        move    #<$01,y0                ; wrap != 0 (tested via tst b; 1w!)
        move    y:(r3),b
        and     x1,b                    ; One-Shot bit?
        jeq     <vls_no_wrap
        move    x:<X_P_FFFFFF,a1
vls_no_wrap:
        move    a1,y:(r2)
        clr     b         y0,y:<Y_TMP1  ; clear b | save wrap flag
        move    y:<Y_TMP0,b1            ; PHOFF
        add     b,a       r2,y:<Y_TMP0  ; + PHOFF | save VY_LFOx_PH ptr
        move    a1,b1                   ; b1 = effective 24-bit phase
        move    y:<Y_TMP2,a             ; shape_idx (0..31)

        ; 2. Compact Factory LFO Shape Evaluator (all ±0.5 Q23 = ±$400000)
        tst     a
        jeq     <vls_sine               ; 0: Sine
        cmp     #$01,a
        jeq     <vls_tri                ; 1: Triangle
        cmp     #$02,a
        jeq     <vls_saw                ; 2: Sawtooth
        cmp     #$03,a
        jeq     <vls_sqr                ; 3: Square
        cmp     #$05,a
        jle     <vls_sh                 ; 4: Rand S&H, 5: Quant S&H
        cmp     #$0c,a
        jle     <vls_exp                ; 6: Xfade, 7..9: ExpDec, 10..12: ExpAtk
        cmp     #$13,a
        jle     <vls_arch               ; 13..19: Sust/Piano/ExpUpDown
        cmp     #$1f,a
        jeq     <vls_noise              ; 31: Broadband fs/16 White Noise (all LFOs 1/2/3!)
        ; 20..30: Rhythmic 8-step patterns (Chromatic/MajModes/Pattern1..8)
        clr     a
        move    b1,a1
        and     #>$e00000,a
        move    y:<Y_TMP2,b1
        lsl     #$14,b
        move    b1,x0
        eor     x0,a
        move    a1,a                    ; Sign-extend before asr -> bipolar ±0.5!
        asr     a
        jmp     <vls_scale

vls_sine:
        clr     a
        move    b1,a1
        lsr     #$0e,a
        move    x:<X_P_SINE,r2
        move    a1,n2
        nop
        nop
        move    x:(r2+n2),a
        jmp     <vls_scale

vls_tri:
        move    b1,a
        abs     a
        sub     #>$400000,a
        jmp     <vls_scale

vls_saw:
        move    b1,a
        asr     a
        jmp     <vls_scale

vls_sqr:
        move    b1,b
        tst     b         #<$40,a
        jpl     <vls_scale
        neg     a
        jmp     <vls_scale

vls_sh:
        ; Shape 4 = Rand S&H, Shape 5 = Smooth Random ("Perlin-style" C1 smoothstep)
        ; Preserves x1 (One-Shot mask)! r2 = &VY_LFOx_PH (r2+$01 = VY_LFOx_PREV)
        move    y:<Y_TMP1,b
        tst     b
        jne     <vls_sh_latch
        move    x:(r6),b
        tst     b
        jne     <vls_sh_hold
vls_sh_latch:
        move    x:(r6),x0               ; Latch prev_rand = old target_rand
        move    x0,y:(r2+$01)           ; -> VY_LFOx_PREV (+$09 / +$0C)
        jsr     <vc_lfsr_next
        move    a,x:(r6)
vls_sh_hold:
        move    x:(r6),a                ; target_rand (±0.5)
        move    y:<Y_TMP2,b
        cmp     #$05,b                  ; Shape 5 = Smooth Random?
        jne     <vls_scale              ; Shape 4 = Standard Rand S&H
        ; C1 cubic smoothstep s(u) = 3*u^2 - 2*u^3 = 4 * u^2 * (0.75 - 0.5*u)
        ; using raw phase y:(r2) so cycle wrap ALWAYS aligns cleanly with u == 0!
        clr     b
        move    y:(r2),b1
        lsr     b                       ; u in [0, 1.0) Q23
        move    b,x0                    ; x0 = u
        mpy     x0,x0,a                 ; u^2
        asr     b         a,y0          ; 0.5 * u | y0 = u^2
        neg     b                       ; -0.5 * u
        add     #>$600000,b             ; 0.75 - 0.5 * u
        move    b,x0
        mpy     x0,y0,a                 ; u^2 * (0.75 - 0.5 * u)
        asl     #$02,a,a                ; s(u) = 3*u^2 - 2*u^3 in [0, 1.0)
        move    a,y0
        move    x:(r6),a                ; target_rand (±0.5)
        move    y:(r2+$01),b            ; prev_rand (±0.5)
        sub     b,a                     ; delta = target - prev (in [-1, +1))
        tfr     b,a       a,x0          ; a = prev_rand | x0 = delta
        mac     x0,y0,a                 ; prev_rand + s(u) * (target - prev) (±0.5)
        jmp     <vls_scale

vls_exp:
        ; 6=Crossfade (linear u/2), 7..9=ExpDec ((1-u)^2/2), 10..12=ExpAtk (u^2/2)
        clr     a
        move    b1,a1
        lsr     a         y:<Y_TMP2,b   ; u in [0, 1.0) | load shape_idx
        cmp     #$06,b
        jeq     <vls_half
        cmp     #$09,b
        jgt     <vls_sq
        move    x:<X_P_ONE,b
        sub     a,b                     ; 1 - u for Exp Decay
        tfr     b,a
vls_sq:
        move    a,x0
        mpy     x0,x0,a                 ; u^2
vls_half:
        asr     a
        jmp     <vls_scale

vls_arch:
        move    b1,a
        abs     a         x:<X_P_ONE,b
        sub     a,b
        tfr     b,a
        jmp     <vls_sq

vls_noise:
        jsr     <vc_lfsr_next
        jmp     <vls_scale

; Shared 24-bit Galois LFSR random step -> signed ±0.5 Q23 in a (preserves r1..r6, x1, y1)
vc_lfsr_next:
        clr     a
        move    y:<Y_LFSR_STATE,a1
        lsr     a         #<$e1,x0
        eor     x0,a    ifcs
        move    a1,y:<Y_LFSR_STATE
        move    a1,a                    ; Sign-extend [-1, +1)
        asr     a                       ; ±0.5 Q23 (matches Sine/Tri/S&H scale!)
        rts

vls_scale:
        ; Apply VX_LFOx_MODE DC offset (0=bipolar, $400000=unipolar) + Delay/Fade-In
        ; Note: r1 is at +$04 (MODE), +$05=DELAY, +$06=DSYNC, +$07=SCALE!
        move    x:(r1+$00),x0           ; VX_LFOx_MODE
        add     x0,a      y:<Y_TMP0,r2  ; + MODE | restore VY_LFOx_PH ptr (5 insns before r2!)
        move    x:(r1+$01),b            ; VX_LFOx_DELAY
        move    x:(r1+$02),x0           ; VX_LFOx_DSYNC
        move    x:<X_TEMPO_RATE,y1
        mac     x0,y1,b                 ; delay_step = DELAY + DSYNC * TEMPO
        asl     b                       ; Scale fs/16 H8S delay rate -> fs/32
        move    y:(r2+$02),y0           ; cur_dly
        add     y0,b                    ; new_dly = sat(cur_dly + delay_step)
        move    b,y:(r2+$02)            ; Store updated VY_LFOx_DLY
        tfr     y0,b
        tst     b                       ; Gate Delay waiting (cur_dly < 0)?
        jmi     <vls_dly_mute
        move    y:(r3),b
        and     x1,b                    ; One-Shot / Gate Delay mode? (skip fade mul)
        jne     <vls_mul_scale
        move    a,x0
        mpy     y0,x0,a                 ; Smooth linear Fade-In: lfo * cur_dly!
        jmp     <vls_mul_scale
vls_dly_mute:
        clr     a
vls_mul_scale:
        move    a,y0                    ; Preserved across return for raw pre-depth LFO 3!
        move    x:(r1+$03),x0           ; +$07: VX_LFOx_SCALE
        mpy     y0,x0,a
        move    x:(r5+VS_MM_LFOA),y1    ; v1.6.0b Dest 8: LFO 1+2 Amount (0 for LFO 3 via X_MM_ZERO!)
        move    a,x0
        mac     x0,y1,a                 ; a = a * clamp(1 + VS_MM_LFOA, 0, 2)
        rts

; -----------------------------------------------------------------------------
; Phase 2 (v1.7.3): 12-Voice Ghost Release Steal Hand-Off (`vc_ghost_handoff`)
; Copies live stolen state from H8S voice v (0..7) into free/quietest ghost slot
; g = 8 + g_idx (8..11), patches 6 note-specific VX_* fields from X_OLD_PITCH &
; Y_FILT_BASE_SM / VY_PORTA_CUR, forces ghost into Release (VY_GATE_FLAGS = 0),
; and zero-resets voice v to prevent block-0 double-amplitude clicks!
; Preserves: r0, r3, r4, r5, n0, n3, n4, n5, Y_TMP4 (v), a1 (VX_FLAGS)
; -----------------------------------------------------------------------------
vc_ghost_handoff:
        move    a1,y:<Y_TMP9            ; Save VX_FLAGS (restored at vgh_ret!)

        ; 1. Mono-Retrig Guard: if v == 0 and all voices 1..7 are silent -> skip!
        move    y:<Y_TMP4,a
        tst     a
        jne     <vgh_find_slot          ; v >= 1 -> polyphonic or unison
        move    #>Y_VOICE_BASE+Y_VOICE_STRIDE+VY_ENV1_LVL,r1 ; v=1 VY_ENV1_LVL ($009C)
        move    #<Y_VOICE_STRIDE,n1
        clr     b
        do      #$07,vgh_mono_end       ; 2-cyc DO hides r1/n1 AGU!
        move    y:(r1)+n1,x0
        or      x0,b
vgh_mono_end:
        tst     b
        jeq     <vgh_ret                ; Mono Retrig (only v=0 audible) -> no ghost!

vgh_find_slot:
        ; 2. Pick first free (env==0) or quietest active ghost slot g_idx in 0..3 (v=8..11)
        move    #>Y_VOICE_BASE+8*Y_VOICE_STRIDE,r1 ; Ghost 0 Y_VSTATE ($011F)
        move    #<Y_VOICE_STRIDE,n1
        move    x:<X_P_ONE,b            ; min_env = $7FFFFF
        move    #<0,x0                  ; Default best_g = 0 (handles all-$7FFFFF tie)
        move    x0,y:<Y_TMP8            ; Y_TMP8 = best_g (0..3)
        move    x0,y:<Y_TMP7            ; Y_TMP7 = cur_g  (0..3)
        do      #$04,vgh_find_end
        move    y:(r1+VY_ENV1_LVL),a
        cmp     b,a
        jge     <vgh_f_nx               ; Strict < picks FIRST free (0) or quietest ghost!
        tfr     a,b
        move    y:<Y_TMP7,x0
        move    x0,y:<Y_TMP8
vgh_f_nx:
        move    y:<Y_TMP7,a             ; Legal target (<= LA - 3)
        add     #$01,a
        move    a1,y:<Y_TMP7
        move    (r1)+n1                 ; LA
vgh_find_end:

        ; 3. Copy VX_* ($64 words): r0 -> X_GHOST_VX + g_idx * $64 (100 = 64 + 32 + 4)
        move    y:<Y_TMP8,a
        lsl     #$02,a                  ; 4 * g_idx
        tfr     a,b
        lsl     #$03,a                  ; 32 * g_idx
        add     a,b                     ; 36 * g_idx
        lsl     a                       ; 64 * g_idx
        add     a,b                     ; 100 * g_idx
        add     #>X_GHOST_VX,b
        move    b1,r2
        move    b1,r6                   ; Save &X_GHOST_VX[g_idx] for 6-field patch
        move    r0,r1
        move    #<$64,a1
        jsr     <vgh_copy_x             ; IVT2 helper

        ; 3b. Patch 6 note-specific VX_* fields in ghost snapshot (r6):
        ;     VX_FLAGS = 0, O1/O2/O3_PITCH = X_OLD_PITCH[v], FILT_CUTOFF = Y_FILT_BASE_SM[v],
        ;     PORTA_TGT = VY_PORTA_CUR; also copy Y_FILT_BASE_SM[v] -> [8 + g_idx]!
        move    y:<Y_TMP4,b             ; v (0..7)
        move    b1,x0
        asl     b
        add     x0,b                    ; 3*v
        add     #>X_OLD_PITCH,b
        move    b1,r1
        move    #<0,x0                  ; AGU slot 1
        move    x0,x:(r6)               ; AGU slot 2: ghost.VX_FLAGS = 0!
        move    x:(r1)+,x0
        move    x0,x:(r6+VX_O1_PITCH)
        move    x:(r1)+,x0
        move    x0,x:(r6+VX_O2_PITCH)
        move    x:(r1)+,x0
        move    x0,x:(r6+VX_O3_PITCH)

        move    x:<X_P_FBSM,r1          ; Y_FILT_BASE_SM ($04C0)
        move    y:<Y_TMP4,n1            ; v (0..7)
        move    y:<Y_TMP8,a             ; g_idx (0..3) — AGU slot 1
        add     #$08,a                  ; g = 8 + g_idx — AGU slot 2
        move    a1,y:<Y_TMP6            ; Save g (8..11) for X_VSTATE & X_SS_PH
        move    y:(r1+n1),x0            ; Old smoothed keytracked cutoff
        move    x0,x:(r6+VX_FILT_CUTOFF)
        move    a1,n1                   ; n1 = g (8..11)
        move    y:(r4+VY_PORTA_CUR),y0  ; AGU slot 1: freeze ghost glide at stolen pitch
        move    y0,x:(r6+VX_PORTA_TGT)  ; AGU slot 2 (2w indexed)
        move    x0,y:(r1+n1)            ; Copy Y_FILT_BASE_SM[v] -> Y_FILT_BASE_SM[g]!

        ; 4. Copy X_VSTATE ($40 words): r5 -> X_VSTATE_BASE + g * $40
        move    y:<Y_TMP6,a             ; g (8..11)
        lsl     #$06,a                  ; g * $40
        move    x:<X_P_VSTATE,x0
        add     x0,a
        move    a1,r2
        move    r5,r1
        move    #<$40,a1
        jsr     <vgh_copy_x

        ; 5. Copy X_SS_PH_BASE ($10 words): v*$10 -> g*$10 (Y_SS_INC_BASE recomputed this block!)
        move    y:<Y_TMP4,a
        lsl     #$04,a
        add     #>X_SS_PH_BASE,a
        move    a1,r1
        move    y:<Y_TMP6,a
        lsl     #$04,a
        add     #>X_SS_PH_BASE,a
        move    a1,r2
        move    #<$10,a1
        jsr     <vgh_copy_x

        ; 6. Copy Y_VSTATE ($15 words): r4 -> Y_VOICE_BASE + (8 + g_idx)*$15, force gate = 0
        move    y:<Y_TMP8,a
        tfr     a,b
        lsl     #$02,a                  ; 4*g_idx
        add     a,b                     ; 5*g_idx
        lsl     #$02,a                  ; 16*g_idx
        add     a,b                     ; 21*g_idx ($15*g_idx)
        add     #>Y_VOICE_BASE+8*Y_VOICE_STRIDE,b
        move    b1,r2
        move    b1,r6                   ; Save &Y_VSTATE[g] for gate clear
        move    r4,r1
        move    #<$15,a1
        jsr     <vgh_copy_y
        move    #<0,x0
        move    x0,y:(r6+VY_GATE_FLAGS) ; Permanently Release (gate=0, atk=0)!

        ; 7. Clickless Zero-Reset of Voice v (prevents block-0 double-amplitude sum!)
        move    x0,y:(r4+VY_ENV1_LVL)
        move    x0,y:(r4+VY_ENV2_LVL)
        move    x0,x:(r5+VS_AMP_CUR)
        move    x0,x:(r5+VS_AMP_R_CUR)
        move    x0,x:(r5+VS_FILT_S1)
        move    x0,x:(r5+VS_FILT_S2)
        move    x0,x:(r5+VS_FILT_S3)
        move    x0,x:(r5+VS_FILT_S4)
        move    x0,x:(r5+VS_FILT_DEN)
vgh_ret:
        move    y:<Y_TMP9,a             ; Restore VX_FLAGS in a1!
        rts

; -----------------------------------------------------------------------------
; Ghost-First (~78%) & Two-Tier H8S Dynamic CPU Protection Hook (`vc_cpu_guard`)
;   Ghost Shed (>= ~78%, $5800): Fast-fade quietest active ghost (v=8..11) FIRST.
;   Tier 1 (> ~81%, $5C00):      Only if no ghosts active, fade quietest releasing H8S voice.
;   Tier 2 (> ~89%, $6500):      Emergency release + fade quietest held H8S voice.
; -----------------------------------------------------------------------------
vc_cpu_guard:
        move    #>Y_VOICE_BASE+8*Y_VOICE_STRIDE,r4 ; Ghost 0 Y_VSTATE ($011F)
        move    #<Y_VOICE_STRIDE,n4
        move    x:<X_P_ONE,b            ; Best (quietest) ghost env level
        move    #<0,r2                  ; Ptr to quietest active ghost
        do      #$04,vcg_gh_end
        move    y:(r4+VY_ENV1_LVL),a
        tst     a
        jeq     <vcg_gh_nx
        cmp     b,a
        jgt     <vcg_gh_nx              ; <= wins so even full-scale $7FFFFF ghost is eligible!
        tfr     a,b       r4,r2
vcg_gh_nx:
        move    (r4)+n4
        nop                             ; Keep vcg_gh_nx <= LA-2!
        nop
vcg_gh_end:
        move    r2,a
        tst     a
        jne     <vcg_fade               ; Active ghost found -> shed ghost ONLY!

        ; No active ghosts remain: only touch H8S voices (0..7) above BLK_GUARD_T1 (~81%)!
        move    y:>Y_CPU_LOAD_LAST,a
        cmp     #>BLK_GUARD_T1,a
        jle     <vcg_done

        move    #<Y_VOICE_BASE,r4       ; n4=stride, b=$7FFFFF, r2=0 already initialized!
        move    b,x0                    ; Best (quietest) held env level (1w!)
        move    x0,y:<Y_TMP0
        move    #<0,r1                  ; Ptr to quietest held voice
        do      #$08,vcg_scan_end
        move    y:(r4+VY_ENV1_LVL),a
        tst     a
        jeq     <vcg_next               ; Skip already-silent voices
        move    y:(r4+VY_GATE_FLAGS),x0
        btst    #$03,x0
        jcs     <vcg_chk_held
        ; Releasing voice (gate == 0)
        cmp     b,a
        jge     <vcg_next
        tfr     a,b       r4,r2
        jmp     <vcg_next
vcg_chk_held:
        ; Held voice (gate == 1) — candidate for Tier 2 emergency ceiling
        move    y:<Y_TMP0,x0
        cmp     x0,a
        jgt     <vcg_next               ; <= so even full-scale $7FFFFF voice is eligible!
        move    a,y:<Y_TMP0
        move    r4,r1
vcg_next:
        move    (r4)+n4
        nop
        nop                             ; Keep vcg_next at <= LA-2!
vcg_scan_end:
        ; Tier 1: fade quietest releasing voice if one exists
        move    r2,a
        tst     a
        jne     <vcg_fade
        ; Tier 2: only if load > BLK_GUARD_T2 (~91%) and a held voice exists
        move    y:>Y_CPU_LOAD_LAST,a
        cmp     #>BLK_GUARD_T2,a
        jle     <vcg_done
        move    r1,a
        tst     a
        jeq     <vcg_done
        move    r1,r2                   ; AGU hidden by next 3 insns on r1!
        move    y:(r1+VY_GATE_FLAGS),a
        bclr    #$03,a1
        move    a1,y:(r1+VY_GATE_FLAGS) ; Release held voice cleanly!
vcg_fade:
        ; Fast ~3.3 ms smooth exponential fade (-50%/block -> 10 blocks to -54 dBFS)
        move    y:(r2+VY_ENV1_LVL),a
        move    a,b
        asr     b
        sub     b,a
        cmp     #>$004000,a
        jge     <vcg_store
        clr     a
vcg_store:
        move    a,y:(r2+VY_ENV1_LVL)
vcg_done:
        rts

; -----------------------------------------------------------------------------
; Stage 3 ZDF Filter Control (Block Rate fs/16, Full Stock Menu Parity)
; Reads VX_FILT_DRIVE (+$31), QNORM (+$32), RES (+$33), CUTOFF (+$34),
;       6 mod slots (+$35..+$3A), TYPE (+$3B), SLOPE (+$3C).
; Hoists G=g/(1+g) & 1/(1+k*G^4) [24 dB] or a1,a2 [12 dB] via Y_INV_LUT!
; -----------------------------------------------------------------------------
vc_calc_filter:
        ; 1. Sequential r1 walk over VX_FILT_DRIVE..VX_FILT_SLOPE (+$31..+$3C)
        ;    Uses 1-word post-inc moves x:(r1)+ instead of 2-word displacements!
        move    r0,a
        add     #<VX_FILT_DRIVE,a
        move    a1,r1
        move    y:<Y_MM_DRV,x0          ; Hides 1 AGU nop! (v1.6.0b Dest 3: Filter Overdrive)
        nop
        move    x:(r1)+,a               ; +$31: VX_FILT_DRIVE
        add     x0,a
        clr     a ifmi
        move    a,x:(r5+VS_FILT_DRIVE)
        move    a,y:<Y_TMP1             ; drive (0..1)

        move    x:(r1)+,a               ; +$32: VX_FILT_QNORM
        tst     a
        jne     <vcf_qn_ok
        move    x:<X_P_ONE,a
vcf_qn_ok:
        move    a,x:(r5+VS_FILT_GAIN)

        move    x:(r1)+,a               ; +$33: VX_FILT_RES (inverted damping; $59CB00 at hw Res=0)
        move    y:<Y_L3_RES,x0          ; Stage 6 Dest 1 (Flt Res) / Entropy (-a>>3)
        sub     x0,a      y:<Y_MM_RES,x0 ; - L3_RES | Dest 2: Filter Resonance
        sub     x0,a
        clr     a ifmi
        move    a,x0
        move    x0,y:<Y_TMP6            ; Save modulated inverted damping for Wide-Open Bypass check!
        move    #>$59cb00,a             ; Exact hw Res=0 baseline -> k=0.000 (0.00 dB match to BYP!)
        sub     x0,a
        clr     a ifmi
        move    a,x0
        move    #>$5b3a00,y0            ; 1.4254/2 Q23 -> restores exact [0..1.0] full Q range!
        mpy     x0,y0,a
        asl     a
        move    a,y:<Y_TMP2             ; res_lin in [0, 1.0)

        ; Smooth ONLY VX_FILT_CUTOFF (+$34) with 1-pole ~10.7 ms smoother (1/32 per block)
        ; in Y_FILT_BASE_SM[v] so manual cutoff knob sweeps have zero 7-bit stair-stepping,
        ; while Note-On snaps Y_FILT_BASE_SM[v] & VS_FILT_CUR immediately (instant keytrack!)
        ; and Env2 / LFO2 / MW / AT / Breath / PortaKeytrk bypass the 1-pole lag completely!
        move    y:<Y_TMP4,n2            ; v (0..7)
        move    x:<X_P_FBSM,r2
        move    x:(r1)+,a               ; +$34: raw VX_FILT_CUTOFF
        move    a,y:<Y_TMP0             ; Save raw target
        move    y:(r2+n2),x0            ; Current smoothed base cutoff
        sub     x0,a                    ; err = raw - sm
        move    a,b
        abs     b
        cmp     #>$000400,b
        jgt     <vcf_bsm_slew
        move    y:<Y_TMP0,a             ; Settled -> snap exact
        jmp     <vcf_bsm_st
vcf_bsm_slew:
        asr     #$04,a,a                ; 1/16 per 0.667 ms block (~10.7 ms tau!)
        add     x0,a
vcf_bsm_st:
        move    a,y:(r2+n2)             ; Store smoothed base cutoff
        add     #>$1c0000,a             ; +3.5 octave stock cutoff alignment
        move    x:(r1)+,b               ; +$35: VX_FILT_ENV2 (w/ Filter Velocity)
        move    y:<Y_L3_FENV,x0         ; Stage 6 Dest 2 (Flt Env depth)
        add     x0,b
        move    b,x0
        move    y:(r4+VY_ENV2_LVL),y0
        mac     x0,y0,a   x:(r1)+,x0    ; + Env2 | +$36: VX_FILT_LFO2
        move    y:(r4+VY_LFO2_OUT),y0
        mac     x0,y0,a   #<Y_MM_SRCS,r2 ; + LFO2 | contiguous MW/AT/Breath (3 cyc before r2!)
        do      #$03,vcf_sm_mac_end
        move    x:(r1)+,x0              ; +$37..+$39: VX_FILT_MW/AT/BR
        move    y:(r2)+,y0
        mac     x0,y0,a
vcf_sm_mac_end:
        move    x:(r1)+,x0              ; +$3A: VX_FILT_KEYTRK
        move    y:(r4+VY_PORTA_DELTA),y0
        mac     x0,y0,a   y:<Y_L3_CUT,x0 ; + Keytrk | Stage 6 Dest 0 (Flt Cut)
        add     x0,a      y:<Y_MM_CUT,x0 ; + L3_CUT | Dest 1: Filter Cutoff
        add     x0,a
        ; Save (eff_cutoff >> 1) before clamp for exact Wide-Open LP Bypass check (fc == 127)
        tfr     a,b
        asr     b
        move    b,y:<Y_TMP7
        ; Branchless strict 56-bit clamp [$2C0000, $7FC000] (~19 Hz .. ~19.7 kHz @ 48 kHz)
        move    x:<X_P_7FC000,x0
        cmp     x0,a
        tfr     x0,a    ifgt
        move    #<$2c,x0
        cmp     x0,a
        tfr     x0,a    iflt

        ; 2. Log cutoff -> f = 2*fc/fs via shared Y_EXP_LUT helper
        jsr     <vc_exp_lut
        move    #<$70,x0                ; Hard cap ~19.7 kHz (safely below Nyquist!)
        cmp     x0,a
        tfr     x0,a    ifgt
        move    #>$001000,x0
        cmp     x0,a
        tfr     x0,a    iflt
        ; Pre-warp g_q21 = tan((pi/2)*f)/4 ≈ (0.3927*f) / (1 - 0.81*f^2)
        move    a,x0
        mpy     x0,x0,b
        move    b,x1
        move    #>$67ae14,y1            ; 0.81
        move    x:<X_P_ONE,a
        mac     -x1,y1,a  #>$3243f7,y0  ; 1 - 0.81*f^2 | pi/8 = 0.3927
        mpy     x0,y0,b
        jsr     <vc_div_q23
        move    #<$72,x0                ; Cap g <= 3.5625 (G <= 0.781 -> ~19.7 kHz @ 48k)
        cmp     x0,a
        tfr     x0,a    ifgt
        move    a,y:<Y_TMP0             ; g_q21 = g / 4

        ; 3. Build VS_FILT_MODE from +$3B (Type 0..4) & +$3C (Slope) + Bypass + X_FILT_CHAR (Model/OD)
        move    x:(r1)+,b               ; +$3B: VX_FILT_TYPE (0=LP,1=BP,2=HP,3=12dB Notch,4=4-Stage Phaser)
        and     #$07,b
        cmp     #$04,b                  ; Type 4 = Per-Voice 4-Stage Phaser (b9=1, b2=0!)
        jne     <vcf_chk_byp
        clr     b                       ; Clear bit 2 (12 dB SVF flag) before setting bit 9!
        bset    #$09,b1
        jmp     <vcf_chk_char
vcf_chk_byp:
        ; Wide-Open LP Bypass: Type==LP && drive==0 && res==0 (raw>=$597000) && eff_fc==127
        move    y:<Y_TMP1,a             ; drive == 0?
        move    b1,x0                   ; Type == 0 (LP)?
        or      x0,a
        jne     <vcf_no_byp
        move    y:<Y_TMP6,a             ; Raw VX_FILT_RES ($59CB00 hw Res=0, $7FFFFF sim)
        cmp     #>$597000,a
        jlt     <vcf_no_byp
        move    y:<Y_TMP7,a             ; eff_cutoff >> 1 ($40DCE0 @ fc=127, $40878B @ 126)
        cmp     #>$40a000,a
        jlt     <vcf_no_byp
        bset    #$04,b1                 ; Bit 4 = Wide-Open Bypass (full 24 kHz, 0 filter CPU!)
vcf_no_byp:
        move    x:(r1)+,a               ; +$3C: VX_FILT_SLOPE ($03=12dB SVF)
        cmp     #$03,a
        jeq     <vcf_set_12
        cmp     #$03,b                  ; Type 3 (Notch) always routes to 12 dB Cytomic TPT SVF!
        jne     <vcf_chk_char
vcf_set_12:
        bset    #$02,b1
vcf_chk_char:
        ; Map X_FILT_CHAR ($0509: b0=DigModel, b1..2=ODType) directly into b5..b7!
        move    x:>X_FILT_CHAR,a
        and     #$07,a
        lsl     #$05,a
        move    a1,x0
        or      x0,b      y:<Y_TMP1,a   ; b5=DigModel, b6..7=ODType | load drive
        tst     a
        jne     <vcf_has_od
        bclr    #$06,b1                 ; Drive==0: clear b6..7 ODType (preserve b0..5 & b9 Phaser!)
        bclr    #$07,b1
        jset    #$05,b1,vcf_mode_rd     ; Digital Model -> pure linear ZDF (b3=0)
        move    y:<Y_TMP2,a             ; Analog Model: NL feedback when Res >= 0.90 ($733333)
        cmp     #>$733333,a
        jge     <vcf_set_nl
        jmp     <vcf_mode_rd
vcf_has_od:
        ; Overdrive > 0: Analog+Tube -> legacy fast path (b3=1,b8=0); Digital+Tube -> fz_sat (b6..7=11,b8=1)
        clr     a
        move    b1,a1
        lsr     #$06,a                  ; Exact ODType in a1 (sets Z iff a1==0; a2=a0=0!)
        jne     <vcf_od_en              ; Hard (1) or Digital Wrap (2) -> enable b8 (+ b3 if Analog)
        jclr    #$05,b1,vcf_set_nl      ; Analog + Tube -> exact v1.5.2 fast path (b3=1, b8=0)!
        bset    #$06,b1                 ; Digital + Tube -> pre-filter fz_sat (b6..7=11, b8=1)
        bset    #$07,b1
vcf_od_en:
        bset    #$08,b1                 ; b8 = Pre-filter OD shaper active!
        jset    #$05,b1,vcf_mode_rd     ; Digital Model -> linear ZDF feedback (b3=0)
vcf_set_nl:
        bset    #$03,b1                 ; Analog Model -> warm nonlinear feedback saturation
vcf_mode_rd:
        move    b1,x:(r5+VS_FILT_MODE)
        move    b1,y:<Y_TMP3

        ; 4. Target smoothed parameter: G=g/(1+g) [24dB] or g_q21 [12dB]
        move    y:<Y_TMP0,b             ; g_q21
        jset    #$02,y:<Y_TMP3,vcf_sm_go
        move    #<$20,a                 ; 0.25
        add     b,a                     ; 0.25 + g_q21
        jsr     <vc_div_q23             ; a = G = g/(1+g)
        tfr     a,b
vcf_sm_go:
        ; Note-On / cold-start snap (VS_FILT_CUR == 0) & v1.7.1 Fix 2B Wide-Open LP Bypass
        ; tracking (b4 == 1): snap VS_FILT_CUR = tgt, STEP = 0!
        jset    #$04,y:<Y_TMP3,vcf_sm_snap
        move    x:(r5+VS_FILT_CUR),a
        tst     a
        jne     <vcf_sm_run
vcf_sm_snap:
        move    b,x:(r5+VS_FILT_CUR)    ; Instant Note-On / Bypass snap!
        clr     a
        move    a,x:(r5+VS_FILT_STEP)
        tfr     b,a
        jmp     <vcf_coeff_go
vcf_sm_run:
        tfr     b,a
        move    x:(r5+VS_FILT_CUR),x0
        sub     x0,a
        asr     #$05,a,a                ; Exact 32-sample linear ramp (no extra lag!)
        move    a,x:(r5+VS_FILT_STEP)
        move    x:(r5+VS_FILT_CUR),a

vcf_coeff_go:
        jset    #$02,y:<Y_TMP3,vcf_prep_12db
        ; --- 24 dB Ladder Hoisted Coeffs ---
        move    a,x:(r5+VS_FILT_G1)     ; G
        move    a,y:<Y_TMP0             ; Save G for HF resonance taming
        move    a,x0
        mpy     x0,x0,a                 ; G^2
        move    a,x0
        mpy     x0,x0,a                 ; G^4
        move    a,x1
        ; Rescale H8S quadratic resonance: res_sq = res_lin^2 -> k_q21 = res_sq * 1.01
        ; Smooth musical peaking 0..100 (k<=3.65), clean self-osc starting ~108-115!
        move    y:<Y_TMP2,x0            ; res_lin = 1 - (1-r)^2
        mpy     x0,x0,a   y:<Y_TMP0,b   ; res_sq | G (up to 0.781) for HF taming
        ; High-frequency resonance taper above ~12 kHz (G > $440000) so fc=127 + Res=127 +
        ; Overdrive=127 stays 100% free of period-doubling limit cycles up to ~19.7 kHz!
        sub     #>$440000,b
        jle     <vcf_24_k_ok
        move    b,x0                    ; excess = (G - 0.531) in (0, 0.250] -> k <= 3.0 @ 19.7k
        move    a,y0
        mac     -x0,y0,a
vcf_24_k_ok:
        jclr    #$09,y:<Y_TMP3,vcf_24_k_dig
        ; Per-Voice 4-Stage Phaser: feedback fb = clamp(0.85 * res_lin) -> VS_FILT_K!
        move    y:<Y_TMP2,x0            ; res_lin in [0, 1.0)
        move    #>$6ccccd,y0            ; 0.85 max feedback (lush vocal resonance, 100% stable!)
        mpy     x0,y0,a
        jmp     <vcf_24_k_st
vcf_24_k_dig:
        jclr    #$05,y:<Y_TMP3,vcf_24_k_st
        move    #<$7c,x0                ; Digital linear cap: k <= 3.875 (+30 dB, zero unit-circle runaway!)
        cmp     x0,a
        tfr     x0,a    ifgt
vcf_24_k_st:
        move    a,x:(r5+VS_FILT_K)
        ; Hoist flat 0.50 (<<1 -> 1.0x) * Q-Normalize * (1 + 2*drive) -> VS_FILT_COMP
        ; (v1.7.0 Analog resonance bass comp moved into exact ZDF feedback node c = 0.50!)
        move    #<$40,x0                ; 0.50 Q23 (1w!)
        move    x:(r5+VS_FILT_GAIN),y0  ; Q-Normalize
        mpy     x0,y0,a   y:<Y_TMP1,x0  ; 0.5*QN | drive (0..1)
        move    a,y0
        mac     x0,y0,a                 ; *(1 + drive)
        mac     x0,y0,a                 ; *(1 + 2*drive) -> 1x..3x moderate progressive drive!
        move    a,x:(r5+VS_FILT_COMP)
        jset    #$09,y:<Y_TMP3,vcf_24_rts ; Phaser keeps VS_FILT_DEN as ap4_prev feedback state!
        move    x:(r5+VS_FILT_K),y0
        mpy     x1,y0,a   #<$20,b       ; (k/4)*G^4 | 0.25 Q23 (1w!)
        add     b,a                     ; 0.25 + (k/4)*G^4
        jsr     <vc_div_q23             ; 1 / (1 + k * G^4)
        move    a,x:(r5+VS_FILT_DEN)
vcf_24_rts:
        rts

vcf_prep_12db:
        ; --- 12 dB Cytomic TPT SVF Hoisted Coeffs ---
        move    a,y:<Y_TMP0             ; g_q21
        ; Rescale 12 dB SVF damping so self-oscillation starts cleanly around Res 110-115
        move    y:<Y_TMP2,x0            ; res_lin
        mpy     x0,x0,a   x:<X_P_ONE,b  ; res_sq | 1.0
        sub     a,b                     ; 1 - res_sq
        move    b,x0
        move    #>$3d70a4,y0            ; 0.48
        mpy     x0,y0,b
        add     #>$0147ae,b             ; R_q21 = (2R)/4 in [0.010, 0.490]
        ; HF resonance taming above ~10 kHz (g_q21 > $240000): gently raise damping
        move    y:<Y_TMP0,a
        sub     #>$240000,a
        jle     <vcf_12_r_ok
        asr     a
        add     a,b
vcf_12_r_ok:
        move    b,x:(r5+VS_FILT_K)
        ; Hoist moderate Overdrive into VS_FILT_GAIN for 12 dB SVF (1x..2.5x)
        move    x:(r5+VS_FILT_GAIN),a
        move    y:<Y_TMP1,x0            ; drive
        move    a,y0
        mac     x0,y0,a                 ; *(1 + drive)
        move    a,x:(r5+VS_FILT_GAIN)
        move    y:<Y_TMP0,x0            ; g_q21 (up to 0.891)
        add     x0,b                    ; 56-bit (g_q21 + R_q21) up to ~1.5
        asr     b                       ; 0.5 * (g_q21 + R_q21) < 0.75 (zero Q23 clip!)
        move    b,y0
        mpy     x0,y0,a   #<$04,b       ; 0.5*g_q21*(g_q21+R_q21) | 1/32 Q23 (1w!)
        add     b,a                     ; 1/32 + 0.5*g_q21*(g_q21 + R_q21)
        jsr     <vc_div_q23             ; Exact a1 = 1 / (1 + g*(g + 2R)) up to >20 kHz!
        move    a,x:(r5+VS_FILT_G1)
        move    a,x0
        move    y:<Y_TMP0,y0            ; g_q21
        mpy     x0,y0,a
        asl     #$02,a,a                ; a2 = 4 * g_q21 * a1
        move    a,x:(r5+VS_FILT_DEN)
        move    a,x0
        move    y:<Y_TMP0,y0            ; g_q21
        mpy     x0,y0,a
        asl     #$02,a,a                ; a3 = 4 * g_q21 * a2
        move    a,x:(r5+VS_FILT_COMP)
        rts

; -----------------------------------------------------------------------------
; Precompute 7 Asymmetric Detuned Phase Increments into Y_SS_INC_BASE+v*16+(r6-r5)
; Uses true [0.00..1.00] rescaling of ±0.90 OSC_PW + JP-8000 concave detune curve:
;   det(u) = 0.20*u + 0.80*u^8 (0.00% @ min -> 1.13% @ 50% -> 3.24% @ 80% -> 11.0% @ max)
; Inputs:  r5 = X_VSTATE voice base, r6 = Osc 1 or Osc 2 block, Y_TMP4 = voice v
; -----------------------------------------------------------------------------
vc_calc_ss_incs:
        move    r6,b
        move    r5,x0
        sub     x0,b      y:<Y_TMP4,a   ; 0 (Osc 1) or 8 (Osc 2) | voice v
        lsl     #$04,a
        add     #>Y_SS_INC_BASE,a
        add     b,a
        move    a1,r1
        move    x:(r6+OSC_INC),x1
        ; Rescale OSC_PW ([-0.90..+0.90]) -> true u in [0.00..1.00]:
        ;   a = max(0, (OSC_PW >> 1) + 0.45), u = sat(a * 1.125)
        move    x:(r6+OSC_PW),a
        asr     a
        add     #>$39999a,a             ; +0.45 -> exact 0.000 at min PW (-0.90)!
        clr     a ifmi
        tfr     a,b
        asr     #$03,b,b
        add     b,a                     ; u = sat(a + a/8) in [0.00..1.00]
        move    a,y0                    ; y0 = u
        ; JP-8000 concave detune curve: det(u) = 0.20*u + 0.80*u^8
        mpy     y0,y0,a                 ; u^2
        move    a,x0
        mpy     x0,x0,a                 ; u^4
        move    a,x0
        mpy     x0,x0,a                 ; u^8
        move    a,x0
        move    #>$666666,y1            ; 0.80 Q23
        mpy     x0,y1,a   #>$19999a,y1  ; 0.80*u^8 | 0.20 Q23
        mac     y0,y1,a                 ; det = 0.20*u + 0.80*u^8
        move    a,x0
        mpy     x1,x0,a   #>Y_SS_RATIOS,r2 ; base_inc*det | load ratios ptr (3 cyc before r2!)
        move    a,y0
        do      #$07,vc_ss_inc_end
        move    y:(r2)+,x0
        move    x1,a
        mac     x0,y0,a
        clr     a ifmi
        move    a,y:(r1)+
vc_ss_inc_end:
        rts

; -----------------------------------------------------------------------------
; Shared Oscillator Control Helper (Osc 1, 2, or 3)
; -----------------------------------------------------------------------------
vc_calc_osc:
        ; Sequential r1 walk over VX_Ox_WAVE..VX_Ox_P_LIN (+$00..+$0A, 1w x:(r1)+!)
        ; Decode waveform index 0..16 from ($0400 + idx * 9) branchlessly
        move    x:(r1)+,a               ; +$00: VX_Ox_WAVE
        sub     #>$000400,a
        clr     a ifmi
        move    a1,x0
        move    #>$0e38e4,y0            ; ceil(2^23 / 9)
        mpy     x0,y0,a
        clr     b
        move    a1,b1
        cmp     #$10,b
        jle     <vco_idx_ok
        move    #<$10,b1
vco_idx_ok:
        move    b1,y:<Y_TMP8            ; Raw wave_idx (0..16)
        add     #>p_wave_jt,b
        move    b1,r2                   ; AGU hidden by next 2 independent PW/Env2 loads!
        move    x:(r1)+,a               ; +$01: VX_Ox_PW
        move    y:(r4+VY_ENV2_LVL),y0
        movem   p:(r2),x0
        move    x0,x:(r6+OSC_WAVE)      ; Direct P-RAM block handler ptr!

        ; Compute modulated PW = sat(2 * (PW + PW_Env2*Env2 [+ P_Env2*Env2 for Noise 5..7] + PW_LFO2*LFO2)) * 0.90
        move    x:(r1)+,x0              ; +$02: VX_Ox_PW_ENV2
        mac     x0,y0,a   y:<Y_TMP8,b   ; + PW_Env2*Env2 | wave_idx (0..16)
        cmp     #$05,b
        jlt     <vco_pw_lfo
        cmp     #$07,b
        jgt     <vco_pw_lfo
        move    x:(r1+$02),x0           ; +$05 (r1+$02): VX_Ox_P_ENV2 (front-panel Osc Mod Env Depth -> Noise cutoff!)
        mac     x0,y0,a                 ; y0 already holds VY_ENV2_LVL!
vco_pw_lfo:
        move    x:(r1)+,x0              ; +$03: VX_Ox_PW_LFO2
        move    y:(r4+VY_LFO2_OUT),y0
        mac     x0,y0,a   y:<Y_MM_PW,x0 ; + PW_LFO2*LFO2 | Dest 4: Osc Character
        add     x0,a
        asl     a
        move    a,x0
        move    #>$733333,y0            ; 0.90 Q23 -> 5%..95% PWM
        mpy     x0,y0,a
        move    a,x:(r6+OSC_PW)

        ; Compute modulated concert pitch ($080000 = 1 octave)
        move    x:(r1)+,a               ; +$04: VX_Ox_PITCH
        move    y:(r4+VY_PORTA_DELTA),y0
        add     y0,a      x:(r1)+,x0    ; + Porta | +$05: VX_Ox_P_ENV2
        move    y:(r4+VY_ENV2_LVL),y0
        mac     x0,y0,a   x:(r1)+,x0    ; + Env2 | +$06: VX_Ox_P_LFO1
        move    y:(r4+VY_LFO1_OUT),y0
        mac     x0,y0,a   #<Y_MM_SRCS,r2 ; + LFO1 | contiguous MW/AT/Breath (3 cyc before r2!)
        do      #$03,vco_sm_mac_end
        move    x:(r1)+,x0              ; +$07..+$09: VX_Ox_P_MW/AT/BR
        move    y:(r2)+,y0
        mac     x0,y0,a
vco_sm_mac_end:
        move    y:<Y_MM_PITCH,b         ; v1.6.0b Dest 5: All-Osc Pitch (±2 oct Env/Vel/MW, ±1 oct LFO)
        asr     #$03,b,b
        add     b,a       y:<Y_L3_DETUNE,x0 ; + MM_PITCH | Stage 6 Dest 4 (Entropy)
        ; Stage 6 Dest 4 (Entropy): Osc 1 (+det), Osc 2 (-det), Osc 3 (0)
        move    r6,b
        move    r5,y0
        sub     y0,b
        add     x0,a ifeq
        cmp     #$08,b
        sub     x0,a ifeq
        tst     a
        clr     a ifmi

        ; Convert 16-octave pitch -> exact 24-bit phase increment (< 0.1 cent)
        jsr     <vc_exp_lut
        move    #>$002c64,x0
        mpy     x0,y1,b   a,y1          ; interp frac | save base 2^x
        move    b,x0
        mac     x0,y1,a   x:(r1)+,y0    ; + interp | +$0A: VX_Ox_P_LIN
        mac     x1,y0,a
        clr     a ifmi
        move    a,x:(r6+$01)

        ; Precompute exact 1/inc (shared vc_inv_lut) & tightened Mipmap band ptr
        move    x:(r6+$01),a
        tst     a
        jne     <vc_inc_nz
        move    #<$01,a1
vc_inc_nz:
        move    a,y:<Y_TMP9             ; Save raw inc for tightened mipmap selector
        jsr     <vc_inv_lut             ; x1 = clb(inc), x0 = 0.25 / norm(inc)
        move    x1,x:(r6+OSC_CLB)
        move    x0,x:(r6+OSC_INV)

        ; Tighten octave-switch thresholds: band = clamp(clb(1.5 * inc) + 6, 0, 7)
        move    y:<Y_TMP9,a
        move    a,b
        asr     b
        add     b,a                     ; a = 1.5 * inc
        clb     a,b
        add     #$06,b
        clr     b ifmi
        cmp     #$07,b
        jle     <vc_mip_ok
        move    #<$07,b1
vc_mip_ok:
        lsl     #$08,b
        move    x:<X_P_MIPCLN,x0
        add     x0,b
        move    b1,x:(r6+OSC_MIP)
        rts
