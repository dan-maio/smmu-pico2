---
title: "Four ISA/root combinations: native and guest execution on Pico 2 / WeAct"
subtitle: "Scheduling, supervisor, library and memory rules for every ARM/RISC-V native/guest combination"
date: "22 December 2026"
---

> **Board profiles note:** This tree builds two no-PSRAM profiles from the same source and the selected JSON: **`pico2`** (default; standard Raspberry Pi Pico 2, RP2350A, 520 KB SRAM, 4 MB QSPI Flash, UART0 GPIO0/1, LED GPIO25, `os_config.json`) and **`weact-rp2350`** (WeAct RP2350B, 520 KB SRAM, 16 MB QSPI Flash, UART0 GPIO0/1, LED GPIO25, `os_config-weact-rp2350.json`). Both use microSD on **SPI0 GPIO16-19 (12 MHz)**; PSRAM-dependent features (PSRAM app area, PSRAM fast swap tier, PSRAM heap, PSRAM library windows) are **disabled** by `PICO2_NO_PSRAM=1`. Both profiles enable the **streamed flash app cache** (`flash_app_cache=1`, SCL patch 0007; code/exports in flash XIP, globals in the 24 KB SRAM cache-globals region) and the **FK_LIBFILE `.lib` cache**; `weact-rp2350` also enables **flash data files** (`flash put`, `sys_flash_map`/`mmap`) in its 12 MB app store at `0x10400000`, while `pico2` keeps data files disabled and uses its 1 MB app store at `0x10300000` for app/unit/libfile entries. Both have a **32 MB VRAM window** with **48 SRAM 2 KB page tables (96 KB)**, SHM at `0x61F00000` (1 MB) and the 4 MB fixed shared-library data window at `0x61B00000`–`0x61EFFFFF`. Both share one SRAM arena between TLB frames and the process pool with a 64 KB TLB floor (`frames_min_kb=64`). Unless stated otherwise, numbers below are the `pico2` profile: `max_procs = 3`, defaults 8 KB main stack / 4 KB heap / 2 KB thread stack, SRAM configured pools 160 KB ARM / 128 KB RISC-V (effective 96/64 KB with the 64 KB code arena), usable TLB/pool arena 160 KB ARM / 128 KB RISC-V (40 / 32 × 4 KB frames when the pool is empty) plus the 64 KB SRAM code arena carved from the same 224/192 KB s_sram storage, 58 seeded files. The `weact-rp2350` profile has `max_procs = 5`, defaults 12/6/3 KB, `uos_threads_per_proc = 2`, SRAM configured pools 160 KB ARM / 120 KB RISC-V (effective 96/56 KB with the 64 KB code arena), usable TLB/pool arena 160 KB ARM / 120 KB RISC-V (40 / 30 × 4 KB frames when the pool is empty) plus the 64 KB SRAM code arena carved from the same 224/184 KB s_sram storage, 16 MB Flash, and a 12 MB app store at `0x10400000`; 58 seeded files. Default 58-seed image ends: `pico2` ARM `0x100f17a8`, RISC-V `0x10103f18`; `weact-rp2350` ARM `0x100f250c`, RISC-V `0x10104bd8`; the workspace all-ten-fixture (68-seeded-file) build ends at `0x10138ed4` (pico2 ARM) / `0x1014b738` (pico2 RISC-V); `rv_sup_xip` is in a 64 KB slot at `0x102F0000`. See [`README-PICO2.md`](../README-PICO2.md) for the full profile summary. Build with `cmake --preset weact-arm` / `weact-riscv` or `./shell.sh --board weact-rp2350 --root arm|riscv`.

# .ELF apps: the four ARM / RISC-V combinations

This page explains, in plain words, what is special about an `.ELF` app in
each of the four cases: an app of one ISA (ARM or RISC-V) on a root of
the same or the other ISA. It describes the current tree (`/home/dan/Downloads/PICO2/mmu-pico2`, branch
`dyn-code-share-reloc`). For a step-by-step guide to writing an app, see
`new_app.md`. For the C++ design, see `cpp_apps_design.md`.

## 1. The words used here

- **Root.** The OS image the board boots: either the **ARM root** (both
  cores are Cortex-M33) or the **RISC-V root** (both cores are Hazard3).
  One source, `tests/rp2350-unix-lite/main.cpp`, builds both.
- **Native app.** An app of the root's ISA. µOS++ runs it as normal
  threads on either core.
- **Guest app.** An app of the other ISA. The RP2350 picks each core's
  ISA when the core starts. Core 0 always keeps the root's ISA. So a guest
  can only run on Core 1, after the OS switches Core 1 to the other ISA.
  A small **guest supervisor** then runs on Core 1:
  - `rv_sup` for RISC-V guests on the ARM root;
  - `arm_sup` for ARM guests on the RISC-V root.
- **Slot.** One of the process-table entries (`max_procs`: 3 on `pico2`,
  5 on `weact-rp2350`): bookkeeping only. On the streamed flash-cache path
  cached app code runs from its flash extent, globals live in the 24 KB
  SRAM cache-globals region, and one block of the SRAM pool (160 KB ARM /
  128 KB RISC-V on `pico2`; 160/120 KB on `weact-rp2350`) supplies heap and
  main stack, sized from `UNIX_APP_NEEDS` or the profile defaults (8/4/2 KB
  on `pico2`; 12/6/3 KB on `weact-rp2350`). On fallback / `UNIX_CODE_IN_SRAM`
  the whole app and its libraries use that pool block.

## 2. The four combinations at a glance

| | ARM app | RISC-V app |
|---|---|---|
| **ARM root** | native | guest on Core 1, under `rv_sup` |
| **RISC-V root** | guest on Core 1, under `arm_sup` | native |

The file name says nothing to the OS. The OS reads the ELF header's
`e_machine` field:

- 40 (`EM_ARM`) means an ARM app;
- 243 (`EM_RISCV`) means a RISC-V app.

If it matches the root's ISA, the app is native; otherwise it is a guest
(`main.cpp`: `is_guest_app = (machine == 243) != ROOT_RV`).

By convention, the ARM build of an app is `name-arm.elf` and the RISC-V
build is `name-riscv.elf`. Both come from the same source. The older
library test apps list their libraries before the ISA
(`name-lib1-lib2-arm.elf`), but the name is only a label: `exec` finds an
app's libraries from its undefined symbols (`sa-arm.elf`, `libraries.md`).

## 3. What is the same in all four cases

### 3.1 The file

- An app is an **ELF relocatable object** (`ET_REL`): a partial link
  (`-r`), not an executable. Anything else is refused, with the message
  "is not an .ELF app".
- An ELF file for another machine is refused too, with "for neither ARM
  nor RISC-V".
