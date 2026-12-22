---
title: "Code organization and build reference (no-PSRAM Pico 2 / WeAct)"
subtitle: "Source tree, CMake/profile pipeline, generated outputs, app/library/supervisor build rules and shell tools"
date: "22 December 2026"
---

# Code Organisation and Build Configuration

This page describes how the repository is laid out, what each source group
owns, and how a CMake configure/build turns the same tree into the four
images (`arm`, `riscv`, `weact-arm`, `weact-riscv`).

For the user-facing build options and runtime behaviour see `README.md` §6
and `README-PICO2.md`; for the app ABI and writing apps see
`docs/new_app.md`.

## 1. One source tree, four images

Two independent axes choose an image:

| Axis | Choices | Selected by |
|---|---|---|
| Root ISA | ARM root (2× Cortex-M33; RISC-V apps run as guests on Core 1) or RISC-V root (2× Hazard3; ARM apps run as guests on Core 1) | CMake preset (`arm`/`riscv`/`weact-arm`/`weact-riscv`) or `shell.sh --root arm\|riscv`; the toolchain file sets `CMAKE_SYSTEM_PROCESSOR` |
| Board/resource profile | `pico2` (4 MB flash, 1 MB app store, 3 processes, streamed flash app cache, 24 KB SRAM cache globals, data files off) or `weact-rp2350` (16 MB flash, 12 MB app store, 5 processes, streamed flash app cache + data files, 24 KB SRAM cache globals) | `BOARD_PROFILE` cache variable, set by the presets / `shell.sh --board pico2\|weact-rp2350`; selects `os_config.json` or `os_config-weact-rp2350.json` |

The same `tests/rp2350-unix-lite/main.cpp` builds for both root ISAs and both
profiles. Profile numbers reach C/C++ code through the generated
`gen/os_config.h`; the root ISA reaches CMake code through
`CMAKE_SYSTEM_PROCESSOR` and preprocessor `__arm__`/`__riscv`.

Built-in apps and libraries for **both** ISAs are always built by whichever
root is selected, because each image carries the seed images of the other
ISA's apps and the other ISA's guest supervisor.

## 2. Repository layout

```
CMakeLists.txt                  top-level CMake: options, dependencies, OS image
CMakePresets.json               presets arm/riscv/weact-arm/weact-riscv
package.json                    pinned xPack tools (installed by `xpm install`)
os_config.json                  pico2 profile constants (JSON -> gen/os_config.h)
os_config-weact-rp2350.json     weact-rp2350 profile constants
shell.sh                        build + flash + terminal/test host launcher

cmake/
  toolchains/
    arm-none-eabi-gcc.cmake     CMake toolchain (CMAKE_SYSTEM_PROCESSOR=arm)
    riscv-none-elf-gcc.cmake    CMake toolchain (CMAKE_SYSTEM_PROCESSOR=riscv)
  os-config.cmake               JSON reader/validator -> gen/os_config.h + CFG_* variables
  board-rp2350-arm.cmake        micro-os-plus::board for the ARM root
  board-rp2350-riscv.cmake      micro-os-plus::board for the RISC-V root
  guest-apps.cmake              app/solver/lib/supervisor build rules + seed header
  seed-apps.py                  packs built binaries into gen/seed_apps*.h
  gen-uos-exports.py            scans µOS++ objects -> gen/uos_exports.S
  gen-lib-loc.py                localizes libunix/libgcc symbols in .lib fixtures

patches/
  micro-os-plus-iii/            six SMP/board/platform kernel patches
  SCL-shared-new/               seven .ELF relocation-loader patches (0007 = streamed loader)
  elf32_read_parse-new/         one ELF reader patch (ARM THM_JUMP24)

scripts/
  clone-deps.sh                 clones µOS++ packages + SCL and applies patches
  format-sdcard.sh              creates FAT32 Partition 1 + raw swap Partition 2

tlb_smmu/
  CMakeLists.txt                tlb-smmu::tlb-smmu INTERFACE target
  include/tlb_smmu/             public headers (core, backends, ports, flash, code_vmem)
  src/tlb_core.c                L1/L2 page tables, soft TLB, frames, swap
  src/tlb_vma.c                 VMA/mmap/munmap/protect range operations
  src/tlb_shm.c                 shared-memory window (@0x61F00000 in 32 MB mode)
  code_vmem.c                   portable code-VMEM arena core (Flash XIP, outside src/)
  include/tlb_smmu/code_vmem.h  code-VMEM API/descriptors/CRC
  src/tlb_emulate.c             ARM VRAM trap decoder/emulator
  src/tlb_emulate_rv.c          RISC-V VRAM trap decoder/emulator
  src/tlb_mpu.c, tlb_fault_m33.S    ARM MPU region + MemManage fault entry
  src/tlb_pmp_rv.c              RISC-V PMP region
  src/backends/                 memory, sdcard, sdio_pio, tiered swap backends
  src/ports/                    rp2350_uos_smp.cpp (ARM), rp2350_uos_smp_rv.cpp (RV),
                                flash_rp2350.cpp (RP2350 flash writer)

tests/rp2350-unix-lite/         the OS itself (not a test)
  main.cpp                      kernel-side OS, loader, shell, flash cache, guests
  fat32.cpp, fat32.h            FAT32 Partition 1 driver on SPI0
  unix_abi.h                    app ABI: unix_api_t, unix_args_t, UNIX_APP_NEEDS
  unix.ld                       ARM root linker script (flash/RAM memory map)
  libunix/                      app C library (crt0, syscalls, printf, strings)
  apps/, apps_rv/               built-in sample apps + app_elf.ld linker script
  rv_sup/                       RISC-V guest supervisor (rv_sup.c, rv_rt.c,
                                rv_entry.S, rv_sup.ld, rv_bridge.h)

.opencode/
  skills/
    pico2-unixmixt-dev/SKILL.md project rules, profiles, diagnostics, docs/build bookkeeping
      references/configuration-and-build-reference.md
    unixmixt-portable-app/SKILL.md portable app/lib/app_lib integration + Linux pattern
      references/portable-shim-reference.md
      references/app-lib-cmake-checklist.md
      references/libunix-and-abi.md
    unixmixt-dyn-dev/SKILL.md   dyn-share/streamed-relocation and kernel development
      references/configuration-and-build-reference.md
      references/runtime-memory-storage-reference.md
    unixmixt-docs-and-tests/SKILL.md docs/figure/PDF and host/board test workflow
  agents/
    unixmixt-app-builder.md     app/library integration agent (loads both skills)
    unixmixt-os-developer.md    OS/kernel/TLB/profile development agent

tests/rp2350-unix-mixt/
  arm_sup/                      ARM guest supervisor (arm_sup.c, arm_rt.c,
                                arm_entry.S, arm_exports.c, arm_sup.ld)
  shared/                       guest mailbox + supervisor export lists
  solver/                       mat_arm.c, mat_rv.c, mat_common.h,
                                smp_mat_clean.c, smp_mat_cpp.cpp
  libs/                         shared-library sources + test app sources
  root-rv/                      RISC-V root linker script unix_rv.ld + include/
  calc/, oper/, tpc/, tpc-split/, cppdemo/, cppeh/, big/, fmap/, insram/, uosapi/,
  huge/                         standalone example apps with own Makefiles (huge
                                is the optional streamed-relocation fixture)
  host/                         Linux portability gate (Makefile, run_host_tests.py,
                                unix_host.h, README.md)
  elf-app.mk                    standalone app Makefile rules
  mux.py, term.py, xfer.py      host UART tools (split-screen, terminal, transfer)
  test-shell.py                 automated shell/board test
  paged/                        code-VMEM paged + Level-2A overlay fixtures (paged.c, paged_main.c, overlay_a.c, overlay_b.c, overlay_main.c, app_elf_paged.ld, Makefile)

tests/code-vmem/                host unit test for the portable code-VMEM core (191 checks)

docs/                           design notes, figures, this document
xpacks/                         xPack tools (not in git; created by xpm install)
build/xpacks/                   µOS++ + SCL git clones (not in git)
build/<preset>/                 CMake build tree (not in git)
```

