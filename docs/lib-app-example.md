---
title: "lib-app-example: one small shared library chain and its test app on Pico 2"
subtitle: "prov-arm.lib + cons-arm.lib + pc-prov-cons-arm.elf: source code, build rules, SD card seeding, scl::reloc loading, addresses, schemas and run-time memory"
date: "27 December 2026"
---

# 1. What this example is

This document follows the **smallest shared-library test in the tree** from C
source to a running app on a **Raspberry Pi Pico 2** (`pico2` profile: RP2350A,
520 KB SRAM, 4 MB QSPI flash, microSD on SPI0 GPIO16–19, no PSRAM). It picks
the two-library chain used by `pc-prov-cons-{arm,riscv}.elf`:

| File on the SD card (FAT32, Partition 1 root) | Source in `tests/rp2350-unix-mixt/libs/` | Size (ARM / RISC-V) | Role |
|---|---|---:|---|
| `prov-arm.lib` / `prov-riscv.lib` | `libprov/libprov.c` + `libprov/libprov.h` | 444 B / 484 B | library **prov**: exports `prov_value(x) = x + 100` |
| `cons-arm.lib` / `cons-riscv.lib` | `libcons/libcons.c` + `libcons/libcons.h` | 552 B / 584 B | library **cons**: exports `cons_call(x) = prov_value(x) + 1`; imports `prov_value` |
| `pc-prov-cons-arm.elf` / `pc-prov-cons-riscv.elf` | `pc.c` (+ `check.h`) | 3,428 B / 19,980 B | test **app**: declares only `cons_call`, checks `cons_call(5) == 106` |

Nothing else is needed: there is **no manifest, no `DT_NEEDED`, no library list
in the app, no linker `-lcons -lprov` at app link time, and no PIC/GOT/PLT**.
The app only names `cons_call` in its undefined symbols; `cons` only names
`prov_value`. The OS discovers both `.lib` files on the SD card from those
undefined symbols at `exec` time.

The result on the serial console (UART0, 115200 8N1) is:

```text
pc-prov-cons-arm.elf: prov, cons
  [PASS] cons cons_call(5) = prov prov_value(5)+1 = 106 (want 106)
pc-prov-cons-arm.elf: 0 check(s) failed
```

The two libraries are **ordinary (unmarked) libraries**. Because the Pico 2
has no PSRAM, they are **linked together with the app** into one `FK_APP`
flash extent and their globals (none in this example, except the app's own
`__unix_sys` and `s_fail`) go into the **24 KB SRAM cache-globals region**.
They are **not** `FK_LIBSHARE` fixed-VA libraries (that path needs the
`.unix_share` marker, e.g. `shc-arm.lib`; see `docs/libraries.md`). Recognizing
which path a library takes is an important part of following this example.

![Overview: source -> build -> seed -> SD card -> exec -> run](figures/lib_app_example/01_overview.svg){width=100%}

**Where the pieces live in the tree:**

| Piece | File |
|---|---|
| library prov | `tests/rp2350-unix-mixt/libs/libprov/libprov.c`, `libprov.h` |
| library cons | `tests/rp2350-unix-mixt/libs/libcons/libcons.c`, `libcons.h` |
| app and check helper | `tests/rp2350-unix-mixt/libs/pc.c`, `tests/rp2350-unix-mixt/libs/check.h` |
| standalone build rules | `tests/rp2350-unix-mixt/elf-app.mk`, `tests/rp2350-unix-mixt/libs/Makefile` |
| CMake build rules / seed list | `cmake/guest-apps.cmake` (`LIB_C_FIXTURES`, `LIB_TEST_APPS`, `app_lib()`, `app_elf()`) |
| seed packer | `cmake/seed-apps.py` → `build/<preset>/gen/seed_apps.h` (or `seed_apps_rv.h`) |
| boot writer | `tests/rp2350-unix-lite/main.cpp` (`fat32_write_file` of `g_seed_apps[]`) |
| loader / linker | `tests/rp2350-unix-lite/main.cpp`: `lib_scan()`, `libfile_get()`, `cache_build()`, `app_link_stream()`, `cache_setup()`, `reloc::measure_split_set_no_init()`, `reloc::load_split_set_stream_no_init()` |
| SCL loader (`scl::reloc`) | `build/xpacks/@scl/.../scl/reloc` + `patches/SCL-shared-new/` (patches 0006 and 0007) |
| FAT32 driver | `tests/rp2350-unix-lite/fat32.cpp` |

---

# 2. The complete source code, line by line

## 2.1 Library prov — `libprov/libprov.h` and `libprov/libprov.c`

```c
/* libprov.h */
#ifndef LIBPROV_H
#define LIBPROV_H
unsigned int prov_value(unsigned int x); /**< Exported: returns x + 100. */
#endif
```

```c
/* libprov.c */
#include "libprov.h"
unsigned int prov_value(unsigned int x) { return x + 100; }
```

Plain English:

- `libprov.h` is an ordinary C header with an include guard. It is included by
  `libprov.c` only (the other files declare what they use themselves). It
  promises that some module exports a function named `prov_value` taking an
  `unsigned int` and returning an `unsigned int`.
- `libprov.c` defines that function in one line: add 100 to the argument and
  return it. `prov_value(5)` returns `105`.
- `prov` uses no globals, no `printf`, no `malloc`, no library calls and no
  C++ runtime. Therefore its relocatable object needs no support code from
  `libunix` and has **no relocations and no imports** at all (only the export
  `T prov_value`).
- Because it only depends on nothing, it is also completely position
  independent in the loader's sense: wherever `scl::reloc` places its 4-byte
  body (ARM) or 6-byte body (RISC-V), it works unchanged.

## 2.2 Library cons — `libcons/libcons.h` and `libcons/libcons.c`

```c
/* libcons.h */
#ifndef LIBCONS_H
#define LIBCONS_H
unsigned int cons_call(unsigned int x); /**< Exported: returns prov_value(x) + 1. */
#endif
```

```c
/* libcons.c */
#include "libcons.h"
extern unsigned int prov_value(unsigned int x);   /* defined in libprov, not here */
unsigned int cons_call(unsigned int x) { return prov_value(x) + 1; }
```

Plain English:

- `libcons.h` declares the one exported function, `cons_call(x)`.
- `libcons.c` repeats the declaration of `prov_value` with `extern` and **no
  definition**. That tells the compiler: "this function exists somewhere else;
  emit a call and leave a relocation placeholder for its address." This
  undefined symbol `prov_value` is the only import of `cons`.
- `cons_call(x)` calls `prov_value(x)` and adds 1. For `x = 5`:
  `prov_value(5) = 105`, then `cons_call(5) = 106`.
- Like `prov`, `cons` uses no libc/libunix functions, so no `printf` or
  `__unix_sys` import is pulled into `cons-arm.lib`; `nm` shows exactly one
  undefined symbol: `U prov_value`.

## 2.3 Test app `pc.c` and helper `check.h`

```c
/* pc.c */
#include "check.h"

unsigned int cons_call (unsigned int x);

int
main (int argc, char** argv)
{
  (void)argc;
  printf ("%s: prov, cons\n", argv[0]);
  check ("cons cons_call(5) = prov prov_value(5)+1", cons_call (5u), 106u);
  return check_end (argv[0]);
}
```

```c
/* check.h (complete) */
#ifndef LIBS_CHECK_H_
#define LIBS_CHECK_H_

#ifdef __linux__
#include "../host/unix_host.h"
#else
#include "unix.h"
#endif
#include <stdint.h>

static int s_fail;

static void
check (const char* what, uint32_t got, uint32_t want)
{
  printf ("  [%s] %s = %u (want %u)\n", got == want ? "PASS" : "FAIL", what,
          (unsigned)got, (unsigned)want);
  if (got != want)
    s_fail++;
}

static int
check_end (const char* app)
{
  printf ("%s: %d check(s) failed\n", app, s_fail);
  return s_fail;
}

#endif /* LIBS_CHECK_H_ */
```

Plain English, line by line:

- `#include "check.h"` supplies `printf`, `uint32_t` and the two check
  helpers. `check.h` includes `unix.h` on the board (libunix's C header and
  syscall wrappers) and `../host/unix_host.h` on Linux (so the same source also
  builds and runs in the host portability gate).
- `unsigned int cons_call (unsigned int x);` is the app's only import from a
  library. The app does **not** mention `prov` or `prov_value`.
- `main(argc, argv)` is the normal app entry called by libunix's `crt0.c`
  (`app_entry`), which the OS calls with the syscall table and argument block.
- `(void)argc;` silences the unused-parameter warning because this test needs
  no arguments.
- `printf("%s: prov, cons\n", argv[0]);` prints the program name passed by
  `exec` (`argv[0]` is the FAT file name, `pc-prov-cons-arm.elf`). On the board
  `printf` is libunix's implementation; it eventually calls the OS through
  the `__unix_sys` API table.
- `check("...", cons_call(5u), 106u);` evaluates `cons_call(5)` (which calls
  into `cons`, which calls into `prov`), compares with the expected `106` and
  prints `[PASS]` or `[FAIL]`. It increments the file-scope `static int s_fail`
  on mismatch.
- `return check_end(argv[0]);` prints the failure count and returns it as the
  app's exit status (`0` means all checks passed). The shell records that exit
  code.
- `check.h` is intentionally tiny: it contains the static `s_fail` counter in
  `.bss`, `check()` and `check_end()`. On the board `s_fail` is part of the
  app's 8-byte `.bss` (together with libunix's `__unix_sys` pointer). On
  Linux, `unix_host.h` maps libunix and `UNIX_APP_NEEDS` to the host shim.

## 2.4 The call chain at a glance

```text
main()                    calls cons_call(5)          (app -> library cons)
  cons_call(5)            calls prov_value(5)         (library cons -> library prov)
    prov_value(5)         returns 5 + 100 = 105
  cons_call(5)            returns 105 + 1 = 106
check(..., 106, 106)      prints [PASS]
check_end(...)            prints "0 check(s) failed", returns 0
```

At build time, `pc.c` only needs the **declaration** of `cons_call`; at `exec`
time the OS finds `cons-arm.lib` on the SD card from the symbol `cons_call`,
then finds `prov-arm.lib` from `cons`'s symbol `prov_value`.

---

# 3. Build rules, flags and the built files ("scripts" for the app and the libs)

## 3.1 The CMake entries that select these three files

In `cmake/guest-apps.cmake`:

```cmake
# Shared-library test fixtures (tests/rp2350-unix-mixt/libs):
set (LIBS_DIR "${MIXT}/libs")
set (LIB_C_FIXTURES fmif myl1 myl2 prov cons shc cbk alt1 alt2)
set (SRC_prov "${LIBS_DIR}/libprov/libprov.c")
set (SRC_cons "${LIBS_DIR}/libcons/libcons.c")

# <build-name>:<FAT name>:<ISA>:<LANG>:<source relative to libs/>
set (LIB_TEST_APPS
  ...
  pc_arm:pc-prov-cons-arm:ARM:C:pc.c
  pc_riscv:pc-prov-cons-riscv:RV:C:pc.c
  ...)
```

- `prov` and `cons` are in `LIB_C_FIXTURES`. For each fixture and each ISA
  (`ARM`, `RV`) CMake calls `app_lib(<name>_<isa> <isa> FAT <name>-<isa>.lib
  LANG C SOURCES ...)`. That builds
  `build/<preset>/apps/prov_arm.LIB` / `prov_riscv.LIB`,
  `cons_arm.LIB` / `cons_riscv.LIB`, and registers the FAT names
  `prov-arm.lib`, `prov-riscv.lib`, `cons-arm.lib`, `cons-riscv.lib` in
  `SEED_APPS`.
- `pc_arm` and `pc_riscv` are in `LIB_TEST_APPS`. CMake calls `app_elf()`,
  producing `build/<preset>/apps/pc_arm.ELF` / `pc_riscv.ELF` and registering
  the FAT names `pc-prov-cons-arm.elf` / `pc-prov-cons-riscv.elf`.
- Both ISA outputs are built by **any** root image, because an ARM-root image
  can also run the RISC-V app as a guest on Core 1 and vice versa. The seed
  list `SEED_APPS` is packed into the kernel image for every preset.
- Selecting any library test app (`APPS` includes `pc-prov-cons-arm` or
  similar) causes CMake to build all the `LIB_C_FIXTURES` and the C++ fixtures
  too (`if (_need_lib_tests)` block), so `prov`/`cons` are always present.

## 3.2 The two CMake helper functions (`app_lib` and `app_elf`)

Both are defined in `cmake/guest-apps.cmake`; the only differences are crt0
and symbol localization:

```cmake
# app_lib (library): no crt0, link libunix + libgcc-app, then localize their symbols
COMMAND "${_cc}" ${${isa}_ELF_CPU} ${ELF_COMMON} ${_std}
        -I${LIBUNIX} -I${LITE} ${_inc} -r -Wl,--force-group-allocation
        -T${LITE}/apps/app_elf.ld ${G_SOURCES} ${LIBUNIX_${isa}_LIB_LIBS} -o "${full}"
COMMAND "${${isa}_OBJCOPY}" --strip-unneeded -R .comment ${_strip}
        "${full}" "${out}"

# app_elf (app): adds crt0 first and does not localize libunix symbols
COMMAND "${_cc}" ${${isa}_ELF_CPU} ${ELF_COMMON} ${_std}
        -I${LIBUNIX} -I${LITE} ${_inc} -r -Wl,--force-group-allocation
        -T${LITE}/apps/app_elf.ld ${G_SOURCES} ${_libs} -o "${full}"
COMMAND "${${isa}_OBJCOPY}" --strip-unneeded -R .comment ${${isa}_STRIP}
        "${full}" "${out}"
```

where:

```cmake
set (ELF_COMMON -Os -ffreestanding -nostdlib -fno-pic -Wall -Wextra
                "-DTLB_LIB_FIXED_BASE=${_libfix}u")
set (ARM_ELF_CPU ${ARM_CPU} -mlong-calls)
set (RV_ELF_CPU ${RV_ARCH} -mcmodel=medany -mno-relax -msmall-data-limit=0
                -fno-asynchronous-unwind-tables -fno-unwind-tables)
# ARM_CPU = -mcpu=cortex-m33 -mthumb -mfloat-abi=hard -mfpu=fpv5-sp-d16
# RV_ARCH = -march=rv32imc_zicsr_zifencei_zba_zbb_zbs -mabi=ilp32
```

The library's extra strip step is:

