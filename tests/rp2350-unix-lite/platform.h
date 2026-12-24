/*
 * platform.h - RP2350 fixed silicon addresses used by the OS.
 *
 * These are hardware constants, identical on both roots and never changed
 * by os_config*.json: ARCHSEL, UART0. Centralizing them here keeps
 * main.cpp (and, later, the guest supervisors and linker scripts) from
 * drifting onto inconsistent values.
 *
 * Addresses copied verbatim from the literals they replace; runtime
 * behavior is unchanged. The VRAM trap window base/size already come
 * from <tlb_smmu/posix.h> (VRAM_WINDOW_BASE / VRAM_WINDOW_SIZE) and the
 * fixed-VA library base/end from TLB_LIB_FIXED_BASE / TLB_LIB_FIXED_END,
 * so they are intentionally not repeated here.
 */

#ifndef RP2350_PLATFORM_H_
#define RP2350_PLATFORM_H_

#include <stdint.h>

/* ARCHSEL (0x40120158): chooses the ISA of each socket at its next reset.
 *   bit 0 = Core 0, bit 1 = Core 1; 0 = Arm, 1 = RISC-V.
 * ARCHSEL_STATUS (0x4012015C): shows what is running now. */
#define RP2350_ARCHSEL        0x40120158u
#define RP2350_ARCHSEL_STATUS 0x4012015Cu

/* UART0 (GPIO0 TX, GPIO1 RX, 115200 8N1). */
#define RP2350_UART0_DR  0x40070000u
#define RP2350_UART0_FR  0x40070018u
#define RP2350_UART_FR_RXFE (1u << 4)

#endif /* RP2350_PLATFORM_H_ */
