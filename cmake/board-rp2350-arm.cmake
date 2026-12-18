# micro-os-plus::board for the ARM root: 2x Cortex-M33 on the RP2350
# (Pico 2 / WeAct RP2350B), with the kernel's cortexm-pico2 platform files.
# The same file set as the rp2350-unix-lite Makefile. Board pins come from
# the selected profile JSON (cmake/os-config.cmake): pico2 UART0 GPIO0/1 and
# LED GPIO25; weact-rp2350 UART0 GPIO12/13 and LED GPIO25.

set (_p "${UOS_KERNEL_DIR}/tests/platforms/cortexm-pico2")

add_library (board-rp2350-arm-interface INTERFACE EXCLUDE_FROM_ALL)

target_include_directories (board-rp2350-arm-interface INTERFACE "${_p}/include")

target_sources (
  board-rp2350-arm-interface
  INTERFACE "${_p}/glue/multicore.cpp"
            "${_p}/glue/psram.cpp"
            "${_p}/glue/uart.cpp"
            "${_p}/src/clocks.cpp"
            "${_p}/src/led.cpp"
            "${_p}/src/init-fini-stubs.c"
            "${_p}/src/boot.S"
            "${_p}/src/interrupt-vectors.S"
            "${UOS_KERNEL_DIR}/tests/board-tests/cortexm/syscalls.c"
)

target_compile_definitions (
  board-rp2350-arm-interface
  INTERFACE "OS_USE_OS_APP_CONFIG_H"
            "PICO2_NO_PSRAM=1"
            "__ARM_ARCH_8M_MAIN__"
            "SEMIHOST"
            "PICO2_UART_TX_PIN=${CFG_UART_TX_PIN}"
            "PICO2_UART_RX_PIN=${CFG_UART_RX_PIN}"
            "PICO2_LED_PIN=${CFG_LED_PIN}"
            "PICO2_SYS_CLK_KHZ=${SYS_KHZ}"
)

set (_cpu -mcpu=cortex-m33 -mthumb -mfloat-abi=hard -mfpu=fpv5-sp-d16)
target_compile_options (board-rp2350-arm-interface INTERFACE ${_cpu} -fsigned-char)
target_link_options (board-rp2350-arm-interface INTERFACE ${_cpu})

target_link_libraries (
  board-rp2350-arm-interface
  INTERFACE micro-os-plus::iii micro-os-plus::cortexm-rp2350
            micro-os-plus::soc-rp2350
)

add_library (micro-os-plus::board ALIAS board-rp2350-arm-interface)