```cmake
set (_strip ${${isa}_STRIP} --localize-symbols=${LIBUNIX_${isa}_LOC})
# RISC-V also: --localize-symbol=__dso_handle
```

## 3.3 The same rules in the standalone Makefile

`tests/rp2350-unix-mixt/libs/Makefile` includes `elf-app.mk` (the shared flags
for standalone apps/libraries) and contains the equivalent pattern rules:

```make
ARM_LIB_LIBS = $(LIBUNIX)/build-arm/libunix-arm.a $(LIBUNIX)/build-arm/libgcc-app-arm.a
RV_LIB_LIBS  = $(LIBUNIX)/build-rv/libunix-rv.a $(LIBUNIX)/build-rv/libgcc-app-rv.a
ARM_LIB_STRIP = $(ARM_STRIP) --localize-symbols=loc-arm.txt
RV_LIB_STRIP  = $(RV_STRIP) --localize-symbols=loc-riscv.txt --localize-symbol=__dso_handle

# A C library, both ISAs:
$(ARM_C_LIBS): %-arm.lib: libunix loc-arm.txt
	$(ARM_CC) $(ARM_FLAGS) $(C_FLAGS) $(FIX) $(INC) $(SRC_$*) $(ARM_LIB_LIBS) -o $@.full
	$(ARM_OBJCOPY) $(ARM_LIB_STRIP) $@.full $@
	rm -f $@.full

$(RV_C_LIBS): %-riscv.lib: libunix loc-riscv.txt
	$(RV_CC) $(RV_FLAGS) $(C_FLAGS) $(FIX) $(INC) $(SRC_$*) $(RV_LIB_LIBS) -o $@.full
	$(RV_OBJCOPY) $(RV_LIB_STRIP) $@.full $@
	rm -f $@.full

# The test app: first word of the name is the source (pc-... -> pc.c):
$(ARM_TESTS): %-arm.elf: check.h libunix
	$(ARM_CC) $(ARM_FLAGS) $(C_FLAGS) $(firstword $(subst -, ,$*)).c $(ARM_LIBS) -o $@.full
	$(ARM_OBJCOPY) $(ARM_STRIP) $@.full $@
	rm -f $@.full
```

`loc-arm.txt` / `loc-riscv.txt` are generated from `nm -g --defined-only`
over the static archives `libunix-*.a` and `libgcc-app-*.a`: they list every
symbol those support libraries define, so `objcopy --localize-symbols=...`
turns them local inside the `.lib`. That is how `cons-arm.lib` and
`prov-arm.lib` avoid exporting `printf`, `memset`, `__unix_sys` helpers etc.
Only globals defined by the library's own sources stay global exports.

## 3.4 Every compiler/linker option, explained

| Flag | Applies to | Plain-English meaning |
|---|---|---|
| `-Os` | both | optimise for small code: the file is seeded in flash and streamed into the app store |
| `-ffreestanding` | both | do not assume a hosted C library (`main` is not special, no hosted startup expectations) |
| `-nostdlib` | both | do not automatically link crt0/libc; libunix and libgcc are named explicitly |
| `-fno-pic` | both | ordinary absolute/PC-relative code without GOT/PLT; `scl::reloc` applies ARM/RISC-V relocations itself |
| `-Wall -Wextra` | both | compiler warnings (fixtures add `-w` to keep their upstream warnings quiet) |
| `-I$(LIBUNIX)` | both | finds `unix.h` and libunix headers |
| `-r` | both | **partial link**: combine C files, libunix and libgcc into one relocatable ELF (`ET_REL`), not a final executable; `exec` will place and relocate it |
| `-Wl,--force-group-allocation` | both | lets the linker merge C++ COMDAT groups; keeps the section count ≤ 64 for `scl::reloc` |
| `-T apps/app_elf.ld` | both | linker script that merges `.text.*`, `.rodata.*`, `.data.*`, `.bss.*`, keeps `.unix_share`, `.init_array`, `.fini_array`, `.ARM.exidx`, drops `.eh_frame` |
| `-mcpu=cortex-m33 -mthumb -mfloat-abi=hard -mfpu=fpv5-sp-d16` | ARM | Cortex-M33 Thumb code with the hard single-precision FPU; must match the OS ABI |
| `-mlong-calls` | ARM | every call uses a 32-bit absolute address; needed because app/lib/OS can be far apart in the 32-bit address space |
| `-march=rv32imc_zicsr_zifencei_zba_zbb_zbs -mabi=ilp32` | RISC-V | RV32 base + multiply/compressed (no A: an atomic is a call of `__atomic_*_4`, done by `rv_sup` or the RISC-V root) + Zicsr/Zifencei/Zba/Zbb/Zbs, ILP32 soft-float (Hazard3 has no FPU) |
| `-mcmodel=medany -mno-relax` | RISC-V | `auipc`-relative PC-relative addressing reaches ±2 GB; no linker relaxation (the loader does not relax code) |
| `-msmall-data-limit=0` | RISC-V | no `gp`-relative small data |
| `-fno-asynchronous-unwind-tables -fno-unwind-tables` | RISC-V | no DWARF unwind tables for plain C (C++ exceptions use separate flags) |
| `-std=gnu11` | C | C11 with GNU extensions |
| `--strip-unneeded -R .comment -R .ARM.attributes` (or `.riscv.attributes`) | both | remove symbols/sections the loader never uses, shrinking the file |
| `--localize-symbols=loc-<isa>.txt` | libraries only | hide libunix/libgcc symbols so the library exports only its own globals |
| no `crt0` | libraries | a library has no `main`/`app_entry`; the app/OS calls its functions |
| `crt0` first + normal strip | apps | libunix's `crt0.c` defines `app_entry(sys, arg)` which saves `__unix_sys` and calls `main(argc, argv)` |

The **order of link inputs** matters in CMake:

- library: `sources` then `libunix-arm.a` then `libgcc-app-arm.a` (no crt0);
- app: `sources` then `crt0-arm.o` then `libunix-arm.a` then
  `libgcc-app-arm.a`.

## 3.5 The exact commands for these three files

From the generated `build/arm/build.ninja` (paths shortened with `...`), the
ARM commands are:

```sh
# library prov-arm.lib
xpacks/.bin/arm-none-eabi-gcc -mcpu=cortex-m33 -mthumb -mfloat-abi=hard \
  -mfpu=fpv5-sp-d16 -mlong-calls -Os -ffreestanding -nostdlib -fno-pic \
  -Wall -Wextra -DTLB_LIB_FIXED_BASE=... -std=gnu11 \
  -I tests/rp2350-unix-lite/libunix -I tests/rp2350-unix-lite ... \
  -r -Wl,--force-group-allocation -T tests/rp2350-unix-lite/apps/app_elf.ld \
  tests/rp2350-unix-mixt/libs/libprov/libprov.c \
  build/arm/apps/libunix-arm/libunix-arm.a build/arm/apps/libunix-arm/libgcc-app-arm.a \
  -o build/arm/apps/prov_arm.lib.full
xpacks/.bin/arm-none-eabi-objcopy --strip-unneeded -R .comment -R .ARM.attributes \
  --localize-symbols=build/arm/apps/loc-arm.txt \
  build/arm/apps/prov_arm.lib.full build/arm/apps/prov_arm.LIB

# library cons-arm.lib: same flags, source libcons/libcons.c -> cons_arm.LIB

# app pc-prov-cons-arm.elf
xpacks/.bin/arm-none-eabi-gcc -mcpu=cortex-m33 -mthumb -mfloat-abi=hard \
  -mfpu=fpv5-sp-d16 -mlong-calls -Os -ffreestanding -nostdlib -fno-pic \
  -Wall -Wextra -DTLB_LIB_FIXED_BASE=... -std=gnu11 \
  -I tests/rp2350-unix-lite/libunix -I tests/rp2350-unix-lite \
  -I tests/rp2350-unix-mixt/libs ... \
  -r -Wl,--force-group-allocation -T tests/rp2350-unix-lite/apps/app_elf.ld \
  tests/rp2350-unix-mixt/libs/pc.c \
  build/arm/apps/libunix-arm/crt0.o build/arm/apps/libunix-arm/libunix-arm.a \
  build/arm/apps/libunix-arm/libgcc-app-arm.a \
  -o build/arm/apps/pc_arm.elf.full
xpacks/.bin/arm-none-eabi-objcopy --strip-unneeded -R .comment -R .ARM.attributes \
  build/arm/apps/pc_arm.elf.full build/arm/apps/pc_arm.ELF
```

The RISC-V commands are identical in structure with `riscv-none-elf-gcc`,
`-march=rv32imc_zicsr_zifencei_zba_zbb_zbs -mabi=ilp32 -mcmodel=medany
-mno-relax -msmall-data-limit=0 -fno-asynchronous-unwind-tables
-fno-unwind-tables`, and the RISC-V archives/objcopy. Build names are
`prov_arm.LIB` / `prov_riscv.LIB`, etc. in `build/<preset>/apps/`; the FAT
names inside the image/on the card are the lower-case hyphenated
`prov-arm.lib`, `cons-arm.lib`, `pc-prov-cons-arm.elf`.

## 3.6 How to build

```sh
# 1. Build the Pico 2 ARM root image (all seeded apps and libraries, both ISAs):
cmake --preset arm
cmake --build --preset arm -j4
# Products: build/arm/apps/{prov_arm.LIB,prov_riscv.LIB,cons_arm.LIB,cons_riscv.LIB,
#           pc_arm.ELF,pc_riscv.ELF} and build/arm/rp2350-unix-lite.elf

# 2. Or build just the standalone fixture files (no OS image):
make -C tests/rp2350-unix-mixt/libs \
  prov-arm.lib prov-riscv.lib cons-arm.lib cons-riscv.lib \
  pc-prov-cons-arm.elf pc-prov-cons-riscv.elf
# Products are in tests/rp2350-unix-mixt/libs/
```

To build the other root / board profile use `cmake --preset riscv`,
`weact-arm`, `weact-riscv` (or `./shell.sh --board pico2|weact-rp2350 --root
arm|riscv`). The host portability gate builds the same sources as a Linux
`.so` + executable too (full details in §10):

```sh
make -C tests/rp2350-unix-mixt/host
./build/host/bin/pc
```

## 3.7 List and inspect the built files (`nm`, `readelf`)

Use the ARM tools from `xpacks/.bin`:

```sh
cd tests/rp2350-unix-mixt/libs
../../../xpacks/.bin/arm-none-eabi-readelf -h prov-arm.lib | head         # Type: REL, Machine: ARM
../../../xpacks/.bin/arm-none-eabi-nm -n prov-arm.lib
../../../xpacks/.bin/arm-none-eabi-nm -n cons-arm.lib
../../../xpacks/.bin/arm-none-eabi-nm -n pc-prov-cons-arm.elf | head -20
```

Observed results:

| File | Size | `.text` | `.rodata` | `.data` / `.bss` | Global symbols |
|---|---:|---:|---:|---:|---|
| `prov-arm.lib` | 444 B | 4 B | 0 B | 0 / 0 B | `T prov_value` |
| `cons-arm.lib` | 552 B | 16 B | 0 B | 0 / 0 B | `U prov_value`, `T cons_call` |
| `pc-prov-cons-arm.elf` | 3,428 B | 1,888 B (`0x760`) | 169 B (`0xa9`) | 0 / 8 B | `U cons_call`, `T app_entry`, `T main`, `T printf` (libunix), `B __unix_sys` |
| `prov-riscv.lib` | 484 B | 6 B | 0 B | 0 / 0 B | `T prov_value` |
| `cons-riscv.lib` | 584 B | 20 B | 0 B | 0 / 0 B | `U prov_value`, `T cons_call` |
| `pc-prov-cons-riscv.elf` | 19,980 B | 6,916 B (`0x1b04`) | 544 B (`0x220`) | 0 / 8 B | same imports + libunix + soft-float libgcc helpers |

`readelf -r` shows the relocations that the loader must apply:

```text
# cons-arm.lib: .rel.text
Offset 0000000c  R_ARM_ABS32     prov_value

# pc-prov-cons-arm.elf: .rel.text (excerpt)
Offset 00000060  R_ARM_THM_CALL  printf
Offset 00000068  R_ARM_ABS32     cons_call
Offset 000000a0  R_ARM_ABS32     __unix_sys
...
```

```text
# cons-riscv.lib: .rela.text
Offset 00000004  R_RISCV_CALL_PLT  prov_value + 0

# pc-prov-cons-riscv.elf: .rela.text (excerpt)
Offset 0000002a  R_RISCV_CALL_PLT  printf + 0
Offset 00000034  R_RISCV_CALL_PLT  cons_call + 0
...
```

Notice what is **not** there: no `.unix_share` section (neither library has the
two-line marker), no `NEEDED` entries (this is `ET_REL`, not a dynamic
executable), and no TLS/thread-local sections. `prov` has no relocation
section at all; `cons` has exactly one relocation (the call to `prov_value`).

---

# 4. How the files arrive on the SD card

There are three ways these files can reach FAT32 Partition 1 root on the
microSD card.

## 4.1 Factory seeding (the default, built into the kernel image)

1. **CMake** lists the files as `SEED_APPS` entries (FAT name = build file):
   `prov-arm.lib=.../prov_arm.LIB`, `prov-riscv.lib=...`,
   `cons-arm.lib=...`, `pc-prov-cons-arm.elf=.../pc_arm.ELF`, etc.
2. **`cmake/seed-apps.py`** reads each binary and emits
   `build/<preset>/gen/seed_apps.h` (for an ARM root; `seed_apps_rv.h` for a
   RISC-V root) with one byte array per file plus the table:

   ```c
   typedef struct { const char* name; const uint8_t* data; uint32_t size; } seed_app_t;
   static const seed_app_t g_seed_apps[] = {
     { "prov-arm.lib", g_seed_app30, sizeof (g_seed_app30) },
     { "cons-arm.lib", g_seed_app32, sizeof (g_seed_app32) },
     ...,
     { "pc-prov-cons-arm.elf", g_seed_app50, sizeof (g_seed_app50) },
     { 0, 0, 0u }
   };
   #define SEED_NAPPS 64u
   ```

   `seed-apps.py` also enforces FAT32 naming rules (`[A-Za-z0-9_-]+`, one dot,
   ≤ 63 chars, no duplicates, not `README.TXT`), the 1 MB library limit and the
   app-store limit (1 MB on Pico 2).