- The linker script `apps/app_elf.ld` merges the many small sections of
  C/C++ into a few. The loader takes at most **64 sections**
  (`MAX_SECTIONS`).
- `app_entry` is the entry point. It comes from libunix's `crt0.c`, which
  calls `main (argc, argv)`. The OS refuses a file with no `app_entry`
  symbol.

### 3.2 Loading (always on Core 0)

The loader is SCL's `scl::reloc`, running on Core 0. Core 0 loads guests
too, before Core 1 runs them. The steps (`exec` in `main.cpp`):

On both no-PSRAM profiles (`pico2` and `weact-rp2350`) the **streamed flash
cache is active** (`flash_app_cache=1`, SCL patch 0007):

1. Open the app and needed `.lib` files as byte sources (FAT32 file and
   cached `FK_LIBFILE` copies in the flash app store; no whole-file copy).
2. Scan symbols and sections; measure exact code/data/exidx sizes with
   `measure_split_set_no_init()`. `.unix_share` libraries use global
   fixed-VA `FK_LIBSHARE` units; all other libraries link with the app.
3. Allocate one flash extent in the app store and a globals block in the
   24 KB SRAM cache-globals region; take an SRAM pool block for heap + main
   stack.
4. Stream-relocate code and exports into the flash extent
   (`load_split_set_stream_no_init()`), relocate data into the globals
   block, and apply relocations. A cache hit reuses the extent and copies
   the initial globals from the stored template.
5. The catalogue/app files are not kept in SRAM; the pool block holds only
   heap + stack (plus a fault/fallback block).

**Fallback / `UNIX_CODE_IN_SRAM`** (cache off/failed): read the app file
into the largest free block of the SRAM pool, scan/read `.lib` files below
it, check that placed code + libraries + globals + heap + stack fit with
`elf_placed_bytes` / `elf_split_bytes`, then link the whole group in that
block (`load_split_set_no_init` / `load_split_no_init`, else
`load_no_init`). The block shrinks to what the process keeps (code,
library globals/header, globals, heap, stack).

On the upstream PSRAM build (`reloc::load_split_no_init`): read the file
into the PSRAM app area gap, place code there and globals in a separate
pool block; shared-library globals go to the slot's PSRAM window. That
PSRAM layout is disabled by `PICO2_NO_PSRAM=1`.

### 3.2.1 Paged and overlay loading in all four combinations

The code-treatment layer works across all four native/guest combinations on
the no-PSRAM profiles when `code_arena_kb > 0` (current `64` = 16 SRAM
arena pages; `0` disables it and makes paged apps use the ordinary
loader/cache path):

- **Same loader for native and guest apps.** Core 0 reads the FAT file,
  measures the page-separated layout (`paged_elf_layout()`), and either
  reuses a cached Flash-backed `FK_APP` entry or stream-links the app with
  SCL patch 0007 into a new persistent Flash extent and fixed `code_base`
  span in the 64 KB SRAM code arena. Native ARM on the ARM root, native
  RISC-V on the RISC-V root, RISC-V guests on the ARM root and ARM guests
  on the RISC-V root all use this path. The Flash app cache must be usable;
  unlike the upstream PSRAM board there is no PSRAM app-area fallback.
- **Same layout rules:** single module (no `.lib` imports), page-separated
  `.text`/`.rodata`, every retained function starting on a 4 KB boundary
  (`-O2 -falign-functions=4096`; `app_elf_paged.ld` with `SUBALIGN(4096)`
  and kept `.rodata.paged_align`). Fixed `.rodata`/`.unix_needs`/exidx pages
  are installed `RESIDENT` + `PINNED`; executable-only pages are `STUBBED`
  RX pages that fault in from Flash XIP → 4 KB SRAM `s_code_stage` →
  executable SRAM arena (CRC-32 manifest checked before install, installed
  bytes verified with `memcmp`, `cpu_mb`/`cpu_sync_i` for instruction sync).
  A page mixing executable and fixed bytes stays resident. Initial globals
  live in a persistent block of the 24 KB SRAM cache-globals region.
- **Fault transport differs:** native ARM uses the UsageFault hook
  (`tlb_usagefault_hook`); native RISC-V the illegal-instruction hook in
  `tlb_emulate_rv.c`; a guest traps on Core 1 and forwards the stacked PC/
  mepc as `RV_RPC_CODE_FAULT` (mailbox opcode 30) to Core 0, which loads the
  page in the shared arena and returns success so the supervisor retries the
  same instruction. One arena can hold mixed ARM/RISC-V spans using
  per-span trap-stub ISAs.
- **Overlays are explicit in all four:** ABI v2 `.unix_needs` adds
  `.overlay_pages` (28-byte record; v1 accepted with 0). A paged app
  reserves a trailing fixed window and calls `sys_overlay_load(name)` (guest
  RPC `RV_RPC_OVERLAY_LOAD = 31`) for read-only `UNIX_CODE_OVERLAY` images.
  Each overlay is cached in its own Flash `FK_APP` entry (`overlay = 1`,
  per-page CRC manifest), remapped into the window with
  `code_vmem_remap_pages()`, and its fixed pages installed/pinned. Old
  overlay pointers become invalid; reloading the active overlay is a no-op
  returning the same entry; guest overlay Flash writes park the supervisor on
  `sup_halt_req` while Core 0 performs the XIP-off write. Direct `exec` of
  an overlay image is rejected.
- **Lifecycle/cleanup:** exit/kill frees the live arena span, backing token
  and descriptors while leaving the persistent Flash entry and SRAM
  cache-globals block cached for reuse; stale build/root/layout entries are
  dropped at boot. `code limit N`/`code evict` exercise LRU refill;
  `flash check` verifies paged/overlay bounds and every page CRC.

This adds a third code-placement option beyond the normal cached/fallback
paths in §3.2: on these 64 KB-arena boards, overlays are the practical way
to run a logical paged app larger than 16 pages (the A/B fixture's 21
logical pages exceed the 16-page arena). Ordinary apps with libraries/C++
runtime stay on the cached Flash-XIP path. See `code-vmem-smmu.md` §11 and
`docs/new_app.md` §7.3.

### 3.3 Relocations: they depend on the app's ISA, not on the root

| | ARM app | RISC-V app |
|---|---|---|
| Relocation sections | `SHT_REL` (addend stored in the code) | `SHT_RELA` (explicit addend) |
| Notes | Thumb branches handled as Thumb; a branch out of range is an error, so apps are built with `-mlong-calls` | each `PCREL_LO12_I/_S` is matched with the `PCREL_HI20` at the address it names; `R_RISCV_RELAX` and `R_RISCV_ALIGN` are ignored (no relaxation: apps are built with `-mno-relax`) |
| Unwind table | the loader merges all `.ARM.exidx` sections into one sorted table at the end of the placed image and registers it (for an ARM guest, Core 0 also passes that table to Core 1) | none (`.eh_frame` is dropped by `app_elf.ld`) |

