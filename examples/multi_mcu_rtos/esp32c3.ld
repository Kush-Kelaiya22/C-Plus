ENTRY(_start)
MEMORY {
  IRAM (rx)  : ORIGIN = 0x40380000, LENGTH = 320K
  DRAM (rwx) : ORIGIN = 0x3FC80000, LENGTH = 320K
}
_estack = ORIGIN(DRAM) + LENGTH(DRAM);

SECTIONS {
  .text : { KEEP(*(.text.init)) *(.text*) *(.rodata*) } > IRAM
  .data : { *(.data*) } > DRAM AT > IRAM
  .bss  : { *(.bss*) *(COMMON) } > DRAM
}
