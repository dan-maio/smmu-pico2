---
title: "SCL::static instead of SCL::reloc on the no-PSRAM boards: an analysis"
subtitle: "Pico 2 (4 MB) and WeAct RP2350B (16 MB): code and libraries in flash (XIP), globals in SRAM, big data in VMEM on the SD card"
date: "24 December 2026"
---

# 1. Question and short answer

Today the OS links every app and its libraries with **`scl::reloc`** at
`exec`: relocatable objects (`ET_REL`) are linked straight into the flash
app store, and the code runs in place from flash (XIP). The question is
whether SCL's **static** loaders could take its place on these two boards
(no PSRAM), and what that would change.

SCL has two static loaders, and they are very different:

| Loader | What it loads | Where the code runs | Verdict here |
|---|---|---|---|
| `scl::static` | a `-fPIC -shared` file (`ET_DYN`) | **RAM**: the whole image is copied into a buffer | **No.** Code in RAM breaks the rule that code runs only from flash, and these boards have only SRAM. |
| `scl::xip-static` | a split `-fPIC` `.so` built with `-msingle-pic-base -mpic-register=r10` | **flash** (XIP); only the data (GOT, `.data`, `.bss`) is copied to RAM (here: SRAM) | **Possible on ARM only, after real work.** It is the only static loader that fits the model. |

What `xip-static` would bring, and what it would cost:

| | |
|---|---|
| **Gains** | One flash copy per app file. Today a second running instance gets a second flash copy, and so does each different `exec -l` choice; on the Pico 2 all of them share a 1 MB store. A library would be one flash copy per file, where today it is a raw `.lib` copy (`FK_LIBFILE`) plus a linked copy inside every app that uses it. A first `exec` no longer links code: it only copies the file into flash and binds a few words. And a cached app no longer needs a globals block of its own reserved in the 24 KB SRAM cache-globals region while it is not running. |
| **Costs** | ARM only: RISC-V has no such loader and no compiler support for it, so the OS would keep `scl::reloc` for RISC-V and carry two loaders. SCL keeps one data copy per module, so it needs a patch before two processes can share a module. The cross-library trampoline repeats a name lookup on every call, and it breaks on functions whose arguments don't all fit in registers. Every app and library would have to be rebuilt as `-fPIC`. The prebuilt `newlib`, `libm`, `libgcc` and `libsupc++` are not PIC. `r10` becomes reserved everywhere an app runs. Every RW copy (one per module per process) comes out of a small SRAM budget. |

**Recommendation** (Section 9): do not switch the OS to `scl::static`. If
we want the gains above, the cheaper road is **a GOT inside `scl::reloc`**:
compile ARM apps and libraries with `-fPIC -msingle-pic-base` but keep them
as `ET_REL`, let `scl::reloc` build one GOT per app bundle, and give each
process its own data block, with `r10` pointing at it (Section 7). On these
boards that fits even better than on the PiZero: without PSRAM the OS
already links every ordinary library into the app's own flash copy (one
bundle per app), so the GOT road keeps today's layout and only makes it
position-independent. It keeps exec-time linking, `exec -l`, streaming, and
one loader for both ISAs. The first step is a small ARM prototype that is
measured with `bigcpp` (on the PiZero first, as the PSRAM repo's analysis
says, then here); nothing should change before that.

This document starts from the code-in-flash design (branch `code-in-flash`,
22–23 December 2026) of this repo (`mmu-pico2`, build option
`PICO2_NO_PSRAM`, `CMakeLists.txt:51`). It is the no-PSRAM counterpart of
`scl-static.md` in the PSRAM repo (`cortex-m33-pico2`). `PIC.md`
(21 December) studied the same SCL loaders for **libraries only**; this
analysis covers the whole `exec` path, apps included, and refers to
`PIC.md` for library details.

# 2. Where we start: code in flash with `scl::reloc`, no PSRAM

## 2.1 The two boards