The RISC-V applier is `include/reloc/riscv-reloc.hpp` (SCL patch 0003).
Besides the PC-relative pairs, it handles the absolute `HI20/LO12`
relocations, `BRANCH`, `JAL`, `CALL`, the compressed branches and jumps,
and the `ADD/SUB/SET` arithmetic relocations.

### 3.4 Calling the OS

- The OS passes a `unix_api_t` table to `app_entry (sys, arg)`. `crt0`
  stores it in `__unix_sys`. libunix's calls (`printf`, `mmap`,
  `sys_thread_create`, ...) all go through it.
- `arg` points to the command line (`unix_args_t`) in the slot, for
  `main (argc, argv)`.
- **Native app:** the table is the root's own. A call is a plain function
  call.
- **Guest app:** the table belongs to the supervisor on Core 1. Most calls
  become a request in the **mailbox at `0x2007F000`**, served by Core 0.
  The mailbox handles one request at a time.

### 3.5 Virtual memory (the `0x60000000`–`0x61FFFFFF` window)

In all four cases the hardware blocks this window, every access traps, and
the trap handler emulates the instruction. The data is the same memory,
ASID and swap whichever core does it.

| | How the access is trapped | Who serves it |
|---|---|---|
| Native ARM (ARM root) | MPU region, on whichever core runs the app | `libtlb_smmu` (Arm) on that core |
| Native RISC-V (RISC-V root) | locked PMP region | `libtlb_smmu` (RISC-V) on that core |
| RISC-V guest (ARM root) | locked PMP window set by `rv_sup`; it emulates RV32I/C/A loads, stores, LR/SC and AMOs | sent through the mailbox to Core 0 |
| ARM guest (RISC-V root) | two MPU regions set by `arm_sup`; it emulates Thumb-16, Thumb-32, VFP and LDREX/STREX accesses | sent through the mailbox to Core 0 |

For guests, every trapped access is a round trip between the cores, so it
is slower. `sys_vread` / `sys_vwrite` (one call per block) help most there.

### 3.6 Size limits

- On Pico 2 (no PSRAM): the file, all library files of the ISA read while
  scanning, and what the loader places (code + libraries' code/globals/
  header + app globals + merged unwind table) + heap + main stack must fit
  in the pool's largest free block (160 KB ARM / 128 KB RISC-V).
- Built-in/test apps: at most the root's pool − 1 byte (163,839 ARM /
  131,071 RISC-V). Pushed files: at most 128 KB (`xfer.py`; `rx`/`tx`
  borrow the pool's largest free block).
- The main stack is 8 KB (default) unless the app declares another size;
  `mat-arm`/`mat-riscv` declare 16 KB. The second-thread stack is 2 KB
  default, heap 4 KB default.
- Upstream PSRAM boards: the file uses the PSRAM app area gap (up to 512 KB)
  and globals/heap/stack use one pool block.

## 4. Each combination in detail

### 4.1 ARM app on the ARM root (native)

- **Runs on:** either core, as µOS++ threads.
- **Threads:** `thread_create` gives one extra thread, so at most 2 per
  app. They can run on both cores at once.
- **Floating point:** the hardware FPU (`-mfloat-abi=hard`,
  `fpv5-sp-d16`).
- **Imports:** a full C++ runtime in the OS (the RISC-V root gives its
  native RISC-V apps the same, 4.2). An app may import, by name, from the
  OS export table (`g_app_exports` in `main.cpp`):
  - `new`/`delete` and `malloc`/`free`, on the slot heap;
  - `atexit`, `__aeabi_atexit` and `__cxa_atexit`;
  - `__cxa_guard_*`;
  - the memory helpers;
  - exceptions and RTTI: the OS links libsupc++ and the ARM EHABI unwinder
    once;
  - and the exports of its libraries (`libraries.md`).

  An import that neither the OS nor a library gives is refused at load.
- **Constructors and destructors:** run in the app's own thread, before
  and after `app_entry`. Destructors run in reverse order: the atexit list
  first, then `.fini_array`.
- **Exceptions:** state per app thread. An uncaught exception ends the
  app, not the OS.
- **Examples:** `cppdemo-arm.elf` (globals, `new`/`delete`, virtual calls) and
  `cppeh-arm.elf` (exceptions, RTTI).

### 4.2 RISC-V app on the RISC-V root (native)

- **Runs on:** either core, as µOS++ threads, like 4.1. It also gets 2
  threads (for example `smp-riscv.elf`).
- **Floating point:** Hazard3 has no FPU. Floats are done in software by
  libgcc, linked into each app. That is about 7 KB per app when `printf`
  with `%f` is used, so RISC-V apps are bigger: 20–30 KB against 5–9 KB
  for ARM.
- **Imports:** the same runtime as 4.1, from the RISC-V root's OS
  (`ELF_NATIVE_RT` is on both roots): `new`/`delete` and
  `malloc`/`free`/`calloc`/`realloc` on the slot heap, `atexit` and
  `__cxa_atexit`, `__cxa_guard_*`, the memory helpers, 5 math functions
  (`sinf`, `cosf`, `logf`, `sqrtf`, `log`), exceptions and RTTI (the full
  libsupc++ and libgcc's DWARF unwinder, linked into the kernel once,
  about 32 KB of flash), `__register_frame_info` /
  `__deregister_frame_info`; and the exports of its libraries.
- **Exceptions:** RISC-V unwinds with DWARF frame tables (`.eh_frame`),
  not ARM's sorted `.ARM.exidx`.
  - A module (app or library) built with exceptions links the toolchain's
    `crtbegin.o` first and `crtend.o` last (`libunix/build-rv/crtbegin-rv.o`,
    `crtend-rv.o`) and keeps `.eh_frame` (`apps/app_elf_eh.ld`).
    crtbegin's constructor registers the module's tables, its destructor
    drops them.
  - The OS keeps the list of each process's tables in the process's heap
    (no fixed 18 cap; was up to 18) and drops what is left when the process
    ends (killed, a fault, an uncaught exception), before its memory is
    reused.
  - The kernel registers its own tables at boot; the two cores' lookups
    are serialised (`_Unwind_Find_FDE`, wrapped at link time).
  - An uncaught exception ends the app, not the OS.
- **Constructors and destructors:** as in 4.1, in the app's own thread.
- **Heap:** the slot heap (4 KB by default on Pico 2), which grows from
  the SRAM pool (no PSRAM heap area on Pico 2).
- **Examples:** `cyc-fmif-c1-c2-cpp3-riscv.elf`, `eh-cppeh-ehx-riscv.elf`,
  `sh-cppsh-riscv.elf`, `sa-riscv.elf` (`libraries.md`).

### 4.3 RISC-V app on the ARM root (guest, Core 1, `rv_sup`)

- **Runs on:** Core 1 only, switched to Hazard3.
  - The switch happens when the first guest starts; Core 1 returns to
    µOS++ when the last guest ends.
  - While guests run, the native apps run on Core 0 only.
- **Scheduling:** `rv_sup`'s cooperative round-robin, up to `guest_max_tasks` guests (3 on Pico 2). A
  guest gives up Core 1 only when it calls `yield`, `sleep` or a blocking
  read. Long loops must sleep or yield.
- **Threads:** none: `thread_create` returns -1.
- **Floating point:** software (libgcc), as in 4.2.
- **Imports:** `rv_sup`'s table (85 names, `shared/rv_sup_exports.h`): the
  same runtime as 4.2 (heap, `new`/`delete`, `atexit`, guards, exceptions,
  RTTI, the frame-table functions), `__unix_exit` and `__errno` (one per
  task); and its libraries' exports (`*-riscv.lib`). Math comes from
  `m-riscv.lib`.
- **Where the runtime is:** `rv_sup` has two parts.
  - 8 KB of SRAM at `0x2007C000`: the supervisor and the C core (heap,
    exit, errno, atexit; `rv_rt.c`).
  - libsupc++, libgcc's DWARF unwinder and their own frame tables, 33.8 KB,
    in flash at `0x102F0000` (`rv_sup_xip.bin`, part of the ARM root's
    image). Core 1 is parked in SRAM while flash is written, as for the
    cached guest apps that already run from flash.
- **Constructors/destructors:** run by `rv_sup` on Core 1
  (`rv_task_run`): the libraries' constructors, the app's, `app_entry`,
  then the atexit list and the destructors in reverse.
- **Exceptions:** per-task state; exception objects on the slot heap.
  Each module registers its frame tables from its crtbegin constructor;
  `rv_sup` keeps each task's list and drops what is left when the task
  ends. The lookup is linear: libgcc would sort the tables with `malloc`
  on the first throw, which `rv_sup` refuses (a heap of one task would
  hold a table shared by all). An uncaught exception or
  `std::terminate` ends only that task (`[RISC-V guest] fatal: ...`).
- **Heap:** the slot heap, fixed: what the app declares (4 KB by
  default on Pico 2). It doesn't grow.
- **OS calls:** `rv_sup`'s table, through the mailbox. Core 0 writes it
  into the app's `__unix_sys` at load (the table's address is the word at
  `0x2007C1FC`), so constructors can already print.

