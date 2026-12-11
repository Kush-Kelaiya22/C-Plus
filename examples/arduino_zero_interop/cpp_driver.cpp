#include <stdint.h>

uint32_t asm_add(uint32_t a, uint32_t b);
uint32_t cplus_entry(uint32_t x);

namespace board {
  inline uint32_t scale(uint32_t v) { return v * 2u; }
}

uint32_t app_main(void) {
  return asm_add(cplus_entry(10u), board::scale(3u));
}