| | Pico 2 (`os_config.json`) | WeAct RP2350B (`os_config-weact-rp2350.json`) |
|---|---|---|
| Flash | 4 MB (`flash_mb`, :116) | 16 MB (:120) |
| App store | 1 MB at `0x10300000` (:120, :124) | 12 MB at `0x10400000` (:124, :128) |
| Flash data files | off (`flash_data_files` 0, :128) | on (:132) |
| Processes at once | 3 (`max_procs`, :34) | 5 (:38) |
| SRAM process pool, ARM / RISC-V root | 160 / 128 KB (:54, :58) | 160 / 128 KB (:58, :62) |
| TLB frame floor | 64 KB (`frames_kb`, :26) | 64 KB (:30) |
| Cache-globals region (SRAM) | 24 KB (`flash_cache_globals_kb`, :132) | 24 KB (:136) |
| VMEM window | 32 MB, 48 L2 tables of 2 KB in SRAM (:62, :66) | the same (:66, :70) |

Both have 520 KB of SRAM and no PSRAM: the boot code sets
`g_psram_ok = false` (`tlb_smmu/src/ports/rp2350_uos_smp.cpp:452-455`), so
every PSRAM entry of the JSON (app area, library windows, PSRAM heap) is
unused. In the current ARM image (`build/arm/rp2350-unix-lite.elf`) the
OS's `.data` + `.bss` take 446 KB of SRAM, plus a 32 KB heap and an 8 KB
stack; that includes the 224 KB frame/pool arena (`s_sram`), the 96 KB of
L2 tables (`g_l2_sram`) and the 24 KB cache-globals region
(`s_sram_cdata_storage`).

## 2.2 What happens at `exec` today

1. The OS opens the app on the SD card and computes its key: size, CRC-32,
   ISA, the OS build (`g_build_id`, `tests/rp2350-unix-lite/main.cpp:4415`),
   and the libraries chosen with `exec -l` (`s_pick.key`, main.cpp:6496).
2. **A flash copy with that key exists and is not running**
   (`cache_lookup`, main.cpp:4577-4631): the OS copies its initial globals
   into its fixed globals block in the **24 KB SRAM cache-globals region**
   (main.cpp:3093-3101), takes a heap and a stack from the SRAM pool, and
   starts it from flash.
3. **No copy yet** (`cache_build`, main.cpp:6198): the OS chooses the
   libraries the app needs (from their symbol tables on the card); each
   library it needs is first copied as it is into the store
   (`FK_LIBFILE`, `libfile_get`, main.cpp:5309). Then `scl::reloc` links
   the app and those libraries into a free extent of the flash store.
   **Without PSRAM there is no library window**: every library is linked
   with the app, its globals in the app's own block, unless it is a
   fixed-VA shared library (`.unix_share`, `FK_LIBSHARE`)
   (main.cpp:6233-6244). The code is streamed through a 4 KB sector buffer
   (`load_split_set_stream_no_init`, main.cpp:6128); no copy of the code
   is ever in RAM. If any step fails, `exec` refuses the app
   (`exec: cannot run 'x' from flash`, main.cpp:8034): there is no other
   loader.
4. Big data lives in **VMEM** (TLB-SMMU): a 32 MB window per process,
   paged in SRAM frames (the shared arena, 64 KB floor) and swapped to the
   SD card's swap partition only. `TLB_SWAP_TIERED` (main.cpp:11478) has
   no PSRAM tier to use here, so the SD backend is the whole swap
   (`rp2350_uos_smp.cpp:683-702`).

The OS uses only this part of `scl::reloc`: `measure_split_set_no_init`,
`load_split_set_stream_no_init`, `module_set`, `stream_layout`,
`stream_options`, `stream_sink`, `sym`, `section_ranges`. It links only the
`scl::reloc` target (`CMakeLists.txt:203`, `:219`). Apps are built with
`-fno-pic` (plus `-mlong-calls` on ARM, and `-mcmodel=medany` on RISC-V)
(`cmake/guest-apps.cmake:91-98`, `tests/rp2350-unix-mixt/elf-app.mk:34-45`);
the CMake functions `app_elf` and `app_lib` (`cmake/guest-apps.cmake:191`,
`:231`) build every app and library as such a relocatable object (`-r`).

