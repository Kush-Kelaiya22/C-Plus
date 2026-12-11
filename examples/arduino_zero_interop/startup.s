.syntax unified
.cpu cortex-m0plus
.thumb

.section .isr_vector, "a", %progbits
.global _estack
.word _estack
.word Reset_Handler

.section .text.Reset_Handler
.global Reset_Handler
.type Reset_Handler, %function
Reset_Handler:
  bl app_main
1:
  b 1b

.section .text.asm_add
.global asm_add
.type asm_add, %function
asm_add:
  adds r0, r0, r1
  bx lr
