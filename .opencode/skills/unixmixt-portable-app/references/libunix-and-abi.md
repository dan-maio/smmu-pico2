# libunix API, ABI and app/library constraints (reference)

Verified against `tests/rp2350-unix-lite/unix_abi.h`,
`tests/rp2350-unix-lite/libunix/unix.h`, `libunix/*.c`, `main.cpp`,
`docs/new_app.md` and `docs/libraries.md`.

## 1. App entry, arguments, output, exit

- Entry: `int main(int argc, char** argv)` (libunix `crt0.c` provides
  `app_entry` calling `main`). `argv[0]` is the app file name; at most 8
  arguments including name (`UNIX_MAX_ARGS 8`); argument strings ≤128 B in
  the slot's `unix_args_t`.
- Return value is the process exit code (0 success; `exec`/`wait` report
  `exit 0x...`). Guest apps return through the supervisor the same way.
- Output goes to the process's own dynamically allocated mux channel
  (`tty1..8`); headless apps get no channel. `printf`/`vprintf`/`snprintf`/
  `vsnprintf`/`puts`/`putchar`/`getchar` are provided; `printf` flushes its
  63-byte chunk buffer before returning. `getchar` is blocking and returns
  `EOF` when the process is killed.

## 2. libunix functions (from `unix.h`)

- **stdio:** `printf`, `vprintf`, `snprintf`, `vsnprintf`, `puts`,
  `putchar`, `getchar` (with libc-style `printf` formats supported by
  `stdio.c`: `%d %i %u %x %X %o %c %s %p %f %%`, width/precision/flags,
  no `%lld`).
- **string.h:** `memcpy`, `memmove`, `memset`, `memcmp`, `strlen`,
  `strcmp`, `strncmp`, `strcpy`, `strcat`, `strncpy`, `strchr`.
- **stdlib:** `atoi`, `strtol`, `abs`.
- **process/time:** `getpid`, `usleep(usec)` (1 ms steps), `sleep(sec)`,
  `sched_yield`, `sched_getcpu` (0/1; guests report 1 on Core 1).
- **mmap/mprotect:** `mmap(addr, len, prot, flags, fd, off)` (anonymous
  memory only; `MAP_ANONYMOUS` required; `MAP_PRIVATE`, `MAP_FIXED`,
  `MAP_GUARD` exist; `MAP_ANON` alias), `munmap`, `mprotect`. VRAM window
  is `0x60000000` with 32 MB size on both no-PSRAM profiles; SHM window is
  at `0x61F00000` (1 MB).
- **sys_* extensions:** `sys_vmalloc(bytes)`, `sys_vfree(ptr)`,
  `sys_getasid()`, `sys_cycles()`, `sys_write_file(name83, data, len)`,
  `sys_read_file(name83, dst, max_len, out_len)`,
  `sys_thread_create(fn, arg)` / `sys_thread_join(tid)`,
  `sys_should_stop()`, `sys_shm_open(name, bytes, flags)` /
  `sys_shm_close` / `sys_shm_unlink` (`SHM_CREAT`, `SHM_EXCL`, `SHM_TRUNC`),
  `sys_getc_nonblock()`, `sys_atomic_add(addr, delta)`,
  `sys_vread(va, dst, len)`, `sys_vwrite(va, src, len)`,
  `sys_flash_map(name, size)`, `sys_flash_mmap(name, size)`,
  `sys_flash_mmap_rw(name, size)`, `sys_overlay_load(name)` (Level-2A:
  swap the calling paged app's reserved overlay window to overlay ELF
  `name`, return its `overlay_entry`/`app_entry`, or NULL on error; old
  overlay pointers become invalid). SHM name must be <24 chars, at most 16
  live segments, window at `0x61F00000`–`0x61FFFFFF` in the 32 MB VRAM
  window; each segment gets a trailing 4 KB guard page.

### Memory, heap and stack semantics