3. **The kernel image** (`build/arm/rp2350-unix-lite.elf`, flashed by OpenOCD to
   QSPI flash at `0x10000000`) contains those arrays in its `.rodata`. On
   boot, `main.cpp` mounts FAT32 and runs:

   ```c
   for (unsigned i = 0u; i != SEED_NAPPS; ++i)
     {
       const seed_app_t& sa = g_seed_apps[i];
       bool ok = fat32_write_file (&g_fs, sa.name, sa.data, sa.size) == 0;
       check (ok, "install a built-in app onto FAT32");
       ...
     }
   ```

   This rewrites `prov-arm.lib`, `cons-arm.lib`, `pc-prov-cons-arm.elf` (and
   every other seeded file) into the card's FAT32 root **on every boot**. That
   is why the same image always presents the matching app/library set after a
   reflash.

![The loader's first-exec pipeline and the flash store entries it creates](figures/lib_app_example/02_load_pipeline.svg){width=100%}

## 4.2 Extra prebuilt files (`--app` / `EXTRA_APPS`)

Add an already-built ELF or `.lib` to the image (flashed once, written at every
boot):

```sh
./shell.sh --board pico2 --root arm \
  --app tests/rp2350-unix-mixt/libs/prov-arm.lib \
  --app tests/rp2350-unix-mixt/libs/cons-arm.lib \
  --app tests/rp2350-unix-mixt/libs/pc-prov-cons-arm.elf
```

CMake passes these through `EXTRA_APPS`, `seed-apps.py` packs them under their
basename, and the boot loop writes them to the card root as `prov-arm.lib`,
`cons-arm.lib`, `pc-prov-cons-arm.elf`.

## 4.3 Copying at runtime (`--push` or a card reader)

On a running board with the shell, `./shell.sh --push <file>` uploads over
UART0 (limited to 128 KB per transfer and requires a free SRAM pool block of
that size; these three files are tiny). Alternatively remove the microSD card,
copy the files to FAT32 Partition 1 root with a PC, and reinsert. `exec`
computes each file's CRC32 on first sight and copies/links a changed file; no
reflash is required.

File names matter only for the ISA suffix: `exec` looks for `*-arm.lib` when
the app's ELF is ARM (`e_machine = 40`) and `*-riscv.lib` when it is RISC-V
(`e_machine = 243`; a RISC-V app also runs as a Core 1 guest on an ARM root).
The rest of the name is for humans; the loader matches symbols, not names.

---

# 5. What happens at `exec pc-prov-cons-arm.elf` (step by step, with `scl::reloc`)

The shell command `exec pc-prov-cons-arm.elf` enters `proc_spawn()` →
`proc_spawn_inner()` in `tests/rp2350-unix-lite/main.cpp`. The app is an
**ELF relocatable object** (`ET_REL`), not an executable: that is what
`scl::reloc` exists for. `scl::reloc` (SCL's relocatable-object loader, patched
here by `patches/SCL-shared-new/0006` and `0007`) measures, places, resolves
symbols, applies relocations and streams sections into memory without needing a
full RAM copy of the file.

### Step 1 — open the app on FAT32 and read its metadata

- `fat32_file_open()` locates `pc-prov-cons-arm.elf` in the root directory and
  builds a `fat_byte_source` over its cluster chain (so the ELF can later be
  read as a byte stream).
- The ELF header is checked: magic `\x7fELF`, `e_type = ET_REL`, machine 40
  (ARM) or 243 (RISC-V). The app is not checked against a fixed list.
- `elf_needs()` scans section headers for `.unix_needs`. This app has none,
  so it gets the `pico2` defaults from `os_config.json`: **8 KB stack, 4 KB
  heap, 2 KB second-thread stack** (`DEFAULT_STACK_KB=8`, `DEFAULT_HEAP_KB=4`,
  `THREAD_STACK_KB=2`), each rounded to the pool's 32-byte alignment.
- The app's CRC32 is computed while reading its bytes.

### Step 2 — cache lookup (`cache_lookup`)

- The flash app store keeps a 16 KB directory (two alternating copies at
  `0x10300000` and `0x10304000`), each with 256 entries of 64 bytes. The OS
  scans for an entry with `kind = FK_APP`, matching ISA, name hash, file size,
  app CRC32, OS `build_id` and the `exec -l` selection key.
- **First exec: misses.** `cache_build()` runs the steps below.
- **Later execs: hits** if the app and both recorded `.lib` files are
  unchanged (their sizes and CRCs are recomputed from the card by
  `libfiles_same()`). Then `cache_start()` copies the saved globals template
  from flash into an SRAM cache-data block, calls `cache_setup()`, and starts
  the app — no `lib_scan`, no linking, no flash writes.

### Step 3 — `lib_scan`: find missing symbols from the card's symbol tables

- `lib_scan()` lists every undefined global symbol of the app. It ignores
  symbols the runtime provides (`lib_os_has()`: `__unix_sys`, `printf` and all
  other OS/libunix exports, `malloc`, C++ runtime, math, etc.). The only
  remaining app import is **`cons_call`**.
- It lists the root's `*-arm.lib` files (`*-riscv.lib` for a RISC-V app) with
  `fat32_list_root()`. For each candidate, `lib_card_syms()` reads just enough
  of the ELF **from the card** (ELF header, `.symtab`/`.strtab`, and whether a
  non-empty `.unix_share` section exists) to hash its exported names into a
  compact array. Unneeded `.lib` files are never copied into the store.
- For each needed symbol, the first file (the directory order, or the `-l`
  files moved to the front by `exec -l LIB ...`) whose hash matches is opened
  more closely with `elf_defines()`.
- Here `cons_call` is found in `cons-arm.lib`. Its imports are then scanned:
  `prov_value` is not provided by the OS and not yet in the closure, so
  `prov-arm.lib` is found for it. `prov` imports nothing, so the closure is
  complete: **2 libraries**, order `cons`, `prov`, dependency edge
  `cons → prov`.

### Step 4 — copy the needed `.lib` files into flash (`libfile_get`)

- When a file is needed, `libfile_get()` looks for an existing `FK_LIBFILE`
  entry with the same name, size and CRC32. On a miss it streams the raw `.lib`
  from the card in 512-byte FAT reads into a 4 KB SRAM staging sector and
  writes it to a 4 KB-aligned flash extent:
  - sector 0: `flash_obj_hdr` (`kind = FK_LIBFILE = 4`, name, size, CRC32);
  - sector 1+: the unchanged ELF bytes (here both files are < 4 KB, so one
    sector each; the whole extent is 8 KB each).
- It verifies the CRC from flash and prints
  `  copying cons-arm.lib to the app store (1 KB)` (and likewise for
  `prov-arm.lib`). It records a 64-byte `flash_dir_ent` in the store
  directory, committing by writing the alternate directory copy (power-cut
  safe).
- Copies are keyed only by `(name, size, CRC32)`, not by OS build, so they
  survive a reflash as long as the file is unchanged. Both copies are pinned
  for the duration of this `exec` (`pin_extent()`).
- From here on, `scl::reloc` reads the `.lib` contents as a **flash XIP memory
  view** (`loader::memory_byte_source`) — no SRAM copy of the `.lib` file is
  made.

### Step 5 — classify the libraries (shared vs app-linked)

`lib_scan()` builds the dependency graph and computes:

- `dep[cons][prov] = true` (cons imports from prov);
- `app_dep[]`: does any library import a symbol defined by the app? No (`cons`
  and `prov` import nothing from `pc`);
- cycles: none (no library imports `cons` back);
- `.unix_share`: neither `cons-arm.lib` nor `prov-arm.lib` has the marker
  section, so `share[] = false` and `unit_share[] = false`.

Without PSRAM (`!app_area_ok()`, both pico2 and weact profiles), `cache_build()`
applies the no-PSRAM rule: every library whose unit is not `.unix_share` is
marked **not shared separately** (`s.shared[q] = false`), so it is linked into
the app's `FK_APP` group. This example therefore has **0 shared units**:

- it does **not** call `unit_get()` and creates **no `FK_LIBUNIT`** (PSRAM
  per-slot) and **no `FK_LIBSHARE`** (fixed-VA global) entry;
- both `cons` and `prov` are passed to the group linker together with the app:
  sources order in `app_link_stream()` is the non-shared libraries then the
  app last (`cons-arm.lib`, `prov-arm.lib`, `pc-prov-cons-arm.elf`).

By contrast, a `.unix_share` library such as `shc-arm.lib` would become one
global `FK_LIBSHARE` unit with fixed flash code and fixed VRAM data at
`0x61B01000+` mapped copy-on-write per process. That is not this test; the
ordinary path here is simpler and avoids Soft-MMU traps on global accesses.

### Step 6 — measure the group (`measure_split_set_no_init`)

`scl::reloc`'s patched client reads the three `ET_REL` sources (two `.lib`
views in flash plus the app's FAT stream) and computes, without allocating a
code buffer:

- total `code_bytes` (executable + read-only sections merged into one run of
  code: `.text`, `.rodata`, sorted `.ARM.exidx` on ARM);
- total `data_bytes` (`.data` + `.bss`, plus `.init_array`/`.fini_array` if
  any — none in this example);
- the number of unwind-table entries (`exidx_entries` = 0 here).

`cache_build()` then allocates:

1. **Globals block in SRAM**: from the 24 KB cache globals region
   (`s_sram_cdata_storage`). Because this app has libraries linked in the
   group (`s.napp != 0`), the block starts with a `lib_hdr_t`
   (`kLibHdrBytes = (sizeof(lib_hdr_t) + 7) & ~7 = 528` bytes; the struct itself
   is 524 bytes), followed by the group's combined `.data`/`.bss`
   (here the app's 8-byte `.bss`: `__unix_sys` and `s_fail`; `prov`/`cons` have
   no data). The block size `data_mem` is 8-byte aligned and at least
   `kAppAreaAlign` (32 bytes). It is zeroed and used as the link's `data_run`
   address.
2. **Flash extent** in the app store: `code_off = 0x1000` (sector 0 is
   reserved for `flash_obj_hdr`), `data_off` is the next 4 KB boundary after
   the code sectors, and `extent_bytes` covers header + code + initial data
   image rounded to 4 KB sectors. `extent_alloc()` picks the first fitting gap
   from `0x10308000` upward; if the store is full it evicts the oldest idle
   `FK_APP`, `FK_LIBFILE`, or unit entry first (`store_drop_cascade`).
   - ARM: ~2.1 KB of code fits one sector → 3 sectors = **12 KB** extent.
   - RISC-V: ~7.5 KB of code (libunix + soft-float helpers are larger) needs
     two sectors → 4 sectors = **16 KB** extent.
3. Scratch memory: a 4 KB sector sink for streaming code to flash, SCL's 4 KB
   relocation scratch, and an unwind-entry buffer (0 bytes here).

### Step 7 — link and relocate with streaming (`load_split_set_stream_no_init`)

This is the core `scl::reloc` call:

- **Run addresses:** each module gets a run address inside the contiguous
  `code_run` = `APP_STORE_BASE + extent + code_off` (e.g.
  `0x10300000 + 0x0000C000 + 0x1000 = 0x1030D000` in the empty-store example).
  Writable data is linked at `data_run` inside the SRAM globals block (after
  the `lib_hdr_t`).
- **Symbol resolution** uses the OS's `link_resolve()` callback with lookup
  order:
  1. `__unix_sys` → `&lib_hdr_t::sys` in the SRAM globals block;
  2. what runs the app: the OS's export table (native app on ARM root:
     `printf`, `malloc`, `memcpy`, C++ runtime, math, `__unix_sys` API
     table, etc.) or the guest supervisor's table (`arm_sup`/`rv_sup` for a
     guest on Core 1);
  3. already-linked shared `FK_LIBSHARE` units' flash export tables (none
     here);
  4. the modules being linked in this group (`cons_call`, `prov_value`,
     app last).
- **Relocations** are applied to the generated code/data:
  - `cons-arm.lib`'s `.rel.text +0x0c R_ARM_ABS32 prov_value` becomes the
    32-bit run address of `prov_value` in the code sector;
  - `pc-prov-cons-arm.elf`'s `R_ARM_ABS32 cons_call` becomes the address of
    `cons_call`; its `R_ARM_THM_CALL printf` and `R_ARM_ABS32 __unix_sys` are
    patched with the OS-provided `printf` address and the app's SRAM
    `__unix_sys` word address. Its own `.rodata` references get the code
    sector's rodata address.
  - RISC-V equivalents are `R_RISCV_CALL_PLT` / `R_RISCV_PCREL_HI20/LO12`
    relocations in `.rela.text`/`.rela.rodata`, with explicit addends.
- **Streaming to flash:** relocated code and `.rodata` are handed to
  `flash_code_sink_write()` in ascending run-address chunks. It fills a 4 KB
  sector buffer and writes whole sectors to flash (`flash_write_bytes()`,
  which parks Core 1 in SRAM while XIP is off). No code is copied into SRAM.
- **Initial data:** relocations targeting the globals block are applied to
  the SRAM copy at `data_blk` (the data area after `lib_hdr_t`). That SRAM
  image is then also written to the extent's `data_off` sector as the
  read-only **initial data template** used by later cache hits.

### Step 8 — commit the store entry

- `app_link_stream()` extracts `entry_off` from the app's `app_entry` symbol,
  plus the app's `.init_array`/`.fini_array` (none here) and `__unix_sys`
  offset.
- `cache_build()` fills `flash_obj_hdr` in sector 0: `magic = "OBJ1"`,
  `kind = FK_APP = 1`, `isa = 40` (or `243`), `file_size`, `file_crc`,
  `code_off/code_bytes`, `data_off/data_bytes`, `data_blk`, `entry_off`,
  `lib_hdr_off = 0`, `has_lib_hdr = 1`, `nlibs = 2` (the group's libraries in
  constructor order, with zero `.init_array`/`.fini_array` counts),
  `nlibfiles = 2` with `{name,size,crc}` for `cons-arm.lib` and
  `prov-arm.lib`, `nunits = 0`, `slot = 0` (usable from any process slot) and
  a CRC over the header. The `exec -l` choice key is stored in the directory
  entry's `reserved[1]`, not in the object header.
- It writes sector 0 and the data template, then appends a 64-byte
  `flash_dir_ent` (`kind = FK_APP`, `extent`, `extent_bytes`, `data_blk`,
  `data_bytes`, `key_size`, `key_crc`, `key_build`, `reserved[0]=0`,
  `reserved[1]=pick key`, new `generation`, entry CRC) to the alternate
  directory copy with a single superblock commit.

### Step 9 — `cache_setup()` and launch

