#include <stdint.h>

uint32_t asm_add(uint32_t a, uint32_t b);

uint32_t c_hal_sum(uint32_t a, uint32_t b) {
  return asm_add(a, b);
}