### 4.4 ARM app on the RISC-V root (guest, Core 1, `arm_sup`)

- **Runs on:** Core 1 only, switched to Cortex-M33. Same switching rules
  as 4.3.
- **Scheduling:** `arm_sup`'s cooperative round-robin, up to `guest_max_tasks` guests (3 on Pico 2).
- **Threads:** none: `thread_create` returns -1. This is why `smp-arm.elf`
  (two threads) stops at once with exit -2 on this root, and why the board
  tests use `smp-riscv.elf` there.
- **Floating point:** the hardware FPU. `arm_sup` enables it and saves the
  FP registers when it switches tasks.
- **OS calls:** `arm_sup`'s `g_arm_api` table, through the mailbox.
- **C++ runtime: in `arm_sup` (tested in QEMU and on the board: the
  RISC-V root's self-test runs `cppdemo-arm.elf` and `cppeh-arm.elf` as
  guests).** ARM guests now get the same C++ runtime as native ARM apps,
  but it runs on Core 1, inside `arm_sup` (`arm_sup/arm_rt.c`). A call is
  a plain function call on the same core, not a round trip to Core 0.
  - **Allocation:** `new` / `delete` and `malloc` / `free` on the slot
    heap (4 KB by default on Pico 2, after its globals in its pool block).
  - **Global objects:** `atexit` / `__aeabi_atexit` / `__cxa_atexit`, and
    `__cxa_guard_*` for function-local statics. The guards need no lock,
    because Core 1 runs one guest at a time.
  - **Constructors and destructors:** `arm_task_run` runs `.init_array`,
    then `app_entry`, then the atexit list and `.fini_array`.
  - **Exceptions and RTTI:** the full libsupc++ and libgcc's ARM EHABI
    unwinder are linked into `arm_sup`. The unwinder has to run on Core 1,
    because it walks the ARM app's own registers and stack.
    - Each task has its own exception state (`__cxa_get_globals`).
    - Exception objects go on the slot heap.
    - An uncaught exception, or `std::terminate`, ends only that task, as
      if it returned -1. It prints `[ARM guest] fatal: ...`.
    - `__gnu_Unwind_Find_exidx` in `arm_sup` returns the app's sorted
      `.ARM.exidx` table. Core 0 takes that table from SCL's registry at
      load and passes it in the task slot.
- **How the app links to it:**
  - The names are one list in `shared/arm_sup_exports.h`.
  - `arm_exports.c` builds the table of addresses, and word 7 of
    `arm_sup`'s vector table points to it.
  - Core 0 links the guest's undefined symbols against that table, which
    it reads from the `arm_sup` image before Core 1 starts.
  - Word 8 is `&g_arm_api`. Core 0 writes it into the app's `__unix_sys`
    at load, so constructors can already print.
- **Mailbox:** the heap bounds, the `.init_array` / `.fini_array` and the
  unwind table go through new fields of the mailbox task slot
  (`rv_task_slot_t`, now 80 bytes with the libraries' fields, checked at compile time in both
  `rv_bridge.h` and `guest_bridge.h`).
- **Memory cost:** `arm_sup.bin` is about 19 KB (19,140 B on `pico2`,
  19,148 B on WeAct in the current build) in its 20 KB slot at
  `0x2007A000`, built with `--gc-sections`.
  - The RISC-V root's RAM in `unix_rv.ld` went from 496 KB to 488 KB.
  - Its µOS++ heap is 51,264 B (~54 KB) in the current `pico2` build
    (59,296 B on `weact-rp2350`, up to `0x2007A000`); the upstream `--all`
    self-test used 56,992 B with a 41,600 B peak (9.17).
- **QEMU results:**
  - `cppdemo-arm.elf` reports 0 failed checks, and its heap is fully freed at
    the end.
  - `cppeh-arm.elf` reports 0 failed checks: throw/catch, a 6-frame unwind
    running destructors, rethrow, `dynamic_cast` and `typeid`.
  - An uncaught throw ends the task with -1.