## 2.3 What is fixed when the link is done

`scl::reloc` writes **absolute addresses** into the code: the flash
addresses of functions, and the SRAM addresses of the globals. So a flash
copy works only with **one** globals block. That one fact explains most of
today's limits:

| Today | Why |
|---|---|
| A second running instance of an app gets a **second flash copy** (linked again, written again) (main.cpp:4622) | its globals must sit in another block, and the code holds the first block's addresses |
| Each `exec -l` choice gets its own flash copy (the key includes the choice) | the chosen library's addresses are linked into the code |
| A kernel rebuild makes every copy stale | the key includes the OS build: calls into the OS are absolute |
| **Every cached app keeps its globals block reserved in the 24 KB region, running or not** (main.cpp:4189-4195; reserved again at boot, :4490-4509) | the code was linked for that block's address; when the region is full, the OS drops the oldest cached app that is not running to make room (`cache_evict_one`, main.cpp:6345) |
| A library is stored **twice and more**: once as the raw file (`FK_LIBFILE`), once linked inside each app that uses it | there are no library windows without PSRAM, so a library's globals go into each app's block (main.cpp:6233-6244); no `FK_LIBUNIT` entry is made on these boards |
| The one-copy shared library (`.unix_share`, `FK_LIBSHARE`) keeps its data at a fixed VMEM address per process | the only way to share code without PIC; every write to its data traps in the SMMU (about 2.1 µs each, `docs/libraries.md:269`), and its pages are swapped to the SD card, not PSRAM |
| A first `exec` of `bigcpp` costs 2 to 5 s more than its run (`docs/big_code_and_data.md:97-102`, `:123-124`) | reading the files, linking them, and programming flash; nobody measured how that time splits between the three |

What is **not** a problem today: the code runs at full speed from flash (a
cached run is within 3.5 % of a first run, and the ARM native interpreter
takes the same cycles as on the PiZero, `docs/big_code_and_data.md:118-120`).
Big data in VMEM is the same whichever loader is used; on these boards it
is the slow part (SD swap), and no loader changes that.

# 3. SCL's two static loaders

Both were read from the SCL clone the OS builds with
(`build/xpacks/@dan-maio/SCL-shared-new`, at the 7 patches in
`patches/SCL-shared-new/`; its `common-elf-reader` carries the one patch
in `patches/elf32_read_parse-new/`). The clone is the same as in the PSRAM
repo, so everything in this section holds unchanged.

## 3.1 `scl::static`: the whole image in RAM

`Module::load_file()` / `shlib_loader::load_bin()` (`src/static/module.cpp`,
`src/static/shlib-loader.cpp`) copy every `PT_LOAD` segment (code
included) into one RAM buffer, then patch the library's GOT
(`R_ARM_RELATIVE`, `ABS32`, `REL32`, `GLOB_DAT`, `JUMP_SLOT`, TLS) and
**main's** GOT too, with a journal so that `unload()` can undo it. It uses
`std::vector`, `std::string` and `std::unique_ptr`, and handles ARM `ET_DYN`
files only.

This is ruled out by the first rule of the model: code never runs from
SRAM. On these boards there is no other RAM, and SRAM is already almost
all given out (2.1). `PIC.md` §5.1 lists its other conflicts (main's GOT,
hosted C++, no notion of a process slot).

## 3.2 `scl::xip-static`: code in flash, data in RAM

From `include/xip/static/adapter.hpp`, `src/xip/static/adapter.cpp` and
`src/xip/xip-cross-call.c`:

- **The file:** a split `-fPIC` `.so` (`-fpic -msingle-pic-base
  -mpic-register=r10 -mno-pic-data-is-text-relative -shared -T
  xip-split.ld`): one read-execute segment (code and read-only data), and
  one read-write segment (GOT, `.data`, `.bss`), with the virtual address
  equal to the file offset.
- **`r10` = the GOT address.** The module reaches its own globals through
  `r10`, never through an absolute address, so its code does not depend on
  where the data is.
