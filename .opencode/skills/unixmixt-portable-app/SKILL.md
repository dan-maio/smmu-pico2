---
name: UnixMixt Portable App and Library Integration
description: Add or modify UnixMixt shell apps, shared libraries (.lib) and app_lib integration for RP2350 Pico 2 / WeAct while keeping the same C/C++ source portable to hosted Linux. Covers app ABI, UNIX_APP_NEEDS, guest single-thread fallback, RPC/VRAM portability shims, CMake guest-apps.cmake wiring, standalone Makefiles, seeding, verification and docs. Use whenever creating a new app, library, app_lib rule or portable solver in this repository.
---

# UnixMixt Portable App and Library Integration

Companion project skill: `pico2-unixmixt-dev` (repository build/profile/board
rules). Read that too for build addresses, profiles and commit bookkeeping.

## 1. Read first

- `docs/new_app.md` — app ABI, `.unix_needs`, examples, Linux portability
  section §13.1/§13.2, troubleshooting.
- `docs/libraries.md` — shared library build, symbol rules, linking and
  guest/native runtime.
- `docs/code_organization_and_build.md` — `cmake/guest-apps.cmake` targets
  and generated seed files.
- Skill references in this directory:
  - `references/portable-shim-reference.md` — copyable C/C++ Linux/UnixLite
    platform shims, barrier, worker fallback and progress examples.
  - `references/app-lib-cmake-checklist.md` — `cmake/guest-apps.cmake`
    wiring, standalone Makefile templates for apps/libraries and checks.
  - `references/libunix-and-abi.md` — complete libunix function list,
    syscall semantics/limits, `.unix_needs` defaults/fields, runtime imports
    and library link matrix.
- Reference examples:
  - portable C: `tests/rp2350-unix-mixt/solver/smp_mat_clean.c`
  - portable C++: `tests/rp2350-unix-mixt/solver/smp_mat_cpp.cpp`
  - shared header guard: `tests/rp2350-unix-mixt/solver/mat_common.h`
  - library fixtures + test apps: `tests/rp2350-unix-mixt/libs/`
  - standalone app Makefile template: `tests/rp2350-unix-mixt/elf-app.mk`
  - CMake wiring: `cmake/guest-apps.cmake`
  - shell tests: `tests/rp2350-unix-mixt/test-shell.py`,
    `tests/rp2350-unix-mixt/mux.py`

## 2. App rules (both ISAs, native and guest)

1. **Entry and ABI:** an app has `int main(int argc, char** argv)` and is
   built with libunix (`#include "unix.h"`), `crt0`, libunix and libgcc
   into one **relocatable ELF (`-r`)** via `app_elf.ld` and the flags in
   `cmake/guest-apps.cmake` (`app_elf`) or `tests/rp2350-unix-mixt/elf-app.mk`.
   Do not add a custom linker script/startup unless intentionally extending
   the loader.
2. **No hosted libc/newlib** on Board builds: `-Os -ffreestanding -nostdlib
   -fno-pic`; use libunix's `printf`, string and syscall wrappers. ARM
   uses hard FPU flags; RISC-V uses `rv32imac...`, `ilp32`, soft float,
   `-mcmodel=medany -mno-relax -msmall-data-limit=0`, no unwind tables for
   plain C/C++.
3. **Naming and seeding:** files are `name-arm.elf` / `name-riscv.elf`
   (libraries `name-arm.lib` / `name-riscv.lib`), ≤63 chars, one dot,
   letters/digits/`_`/`-`; FAT32 names. `exec` discovers needed `.lib`
   files from undefined symbols, not file names.
4. **Declare stack/heap needs:** for board builds declare
   `UNIX_APP_NEEDS (.stack = ..., .heap = ..., .thread_stack = ...);`
   guarded by `#ifndef __linux__`. Size `.stack` and `.thread_stack` for
   the deepest call path of **both** threads (local tile buffers can be
   5 KB+). Default second-thread stack is only 2 KB on pico2 / 3 KB on
   WeAct. `exec` rounds to 32 B, caps stacks at 64 KB. Inspect with
   `readelf -x .unix_needs`.