- `cache_setup()` sets up the slot:
  - `p->code_base = 0x10300000 + extent + code_off` (flash XIP);
  - `p->entry_off` → `app_entry`;
  - fills `lib_hdr_t` in the globals block: `sys = &g_unix_api`,
    `nlibs = 2` for this app's libraries in constructor order (`cons` then
    `prov`, zero `init/fini` counts here), `nx = 0` (no unwind ranges);
  - sets the app's own `__unix_sys` word in the globals block to
    `&g_unix_api` (`cache_set_unix_sys()`);
  - records the stack/heap needs (`8 KB / 4 KB` defaults) and reserves an
    SRAM pool block (`proc_take_sram`) for the process: 4 KB heap + 8 KB
    stack (plus no second thread stack until `thread_create` is called).
- `proc_launch()` allocates a fresh Soft-MMU address space (`tlb_space_init`),
  a process slot and an ASID. `share_map_process()` does nothing for this
  app because it has **0 fixed-VA `FK_LIBSHARE` units** (`p->nshares == 0`).
  The pool's stack/heap block and globals block are at normal SRAM addresses
  (`0x200xxxxx`), which the ARM MPU / RISC-V PMP map directly, so no Soft-MMU
  trap is involved when this app runs.
- The app's thread starts: `lib_run_init()` runs library constructors (none),
  `elf_run_init()` runs the app's constructors (none), then the thread calls
  `app_entry` (`code_base + entry_off`) with `(api, &args)`. `crt0.c` stores
  `sys` into `__unix_sys` and calls `main(argc, argv)`.

---

# 6. Schemas and addresses: data in flash and memory

## 6.1 Pico 2 flash addresses (fixed by `os_config.json`, `pico2` profile)

