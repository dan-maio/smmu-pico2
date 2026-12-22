---
title: "Shared libraries (.lib), fixed-VA libraries and the Flash app store (no-PSRAM)"
subtitle: "Build rules, symbols, loading, shared units, tests and limits for Pico 2 / WeAct"
date: "22 December 2026"
---

> **Board profiles note:** This tree builds two no-PSRAM profiles from the same source and the selected JSON: **`pico2`** (default; standard Raspberry Pi Pico 2, RP2350A, 520 KB SRAM, 4 MB QSPI Flash, UART0 GPIO0/1, LED GPIO25, `os_config.json`) and **`weact-rp2350`** (WeAct RP2350B, 520 KB SRAM, 16 MB QSPI Flash, UART0 GPIO0/1, LED GPIO25, `os_config-weact-rp2350.json`). Both use microSD on **SPI0 GPIO16-19 (12 MHz)**; PSRAM-dependent features (PSRAM app area, PSRAM fast swap tier, PSRAM heap, PSRAM library windows) are **disabled** by `PICO2_NO_PSRAM=1`. Both profiles enable the **streamed flash app cache** (`flash_app_cache=1`, SCL patch 0007; code/exports in flash XIP, globals in the 24 KB SRAM cache-globals region) and the **FK_LIBFILE `.lib` cache**; `weact-rp2350` also enables **flash data files** (`flash put`, `sys_flash_map`/`mmap`) in its 12 MB app store at `0x10400000`, while `pico2` keeps data files disabled and uses its 1 MB app store at `0x10300000` for app/unit/libfile entries. Both have a **32 MB VRAM window** with **48 SRAM 2 KB page tables (96 KB)**, SHM at `0x61F00000` (1 MB) and the 4 MB fixed shared-library data window at `0x61B00000`–`0x61EFFFFF`. Both share one SRAM arena between TLB frames and the process pool with a 64 KB TLB floor (`frames_min_kb=64`). Unless stated otherwise, numbers below are the `pico2` profile: `max_procs = 3`, defaults 8 KB main stack / 4 KB heap / 2 KB thread stack, SRAM configured pools 160 KB ARM / 128 KB RISC-V (effective 96/64 KB with the 64 KB code arena), usable TLB/pool arena 160 KB ARM / 128 KB RISC-V (40 / 32 × 4 KB frames when the pool is empty) plus the 64 KB SRAM code arena carved from the same 224/192 KB s_sram storage, 58 seeded files. The `weact-rp2350` profile has `max_procs = 5`, defaults 12/6/3 KB, `uos_threads_per_proc = 2`, SRAM configured pools 160 KB ARM / 120 KB RISC-V (effective 96/56 KB with the 64 KB code arena), usable TLB/pool arena 160 KB ARM / 120 KB RISC-V (40 / 30 × 4 KB frames when the pool is empty) plus the 64 KB SRAM code arena carved from the same 224/184 KB s_sram storage, 16 MB Flash, and a 12 MB app store at `0x10400000`; 58 seeded files. Default 58-seed image ends: `pico2` ARM `0x100f17a8`, RISC-V `0x10103f18`; `weact-rp2350` ARM `0x100f250c`, RISC-V `0x10104bd8`; the workspace all-ten-fixture (68-seeded-file) build ends at `0x10138ed4` (pico2 ARM) / `0x1014b738` (pico2 RISC-V); `rv_sup_xip` is in a 64 KB slot at `0x102F0000`. See [`README-PICO2.md`](../README-PICO2.md) for the full profile summary. Build with `cmake --preset weact-arm` / `weact-riscv` or `./shell.sh --board weact-rp2350 --root arm|riscv`.

# Libraries (.lib files)

A library is code that several apps share without each one linking it in.
It is a file on the SD card, `name-arm.lib` or `name-riscv.lib`, next to
the apps. An app uses a library by calling its functions or using its
data: nothing else is declared. `exec` finds the libraries from the
symbols and links them. On both no-PSRAM profiles (`pico2` and
`weact-rp2350`, `PICO2_NO_PSRAM=1`) the streamed flash app cache is active:
raw `.lib` files are cached as `FK_LIBFILE`, ordinary libraries link with
the app into its flash extent, and `.unix_share` libraries become global
fixed-VA `FK_LIBSHARE` units. Fallback/`UNIX_CODE_IN_SRAM` loads put the
app and its libraries in one SRAM pool block. A library that calls back
into the app is linked with that app ("Shared libraries" below).

## What a library is

A library is built like an app (`tests/rp2350-unix-mixt/elf-app.mk`): one
ELF relocatable object (`-r`), with libunix and libgcc linked in, but
without crt0, because it has no `main`.

- Its global symbols are what it **exports**: those its own sources
  define (the libunix and libgcc code linked in is made local).
- Its undefined symbols are what it **imports**: from the OS, and from other
  libraries.

**Host Linux rule:** library sources must also compile (and their test apps
must run) on host Linux. Keep the library implementation portable with
standard C/C++ headers; guard target-only code with `#ifndef __linux__`
(for example `libs/libc/sys.c`'s newlib shim has an empty host branch, and
`cpp3.cpp` uses the host `size_t malloc/free` declarations on Linux). The
host gate builds every fixture as a Linux `.so` and links its test app:

```sh
make -C tests/rp2350-unix-mixt/host test
```

See `tests/rp2350-unix-mixt/host/README.md` and `docs/new_app.md` §2.1.

How to build one, for both ISAs: the next section.

## How to build a library

The rules are in `tests/rp2350-unix-mixt/elf-app.mk` (shared with the
apps) and `tests/rp2350-unix-mixt/libs/Makefile` (the libraries here).
Use the compilers in `xpacks/.bin` (`xpm install`): `arm-none-eabi-gcc` /
`-g++` and `riscv-none-elf-gcc` / `-g++`.

**One command per library:** compile and partially link in one go
(`-r`), then strip.

```
gcc  <ISA flags> <common flags> <language flags>  sources...  <libunix> <libgcc>  -o x-ISA.lib.full
objcopy <strip flags> x-ISA.lib.full x-ISA.lib
```

**Common flags** (`ELF_COMMON`, both ISAs):

| Flag | Why |
|---|---|
| `-Os` | small code: it is streamed into the flash app store (both no-PSRAM profiles) or placed in the app's SRAM pool block on fallback |
| `-ffreestanding -nostdlib` | no libc, no startup files: libunix gives `printf`, `malloc`, the string functions and the calls into the OS |
| `-fno-pic` | required: the loader applies absolute and PC-relative relocations and builds no GOT or PLT |
| `-I$(LIBUNIX)` | `unix.h` and the other libunix headers |
| `-r` | a partial link: the output stays one relocatable object, placed and relocated at `exec` |
| `-Wl,--force-group-allocation -T apps/app_elf.ld` | merge C and C++'s many small sections (COMDAT groups too) into a few: the loader takes at most 64 sections |