## 3. Code organisation by component

### 3.1 The OS: `tests/rp2350-unix-lite/main.cpp`

`main.cpp` is compiled once per root and contains all kernel-side services of
UnixMixt. Its main groups are:

- **Boot and board services** — clocks/SD/MMU bring-up, `tlb_uos_smp_init()`,
  Core 1 launch, UART0 console, LED, boot report, seed installation.
- **Process table and memory pools** — process slots (`proc_slot_t`), SRAM
  pool allocator (`blk_alloc`/`blk_free`), per-process `tlb_space_t`,
  virtual-memory setup and process lifecycle (`proc_spawn`, `proc_launch`,
  `proc_reap_slot`).
- **ELF loader and linker** — ELF validation, `.unix_needs` reading, library
  scan, SCL relocation/linking into the process SRAM block or flash app
  store, constructor/destructor registration.
- **Flash app store** — 16 KB alternating directory copies, extents
  (`FK_APP`, `FK_LIBUNIT`, `FK_LIBSHARE`, `FK_LIBFILE`, `FK_DATA`),
  CRC/name checks, streamed `cache_setup` / `cache_build` (SCL patch 0007),
  global fixed-VA `.unix_share` units and RTOS flash write with Core 1 park.
  Store format is `dyn-share-objhdr-v5`; paged main and overlay `FK_APP`
  entries carry per-page CRC-32 manifests verified on page-in and by
  `flash check`.
- **Code-VMEM (SRAM arena, no PSRAM)** — `code_vmem.c` runtime manager,
  SRAM code arena carved from the top of `s_sram` (`code_arena_kb=64`),
  Flash app-extent page backing through a 4 KB SRAM staging buffer,
  ARM UsageFault / RISC-V illegal-instruction hooks, guest
  `RV_RPC_CODE_FAULT`, LRU eviction/refill (`code limit`/`code evict`),
  `codetest` and `code [info|stats|limit|evict|reset]` shell commands.
  Level-2A overlays reserve `.overlay_pages` at the end of a paged app's
  span, load `UNIX_CODE_OVERLAY` images through `sys->overlay_load`
  (`RV_RPC_OVERLAY_LOAD`, `code_vmem_remap_pages`), and allow logical code
  larger than the arena; overlay `FK_APP` entries are cached with CRC
  manifests. Guest RPC waits park on Core 0's flash-write halt request.
- **Native/guest switching** — `core1_enter_guest()` /
  `core1_leave_guest()`, ARCHSEL switching, supervisor copy/launch, guest
  mailbox `rv_bridge_t`, `guest_proxy_func()` RPC server.
- **System call table** — `g_unix_api` (`mmap`, `vread`/`vwrite`, file I/O,
  SHM, threads, sleep, atomic add, flash mapping, …), per-thread thread
  binding (`tlb_uos_bind_thread`), guest RPC forwarding in `rv_sup`/`arm_sup`.
- **Shell and UART mux** — command parser, line editor, dynamic per-app PTY
  channels, `mux_emit`/`mux_ctrl`, `rx`/`tx` transfer, `shell.sh` host
  protocol.
- **Runtime helpers and diagnostics** — kernel heap, unwinder registration,
  `free`/`ps`/`shm`/`vtest`, optional built-in self-test paths.

Key build-time dependencies of `main.cpp` are `tlb_smmu`, `fat32.cpp`,
µOS++, SCL, `gen/os_config.h`, `gen/seed_apps*.h` and `gen/uos_exports.S`.

### 3.2 The MMU/VRAM library: `tlb_smmu/`

