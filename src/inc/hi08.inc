; =============================================================================
; H8S/2320 Boot Handshake & Polled HI08 Bridge (src/inc/hi08.inc)
; Verified bit-for-bit against stock DSP56367 P:$081F..P:$083A.
; =============================================================================

boot_handshake:
wait_lut_upload:
        jsr     <hi08_poll              ; Drain HI08 at full main-loop speed during LUT upload!
        move    y:>Y_H8S_LUT_DONE,a
        tst     a
        jeq     <wait_lut_upload
        nop

wt_ack_ready:
        move    #<0x80,x0               ; $800000 -> signals H8S 0x11C0E ready
        move    x0,y:<Y_WT_HANDSHAKE
wt_wait_cmd:
        jsr     <hi08_poll              ; Continuously service HI08 while awaiting H8S ack!
        move    y:<Y_WT_HANDSHAKE,a
        move    #<0x80,x0               ; Reload $800000 (hi08_poll clobbers x0!)
        cmp     x0,a
        jeq     <wt_wait_cmd
        cmp     #>$ffffff,a
        jne     <wt_ack_ready

        ; H8S has uploaded Y:$0600 (2^x) & Y:$0800 (1/x) LUTs and is polling Y:$002B.
        ; Procedurally generate internal mipmaps (Clean Saw, Virus Fat Saw),
        ; external SRAM morphing wavetables, and Supersaw tables before enabling synth.
        jsr     <boot_init_osc_tables

        move    #>$000001,x0            ; Signals H8S 0x11C00 boot complete!
        move    x0,y:<Y_BOOT_READY
        jmp     <main_block_loop        ; Enter 16-sample ping-pong main audio/HI08 loop!

; --- Polled HI08 Read/Write Bridge (called once per stereo audio sample) ---
hi08_poll:
        jclr    #$00,x:<<M_HSR,hi08_done
        movep   x:<<M_HRX,x0
        jclr    #$03,x:<<M_HSR,hi08_data
        move    x0,a
        and     #>$007fff,a
        jset    #$17,x0,hi08_read
        move    x0,x:<X_HI08_CMD
        move    a1,x:<X_HI08_PTR
        jmp     <hi08_done
hi08_read:
        move    a1,r4
        nop
        nop
        nop
        move    y:(r4),x0
        movep   x0,x:<<M_HTX
        jmp     <hi08_done
hi08_data:
        move    x:<X_HI08_PTR,r4
        jclr    #$0f,x:<X_HI08_CMD,hi08_write_x
        move    x0,y:(r4)+
        jmp     <hi08_save_ptr
hi08_write_x:
        move    x0,x:(r4)+
hi08_save_ptr:
        move    r4,x:<X_HI08_PTR
hi08_done:
        rts