- Active streamed flash cache (both profiles): app/ordinary-library code in
  `FK_APP` flash extent, globals/lib_hdr in 24 KB SRAM cache region, heap +
  declared main stack in a pool block (defaults from profile).
  Fallback/`UNIX_CODE_IN_SRAM`: placed code/libraries/globals + heap + main
  stack all in one pool block. Second-thread stack is a separate pool block
  taken at `sys_thread_create`/freed at join.
- Native app heap starts in the declared `.heap` region in the pool block;
  when allocation fails it can grow by up to 7 extra regions from the SRAM
  pool (first min 8 KB, doubling; no PSRAM heap area on pico2/WeAct). Guest
  heap starts in the declared `.heap` region and can grow via
  `RV_RPC_HEAP_GROW` up to 4 regions shared from the SRAM pool (private
  `rv_sup`/`arm_sup` allocator).
- Use VRAM (`mmap`/`sys_vmalloc`, `sys_vread`/`sys_vwrite`) for multi-KB
  working sets; stack/heap are SRAM and a few KB of locals can overflow a
  default stack.

### Important semantics

- **Threads:** the current OS supports one extra worker thread per process
  (`p->worker_active`; `sys_thread_create` returns `-1` if already active,
  invalid, no pool block, or guest). It returns a thread id ≥0 on success
  (currently 1); `sys_thread_join(tid)` only accepts that worker id and
  returns the worker's return value. Guest apps always get `-1`.
- **Stop:** `sys_should_stop()` returns non-zero after `kill`/Ctrl-C.
  Long loops must poll it; guest `kill` also sets task `stop_req`; sleeping
  tasks wake early on `stop_req`.
- **VRAM:** direct accesses are trapped/bulk-emulated; use
  `sys_vread`/`sys_vwrite` for tile/block copies. `sys_atomic_add` works on
  VRAM (serialized by SIO spinlock 31) and SRAM (native atomics); guest
  VRAM atomics go via RPC.
- **Guest RPC limits:** guest syscalls/VRAM traps go to `guest-proxy` on
  Core 0; every call/return is a synchronous mailbox round-trip. Keep
  blocks large (one vread/vwrite per tile/row) and avoid per-element
  traps/prints in hot loops.
- **Flash APIs:** on `weact-rp2350` (`flash_data_files=1`),
  `flash put FILE [NAME]` creates data files; `sys_flash_map` returns a
  direct XIP read-only pointer, `sys_flash_mmap` a read-only private VRAM
  view, `sys_flash_mmap_rw` a copy-on-write writable VRAM view. On `pico2`
  data files are disabled (`flash_data_files=0`), these APIs return NULL.
- **SHM:** named shared memory open/close/unlink is global across
  ISAs/processes; use `sys_atomic_add` for cross-core shared counters/flags.
- **File I/O:** `sys_write_file`/`sys_read_file` target FAT32 root files;
  file name is passed as C string (docs/comments call it name83 but long
  names are handled by FAT32 driver; keep names simple).

## 3. `UNIX_APP_NEEDS` / `.unix_needs`

- Macro in `unix.h` emits a `used` static `unix_needs_t` in section
  `.unix_needs`: magic `0x4E58554E` (`"NUXN"`), version 2 (`overlay_pages`
  field; version 1 accepted), fields in order `stack`, `heap`,
  `thread_stack`, `flags`, `overlay_pages` (bytes).
- Missing section/zero field -> defaults from selected `os_config`:
  - `pico2`: stack 8 KB, heap 4 KB, thread_stack 2 KB
  - `weact`: stack 12 KB, heap 6 KB, thread_stack 3 KB
- Loader rounds each size up to 32 B; stacks capped at 64 KB; heap capped
  by pool. On the active cache path (both profiles) heap + main stack must
  fit the SRAM pool (pico2 160/128 KB ARM/RV; WeAct 160/120 KB), while
  code/libraries run XIP from the app store and globals live in the 24 KB
  SRAM cache region. Fallback/`UNIX_CODE_IN_SRAM`: placed code/libs/globals
  + heap + stack must fit one pool block.