`libtlb_smmu` is not a static archive in this build: `tlb_smmu/CMakeLists.txt`
defines the INTERFACE target `tlb-smmu::tlb-smmu` so its sources compile with
the image's own flags and are placed in SRAM by the root linker script
(which selects them by object path).

- `src/tlb_core.c`: page-table walk, lazy table allocation from the SRAM
  table pool (`L1`/`L2`/VMA), soft-TLB lookup, shared SRAM arena frames lent
  to the process pool, page-in/page-out, swap bitmap allocation and shootdown.
- `src/tlb_vma.c`: `tlb_mmap_in`, `munmap`, `mprotect`, VMA list management.
- `src/tlb_shm.c`: 1 MB global shared-memory window / named SHM.
- `src/tlb_emulate.c` (ARM) and `src/tlb_emulate_rv.c` (RISC-V): decode
  trapped loads/stores/AMOs from the VRAM window and call the core;
  `tlb_emulate_rv.c` also dispatches illegal-instruction/breakpoint traps
  to the weak `tlb_code_fault_rv` code-VMEM hook.
- `code_vmem.c` + `include/tlb_smmu/code_vmem.h`: portable executable code
  arena core (allocator, trap stubs, fault/BUSY/LRU/eviction, CRC-32).
- `src/tlb_mpu.c` + `src/tlb_fault_m33.S` (ARM) / `src/tlb_pmp_rv.c`
  (RISC-V): install the protection region and enter the trap path.
- `src/backends/backend_sdcard.cpp`: SPI0 microSD cold swap backend (12 MHz
  default). `backend_sdio_pio.cpp` is the upstream PIO 4-bit backend, not
  supported on the standard Pico 2 wiring. `backend_memory.c` and
  `backend_tiered.c` support in-memory/tiered swaps (PSRAM path upstream).
- `src/ports/rp2350_uos_smp.cpp` / `rp2350_uos_smp_rv.cpp`: board port hooks
  (SIO spinlock 31, per-thread `tlb_space_t` lookup from µOS++ current
  thread, Core 1 guest switching hooks, SD/PSRAM swap wiring); ARM
  `UsageFault_Handler` calls the weak `tlb_usagefault_hook`, and
  `tlb_mpu.c` enables `SHCSR.USGFAULTENA` on every core.
- `src/ports/flash_rp2350.cpp`: RP2350 flash writer with XIP off/park.

### 3.3 The app ABI and libunix

`tests/rp2350-unix-lite/unix_abi.h` defines the contract between OS, apps,
supervisors and libunix:

- `unix_api_t`: function-pointer table (`puts`, `mmap`, `vread`, `vwrite`,
  `atomic_add`, `thread_create`, `sleep_ms`, `shm_open`, flash maps, …).
- `unix_args_t`: command line passed to `entry(sys, arg)`.
- `UNIX_APP_NEEDS(...)`: compile-time `.unix_needs` record that declares
  main stack, heap, second-thread stack and flags (`UNIX_CODE_IN_SRAM`).

`tests/rp2350-unix-lite/libunix/` implements the user-side C library:

- `crt0.c` — `app_entry` -> `main(argc, argv)`, saves `__unix_sys`.
- `sys.c` — POSIX-like wrappers (`mmap`, `usleep`, `sched_yield`,
  `sys_vread`, `sys_vwrite`, `sys_thread_create`, …) calling the table.
- `stdio.c`, `string.c` — small freestanding printf/string routines.

`libunix` is built per ISA by `cmake/guest-apps.cmake` into
`build/<preset>/apps/libunix-<isa>/libunix-<isa>.a`, together with a local
`libgcc-app-<isa>.a` with the unwinder removed (the OS/supervisor supplies
the single unwinder).

### 3.4 Apps and guest supervisors

- **Built-in apps** (`apps/*.c`, `apps_rv/*.c`): small sample/test apps,
  each built as a relocatable `.ELF` with `app_elf.ld`.
- **Solvers** (`tests/rp2350-unix-mixt/solver/`): `mat_arm.c` (block LU with
  a 25×25 tile layout, hardware FPU), `mat_rv.c` (SOR in software float),
  and the portable C/C++ block solvers `smp_mat_clean.c` and
  `smp_mat_cpp.cpp` sharing `mat_common.h`. The portable solvers build on
  Linux with `cc`/`g++ -pthread` when `__linux__` is set; on UnixLite they
  use `unix.h` and `UNIX_APP_NEEDS`.
- **Shared-library test suite** (`tests/rp2350-unix-mixt/libs/`): `.lib`
  fixtures (`shp`, `shq`, `shc`, `cppsh`, `cbk`, `fmif`, `myl1`, `myl2`,
  `prov`, `cons`, `m`) and test apps (`sa`, `sb`, `sh-cppsh`, `cb`, `shx`,
  `myl`, `pc`). `.lib` files are relocatable shared libraries; libunix/libgcc
  symbols are localized by `gen-lib-loc.py` so only the library's own
  globals are exported.
- **Guest supervisors**:
  - `tests/rp2350-unix-lite/rv_sup/` (built for the ARM root): RISC-V
    supervisor copied to SRAM at `0x2007C000` by `core1_enter_guest()`.
    `rv_sup.c` handles task slots, cooperative scheduling, the VRAM trap
    emulator and RPC calls; `rv_rt.c` provides the per-task heap, C/C++
    runtime, constructors/destructors and exception frames; `rv_entry.S`
    contains context switch/trap entry; `rv_sup.ld` splits the SRAM part
    from `.xip` (linked into the root image at `0x102F0000` as
    `rv_sup_xip`). `rv_bridge.h` defines the shared mailbox.
  - `tests/rp2350-unix-mixt/arm_sup/` (built for the RISC-V root): ARM
    supervisor copied to `0x2007A000`, with its runtime inside
    `arm_sup.bin`; `shared/guest_bridge.h` defines the shared mailbox.
  - `shared/rv_sup_exports.h` / `arm_sup_exports.h`: exported C/C++
    runtime symbols used by guest apps and guest libraries.