| Range / address | Size | Contents |
|---|---:|---|
| `0x10000000`–`0x100fd9d0` (ARM default image) / `0x101106b8` (RISC-V default image) | ~1.0 MB / ~1.1 MB | kernel image: µOS++, `main.cpp`, `fat32.cpp`, `tlb_smmu`, seed arrays (`seed_apps*.h`); `__flash_image_end` is the link-time end |
| `0x102F0000`–`0x102FFFFF` | 64 KB slot | `rv_sup_xip` (RISC-V guest supervisor's C++ runtime in flash, ARM root only) |
| **`0x10300000`–`0x10303FFF`** | 16 KB | app-store directory copy 0 (256 × 64-byte `flash_dir_ent`, entry 0 is the superblock) |
| **`0x10304000`–`0x10307FFF`** | 16 KB | app-store directory copy 1 (alternate copy written on each commit) |
| **`0x10308000`–`0x103FEFFF`** | ~992 KB | first-fit extent area: `FK_LIBFILE`, `FK_LIBSHARE`, `FK_APP` entries (4 KB-aligned) |
| `0x103FF000`–`0x103FFFFF` | 4 KB | store scratch sector (erased/tested; not for entries) |

The app store base and size come from `os_config.json` (`app_store_base =
0x10300000`, `app_store_mb = 1`), reflected in `gen/os_config.h` as
`APP_STORE_BASE` and `APP_STORE_MB`. `flash_data_files = 0` on `pico2` (the
WeAct profile has 12 MB at `0x10400000` and data files enabled).

For our example in an otherwise empty store, the first-fit extents are
illustrative as follows (actual offsets depend on what is already cached):

| Extent offset | Address | Size | Entry |
|---|---:|---:|---|
| `0x00008000` | `0x10308000` | 8 KB (4 KB hdr + 4 KB data) | `FK_LIBFILE` `cons-arm.lib` (raw 552 B) |
| `0x0000A000` | `0x1030A000` | 8 KB | `FK_LIBFILE` `prov-arm.lib` (raw 444 B) |
| `0x0000C000` | `0x1030C000` | 12 KB ARM (16 KB RISC-V) | `FK_APP` `pc-prov-cons-arm.elf` |

Inside the `FK_APP` extent (ARM, 3 × 4 KB sectors):

```text
+0x0000  sector 0: flash_obj_hdr (<= 4 KB, magic "OBJ1", kind 1, isa 40, name,
                    code_off=0x1000, code_bytes, data_off=0x2000, data_bytes,
                    data_blk, entry_off, app_* offsets, libfiles[2], units[0], crc)
+0x1000  sector 1: streamed code + .rodata  <- code_run = 0x1030D000 (ARM)
                    [cons_call + prov_value + pc main/printf/libunix, relocated]
+0x2000  sector 2: initial globals image (data_off) :
                    lib_hdr_t region, app .data/.bss, __unix_sys, s_fail
                    (bss part is zero; copied to SRAM at launch/cache hit)
```

RISC-V has `code_bytes` ~7.5 KB, so sectors 1–2 are code/rodata and the data
template moves to sector 3 (`+0x3000`), extent 16 KB total.

## 6.2 Schema: `flash_dir_ent` (64 bytes, in each directory copy)

| Offset | Field | Meaning for this example |
|---:|---|---|
| 0 | `magic` | `0x31544E45` ("ENT1") |
| 4 | `state` | `0xFFFFFFFF` live; `0` dropped in place |
| 8 | `kind` | `FK_APP=1`, `FK_DATA=2`, `FK_LIBUNIT=3`, `FK_LIBFILE=4`, `FK_LIBSHARE=5` |
| 12 | `isa` | 40 (ARM) / 243 (RISC-V) |
| 16 | `name_hash` | case-insensitive FNV-1a hash of the FAT name |
| 20 | `key_size` | app file size (app) / library size (`FK_LIBFILE`) / CRC of unit members (`FK_LIB*` units) |
| 24 | `key_crc` | app CRC32 (computed from the card) / library CRC32 / unit key CRC |
| 28 | `key_build` | OS `build_id` (for `FK_APP`); 0 for `FK_LIBFILE` |
| 32 | `extent` | offset from flash base (`0x10300000` + this = address) |
| 36 | `extent_bytes` | extent length in bytes (multiple of 4 KB) |
| 40 | `data_blk` | for `FK_APP`: encoded offset of globals block (SRAM region offset + 1) |
| 44 | `data_bytes` | globals block size / data template size |
| 48 | `generation` | increasing counter used for LRU eviction |
| 52 | `reserved[0]` | `slot+1` for per-slot entries; 0 for any slot (`FK_APP` here, `FK_LIBFILE`, `FK_LIBSHARE`) |
| 56 | `reserved[1]` | `exec -l` choice key (0 = no `-l`; same key as the flash copy) |
| 60 | `crc` | CRC32 over bytes 0..59 of the entry |

## 6.3 Schema: `flash_obj_hdr` (sector 0 of every extent)

The complete C++ definition is in `tests/rp2350-unix-lite/main.cpp` around
line 3796; the fields relevant to this example:

| Field | Value / meaning here |
|---|---|
| `magic`, `header_bytes` | `0x314A424F` ("OBJ1"), `sizeof(flash_obj_hdr)` |
| `name[64]` | `"pc-prov-cons-arm.elf"` (or `cons-arm.lib`, etc.) |
| `kind`, `isa` | `FK_APP=1`, `isa=40` / `243` |
| `file_size`, `file_crc` | app size and CRC32; for `FK_LIBFILE`, the library's size/CRC |
| `build_id` | OS image build hash; a new OS image invalidates cached apps |
| `code_off`, `code_bytes` | `0x1000` and streamed code/rodata length |
| `data_off`, `data_bytes` | sector offset and size of the initial globals template in the extent |
| `data_blk`, `data_bytes_mem` | encoded SRAM globals block offset and its total size |
| `entry_off` | `app_entry` offset from `code_run` |
| `lib_hdr_off`, `has_lib_hdr` | for `FK_APP` with libraries: `lib_hdr_t` is in the globals block (`has_lib_hdr=1`, offset 0 here) |
| `app_init_off/count`, `app_fini_off/count` | app `.init_array`/`.fini_array` (0 here) |
| `app_exidx_off/count`, `lib_exidx_off/count` | sorted `.ARM.exidx` tables (0 here) |
| `unix_sys_off`, `has_unix_sys` | offset of the app's `__unix_sys` word in the globals block (`has_unix_sys=1`) |
| `needs_stack`, `needs_heap`, `needs_thread_stack` | 8192, 4096, 2048 (the `pico2` defaults) |
| `nlibs`, `libs[16]` | per-library `.init_array`/`.fini_array` offsets/counts; here 2 entries with zero counts |
| `nlibfiles`, `libfiles[16]` | `{ "cons-arm.lib", 552, crc }`, `{ "prov-arm.lib", 444, crc }` — checked on every cache lookup |
| `slot` | 0: this `FK_APP` is not bound to a slot |
| `nunits`, `units[16]` | 0: no per-slot units or `FK_LIBSHARE` units |
| `win_off/bytes`, `exports_off/nexports/exports_bytes`, `share_va/share_bytes` | 0: not a unit (for `FK_LIBFILE`, only data_off/data_bytes hold the raw file offset/size) |
| `crc` | CRC32 over the header (except the `crc` field) |

## 6.4 Pico 2 SRAM and memory map

| Region | Address / size (pico2) | What it holds for this example |
|---|---|---|
| Internal SRAM | `0x20000000`–`0x20081FFF` (520 KB) | kernel code/data/bss, TLB tables, arena/pool, cache globals, supervisors |
| Soft-MMU page tables | 48 × 2 KB = **96 KB** in SRAM (`L2_TABLES=48`) | L1/L2/VMA tables for the 32 MB VRAM window `0x60000000`–`0x61FFFFFF`; allocated on demand; unused by this app except an empty per-process space |
| Shared SRAM arena | 224 KB ARM / 192 KB RISC-V total, shared between the TLB frames (64 KB floor = 16 × 4 KB) and the process pool; 56 / 48 × 4 KB frames when the pool is empty | 4 KB frames for VMEM plus the process pool |
| Process SRAM pool (inside the arena) | **160 KB ARM / 128 KB RISC-V** | each running app takes one heap+stack block: here heap 4 KB + stack 8 KB (+ 2 KB second-thread stack only when requested) |
| 24 KB cache-globals region | configured `flash_cache_globals_kb=24`; in the checked-out `build/arm` map `s_sram_cdata_storage` sits at `0x2003F000` (link-order dependent) | SRAM copy of this app's ~0.5 KB globals block (`lib_hdr_t` + `.data`/`.bss`); kept with the cache entry between runs |
| Fixed library data window | `0x61B00000`–`0x61EFFFFF` (4 MB inside the 32 MB VRAM) | reserved for `.unix_share` `FK_LIBSHARE` libraries (page `0x61B00000` is the shared `__unix_sys` word); **unused here** |
| Named SHM | `0x61F00000`–`0x61FFFFFF` (1 MB) | reserved IPC window; unused here |
| Supervisors | `arm_sup` at `0x2007A000` (~20 KB, RISC-V root); `rv_sup` at `0x2007C000` (8 KB, ARM root); mailbox `0x2007F000` (1 KB) | only used when the app of the other ISA runs as a Core 1 guest; an ARM app on an ARM root runs natively on Core 0/1 |
| Stack top / main stack | kernel `__StackTop = 0x20080000` (main thread stack 16 KB in `.stack`) | kernel/shell stack; app stacks come from the SRAM pool |
| Runtime VMA | per-process 32-bit space; no PSRAM app area on pico2 (`app_area_ok()` false) | the app's code/globals need no Soft-MMU mappings; only `tlb_space_t` bookkeeping is created |

Note: addresses of linker-placed SRAM objects (`s_sram_cdata_storage`, kernel
`.data/.bss`) depend on the image build; the *sizes* and the top-of-SRAM
supervisor/mailbox addresses are fixed by `os_config.json`, `guest_bridge.h`
and the linker scripts. The default 64-seed image ends are recorded in
`README-PICO2.md` (`pico2` ARM `0x100fd9d0`, RISC-V `0x101106b8`); the
`--all` 76-file image ends higher (`0x1013b4c8` / `0x1014daf0`).

## 6.5 Schema: `lib_hdr_t` in the globals block

Defined in `tests/rp2350-unix-mixt/shared/guest_bridge.h` and shared by native
apps and Core 1 supervisors:

```c
#define LIB_HDR_MAX 16u
typedef struct lib_hdr
{
  uint32_t sys;                    /* +0x000: &g_unix_api (native) or guest API */
  uint32_t nlibs;                  /* +0x004: libraries in this app's group */
  struct {
    uint32_t init_base, init_count;  /* .init_array address, entries */
    uint32_t fini_base, fini_count;  /* .fini_array address, entries */
  } rt[LIB_HDR_MAX];               /* +0x008: 16 * 16 B = 256 B */
  uint32_t nx;                     /* +0x108: number of exidx ranges */
  struct {
    uint32_t code, size;
    uint32_t exidx, count;
  } x[LIB_HDR_MAX];                /* +0x10C: 16 * 16 B = 256 B */
} lib_hdr_t;                       /* sizeof = 524 B, padded to 528 (0x210) */
```

For `pc-prov-cons-arm.elf`, `cache_setup()` leaves:

- `sys` = pointer to the OS's `g_unix_api` table in the kernel image (for a
  Core 1 guest it is the supervisor's API pointer written by the supervisor);
- `nlibs = 2`, entries for `cons` then `prov` (`lib_ctor_order`: dependencies
  first), all `init_count = fini_count = 0` (no constructors or destructors
  here);
- `nx = 0` (no `.ARM.exidx` tables because plain C has no unwind tables on
  this path).

A library's own libunix code (when it pulls some in) imports `__unix_sys`; the
loader relocates that import to the address of `hdr->sys` in the globals block,
so each app has its own `__unix_sys` pointer. In this tiny example `cons` and
`prov` call no libunix functions at all, so they have no `__unix_sys` import;
the app does (for `printf`) and its `__unix_sys` word is in the app's `.bss`
inside the globals block (`unix_sys_off`).

```text
SRAM globals block (example, ~536 bytes; address chosen per app):
+0x0000  lib_hdr_t (524 B used, 528 B aligned)  [sys, nlibs=2, rt[16], nx=0, x[16]]
+0x0210  app .data/.bss (8 B): __unix_sys (4 B), s_fail (4 B)
         (cons and prov add no .data/.bss; their code/data relocations target
          this block's data area and flash code_run, respectively)
```

The block lives in the shared 24 KB SRAM cache-globals region, not in PSRAM.
At each launch/cache hit, the initial image stored in the `FK_APP` extent's
data sector is copied into the block (and `.bss` zeroed), so every run starts
fresh. The heap (4 KB) and stack (8 KB) are a separate SRAM pool block, not
inside this block.

## 6.6 What lives where (summary table)

| Data | Lives in | Address / location | Read/write |
|---|---|---|---|
| `prov-arm.lib`, `cons-arm.lib`, `pc-prov-cons-arm.elf` source files | SD card FAT32 Partition 1 root | file names as above | read by `exec`; rewritten at boot for seeded files |
| Raw `.lib` copies | QSPI flash app store | `FK_LIBFILE` extents (`0x10308000+` example), header + file bytes | read-only XIP / flash writer; CRC checked each `exec` |
| Linked code + `.rodata` (cons, prov, app) | QSPI flash app store | `FK_APP` extent code sector(s) at `0x1030D000+` example | XIP execution, never copied to RAM |
| Initial globals template | QSPI flash app store | `FK_APP` extent `data_off` sector | copied to SRAM at each start/cache hit |
| Live globals (`lib_hdr_t`, `__unix_sys`, `s_fail`) | SRAM cache-globals region | 24 KB region block (~0.5 KB here) | direct SRAM access during run |
| Heap + stack | SRAM process pool | 160 KB ARM / 128 KB RV pool block (4 KB heap + 8 KB stack here) | direct SRAM access; freed at exit |
| `flash_dir_ent` directory | QSPI flash app store head | 2 × 16 KB at `0x10300000` / `0x10304000` | alternating copy written on each change |
| Seed bytes `g_seed_apps[]` | QSPI flash kernel image | inside `0x10000000`–image end | read-only; written to SD at boot |
| `lib_hdr_t`, `unix_api_t`, `unix_args_t` | definitions in headers; live copies in SRAM/kernel | `guest_bridge.h`, `unix_abi.h` | — |

## 6.7 Which addresses are fixed vs chosen at run time

| Address | Fixed or chosen? | Notes |
|---|---|---|
| `0x10000000` flash base, `0x10300000` app store base, `0x10308000` extent base | fixed by `os_config.json` / `main.cpp` constants | `kFlashExtentBase = 2 * kFlashDirBytes` |
| `0x102F0000` `rv_sup_xip` | fixed by linker script/guest bridge | 64 KB slot |
| `0x61B00000`–`0x61EFFFFF` fixed shared library window | fixed by `posix.h` | unused by this example |
| exact `FK_LIBFILE` / `FK_APP` extents | **chosen at `exec`** | first-fit in extent area, 4 KB aligned; changes with existing cache entries/eviction |
| `code_run` = `0x10300000 + extent + 0x1000` | chosen with extent | functions are linked at this address at first exec |
| exact SRAM `s_sram_cdata_storage` address | **link-time** depending on kernel build | 24 KB region; block offset allocated at exec (encoded `data_blk` = offset+1) |
| globals block address | **chosen at `exec`** | first-fit free block in the 24 KB region; freed when cache entry evicted |
| stack/heap block addresses | **chosen at `exec`** | from SRAM pool (160 KB ARM / 128 KB RV); stack at block top |
| stack top (`0x20080000`), `rv_sup` (`0x2007C000`), `arm_sup` (`0x2007A000`), mailbox (`0x2007F000`) | fixed by layout/headers | top 16 KB of SRAM reserved for supervisors/mailbox/kernel stack |

---

# 7. Running it: from `app_entry` to the console and back

![Relocations and the runtime call path](figures/lib_app_example/04_runtime_call.svg){width=100%}

1. **Launch.** `proc_launch()` starts a native µOS++ thread for the app on
   Core 0 or 1 (`AFF=0+1`, unpinned). Its trampoline runs
   `lib_run_init()` (no library constructors), then `elf_run_init()` (no app
   constructors), then calls `app_call(p, code_base + entry_off, api, arg)`.
2. **`app_entry` (libunix `crt0.c`).**
   `__attribute__((section(".text.app_entry"))) app_entry(sys, arg)` writes
   `__unix_sys = sys` (the app's SRAM word) and casts `arg` to
   `unix_args_t*` (built by `proc_launch` in the process descriptor), then
   calls `main(argc, argv)`.
3. **`main` (`pc.c`).** Prints the banner and calls `cons_call(5)`. On ARM the
   call goes through the patched `R_ARM_ABS32` literal; on RISC-V through the
   patched `R_RISCV_CALL_PLT` `auipc`/`jalr` pair. Both target `cons_call`'s
   byte in the same `FK_APP` code sector (flash XIP).
4. **`cons_call` (`libcons.c`).** Calls `prov_value(5)` via its patched
   `R_ARM_ABS32` (ARM) / `R_RISCV_CALL_PLT` (RISC-V) target, adds 1 and
   returns `106`.
5. **`prov_value` (`libprov.c`).** Returns `5 + 100 = 105`; no data accesses,
   no relocations needed after its call target was patched.
6. **`check()` / `printf()`.** libunix's `printf` formats into a stack/heap
   buffer and routes output through the `unix_api_t` function pointers stored
   at `__unix_sys` (`g_unix_api` in the kernel image). The OS's native syscall
   path writes to the process's virtual terminal channel, which the shell
   forwards to UART0. The output is exactly the three lines shown in §1.
7. **Exit.** `main` returns `0`; `app_call` returns to the thread trampoline.
   `elf_run_fini()` then `lib_run_fini()` run destructors (none). The process
   ends, its SRAM pool block (heap + stack) and TLB space are freed, and its
   cached globals block stays with the `FK_APP` entry for the next run.
8. **Next `exec`.** `cache_lookup()` finds the `FK_APP` entry (name/size/CRC/
   build/slot/key match, `libfiles_same()` confirms `cons-arm.lib` and
   `prov-arm.lib` CRCs still match the card), `cache_start()` copies the
   saved data template from flash to a free SRAM globals block, zeroes the
   `.bss` part, `cache_setup()` re-fills `lib_hdr_t` and `__unix_sys`, and
   the app starts immediately. No `lib_scan`, no `libfile_get`, no
   `scl::reloc` load, no flash write.

---

# 8. What if a second app uses the same libraries?

Suppose a second test app `pc2-arm.elf` also imports `cons_call` (and therefore
`cons` imports `prov`). There are **three different levels of sharing** in the
Pico 2 store, and it is important not to confuse them:

| Level | Stored as | Shared by all apps? | What a new app costs |
|---|---|---|---|
| 1. Raw `.lib` file bytes | `FK_LIBFILE` (one per name/size/CRC/ISA) | **Yes**, the card's `.lib` copy is cached once | no new raw copy if the file is unchanged; only pinned and read from flash XIP |
| 2. Linked library code, **unmarked** (`prov`, `cons` as they are) | inside each app's `FK_APP` extent | **No**, every app gets its own linked copy | `scl::reloc` streams `cons` + `prov` again into the new app's `FK_APP` extent |
| 3. Linked library code, **`.unix_share` marked** | one global `FK_LIBSHARE` unit per ISA | **Yes**, one code copy for every app | new app only links its own code and records a reference to the unit |

## 8.1 A second app with the unmarked `prov`/`cons` (what happens today)

When `exec pc2-arm.elf` runs for the first time:

1. **Raw libraries are reused, not copied again.** `lib_scan()` finds
   `cons-arm.lib` and `prov-arm.lib` from `pc2`'s symbols as usual.
   `libfile_get()` checks the existing `FK_LIBFILE` entries: the size and CRC32
   computed from the card match, so it just pins the two existing flash copies
   and returns their XIP pointers. No `copying ... to the app store` line and no
   new `FK_LIBFILE` extent appear.
2. **The linked code is rebuilt for `pc2`.** Both libraries are unmarked and
   the Pico 2 has no PSRAM, so the no-PSRAM rule still marks them app-linked.
   `cache_build()` measures `cons-arm.lib`, `prov-arm.lib` and `pc2` together,
   allocates a **new `FK_APP` extent**, and `scl::reloc` streams and relocates
   copies of `cons`/`prov` code into that extent alongside `pc2`'s code. A fresh
   globals block with its own `lib_hdr_t` is allocated in the 24 KB SRAM cache.
3. **The new app's header records the two `FK_LIBFILE` CRCs.** The `FK_APP`
   entry has `libfiles[2] = { cons-arm.lib, 552, crc }, { prov-arm.lib, 444, crc }`
   and `nunits = 0`.

The resulting flash store looks like this:

```text
FK_LIBFILE  cons-arm.lib        (raw bytes, shared by pc and pc2)
FK_LIBFILE  prov-arm.lib        (raw bytes, shared by pc and pc2)
FK_APP      pc-prov-cons-arm.elf     -> linked cons + prov + pc   code
FK_APP      pc2-...-arm.elf          -> linked cons + prov + pc2  code
```

So for ordinary libraries the **raw `.lib` is not duplicated**, but the
**linked library code is duplicated per app**. Later `exec pc2...` runs are
cache hits on `pc2`'s `FK_APP` entry and do not relink. If `cons-arm.lib` or
`prov-arm.lib` changes on the card, its CRC changes, `libfiles_same()` fails
for both cached apps, and each app is relinked into its own `FK_APP` extent on
its next `exec`.

This is the normal no-PSRAM trade-off: app-linked libraries need no Soft-MMU
traps for their globals and are simple, but if a **large** library is used by
many apps, its code size is paid in every `FK_APP` extent (the Pico 2 store is
only 1 MB). Two different app files never share one `FK_APP` extent (entries
are keyed by app file name/CRC/build, not by content).

## 8.2 How to avoid the per-app copy: mark the libraries `.unix_share`

For a self-contained library that many apps use, make it a **globally shared
fixed-VA unit**. Put the marker in the library source (one source file of the
library is enough; the linker merges the section into the `.lib`):

```c
/* in libprov.c and libcons.c (both must be marked for both to be shared) */
__attribute__ ((section (".unix_share"), used))
static const char share_marker[] = "unix-smmu-share-1";
```

Rebuild and seed the two `.lib` files again. On the next `exec`:

1. **`lib_scan` classifies the unit as shareable.** `share[]` is true for the
   marked libraries, `app_dep` is false (neither imports from the app), and
   `unit_share[]` stays true because `cons` imports only from marked `prov`.
2. **Each unit is linked once globally (`unit_get` → `FK_LIBSHARE`).** In
   dependency order, `prov` then `cons` are measured and streamed one time into
   their own flash extents:
   - sector 0: `flash_obj_hdr` (`kind = FK_LIBSHARE = 5`, `slot = 0`);
   - following sectors: relocated code + `.rodata` (XIP) and a streamed export
     table `{ hash, address, name_off }` used to resolve later apps;
   - a page-aligned initial data template (minimum one 4 KB page per unit, even
     though `prov`/`cons` have no writable globals).
   A fixed virtual address `share_va` is reserved for each unit in the 4 MB
   fixed window (`0x61B01000+`, page `0x61B00000` is the shared `__unix_sys`
   word). `exec` prints lines like:
   ```text
     linking prov-arm.lib as a shared fixed-VA library in flash (1 KB code, 0 B data at 0x61b01000)
     linking cons-arm.lib as a shared fixed-VA library in flash (1 KB code, 0 B data at 0x61b02000)
   ```
3. **The app links only its own code against the unit export tables.** For
   `pc2`'s `FK_APP`, the `scl::reloc` symbol lookup searches the shared
   `FK_LIBSHARE` units' export tables (`unit_export_find()`), so `cons_call`
   and `prov_value` resolve to the fixed flash addresses of the single shared
   copies. `pc2`'s `FK_APP` extent contains only `pc2`'s own code/rodata and
   globals; its header records `nunits = 2` with the units'
   `{extent, generation}` instead of `libfiles[]` entries.
4. **Every process maps the unit's data privately.** At launch
   `cache_setup()` records the units in `p->shares[]`; `share_map_process()`
   maps each unit's `share_va` range copy-on-write from its flash data template
   (`TLB_MAP_FIXED | TLB_MAP_PRIVATE | TLB_MAP_DIRECT | TLB_MAP_LIB`) and maps
   page `0x61B00000` for `__unix_sys`. All processes execute the same flash
   code bytes, but each gets its own copy-on-write SRAM frame if it writes a
   library global. Unit entries are pinned while any process maps them, so
   eviction/`lib rm` will not remove an in-use shared library.
5. **A second app needs no relink of the libraries at all.** `unit_get()`
   computes the unit key (members, dependencies, `"SHAR"` tag, ISA, build ID)
   and finds the existing `FK_LIBSHARE` entry. `pc3`, `pc4`, ... only link
   their own code; the large library code stays one copy in flash.

With `prov`/`cons` marked, the store becomes:

```text
FK_LIBFILE  prov-arm.lib  -> raw file (still kept for CRC checks/relink)
FK_LIBFILE  cons-arm.lib  -> raw file
FK_LIBSHARE prov-arm.lib@share  -> ONE code copy + export table + data template
FK_LIBSHARE cons-arm.lib@share  -> ONE code copy + export table + data template
FK_APP      pc-prov-cons-arm.elf   -> only pc code + globals, references units
FK_APP      pc2-...-arm.elf        -> only pc2 code + globals, references units
```

It is enough to mark `prov` alone if only `prov` is the large library:
`prov` becomes `FK_LIBSHARE`; unmarked `cons` stays app-linked but links against
`prov`'s shared export table. Mark both if both should have one copy.

## 8.3 The costs and rules of `.unix_share`

- **Writable globals are slower.** Every access to a library's `.data`/`.bss`
  at its fixed VA traps into the Soft-MMU (about 2.1 µs per native trap on a
  Soft-TLB hit; page-in/swap or a Core 1 guest RPC costs more). `prov` and
  `cons` have **no writable data**, so they pay no trap cost in practice; a
  hot stateful library (libc, `printf`, a big C++ object) is better left
  app-linked.
- **Self-contained only.** A library that imports from the app (e.g. `cbk`
  calling `app_cb`) cannot be shared this way; nor can a library whose
  dependency is unmarked/app-linked (the dependent unit falls back to
  app-linked). No `thread_local`/`__thread` (no TLS in the loader).
- **Fixed VA budget.** Each marked unit reserves page-aligned space in the
  4 MB window `0x61B00000`–`0x61EFFFFF` (minimum one 4 KB data page/template)
  and 4 KB sectors in the app store for its header/code/export table/template.
- **Per ISA.** ARM and RISC-V each have their own `FK_LIBSHARE` units; an ARM
  app by default links ARM units, a RISC-V app RISC-V units.
- **Invalidation.** The unit key covers its member files, its dependencies'
  extents/generations, ISA, OS build ID and the `"SHAR"` flavor. Change a
  marked `.lib` and the next `exec` links a new unit; the old unit and the
  cached apps linked against it are dropped by the store's cascade rule.
- **Existing examples in the tree:** `shc` (`libs/shared/shc.c`) and `cppsh`
  (`libs/libcppsh/src/widget.cpp`) carry `.unix_share`; `shp`/`shq` do not.
  `sa` and `sb` both use `shp`, so `shp` is linked into each app's `FK_APP`
  extent; `shx`/`cb`/`sh-cppsh` use `shc`/`cppsh`, which appear once as
  `FK_LIBSHARE` and are mapped per process. See `docs/libraries.md` and
  `docs/shared_libraries_explained.md` for the full fixed-VA design.

---

# 9. App, library and data stores, and the caches around them

The Pico 2 has no PSRAM, so **everything that persists lives in QSPI flash**
(kernel image + app store) or on the microSD card; **what is live lives in
SRAM** (globals, stacks, heaps, VMEM page frames). The OS calls the persistent
flash area the **app store**; it holds cached apps (`FK_APP`), raw library
copies (`FK_LIBFILE`), globally shared library units (`FK_LIBSHARE`) and — on
WeAct only — data files (`FK_DATA`). Around it are several caches, some in
flash, some in SRAM, one in the QSPI controller.

![Flash app store entries and the caches around them](figures/lib_app_example/05_stores_caches.svg){width=100%}

## 9.1 One store, two profiles

| | `pico2` (default) | `weact-rp2350` |
|---|---|---|
| QSPI flash | 4 MB (`0x10000000`–`0x103FFFFF`) | 16 MB (`0x10000000`–`0x10FFFFFF`) |
| Kernel image (default 64 files) | ends `0x100fd9d0` ARM / `0x101106b8` RISC-V; `rv_sup_xip` at `0x102F0000` | ends `0x100fe4d0` ARM / `0x10111228` RISC-V |
| App store (`APP_STORE_BASE`, `APP_STORE_MB`) | **1 MB at `0x10300000`–`0x103FFFFF`** | **12 MB at `0x10400000`–`0x10FFFFFF`** |
| Store contents | `FK_APP`, `FK_LIBFILE`, `FK_LIBSHARE` | same **plus `FK_DATA` flash data files** |
| `flash_data_files` | `0` — disabled (`flash put`, `sys_flash_map`, `sys_flash_mmap*` return failure/NULL) | `1` — enabled |
| Directory | 2 × 16 KB at `+0x00000` / `+0x04000` | same |
| Extents start | `+0x08000` = `0x10308000` | `+0x08000` = `0x10408000` |
| Scratch sector | last 4 KB: `0x103FF000` | last 4 KB: `0x10FFFF000` |
| `flash_cache_globals_kb` | 24 KB SRAM cache-globals region | 24 KB SRAM cache-globals region |
| Max cached apps (`kMaxCachedApps`) | 48 | 48 |

The same code runs both profiles; only the generated `os_config.h` constants
change. `free` on the shell prints the store size, used bytes, free bytes and
the number of cached entries; `flash` lists every entry.

## 9.2 Directory and extent layout (power-cut safe)

The store is a set of **extents** — runs of 4 KB erase sectors — plus a
**directory** of 255 usable entries (entry 0 is the superblock). See §6.1 and
§6.2 for the exact addresses and the 64-byte `flash_dir_ent` fields.

```text
store + 0x00000   directory copy 0 (16 KB = 4 sectors, 256 entries x 64 B)
store + 0x04000   directory copy 1 (16 KB = 4 sectors, alternate commit copy)
store + 0x08000   extents: 4 KB aligned, first-fit gap allocation
                     each extent = sector 0: flash_obj_hdr (magic "OBJ1")
                                    next sectors: code/rodata or data bytes or templates
store + size - 4K scratch sector (writer self-test; never an entry)
```

- **Directory copies.** `entry[0]` is the superblock (`magic = "DIR1"`,
  `kind = 2`, `generation`, and CRC32s of the 4 directory sectors).
  Entries 1..255 have `magic = "ENT1"`, `state = 0xFFFFFFFF` (live) or `0`
  (dropped in place, a 1→0 flash bit change needing no erase), and a CRC32
  over the entry. `dir_load()` at boot validates both copies and picks the one
  whose superblock and sector CRCs are valid and whose generation is highest.
- **Commit.** Every change writes the **alternate** directory copy: sectors
  1–3 first, then sector 0 (superblock with the new 4 sector CRCs) last. A
  power cut at any point leaves the old copy valid; the new copy has no valid
  superblock. A power cut during an extent write leaves no directory entry
  pointing at it, so its sectors are just free space.
- **Stale-entry cleanup.** At boot `flash_store_init(true)` calls
  `store_drop_stale()`, dropping entries whose header cannot be read, whose
  `kind` is unknown, or whose `key_build` (for `FK_APP`/`FK_LIBUNIT`/
  `FK_LIBSHARE`) no longer matches the running OS image's `build_id`.
  A clean store triggers no flash write at boot.
- **Extent allocation.** `extent_alloc()` sorts occupied extents and picks the
  lowest 4 KB-aligned gap large enough; `reserved` space ends at the last
  sector (`store size - 4 KB`). `extent_bytes` is stored in the directory entry
  (so `free` can report used/free flash).

## 9.3 App store (`FK_APP`): cached linked apps

A `FK_APP` entry is the **flash cache of a linked app**:

- **Payload sectors:** streamed, relocated code + `.rodata` (executed XIP),
  then the **initial globals template** (`.data` image + zeroed `.bss` layout,
  plus the `lib_hdr_t` area of its libraries if any). §6.1 shows our
  `pc-prov-cons-arm.elf` extent.
- **Object header (`flash_obj_hdr`, sector 0):** `kind = 1`, `isa`
  (40/243), `name`, `file_size`, `file_crc`, `code_off`/`code_bytes`,
  `data_off`/`data_bytes`, `data_blk` (encoded SRAM globals-block offset),
  `entry_off` (`app_entry`), `needs_*` stack/heap/thread-stack,
  `app_init/fini` and `exidx` ranges, `unix_sys_off`, `has_lib_hdr`,
  `nlibs`/`libs[]` (library `.init_array`/`.fini_array`),
  `nlibfiles`/`libfiles[]` (app-linked `.lib` names, sizes, CRCs),
  `slot` (0 on no-PSRAM: usable from any process slot), `nunits`/`units[]`
  (`FK_LIBSHARE`/`FK_LIBUNIT` extent+generation references) and `crc`.
- **Directory key:** name hash, file size, file CRC32, ISA, `build_id`
  (OS image hash), `reserved[0]` (slot+1 or 0), `reserved[1]` (`exec -l`
  library-choice key). The entry's `generation` orders eviction.
- **Globals block:** the linked code/data was relocated for a specific SRAM
  address in the 24 KB cache-globals region; the block offset is encoded in
  `data_blk` (`offset + 1`, since 0 means none). The block is **not** part of
  the flash extent's live state: at every `cache_start()` the template is
  copied from flash into the reserved SRAM block and the `.bss` rest is zeroed,
  then `cache_setup()` patches `lib_hdr_t::sys` and `__unix_sys` for the new
  process. Each run starts with fresh globals.

**Lookup (`cache_lookup`)** is a hit only if all of these hold:

1. an entry is `FK_APP`, valid, same ISA, same name hash, same file size and
   app CRC32, same `build_id` and same `exec -l` key;
2. its globals block is still reserved in SRAM (`s_blk_owned[i]`) and its
   extent is **not currently running** (`extent_running(e)` — a second
   concurrent `exec` of the same app gets a fresh copy instead of sharing the
   globals block);
3. every recorded `libfiles[]` on the card still has the same size and CRC32
   (`libfiles_same()` recomputes CRCs from FAT);
4. every referenced unit in `units[]` still exists in the store with the same
   `{extent, generation}` and its own member files are unchanged.

**Miss (`cache_build`)** runs the flow in §5: `lib_scan` → `libfile_get` /
`unit_get` → measure → `scl::reloc` streams code into a new extent → copy
data into a fresh SRAM globals block → write header/template → commit the
directory entry. If an old non-running entry for the same app exists,
`cache_same_name()` drops it in the same directory write (a changed file,
changed libraries/build, or changed `-l` key replaces the old copy).

**Invalidation triggers:** app file content (CRC32/size), any linked `.lib`
change (CRC32/size recorded in `libfiles[]`), shared unit change (new unit
generation), OS image rebuild (`build_id` differs), `exec -l` selector change
(new `reserved[1]` key), explicit `lib rm` or `flash rm`/`flash clear`.
`g_cache_hits` / `g_cache_misses` are printed by `flash` (`cache hits N /
misses M`).

**48-app cap and boot reservation:** each cached app needs one SRAM globals
block in the 24 KB region. At boot `flash_store_init()` counts live `FK_APP`
entries; if more than `kMaxCachedApps` (48) exist, it sets `s_cache_disabled`
(no exec caching and no boot-time flash writes) until `flash clear` or
`flash rm` reduces the set. Otherwise it reserves each cached app's block at
its recorded `data_blk` address (`blk_take_at`) so cached code's linked SRAM
addresses remain valid across reboots.

## 9.4 Library stores: `FK_LIBFILE`, `FK_LIBSHARE`, `FK_LIBUNIT`

| Kind | Created by | Key | Payload / sharing | Used on this board? |
|---|---|---|---|---|
| `FK_LIBFILE = 4` | first `exec` that looks at a card `.lib` (`libfile_get`) | name + size + CRC32; `key_build = 0` (build-independent) | raw `.lib` ELF bytes unchanged from the card, 4 KB header + 4 KB-aligned file sectors; one copy reused by every app of that ISA | **yes**, both pico2 and WeAct |
| `FK_LIBSHARE = 5` | first `exec` of a self-contained `.unix_share` library (`unit_get` with `is_share`) | member files (name/size/CRC), imported units (extent/generation), `"SHAR"` tag, ISA, `build_id` | one globally shared unit: streamed code + `.rodata` + sorted unwind table, streamed export table, page-aligned initial data template; fixed `share_va` in the 4 MB fixed window; per-process CoW data mapping | **yes** (e.g. `shc`, `cppsh`; not `prov`/`cons`) |
| `FK_LIBUNIT = 3` | PSRAM builds only (`unit_get` with `is_share = false`) | member files, imported units, slot, `build_id` | per-slot linked library/cycle unit; code in flash, globals in the slot's PSRAM library window (`win_off`) | **no** — never created on no-PSRAM profiles |

Details:

- **`FK_LIBFILE` cache.** The raw card file is copied in 512-byte FAT reads
  into a 4 KB staging sector, written to flash, and its CRC32 is verified from
  flash. At every `exec` that needs it, `libfile_get()` computes size+CRC32
  from the card; matching entry → reuse (pinned for the exec); changed file →
  new copy and the old entry is dropped in the same directory write. Since
  `key_build` is 0 it survives OS reflashes. This is the level shared by every
  app even when the linked code in `FK_APP` is per-app (see §8.1).
- **`FK_LIBSHARE` cache.** Linked once per ISA by `unit_get()`; its extent
  holds streamed code, then a sector-aligned export table
  (`{hash, address, name_off}` × `nexports` followed by names), then the data
  template. `share_va` is allocated page-aligned upward from `0x61B01000`
  inside `0x61B00000`–`0x61EFFFFF`; page `0x61B00000` is the fixed
  `__unix_sys` word. New apps record the unit by `{extent, generation}` in
  `FK_APP.units[]` and resolve imports from its export table instead of
  embedding a copy. Units are pinned while any process maps them
  (`share_busy()`), and dropping/evicting one uses `store_drop_cascade()`.
- **Dependencies and cascade.** An app's `FK_APP` header points to both
  `libfiles[]` (app-linked libraries) and `units[]` (shared units). If a unit
  is dropped, removed with `lib rm`, or replaced by a new generation, every
  entry whose `units[]` references it is dropped in the same directory write
  (`store_drop_cascade`) — unless one of them is currently running/pinned, in
  which case the drop is refused (for eviction) or skipped/reported as in use
  (for `lib rm`). The raw `FK_LIBFILE` is independent of builds and is only
  dropped by `lib rm`, eviction, or CRC replacement.

## 9.5 Data store: `FK_DATA` flash files and the VMEM data path

There are **two different "data" mechanisms**; do not confuse them:

### 9.5.1 Immutable flash data files (`FK_DATA`) — WeAct enabled, Pico 2 disabled

- `flash put FILE [NAME]` (shell) reads the entire FAT32 file into one free
  block (SRAM pool; the file must fit the largest free block, so it is meant
  for modest read-only blobs, not multi-MB data) and writes an extent:
  - sector 0: `flash_obj_hdr` with `kind = FK_DATA`, `name`, `file_size`,
    `file_crc`, `build_id`, `data_off = 0x1000`, `data_bytes = size`;
  - sector 1+: the raw file bytes, 4 KB aligned.
  The directory entry is `FK_DATA` with key size+CRC; storing the same name
  again drops the old entry first (it refuses if that extent is running).
- Apps read a data file through three syscalls in `unix_api_t`:

  ```c
  const void* sys_flash_map (const char* name, uint32_t* size);    /* XIP pointer   */
  void*       sys_flash_mmap (const char* name, uint32_t* size);   /* read-only view */
  void*       sys_flash_mmap_rw (const char* name, uint32_t* size);/* writable CoW  */
  ```

  - `sys_flash_map`: returns the **address of the bytes in flash** (XIP).
    Read in place at flash speed, no copy, no page tables. `size` gets the
    file length. Best for large read-only constants.
  - `sys_flash_mmap`: creates a private **read-only VRAM view** in the app's
    32 MB window (`mmap` of `TLB_MAP_PRIVATE | TLB_MAP_DIRECT | TLB_MAP_GUARD`
    backed by the flash address). Pages are copied lazily from flash into SRAM
    4 KB frames on first access; clean pages are dropped free on eviction
    (never written to swap). Free with `munmap`.
  - `sys_flash_mmap_rw`: same, but writable (copy-on-write): a written page
    becomes the process's own dirty frame and follows the normal swap path
    (SD Partition 2); the flash file **never changes**.
  All three return `NULL` if the file is missing (or if
  `flash_data_files = 0`), and all work for native apps and Core 1 guests
  (`fmap-arm.elf` / `fmap-riscv.elf` test them with `FMAP.DAT`, 10,000 B).
- **On Pico 2 (`flash_data_files = 0`)** the `FK_DATA` path is disabled:
  `flash put` prints `flash put: data files are disabled in this profile
  (flash_data_files=0)`, `sys_flash_map` / `sys_flash_mmap*` return `NULL`,
  and no `FK_DATA` entry is created. The syscall slots remain in the API for
  compatibility. Use the **VMEM** path below or SD files on Pico 2 instead.
- **Eviction:** `FK_DATA` entries are **never auto-evicted** by
  `extent_alloc()` or `cache_evict_one()` (those only drop apps, raw `.lib`
  copies, and units). Remove a data file explicitly with `flash rm NAME` or
  `flash clear`. If the store is full of data files with nothing evictable,
  `flash put` reports `flash put: the app store is full`.

### 9.5.2 Writable big data: VMEM (both boards)

The 32 MB VRAM window (`0x60000000`–`0x61FFFFFF`) is **not** in flash and not
in the app store. An app allocates VMEM (`mmap`/`sys_vmalloc`) and gets
virtual pages backed by **4 KB SRAM frames** from the shared arena. Clean pages
can be dropped freely; dirty pages evict to the optional raw **SD Partition 2
swap** (if the card has one) or stay resident while frames are available.
`sys_vread`/`sys_vwrite` copy blocks between SRAM and VMEM. This is the path
for large writable datasets (e.g. `bigcpp`'s 2 MB buffer); the app store only
holds code, library units, and (on WeAct) immutable data files.

## 9.6 The caches at a glance

| Cache | Location | Holds | Size / limit | Filled when | Invalidated / cleared |
|---|---|---|---|---|---|
| **Flash app cache** | QSPI flash app store, `FK_APP` extents | linked app code+rodata (XIP) and initial globals template | until store full; max **48** cached app entries (SRAM blocks) | first `exec` miss (`cache_build`), persisted across reboots | app/lib/unit CRC or OS `build_id`/`-l` change; eviction; `lib rm`, `flash rm`, `flash clear` |
| **Raw library cache** | QSPI flash app store, `FK_LIBFILE` extents | card `.lib` bytes unchanged | one per `.lib` file/ISA; evictable | first `exec` that needs the file (`libfile_get`) | card file CRC change (old copy replaced); eviction; `lib rm` |
| **Shared library cache** | QSPI flash app store, `FK_LIBSHARE` extents | linked code, export table, data template; fixed VA | one per marked unit/ISA; pinned while any process maps it | first `exec` of a `.unix_share` library (`unit_get`) | member/dependency/build change (cascade); eviction; `lib rm` |
| **Data-file store** | QSPI flash app store, `FK_DATA` extents (WeAct only) | immutable file bytes | full file + 4 KB header; not auto-evicted | `flash put FILE [NAME]` | `flash rm` / `flash clear` (overwrite same name replaces) |
| **SRAM cache globals** | 24 KB SRAM region (`s_sram_cdata_storage`) | each cached `FK_APP`'s live `lib_hdr_t` + `.data`/`.bss` block | 48 blocks max; block offsets encoded as `data_blk = offset+1` | template copied from flash extent at each launch / cache hit; `.bss` zeroed | app exit keeps block for cache; eviction / `lib rm` / `flash rm` frees it; reboot contents reset, blocks re-reserved at boot |
| **VMEM page cache** | Soft-MMU **4 KB SRAM frames** (56 Pico 2 ARM / 48 RISC-V idle; adaptive with pool/64 KB floor) | pages of VMEM / SHM / `sys_flash_mmap*` views | frames from shared arena; dirty pages — SD swap Partition 2 | first access traps into Soft-MMU, allocates frame | clean direct pages dropped free; dirty pages swapped out; `munmap` / process exit frees |
| **XIP cache (hardware)** | RP2350 QSPI XIP cache, 16 KB | recently fetched flash code/rodata cache lines | fixed hardware | transparent on every XIP fetch | transparent; OS flushes/invalidates or parks Core 1 around flash sector writes |
| **Card files (FAT32)** | microSD Partition 1 | source-of-truth apps/libs/data seeded or copied | card capacity | seeding at boot / `--push` / card reader | user edits; not a cache |

Only the first four rows are "stores/caches" managed through the app-store
directory; SRAM cache globals and Soft-MMU frames are volatile runtime caches
that use ordinary block/frame allocators. The FAT32 card is the backing store
`exec` compares against.

## 9.7 Eviction, removal and consistency

- **Extent full (`extent_alloc`).** It retries in this order: oldest idle
  `FK_APP` (smallest `generation`, not running) → `libfile_evict_one()` oldest
  idle `FK_LIBFILE` → `unit_evict_one()` oldest idle `FK_LIBUNIT`/
  `FK_LIBSHARE` via `store_drop_cascade()`. If none can go, allocation fails
  (`exec` refuses the app / `flash put` says store full). `FK_DATA` is not
  auto-evicted.
- **Directory full (`dir_has_free` false).** Before adding an entry the code
  drops the oldest idle `FK_APP`, then `FK_LIBFILE`, then a unit via cascade,
  in the same directory commit if possible.
- **Never evicted:** entries in use (`extent_running` = a running process has
  that extent), `slot_busy` per-slot units, `FK_LIBSHARE` with `share_busy`
  (a live process maps its data VA), and any extent pinned by the current
  `exec` (`s_pin[]`, `unit_pinned`). When a new entry replaces an old one of
  the same name/config, the old is dropped in the same commit
  (`cache_same_name` / `old_idx` in `libfile_get`/`unit_get`).
- **Cascade drop (`store_drop_cascade`).** Given a unit or app index, it
  finds every `FK_APP`/`FK_LIBUNIT`/`FK_LIBSHARE` whose header `units[]`
  references the dropped `{extent, generation}`, recursively, and writes all
  drops in **one** directory commit. If any of them is running/pinned/mapped,
  it returns false and drops nothing. App globals blocks are freed after the
  commit.
- **Manual commands** (all operate on store entries; the FAT32 card file is
  untouched unless you use `rm`):
  - `lib ls` — card `.lib` files and how many store entries reference each,
    shared units in flash (slot/global VA, code KB, export count, member
    files), cached apps and their linked libraries.
  - `lib rm NAME...` — drop every store entry that holds `NAME` (apps linked
    with it, its shared units via cascade) and its `FK_LIBFILE` copy; refuses
    or skips in-use entries and reports `(some in use: kept)`. Next `exec`
    copies/links it again from the card.
  - `flash` / `flash ls` — list all entries: `app`, `lib` (per-slot unit),
    `shar` (fixed-VA unit), `file`, `data`, with size, extent address/KB,
    globals/VA/slot, plus `cache hits/misses` and XIP-off freeze stats.
  - `flash rm NAME` — drop one entry by name (data file, cached app, etc.);
    refuses if running. Resets `s_cache_disabled`.
  - `flash clear` — drop all entries not currently running; resets
    `s_cache_disabled`.
  - `flash check` — verify store consistency (entry CRCs, headers, extent
    ranges, data CRCs, no overlapping extents, fixed-VA layout);
    `flash pctest` simulates a power cut at every flash operation of `flash
    put`/`flash rm`; `flash evtest` fills the store to test extent eviction;
    `flash test` checks the scratch sector erase/program/readback.
- **`free` output** shows the live budget: SRAM `Proc Pool`, `VRAM Win`,
  flash `Flash` (kernel image and free gap to the app store), and `App Store`
  (size, used KB, free KB, flash address range, cached entries).

---

# 10. Building and linking the same example on host Linux

Every app and library in this tree is also **built and run natively on Linux**
by the host portability gate (`tests/rp2350-unix-mixt/host/`). For this
example the three C sources compile unchanged: `libprov.so` and `libcons.so`
are ordinary Linux shared objects, and `pc` is an ordinary Linux executable
linked against them. This is the fastest way to check the C logic, the
`check.h` expected values and the library link order before cross-building for
the RP2350.

It is a **portability and logic test, not an RV32/Cortex-M emulator**: there
is no `scl::reloc`, no `.lib` file, no flash app store, no FAT32 seeding, no
Soft-MMU and no Core 1 guest supervisor on the host. Host glibc's dynamic
loader (`ld-linux`) does the shared-library work instead.

## 10.1 Host files and outputs

| Item | Path |
|---|---|
| host build rules | `tests/rp2350-unix-mixt/host/Makefile` |
| Linux compatibility shim | `tests/rp2350-unix-mixt/host/unix_host.h` |
| host test runner | `tests/rp2350-unix-mixt/host/run_host_tests.py` |
| host docs | `tests/rp2350-unix-mixt/host/README.md` |
| prov shared library | `build/host/lib/libprov.so` |
| cons shared library | `build/host/lib/libcons.so` |
| test app | `build/host/bin/pc` |
| run directory (temp files) | `build/host/run/` |

`make -C tests/rp2350-unix-mixt/host` builds all host apps and `.so` fixtures
into `build/host/{bin,lib,obj}`; `make -C tests/rp2350-unix-mixt/host clean`
removes `build/host`.

## 10.2 Source portability: what the same files include on Linux

- `libprov.c` and `libcons.c` are pure C with no headers other than their own
  declarations; they need no `#ifdef`.
- `pc.c` includes `check.h`, and `check.h` chooses the platform header:

  ```c
  #ifdef __linux__
  #include "../host/unix_host.h"   /* host shim: printf, mmap, threads, ... */
  #else
  #include "unix.h"                /* board: libunix (crt0 + syscalls)      */
  #endif
  #include <stdint.h>
  ```

- On the board `printf` comes from libunix and ultimately calls the OS through
  `__unix_sys`; on Linux `printf` is the normal libc `stdio.h` function.
  `unix_host.h` provides the rest of the libunix surface used by the fixtures:
  `UNIX_APP_NEEDS(...)` expands to nothing, `mmap` treats `MAP_FIXED` as a
  hint, `sys_thread_create/join` use pthreads, SHM uses `/dev/shm/unixmixt_*`,
  `sys_should_stop` uses `SIGINT`/`SIGTERM`, and `sys_flash_map` /
  `sys_flash_mmap*` read ordinary files from the current directory.
- Rules for new app/library code: guard UnixLite-only includes with
  `#ifdef __linux__` and include `unix_host.h` in the host branch; guard
  shared headers that pull in `unix_abi.h`; wrap `UNIX_APP_NEEDS` in
  `#ifndef __linux__` (or rely on the host empty macro); keep all algorithm and
  `check()` expected values identical on both sides; put target-only address
  assertions in a small `#ifdef __linux__` block (for example `shx.c`'s
  fixed-VA check does not apply on Linux).
- The `.unix_share` marker (used by `shc`/`cppsh`) is simply an unknown ELF
  section to Linux `ld.so`; it is harmless and ignored.

## 10.3 The host Makefile rules for these three files

From `tests/rp2350-unix-mixt/host/Makefile`:

```make
ROOT      := $(abspath ../../..)
BUILD     ?= $(ROOT)/build/host
BIN       := $(BUILD)/bin
LIB       := $(BUILD)/lib
CC        ?= gcc
CFLAGS    ?= -O2 -std=gnu11 -Wall -Wextra -pthread
HOST_RPATH := -Wl,-rpath,$(LIB) -Wl,--no-as-needed
M         := $(ROOT)/tests/rp2350-unix-mixt
LIBS      := $(M)/libs

$(LIB)/libprov.so: $(LIBS)/libprov/libprov.c | $(LIB)
	$(CC) $(CFLAGS) -fPIC -shared -I$(LIBS)/libprov $< -o $@

$(LIB)/libcons.so: $(LIBS)/libcons/libcons.c | $(LIB)
	$(CC) $(CFLAGS) -fPIC -shared -I$(LIBS)/libcons $< -o $@

$(BIN)/pc: $(LIBS)/pc.c $(LIBS)/check.h $(M)/host/unix_host.h \
  $(LIB)/libcons.so $(LIB)/libprov.so | $(BIN)
	$(CC) $(CFLAGS) -I$(LIBS) $(LDFLAGS) $(LIBS)/pc.c -L$(LIB) $(HOST_RPATH) \
	  -lcons -lprov $(LDLIBS) -o $@
```

Expanded on a Linux workspace (the Makefile uses the absolute
`$(ROOT)/build/host/lib` inside `-rpath`):

```sh
# Library libprov.so (ELF shared object, -fPIC -shared, no crt0, no libunix)
gcc -O2 -std=gnu11 -Wall -Wextra -pthread -fPIC -shared \
  -I tests/rp2350-unix-mixt/libs/libprov \
  tests/rp2350-unix-mixt/libs/libprov/libprov.c \
  -o build/host/lib/libprov.so

# Library libcons.so (same; prov_value stays undefined in the .so)
gcc -O2 -std=gnu11 -Wall -Wextra -pthread -fPIC -shared \
  -I tests/rp2350-unix-mixt/libs/libcons \
  tests/rp2350-unix-mixt/libs/libcons/libcons.c \
  -o build/host/lib/libcons.so

# App pc (normal PIE executable; links both .so files with rpath)
gcc -O2 -std=gnu11 -Wall -Wextra -pthread \
  -I tests/rp2350-unix-mixt/libs \
  tests/rp2350-unix-mixt/libs/pc.c \
  -L build/host/lib \
  -Wl,-rpath,$PWD/build/host/lib -Wl,--no-as-needed \
  -lcons -lprov \
  -o build/host/bin/pc
```

Host flags versus the Pico 2 target flags:

| Host flag / choice | Target equivalent | Why it differs |
|---|---|---|
| `gcc`/`g++` (host arch, e.g. x86-64) | `xpacks/.bin/arm-none-eabi-gcc` / `riscv-none-elf-gcc` | host runs code directly; target builds both ISAs |
| `-O2` | `-Os` | host optimises for speed; target optimises for small flash files |
| no `-ffreestanding -nostdlib` | `-ffreestanding -nostdlib` | host uses normal glibc startup + libc; target uses libunix + libgcc and no hosted libc |
| no `crt0` | crt0 first for apps | host `_start` from libc calls `main`; target `crt0` defines `app_entry` for `exec` |
| `-fPIC -shared` | `-fno-pic -r` + `app_elf.ld` | host produces ELF64 `ET_DYN` `.so` with GOT/PLT; target produces relocatable `ET_REL` `.lib`/`.elf` linked by `scl::reloc` |
| `-I libprov` etc. | `-I libunix -I ...` | include paths only |
| no `.so` dependency inside `libcons.so`; app links `-lcons -lprov` | no `-l` at app build; `lib_scan()` finds `cons` → `prov` from symbols on SD | glibc linker needs the app to name both shared objects at link time (and keep them in `DT_NEEDED`), while the board loader does symbol closure at `exec` |
| `-Wl,-rpath,$LIB` | no RPATH; target loader uses fixed flash addresses | glibc must locate `libcons.so`/`libprov.so` at run time |
| `-Wl,--no-as-needed` | n/a | forces both `-lcons` and `-lprov` into `DT_NEEDED` even though `pc` only calls `cons_call` directly |
| no `--localize-symbols` | `objcopy --localize-symbols=loc-*.txt` | host `.so` does not link private copies of libunix/libgcc into it; it resolves libc dynamically; target localizes those symbols so the `.lib` exports only its own globals |
| `-pthread` | `-pthread` not needed (libunix syscalls) | host shim implements `sys_thread_*` with pthreads |

## 10.4 What the Linux linker and loader actually do

On this Linux workspace the outputs are:

```text
build/host/bin/pc:           ELF 64-bit LSB pie executable, x86-64, dynamically linked
build/host/lib/libprov.so:   ELF 64-bit LSB shared object, x86-64
build/host/lib/libcons.so:   ELF 64-bit LSB shared object, x86-64
```

`readelf -Ws` / `nm -D` on the host libraries:

```text
libprov.so:  T prov_value
libcons.so:  T cons_call
             U prov_value              # left for the dynamic loader
```

Notice `libcons.so` was built **without** `-lprov`; as a shared object it is
allowed to keep `prov_value` undefined. Its own `DT_NEEDED` lists only
`libc.so.6`. The app link names both libraries, and
`readelf -d build/host/bin/pc` shows:

```text
NEEDED   Shared library: [libcons.so]
NEEDED   Shared library: [libprov.so]
NEEDED   Shared library: [libc.so.6]
RUNPATH  Library runpath: [/home/dan/Downloads/PICO2/mmu-pico2/build/host/lib]
```

`nm -D build/host/bin/pc` shows `U cons_call` (the app's only direct library
import). `ldd build/host/bin/pc` shows both library paths. At run time:

```text
kernel loads /lib64/ld-linux-x86-64.so.2 (interpreter) -> ld.so maps:
  pc (PIE, ASLR base), libcons.so, libprov.so, libc.so.6
ld.so resolves symbols:
  pc's U cons_call      <- libcons.so's T cons_call
  libcons.so's U prov_value <- libprov.so's T prov_value
ld.so applies GOT/PLT relocations; glibc startup calls main()
main() -> cons_call() -> prov_value() -> 106 -> check() -> return 0
```

Compare with the Pico 2 target in §5–§7:

| Host Linux | Pico 2 target |
|---|---|
| `gcc -fPIC -shared` → `.so` (`ET_DYN`), `pc` PIE (`ET_DYN`) | `gcc -fno-pic -r` → `.lib`/`.elf` (`ET_REL`) |
| link at build time with `-lcons -lprov` | no `-l`; `exec` runs `lib_scan` over card `.lib` symbols at run time |
| glibc `ld.so` relocates GOT/PLT, maps `.so` pages, shares code | `scl::reloc` measures and applies ARM/RISC-V relocations, streams code into a flash `FK_APP` extent |
| shared library writable data is ordinary private CoW pages of the process | app-linked library globals live in the app's SRAM cache-globals block; `.unix_share` units use fixed VA + Soft-MMU CoW |
| no flash store, no FAT32 `exec` cache, no CRC checks | `FK_LIBFILE`/`FK_APP` caches in QSPI flash, directory commits, CRC invalidation, eviction |
| no ARM/RISC-V code generation or guest Core 1 | ARM and RISC-V builds; the other ISA runs as a guest via `arm_sup`/`rv_sup` |

The host `pc` binary is **not** copied to the SD card or loaded by `exec`; it
exists only under `build/host/`.

## 10.5 Build, run and host gate

```sh
# Build all host apps, shared libraries and test apps:
make -C tests/rp2350-unix-mixt/host

# Run this example directly:
./build/host/bin/pc
# pc: prov, cons
#   [PASS] cons cons_call(5) = prov prov_value(5)+1 = 106 (want 106)
# pc: 0 check(s) failed
# exit status: 0

# Run the complete portability gate (build + every host test):
make -C tests/rp2350-unix-mixt/host test
# ...
# [PASS] pc
# ...
# Host tests: 44 passed, 0 failed

# Clean host artifacts:
make -C tests/rp2350-unix-mixt/host clean
```

`run_host_tests.py` includes this app in its library-test loop:

```python
for name in ("myl", "pc", "cyc", "eh", "sh", "sa", "sb", "cb", "shx", "nl"):
    record(run(bin_dir, run_dir, name, expect_rc=0,
               markers=("0 check(s) failed",)))
```

so the gate checks `pc` exits with `0`, prints `0 check(s) failed`, and has no
`[FAIL]` lines. Other fixtures add host-only link details: `cb` is linked with
`-rdynamic` so `libcbk.so` can resolve `app_cb`/`app_tag` from the executable,
and `shx.c` skips its target fixed-VA address assertion under `#ifdef
__linux__`.

## 10.6 What host testing covers, and what still needs the board

| Covered on host Linux | Only on the Pico 2 board / QEMU-style target |
|---|---|
| C compilation of `libprov.c`, `libcons.c`, `pc.c` with host warnings | ARM Cortex-M33 / RISC-V code generation, ABI, hard-float vs soft-float |
| `prov_value`/`cons_call` results and `check()` expected value 106, exit code 0 | `scl::reloc` `measure_split_set_no_init` / `load_split_set_stream_no_init` |
| include portability (`check.h` uses `unix_host.h` on Linux) | ARM/RISC-V relocations (`R_ARM_ABS32`, `R_ARM_THM_CALL`, `R_RISCV_CALL_PLT`, ...) |
| dynamic linker closure resolution (`-lcons -lprov`, RUNPATH) | `lib_scan` symbol closure from SD card `.lib` files, `FK_LIBFILE` copies |
| normal glibc code sharing (`.text` shared, data private CoW) | flash `FK_APP` extent, SRAM globals block, `lib_hdr_t` and `__unix_sys` patching |
| host shim behavior for libunix calls | cache hit/miss/eviction (`flash`), CRC invalidation, `lib ls`/`lib rm`, data files (`FK_DATA`) |
| — | guest Core 1 run via `arm_sup`/`rv_sup`, Soft-MMU VRAM/SHM, SD swap |

Board tests remain §11 below; host testing is the quick pre-check.

---

# 11. Testing this example (Pico 2)

## 11.1 Host Linux (no board)

```sh
make -C tests/rp2350-unix-mixt/host test
# or just build and run the tiny app:
make -C tests/rp2350-unix-mixt/host
./build/host/bin/pc
# pc: prov, cons
#   [PASS] cons cons_call(5) = prov prov_value(5)+1 = 106 (want 106)
# pc: 0 check(s) failed
```

Host mode builds `libprov.c`/`libcons.c` as `build/host/lib/libprov.so` and
`libcons.so` and links `pc.c` against `-lcons -lprov` with an rpath; this tests
the C logic and `check.h` expectations, not the RP2350 loader.

## 11.2 Board build, flash and run

```sh
# Builds the Pico 2 ARM image with the default 64-file seed set (includes pc/cons/prov):
./shell.sh --board pico2 --root arm

# In the interactive shell (or after --mux):
ls                          # shows prov-arm.lib, cons-arm.lib, pc-prov-cons-arm.elf, ...
exec pc-prov-cons-arm.elf   # first run: copies the two .lib files, caches the FK_APP, runs
wait                        # if run in background; or output appears immediately
exec pc-prov-cons-arm.elf   # second run: cache hit, no "copying"/"caching" lines
lib ls                      # lists library files and the cached app using cons/prov
```

Expected first-run progress lines (before the app output):

```text
  copying cons-arm.lib to the app store (1 KB)
  copying prov-arm.lib to the app store (1 KB)
  caching pc-prov-cons-arm.elf in flash (3 KB code, 1 KB globals)
```

(The exact code/globals KB printed are rounded; the extent sizes are 12 KB ARM
and 16 KB RISC-V as described in §6.1.)

To exercise the RISC-V app on the same ARM root, it runs as a Core 1 guest;
the loader copies `cons-riscv.lib` / `prov-riscv.lib` and caches a 16 KB
`FK_APP`:

```text
exec pc-prov-cons-riscv.elf
```

On the RISC-V root (`./shell.sh --board pico2 --root riscv`) the roles swap:
`pc-prov-cons-riscv.elf` is native on Core 0/1, and
`pc-prov-cons-arm.elf` is a guest on Core 1 (`arm_sup`).

## 11.3 Automated test expectation

`tests/rp2350-unix-mixt/test-shell.py` includes this exact test in its shared
library app list (`app_tests`):

```python
("pc-prov-cons-arm.elf", "cons -> prov library chain (ARM)"),
("pc-prov-cons-riscv.elf", "cons -> prov library chain (RISC-V)"),
```

For each it runs `exec <app>`, waits for
`<app>: 0 check(s) failed`, requires no `[FAIL]`, and counts the pair in the
`--test` / `test-shell.py` shared-library results (14 apps default, including
these two). `./shell.sh --board pico2 --root arm --test` runs `mux.py --test`
then `test-shell.py`; the default 64-file seed has all needed libraries.

---

# 12. Quick troubleshooting and source map

| Symptom | Likely cause / fix |
|---|---|
| `exec: 'pc-prov-cons-arm.elf': unresolved import: prov_value` | `prov-arm.lib` missing from the card root or built for the other ISA (RISC-V vs ARM); copy it or rebuild/seed both ISAs |
| `exec: 'pc-prov-cons-arm.elf': no such ... library` | file name/ISA mismatch; `exec` only looks at `*-arm.lib` for an ARM app, `*-riscv.lib` for RISC-V |
| `exec refused`: `no room in the app store for a copy of '...'` | the 1 MB `pico2` store is full; use `lib rm NAME` or `lib ls` / let eviction drop idle entries; tiny app+libs fit easily |
| Several apps use one large unmarked library and the store fills up | each `FK_APP` carries its own linked copy; mark the self-contained library `.unix_share` so it becomes one global `FK_LIBSHARE` unit (see §8.2), or remove idle apps with `lib rm` |
| `exec: ... is not an .ELF app` / `not an ELF file for neither ARM nor RISC-V` | wrong file copied or wrong extension / corrupt transfer |
| First run prints `copying ...`; second run does not | normal: `FK_LIBFILE` and `FK_APP` cache entries were built on the first run |
| After editing `prov`/`cons`, runner sees old behavior | the card file's CRC changed; `exec` notices, copies it again and rebuilds the `FK_APP` entry (or `rm`/`--push` the new file) |
| `pc-prov-cons-arm.elf` works but `pc-prov-cons-riscv.elf` fails | the RISC-V app/library pair must be seeded too; both ISAs are built by CMake for both roots |
| `flash put: data files are disabled in this profile (flash_data_files=0)` | expected on `pico2`: `FK_DATA` files are enabled only on `weact-rp2350`; use VMEM (`mmap`/`sys_vmalloc`) or SD files on Pico 2 |
| `sys_flash_map` / `sys_flash_mmap*` return `NULL` | no such `FK_DATA` file, or the profile has `flash_data_files=0` (`pico2`), or the file was removed with `flash rm` / `flash clear` |
| `flash put: the app store is full` / cache disabled at boot | the store is full of data files or more than 48 cached apps; free space with `flash rm NAME` / `lib rm NAME` / `flash clear` (FK_DATA entries are never auto-evicted) |
| `flash check` reports bad entry or overlap | store corrupted (or test power-cut injected); `flash clear` resets all non-running entries and re-seeds/caches on next `exec` |
| Host build fails with missing `unix.h` or `UNIX_APP_NEEDS` | include `../host/unix_host.h` under `#ifdef __linux__` in the app/check header and guard target-only code with `#ifndef __linux__` (see §10.2) |
| `./build/host/bin/pc: error while loading shared libraries: libcons.so` | RUNPATH did not include `build/host/lib`; use the Makefile link line (`-Wl,-rpath,$(LIB)`) or set `LD_LIBRARY_PATH=build/host/lib` |
| Guest app on Core 1 prints nothing / stalls | guest syscalls go through the Core 0 `guest-proxy`; ensure the native app isn't starving it and the guest supervisor was loaded (boot self-test) |

**Source map for deeper reading:**

| Topic | Where to look |
|---|---|
| Build rules and seed list | `cmake/guest-apps.cmake` (`app_elf`, `app_lib`, `LIB_C_FIXTURES`, `LIB_TEST_APPS`), `cmake/seed-apps.py` |
| Standalone flags/rules | `tests/rp2350-unix-mixt/elf-app.mk`, `tests/rp2350-unix-mixt/libs/Makefile` |
| App ABI (`app_entry`, `UNIX_APP_NEEDS`, syscalls) | `tests/rp2350-unix-lite/unix_abi.h`, `tests/rp2350-unix-lite/libunix/crt0.c` |
| ELF section layout | `tests/rp2350-unix-lite/apps/app_elf.ld` |
| Loader / flash store / library scanning | `tests/rp2350-unix-lite/main.cpp`: `flash_dir_ent`/`flash_obj_hdr`, `lib_scan`, `libfile_get`, `unit_get`, `cache_build`, `app_link_stream`, `cache_setup`, `proc_spawn_inner`, `proc_launch` |
| `scl::reloc` patches | `patches/SCL-shared-new/` (0006 resolver `ext_first`, 0007 streamed split set) |
| Host-Linux build/link and test gate | `tests/rp2350-unix-mixt/host/Makefile`, `host/unix_host.h`, `host/run_host_tests.py`, `host/README.md` |
| FAT32 / SD card seeding | `tests/rp2350-unix-lite/fat32.cpp`, `main.cpp` boot `fat32_write_file` loop |
| Store directory, extents, eviction, data files | `tests/rp2350-unix-lite/main.cpp`: `dir_load`/`dir_commit`, `extent_alloc`, `cache_evict_one`/`libfile_evict_one`/`unit_evict_one`, `store_drop_cascade`, `flash_store_init`, `flash_put`, `cmd_flash`, `cmd_lib`, `flash_mmap_for`, `sys_flash_map`/`sys_flash_mmap*`; data-file example `tests/rp2350-unix-mixt/fmap/fmap.c` |
| Broader library and store documentation | `docs/libraries.md`, `docs/shared_libraries_explained.md`, `docs/new_app.md`, `docs/psram_flash_apps_design.md` |
