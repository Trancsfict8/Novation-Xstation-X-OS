; =============================================================================
; Stage 4: 4-Mode 2x Oversampled Stereo Distortion + FX Dispatcher (fx_dist.inc)
; =============================================================================
; Signal flow on Y_MIX_BUF_L/R[16]:  Distortion (96 kHz 2x OS) -> 3-Band TPT EQ
;
; Wired to stock Part 1 Synth FX Distortion + repurposed Rev Type (Dst Type):
;   - X_DIST_LVL    (X:$04EB): Distortion Level (0..$7FFFFF; 0 = True Bypass)
;   - X_DIST_MW     (X:$04EC): Distortion Mod Wheel depth (signed Q23)
;   - X_DIST_COMP   (X:$04ED): Distortion Compensation ($400000..$7F0000)
;   - X_DIST_OUTLVL (X:$04F1): Output Level (-12..+12 dB; $1FF600 = 0 dB = 0.25)
;   - X_DIST_TYPE   (X:$050C): Repurposed Part 1 Rev Type (ws[7]) 4-Mode Selector:
;       * Slot 0 ('Tube')   [X:$050C <  $034000] : Asymmetric Tube Soft-Clip
;       * Slot 1 ('H-Clip') [$034000 .. $049FFF] : Tight Symmetric Hard Clip
;       * Slot 2 ('Rectif') [$04A000 .. $061FFF] : Virus-Style Full-Wave Rectifier
;       * Slot 3 ('SRR')    [$062000 .. $081FFF] : Drive-Scaled Sample Rate Reducer
;       * Slots 4..5 ('--') [>= $082000]         : Aliased cleanly to Tube
;
; Features:
;   - 4-tap symmetric halfband FIR upsample (48k -> 96k) & downsample (96k -> 48k)
;   - Stock-matched Compensation (X_DIST_COMP) + -24..+12 dB Output Level (X_DIST_OUTLVL)
;   - 1-pole ~15 Hz DC blocker (R = $7FC000) with guaranteed 6 dB headroom
;   - True Bypass: 0 audio-rate cycles when Distortion == 0 & Output Level == 0 dB
; =============================================================================

fx_process_block:
        jsr     <synth_bus_boost        ; +12 dB (4x) synth bus makeup gain pre-FX
        jsr     <fx_dist_block
        jsr     <fx_eq_block
        rts

fx_dist_block:
        ; 1. Compute target drive: d_tgt = clamp(X_DIST_LVL + X_DIST_MW * MW, 0, 1)
        move    x:>X_DIST_LVL,a
        move    x:>X_DIST_MW,x0
        move    y:>Y_SM_MOD_WHEEL,y0
        mac     x0,y0,a
        tst     a
        clr     a       ifmi
        move    a,x0                    ; x0 = d_tgt

        ; 2. Smooth d_cur toward d_tgt (>> 5, ~11 ms @ 3 kHz block rate for smooth engage)
        move    y:>Y_FX_DIST_CUR,b
        sub     b,a
        asr     #$05,a,a
        add     b,a
        tfr     x0,b
        tst     b                       ; If d_tgt == 0 and d_cur < $000800 -> snap 0
        jne     <fxd_chk_active
        cmp     #>$000800,a
        jge     <fxd_chk_active
        clr     a

fxd_chk_active:
        tst     a
        jne     <fxd_active

        ; --- Distortion Bypassed: clear states once, then apply Output Level if != 0 dB ---
        move    a,y:>Y_FX_DIST_CUR
        move    y:>Y_FX_DIST_WAS,b
        tst     b
        jeq     <fxd_byp_outlvl
        move    a,y:>Y_FX_DIST_WAS
        move    #>Y_FX_DIST_L_UP,r4
        nop
        nop
        do      #$18,fxd_clr_end
        move    a,y:(r4)+
fxd_clr_end:
        move    #>Y_FX_DIST_L_SRR,r4    ; Also clear L/R SRR [ph, hold] state
        move    a,y:(r4)+
        move    a,y:(r4)+
        move    a,y:(r4)+
        move    a,y:(r4)+

fxd_byp_outlvl:
        ; Apply X_DIST_OUTLVL (-12..+12 dB) when != 0 dB ($1FF600) and != 0
        move    x:>X_DIST_OUTLVL,a
        tst     a
        jeq     <fxd_bypass_rts
        cmp     #>$1ff600,a
        jeq     <fxd_bypass_rts
        move    a,y0                    ; y0 = outlvl (0.25 = 0 dB)
        move    #>Y_MIX_BUF_L,r4
        nop
        nop
        do      #$20,fxd_ol_end
        move    y:(r4),x0
        mpy     x0,y0,a
        asl     #$02,a,a                ; * 4 -> exact -12..+12 dB!
        move    a,y:(r4)+
