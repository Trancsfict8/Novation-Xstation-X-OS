; =============================================================================
; v2.0.0: Global Stereo 4-Stage All-Pass FX Phaser (src/inc/fx_phaser.inc)
; =============================================================================
; Signal Chain: +12 dB Boost -> 4-Mode Distortion -> Stereo Phaser -> 3-Band EQ
;
; Wired to bypassed Part 1 Synth Chorus/Phaser X-RAM (X:$04F5..$04F9, contiguous):
;   - X_PH_RATE   (X:$04F5): LFO Rate (FX+0x16 / patch[0x70] via lfo_calc_rate >> 2)
;   - X_PH_MIX    (X:$04F6): Phaser Level / Mix (FX+0x14 / patch[0x6E], 0 = True Bypass)
;   - X_PH_SPREAD (X:$04F7): Stereo LFO Phase Offset (FX+0x17 / patch[0x73], 0..180 deg)
;   - X_PH_FB     (X:$04F8): Bipolar Feedback (FX+0x19 / patch[0x72], -0.85..+0.85)
;   - X_PH_CENTER (X:$04F9): Sweep Center Shift (FX+0x18 / patch[0x74], ±2.0 oct)
;
; Architecture:
;   - Shared mono DO #$20 x DO #$04 1st-order TPT all-pass cascade operating
;     directly on 0-wait Y_FX_PH_L/R[5] ([s1..s4, ap4_prev], zero state copy!).
;   - Dry/Wet identity: y = x_in + (0.5 * mix) * (ap4 - x_in)
;     (unity dry @ 0, monotonic notch depth, exact 50/50 infinite-null @ 127).
;   - Exponential triangle LFO via IVT2 vc_exp_lut (4.75 oct sweep, clamped <= $740000).
;   - True Bypass (X_PH_MIX == 0): clears 10-word L/R state once on active -> bypass,
;     then exits in 12 cycles (0.02% CPU).
; =============================================================================

fx_phaser_block:
        ; 0. True Bypass when X_PH_MIX == 0 (clear 10w L/R state once on active -> bypass!)
        move    x:>X_PH_MIX,a
        tst     a
        jne     <fxp_active
        move    y:<Y_FX_PH_WAS,b
        tst     b
        jeq     <fxp_rts
        move    a,y:<Y_FX_PH_WAS
        move    #>Y_FX_PH_L,r4
        rep     #$0a
        move    a,y:(r4)+
fxp_rts:
        rts

fxp_active:
        move    a,y:<Y_FX_PH_WAS        ; Mark active (for one-shot clear on bypass)
        asr     a                       ; half_mix = 0.5 * mix in [0, 0.5) (exact 50/50 @ 127!)
        move    a,y:<Y_TMP1

        ; 1. Bipolar Feedback: X_PH_FB in [-1.0, +1.0) * 0.85 -> Y_TMP0
        move    x:>X_PH_FB,x0
        move    #>$6ccccd,y0            ; ±0.85 max feedback (100% stable w/ fz_fb_sat!)
        mpy     x0,y0,a
        move    a,y:<Y_TMP0

        ; 2. Sweep Base = $480000 + (X_PH_CENTER >> 3) (~±2.0 oct around 120 Hz..4.0 kHz) -> Y_TMP5
        move    x:>X_PH_CENTER,a
        asr     #$03,a,a                ; ±$100000 (±2.0 oct; 0 at Init=64!)
        add     #>$480000,a             ; [$380000 .. $57C000]
        move    a,y:<Y_TMP5

        ; 3. Advance Stereo Triangle LFO phase (rate = X_PH_RATE >> 2 -> ~0.02..~15 Hz @ fs/32)
        clr     a
        move    x:>X_PH_RATE,a1
        lsr     #$02,a
        clr     b
        move    y:>Y_FX_PH_LFO,b1
        add     b,a
        move    a1,y:>Y_FX_PH_LFO
        move    a1,y:<Y_TMP4            ; Save Left LFO phase

        ; 4. Left channel on Y_MIX_BUF_L (r5 -> Y_FX_PH_L)
        jsr     <fxp_ph_to_g            ; a1 = phase -> y1 = G_L
        move    x:<X_P_MIXL,r4
        move    #>Y_FX_PH_L,r5
        jsr     <fx_phaser_ch

        ; 5. Right channel: ph_R = ph_L + (X_PH_SPREAD >> 1) (0..180 deg; 90 deg @ Init=64!)
        ;    r4 already == Y_MIX_BUF_R, r5 already == Y_FX_PH_R!
        move    y:<Y_TMP4,a
        move    x:>X_PH_SPREAD,b
        asr     b
        add     b,a
        jsr     <fxp_ph_to_g            ; -> y1 = G_R
        jmp     <fx_phaser_ch           ; Tail-call Right channel!