### 3.5 Board/port files and linker scripts

- `tests/rp2350-unix-lite/unix.ld` — ARM root memory map. Keeps flash XIP
  sections, SRAM `.data`/`.bss`, places `tlb_smmu/src/*` objects in SRAM,
  reserves the guest supervisor area, and asserts the kernel image ends
  below the app store and the `.rv_sup_xip` slot.
- `tests/rp2350-unix-mixt/root-rv/unix_rv.ld` — RISC-V root equivalent,
  including the µOS++ heap-size assert.
- `tests/rp2350-unix-mixt/root-rv/include/` — RISC-V root `os-app-config.h`
  override.
- `cmake/board-rp2350-arm.cmake` — ARM board INTERFACE target from the
  µOS++ `tests/platforms/cortexm-pico2/` files (boot, vectors, clocks,
  UART, LED, multicore, PSRAM stub, syscalls), CPU flags
  `-mcpu=cortex-m33 -mthumb -mfloat-abi=hard -mfpu=fpv5-sp-d16`, pins and
  clock definitions.
- `cmake/board-rp2350-riscv.cmake` — RISC-V board target from
  `tests/platforms/riscv-pico2/` plus `root-rv/include`, with Hazard3
  `-march=rv32ima_zicsr_zifencei_zba_zbb_zbs_zbkb_zca_zcb_zcmp` for the
  kernel/supervisor and `-march=rv32imc_zicsr_zifencei` multilib link ABI.

### 3.6 Project skills and agent (`.opencode/`)

- `.opencode/skills/pico2-unixmixt-dev/SKILL.md` — project-wide development
  rules: profile matrix, memory/flash/SD layout, scheduler/guest behavior,
  build/address bookkeeping and troubleshooting.
- `.opencode/skills/unixmixt-portable-app/SKILL.md` — app, shared-library
  and `app_lib` integration for both ISAs with Linux portability; supporting
  references `references/portable-shim-reference.md` and
  `references/app-lib-cmake-checklist.md`.
- `.opencode/agents/unixmixt-app-builder.md` — agent that loads both skills
  and implements/verifies app/lib integration, Linux host checks, four-preset
  builds, ELF/needs/import inspection and documentation/address updates.

### 3.7 Host tools, scripts and tests

- `shell.sh` — user front end: selects preset/profile, configures/builds
  with CMake, checks the `build/.flashed` image hash, runs OpenOCD rescue
  reset/flash, then opens `term.py`, `mux.py` or `mux.py --pty`; `--test`
  runs `mux.py --test` then `test-shell.py`; `--push`/`--pull` call
  `xfer.py`; `--cmd` runs one command.
- `tests/rp2350-unix-mixt/mux.py` — dynamic per-app PTY mux and curses TUI
  (and `--test` hardware suite); `test-shell.py` — serial shell/FAT32/app
  tests; `term.py` — plain terminal; `xfer.py` — CRC-verified UART file
  transfer.
- `scripts/clone-deps.sh` — clones the µOS++ packages and SCL under
  `build/xpacks`, applies `patches/` on a local branch, and is safe to
  rerun. `scripts/format-sdcard.sh` — MBR FAT32 + raw swap card setup.
- `docs/figures/make-figures.py`, `make-app-workflow*.py` — generate SVG/PNG
  diagrams; `docs/build-pdf.sh` builds the PDF documentation bundle.

### 3.8 Code-VMEM build and runtime integration (no-PSRAM)

The code-treatment implementation is split between the portable core and
the kernel/runtime glue:

- `tlb_smmu/code_vmem.c` + `tlb_smmu/include/tlb_smmu/code_vmem.h` provide
  the hardware-independent executable arena core: dynamic contiguous spans,
  16-byte `code_page_t` descriptors/state machine (`FREE`/`STUBBED`/
  `LOADING`/`RESIDENT`/`FAULTED`), trap-stub fill per ARM/RISC-V span,
  `code_vmem_fault()`, fixed-page pinning, LRU eviction with `can_evict`,
  CRC-32, statistics and `code_vmem_remap_pages()` for overlays. The file is
  compiled from Flash XIP like other non-hot code; `tests/code-vmem/` builds
  and runs its host test (`make -C tests/code-vmem test`, 191 checks).
- `tests/rp2350-unix-lite/main.cpp` compiles the runtime manager only when
  `CODE_ARENA_PAGES > 0` (`code_arena_kb > 0`; current JSON `64` KB = 16
  pages, `0` disables and `code`/`codetest` print a disabled message). On
  no-PSRAM boards the arena is the **top 64 KB of `s_sram`**:
  `kSramStorageBytes = (FRAMES_KB + SRAM_POOL_KB) * 1024`,
  `kArenaBytes = kSramStorageBytes - CODE_ARENA_KB * 1024` and
  `code_arena_base_runtime() = s_sram + kArenaBytes`. The remaining usable
  TLB/pool arena is 160/128 KB `pico2` ARM/RV and 160/120 KB WeAct; with
  the 64 KB TLB floor the effective process pool is 96/64 KB `pico2` and
  96/56 KB WeAct (configured 160/128 and 160/120 KB). The 4 KB
  `s_code_stage` staging buffer and `s_code_pages[16]` descriptors are
  static SRAM `.bss` objects; there is no PSRAM code/swap tier.
  `cmake/os-config.cmake` validates `code_arena_kb` (multiple of 4 KB,
  0..512, leaving room for one default app in each configured pool) and
  emits `CODE_ARENA_PAGES`.