## 5. Side-by-side summary

| | ARM on ARM root | RISC-V on RISC-V root | RISC-V on ARM root | ARM on RISC-V root |
|---|---|---|---|---|
| Kind | native | native | guest (`rv_sup`) | guest (`arm_sup`) |
| Cores | 0 and 1 | 0 and 1 | 1 only | 1 only |
| Threads per app | 2 | 2 | 1 | 1 |
| Scheduling | µOS++, preemptive | µOS++, preemptive | cooperative | cooperative |
| Relocations | `SHT_REL` | `SHT_RELA` | `SHT_RELA` | `SHT_REL` |
| Floats | hardware FPU | libgcc (software) | libgcc (software) | hardware FPU |
| Imports | full C++ runtime (with exceptions), in the OS; its libraries | full C++ runtime (with exceptions), in the OS; 5 math functions; its libraries | full C++ runtime (with exceptions), in `rv_sup` on Core 1; its libraries | full C++ runtime (with exceptions), in `arm_sup` on Core 1; its libraries |
| Unwind tables | `.ARM.exidx`, sorted, in SCL's registry | DWARF `.eh_frame`, registered by each module | DWARF `.eh_frame`, registered by each module (linear lookup) | `.ARM.exidx`, passed in the task slot |
| Constructors / destructors | yes | yes | yes, run by `rv_sup` | yes, run by `arm_sup` |
| Slot heap (`new`, `malloc`) | yes, grows (SRAM pool only on Pico 2) | yes, grows (SRAM pool) | yes, fixed | yes, fixed |
| OS calls | direct | direct | mailbox `0x2007F000` | mailbox `0x2007F000` |
| VRAM traps | MPU, local | PMP, local | PMP on Core 1, served by Core 0 | MPU on Core 1, served by Core 0 |

All four combinations can use the normal streamed Flash cache and the
`UNIX_CODE_IN_SRAM` whole-app SRAM block; native and guest apps alike can
opt into `UNIX_CODE_PAGED` plus `.overlay_pages`/`UNIX_CODE_OVERLAY` when
`code_arena_kb > 0`. The main differences remain the runtime (OS vs
supervisor), fault transport (local hook vs mailbox RPC), scheduling/thread
availability and the missing `.lib` support inside paged apps.

## 6. Building an app for each ISA

- Every app Makefile in `tests/rp2350-unix-mixt/` includes `elf-app.mk`.
  It sets the compilers (in `xpacks/.bin`) and the flags.
- **Both ISAs:** `-Os -ffreestanding -nostdlib -fno-pic`, a partial link
  (`-r -Wl,--force-group-allocation -T apps/app_elf.ld`), then `objcopy`
  to strip what the loader doesn't use.
- **ARM:** `-mcpu=cortex-m33 -mthumb -mfloat-abi=hard -mfpu=fpv5-sp-d16
  -mlong-calls`. It links with `libunix/build-arm/`:
  - `crt0-arm.o`;
  - `libunix-arm.a`;
  - `libgcc-app-arm.a` (libgcc without its unwinder: the unwinder lives in
    the OS).
- **RISC-V:** `-march=rv32imac_zicsr_zifencei_zba_zbb_zbs -mabi=ilp32
  -mcmodel=medany -mno-relax -msmall-data-limit=0`, no unwind tables
  unless built with exceptions. It links with `libunix/build-rv/`:
  `crt0-rv.o`, `libunix-rv.a`, and `-lgcc` (it carries the soft-float
  code); the libraries link `libgcc-app-rv.a` instead (libgcc without its
  unwinder, which lives in the OS and in `rv_sup`).
- **C++:**
  - Without exceptions (both ISAs): `CXX_FLAGS`: no exceptions, no RTTI,
    no guarded statics, no `__cxa_atexit`.
  - With exceptions and RTTI: `EH_FLAGS`. On RISC-V also `crtbegin-rv.o`
    first, `crtend-rv.o` last and `-T apps/app_elf_eh.ld`, which keeps
    `.eh_frame` (`RV_EH_FLAGS` in `libs/Makefile`, `libraries.md`).
  - ARM apps that use the OS runtime (`cppdemo/`, `cppeh/`) use their own
    flags.
- The OS's built-in apps are built the same way by CMake
  (`cmake/guest-apps.cmake`: `app_elf`, and `libunix-arm` / `libunix-rv`
  in the build folder).

## 7. Putting apps on the card

- **`./shell.sh --app` / `--all`** put apps on the card at build time.
  On the no-PSRAM profiles `--all` (the default) builds the 58 seeded
  files: 14 built-in apps, 6 mat/smp_mat solvers, 2 `shm_cpp` apps, 14
  shared-library test apps and 22 `.lib` fixtures (it does not run the
  Makefiles of the example folders). Use `--app FILE` to add prebuilt
  example apps such as `oper/` or `tpc/`.
- **`./shell.sh --push FILE`** sends one file over the serial line. The
  limit is 128 KB per file (`xfer.py`: the selected profile's pool limit;
  a library built in with `--app` / `--all` may be up to 1 MB). On the
  no-PSRAM profiles ordinary cached apps run from their flash extent with
  globals in the 24 KB SRAM region; the upstream PSRAM app-area 256 KB code
  limit does not apply (`libc-riscv.lib` is a 560 KB file, 176 KB linked).
  - The board has no fixed transfer buffer: `rx` / `tx` borrow the largest
    free block of the SRAM pool, shrunk to the file.
  - So the transfer fails when running apps leave no block big enough.
  - The earlier fixed 40 KB buffer took the RISC-V root's heap down to
    16.5 KB. That was too little for µOS++'s start-up stacks, and the root
    printed nothing.

## 8. What the tests cover on each root

On both no-PSRAM profiles the lean boot (`PICO2_NO_PSRAM=1`) skips the
full upstream PSRAM/flash self-test and enters the interactive shell after
initializing clocks/UART/LED, Core 1 SMP, SD/FAT32, the streamed flash app
store, the 32 MB VRAM window with 48 SRAM 2 KB page tables (96 KB), and
seeding the default 58 files (14 built-in apps, 6 mat/smp_mat solvers, 2
`shm_cpp` apps, 14 shared-library test apps, 22 `.lib` fixtures).

Host-driven tests:

- `./shell.sh --board pico2|weact-rp2350 --root arm|riscv --test` run
  `mux.py --test` (dynamic PTY windows, SHM IPC, keyboard, kill, `free`
  reports all arena frames free: 40/40 ARM, 32/32 Pico 2 RV, 30/30 WeAct
  RV idle) and `test-shell.py` (shell, FAT32, `vtest`, `shm_cpp`, `shx`,
  and the 14 shared-library app tests, `shm` at `0x61f00000`, line
  editing). Validated on WeAct: `mux.py --test` 19/19 and `test-shell.py`
  46/46 on all four board/root combinations (`pico2`/`weact-rp2350` ×
  ARM/RISC-V).
