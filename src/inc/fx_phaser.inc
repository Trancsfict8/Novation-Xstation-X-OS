; =============================================================================
; v2.0.0: Global Stereo 4-Stage All-Pass FX Phaser (src/inc/fx_phaser.inc)
; =============================================================================
; Signal Chain: +12 dB Boost -> 4-Mode Distortion -> Stereo Phaser -> 3-Band EQ
;
; Wired to bypassed Part 1 Synth Chorus/Phaser X-RAM (X:$04F5..$04F9, contiguous):
;   - X_PH_RATE   (X:$04F5): LFO Rate (FX+0x16 / patch[0x70] via lfo_calc_rate >> 2)
;   - X_PH_MIX    (X:$04F6): Phaser Level / Mix (FX+0x14 / patch[0x6E], 0 = True Bypass)
;   - X_PH_SPREAD (X:$04F7): Stereo LFO Phase Offset (FX+0x17 / patch[0x73], 0..180 deg)
;   - X_PH_FB     (X:$04F8): Bipolar Feedback (FX+0x19 / patch[0x72], -1.40..+1.38; ±46..±63 self-osc!)
;   - X_PH_CENTER (X:$04F9): Sweep Center Shift (FX+0x18 / patch[0x74], ±2.0 oct)
;
; Architecture:
;   - Shared mono DO #$20 x DO #$04 1st-order TPT all-pass cascade operating
;     directly on 0-wait Y_FX_PH_L/R[6] ([fb_lp, dc_est, s1..s4], zero state copy!).
;   - Feedback path band-limiting: 1-pole ~30 Hz DC blocker (0 DC loop gain -> zero +fb DC lock)
;     + 1-pole Nyquist damper 0.5*(ap4 + fb_lp) (0.33x @ 24 kHz -> zero -fb Nyquist oscillation)
;     + fz_fb_sat (Q23 saturation + monotonic cubic soft-clip strictly bounded in [-0.75, +0.75]).
;   - Dry/Wet identity: y = x_in + (0.5 * mix) * (ap4 - x_in)
;     (unity dry @ 0, monotonic notch depth, exact 50/50 infinite-null @ 127).
;   - Exponential triangle LFO via IVT2 vc_exp_lut (4.75 oct sweep, clamped <= $740000).
;   - True Bypass (X_PH_MIX == 0): clears 12-word L/R state once on active -> bypass,
;     then exits in 12 cycles (0.02% CPU).
; =============================================================================

fx_phaser_block:
        ; 0. True Bypass when X_PH_MIX == 0 (clear 12w L/R state once on active -> bypass!)
        move    x:>X_PH_MIX,a
        tst     a
        jne     <fxp_active
        move    y:<Y_FX_PH_WAS,b
        tst     b
        jeq     <fxp_rts
        move    a,y:<Y_FX_PH_WAS
        move    #>Y_FX_PH_L,r4
        rep     #$0c
        move    a,y:(r4)+
fxp_rts:
        rts

fxp_active:
        move    a,y:<Y_FX_PH_WAS        ; Mark active (for one-shot clear on bypass)
        asr     a                       ; half_mix = 0.5 * mix in [0, 0.5) (exact 50/50 @ 127!)
        move    a,y:<Y_TMP1

        ; 1. Bipolar Feedback: X_PH_FB in [-1.0, +0.984] * 0.70 (doubled -> ±1.40 in loop) -> Y_TMP0
        ;    0 -> 0.00, Init +10 -> +0.22, ±45 -> ±0.98 (musical), ±46..±63 -> ±1.01..±1.40 (self-osc!)
        move    x:>X_PH_FB,x0
        move    #>$59999a,y0            ; ±0.70 half-gain (applied twice via mac; mac -> ±1.40!)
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
        move    y:>Y_FX_PH_LFO,b        ; Low 24 bits (b1) wrap identically mod 2^24!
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
; In:  r4 = Y_MIX_BUF_L/R, r5 = Y_FX_PH_L/R [fb_lp, dc_est, s1..s4], y1 = G, Y_TMP0 = 0.70*fb, Y_TMP1 = half_mix
; Out: r4 += 32 (Y_MIX_BUF_R), r5 += 6 (Y_FX_PH_R)
fx_phaser_ch:
        move    #<$06,n5

        do      #$20,fxp_smp_end
        ; 1-pole DC blocker on fb_lp (~30 Hz HPF -> exact 0 DC loop gain, prevents +fb DC rail-lock!)
        move    y:(r5)+,a               ; fb_lp (Nyquist-damped feedback), r5 -> dc_est
        move    y:(r5),b                ; dc_est
        sub     b,a                     ; fb_sig = fb_lp - dc_est (0 at DC!)
        move    a,x0
        asr     #$08,a,a                ; (fb_lp - dc_est) / 256
        add     b,a       y:(r4),b      ; dc_new | load dry x_in
        tfr     b,a       a,y:(r5)+     ; a = x_in | store dc_new, r5 -> s1
        move    y:<Y_TMP0,y0            ; 0.70 * X_PH_FB
        mac     x0,y0,a   b,y:<Y_TMP3   ; x_in + 0.70*fb*fb_sig | save x_in
        mac     x0,y0,a                 ; x_in + 1.40*fb*fb_sig (self-oscillates cleanly @ ±46..±63!)
        jsr     <fz_fb_sat              ; Saturate 56b->24b + cubic soft-clip strictly in [-0.75, +0.75]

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
        move    (r5)-n5                 ; Rewind r5 -> fb_lp
        move    y:(r5),b                ; fb_lp_prev
        add     a,b       y:<Y_TMP3,x0  ; ap4 + fb_lp_prev | x0 = x_in
        asr     b                       ; fb_lp_new = 0.5*(ap4 + fb_lp_prev) (kills 24 kHz Nyquist!)
        sub     x0,a      b,y:(r5)      ; ap4 - x_in | store fb_lp_new
        move    a,x0
        move    y:<Y_TMP3,b             ; x_in
        move    y:<Y_TMP1,y0            ; half_mix in [0, 0.5)
        mac     x0,y0,b                 ; y = x_in + half_mix * (ap4 - x_in)
        move    b,y:(r4)+               ; Store in-place
fxp_smp_end:
        move    (r5)+n5                 ; Advance r5 -> Y_FX_PH_R!
        rts