5. **Guests are single-task:** `sys_thread_create()` returns `-1` in a
   guest. Apps using threads must handle `-1` and fall back to a
   single-thread path (see `smp_mat_clean`/`smp_mat_cpp`). Do not assume
   join works or that worker started.
6. **Guest cost model:** guest syscalls and every VRAM access/copy are
   synchronous RPCs to `guest-proxy` on Core 0, sharing it with native
   apps. Guests on single-thread fallbacks should print progress at a
   useful granularity; native 2-thread ARM + RISC-V guest makes RISC-V
   FP-centric work much slower (soft-float, one task). Include
   `sys_should_stop()` checks in long loops and sleep/yield periodically;
   multiple guest apps share Core 1 cooperatively.
7. **Memory:** large data belongs in VRAM (`mmap`/`sys_vmalloc`), copied
   in blocks with `sys_vread`/`sys_vwrite` (one call per tile/block, not
   per element). Keep tile/block buffers, small tables and stacks in SRAM.
   Watch the pico2 pool (160 KB ARM / 128 KB RISC-V) and `weact-rp2350`
   pool (160 / 120 KB) plus 24 KB SRAM cache globals. On both profiles the
   active streamed flash cache runs cached app/ordinary-library code XIP
   from the app store (pico2 1 MB at `0x10300000`; WeAct 12 MB at
   `0x10400000`), keeps globals/lib_hdr in the 24 KB SRAM cache region and
   takes heap + stack from the SRAM pool. A seeded app file is limited by
   the app store (1 MB / 12 MB); fallback/`UNIX_CODE_IN_SRAM` puts the whole
   group in one pool block (file ≤ pool−1). Seeded `.lib` ≤ 1 MB.
   Paged/overlay apps are opt-in (`UNIX_CODE_PAGED`/`UNIX_CODE_OVERLAY`)
   and need the page-separated fixture Makefile
   (`tests/rp2350-unix-mixt/paged/`): overlay ELFs export `overlay_entry`,
   are read-only/self-contained (no `.data`/`.bss`, no `.lib` imports), and
   load into the parent paged app's reserved `.overlay_pages` window via
   `sys_overlay_load(name)`. Old overlay pointers are invalid after a
   switch. Paged/overlay fixtures are not in the 58-file seed; build with
   `make -C tests/rp2350-unix-mixt/paged all` and seed with `--app`.
8. **Progress/stop:** on UnixLite use `usleep`, `sched_yield`,
   `sys_cycles`, `sys_should_stop`; count progress with `printf` lines
   (`[TAG] ...`) so tests/timeouts can match markers. Avoid
   `printf`-in-tight-loops (guest RPC + UART cost).

## 3. Linux portability pattern (copy `smp_mat_clean.c`/`smp_mat_cpp.cpp`)

Keep one source file that compiles both on hosted Linux and UnixLite.
Isolate all differences in a thin platform section at the top.

### Includes and shared headers

```c
#define _GNU_SOURCE
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __linux__
#include <pthread.h>
#include <sched.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <time.h>
#else
#include "unix.h"          /* only on UnixLite */
#endif

#include "my_common.h"

#ifndef __linux__
UNIX_APP_NEEDS (.stack = 8192, .heap = 512, .thread_stack = 8192);
#endif
```

For C++, include `<thread>`, `<mutex>`, `<condition_variable>`,
`<chrono>`, `<cstdio>`, `<cstring>`, `<sched.h>` in the `__linux__` branch;
do not use `std::thread`/`<mutex>` on the board (µOS++ runtime is via
libunix syscalls or the µOS++ API). Guard `_GNU_SOURCE` with `#ifndef` if
the compiler already defines it (`smp_mat_cpp.cpp`). Guard shared headers:

```c
#ifndef __linux__
#include "../../rp2350-unix-lite/unix_abi.h"
#else
#include <stdint.h>
#endif
```

### Platform primitives to abstract