- The OS callbacks read a page from the persistent Flash `FK_APP` extent
  (`page_crc_off`/`page_crc_count` per-page CRC-32 manifest), verify its CRC,
  copy through `s_code_stage` into the executable SRAM arena and verify
  installed bytes (`memcmp`; `cpu_mb`/`cpu_sync_i` for instruction sync). ARM
  faults enter through `tlb_usagefault_hook` (UsageFault/`USGFAULTENA`);
  RISC-V through `tlb_code_fault_rv` in `tlb_emulate_rv.c`. A global code
  lock serializes staging/install/span/eviction; guest faults arrive through
  `RV_RPC_CODE_FAULT` as mailbox opcode 30.
- Paged apps (`UNIX_CODE_PAGED` in `.unix_needs` v2) are single-module and
  page-separated (`tests/rp2350-unix-mixt/paged/app_elf_paged.ld` with
  `SUBALIGN(4096)` and kept `.rodata.paged_align`, built with
  `-O2 -ffunction-sections -falign-functions=4096`). First `exec`
  stream-links them with SCL patch 0007 into a persistent Flash extent
  (`paged = 1`, code images at `code_off`, initial globals at `data_off`, CRC
  table at `page_crc_off`; globals copied to a persistent block in the 24 KB
  SRAM cache-globals region), then fixed `.rodata`/metadata pages are
  installed resident/pinned while RX pages stay trap stubs and fault in on
  first fetch. Later runs reuse the entry and fixed `code_base` span via
  `code_vmem_alloc_span_at_isa()` (or allocate a new span/extent if busy).
  `code_arena_kb = 0` makes paged apps use the ordinary loader/cache path;
  an enabled paged path requires the Flash app cache.
- Level-2A overlays: a paged base app reserves `.overlay_pages` trailing
  pages; `UNIX_CODE_OVERLAY` images are self-contained read-only
  page-separated code/rodata loaded through `sys_overlay_load()` (guest RPC
  `RV_RPC_OVERLAY_LOAD = 31`) into their own Flash `FK_APP` entries
  (`overlay = 1`, per-page CRCs), remapped with `code_vmem_remap_pages()`
  and installed/pinned. Old pointers become invalid on switch; active
  extents are eviction-protected; guest overlay Flash writes park on
  `sup_halt_req`. The ten fixture ELFs (`paged-*`, `paged-main-*`,
  `paged-overlay-*`, `paged-ovl-{a,b}-*`) are built by
  `make -C tests/rp2350-unix-mixt/paged all` and seeded with `--app`; with
  all ten, both roots pass board `mux.py --test` 19/19 and `test-shell.py`
  54/54 (52/52 with the four base paged fixtures). Diagnostics:
  `codetest`, `code info|stats|limit|evict|reset`, `free` (`Code Arena`
  line) and `flash check`. Remaining limits/future work: arbitrary-layout
  SCL page-aware loading, `.lib` modules inside paged apps and hardware
  W^X/per-app isolation (`code-vmem-smmu.md` §11).

## 4. Configure-time pipeline

### 4.1 Prerequisites

- CMake ≥ 3.25 for the presets file (the top-level `CMakeLists.txt` itself
  declares 3.20 minimum), Ninja, Python 3, Git, and `xpm`.
- `package.json` pins:
  - `@xpack-dev-tools/arm-none-eabi-gcc` `15.2.1-1.1.1`
  - `@xpack-dev-tools/riscv-none-elf-gcc` `15.2.0-1.1`
  - `@xpack-dev-tools/openocd` `0.12.0-7.1`
- `xpm install` links these into `xpacks/.bin/`. `shell.sh` does this
  automatically if missing. `CMakeLists.txt` rejects a compiler whose path
  is not `<project>/xpacks/.bin/`.
- `scripts/clone-deps.sh` clones into `build/xpacks/`:
  - `@micro-os-plus/micro-os-plus-iii` (branch `smp-2026-11-27`) plus the
    six patches in `patches/micro-os-plus-iii/`
  - `@micro-os-plus/micro-os-plus-iii-cortexm` (`smp`)
  - `@micro-os-plus/micro-os-plus-iii-devices-rp2xxx` (`smp`)
  - `@micro-os-plus/micro-os-plus-iii-riscv` (`smp`)
  - `@dan-maio/SCL-shared-new` (`master`) plus its patches and
    `common-elf-reader` submodule patches.

### 4.2 Presets and build directories

`CMakePresets.json` contains one hidden `base` preset (Ninja, puts
`xpacks/.bin` first in `PATH`, sets `INTERACTIVE_SHELL=ON`) and four
configure/build presets:

| Preset | Board profile | Toolchain file | Build folder | Output image |
|---|---|---|---|---|
| `arm` | `pico2` | ARM | `build/arm` | `build/arm/rp2350-unix-lite.elf` |
| `riscv` | `pico2` | RISC-V | `build/riscv` | `build/riscv/rp2350-unix-mixt-rv.elf` |
| `weact-arm` | `weact-rp2350` | ARM | `build/weact-arm` | `build/weact-arm/rp2350-unix-lite.elf` |
| `weact-riscv` | `weact-rp2350` | RISC-V | `build/weact-riscv` | `build/weact-riscv/rp2350-unix-mixt-rv.elf` |

A custom build folder works with
`cmake -S . -B build/my -DCMAKE_TOOLCHAIN_FILE=cmake/toolchains/arm-none-eabi-gcc.cmake -DBOARD_PROFILE=weact-rp2350`.

### 4.3 What `CMakeLists.txt` does in order

1. **Toolchain guard** — `CMAKE_C_COMPILER` must be under `xpacks/.bin` and
   `CMAKE_SYSTEM_PROCESSOR` must be `arm` or `riscv`.
2. **Options** — defines `BOARD_PROFILE` (`pico2` / `weact-rp2350`),
   `SYS_KHZ`, `SD_SPI_MHZ`, `PICO2_NO_PSRAM`, `SD_PIO_SDIO`,
   `INTERACTIVE_SHELL`, `EXTRA_DEFS`, `APPS`, `EXTRA_APPS`,
   `UOS_XPACKS_DIR`. Board title/description strings are derived from
   `BOARD_PROFILE`.