- `.thread_stack` is allocated at `sys_thread_create()` (not included in
  initial load check), freed at join; size it for both main and worker
  deepest paths. Default 2 KB is too small for apps with multi-KB local
  tile buffers -> HardFault `0x00040000`/`INVPC`.
- `.flags = UNIX_CODE_IN_SRAM` (bit 0) forces the whole app group into one
  process SRAM pool block on both profiles instead of the streamed flash
  cache.
- `.flags = UNIX_CODE_PAGED` (bit 1) opts a single-module app into the
  code-VMEM arena when `code_arena_kb > 0`; `.overlay_pages` reserves that
  many trailing arena pages as a fixed Level-2A overlay window (must satisfy
  `span_pages + overlay_pages <= CODE_ARENA_PAGES`, 16 pages on no-PSRAM).
  Overlay ELFs set `.flags = UNIX_CODE_OVERLAY` (bit 2) and export
  `overlay_entry`; they must be self-contained read-only code/rodata
  (no `.data`/`.bss`, no `.lib` imports) linked for the parent window and
  loaded with `sys_overlay_load(name)` (guest RPC `RV_RPC_OVERLAY_LOAD =
  31`). Loaded overlays persist in Flash `FK_APP` entries (`overlay=1`,
  format `dyn-share-objhdr-v5`, per-page CRC); a switch invalidates all
  previous overlay pointers.
- Inspect with `readelf -x .unix_needs`. C++ designated initializers work
  in the same order; guard macro with `#ifndef __linux__` for portable
  sources.
- Process file size limits on no-PSRAM seeding: with app cache enabled app
  ≤ app-store size (1 MB pico2 / 12 MB WeAct); cache-off/fallback ≤ pool−1;
  at runtime
  pushed/pool-loaded files must fit largest free pool block; libraries
  ≤1 MB seeded but all linked code/globals+heap+stack must fit pool.

## 4. Runtime imports available to apps/libraries

Native apps get C/C++ runtime from the OS (and ARM root `g_uos_exports`
µOS++ API table): `malloc`/`free`/`calloc`/`realloc`, `new`/`delete`,
`std::nothrow`, `atexit`, C++ guards/exceptions/RTTI (`__cxa_*`,
`__gxx_personality_*` where supported), `__unix_exit`, `__errno`, math
`sinf cosf logf sqrtf log`; RISC-V also frame registration symbols.
Guests get the same class from `arm_sup` / `rv_sup`; guest math comes from
`m-arm.lib` / `m-riscv.lib` (or explicit library), not libm linked in a
library.

Libraries must not assume a runtime of their own: libunix/libgcc code is
localized; their own undefined imports must be supplied by OS/supervisor or
another same-ISA library. `U __unix_sys` is normal (loader binds the API
table per module group); no TLS (`thread_local`/`__thread`); constructors/
destructors allowed and run before/after app in dependency order.

## 5. Library link rules quick matrix

| Item | Rule |
|---|---|
| File name | `name-arm.lib` / `name-riscv.lib`, ≤63 chars |
| Link | `-r ... app_elf.ld`, no crt0, no main; libunix+libgcc-app linked in and localized |
| Exports | only own source globals; helpers `static`; lowercase `nm` entries are local |
| Imports | OS/supervisor or other same-ISA library; app-defined imports force app-linked library |
| Cycles | allowed; treated as one linked unit |
| Math | don't link `-lm` into general lib; guest uses `m-isa.lib` |
| C++ | no-exception flags by default; EH requires `-fexceptions -frtti`, R-V `app_elf_eh.ld` + `crtbegin-rv.o`/`crtend-rv.o`, ARM `app_elf.ld`/ARM_FLAGS + EH flags (CMake `app_lib` currently no EH variant; extend or use Makefile) |
| WeAct/pico2 | both: library files cached `FK_LIBFILE` in flash, ordinary libraries in app's `FK_APP` flash extent (XIP) + globals in 24 KB SRAM cache region; `.unix_share` as `FK_LIBSHARE`; fallback/`UNIX_CODE_IN_SRAM` in SRAM pool block |