| Concern | Linux | UnixLite |
|---|---|---|
| thread create/join | `pthread_create` / `std::thread` | `sys_thread_create(fn, arg)` / `sys_thread_join(tid)`; check `<0` for guest fallback |
| 2-thread barrier | `pthread_barrier_t` or `std::mutex` + `condition_variable` | VRAM words + `sys_atomic_add` (`barrier_wait` from `smp_mat_clean`), reset count/generation |
| stop flag | e.g. `false` or atomic | `sys_should_stop()`; barrier stop word in VRAM for 2 threads |
| timing | `clock_gettime(CLOCK_MONOTONIC)` / `std::chrono` | `sys_cycles()` |
| CPU id | `sched_getcpu()` | `sched_getcpu()` (returns 0/1 on board) |
| paged data read/write | `memcpy` | `sys_vread(va, dst, len)` / `sys_vwrite(va, src, len)` |
| mmap flags | `MAP_PRIVATE \| MAP_ANONYMOUS` | `MAP_ANONYMOUS` |
| sleeps/yield | `usleep`, `sched_yield` | libunix `usleep`, `sched_yield` (1 ms ticks) |
| output | `printf`/`std::printf` | libunix `printf` (C/C++ same source) |

- Keep algorithm code identical between Linux and board; only platform
  layer changes.
- `UNIX_APP_NEEDS` must be excluded on Linux. Shared headers must not pull
  UnixLite-only headers on Linux.
- Validate numerical logic on Linux first:
  ```sh
  gcc -O2 -pthread path/my_app.c -o /tmp/opencode/my_app && /tmp/opencode/my_app
  g++ -O2 -std=c++20 -pthread path/my_app.cpp -o /tmp/opencode/my_app_cpp && /tmp/opencode/my_app_cpp
  ```
  Use `-Wall -Wextra`; keep output markers (`PASS`, `max|...|`) and return
  0 on pass.
- For C++ on board: `extern "C"` not needed for `main`; avoid exceptions/
  RTTI unless using the EH build rules; static objects work because the
  loader runs `.init_array` (C++ runtime comes from OS/supervisor).
- Portable source may also be compiled by CMake with `LANG CXX` for
  `.cpp`; designate `.c` vs `.cpp` correctly and do not add Linux flags
  to board CMake commands.

## 4. Shared libraries (`app_lib` / `.lib`)

A library is a relocatable ELF (`-r`, no crt0, no `main`) built for each
ISA and loaded on the SD card as `name-arm.lib` / `name-riscv.lib`.

### Rules

- Export only the library's own global symbols/data; all non-static
  helpers should be `static`. `libunix`/`libgcc` code linked into a
  library must be localized (`--localize-symbols=loc-arm.txt` /
  `loc-riscv.txt`, generated by `cmake/gen-lib-loc.py` or standalone
  `libs/Makefile`). In CMake `app_lib()` does this automatically.
- No `main`, no `thread_local`/`__thread` (no TLS in loader). Constructors
  and destructors are allowed (`.init_array`/`.fini_array`) and run before/
  after the app.
- Undefined symbols (imports) must be supplied by the runtime (OS for
  native, `arm_sup`/`rv_sup` for guests) or another library of the same
  ISA on the card. Do not link libm into a general library (`errno` /
  size issues); use `m-arm.lib`/`m-riscv.lib` on guests or the OS math
  functions on native apps. C++ runtime (`new`, `__cxa_*`, `malloc`,
  `free`, `__unix_sys`, etc.) comes from the OS/supervisor, not the
  library.
- C++ without exceptions: `-fno-exceptions -fno-rtti -fno-threadsafe-statics
  -fno-use-cxa-atexit`, `app_elf.ld`. C++ with exceptions: add
  `-fexceptions -frtti`; on RISC-V additionally use `app_elf_eh.ld` and
  link `crtbegin-rv.o` first / `crtend-rv.o` last (`ARM_FLAGS` +
  `EH_FLAGS` uses the normal `app_elf.ld` on ARM). Do not promise EH support
  in CMake `app_elf`/`app_lib` unless the rules are extended to match
  `libs/Makefile`; prefer plain C / no-exception C++ for new reusable
  libraries unless EH is required.
- Library that imports symbols defined by the **app** is linked with that
  app (not shared); dependency cycles form one unit. The loader resolves
  closure automatically from symbols; no manifest list.
- No-PSRAM profiles (both pico2 and WeAct): raw library files are cached in
  the flash app store as `FK_LIBFILE` (`flash_libfile_cache=1`). Ordinary
  libraries link with the app into its `FK_APP` flash extent (code XIP;
  globals in 24 KB SRAM cache region); `.unix_share` libraries become global
  fixed-VA `FK_LIBSHARE` units. Fallback/`UNIX_CODE_IN_SRAM` links the app
  and libraries in one SRAM pool block; keep that fallback set small enough
  to fit the pool.