fxd_ol_end:
fxd_bypass_rts:
        rts

fxd_active:
        move    a,y:>Y_FX_DIST_CUR
        move    a,x0                    ; x0 = d_cur (0..$7FFFFF)
        move    #>$000001,y0
        move    y0,y:>Y_FX_DIST_WAS

        ; 2b. Decode 4-Way Distortion Type from X_DIST_TYPE (X:$050C, Part 1 Rev Type) -> Y_TMP1
        ;     Thresholds cleanly bisect 44.1 kHz & 48.0 kHz ws[7] values!
        move    x:>X_DIST_TYPE,a
        clr     b                       ; Default Mode 0 = Tube (slot 0 & slots 4..5 '--')
        cmp     #>$034000,a
        jlt     <fxd_type_ok
        cmp     #>$082000,a
        jge     <fxd_type_ok
        move    #>$000001,b             ; Mode 1 = Hard Clip (slot 1)
        cmp     #>$04a000,a
        jlt     <fxd_type_ok
        move    #>$000002,b             ; Mode 2 = Rectifier (slot 2)
        cmp     #>$062000,a
        jlt     <fxd_type_ok
        move    #>$000003,b             ; Mode 3 = Sample Rate Reducer (slot 3)
fxd_type_ok:
        move    b1,y:<Y_TMP1

        ; 3. Block-rate drive parameters -> zero-page Y_TMP0, Y_TMP2 (srr_inc) & Y_TMP3
        ;    Extreme curve: d_curve = 0.15*d_cur + 0.85*d_cur^2
        ;    G_in_q11 = $000800 + 0.999756 * d_curve  (1.0x .. 1024x on +12 dB bus = +72 dB!)
        mpy     x0,x0,a                 ; d_cur^2
        move    a,x1
        move    #>$6ccccd,y0            ; 0.85
        mpy     x1,y0,a
        move    #>$133333,y0            ; 0.15
        mac     x0,y0,a                 ; d_curve = 0.15*d + 0.85*d^2
        move    a,x1
        move    #>$7ff800,y0            ; 4095/4096
        mpy     x1,y0,a
        add     #>$000800,a             ; + 1/4096 (1.0x floor)
        move    a,y:<Y_TMP0             ; Y_TMP0 = G_in / 1024

        ;    Stock-matched Distortion Compensation (X_DIST_COMP: $400000..$7F0000)
        ;    + SRR phase increment Y_TMP2 = $008000 + 0.5*(1 - d_cur)^2 (48 kHz -> 375 Hz!)
        move    #>$7fffff,a
        sub     x0,a                    ; 1 - d_cur
        move    a,x0
        mpy     x0,x0,a                 ; (1 - d)^2
        tfr     a,b
        asr     b                       ; 0.5 * (1 - d)^2
        add     #>$008000,b             ; 375 Hz floor @ 96 kHz 2x OS
        move    b,y:<Y_TMP2             ; Y_TMP2 = srr_inc
        move    a,x0
        mpy     x0,x0,a                 ; (1 - d)^4
        move    a,x1
        move    #>$7fffff,a
        sub     x1,a                    ; c_curve = 1 - (1 - d)^4
        move    a,x1
        move    x:>X_DIST_COMP,a        ; $400000 (Comp=0) .. $7F0000 (Comp=127)
        asr     a                       ; 0.5 * X_DIST_COMP
        add     #>$380000,a             ; + 0.4375 -> [0.6875 .. 0.9335]
        move    a,y0
        move    #>$7fffff,a
        mac     -x1,y0,a                ; 1.0 - c_curve * eff_comp
        move    #>$080000,b             ; Floor = 0.0625 (squared -> -48 dB!)
        cmp     b,a
        tfr     b,a     iflt
        move    a,x0
        mpy     x0,x0,a                 ; comp_gain = comp_raw^2 (-12..-48 dB!)
        ; Mode 3 (SRR) runs unclipped at unity gain -> bypass attenuation comp_gain!
        move    y:<Y_TMP1,b
        cmp     #$03,b
        jne     <fxd_comp_ok
        move    #>$7fffff,a
fxd_comp_ok:

        ;    Combine comp_gain * X_DIST_OUTLVL (-24..+12 dB) -> Y_TMP3 (Q21!)
        ;    Below 0 dB ($1FF600): square (4*outlvl) -> -24..0 dB wide cut range!
        ;    Above 0 dB ($1FF600): linear 4*outlvl   -> 0..+12 dB boost!
        move    a,x1
        move    x:>X_DIST_OUTLVL,a      ; $080A00 (-12) .. $1FF600 (0dB) .. $7F6600 (+12)
        tst     a
        jne     <fxd_ol_chk
        move    #>$1ff600,a             ; Safety default = 0 dB if uninitialized