; Convert 24-bit LFO phase a1 -> exponential all-pass G in y1 (clamped safely <= $740000)
fxp_ph_to_g:
        move    a1,a                    ; Sign-extend [-1, +1)
        abs     a                       ; Symmetric triangle u in [0, 1.0)
        move    a,x0
        move    #<$26,y0                ; 4.75 octaves ($260000, 1w!)
        mpy     x0,y0,a   y:<Y_TMP5,x1  ; 4.75*u | load sweep base
        add     x1,a                    ; base + 4.75*u
        move    #<$74,x0                ; Cap <= $740000 (fc <= 7.65 kHz, notches <= 18.5 kHz!)
        cmp     x0,a
        tfr     x0,a    ifgt
        jsr     <vc_exp_lut
        move    a,y1
        rts

; Shared mono 32-sample 4-Stage TPT All-Pass Phaser kernel (direct on Y:(r5), zero state copy!)
; In:  r4 = Y_MIX_BUF_L/R, r5 = Y_FX_PH_L/R [s1..s4, ap4_prev], y1 = G, Y_TMP0 = fb, Y_TMP1 = half_mix
; Out: r4 += 32 (Y_MIX_BUF_R), r5 += 5 (Y_FX_PH_R)
fx_phaser_ch:
        move    #<$04,n5
        move    y:(r5+$04),x0           ; Load ap4_prev (1w indexed!)
        move    x0,y:<Y_TMP2

        do      #$20,fxp_smp_end
        move    y:(r4),a                ; Dry x_in
        move    a,y:<Y_TMP3
        move    y:<Y_TMP2,x0            ; ap4_prev
        move    y:<Y_TMP0,y0            ; signed fb in [-0.85, +0.85]
        mac     x0,y0,a                 ; u = x_in + fb * ap4_prev
        jsr     <fz_fb_sat              ; Shared cubic stability clamp (preserves y0, y1, r4, r5, n5!)

        do      #$04,fxp_ap_end
        move    a,x1                    ; Save stage input u
        move    y:(r5),b                ; s_j (direct 0-wait Y-RAM)
        sub     b,a                     ; u - s_j
        move    a,x0
        mpy     x0,y1,a                 ; v = (u - s_j) * G
        add     b,a                     ; lp = v + s_j
        asl     a                       ; 2 * lp (56-bit)
        sub     b,a                     ; s_new = 2*lp - s_j
        add     b,a       a,y:(r5)+     ; Restore 2*lp | store s_new
        sub     x1,a                    ; ap = 2*lp - u (unit-magnitude all-pass!)
fxp_ap_end:
        move    (r5)-n5                 ; Rewind r5 -> s1
        move    y:<Y_TMP3,b             ; x_in
        sub     b,a       a,y:<Y_TMP2   ; ap4 - x_in | save ap4_prev
        move    a,x0
        move    y:<Y_TMP1,y0            ; half_mix in [0, 0.5)
        mac     x0,y0,b                 ; y = x_in + half_mix * (ap4 - x_in)
        move    b,y:(r4)+               ; Store in-place
fxp_smp_end:
        move    (r5)+n5                 ; r5 -> ap4_prev
        move    y:<Y_TMP2,x0
        move    x0,y:(r5)+              ; Store ap4_prev & advance r5 -> Y_FX_PH_R!
        rts