### Standalone library build (Makefile style)

Use `tests/rp2350-unix-mixt/libs/Makefile` and `elf-app.mk`:
- C: `$(ARM_CC) $(ARM_FLAGS) $(C_FLAGS) src.c $(ARM_LIB_LIBS) -o x-arm.lib.full`
  then `objcopy $(ARM_LIB_STRIP) ...`; RISC-V analogous with `RV_LIB_LIBS`.
- C++: `$(ARM_CXX) ... $(CXX_FLAGS)` / `$(RV_CXX) ... $(CXX_FLAGS)`.
- Build both ISAs; generate `loc-arm.txt`/`loc-riscv.txt` from libunix+libgcc
  archives via `nm -g --defined-only ... | awk 'NF==3 {print $3}' | sort -u`.
- Verify with `nm`: own exports are `T/D/B`; libunix/libgcc helpers are
  lower-case local; `U __unix_sys` is normal.

## 5. CMake integration (`cmake/guest-apps.cmake`)

### Adding a built-in app

1. Put source under the appropriate tree, e.g.
   `tests/rp2350-unix-mixt/<area>/my_app.c` or `tests/rp2350-unix-lite/apps*`.
   Add a dependency list of headers in CMake.
2. Add an entry to `BUILTIN_APPS` (order = seed order):
   ```cmake
   hello-arm:hello:ARM:lite        # <FAT name>:<build name>:<ISA>:<kind>
   ```
   Kind selects source mapping in the `foreach`:
   - `mat`, `matclean`, `matcpp` have dedicated source paths; add a new
     `elseif (_kind STREQUAL "...")` branch for a new solver-style app,
     set `_src`, `_dep`, and `set (_lang_arg LANG CXX)` for `.cpp`.
   - `lite` uses `tests/rp2350-unix-lite/apps/<n>.c` or `apps_rv/<n>.c`.
3. `app_elf(...)` creates
   `build/<preset>/apps/<buildname>.ELF` and queues seed file
   `<FAT>.elf`; `seed-apps.py` embeds it; `main.cpp` writes it to SD at
   boot. With the flash app cache on, check app size ≤ `app_store_mb` (1 MB
   pico2 / 12 MB WeAct); cache-off/fallback limit is
   `SRAM_POOL_KB*1024 - 1`.
4. Add test expectations in `tests/rp2350-unix-mixt/test-shell.py` (or
   mux) if the app should be part of `--test`; long solvers are under
   `--mat`. Keep the default timing/timeout tolerances.

### Adding a built-in library / library test

- Add C source to `LIB_C_FIXTURES` (+ `SRC_<name>` path and headers in
  `LIBS_DIR` / `LIBS_INCLUDES` / `LIBS_DEPS`), or C++ to
  `LIB_CXX_FIXTURES` (+ `SRC_<name>`).
- Library output is `name-arm.lib`/`name-riscv.lib` via `app_lib()`
  (strips/localizes libunix/libgcc automatically; no crt0).
- Add a test app to `LIB_TEST_APPS`:
  `<buildname>:<FAT name>:<ISA>:<LANG>:<source relative to libs/>` for
  both ISAs; add its source/headers under `tests/rp2350-unix-mixt/libs/`
  and include dirs.
- Add a test marker to `test-shell.py` if seeded test app is auto-run.
- If only one app/test uses a library, it still must fit the pool; check
  with `cmake --preset ... && cmake --build ...`.

### Adding prebuilt apps/libs

`shell.sh --app /abs/path/foo-arm.elf` or CMake
`-DEXTRA_APPS="/abs/...;..."` embeds them under basename; no source
changes. Use `shell.sh --push` for one-off upload.

## 6. Verification checklist

Before claiming an app/lib done:

1. **Host portability (if applicable):** Linux `gcc/g++ -O2 -pthread` (and
   `-std=c++20` for C++) compiles with `-Wall -Wextra` and passes its
   check/prints expected `PASS`; board code guarded by `__linux__` is not
   in host build.
