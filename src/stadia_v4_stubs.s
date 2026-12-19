.syntax unified
.cpu cortex-m7
.thumb

.section .rodata.strings, "a"
.balign 4
.global xbox_name_str
xbox_name_str:
    .asciz "Xbox Wireless Controller"

.balign 4
.global ms_mfg_str
ms_mfg_str:
    .asciz "Microsoft"

.balign 4
.global xbox_model_str
xbox_model_str:
    .asciz "1914"

.section .text.stubs, "ax"
.balign 4

/* Replaces bl 0x60080e60 at 0x60080f10: puts "Xbox Wireless Controller" in SCAN_RSP */
.thumb_func
.global scan_rsp_patch
scan_rsp_patch:
    push   {r4, lr}
    mov    r4, r0
    movs   r3, #24
    str    r3, [r4, #4]
    movs   r3, #2
    strb.w r3, [r4, #44]
    add.w  r0, r4, #9
    ldr    r1, =xbox_name_str
    movs   r2, #24
    ldr    r3, =0x6013d3a1
    blx    r3
    mov    r0, r4
    pop    {r4, pc}

/* Replaces bl 0x6005da44 at 0x60081146 (after NOP at 0x60081144): adds MS Mfr Data to ADV_IND */
.thumb_func
.global adv_ind_patch
adv_ind_patch:
    ldr    r1, =0x06ff0607
    ldr    r2, =0x80000300
    str.w  r1, [r0, #75]
    str.w  r2, [r0, #79]
    ldr    r3, =0x6005da45
    bx     r3

/* Replaces bic.w r3, r3, #2 at 0x60069468: keeps SCAN_RSP clean (Name only, no Flags/TxPwr/dup Appearance) */
.thumb_func
.global scan_rsp_mask_fix
scan_rsp_mask_fix:
    bic.w  r3, r3, #0x02
    bic.w  r3, r3, #0x08
    bic.w  r3, r3, #0x800
    bx     lr

/* Replaces str.w r3, [r4, #276] at 0x60081ae4: sets DIS Model Number 0x2A24 to "1914" */
.thumb_func
.global dis_model_patch
dis_model_patch:
    ldr    r3, =xbox_model_str
    str.w  r3, [r4, #276]
    bx     lr

/*
 * Replaces bl 0x6010165c at 0x600812a2 (advertiser.cc connect-only path, Issue #2 by audioslayer).
 * Populates ADV_IND (with Flags=0x04 non-discoverable) and SCAN_RSP during flashing-white reconnect
 * instead of advertising completely empty packets.
 * Note: push {r4, lr} shifts caller sp+40/sp+180 buffers to sp+48/sp+188.
 */
.thumb_func
.global connect_only_adv_patch
connect_only_adv_patch:
    push   {r4, lr}
    ldr    ip, =0x6010165d
    blx    ip
    cbz    r7, .Lconn_done

    ldr    r4, =0x20007bf8
    mov    r0, r4
    movw   r1, #0x3c4
    ldr    r3, =0x600d8921
    blx    r3

    add    r0, sp, #48
    movs   r1, #0
    movs   r2, #140
    ldr    r3, =0x6013cf91
    blx    r3

    add    r0, sp, #188
    movs   r1, #0
    movs   r2, #140
    ldr    r3, =0x6013cf91
    blx    r3

    movs   r3, #9
    movs   r2, #2
    strb.w r3, [sp, #56]
    strb.w r2, [sp, #92]
    strb.w r3, [sp, #196]
    strb.w r2, [sp, #232]

    mov    r0, r5
    add    r1, sp, #48
    ldr    r3, =0x600810bd
    blx    r3
    uxtb   r0, r0
    cbnz   r0, .Lconn_done

    movs   r3, #4
    strb.w r3, [sp, #49]

    mov    r0, r5
    add    r1, sp, #188
    ldr    r3, =0x60080ee9
    blx    r3
    uxtb   r0, r0
    cbnz   r0, .Lconn_done

    mov    r0, r4
    add    r1, sp, #48
    movs   r2, #0
    ldr    r3, =0x600d89ed
    blx    r3

    mov    r0, r4
    add    r1, sp, #188
    ldr    r3, =0x600d8a13
    blx    r3

.Lconn_done:
    pop    {r4, pc}

.ltorg
