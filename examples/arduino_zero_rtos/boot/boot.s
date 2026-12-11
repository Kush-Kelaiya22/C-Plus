.syntax unified
.cpu cortex-m0plus
.thumb

.section .isr_vector, "a", %progbits
.global _boot_estack
.word _boot_estack
.word Boot_Reset_Handler

.section .text.Boot_Reset_Handler
.global Boot_Reset_Handler
.type Boot_Reset_Handler, %function
Boot_Reset_Handler:
  bl boot_main
1:
  b 1b

.section .text.boot_jump_to_app
.global boot_jump_to_app
.type boot_jump_to_app, %function
boot_jump_to_app:
  msr msp, r0
  bx r1