fxd_ol_chk:
        cmp     #>$1ff600,a
        jge     <fxd_ol_ok
        asl     #$02,a,a                ; 4 * outlvl in [0.25, 1.0)
        move    a,y0
        mpy     y0,y0,a                 ; (4*outlvl)^2 in [0.0625, 1.0) (-24..0 dB!)
        asr     #$02,a,a                ; back to Q21 (/4)
fxd_ol_ok:
        move    a,y0
        mpy     x1,y0,a
        move    a,y:<Y_TMP3             ; Y_TMP3 = comp_gain * outlvl / 4

        ; 4. Run 2x oversampled distortion on Left & Right channels
        move    #>Y_MIX_BUF_L,r4
        move    #>Y_FX_DIST_L_UP,r5
        move    #>Y_FX_DIST_L_DO,r1
        move    #>Y_FX_DIST_L_ST,r2
        move    #>Y_FX_DIST_L_SRR,r3
        jsr     <fx_dist_ch

        move    #>Y_MIX_BUF_R,r4
        move    #>Y_FX_DIST_R_UP,r5
        move    #>Y_FX_DIST_R_DO,r1
        move    #>Y_FX_DIST_R_ST,r2
        move    #>Y_FX_DIST_R_SRR,r3
        jsr     <fx_dist_ch
        rts

; -----------------------------------------------------------------------------
; Shared 4-Mode 96 kHz Waveshaper / Decimator (called twice/sample @ 96 kHz)
;   In : x0 = 96 kHz sample u, Y_TMP0 = G_in/1024, Y_TMP1 = mode (0..3),
;        Y_TMP2 = srr_inc, r3 = &Y_FX_DIST_*_SRR [srr_ph, srr_hold]
;   Out: a  = shaped sample (preserves r1..r6, Y_TMP0..Y_TMP5!)
; -----------------------------------------------------------------------------
fxd_clip:
        move    y:<Y_TMP1,b             ; 0=Tube, 1=Hard Clip, 2=Rectifier, 3=SRR
        cmp     #$03,b
        jeq     <fxd_mode_srr

        ; Modes 0..2 share 1x..1024x pre-drive (on +12 dB bus = +72 dB total!)
        move    y:<Y_TMP0,y0
        mpy     x0,y0,a
        asl     #$0a,a,a                ; G_in * u
        tst     b
        jne     <fxd_not_tube
        ; Mode 0 — Tube: Asymmetric triode/diode knee -> shared fz_sat (1.5s - 0.5s^3)
        tst     a
        asr     a       ifmi
        jmp     <fz_sat

fxd_not_tube:
        cmp     #$01,b
        jne     <fxd_mode_rect
        ; Mode 1 — Hard Clip: Tight symmetric diode/fuzz rail clamp (±0.75 Q23)
        asl     a                       ; +6 dB harder bite into flat rail
        move    a,x0                    ; Hardware 24-bit hard-clip to [-1.0, +1.0)!
        move    #>$600000,y0            ; 0.75 ceiling (level-matched to Tube!)
        mpy     x0,y0,a
        rts

fxd_mode_rect:
        ; Mode 2 — Rectifier: Virus-style full-wave rectification abs(x) -> fz_sat
        ; Scale drive to 1x..16x (>>6 from 1024x) so heavy drive stays punchy octave-fuzz
        ; and never flattens into pure DC (which the 15 Hz DC blocker would strip!).
        asr     #$06,a,a
        abs     a
        jmp     <fz_sat

fxd_mode_srr:
        ; Mode 3 — Sample Rate Reducer: drive-scaled 96 kHz S&H decimator (48k -> 375 Hz)
        move    y:(r3),a                ; srr_ph in [0, $7FFFFF]
        move    y:<Y_TMP2,x1            ; srr_inc in [$008000..$408000]
        add     x1,a
        bclr    #$17,a1                 ; Test bit 23 (wrap >= 1.0) & wrap mod $800000!
        jcc     <fxd_srr_hold
        move    x0,y:(r3+$01)           ; Latch new sample on phase wrap!
fxd_srr_hold:
        move    a1,y:(r3)               ; Store wrapped srr_ph
        move    y:(r3+$01),a            ; Return held sample
        rts