3. **µOS++ packages** — `add_subdirectory` on the clones:
   - ARM root: `micro-os-plus-iii`, `-cortexm`, `-devices-rp2xxx`
   - RISC-V root: `micro-os-plus-iii`, `-riscv`
   All are INTERFACE libraries, with `EXCLUDE_FROM_ALL`.
4. **SCL loader** — adds `@dan-maio/SCL-shared-new` as `scl::reloc`.
5. **Profile config** — `include(cmake/os-config.cmake)` reads the selected
   JSON and writes `gen/os_config.h` + `CFG_*` variables.
6. **Board target** — `cmake/board-rp2350-arm.cmake` or
   `cmake/board-rp2350-riscv.cmake` defines `micro-os-plus::board`.
7. **MMU library** — `add_subdirectory(tlb_smmu)` defines
   `tlb-smmu::tlb-smmu` for the root ISA and SD backend.
8. **Apps and supervisors** — `include(cmake/guest-apps.cmake)` builds the
   selected built-in apps, solvers, library fixtures/test apps, guest
   supervisor, libunix, and generates `gen/seed_apps*.h`.
9. **Kernel object library** — `${OS_NAME}-objs` contains `main.cpp`,
   `fat32.cpp` and the seed header; include dirs are `gen/` and
   `tests/rp2350-unix-lite`.
10. **µOS++ export table** — `gen-uos-exports.py` scans the kernel objects
    with `nm` and generates `gen/uos_exports.S`; this file is added as the
    sources of the final executable so native apps can resolve µOS++ API
    symbols at run time.
11. **Final link** — links `${OS_NAME}-objs`, `tlb-smmu::tlb-smmu`,
    `micro-os-plus::board`, `m`, `scl::reloc` and the full `libsupc++.a`
    (with `--wrap=_Unwind_Find_FDE` on RISC-V), using the root linker
    script, `--gc-sections`, `-nostartfiles`, map file generation, and the
    linker symbols `__os_app_store_base=${CFG_APP_STORE_BASE}` and
    `__os_flash_len=${CFG_FLASH_BYTES}`.

### 4.4 Kernel compile definitions and flags

`CMakeLists.txt` passes these to the kernel objects:

| Definition | Source | Purpose |
|---|---|---|
| `HW_BUILD`, `OS_NCPU=2`, `OS_USE_SMP_SCHEDULER=1` | fixed | bare-metal build, two-core SMP scheduler |
| `INTERACTIVE_SHELL` | option | interactive shell vs non-interactive mode |
| `BOARD_PROFILE_NAME`, `BOARD_TITLE`, `BOARD_DESC` | profile | boot report/uname strings |
| `PICO2_NO_PSRAM` | option (`ON` on both profiles) | no PSRAM paths |
| `TLB_PSRAM_SWAP_OFF` | profile/derived | libtlb_smmu swap offset |
| `TLB_SRAM_L2_TABLES`, `VRAM_WINDOW_MB` | profile | SRAM L2 pool / 32 MB virtual window |
| `TLB_MAX_THREAD_BINDS` | derived `max_procs × (2 + uos_threads_per_proc)` | per-thread address-space bindings |
| `DL_EXIDX_MAX` | derived `max(16, 4 × max_procs)` | unwinder registry size |
| `OS_INTEGER_RTOS_MAIN_STACK_SIZE_BYTES` | fixed per root | 16 KB ARM root, 8 KB RISC-V root |
| `EXTRA_DEFS` | option | user compile definitions |

Common compile flags include `-O2 -g3 -ffunction-sections -fdata-sections
-Wall -Wextra -Wno-unused-parameter`, `-fmacro-prefix-map` so the image does
not contain the checkout path, `-std=gnu11` for C, and `-std=gnu++20
-fno-exceptions -fno-rtti -fno-use-cxa-atexit` for C++. Link flags include
`-nostartfiles -Wl,--gc-sections`, the linker script, `--specs=nano.specs`
and `-Wl,--no-warn-rwx-segments`; a post-build step prints `size`.

## 5. Profile JSON and generated configuration

`cmake/os-config.cmake`:

1. selects `os_config.json` (`BOARD_PROFILE=pico2`) or
   `os_config-weact-rp2350.json` (`weact-rp2350`), and registers it as a
   configure dependency;
2. walks sections `board`, `sram`, `guest`, `psram`, `flash`, requiring
   `value` and `doc` for each key;
3. turns decimal or `"0x..."` values into uppercase `#define`s in
   `build/<preset>/gen/os_config.h` and decimal `CFG_<KEY>` CMake variables;
4. computes derived values: `SRAM_POOL_KB` per root, `VRAM_WINDOW_SIZE`,
   `TLB_MAX_THREAD_BINDS`, `DL_EXIDX_MAX`, `PSRAM_HEAP_BASE`,
   `PSRAM_HEAP_ROOT_KB`, `TLB_PSRAM_SWAP_OFF`, `CODE_ARENA_PAGES`;
5. validates constraints (pins 0..47, `frames_kb`/`frames_min_kb`
   multiple of 4 and ≤2048, `vram_window_mb ≤ l2_tables`,
   `guest_max_tasks ≥ max_procs`,
   stack/heap limits, pools hold defaults, app store 4 KB aligned inside
   flash, cache globals multiple of 4 KB when flash app cache is on without
   PSRAM, `code_arena_kb` 0–512 KB multiple of 4 leaving one default app in
   each profile pool, etc.).

Profile summary:

| Key | `pico2` | `weact-rp2350` |
|---|---|---|
| Flash / app store | 4 MB / 1 MB at `0x10300000` | 16 MB / 12 MB at `0x10400000` |
| Frames floor / usable TLB-pool arena | 64 KB floor; 160 KB ARM / 128 KB RV (40 / 32 × 4 KB) plus 64 KB SRAM code arena | 64 KB floor; 160 KB ARM / 120 KB RV (40 / 30 × 4 KB) plus 64 KB SRAM code arena |
| Max processes / guest tasks | 3 / 3 | 5 / 5 |
| Default stack / heap / thread stack | 8 / 4 / 2 KB | 12 / 6 / 3 KB |
| µOS++ API threads per process | 1 | 2 |
| SRAM pool ARM / RISC-V | configured 160 / 128 KB (effective 96 / 64 KB with 64 KB code arena) | configured 160 / 120 KB (effective 96 / 56 KB with 64 KB code arena) |
| `code_arena_kb` | 64 KB (16 SRAM pages) | 64 KB (16 SRAM pages) |
| L2 tables / VRAM window | 48 / 32 MB (96 KB pool) | 48 / 32 MB (96 KB pool) |
| Flash app cache / data files / libfile cache | 1 / 0 / 1 | 1 / 1 / 1 |
| SRAM cache globals | 24 KB | 24 KB |
| Fixed shared-VA data window | 4 MB at `0x61B00000`–`0x61EFFFFF` | 4 MB at `0x61B00000`–`0x61EFFFFF` |
| Default seeded files | 58 | 58 |
| Image end (58 seeds) ARM / RISC-V | `0x100f17a8` / `0x10103f18` | `0x100f250c` / `0x10104bd8` |

The link checks in `unix.ld` / `unix_rv.ld` enforce that the kernel image
ends below `app_store_base`, that `.rv_sup_xip` fits before the app store,
and that the RISC-V µOS++ heap stays above the 46 KB assert.

## 6. App, library and supervisor build rules

`cmake/guest-apps.cmake` looks up both compilers from `xpacks/.bin`
(`arm-none-eabi-*`, `riscv-none-elf-*`) and Python 3. It builds:

- **libunix** per ISA from `libunix/{crt0,sys,stdio,string}.c`, with
  `libgcc-app-arm.a`/`libgcc-app-rv.a` copies with the unwinder objects
  removed.
- **app_elf()** — compiles app source with the ISA's app flags
  (`-Os -ffreestanding -nostdlib -fno-pic`, ARM `-mlong-calls`, RISC-V
  `-mcmodel=medany -mno-relax -msmall-data-limit=0 -fno-asynchronous-unwind-tables
  -fno-unwind-tables`, C or C++ flags), links with libunix/libgcc into one
  relocatable object (`-r -Wl,--force-group-allocation -T
  tests/rp2350-unix-lite/apps/app_elf.ld`), and strips unused sections/attributes.
- **app_lib()** — same relocatable linking for `.lib` files, removing crt0
  and localizing libunix/libgcc symbols with `gen-lib-loc.py`.
- **math_lib()** — builds `m-arm.lib` / `m-riscv.lib` keeping only
  `sinf`, `cosf`, `logf`, `sqrtf`, `log` global.
- **sup_bin()** — builds the guest supervisor raw binary with the other
  ISA's compiler and runtime (`rv_sup` also extracts `unwind-dw2-fde.o`
  from libgcc and splits `.xip` into `rv_sup_xip.bin`).
- **Selection** — `APPS` accepts `all`, `none`, or app names (case- and
  `.elf`-insensitive; spaces/commas). `EXTRA_APPS` accepts absolute paths
  to prebuilt `.elf`/`.lib` files; they are added under their basename.
  Library fixtures are only built when a selected library test app needs
  them.
- **Seed header** — `seed-apps.py` generates
  `build/<preset>/gen/seed_apps.h` (ARM root) or `seed_apps_rv.h` (RISC-V
  root), containing the supervisor array(s), one `g_seed_appN[]` array per
  seeded file, and `g_seed_apps[]`/`SEED_NAPPS`. With the streamed flash
  app cache enabled (`flash_app_cache=1` on both profiles), seeded app
  files are limited by the selected app store (`app_store_mb × 1024 × 1024`:
  1 MB `pico2`, 12 MB `weact-rp2350`); with the cache off/disabled they are
  limited to `SRAM_POOL_KB × 1024 − 1` bytes (load into one pool block).
  `.lib` files up to 1 MB; names must be ≤63 chars and unique. `EXTRA_APPS`
  files are packed the same way. `main.cpp` includes this header, so the
  seeded files are part of the firmware image and are rewritten to FAT32 at
  every boot.

Standalone example apps (`calc`, `oper`, `tpc`, `tpc-split`, `cppdemo`,
`cppeh`, `libs`, …) use their own `Makefile`/`tests/rp2350-unix-mixt/elf-app.mk`
with the same SDK paths and flags; they are not part of the default
firmware unless added with `--app FILE`.

## 7. Build outputs and dependency flow

```
sources + config JSON
        │  cmake --preset ...
        ▼
build/<preset>/gen/os_config.h
        │
        ├─ app_elf/app_lib/sup_bin (both cross compilers)
        │        ▼
        │  build/<preset>/apps/*.ELF, *.LIB, rv_sup.bin/_xip.bin, arm_sup.bin
        │        │  seed-apps.py
        │        ▼
        │  build/<preset>/gen/seed_apps(.rv).h
        │        │
        ▼        ▼
main.cpp, fat32.cpp ---> ${OS_NAME}-objs ---> gen-uos-exports.py
        │                                      │
        │                                      ▼
        │                              build/<preset>/gen/uos_exports.S
        ▼
link with tlb_smmu + µOS++ board/kernel + SCL + libsupc++ + root linker script
        ▼
build/<preset>/rp2350-unix-lite.elf (ARM) or rp2350-unix-mixt-rv.elf (RISC-V)
build/<preset>/<name>.map
```