- `test-shell.py ... --mat` waits for `mat-arm.elf` and `mat-riscv.elf`
  plus the native-root `smp_mat_clean` and `smp_mat_cpp` two-thread solvers
  (up to 300 s each; requires raw swap Partition 2).

The upstream self-test code remains in `main.cpp` for the PSRAM build
(ARM 285 / RISC-V 281 checks with `--all`, 52 apps + 34 libraries). The
no-PSRAM images seed the 58-file default set and skip those extra checks.

## 9. Limitations: why they exist, and how they could be removed

Each limitation below has three parts: what it is, why it exists (the cause
in the code or the hardware), and how it could be removed or relaxed, with
the cost.

### 9.1 Three processes

- **What:** at most 3 apps at a time by default (`max_procs = 3`,
  `guest_max_tasks = 3` in `os_config.json`; `kMaxProcs`, `RV_MAX_TASKS`).
- **Why:** each process has a fixed table entry (about 3 KB of SRAM) and the
  mailbox holds at most 11 guest tasks; process memory comes from the shared
  SRAM pool (160 KB ARM / 128 KB RISC-V).
- **How to relax:** raise `max_procs` and `guest_max_tasks` together (up to
  11). More processes share the same pool; only 8 terminal channels exist (a
  9th app runs without a `mux` terminal). On Pico 2 each block also holds the
  app's code and libraries, so raising it above 3 reduces room for apps.

### 9.2 The SRAM pool and flash cache (no-PSRAM profiles)

There is no PSRAM app area. Cached apps' code lives in the flash app store,
their globals in the 24 KB SRAM cache-globals region, and their heap/stack
in the shared SRAM arena (floor 64 KB; 40/32 Pico 2 ARM/RV, 40/30 WeAct
ARM/RV frames when idle). Fallback/`UNIX_CODE_IN_SRAM` loads use one pool
block for code + libraries + globals + heap + stack.

- **What:** the sum of all running apps' pool blocks must fit in the pool
  (160 KB ARM / 128 KB RV Pico 2; 160/120 KB WeAct); fallback apps need
  their file, linked code, libraries, globals, heap and stack in one free
  block.
- **Why:** `exec` reads the file and needed library files into the pool's
  largest free block, then places linked code and data below them; no other
  buffer is used, so loading costs no extra SRAM.
- **How to relax:** tune `sram_pool_kb_arm` / `sram_pool_kb_riscv` in
  `os_config.json` (ARM has little spare; RISC-V each KB comes off µOS++
  heap). Reading files section by section would drop the file limit but
  needs loader changes. Upstream PSRAM boards lift code out of the pool into
  the PSRAM app area / flash cache.

### 9.3 8 KB stack (2 KB for the second thread)

- **What:** on `pico2` the default main stack is 8 KB, heap 4 KB and
  second-thread stack 2 KB (`weact-rp2350`: 12/6/3 KB);
  `mat-arm`/`mat-riscv` declare 16 KB.
- **Why:** the defaults of the selected `os_config*.json`
  (`default_stack_kb`, `default_heap_kb`, `thread_stack_kb`); an app may
  declare other sizes with `UNIX_APP_NEEDS`
  (up to 64 KB each). Nothing detects an overflow.
- **How to relax:** declare a bigger stack in the app (it costs pool
  space while the app runs). Big data belongs in virtual memory (`mmap`,
  `sys_vmalloc`) instead.

### 9.4 Two threads per native app

- **What:** `thread_create` gives one extra thread, no more
  (`kMaxThreadsPerProc = 2` on guests/native RISC-V; on the ARM root a
  native app has `2 + uos_threads_per_proc = 3` slots, one of which is the
  optional µOS++ API thread).
- **Why:** the second thread's stack is one pool block, and the
  per-thread state of the `sys` threads (`th[0..1]`, `eh_globals`) is sized
  for 2. (On the ARM root an app may create `uos_threads_per_proc` more
  threads through the µOS++ API, with stacks from its heap.)
- **How to relax:** more pool blocks per process, or stacks taken from
  the app's heap, as the µOS++ API does. µOS++ itself has no such limit.

### 9.5 Guests: cooperative, no threads, Core 1 only

- **What:**
  - a guest gets no extra thread (`thread_create` returns -1);
  - a guest keeps Core 1 until it calls `yield`, `sleep` or a blocking
    read;
  - all guests share Core 1.
- **Why:**
  - Core 0 must keep the root's ISA, so the other ISA only exists on
    Core 1.
  - The supervisors (`rv_sup`, `arm_sup`) are small on purpose: a simple
    round-robin that switches only when the app calls in, with no timer
    interrupt and no thread support.
- **How to relax:**
  - A timer interrupt in the supervisor would give preemption, at the
    cost of saving full contexts on each tick.
  - Threads for guests would need a second stack per guest and a
    `thread_create` in the supervisor.
  - Both are moderate work in the supervisor alone.

### 9.6 Core 1 leaves the native scheduler while a guest runs

- **What:** when the first guest starts, Core 1 switches ISA and stops
  running native threads. Native apps then share Core 0 only, until the
  last guest ends.
- **Why:**
  - The ISA of a core is fixed until that core restarts (`ARCHSEL`).
  - µOS++ on this root is compiled for one ISA, so it can't schedule
    threads on a core of the other ISA.
- **How to relax:** a scheduler that spans both ISAs would need two kernel
  builds sharing one scheduler state. That is a large project. A cheaper
  middle way: switch Core 1 back between guest bursts, but each switch
  restarts Core 1.

### 9.7 One guest ISA at a time

- **What:** Core 1 runs either guests or native threads, never a mix. On a
  given root the guest ISA is always the other one.
- **Why:** the same as 9.6: one ISA per core at a time.
- **How to relax:** not possible on this chip with two cores.

### 9.8 Virtual memory access from guests is slow

- **What:** each load or store of a guest in `0x60000000`–`0x61FFFFFF`
  traps. The supervisor decodes the instruction and sends the access to
  Core 0 through the mailbox.
- **Why:**
  - The guest's core can't run the soft-MMU library: that library is in
    Core 0's ISA and holds Core 0's page tables.
  - So every access becomes a round trip between the cores (one RPC per
    value).
