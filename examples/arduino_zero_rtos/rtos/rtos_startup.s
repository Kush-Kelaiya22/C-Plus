.syntax unified
.cpu cortex-m0plus
.thumb

.section .isr_vector, "a", %progbits
.global _app_estack
.word _app_estack
.word Reset_Handler
.rept 13
.word Default_Handler
.endr
.word SysTick_Handler

.section .text.Reset_Handler
.global Reset_Handler
.type Reset_Handler, %function
Reset_Handler:
  bl rtos_main
1:
  b 1b

.section .text.SysTick_Handler
.global SysTick_Handler
.type SysTick_Handler, %function
SysTick_Handler:
  push {lr}
  bl rtos_tick
  pop {pc}

.section .text.Default_Handler
.global Default_Handler
.type Default_Handler, %function
Default_Handler:
  b Default_Handler
