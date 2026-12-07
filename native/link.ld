/* Stock programs: flash at 0x08060000, their RAM between 0x2000D800 and 0x2000EB48 (stack top). */
MEMORY
{
    FLASH (rx)  : ORIGIN = 0x08060000, LENGTH = 32K
    RAM   (rwx) : ORIGIN = 0x2000D800, LENGTH = 0x1348
}
ENTRY(tittle_entry)
_estack = 0x2000EB48;
SECTIONS
{
    .entry 0x08060000 : { KEEP(*(.entry)) } > FLASH
    .vectors 0x0806003C : { KEEP(*(.vectors)) } > FLASH
    .text : { *(.text*) *(.rodata*) . = ALIGN(4); } > FLASH
    _sidata = LOADADDR(.data);
    .ram_cube 0x2000D81C (NOLOAD) : { KEEP(*(.ram_cube)) } > RAM
    .ram_state (NOLOAD) : { . = ALIGN(4); KEEP(*(.ram_state)) } > RAM
    .data : { . = ALIGN(4); _sdata = .; *(.data*) . = ALIGN(4); _edata = .; } > RAM AT > FLASH
    .bss (NOLOAD) : { . = ALIGN(4); _sbss = .; *(.bss*) *(COMMON) . = ALIGN(4); _ebss = .; } > RAM
    /DISCARD/ : { *(.ARM.exidx*) *(.ARM.attributes) *(.comment) }
}
