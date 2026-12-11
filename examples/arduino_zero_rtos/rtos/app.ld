MEMORY {
  FLASH (rx)  : ORIGIN = 0x00002000, LENGTH = 248K
  RAM   (rwx) : ORIGIN = 0x20000000, LENGTH = 32K
}
_app_estack = ORIGIN(RAM) + LENGTH(RAM);

SECTIONS {
  .isr_vector : { KEEP(*(.isr_vector)) } > FLASH
  .text : { *(.text*) *(.rodata*) } > FLASH
  .data : { *(.data*) } > RAM AT > FLASH
  .bss  : { *(.bss*) *(COMMON) } > RAM
}