**ARM** (`ARM_FLAGS`): `-mcpu=cortex-m33 -mthumb -mfloat-abi=hard
-mfpu=fpv5-sp-d16 -mlong-calls`.
- Hard float, as the OS and every ARM app: the float ABIs must match.
- `-mlong-calls`: every call goes through a 32-bit address, since the
  library, the app and the OS may be far apart (SRAM, PSRAM, flash).

**RISC-V** (`RV_FLAGS`): `-march=rv32imac_zicsr_zifencei_zba_zbb_zbs
-mabi=ilp32 -mcmodel=medany -mno-relax -msmall-data-limit=0
-fno-asynchronous-unwind-tables -fno-unwind-tables`.
- `ilp32`: soft float (Hazard3 has no FPU); floats come from libgcc.
- `-mcmodel=medany`: `auipc` pairs reach any address (±2 GB).
- `-mno-relax`: the loader does not relax; the code stays as assembled.
- `-msmall-data-limit=0`: no `gp`-relative small data (libgcc's small-data
  sections are merged into the normal ones by `app_elf.ld`).
- No unwind tables, except in C++ code built with exceptions ("RISC-V C++
  and exceptions" below).

**Language flags:**

| Kind | Flags | ISAs |
|---|---|---|
| C | `-std=gnu11` (`C_FLAGS`) | both |
| C++ without exceptions | `-std=gnu++20 -fno-exceptions -fno-rtti -fno-threadsafe-statics -fno-use-cxa-atexit` (`CXX_FLAGS`) | both |
| C++ with exceptions, RTTI | `-std=gnu++20 -fexceptions -frtti` (`EH_FLAGS` in `libs/Makefile`; RISC-V: `RV_EH_FLAGS`, with crtbegin/crtend, below) | both |

Their `new` / `delete`, exceptions and RTTI are imports, given by what
runs the app (the table in "Names").

**RISC-V C++ and exceptions.** RISC-V unwinds with DWARF frame tables
(`.eh_frame`), not ARM's sorted `.ARM.exidx`, and each module's tables
must be registered with the one unwinder (the RISC-V root's, or
`rv_sup`'s on the ARM root). A RISC-V library or app built with
exceptions therefore links:

- `$(LIBUNIX)/build-rv/crtbegin-rv.o` first and `crtend-rv.o` last (the
  toolchain's `crtbegin.o` / `crtend.o`): crtbegin's constructor calls
  `__register_frame_info` (an import) with the module's tables, its
  destructor `__deregister_frame_info`; crtend ends the tables with a zero
  word;
- `-T apps/app_elf_eh.ld` instead of `app_elf.ld`: it keeps `.eh_frame`
  (which `app_elf.ld` drops) and puts `.gcc_except_table` with the
  constants;
- `-fexceptions -frtti` (`RV_EH_FLAGS` = `RV_FLAGS` with `app_elf_eh.ld`,
  plus `EH_FLAGS`).

```make
x-riscv.lib: x.cpp libunix loc-riscv.txt
	$(RV_CXX) $(RV_EH_FLAGS) $(LIBUNIX)/build-rv/crtbegin-rv.o $< $(RV_LIB_LIBS) \
	  $(LIBUNIX)/build-rv/crtend-rv.o -o $@.full
	$(RV_OBJCOPY) $(RV_STRIP) --localize-symbols=loc-riscv.txt \
	  --localize-symbol=__dso_handle $@.full $@
	rm -f $@.full
```

C++ without exceptions needs none of this: `$(RV_CXX) $(RV_FLAGS)
$(CXX_FLAGS)` and `app_elf.ld`, as for C.

**What to link in** (no crt0: a library has no `main`):

| ISA | Libraries |
|---|---|
| ARM | `$(LIBUNIX)/build-arm/libunix-arm.a $(LIBUNIX)/build-arm/libgcc-app-arm.a` (`ARM_LIB_LIBS`): libgcc without its unwinder, since the OS has the only one |
| RISC-V | `$(LIBUNIX)/build-rv/libunix-rv.a $(LIBUNIX)/build-rv/libgcc-app-rv.a` (`RV_LIB_LIBS`): libgcc without its DWARF unwinder (`unwind-dw2*.o`, `unwind-sjlj.o`, `unwind-c.o`), for the same reason |

`make -C tests/rp2350-unix-lite/libunix` builds libunix for both ISAs.
Don't add `-lm` (see "Names" for why); the exception is the math library
itself, `m-ISA.lib`, built with `-u sinf -u cosf -u logf -u sqrtf -u log
-lm` so those functions are pulled in, and stripped with
`--keep-global-symbol` for each of them: only they are exported (its
`errno` and libm's helpers stay its own).

**Strip** (`ARM_LIB_STRIP` / `RV_LIB_STRIP` in `libs/Makefile`):
`--strip-unneeded -R .comment -R .ARM.attributes` (RISC-V: `-R
.riscv.attributes`), and `--localize-symbols=loc-arm.txt`
(`loc-riscv.txt`): every name libunix and libgcc define, listed from the
archives by `nm` at build time, becomes local. The library keeps its own
copy of `printf` and the rest, but only its sources' globals stay global:
they are the exports. Without it, a library would also answer another
library's or an app's import of `printf`, `memset`, `__errno`, ...

**A template** (in a folder of `tests/rp2350-unix-mixt/`, next to `libs/`):

```make
ROOT ?= ../../..
include ../elf-app.mk

ARM_LIB_LIBS = $(LIBUNIX)/build-arm/libunix-arm.a $(LIBUNIX)/build-arm/libgcc-app-arm.a
RV_LIB_LIBS  = $(LIBUNIX)/build-rv/libunix-rv.a $(LIBUNIX)/build-rv/libgcc-app-rv.a

all: x-arm.lib x-riscv.lib

loc-arm.txt: libunix
	$(XPACKS_BIN)/arm-none-eabi-nm -g --defined-only $(ARM_LIB_LIBS) 2>/dev/null \
	  | awk 'NF == 3 { print $$3 }' | sort -u > $@

loc-riscv.txt: libunix
	$(XPACKS_BIN)/riscv-none-elf-nm -g --defined-only $(RV_LIB_LIBS) 2>/dev/null \
	  | awk 'NF == 3 { print $$3 }' | sort -u > $@

x-arm.lib: x.c libunix loc-arm.txt
	$(ARM_CC) $(ARM_FLAGS) $(C_FLAGS) $< $(ARM_LIB_LIBS) -o $@.full
	$(ARM_OBJCOPY) $(ARM_STRIP) --localize-symbols=loc-arm.txt $@.full $@
	rm -f $@.full

x-riscv.lib: x.c libunix loc-riscv.txt
	$(RV_CC) $(RV_FLAGS) $(C_FLAGS) $< $(RV_LIB_LIBS) -o $@.full
	$(RV_OBJCOPY) $(RV_STRIP) --localize-symbols=loc-riscv.txt $@.full $@
	rm -f $@.full
```

For a C++ library use `$(ARM_CXX)` with `$(CXX_FLAGS)` (or the
exception flags) and build only `x-arm.lib`.

**Check it** with `nm`: `T` / `D` / `B` are its exports, `U` its imports.

```
xpacks/.bin/arm-none-eabi-nm x-arm.lib
xpacks/.bin/riscv-none-elf-nm x-riscv.lib
```

- Only the sources' globals are exported (`T` / `D` / `B`); the libunix
  and libgcc functions linked in show as `t`, `d`, `b` (local). Make
  helpers `static` too: every global is an export.
- `U __unix_sys` is normal: the loader gives each library group its own
  pointer to the API table.
- Each `U` must be given by what runs the app (OS, `arm_sup`, `rv_sup`) or by
  another library of the same ISA on the card; else `exec` names it
  (`unresolved import: ...`).

**Globally shared fixed-VA flavor (`.unix_share`).** Add one marker to a
self-contained library (one that imports no app symbols):

```c
__attribute__ ((section (".unix_share"), used))
static const char marker[] = "unix-smmu-share-1";
```

`exec` detects the non-empty `.unix_share` ELF section (the linker scripts
keep it) and links such a unit once as `FK_LIBSHARE`, not per slot (the same
mechanism works on both no-PSRAM profiles):

- its **code and read-only sections** are one copy in a flash extent, at a
  fixed flash address, executed in place (never from VRAM);
- its writable sections (`.data`, `.bss`, `.init_array`/`.fini_array`,
  C++ metadata, a library `__unix_sys` word) are relocated at link time to
  a fixed virtual address in the **SMMU fixed-library data window**
  `0x61B00000`–`0x61EFFFFF` (the 4 MB below the top 1 MB named SHM). The
  initial data image is stored page-aligned and zero-padded in the extent;
- each process that uses it maps that same fixed VA range in its own
  `tlb_space_t` with `tlb_mmap_in(TLB_MAP_FIXED | TLB_MAP_PRIVATE |
  TLB_MAP_DIRECT | TLB_MAP_LIB)` from the shared flash template, plus the
  fixed `__unix_sys` page (0x61B00000) with `TLB_MAP_ANON`, and patches
  that word with `tlb_write` (the OS table for a native app, the guest
  supervisor's table for a guest);
- writes are private copy-on-write pages; evictions swap dirty pages like
  any VRAM page, and `tlb_space_destroy` frees them at exit;
- `tlb_mmap_in` reserves the fixed window from the automatic VA allocator
  and refuses fixed mappings in it unless the kernel's `TLB_MAP_LIB` flag
  is set. Auto `mmap` gets up to 27 MB of the 32 MB window (32 MB minus
  the top 1 MB SHM and the 4 MB fixed shared-library window); the fixed
  4 MB is part of the same private per-process window when a shared
  library is used.

Only units whose members are all shared and marked, and which import only
from other such units, take this path. A library that imports from the app
(and what depends on it), an unmarked library, or a marked library that
imports an unshared/legacy unit stays on the ordinary app-linked path on
no-PSRAM profiles (upstream: per-slot). Without the flash app store (or
when a step of the cache build fails) the marker is ignored and the
library is linked with the app in the SRAM pool (upstream: per slot as
before).

**Where the `.unix_share` marker goes.** Put the marker in a source file
(one or more members) that is compiled into the library's `.lib`; it must
not be in the app. The linker scripts `app_elf.ld` and `app_elf_eh.ld`
keep the section in the relocatable library, and `exec` only checks that
the resulting `.lib` has a non-empty `.unix_share` section:

```c
/* e.g. tests/rp2350-unix-mixt/libs/shared/shc.c or
 * libs/libcppsh/src/widget.cpp */
__attribute__ ((section (".unix_share"), used))
static const char marker[] = "unix-smmu-share-1";
```

A library with several source files only needs the marker in one of them
(the linker merges `.unix_share` into one section in the `.lib`). The
loader still requires every unit member to be marked and all imported
units to be fixed-VA; if one dependency stays ordinary/app-linked
(upstream: per-slot), the whole dependent unit stays ordinary.

**Why this is opt-in, not applied to every library.** The fixed-VA flavor
trades speed and generality for one global code copy:

- every writable library variable access traps in the SMMU (~2.1 µs native
  Soft-TLB hit; page-in/swap more; guest traps add a mailbox RPC). `libc`,
  `printf`, `malloc`, `errno` and hot C++ state touch globals constantly;
- a library that imports the app (`cbk`) cannot get app addresses for every
  app, and a library depending on an unshared/legacy unit inherits its
  app-linked (upstream: per-slot) addresses;
- `thread_local` / `__thread` is not supported by the loader and would need
  per-thread storage;
- each marked unit consumes fixed VA space in the 4 MB window; C++
  metadata/constructors at fixed VAs also go through trapped accesses and
  guest RPCs;
- on the no-PSRAM profiles ordinary libraries are linked into the app's
  flash extent; on the upstream PSRAM build per-slot units already share
  code per slot and keep globals in direct PSRAM, so only cold/state-light
  self-contained libraries benefit from fixed-VA sharing.

`shc` in `libs/shared/shc.c` is the C test library: a global `s_base = 7`
and the functions `shc_sum`, `shc_bump`, `shc_addr`; `shx.c` checks its
fixed data address and fresh per-process state. `cppsh` in
`libcppsh/src/widget.cpp` is the second marked fixture: a C++ library with
a constructor, vtable, `new`/`delete` and a static table, used by
`sh-cppsh-{arm,riscv}.elf`. The cost is the SMMU trap for every
writable-data access: code, branches and constants run at normal flash
speed, but a function touching a global pays ~2.1 µs per access on the
native core (worse for page faults/swap and guest RPCs). Use this flavor
for cold/state-light libraries, not for libc or hot state.

**Rules:**
- No `main`, no crt0.
- No thread-locals (`thread_local`, `__thread`): the loader has no TLS.
- Constructors and destructors are allowed (`.init_array` /
  `.fini_array`): they run before the app's and after it.
- On the no-PSRAM profiles the streamed flash cache links ordinary
  libraries with the app into its flash extent (globals in the 24 KB SRAM
  cache region), so the SRAM pool holds only heap + stack; on fallback /
  `UNIX_CODE_IN_SRAM` the app file, its needed library files, linked code,
  `lib_hdr_t` + library globals, app globals, heap and stack must fit in the
  process's SRAM pool block (160/128 KB Pico 2 ARM/RV; 160/120 KB WeAct
  ARM/RV). A `.lib` file may be at most 1 MB when seeded (`--all` /
  `--app`).
- Upstream PSRAM build: shared-library globals of a slot fit the slot's
  64 KB library window (`lib_window_kb`, minus the 528-byte header);
  per-app library globals go in the app's `Cache Data` block; linked code
  fits the app area's 256 KB code part, and library files read from their
  flash copy take no RAM.

**Install:** `./shell.sh --app path/x-arm.lib` builds it into the image
(written to the card at every boot), or `./shell.sh --push path/x-arm.lib`
copies it once. Then `exec` any app that calls it.

## Names

Every app and library file is named `name-ISA.ext` (FAT32 long names, at
most 63 characters, any case):

| File | Is |
|---|---|
| `name-arm.elf`, `name-riscv.elf` | an app |
| `name-arm.lib`, `name-riscv.lib` | a library |

An app's name doesn't matter to `exec`: it finds the libraries by the
app's undefined symbols. The older test apps list the libraries they use
in their name, for people (`pc-prov-cons-arm.elf`: the app calls cons,
cons calls prov); the newer ones don't (`sa-arm.elf`).

What runs the app gives it and its libraries, besides `__unix_sys`
(libunix's API table pointer, in every case):

| App | Symbols |
|---|---|
| native, both roots | `sinf`, `cosf`, `logf`, `sqrtf`, `log` (the OS's libm); the C/C++ runtime of `.elf` apps: `malloc`/`free`/`calloc`/`realloc`, `new`/`delete`, `std::nothrow`, `atexit`, guards, exceptions, RTTI, `__unix_exit`; the µOS++ API with `__errno` (`new_app.md`). RISC-V: also `__register_frame_info` / `__deregister_frame_info` (each module's frame tables) |
| ARM guest (RISC-V root) | `arm_sup`'s table (`arm_sup_exports.h`): the C++ runtime, `malloc`/`free`, `std::nothrow`, `__unix_exit`, `__errno` |
| RISC-V guest (ARM root) | `rv_sup`'s table (`rv_sup_exports.h`): the same runtime (with the frame-table functions), `__unix_exit`, `__errno` (one per task) |

Don't link libm into a library: it needs `errno`, and on RISC-V it makes
the file about 50 KB. A native app's libraries use the OS's math
functions. A guest's can't (they are code of the other ISA), so they get
them from `m-arm.lib` / `m-riscv.lib` (`libs/m`): libm's `sinf`, `cosf`,
`logf`, `sqrtf` and `log` with an `errno` of its own (ARM about 9 KB of
code, RISC-V about 24 KB, soft float). It is found by symbol like any
library; app names don't list it. `m-riscv.lib` (73,684 B) reaches the
card with `--all` or `--app` (libraries up to 1 MB), or with
`shell.sh --push` (up to 128 KB) when the pool has a block that big free.

## Shared libraries

This chapter covers how `exec` finds an app's libraries, links them and
shares them, and how to configure it. Nothing is declared ahead of time:
no list of symbols, no list of libraries. The loader finds the links from
the files' own symbols, in every direction: app → library, library →
library and library → app.

![Load, link and run workflow on the dyn-share tree](figures/app-load-link-run-workflow.svg)

![exec, from the app's undefined symbols to a running process](figures/shlib-flow.svg)

### Who exports what

Every ELF relocatable file (app or library) has global symbols. A
**defined** global is an export; an **undefined** one is an import.

- A library exports only what its own sources define. The libunix and
  libgcc code linked into it is made local at build time ("How to build a
  library"), so two libraries never both export `printf`.
- An app exports its own globals too: a library can import them (`cb.c`'s
  `app_cb` and `app_tag`, used by `cbk`).
- What runs the app exports a fixed set: the OS for a native app, or
  `arm_sup` for an ARM guest, or `rv_sup` for a RISC-V guest (the table
  in "Names").

**Lookup order** of an import, for apps and libraries alike:

1. `__unix_sys`: the library header's word, set to the API table when the
   process starts;
2. what runs the app (the OS, `arm_sup`, `rv_sup`);
3. the shared libraries the app uses (their linked export symbols/export
   tables; in flash units on the upstream build, in the same SRAM block on
   Pico 2);
4. the library group being linked, the app last.

The same name defined in two libraries: the first one found is used (the
order of the card's directory). A module's own definitions are never
looked up: a call inside a library stays inside it.

### Finding the libraries

1. **Missing:** the app's imports that what runs it doesn't give. None:
   no library is looked at.
2. **Files:** the card's library files of the app's ISA (`*-arm.lib` or
   `*-riscv.lib`, at most 24). With the upstream PSRAM/app-store build each
   is used from its flash copy ("The store", below); without the app store
   (the Pico 2 port) it is read into the app's SRAM pool scratch below the
   app file, so the total size of the ISA's `.lib` files must fit there.
3. **Closure:** each missing name is taken from the first file that
   defines it; that file's own imports are then looked up the same way,
   until nothing more is found. At most 15 libraries per app. A name no
   file defines is left to the linker, which names it (`unresolved
   import: ...`).

### Shared or per app

The closure is a graph: library A → B when A imports a name B defines.

- A library that imports from the **app** (a name no library defines but
  the app does) can't be shared: its code needs that app's addresses. It
  is linked **with the app**. So is every library that reaches one of
  those through the graph.
- Every other library is **shared**: on the upstream PSRAM build one copy
  per slot in flash serves every app that runs in the slot; on Pico 2 it is
  linked once into the process's SRAM block as part of the shared group.
- A **cycle** (c1 → c2 → cpp3 → c2) is one **unit**: its libraries are
  linked together and stored together. A library alone is a unit of one.
  Units are linked in dependency order: a unit after those it imports
  from.

![The test apps' libraries](figures/shlib-graph.svg)

In the tests: `shp` is used by `sa-arm.elf` and `sb-arm.elf` (upstream: one
copy per slot; Pico 2: linked into each process's SRAM block); `shq` imports from `shp`; `cbk` imports `app_cb` and
`app_tag` from `cb-arm.elf`, so it is linked with that app; `shc`, which
`cbk` and `cb` both import from, stays shared.

### The store

> **Pico 2 / WeAct port status:** both no-PSRAM profiles enable the
> streamed flash app cache (`flash_app_cache=1`) and `FK_LIBFILE` `.lib`
> caching; cached app globals live in the 24 KB SRAM cache-globals region.
> Ordinary libraries are linked with the app into its `FK_APP` extent;
> `.unix_share` self-contained libraries are global `FK_LIBSHARE` units.
> Per-slot `FK_LIBUNIT` windows and PSRAM Cache Data apply to the upstream
> PSRAM build only. See "Pico 2 / WeAct no-PSRAM library layout" below.

With the flash app store (`new_app.md` §7.1), three kinds of entries take
part. Each is an extent with a header (`flash_obj_hdr`) and a directory
entry (`flash_dir_ent`).

| Kind | What | Key | Bound to |
|---|---|---|---|
| `FK_LIBFILE` (4) | a library file of the card, as it is | name, size, CRC32 | nothing (any OS build) |
| `FK_LIBUNIT` (3) | a per-slot unit: code, sorted unwind table, export table, initial globals | CRC of its files (name, size, CRC), of the units it imports from (extent, generation), of the slot; the OS build | the slot (`reserved[0]` = slot + 1) |
| `FK_LIBSHARE` (5) | a globally shared fixed-VA unit: one flash code copy, sorted unwind table, export table, page-aligned initial data template, fixed `share_va` | CRC of its files, of the units it imports from, build/ISA/`.unix_share` flavor; no slot | nothing (`reserved[0]` = 0); pinned while any process maps it |
| `FK_APP` (1) | an app linked with its app-importing/per-app and (no-PSRAM) ordinary libraries, against global fixed-VA units (upstream: the slot's units and/or global units) | file, OS build | the slot if it uses upstream per-slot units (`reserved[0]` = slot + 1); else any slot (0) |

**Library files.** The first `exec` that looks at a library file copies it
from the card into the store, in 512-byte reads; it prints `copying X to
the app store (N KB)`. The copy is checked against the file's CRC. The
linker reads the library from there (XIP) or as a `memory_byte_source`, and
streams the linked code straight into its flash extent: `libc-arm.lib`
(215,408 B = 210 KB) links 122 KB of code in flash without a 122 KB RAM
staging copy (`libc-riscv.lib` is 548 KB file / 176 KB linked).
At each `exec` every file's CRC is computed again from the card (512 bytes
at a time); a changed file gets a new copy and the old one is dropped.
At boot, directory entries whose object header is unreadable with the
current `flash_obj_hdr` layout (for example entries left by an older OS
image) are dropped in one directory commit before cached apps are counted,
so reflashing an OS with a new store format does not leave stale entries.

**Units.** A shared unit missing for the slot is linked by `exec`; it
prints `linking X for slot N in flash (...)`.

- Its code goes to its extent, streamed in 4 KB sectors (it runs from
  flash; no full code buffer).
- On the upstream PSRAM build its globals get a fixed range of the slot's
  PSRAM window (first fit after the header); the no-PSRAM profiles do not
  create per-slot `FK_LIBUNIT` entries — ordinary libraries are linked with
  the app. The initial image (`.data`, zeroed `.bss`) is kept in the
  extent, from a sector of its own.
- After the code (at a sector boundary): the export table, `{hash,
  address, name offset}` per export, then the names; the table is streamed
  with the same sink rather than built in RAM. Apps and other units are
  linked against it.
- Linking a newer copy of a unit for a slot (another OS build, a changed
  file, a relinked dependency) drops the older copies, with what was
  linked against them.

**Global fixed-VA units.** A marked unit is linked once without a slot
(`FK_LIBSHARE`). Its extent holds streamed code, streamed export table and
a page-aligned zero-padded data template. The data image is relocated in a
temporary SRAM block (`tmp_mem`; or the upstream PSRAM window when it fits),
so staging has no 64 KB bound; the fixed-VA window itself remains 4 MB.
`share_va` is allocated page-aligned from
`0x61B01000` upward inside the fixed window (0x61B00000 is the fixed
`__unix_sys` word page), avoiding every live `FK_LIBSHARE` entry. The
unit is in use while any active process has a reference to it; `lib rm`,
eviction and cascade drops refuse to remove it then. Its key includes its
dependencies' extents/generations, so changing a dependency relinks it.

![A slot's window and the store entries behind it](figures/shlib-layout.svg)

**The app.** The app and its per-app libraries are measured and streamed
as one group (SCL `measure_split_set_no_init` /
`load_split_set_stream_no_init`, the app last), against the slot's units
and global fixed-VA units. Their code is streamed to the app's extent
(no 256 KB RAM copy; app files come from a FAT `byte_source`), their
globals go to the app's block of the cache-data area (24 KB SRAM on the
no-PSRAM profiles; PSRAM `Cache Data` on the upstream build), which also
holds `lib_hdr_t` if the app has no per-slot unit. The header records the
units (extent, generation), each library file (name, size, CRC), the
constructor arrays in order and `has_lib_hdr`. An app that needs no
per-slot unit has a global cache entry (slot 0); on the no-PSRAM profiles
that is every app, because ordinary libraries link into the app extent.

**A hit** (`cache_lookup`, for this slot): same file and OS build, every
unit still in the store, every library file unchanged. `exec` then:

1. copies each per-slot unit's initial globals into its range of the
   slot's window, and zeroes the rest; global fixed-VA units copy nothing
   (their template stays in flash and is mapped copy-on-write at launch);
2. copies the app's initial globals into its block;
3. fills the header (`lib_hdr_t`): `__unix_sys`, every library's
   constructor and destructor arrays (units first, dependencies first,
   then the per-app libraries), and each unit's unwind range;
4. registers the units' unwind tables once per shared code base (native
   ARM refcounts them; a guest's supervisor reads them from the header);
5. at launch, after `tlb_space_init`, maps each global fixed-VA unit's
   data range at its `share_va` from the flash template (private CoW) and
   the `__unix_sys` page at `0x61B00000`, writing the API table pointer
   with `tlb_write`.

Each process starts with fresh globals in every library: the code is
shared, the state is not.

**In use.** A unit is used by the apps of its slot only, and the slot
runs one app at a time. An exec pins the entries it uses until it has
started.

**When the store is full** (extents or directory), the oldest entries
not in use go, in this order: cached apps, library file copies, units.
Dropping a unit also drops what was linked against it. On the upstream
PSRAM build, **when a slot's window is full**, the slot's oldest unit not
in use goes, with what was linked against it.

### Without the app store (fallback / `UNIX_CODE_IN_SRAM`)

When the cache is off/disabled (for example `flash_app_cache=0`,
`UNIX_CODE_IN_SRAM`, or the flash isn't ready) or a cache build fails,
`exec` links the same classes for this run only, in the process's SRAM
pool block:

- the application file and all needed library files are read from FAT32
  into the largest free SRAM pool block, below the module sets;
- the app's code, shared libraries' code (after the app's code), the
  `lib_hdr_t` header and shared-library globals, per-app libraries and the
  app's globals, heap and main stack are then laid out in the same block
  and linked/relocated there;
- the block shrinks to the used total once loading finishes.

No PSRAM app area, PSRAM library window or flash app-code cache is involved
in this fallback layout. On both no-PSRAM profiles `flash_libfile_cache=1`:
raw `.lib` files are copied once into the app store as `FK_LIBFILE` extents
(1 MB at `0x10300000` on `pico2`, 12 MB at `0x10400000` on `weact-rp2350`)
and read from flash XIP while scanning symbols, so they do not consume the
SRAM block; only linked library code, globals, heap and stack do. A 16 KB
transient slice of the pool is kept free during loading for the flash object header, extent interval table,
sector copy buffer and flash staging sector, then returned when the block
shrinks. If the app store is unavailable, the whole library file set of the
app's ISA on the card is read into the block instead, so keep extra libraries
small; the seeded fixtures (`fmif`, `myl1`, `myl2`, `prov`, `cons`, `shc`,
`cbk`, `shp`, `shq`, `m`, `cppsh`, 11 files per ISA) fit the 128 KB RISC-V /
160 KB ARM pools.
The Pico 2 default seeds `sa`, `sb`, `sh-cppsh`, `cb`, `myl-fmif-myl1-myl2`
and `pc-prov-cons` for both ISAs; `myl-fmif-myl1-myl2-arm/riscv` is the
largest user of the pool scratch and still fits.

### Running

The libraries' constructors run before the app's, a library after those
it imports from (in a cycle, in the order found). At exit the app's
destructors run, then the libraries' in reverse. A native app's are run
by its thread; a guest's by its supervisor on Core 1 (`rv_sup`,
`arm_sup`), which first writes its own API table into `__unix_sys`. For
global fixed-VA libraries, `__unix_sys` is the fixed word at 0x61B00000
in every process's space; Core 0 patches it at launch (the guest
supervisor's table pointer is read from its image, as for an app). The
constructor arrays of a fixed-VA library live at its fixed VA, so reading
them is a VRAM access (trapped/emulated; guest supervisors forward it).
`exit()` of `libc-arm.lib` / `libc-riscv.lib` (`__unix_exit`) ends the
process the same way.

C++ exceptions cross libraries on both ISAs:
- ARM: every unit's unwind table is registered (native: SCL's registry,
  `DL_EXIDX_MAX`) and listed in the window header, where an ARM guest's
  `arm_sup` looks first.
- RISC-V: each module (app, unit, per-app library) registers its own
  frame tables from its crtbegin constructor, in the process's thread (a
  guest's: on Core 1). The OS and `rv_sup` keep the list of each process
  and drop what is left when it ends (killed, a fault, an uncaught
  exception), before its memory is reused. The RISC-V root registers its
  own tables at boot (`unix_rv.ld`); its two cores' lookups are serialised
  (`_Unwind_Find_FDE`, wrapped at link time).

### lib ls, lib rm (active on both profiles)

- **`lib ls`** lists the card's library files (with the number of store
  entries made from each), the shared units (`FK_LIBUNIT` per slot on the
  upstream PSRAM build, and `FK_LIBSHARE` fixed-VA globals on both no-PSRAM
  profiles; code size, address/window, number of exports, files, `imports
  from other shared libraries`), and the cached apps that use libraries
  (slot, number of units, per-app libraries).
- **`lib rm NAME`** drops every unit made from `NAME` and everything
  linked against them (units and apps, in one directory write), and the
  file's copy. It refuses if one of them is in use. The file stays on the
  card (`rm` deletes it); the next `exec` copies and links it again.

### Configuration

| Setting | Where | Value | Effect |
|---|---|---|---|
| `lib_window_base` | `os_config.json` | `0x11100000` | PSRAM-only key; unused on no-PSRAM profiles (ordinary libraries link with the app, `.unix_share` uses the fixed-VA window) |
| `lib_window_kb` | `os_config.json` | 64 | PSRAM-only key (one slot's window on PSRAM boards); unused on no-PSRAM profiles |
| `lib_area_kb` | `os_config.json` | 512 | PSRAM-only key; validation remains (`max_procs × lib_window_kb`), unused on no-PSRAM profiles |
| `app_area_kb` | `os_config.json` | 512 | PSRAM-only key; unused on no-PSRAM profiles |
| `DL_EXIDX_MAX` | `cmake/os-config.cmake` | `4 × max_procs` (at least 16) | registered unwind tables; with `max_procs = 3` it is 16 |
| `kMaxLibs` | `main.cpp` | 16 | libraries in one group (SCL `MAX_SET`; 15 found per app) |
| library files looked at | `main.cpp` | dynamic | Root `*-arm.lib`/`*-riscv.lib` files listed into the workspace; no fixed 24-file cap |
| `LIB_HDR_MAX` | `guest_bridge.h` | 16 | constructor entries and unwind ranges in the header |
| `LIB_MAX` | `cmake/seed-apps.py` | 1 MB | the largest `.lib` built into the image (`--all`, `--app`) |
| `TLB_LIB_FIXED_BASE/SIZE` | `tlb_smmu/include/tlb_smmu/posix.h` | `0x61B00000`, 4 MB | fixed VA data window for global fixed-VA libraries; page 0 is the shared `__unix_sys` word; auto `mmap` skips it and only `TLB_MAP_LIB` may map in it |

**SCL patch 0006** (`patches/SCL-shared-new/`) adds `ext_first` to
`reloc::load_split_set_no_init()`: the caller's resolver (OS, units) is
asked before the group's modules. With it the lookup order above holds
for libraries linked together, and an app linked last answers only what
nothing else defines. **Patch 0007** adds `measure_split_set_no_init()` and
`load_split_set_stream_no_init()`: source-backed ELF reads, exact layout
without copying, chunked relocation to an ascending run-address sink,
streamed exports and `.ARM.exidx` sorting, so the flash cache path no
longer stages all code or whole files in the PSRAM app area.

### Limits

- Units are per slot on the upstream PSRAM flash-store build: a library
  used in 3 slots has up to 6 copies in flash, one per slot, each with its
  own window range. On the no-PSRAM profiles the app and its ordinary
  libraries are linked into the app's flash extent on first `exec` (and on
  fallback into the SRAM block).
- A library that imports from the app is linked again with each app that
  uses it (it is in the app's extent).
- The first `exec` after a library changed links its units again, and the
  apps that use them.
- The same name in two library files: the first found is used. Keep
  library exports distinct.

## newlib: libc-arm.lib, libc-riscv.lib

`libs/libc` builds all of newlib-nano's libc as one library per ISA:
- `libc-arm.lib` (`libc_nano.a` of the ARM compiler, hard float): 215,408 B
  (210 KB) file, 122 KB of code, 5 KB of globals;
- `libc-riscv.lib` (rv32imac, soft float): 560,692 B (548 KB) file, 176 KB
  of code and constants, 5 KB of globals.

An app that links neither libunix nor newlib (`nl-arm.elf`,
`nl-riscv.elf`: crt0 and libgcc only) gets `printf`, `fopen`, `strtod`,
`qsort` and the rest from it. Native apps on both roots, and guests.

**Build** (`libs/Makefile`, rule `libc-arm.lib`):

1. every object of `libc_nano.a` but its allocator (`NL_DROP`) and its
   `__errno`, partially linked into one object;
2. its calls to `malloc`, `free`, `calloc`, `realloc` and `__errno`
   renamed to `__nl_*` (`objcopy --redefine-sym`): newlib isn't built
   with `-mlong-calls`, so they go to `sys.c`, which is;
3. linked with `libc/sys.c` and libgcc, stripped;
4. `libc/calls.sh` fails the build if a short call (`BL`, `B.W`) still
   goes to an undefined symbol, since the OS may be more than 16 MB away.

`libc-riscv.lib` (rule `libc-riscv.lib`): steps 1 and 3 only. Its calls
(`auipc` pairs) reach any address, so nothing is renamed and `sys.c`'s
`__nl_*` forwarders are ARM only.

Its imports: `malloc`, `free`, `calloc`, `realloc` (the process heap of the
OS), `__errno`, `__unix_exit`, `__unix_sys` (ARM: also
`__aeabi_unwind_cpp_pr0`).

**`sys.c`**, newlib's system calls on libunix's API:

| Call | Does |
|---|---|
| `_open`, `_close`, `_read`, `_write`, `_lseek`, `_fstat`, `_stat` | files of the card, at most 8 open (fd 3 and up): a file is read whole at open, kept in the heap, written whole at close (`O_CREAT`, `O_TRUNC`, `O_EXCL`, `O_APPEND`) |
| fd 0, 1, 2 | the process's terminal: output in 64-byte pieces; input cooked (echo, backspace, Enter, Ctrl-D on an empty line is end of file) |
| `_exit`, `_kill` (to itself) | `__unix_exit`: the app's destructors, then the libraries', then the end of the process |
| `_sbrk` | `ENOMEM`: the heap is the OS's |
| `_getpid`, `_isatty` | the process's |
| `_unlink`, `_link`, `_mkdir`, `_fork`, `_execve`, `_wait`, `_fcntl`, `_gettimeofday`, `_times` | `ENOSYS` |

A destructor flushes `stdio` and closes open files at exit.

**errno** is the one the app gets: the OS's per-thread errno (native),
`arm_sup`'s (ARM guest: one for Core 1), `rv_sup`'s (RISC-V guest: one
per task). newlib's own `__errno` is left
out, so newlib and the app agree. What newlib writes straight into its
`struct _reent` instead of through `__errno()` isn't seen by the app
(`ERANGE` of `strtol`, `strtod`).

**Not there:** `regcomp`/`regexec`, wide `printf`, locales beyond "C",
time, directories.

## Pico 2 / WeAct no-PSRAM library layout

Both profiles have **no PSRAM** and set `PICO2_NO_PSRAM=1`:

| Resource | `pico2` value | `weact-rp2350` value |
|---|---|---|
| L2/VMA page tables | 48 tables in SRAM (96 KB), 32 MB window | same |
| Shared SRAM arena | floor 64 KB; 160 KB ARM / 128 KB RISC-V (40 / 32 × 4 KB frames idle) | floor 64 KB; 160 KB ARM / 120 KB RISC-V (40 / 30 frames) |
| Process SRAM pool | configured 160 KB ARM / 128 KB RISC-V (effective 96/64 KB with the 64 KB code arena; heap + stack for cached apps; full fallback block) | 160 KB ARM / 120 KB RISC-V |
| PSRAM app area / Cache Data | disabled (keys retained for validation); 24 KB SRAM cache-globals region | same |
| PSRAM library windows | disabled | same |
| Flash app store | 1 MB at `0x10300000`: streamed `FK_APP` extent, `FK_LIBFILE` copies, `FK_LIBSHARE` units; data files disabled | 12 MB at `0x10400000`: same plus `FK_DATA` data files |
| Cache globals | 24 KB SRAM | 24 KB SRAM |
| Swap | optional raw SD Partition 2 (1 GB) | same; arena frames idle if absent |

On the upstream PSRAM board the layout was: 0–512 KB L2 tables, 512 KB–1 MB
app area (256 KB code + 256 KB `Cache Data`), 1–1.5 MB library windows,
1.5–2.5 MB ARM PSRAM heap, and 2.5–8 MB ARM / 1.5–8 MB RISC-V PSRAM swap.
Those addresses and PSRAM swap tiers do not exist on the no-PSRAM profiles.

## Code-VMEM paged apps and libraries

The no-PSRAM library system remains tied to the normal streamed Flash cache
and in-SRAM paths: `exec` discovers libraries by undefined symbols, links
per-app/per-slot units or global fixed-VA `.unix_share` (`FK_LIBSHARE`)
units, stores raw `.lib` copies via `FK_LIBFILE`, and supports all of newlib
(`libc-arm.lib`/`libc-riscv.lib`), C++ exceptions across libraries and
library constructors/destructors as described above.

A paged app (`UNIX_CODE_PAGED`, `code_arena_kb > 0`) is currently
**single-module and cannot import `.lib` files**. Its linked page images live
in one persistent Flash `FK_APP` extent with a per-page CRC-32 manifest and
execute from the 64 KB SRAM code arena (fixed `.rodata`/metadata pinned, RX
pages trap-stubbed and loaded on demand); that design currently assumes one
page-separated module without library scanning or library-window/global
placement. Overlay images (`UNIX_CODE_OVERLAY`) are even more restricted:
self-contained read-only code/rodata with no writable `.data`/`.bss` and no
`.lib` imports. Attempts to link a library with a paged app fail at load
with a clear loader error rather than mixing the paths.

Memory/accounting on the no-PSRAM profiles: library windows are compiled
out (`PICO2_NO_PSRAM=1`), raw `.lib` files are cached in the Flash app store
(`FK_LIBFILE`), and cached app/library globals live in the 24 KB SRAM
cache-globals region. The SRAM code arena (`code_arena_kb = 64`, 16 pages)
is carved from the top of `s_sram`, so enabling it reduces the shared
TLB/process-pool arena by 64 KB: usable arena is 160/128 KB `pico2` ARM/RV
(effective pool 96/64 KB) and 160/120 KB WeAct (effective pool 96/56 KB),
with a 64 KB TLB floor. The 4 KB SRAM staging buffer and 16 page
descriptors are small static `.bss` objects. Paged apps cannot use library
windows, and library-using apps should stay on the cached path.

Diagnostics cover both systems: `lib ls`/`lib rm` list/drop library units
and their users; `codetest`, `code info|stats|limit|evict|reset` inspect the
SRAM code arena; `free` reports the Code Arena line plus SRAM pool/TLB
counters; `flash check` validates ordinary cached apps, library entries,
and paged/overlay entries with bounds and per-page CRC manifests. Active
entries (including overlay/backing extents) are protected from drop/eviction.
The host gate compiles libraries as Linux `.so`; `tests/code-vmem` tests the
paged core; board tests with all ten paged/overlay fixtures pass 19/19 mux
and 54/54 shell on both roots (52/52 with four base paged fixtures).

Future work is extending page-level paging/CRC manifests to `.lib` modules
inside paged apps while preserving library sharing and fixed-VA per-process
data rules; until then ordinary apps with libraries stay on the cached path
and paged/overlay apps remain self-contained. See `code-vmem-smmu.md` §11
and `docs/new_app.md` §7.3.

## The fixtures (tests/rp2350-unix-mixt/libs)

The fixtures are SCL's (`SCL-TESTS-shared-new/relocatable-shared/test/
fixtures-src`), unchanged. `fmiface/` defines what SCL's test programs
("main") give them.

| Library | ISAs | Shows |
|---|---|---|
| `fmif` | both | main's symbols: `fm_var`, `fm_info`, `fm_callback`, `trace_*`, `AA`, `BB`, `s1`, `f`, `w` |
| `myl1`, `myl2` | both | constructors, `printf` in a library, `log`, `strcat`; they import from fmif |
| `prov`, `cons` | both | a library that imports from another |
| `c1`, `c2`, `cpp3` | both | a cycle; C++, floats, `malloc` and `new` from what runs the app |
| `cppeh`, `ehx` | both | an exception thrown in cppeh and caught in ehx (RISC-V: their frame tables registered by crtbegin) |
| `cppsh` | both | a C++ constructor, a vtable, `new`/`delete`; carries `.unix_share`, so one global fixed-VA entry per ISA |

The shared-library tests (`libs/shared`, `libs/cbk`, this project's):

| Library | ISAs | Shows |
|---|---|---|
| `shp` | both | C++, a global object (constructor counts per process), virtual classes, `new`/`delete`: shared by `sa` and `sb` |
| `shq` | both | C++, imports from `shp` (shared → shared) |
| `shc` | both | C, a global initialised to 7 (fresh in each process); carries `.unix_share`, so one global fixed-VA entry per ISA |
| `cbk` | both | imports `app_cb`, `app_tag` from the app and `shc_sum` from `shc`: linked with its app |
| `libc-arm.lib`, `libc-riscv.lib` | both | newlib-nano ("newlib: libc-arm.lib, libc-riscv.lib") |

The Pico 2 default seeds the fixtures needed by `sa`, `sb`, `sh-cppsh`,
`cb`, `myl-fmif-myl1-myl2` and `pc-prov-cons` (both ISAs): `shp`, `shq`,
`shc`, `cppsh`, `cbk`, `fmif`, `myl1`, `myl2`, `prov`, `cons`, `m` — 11 `.lib`
files per ISA (22 total), plus 12 test app `.elf` files. The full upstream
fixture set (including `c1`, `c2`, `cpp3`, `cppeh`, `ehx`, `m`, `libc`) is
built by the upstream Makefile and not seeded by default here.

The test apps (`check.h`: each returns its number of failed checks):

| App | Source | Checks |
|---|---|---|
| `myl-fmif-myl1-myl2-arm.elf`, `-riscv.elf` | `myl.c` | 8 |
| `pc-prov-cons-arm.elf`, `-riscv.elf` | `pc.c` | 1 |
| `cyc-fmif-c1-c2-cpp3-arm.elf`, `-riscv.elf` | `cyc.c` | 10 |
| `eh-cppeh-ehx-arm.elf`, `-riscv.elf` | `eh.c` (also `uncaught`, `oom`) | 3 |
| `sh-cppsh-arm.elf`, `-riscv.elf` | `sh.c` (fixed-VA `cppsh`: constructor, vtable, new/delete) | 3 |
| `sa-arm.elf`, `-riscv.elf` | `sa.cpp` (shp, shq) | 6 |
| `sb-arm.elf`, `-riscv.elf` | `sb.cpp` (shp, shc) | 5 |
| `cb-arm.elf`, `-riscv.elf` | `cb.c` (cbk, shc) | 4 |
| `shx-arm.elf`, `-riscv.elf` | `shx.c` (fixed-VA shc address, per-process state) | 4 |
| `nl-arm.elf`, `-riscv.elf` | `nl.c` (libc-ISA.lib) | 8 |

The expected values come from the sources, in each app's call order: they
were checked by building the same sources for the PC and running them. On
the upstream build the boot self-test runs every test app on both roots,
the root's natively and the other's as guests (3 checks each: exec, its
checks pass, the app area is as before). The Pico 2 lean boot skips the
self-test; `test-shell.py` runs the 12 seeded shared-library apps at the
shell prompt instead. The shared-library apps run twice each (linked, then a
hit), and a check counts `shp`'s copies: at most one per slot.

On the upstream self-test, the C++ app's hard end (6 checks per ISA): `eh-cppeh-ehx-ISA.elf uncaught`
throws from `cppeh` with no handler, `eh-cppeh-ehx-ISA.elf oom` takes
`new (std::nothrow)` blocks until one is null (1 check in the app), then a
plain `new` until the runtime ends the app. Each must end with -1, not
stop the system. The modules' unwind tables are still registered then
(RISC-V: libgcc keeps its record of each in the module's globals), so
after each one `sh-cppsh-ISA.elf` runs in the same slot, overwriting
them, and then `eh-cppeh-ehx-ISA.elf` normally: it throws and catches
again only if the OS (or `rv_sup`) dropped the old tables. On the RISC-V
root one more check: no ended process keeps unwind tables. The upstream build puts all `libs/` files on the card; on Pico 2 CMake builds and seeds the selected 10-lib/6-app suite by default.

**Testing `m-riscv.lib` by hand** (ARM root, flashed with `--all`). On the
ARM root `myl-fmif-myl1-myl2-riscv.elf` is a guest, so `log` (called by
`myl1-riscv.lib`) can only come from `m-riscv.lib`:

1. In the shell: `rm m-riscv.lib`, then `exec myl-fmif-myl1-myl2-riscv.elf`:
   it fails with `unresolved import: log`.
2. From the PC: `./shell.sh --push tests/rp2350-unix-mixt/libs/m-riscv.lib`
   (73,684 B: it also checks that `rx` takes a file over 40 KB, step 2).
3. `exec myl-fmif-myl1-myl2-riscv.elf` again: its 8 checks print `[PASS]`
   and it exits with 0.

On the RISC-V root the same app is native and takes `log` from the OS, so
it does not need the library.
