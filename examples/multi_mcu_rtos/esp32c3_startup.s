.section .text.init
.global _start
_start:
  la sp, _estack
  call rtos_main
1:
  j 1b