2. **All four presets build:**
   ```sh
   cmake --preset arm && cmake --build --preset arm -j4
   cmake --preset riscv && cmake --build --preset riscv -j4
   cmake --preset weact-arm && cmake --build --preset weact-arm -j4
   cmake --preset weact-riscv && cmake --build --preset weact-riscv -j4
   ```
   (rebuild after any app/lib change because seed arrays are in the image).
3. **Inspect object/needs:** `readelf -h` says `REL` and expected machine
   (`ARM`/`RISC-V`); `readelf -x .unix_needs` shows intended stack/heap/
   thread_stack; `nm -u` imports only expected runtime/OS symbols;
   `--strip-unneeded` attributes removed.
4. **Guest fallback:** single-thread path is tested/reviewed; progress
   output placed after each meaningful row/step; `sys_should_stop()` is
   checked periodically; no `sys_thread_join` assumption on `-1`.
5. **Memory:** check seeded app file ≤ app store (1 MB pico2 / 12 MB
   WeAct) on the active cache path; cached app heap+stack within the SRAM
   pool and globals within 24 KB cache region; fallback/`UNIX_CODE_IN_SRAM`
   code+globals+heap+stack within the pool; library set fits; inspect sizes
   if near limits. Cache code XIP is active on both profiles.
6. **Code-VMEM fixtures:** for paged/overlay changes run
   `make -C tests/code-vmem test` (191 checks) and
   `make -C tests/rp2350-unix-mixt/paged all`; overlay images must stay
   read-only/self-contained with the shared window layout; board tests seed
   them explicitly with `--app`.
7. **Docs:** if seed set/count/names/image end changes, update all docs and
   regenerate figures (`python3 docs/figures/make-figures.py`) and grep for
   old addresses/counts; update `docs/TLB-SMMU-MIXT.md` app table and
   `README-PICO2.md` caveats if behavior/new app added.
8. **Host scripts:** `python3 -m py_compile tests/rp2350-unix-mixt/*.py`
   if edited; `git diff --check`.
9. **Board:** user runs
   `./shell.sh --board pico2|weact-rp2350 --root arm|riscv --test` (or
   `--mux` + `exec app.elf`); record output; don't claim hardware pass
   without it.

## 7. Known traps from this project

- Missing `UNIX_APP_NEEDS` on a two-thread app -> worker stack default 2 KB
  on pico2 overflows tile buffers -> HardFault `CFSR=0x00040000` /`INVPC`.
  `smp_mat_clean` uses `.stack=8192, .heap=512, .thread_stack=8192`.
- `UNIX_APP_NEEDS` must be `#ifndef __linux__`; `mat_common.h` must guard
  `unix_abi.h` include with `__linux__` and use `<stdint.h>` otherwise.
- `smp_mat_clean` diagonal tile `b` bug: use `mat_xtrue(br*T + c)` not
  `+ r`; always validate maths on Linux before board.
- C++ source: `_GNU_SOURCE` may be predefined by host compiler; guard with
  `#ifndef _GNU_SOURCE`; `using std::printf` only inside Linux block.
- Guest `sys_vread`/`sys_vwrite` RPC is per call; copy a tile/block per call
  rather than per element. VRAM barrier words via `sys_atomic_add`; direct
  VRAM plain stores on guest trap as RPCs too (keep them few).
- Guest single-thread solver progress must print inside the row loop (see
  `[SMP-MAT] eliminate block k / 24 row r / n`); otherwise terminal looks
  frozen during software-float elimination.
- Do not add `libm` to general `.lib`; guest math uses `m-isa.lib`.
- `app_elf()` builds with `-Wl,--force-group-allocation` and
  `app_elf.ld` because the loader caps sections; don't omit the linker
  script.
- Use project `xpacks/.bin` compilers and `elf-app.mk` flags; host gcc/g++
  only for Linux portability check, not board binaries.
- Both profiles cache raw `.lib` as `FK_LIBFILE` and stream apps/ordinary
  libraries into flash XIP extents with globals in the 24 KB SRAM cache
  region; fallback/`UNIX_CODE_IN_SRAM` uses the SRAM pool block. Do not
  confuse raw lib file caching with linked code execution.
- Read the output of `seed-apps.py`: FAT name duplicate/limit errors fail
  the configure/build; `README.TXT` is reserved.
