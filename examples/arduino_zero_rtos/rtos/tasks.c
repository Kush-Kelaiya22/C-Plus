void task_blink(void) {
  volatile unsigned int *port_out = (volatile unsigned int *)0x41004418u;
  *port_out ^= (1u << 17);
}

void task_telemetry(void) {
  volatile unsigned int *sercom_data = (volatile unsigned int *)0x42000828u;
  *sercom_data = 0x55u;
}
