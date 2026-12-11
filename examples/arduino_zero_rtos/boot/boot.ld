MEMORY {
  BOOT (rx)  : ORIGIN = 0x00000000, LENGTH = 8K
  RAM  (rwx) : ORIGIN = 0x20000000, LENGTH = 32K
}
_boot_estack = ORIGIN(RAM) + LENGTH(RAM);

SECTIONS {
  .isr_vector : { KEEP(*(.isr_vector)) } > BOOT
  .text : { *(.text*) *(.rodata*) } > BOOT
}
