ENTRY(rtos_main)
MEMORY {
  IRAM (rx)  : ORIGIN = 0x40374000, LENGTH = 320K
  DRAM (rwx) : ORIGIN = 0x3FC88000, LENGTH = 320K
}

SECTIONS {
  .text : { *(.literal*) *(.text*) *(.rodata*) } > IRAM
  .data : { *(.data*) } > DRAM AT > IRAM
  .bss  : { *(.bss*) *(COMMON) } > DRAM
}