- **Partial instruction coverage:**
  - `arm_sup` decodes the common Thumb-16 and Thumb-32 loads and stores,
    LDRD/STRD, LDM/STM, VLDR/VSTR/VLDM/VSTM and the exclusive and
    acquire/release forms.
  - `rv_sup` decodes RV32I, RV32C and RV32A.
  - An access it can't decode (for example a PC-relative load into the
    window) ends the task with exit -99.
- **How to relax:**
  - Use `sys_vread` / `sys_vwrite` for blocks (one call per block). This
    is available now.
  - A small TLB on Core 1 that maps a resident page straight into an SRAM
    frame would avoid most round trips, but both cores would then have to
    keep the page tables in step.
  - New instructions can be added to the decoders one by one.

### 9.9 One mailbox for all guest calls

- **What:** the mailbox at `0x2007F000` holds one request at a time. Core 0
  serves it in bursts of up to 16 requests, then lets its own threads run.
- **Why:** simple and safe. Only one guest runs at a time on Core 1, so
  one request slot was enough.
- **How to relax:** a ring of requests, or an inter-core FIFO interrupt
  instead of polling. The gain is small while guests are cooperative.

### 9.10 RISC-V: soft float, and `printf("%f")` size

- **What:** RISC-V apps do floating point in software. A RISC-V app that
  uses `printf` with `%f` carries about 7 KB of libgcc code, so RISC-V
  apps are 20–30 KB against 5–9 KB for ARM.
- **Why:** Hazard3 has no FPU, and each app links its own libgcc (apps
  share code only through libraries).
- **How to relax:**
  - A `printf` without `%f` (a libunix option) would save most of the
    7 KB.
  - Exporting the soft-float routines from the OS, as both roots export
    their C++ runtime, or from a shared library, would remove them from
    every app.

### 9.11 RISC-V guests: a linear frame lookup

- **What:**
  - (its heap now grows: `RV_RPC_HEAP_GROW`, Core 0 gives regions as for
    native apps)
  - a throw in a RISC-V guest searches the frame tables of all modules
    in turn, not a sorted table.
- **Why:**
  - libgcc sorts the tables with `malloc` on the first lookup; in `rv_sup`
    that memory would come from the heap of the task that throws first,
    and stay in use by the others. So `rv_sup` makes that `malloc` fail,
    and libgcc falls back to its linear search.
- **How to relax:**
  - Lookup: a small static area in `rv_sup` for the sorted tables, or
    each module's table sorted at link time by Core 0 (as SCL does for
    ARM's `.ARM.exidx`). It only matters for code that throws often.

### 9.12 Imports are limited to the export list

- **What:** an app can import only the names in the OS's export table (or
  `arm_sup_exports.h` / `rv_sup_exports.h` for guests) and those of its
  libraries (`libraries.md`). Anything else is refused at load.
- **Why:** there is no libstdc++ behind the apps on purpose (newlib's
  libc is there as a library: `libc-arm.lib`, `libc-riscv.lib`).
  Each name exported is code kept in the OS, and each must behave per app
  (heap per slot, exception state per thread).
- **What it means:** header-only C++ works (templates, `<algorithm>`-style
  code). `std::string`, `std::vector` with its out-of-line parts, iostreams
  and the like need library code that isn't exported.
- **How to relax:** export more names, one by one, as apps need them. The
  cost is code size in the OS (or in the supervisors, whose areas would
  grow); or put the code in a library.

### 9.13 At most 16 atexit entries per app

- **What:** a 17th global destructor can't be registered (`atx[16]`).
- **Why:** a fixed array per slot keeps it simple.
- **How to relax:** a bigger array (8 bytes per entry per slot), or a list
  on the slot heap.

### 9.14 Shared libraries: per-slot copy on upstream; app extent on no-PSRAM

- **What:** on the upstream PSRAM build a shared library has up to one
  copy per process slot in the flash app store (up to 6 copies with 3
  slots), each linked for its slot's window. On the no-PSRAM profiles
  ordinary libraries are linked with the app into its flash extent (or
  fallback SRAM block), and `.unix_share` libraries are global fixed-VA
  `FK_LIBSHARE` units. A library that imports from its app is linked again
  with each app that uses it. At most 16 libraries per app; card library
  listing is dynamic.
- **Why:** in the upstream PSRAM build, a library's globals sit at a fixed
  address in its slot's PSRAM window, and its code is linked to those
  addresses. The no-PSRAM profiles use the flash extent and 24 KB SRAM
  cache-globals region instead.
- **How to relax:** position-independent libraries (`-fPIC` with a
  per-process data base) would allow one copy in flash for all slots, at
  the cost of a slower access to every global.

### 9.15 First-fit slot heap, and no memory protection between apps

- **What:**
  - the slot heap is a simple first-fit list (no size classes);
  - in SRAM, nothing stops an app from writing into another slot or into
    the OS;
  - no code was found that drops privilege: apps run with the kernel's
    privilege.
- **Why:**
  - The MPU (ARM) and PMP (RISC-V) are used only for the virtual-memory
    trap window.
  - Running apps unprivileged would make every OS call a trap.
- **What is isolated:** each app's virtual memory (`0x6xxxxxxx`) is
  private to it (its own ASID), and shared memory is explicit.
- **How to relax:**
  - MPU/PMP regions per app (its slot only) and unprivileged apps would
    protect the OS, at the cost of a trap per OS call and region
    reprogramming at each switch.
  - A better allocator is easy, but the heap is small.

### 9.16 `rx` / `tx` need a free pool block

- **What:** a file transfer over the serial line fails if the running apps
  leave no pool block as big as the file.
- **Why:** to save SRAM, the transfer borrows the SRAM pool's largest free
  block instead of having its own buffer.
- **How to relax:** a separate buffer costs its size in SRAM; a streamed
  transfer (write to the card chunk by chunk) needs only a few hundred
  bytes, but the whole-file CRC check would have to be done after
  writing.

### 9.17 The RISC-V root's heap budget

- **What:** the RISC-V root's µOS++ heap is what is left between its
  `.bss` + stacks and `arm_sup`. With the current lean Pico 2 build it is
  **51,264 B (~54 KB)** (`_Heap_Begin` `0x2006D7C0` to `_Heap_Limit`
  `0x2007A000`; WeAct builds 59,296 B); the link refuses below 46 KB.
  The upstream `--all` self-test used 56,992 B with a 41,600 B peak.
- **Why:**
  - Every static buffer, and the `arm_sup` area, comes out of it.
  - µOS++ allocates thread stacks from it, 2 KB at least each on RISC-V
    (the port's minimum; a smaller static stack is replaced by one from
    the heap).
  - Below the peak the boot stops with `bad_alloc` (it did at 40,592 B);
    at 16.5 KB the root printed nothing at all.
