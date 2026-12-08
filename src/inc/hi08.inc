; =============================================================================
; H8S/2320 Boot Handshake & Polled HI08 Bridge (src/inc/hi08.inc)
; Verified bit-for-bit against stock DSP56367 P:$081F..P:$083A.
; =============================================================================

boot_handshake:
wait_lut_upload:
        move    y:>Y_H8S_LUT_DONE,a
        tst     a
        jeq     >wait_lut_upload
        nop

wt_ack_ready:
        move    #<0x80,x0               ; $800000 -> signals H8S 0x11C0E ready
        move    x0,y:<Y_WT_HANDSHAKE
wt_wait_cmd:
        move    y:<Y_WT_HANDSHAKE,a
        cmp     x0,a
        jeq     >wt_wait_cmd
        cmp     #>$ffffff,a
        jne     >wt_ack_ready

        move    #>$000001,x0            ; Signals H8S 0x11C00 boot complete!
        move    x0,y:<Y_BOOT_READY

main_idle_loop:
        nop
        jmp     >main_idle_loop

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