- **Before programming flash** (`bind_host_imports(image, flash_base)`,
  `adapter.cpp:157`): every function import from main (`R_ARM_JUMP_SLOT`)
  is written into the image's **flash** GOT. A PLT stub reads its GOT slot
  PC-relatively, so when it runs from flash it reads the flash copy, never
  the RAM copy. NOR flash can only clear bits after programming, so this
  binding must happen before the write. `load()` refuses a module whose
  PLT slots are still unbound.
- **At load** (`load(blob, m)`): allocate the RW segment in RAM
  (`fw::image_arena()`, `adapter.cpp:297`), copy it, apply the relocations
  (main's data imports go into the RAM GOT), register the unwind table
  (`dl_exidx_register`, `adapter.cpp:352`), and run the constructors from
  flash with `r10 = got_base`.
- **The arena:** `fw::image_arena()` is a region between the linker
  symbols `_simage_arena_start` and `_simage_arena_end`
  (`src/image-memory.cpp:5-16`). The OS's link script
  (`tests/rp2350-unix-lite/unix.ld`) defines no such region today; it would
  have to be cut out of SRAM.
- **Main's symbols:** from main's `.dynsym` (a `-pie` firmware), or from a
  table given with `set_symtab()` (`adapter.cpp:50`). The OS already has
  such a table (`g_uos_exports`, main.cpp:1456, generated by
  `cmake/gen-uos-exports.py`).
- **Library → library calls:** the import's GOT slot points at
  `xip_cross_call`, which finds the callee among the loaded modules,
  switches `r10` to the callee's GOT, calls it, and restores the caller's
  `r10`.
- **ARM only:** in SCL, RISC-V relocations exist only in `scl::reloc` (our
  patch 0003).
- **Tested** on the PiZero RP2350B, with its data in SRAM or PSRAM
  (SCL's own test repo, `~/Downloads/GIT/SCL-TESTS-shared-new.git`,
  `pico2-pizero-shared/README.md:89`); not on these boards, and not in this
  OS. (That repo's `run-all-weact.sh` is for a WeAct F411CE, an STM32
  board, not the WeAct RP2350B.)

# 4. `xip-static` applied to this OS

## 4.1 The new `exec` flow (ARM)

1. Key = the file's size, CRC-32 and the OS build. **The process and the
   `-l` choice are no longer in the key**: the code is the same for every
   instance and every choice.
2. **Copy exists:** allocate the module's RW segment for this process in
   SRAM (the cache-globals region or the SRAM pool), copy it, apply the RW
   relocations, set `r10` for the process's first thread, and start it.
   A second instance does the same with its own RW segment. **No second
   flash copy is made.** When the process ends, its RW segment is freed:
   nothing stays reserved for a cached app that is not running.
3. **No copy:** copy the file from the card into a flash extent and bind
   its main imports on the way (`bind_host_imports` on each 4 KB sector
   before it is programmed). **The code is not relocated**: the file is
   already position-independent. The library files (`.so`) are handled
   the same way, once each, whatever app or slot uses them; the raw file
   copy (today's `FK_LIBFILE`) and the code that runs become one copy.
4. Big data: unchanged (VMEM, SD swap).

## 4.2 What it would gain

| | Today (`scl::reloc`, no PSRAM) | With `xip-static` (ARM) |
|---|---|---|
| Flash copies of one app | 1 per running instance, and 1 per `exec -l` choice | 1 per file |
| Flash copies of one library | 1 raw file (`FK_LIBFILE`) + 1 linked inside every app bundle that uses it, or 1 `FK_LIBSHARE` | 1 per file |
| SRAM held by a cached app that is not running | its whole globals block, in the 24 KB region | none |
| First `exec` | link app and libraries, then program flash | copy and program flash, binding a few words; no code relocation |
| Shared-library data | full speed (linked into the app's block); trapped (~2.1 µs per write, SD-swapped pages) for `.unix_share` | full speed, one RW copy per module per process |
| Start of a second instance | link and write another flash copy | copy RW and relocate it |
| Store key | includes the OS build and the `-l` choice | still includes the OS build: main's imports are bound into flash (5.8) |

On the Pico 2 the flash rows matter most: its whole store is 1 MB (less
the 32 KB directory and the 4 KB scratch sector, main.cpp:3421-3425), and
with `max_procs = 3` a second instance of a large app can fill it. The
SRAM row matters on both boards: 24 KB is shared by every cached app, so
today a few cached apps with big globals push each other out of the
store.

# 5. What blocks it, or costs

## 5.1 RISC-V: no loader, no compiler support

`xip-static` handles ARM relocations only. GCC has no
`-msingle-pic-base` for RISC-V: a RISC-V `-fPIC` object reaches its GOT,
its local data and its string literals PC-relatively (`auipc`), so the GOT
must stay at a fixed distance from the code. That rules out a flash code
copy with a per-process GOT in RAM. On top of that, the RISC-V linker here
refuses `-shared` and `-pie` (`PIC.md` §4.2). So **RISC-V apps keep
`scl::reloc`** whatever ARM does, and the OS carries two loaders and two
flash-store formats. Both boards build both roots (presets `arm`, `riscv`,
`weact-arm`, `weact-riscv`), so this cost is paid in full.

## 5.2 Guests

An app of the other ISA runs on Core 1 under its supervisor (`rv_sup` or
`arm_sup`). An ARM guest on the RISC-V root would need the `xip-static`
relocation and `bind_host_imports` code in the RISC-V root (the parser is
portable C++), and the trampoline on the ARM supervisor side. That is
possible, but it is one more case to build and test; RISC-V guests on the
ARM root stay on `scl::reloc` (5.1). The boot self-test of these boards
runs `bigcpp` both natively and as a guest on each root
(`docs/big_code_and_data.md:83-88`), so both cases would need it.

## 5.3 One data copy per module

SCL keeps one `SModule` per loaded module (one `got_base`), in a global
list (`g_modules`, 8 entries, `adapter.cpp:73-74`). Loading the same flash
blob twice does give two RW copies, but `xip_cross_lookup`
(`adapter.cpp:431`) identifies the **caller** by the flash address of its
GOT slot and then takes the **first** module that matches. With two
processes on the same library, the second process's calls would run with
the first process's data. Before two processes can share a module, SCL
needs a patch: a per-process module set, selected by the current process.
Eight modules is also small next to the WeAct's 5 processes: `bigcpp` alone
is the app and three libraries.

## 5.4 The cross-library trampoline

- **A name lookup on every call:** each library → library call goes
  through `xip_cross_lookup`, which walks the loaded modules, maps the GOT
  slot back to its relocation, and compares symbol names. Nothing is
  cached. For `bigcpp`'s hot paths (CRC-32, LZ, FFT) that is a real cost
  that a link-time binding does not pay.
- **Five or more arguments:** the trampoline pushes 40 bytes (`r4`–`r7`,
  `r10`, `lr`, `r0`–`r3`) before `blx` (`xip-cross-call.c:59-74`). A callee
  that reads arguments from the stack (a fifth integer argument, a large
  structure) would read the wrong slots.
- **Per-module `r10`:** `docs/psram_flash_apps_design.md:763-767` already
  rejected per-module base registers (`r9` there) for this reason.
  Callbacks, virtual calls, function pointers given to the OS, and C++
  exceptions can enter a module without going through a known PLT slot,
  and then they run with the wrong `r10` (`PIC.md` §5.2, §6.3 option 3).

## 5.5 Prebuilt libraries are not PIC

`libc-arm.lib` is built from the toolchain's `libc_nano`
(`tests/rp2350-unix-mixt/libs/Makefile:150-169`); `libm` (in `m-arm.lib`,
`cmake/guest-apps.cmake:273-300`), `libgcc` (copied without its unwinder,
`cmake/guest-apps.cmake:126-141`) and `libsupc++` are prebuilt too. None of
them is compiled with `-fPIC -msingle-pic-base`: their code holds absolute
addresses of their own data (the newlib reent structure, the malloc
state). Under `xip-static` they could not be shared modules. Either newlib
and the C++ runtime are rebuilt from source with the PIC flags (a new
toolchain job), or they stay linked per app with `scl::reloc` (`PIC.md`
§4.3).

## 5.6 The `r10` contract

- **Apps and libraries:** `r10` is reserved (`-mpic-register=r10`). That
  leaves one register fewer for the compiler.
- **The OS (main):** it can be built normally. `r10` is callee-saved under
  the AAPCS, so OS calls return it unchanged, and the context switch
  already saves `r4`–`r11` per thread. SCL calls this "main is r10-free"
  (`adapter.hpp:17`).
- **Every place where the OS enters app code** must set `r10` first:
  thread start (the main thread and `pthread`-style threads), the
  constructors and destructors, `atexit` handlers, and any callback the OS
  makes into the app. The supervisors (`arm_sup`) need the same.
- **C++ exceptions:** unwinding through modules works in SCL
  (`dl_exidx_register`, the trampoline's `.save` directives). Our
  `cppeh` and `bigcpp` cases (main.cpp:11912, :11974) would still have to
  be tested.

## 5.7 Build changes

Every ARM app and library would have to be rebuilt as a split
`-fPIC -shared` `.so` (`ET_DYN`, new link script `xip-split.ld`, flags in
SCL's `docs/USING-SHARED-LIBRARIES.md` §6.3), with matching changes to
`app_elf`, `app_lib` and `math_lib` in `cmake/guest-apps.cmake`, every app
`Makefile`, `cmake/seed-apps.py` (its `--max` size limit is the app store
size, `cmake/guest-apps.cmake:549-554`) and the self-test. The host build
is not affected; it already builds the libraries as `.so` files.

## 5.8 Flash and the OS build

`bind_host_imports` writes main's function addresses into the flash copy,
so a copy is still bound to one OS build, as it is today. To get rid of
that, OS calls would have to go through a data table instead (a
`GLOB_DAT` import, such as libunix's `__unix_sys` pointer,
`tests/rp2350-unix-lite/libunix/crt0.c:10`, which lives in the RAM GOT).
Today only libunix's own I/O uses `__unix_sys`. A native app's other
imports from the OS (the functions in `g_lib_exports`, main.cpp:1961, and
the µOS++ API in `g_uos_exports`, both resolved by `os_resolve`,
main.cpp:1976) are direct calls, and those are the part that would change.

## 5.9 `exec -l`

The choice moves from link time to load time: with one flash copy per
file, the `-l` picks decide which loaded module the trampoline finds.
That only works once the per-process module set (5.3) exists.

## 5.10 Size and speed

PIC code reaches a global through the GOT: one load from `[r10, #offset]`,
then the access. Today it is one load from a literal pool, then the
access, so the instruction count is about the same. The differences: the
GOT is in RAM while the literal pool is in flash (through the XIP cache);
on these boards that RAM is SRAM, so a GOT load is no slower than today's
literal-pool load (on the PiZero the GOT would sit in PSRAM, behind its
cache). `r10` is not available to the compiler, and calls into other
modules go through a PLT stub and, between libraries, the trampoline.
Nobody has measured this on this OS. `bigcpp` (24 checks, timed parts) is
the benchmark to use; on these boards its VMEM part (3.2 to 3.6 G cycles,
SD swap, `docs/big_code_and_data.md:106-117`) dwarfs the rest, so the
interpreter, text and number parts are the ones to compare.

## 5.11 SRAM for the RW copies

Every module that runs needs its RW segment (GOT, `.data`, `.bss`) in
SRAM, one per process. Today that space is the app's block in the 24 KB
cache-globals region (app and libraries together) plus the SRAM pool for
heap and stack. Under `xip-static` the same bytes are needed, plus one GOT
per module, plus SCL's own arena (3.2), which would have to come out of
the same 520 KB that the OS already fills (2.1). The 24 KB region would
become a pool for running processes only (3 or 5 at once), which is
better use of it than today, but its size (or the pool's) may have to
change.

# 6. Summary of the `xip-static` route

| Topic | Effort | Risk |
|---|---|---|
| New ARM loader path in the OS (store format, `bind_host_imports` while streaming, RW per process, an SRAM arena in `unix.ld`) | large | medium |
| SCL patch: per-process module set, cached cross-call targets, stack arguments in the trampoline | medium | medium |
| Rebuild all ARM apps and libraries as split `.so`; new link script | medium | low |
| newlib / libm / libgcc / libsupc++ as PIC, or kept per app | large | high |
| `r10` at every OS → app entry; supervisors | medium | high (silent data corruption if one entry is missed) |
| RISC-V: stays on `scl::reloc` | none | two loaders to maintain |

# 7. A third way: a GOT inside `scl::reloc`

The gains in 4.2 come from **position-independent code with a data base
register**, not from the `ET_DYN` format or from SCL's static loader. The
same gains can be had while keeping `scl::reloc` and its `ET_REL` files:

1. Compile ARM apps and libraries with `-fPIC -msingle-pic-base
   -mpic-register=r10 -mno-pic-data-is-text-relative -mlong-calls`, still
   as relocatable objects (`-r`). Their relocations then include
   `R_ARM_GOT_BREL` (the offset of a GOT entry from the GOT start) and
   `R_ARM_GOTOFF32` (the offset of a datum from the GOT start).
2. At link time, `scl::reloc` builds **one GOT for the whole bundle** (the
   app and the libraries it was linked with) and places it at the start of
   the bundle's data block. The code gets only offsets (constants), so the
   flash copy no longer depends on where the data block is.
3. Each process (each instance) gets its own data block: the initial
   `.data`, the GOT (data entries = block address + offset, filled in a
   short loop at start; function entries = flash addresses, the same for
   everyone), and `.bss`. `r10` = the block's address, set at thread start.
   The block is taken at start and freed at exit, so a cached app that is
   not running holds no SRAM.

On these boards this is today's layout made position-independent: the OS
already links every ordinary library into the app's bundle, with one data
block for app and libraries (main.cpp:6233-6244, 6326-6345). Nothing about
library sharing is lost, because without PSRAM library code is not shared
between apps today either (only `.unix_share` libraries are, and they can
keep their fixed-VA path).

| | `xip-static` | GOT in `scl::reloc` |
|---|---|---|
| File format | new (`ET_DYN` split `.so`) | unchanged (`ET_REL`, new compile flags) |
| `exec -l`, library choice from symbol tables, streaming into flash | to be rebuilt around the new loader | kept as they are |
| `r10` | one per module; swapped between libraries by the trampoline | **one per process**: the whole bundle shares one GOT, so no trampoline and no swaps (the "slot-wide `r10`" of `PIC.md` §6.1) |
| Library → library calls | trampoline with a name lookup on each call | direct, resolved at link time |
| One flash copy per | file | app bundle (app and its libraries); instances share it |
| Libraries shared between different apps | yes | no: each app bundle carries its libraries, **as it does today on these boards** |
| `FK_LIBFILE` raw copies | merge with the code that runs | stay (exec links from them) |
| SRAM per running process | one RW segment per module, plus SCL's arena | one data block for the bundle, as today |
| SCL work | per-process module set, trampoline fixes | GOT relocations (`GOT_BREL`, `GOTOFF32`, `BASE_PREL`) and GOT building in `scl::reloc`; today it handles none of them |
| RISC-V | not possible | not possible either (5.1), but RISC-V simply keeps the same loader with absolute links, so there is still **one** loader |
| Prebuilt non-PIC libraries | must be rebuilt or kept separate | the same problem (5.5): a non-PIC object in a bundle pins that bundle to one data block |

What a GOT in `scl::reloc` still needs, like `xip-static`: the `r10`
contract (5.6), PIC-built newlib or per-app linking of the prebuilt
libraries (5.5), and a measurement (5.10).

# 8. What is different on the PiZero (PSRAM repo)

The PSRAM repo's `scl-static.md` reaches the same conclusions. Its
starting point differs in these ways:

- Cached apps' globals go to a 256 KB `Cache Data` area in PSRAM, not a
  24 KB SRAM region, so the "reserved while not running" cost is much
  smaller there.
- Libraries get a per-slot library data window in PSRAM, so a library is
  linked once per slot (`FK_LIBUNIT`) and shared by the apps of that slot.
  There, the GOT road gives up that sharing; here there is none to give
  up.
- The VMEM window is 256 MB, swapped to PSRAM first and then to the SD
  card; here it is 32 MB, swapped to the SD card only.
- The app store is 12 MB, as on the WeAct RP2350B; the Pico 2's 1 MB store
  makes the flash savings worth more here.
- The RW copies of `xip-static` (or the per-process data blocks of the GOT
  road) could go to PSRAM there; here they compete for SRAM with the TLB
  frames, the page tables and the process pool.

# 9. Recommendation

1. **Do not replace `scl::reloc` with `scl::static`**: it runs code from
   RAM.
2. **Do not adopt `scl::xip-static` as it stands**: it is ARM only, keeps
   one data copy per module (and at most 8 modules), and needs a
   trampoline (with a name lookup on every call) for every library →
   library call, plus a second loader for RISC-V and an SRAM arena the OS
   does not have.
3. **If the gains are wanted** (one flash copy per app whatever the
   instances and `-l` choices, no code relocation at `exec`, no SRAM held
   by cached apps that are not running), take the GOT in `scl::reloc`
   (Section 7), ARM first, as an optional flavor that the OS detects in
   the object (GOT relocations present): ARM files built without it, and
   RISC-V, keep today's path.
4. **First step, before deciding:** the prototype on the PiZero, ARM root,
   described in the PSRAM repo's `scl-static.md` (a new SCL patch 0008
   with `GOT_BREL`, `GOTOFF32`, `BASE_PREL` and a bundle GOT; `hello` and
   `calc` in two instances from one flash copy; `bigcpp` both ways). Port
   it here only after that; then measure on the Pico 2 (ARM root) how many
   cached apps the 24 KB region holds with and without the change, and
   `bigcpp`'s interpreter, text and number times.
5. Independent of this: the comment above `cache_build` in
   `tests/rp2350-unix-lite/main.cpp` (lines 6193-6196) still says "1: not
   cached (fall back)" and "globals go to the fixed PSRAM cache data
   block". There is no fallback since the RAM loader was removed (1 makes
   `exec` refuse the app, main.cpp:8034), and on these boards the globals
   block is in the SRAM cache-globals region.

# 10. Sources

- SCL (`build/xpacks/@dan-maio/SCL-shared-new`): `include/static/shlib-loader.h`,
  `src/static/*`, `include/xip/static/adapter.hpp`,
  `src/xip/static/adapter.cpp`, `src/xip/xip-cross-call.c`,
  `src/xip/relocate.cpp`, `src/image-memory.cpp`,
  `src/reloc/reloc-loader.cpp`, `common-elf-reader/include/loader/arm-reloc.hpp`,
  `docs/USING-SHARED-LIBRARIES.md` (§1.2, §2.3, §2.4, §6.3); patches in
  `patches/SCL-shared-new/` and `patches/elf32_read_parse-new/`.
- This repo: `os_config.json`, `os_config-weact-rp2350.json`,
  `cmake/os-config.cmake`, `tests/rp2350-unix-lite/main.cpp`
  (`cache_lookup`, `cache_build`, the store keys and entry kinds
  `FK_APP`…`FK_LIBSHARE` at lines 3430-3447, the SRAM cache-globals region
  at 3093-3101), `tlb_smmu/src/ports/rp2350_uos_smp.cpp` (no PSRAM, SRAM L2
  tables, SD-only swap), `cmake/guest-apps.cmake` (`app_elf`, `app_lib`,
  build flags), `tests/rp2350-unix-mixt/elf-app.mk`,
  `docs/big_code_and_data.md` (model and Pico 2 benchmarks),
  `docs/libraries.md` (store entries, fixed-VA cost), `PIC.md` (the
  library-level study), `docs/psram_flash_apps_design.md`.
- The PSRAM repo's `scl-static.md` (`cortex-m33-pico2`), the analysis this
  one follows.
