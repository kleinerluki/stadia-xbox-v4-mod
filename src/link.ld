MEMORY {
    PATCH (rx) : ORIGIN = 0x60146120, LENGTH = 0x0EE0
}

SECTIONS {
    .patch : ALIGN(4) {
        KEEP(*(.rodata.strings))
        . = ALIGN(4);
        KEEP(*(.rodata.v4_cfg))
        *(.rodata .rodata.*)
        . = ALIGN(4);
        KEEP(*(.text.stubs))
        *(.text .text.*)
        . = ALIGN(4);
    } > PATCH

    /DISCARD/ : {
        *(.ARM.exidx* .ARM.extab* .comment .note* .ARM.attributes)
    }
}