- **How to relax:** `unix_rv.ld` refuses a link with less than 46 KB
  left, so a new static buffer fails at build time. Big temporaries
  borrow memory that is free while they are used: a pool block
  (`pool_tmp`, as `sdbench` does). On the upstream PSRAM build the boot
  self-test also borrowed the TLB frames (8 KB).

### 9.18 A bounded number of unwind tables

- **What:** ARM: SCL's registry holds at most `DL_EXIDX_MAX` loaded
  images' unwind tables: `4 × max_procs`, at least 16 (the build sets
  it; with `max_procs = 3` it is 16). RISC-V: each process registers at most 18 modules' frame tables
  (`LIB_HDR_MAX` + 2), natively and in `rv_sup`; one more is not
  registered, with a message.
- **Why:** a fixed array in `unwind-find-exidx.c`; a full registry drops a
  table without an error.
- **How to relax:** it already follows `max_procs` (an app's code block
  and its libraries' block each register one). Each entry costs 20 bytes.

### 9.19 SD card names, and serial speed

- **What:**
  - files on the card have long names (up to 63 characters, any case);
  - `--push` runs at 115,200 baud, sending 64-byte chunks as hex, each
    acknowledged, which is well under the line's 11.5 KB/s raw.
- **Why:**
  - The FAT32 code is small and handles short names only.
  - The serial line is the probe's UART.
- **How to relax:**
  - Long file name support in `fat32` (more code).
  - Binary or base64 chunks would nearly double the speed, and a faster
    baud rate helps if the probe allows it.
  - A card reader is the fast path today.

### 9.20 Streamed SCL relocation and app-store limits

- **What:** SCL patch 0007 streams code from a random-access
  `loader::byte_source` into one contiguous final run-address range, in
  ascending chunk order, with the sorted `.ARM.exidx` appended at the end.
  Fixed caps remain: `MAX_SECTIONS = 64` per module, `MAX_SET = 16` modules
  (app + at most 15 libraries), freestanding/no heap in SCL. The caller
  provides `scratch` (≥32 B), `exidx` scratch (8 B per entry, 4-byte
  aligned), and the RAM area for writable sections. The loader does not
  register unwind tables, run constructors, or commit/roll back flash store
  metadata; the source must remain valid for later symbol/section queries.
  Non-PIC `ET_REL` and supported ARM/RISC-V relocations only (no GOT/TLS).
  The app store has 256 directory entries (253 usable), 4 KB extents, two
  16 KB directory copies: `pico2` 1 MB at `0x10300000` (data files off),
  `weact-rp2350` 12 MB at `0x10400000` (data files on); max 48 cached-app
  entries with 24 KB SRAM cache globals; seeded `.lib` ≤1 MB, seeded app
  ≤ profile limit; pushed file ≤128 KB (`xfer.py`); fallback still needs
  the whole file in the SRAM pool.
- **Why:** SCL is freestanding and uses fixed arrays for sections/modules;
  a single ascending sink maps directly to the 4 KB flash sector writer
  without rewriting flash; sorting exidx in RAM needs caller scratch;
  scratch/data/FAT cache and globals/heap/stacks remain separate memory
  users; the store/directory/cache caps are fixed code/board limits.
- **How to relax:** increasing `MAX_SECTIONS`/`MAX_SET` needs SCL table
  and ABI changes; scattering code or back-patching needs a random-write
  store/loader design; exidx could use a smaller/streamed format; store
  capacity needs a bigger store/directory layout; cache entries/Cache Data
  need a dynamic manager; push size is bounded by the SRAM `rx` block;
  fallback needs RAM staging or a streaming fallback. The reduced `huge`
  fixture passed host and ARM board tests; the normal RISC-V image was
  confirmed working with the final streaming fix (user report), with a slow
  boot self-test/test run.

### 9.21 Code-VMEM SRAM-paged/overlay limits

- **What:** `UNIX_CODE_PAGED` requires a single-module page-separated ELF
  (no `.lib` imports, every retained function on a 4 KB boundary, fixed
  `.rodata`/metadata pages resident/pinned); the whole base span
  (`span_pages + overlay_pages`) must fit in `CODE_ARENA_PAGES` (16 pages
  at current `code_arena_kb = 64`). Overlay images must be read-only
  self-contained code/rodata with no writable data or imports; old overlay
  pointers become invalid after a switch. Paged apps run from a fixed 64 KB
  SRAM arena carved from `s_sram`, reducing usable TLB/pool storage by 64 KB
  (current `pico2` 160/128 KB usable, effective pools 96/64 KB; WeAct
  160/120 KB, 96/56 KB); the 4 KB `s_code_stage` buffer and 16 descriptors
  are static SRAM `.bss`. Flash backing is only the app-store extent; there
  is no PSRAM app area/swap/code tier and no PSRAM-backed paged fallback.
  Native apps remain privileged (no hardware W^X/per-app isolation).
- **Why:** the explicit page-separated layout and single module keep one
  contiguous Flash backing extent and per-page CRC manifest simple; overlays
  reuse a fixed window so total logical code can exceed the 16-page/64 KB
  arena while only base + one overlay occupies the span; the code arena is
  carved from SRAM because these boards have no PSRAM, trading 64 KB of
  TLB/pool capacity for bounded executable working space.
- **How to relax:** general SCL page-aware splitting/padding and page
  manifests for `.lib` modules (preserving per-slot/fixed-VA `.unix_share`
  rules), dynamic reuse/management of the static staging/descriptor space
  and hardware W^X/unprivileged app execution remain future work in
  `code-vmem-smmu.md` §11. Users needing the full 1 MB/12 MB app capacity
  should keep ordinary Flash-XIP apps; overlays are the way to exceed the
  16-page paged span without increasing `code_arena_kb`.

## 10. Open questions

1. **Global destructors in native RISC-V C++ apps (answered).** The
   RISC-V root now has the full runtime (heap, `atexit`, exceptions,
   RTTI), as the ARM root; `rv_sup` too for RISC-V guests.
2. **Constructors in RISC-V guests on the ARM root (answered).** `rv_sup`
   runs them now (`rv_task_run`: the libraries' constructors, the app's,
   `app_entry`, then the destructors), since the libraries.
3. **Step 2 memory (answered).** `arm_sup.bin` is about 19 KB (19,140 B
   on `pico2`, 19,148 B on WeAct) in its 20 KB area at `0x2007A000`. The RISC-V root's RAM went from 496 KB to 488 KB;
   with the current lean Pico 2 build its µOS++ heap is 51,264 B (~54 KB,
   from `0x2006D7C0` to `0x2007A000`; link refuses below 46 KB;
   `weact-rp2350` builds 59,296 B).
   Static buffers must still stay small (9.17).
