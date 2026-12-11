ENTRY(_start)
MEMORY {
  HPSRAM (rwx) : ORIGIN = 0x40800000, LENGTH = 512K
}
_estack = ORIGIN(HPSRAM) + LENGTH(HPSRAM);

SECTIONS {
  .text : { KEEP(*(.text.init)) *(.text*) *(.rodata*) } > HPSRAM
  .data : { *(.data*) } > HPSRAM
  .bss  : { *(.bss*) *(COMMON) } > HPSRAM
}