; -----------------------------------------------------------------------------
; Shared mono 16-sample 2x oversampled distortion + 15 Hz DC blocker
;   In: r4 = Y_MIX_BUF_L/R, r5 = 4-aligned upsample ring (m5=3),
;       r1 = 4-aligned downsample odd ring (m1=3), r2 = [we1,we2,dc_x1,dc_y1]
;   Because 16 % 4 == 0, both modulo ring buffers return to base+0 after DO #$10!
; -----------------------------------------------------------------------------
fx_dist_ch:
        movec   #>$000003,m5            ; Hardware modulo-4 on 4-aligned upsample ring
        movec   #>$000003,m1            ; Hardware modulo-4 on 4-aligned downsample ring
        move    r2,r6                   ; Working state ptr (reset from r2 each sample)

        do      #$10,fxd_loop_end
        ; 1. Ring-buffer update + 4-tap halfband upsample:
        ;    u_odd = 9/16*(x[n-1]+x[n-2]) - 1/16*(x[n]+x[n-3]), u_even = x[n-1]
        move    y:(r4),x0               ; x[n]
        move    x0,y:(r5)+              ; Overwrite oldest; r5 -> x[n-3]
        move    #>$080000,x0            ; +1/16
        move    y:(r5)+,y0              ; x[n-3]
        mpy     -x0,y0,a  y:(r5)+,y1    ; -1/16*x[n-3], y1 = x[n-2]
        move    y:(r5)+,y0              ; y0 = x[n-1] (= u_even!)
        move    y0,y:<Y_TMP4            ; Save u_even
        move    y:(r5)+,x1              ; x1 = x[n] (r5 now at oldest for n+1!)
        mac     -x0,x1,a                ; -1/16*x[n]
        move    #>$480000,x0            ; +9/16
        mac     x0,y1,a                 ; +9/16*x[n-2]
        mac     x0,y0,a                 ; +9/16*x[n-1] -> a = u_odd

        ; 2. 96 kHz Waveshape odd & even samples via shared fxd_clip
        move    a,x0                    ; x0 = u_odd
        jsr     <fxd_clip
        move    a,y:<Y_TMP5             ; Y_TMP5 = w_odd

        move    y:<Y_TMP4,x0            ; x0 = u_even
        jsr     <fxd_clip               ; a = w_even

        ; 3. Shift 2-word even history [we1,we2] & 4-tap odd ring + halfband downsample
        ;    y_raw = 0.5*we2 + 9/32*(wo1+wo2) - 1/32*(w_odd+wo3)
        move    y:(r6),y0               ; we1 (n-2.0)
        move    a,y:(r6)+               ; we1_new = w_even (n-1.0)
        move    y:(r6),x1               ; we2 (n-3.0, exact center tap!)
        move    y0,y:(r6)+              ; we2_new = old we1
        move    y:<Y_TMP5,x0            ; w_odd (n-1.5)
        move    x0,y:(r1)+              ; Overwrite oldest; r1 -> wo3
        move    #>$400000,x0            ; 0.5
        mpy     x0,x1,a   y:(r1)+,y0    ; 0.5*we2, y0 = wo3
        move    #>$040000,x0            ; 1/32
        mac     -x0,y0,a  y:(r1)+,y1    ; -1/32*wo3, y1 = wo2
        move    y:(r1)+,y0              ; y0 = wo1
        move    y:(r1)+,x1              ; x1 = w_odd (r1 now at oldest for n+1!)
        mac     -x0,x1,a                ; -1/32*w_odd
        move    #>$240000,x0            ; 9/32
        mac     x0,y1,a                 ; +9/32*wo2
        mac     x0,y0,a                 ; +9/32*wo1 -> a = y_raw

        ; 4. Comp * OutLvl/4 (DC blocker headroom!) -> 15 Hz DC Blocker -> *4 Output
        move    a,x0
        move    y:<Y_TMP3,y0            ; g_out / 4
        mpy     x0,y0,a
        move    a,x0                    ; Exact 24-bit y_scaled
        move    y:(r6),x1               ; dc_x1
        move    x0,y:(r6)+              ; dc_x1_new = y_scaled
        tfr     x0,a                    ; a = exact 24-bit y_scaled
        sub     x1,a                    ; y_scaled - dc_x1
        move    y:(r6),y1               ; dc_y1
        move    #>$7fc000,y0            ; R = 0.998047 (~14.9 Hz @ 48 kHz)
        mac     y1,y0,a                 ; y_dc = y_scaled - dc_x1 + R * dc_y1
        move    a,y:(r6)                ; dc_y1_new = y_dc
        asl     #$02,a,a                ; * 4 restores exact -12..+12 dB Output Level!
        move    a,y:(r4)+               ; Store in-place into Y_MIX_BUF_L/R
        move    r2,r6                   ; Reset [we1,we2,dc_x1,dc_y1] ptr for next sample
fxd_loop_end:
        movec   #>$00ffff,m5            ; Restore linear addressing
        movec   #>$00ffff,m1
        rts