| Path under `build/<preset>/` | Contents |
|---|---|
| `rp2350-unix-lite.elf` / `rp2350-unix-mixt-rv.elf` | flashable firmware image |
| `<name>.map` | linker map |
| `gen/os_config.h` | generated profile constants |
| `gen/seed_apps.h` / `gen/seed_apps_rv.h` | embedded app/lib/supervisor byte arrays |
| `gen/uos_exports.S` | generated µOS++ export table for native apps |
| `apps/*.ELF`, `apps/*.LIB` | built app/library relocatable objects |
| `apps/*.elf.full`, `apps/*.lib.full` | unstripped intermediates |
| `apps/rv_sup.bin`, `apps/rv_sup_xip.bin`, `apps/arm_sup.bin` | guest supervisor binaries |
| `apps/libunix-arm/`, `apps/libunix-rv/` | libunix objects/archives |

Ninja dependency notes:

- Editing `os_config.json` / `os_config-weact-rp2350.json` triggers CMake
  reconfigure at the next build and regenerates `os_config.h`, affecting
  objects that include it and the seed header (which depends on
  `OS_CONFIG_H`).
- Editing an app/library source rebuilds that `.ELF`/`.LIB`, then the seed
  header and the kernel link.
- Editing `main.cpp`, `fat32.cpp`, `tlb_smmu` sources or headers rebuilds
  the kernel objects/link; editing `cmake/gen-uos-exports.py` regenerates
  the export table.
- Editing `CMakeLists.txt`, `cmake/*.cmake`, `CMakePresets.json` or the JSON
  files reconfigures automatically.

## 8. `shell.sh`: build, flash and host workflow

`./shell.sh` is the normal entry point:

- `--board pico2|weact-rp2350` chooses `BUILD_PRESET` (`arm`/`riscv` or
  `weact-arm`/`weact-riscv`) and OpenOCD `FLASHSIZE`;
  `--root arm|riscv` chooses the root. Both default to `pico2` / `arm`.
- It configures with explicit cache values (`-DBOARD_PROFILE`, `-DSYS_KHZ`,
  `-DSD_SPI_MHZ`, `-DSD_PIO_SDIO`, `-DINTERACTIVE_SHELL=ON`, `-DAPPS`,
  `-DEXTRA_APPS`) and builds with Ninja. `--test` implies `APPS=all`.
- It compares root + SHA-256 of the ELF with `build/.flashed`; unchanged
  images skip flashing but still reset the board. `--flash` forces a flash.
- OpenOCD performs a two-step rescue reset/flash using its
  `interface/cmsis-dap.cfg` and `target/rp2350.cfg` scripts (with
  `FLASHSIZE` set per board profile), then `shell.sh` runs `term.py`
  (plain), `mux.py` (split-screen TUI), `mux.py --pty`, or `--test`
  (`mux.py --test` + `test-shell.py`).
- Other modes: `--attach`, `--mux`, `--pty`, `--push FILE [REMOTE]`,
  `--pull REMOTE [LOCAL]`, `--cmd CMD`, `--dev /dev/ttyACMx`.

## 9. Rebuild / extend recipes

```sh
# configure and build one image
cmake --preset weact-arm && cmake --build --preset weact-arm -j4

# after changing a config JSON, CMake reconfigures automatically
cmake --build --preset arm -j4

# force a fresh configure in an existing build folder
cmake --fresh --preset arm

# from-scratch rebuild (keeps cloned sources/tools)
rm -rf build/arm build/riscv build/weact-arm build/weact-riscv
scripts/clone-deps.sh
cmake --preset arm && cmake --build --preset arm -j4

# add a prebuilt app to one image and push/run
cmake --preset arm -DAPPS=all -DEXTRA_APPS=/abs/path/myapp-arm.elf
cmake --build --preset arm -j4
./shell.sh --root arm --app /abs/path/myapp-arm.elf
```

To add a **built-in** app: put its source under the appropriate tree, add its
own `make`/`app_elf` entry (and an entry in `BUILTIN_APPS` or
`LIB_TEST_APPS` in `cmake/guest-apps.cmake`), and ensure its dependencies
are known to CMake so the seed header regenerates. To add a standalone
example app that is built with its own Makefile, use
`tests/rp2350-unix-mixt/elf-app.mk` as described in `docs/new_app.md`.


## 10. Project skills for coding agents

Project-level OpenCode skills live under `.opencode/skills/`:

- `.opencode/skills/pico2-unixmixt-dev/SKILL.md` — repository rules,
  profiles, memory/flash/SD layout, build/address bookkeeping, scheduler
  and guest behavior, docs and test workflow. Reference:
  `references/configuration-and-build-reference.md` (complete JSON keys,
  CMake options/flags, generated files, seed list, shell options).
- `.opencode/skills/unixmixt-portable-app/SKILL.md` — adding apps, shared
  libraries and `app_lib` integration for both ISAs, including Linux
  portability (see the `smp_mat_clean.c` / `smp_mat_cpp.cpp` pattern).
  Supporting references:
  `references/portable-shim-reference.md`,
  `references/app-lib-cmake-checklist.md` and
  `references/libunix-and-abi.md`.
- `.opencode/skills/unixmixt-dyn-dev/SKILL.md` — dyn-share/streamed-relocation
  kernel, memory/storage and profile work; references
  `configuration-and-build-reference.md` and
  `runtime-memory-storage-reference.md` (note: imported upstream defaults;
  project-specific values are in `pico2-unixmixt-dev`).
- `.opencode/skills/unixmixt-docs-and-tests/SKILL.md` — documentation,
  figure/PDF sync, and host/board test workflow.
- `.opencode/agents/unixmixt-app-builder.md` — agent definition for
  implementing new apps/libraries and `app_lib` integration, loading both
  app/portable skills, verifying Linux/host builds, rebuilding all four
  presets, checking ELF/needs/imports and updating docs/addresses.
- `.opencode/agents/unixmixt-os-developer.md` — OS/kernel/TLB/profile
  development agent (note: retained upstream reference text; always defer to
  `pico2-unixmixt-dev` and the selected JSON for current profile facts).
