---
title: "How code runs now, in plain English (big apps, paging and overlays)"
subtitle: "Pico 2 / WeAct no-PSRAM port: Flash XIP, 64 KB SRAM code arena, Level-2A overlays and test workflows"
date: "22 December 2026"
---

# How code runs now, in plain English (including big code)

This page explains how Pico 2 / WeAct runs programs without PSRAM, and how
the new code-paging feature works. It avoids technical terms where possible.

## The normal way programs run

The board's flash memory is much bigger than its fast working memory.
So most programs do **not** copy their whole list of instructions into fast
memory. The instructions stay in flash, and the processor runs them directly
from there.

Only the changing things — variables, heap and stack — go into the small
fast memory.

That means a fairly large program can work as long as:

- its file fits in the flash app store (`pico2`: 1 MB, `weact-rp2350`: 12 MB),
- its writable data fits in the 24 KB shared data area,
- its heap and stack fit in the SRAM pool.

This is how large programs already worked before the new code-paging feature.
The instructions stay in flash; only the live data uses fast memory.

## The new code-paging way

The new feature is for code that is copied into fast memory and then loaded
piece by piece.

Think of it like this:

- Fast memory has a **64 KB workbench**.
- The workbench is divided into **16 small boxes**, each holding 4 KB of code.
- The program's code is stored safely in flash as those same 4 KB pieces.
- At the start, the boxes contain only a **stop marker**, not the real code.

When the processor tries to run code from a box that has not been loaded yet:

1. The processor hits the stop marker.
2. The system catches that.
3. It copies the missing 4 KB piece from flash into that box.
4. It jumps back and runs the instruction again.
5. From then on, that piece runs at full speed.

## What happens when the workbench is full

If all the boxes are in use and another piece is needed, the system throws
out a piece that has not been used recently, then loads the new one. If the
program needs the thrown-out piece again later, it is simply copied back
from flash.

So a program can use more code than fits on the workbench at one time. Only
the pieces being used right now need to be in fast memory.

For example, this shell command limits a program to four loaded pieces:

```text
code limit 4
```

Then a multi-piece program loads a few pieces, throws out old ones, and
reloads them as needed. With `code limit 0`, that limit is turned off.

## What stays loaded all the time

Read-only data and similar fixed pages are loaded once and kept permanently.
Also, each 4 KB code piece must contain complete functions: a function must
not start in one piece and continue into another. The special paged programs
are built with that layout.

## Extra safety

Each 4 KB piece has a stored checksum. When a piece is copied from flash,
the checksum is checked. The `flash check` command checks all of them too.
If flash data is damaged, the system notices instead of running bad
instructions.

## How the two processors share it

On the ARM root, the RISC-V guest runs on the other processor. On the RISC-V
root, the ARM guest does the same. When a guest hits an unloaded code piece,
it sends a small request to the main processor. The main processor loads the
piece into the shared workbench, and the guest continues.

## Inside the OS: how the pieces work together

This section maps the plain-English ideas to the actual implementation in
this no-PSRAM project:

- **The portable core** is `tlb_smmu/code_vmem.c` with its public header
  `tlb_smmu/include/tlb_smmu/code_vmem.h`. It manages a fixed arena base and
  page count, contiguous per-app spans, 16-byte page descriptors and page
  states `FREE → STUBBED → LOADING → RESIDENT` (plus `FAULTED` when a
  backing read/install/verify fails). Each page records its owner, span
  index, backing reference, per-span ARM/RISC-V ISA, pinned flag and LRU
  stamp. A stub page contains repeated faulting halfwords (ARM `0xDE00`
  UDF or RISC-V `0x0000`); fetching it raises an exception, and the core
  decides whether to load/retry (`LOADED`), report a real app fault
  (`REAL`), retry a concurrent load (`BUSY`) or fail safely
  (`NOT_OWNED`/`FAULTED`). `make -C tests/code-vmem test` exercises the core
  without hardware (191 checks / 0 failed).
- **The 64 KB workbench is SRAM.** On Pico 2 / WeAct `s_sram` holds
  `(FRAMES_KB + SRAM_POOL_KB)` KB (224 KB ARM / 192 KB RV on `pico2`;
  224/184 KB on WeAct). With `code_arena_kb = 64` the top 64 KB is carved
  off as the executable code arena (`code_arena_base_runtime() = s_sram +
  kArenaBytes`; `free` prints its SRAM address, e.g. `0x2002f000` ARM /
  `0x20033000` RV in the `pico2` build), leaving 160/128 KB usable TLB/pool
  arena on `pico2` and 160/120 KB on WeAct. With the 64 KB TLB floor, the
  effective process pool is 96/64 KB `pico2` and 96/56 KB WeAct (configured
  160/128 and 160/120 KB). The 16 page descriptors (`s_code_pages[16]`,
  256 B) and 4 KB SRAM staging buffer (`s_code_stage`) are small static
  `.bss` objects. `code_arena_kb = 0` disables the runtime; CMake validates
  `code_arena_kb` as a multiple of 4 KB in 0..512 that leaves room for one
  default app in each pool. There is no PSRAM code arena or PSRAM fallback.
- **The OS callbacks** live in `tests/rp2350-unix-lite/main.cpp`. ARM
  reaches the manager through the UsageFault hook
  (`tlb_usagefault_hook`); RISC-V through its illegal-instruction hook in
  `tlb_emulate_rv.c`. A page read comes from the app's persistent Flash
  extent, is checked against the per-page CRC-32 manifest, passes through
  the 4 KB SRAM `s_code_stage`, and is copied into the executable SRAM arena
  with `cpu_mb`/`cpu_sync_i` instruction synchronization (no PSRAM/XIP cache
  maintenance is needed for SRAM writes); installed bytes are verified with
  `memcmp`. A global code lock serializes staging/install/span/eviction
  across both cores. Guest apps on Core 1 send `RV_RPC_CODE_FAULT` to Core
  0, which loads the page into the same shared arena; the guest then retries
  the instruction.
- **Persistent entries and integrity:** a paged app's first run
  stream-links it into a Flash `FK_APP` extent (`dyn-share-objhdr-v5`)
  marked `paged=1` with linked page images, initial globals stored in the
  24 KB SRAM cache-globals region, and a per-page CRC-32 table. Later runs
  reuse the entry and fixed `code_base` span (or allocate a new span/extent
  if busy). The paged path requires the Flash app cache; with
  `code_arena_kb = 0` the app uses the normal cache/loader path. Overlay
  images get their own Flash entries (`overlay=1`, same CRC manifest) and
  the base app's ABI v2 `.overlay_pages` reserves their fixed window;
  `sys_overlay_load()` remaps the window with `code_vmem_remap_pages()`,
  installs/pins fixed overlay pages and returns its entry. Switching
  invalidates old overlay pointers; reloading the active overlay is a
  no-op; active extents are protected from eviction and overlay loads/Flash
  shell mutations are serialized. Guests requesting a Flash write park on
  `sup_halt_req` while Core 0 performs it.
- **Diagnostics and limits:** `codetest`, `code info|stats|limit|evict|reset`,
  `free` (`Code Arena` SRAM line) and `flash check` show/verify arena spans,
  page states, page-ins, evictions, failures and per-page CRCs. `code limit
  4` forces LRU eviction/refill; fixed/pinned pages and unsafe owners are
  never evicted. The current implementation is complete for single-module
  page-separated fixtures and read-only overlays; general arbitrary-layout
  SCL paging, `.lib` modules in paged apps and privileged-app hardware W^X
  remain future work. Native apps still run privileged, so this is an
  integrity/managed-working-set feature, not a security sandbox.

## Using it with big code

In one sentence: normal big programs run their instructions directly from
flash and keep only data in fast memory; the new code-paging mode instead
keeps a 64 KB fast-memory workbench, loads 4 KB code pieces from flash when
touched, throws out old pieces when needed, and checks each piece for
corruption.

A regular paged program's whole code span must fit the 16 boxes (64 KB),
although only a few boxes need to be in fast memory at once. To go beyond
that with the paged mechanism, a paged app can reserve a **shared overlay
window** at the end of its 16 boxes:

- The base app declares how many boxes it wants for overlays
  (`.overlay_pages = N`).
- Its base code uses the other boxes; the overlay window is a fixed set of
  boxes at the end of the app's span.
- Separate overlay files are built with `UNIX_CODE_OVERLAY`. Each one is
  self-contained read-only code/rodata and is linked for the same overlay
  window address.
- The app calls `sys_overlay_load("overlay.elf")`. The system links the
  overlay once into flash (with per-page checksums), throws away the old
  overlay in the window, maps the new one there, and returns its entry
  point. The app calls that entry point; calling another overlay later
  replaces the window again. Old overlay pointers are no longer valid.
- Overlay A, overlay B, overlay C … can be any number of files; only the
  base app plus the **currently selected** overlay need to fit the 16
  boxes. For example, the fixtures use 5 base pages + an 8-page window:
  base + A + B are 5 + 8 + 8 = 21 logical pages (84 KB), larger than the
  64 KB arena, while at run time only 13 boxes are reserved.
- Because `sys_overlay_load` is explicit (the app calls it before switching),
  no tracking of function pointers or automatic relocation is needed. This
  is the Level-2A overlay design described in `README-PICO2.md` and
  `docs/code_vmem_plain_english.md`.

Truly large programs that do not need overlay switching still use the
normal flash-running mode, which can use the full app store (1 MB on
`pico2`, 12 MB on `weact-rp2350`). The paged mode is selected per program
with `UNIX_CODE_PAGED`; the fixtures are in
`tests/rp2350-unix-mixt/paged/` (`paged*` use up to 10 pages;
`paged-overlay*` + `paged-ovl-a/b*` use 5 base + 8 overlay-window pages,
with two interchangeable 8-page overlay images).

## The three ways a big app can run now

There are three ways a large program can run on the no-PSRAM boards:

| Way | What it is | Where code runs | Size limit |
|---|---|---|---|
| **Normal big app** | Ordinary app streamed into the Flash app store | Flash XIP | Up to the Flash app store: **1 MB on `pico2`, 12 MB on `weact-rp2350`** |
| **Paged app** (`UNIX_CODE_PAGED`) | App split into 4 KB pages and run from a reserved arena span | 64 KB SRAM code arena, backed by Flash page images | The app's whole span must fit in the **16 arena pages (64 KB)** |
| **Paged app with overlays** | Base paged app plus a fixed trailing overlay window | Base pages + **one** overlay image in the window | Base + window must fit in 16 pages; **total logical code across overlay files can exceed 64 KB** |

Large writable data is separate from all three: put it in VRAM (`mmap`,
`sys_vmalloc`, `.vram_bss`) and copy it in blocks with `sys_vread` /
`sys_vwrite`. Overlays cover read-only code and read-only data only.

### Normal big app

This is the default and usually the simplest way to run large code:

- the first `exec` stream-links the app into the Flash app store (`FK_APP`);
- code and constants stay in Flash and run directly from there (XIP);
- mutable globals go in the 24 KB SRAM cache-data area;
- heap and stack come from the shared SRAM pool;
- later runs reuse the Flash copy.

This is what the `huge` fixture proves: a program with more than 256 KB of
code and a 500–700 KB file runs on both profiles as long as it fits the app
store and its data fits the memory rules.

### Paged app

A paged app opts in with `UNIX_CODE_PAGED`. It must use the page-separated
layout and be a single module (no `.lib` imports yet). Its code is stored
as 4 KB pages in a Flash `FK_APP` entry with a CRC-32 checksum per page.
An arena span is reserved for the app; fixed read-only pages stay resident
and pinned, while executable pages start as trap stubs and copy in from
Flash when first used. Old clean pages can be evicted and reloaded later.

Paging shares the arena and checks every page, but it does **not** create
extra span pages: the app's reserved span still has to fit in the 16-page
arena. To go beyond 64 KB of logical code, use overlays.

### Paged app with overlays

The base app reserves trailing pages with `.overlay_pages = N`. Those
pages form one fixed-address overlay window. Each overlay file is built
with `UNIX_CODE_OVERLAY` as self-contained read-only code/rodata linked for
that same window address. Calling `sys_overlay_load(name)` finds or builds
the overlay's own Flash entry (with per-page checksums), replaces the
window contents, and returns the new entry point. Old overlay pointers
become invalid and must not be used again.

Only the base app plus the **currently loaded** overlay need to fit in the
arena. Overlay files that are not loaded stay cached in Flash. Switching
back to a previously loaded overlay reuses its cached Flash entry, so it is
faster.

## When overlays are useful for big apps

Overlays help when an app has more code than should live in the code arena
at one time, but only one large part is needed at a time. Good cases:

- **Logical code larger than the 64 KB arena.** With 5 base pages and an
  8-page window, A + B overlays give 21 logical pages while reserving only
  13 of the 16 arena pages.
- **Large mutually exclusive modes.** Menus vs playback, import vs export,
  different file formats/codecs, protocol handlers, setup/diagnostic or
  recovery screens: keep the common framework in the base app and put each
  large mode in its own overlay.
- **Hot core plus cold features.** Keep always-used code resident in the
  base pages and swap in rarely used feature code only when requested. This
  keeps the live span small and leaves more of the arena for other paged
  apps.
- **Plugin-like feature modules.** Each overlay is a separate ELF with its
  own cached Flash entry and checksums. Add or replace one feature without
  changing the base app; call `sys_overlay_load()` by name when needed.
- **Related programs sharing one base skeleton.** A common UI/runtime base
  can load different task images into the same overlay window.
- **Keeping memory use predictable.** The app explicitly chooses when to
  switch, so the reserved arena footprint is fixed and known in advance.

## When overlays are not the right choice

- **Ordinary large programs:** use the normal Flash-XIP path. It is simpler,
  already supports the full app store, needs no explicit switching, and has
  no old-pointer invalidation rule. The `huge` fixture follows this path.
- **Code that is all hot at once:** swapping overlays back and forth would
  only add switching overhead.
- **Writable overlay data:** overlays must be read-only/self-contained: no
  `.data`, no `.bss`, no `.lib` imports, all linked for the same window
  address. Mutable state belongs in the base app, cache-data globals, or
  VRAM.
- **Base + window too large:** `base pages + overlay_pages <= 16` on the
  no-PSRAM boards. Overlays reuse one window; they do not enlarge it.
- **Transparent automatic module paging:** overlays are explicit. The app
  must call `sys_overlay_load()` before calling the new image and must
  discard all pointers into the previous overlay.

## How this compares with the PSRAM board

The mechanism is the same on both projects, but the numbers differ:

- **No-PSRAM (this port):** the code arena is 64 KB of SRAM (16 pages);
  enabling it reduces the shared SRAM pool, and cached/paged globals use the
  24 KB SRAM cache-data area. Overlays are the main way to run a logical
  paged app bigger than 64 KB.
- **PSRAM board:** the code arena is in PSRAM (currently 512 KB = 128
  pages, configurable with `code_arena_kb`; 0 disables it), with a 4 KB SRAM
  staging buffer and globals in PSRAM `Cache Data`. The same overlay fixture
  is smaller than the full 128-page arena, but proves the same switching,
  caching, checksum and guest Flash-write paths; overlays still help keep
  a modular app's live span bounded or exceed the arena with many images.

## What the OS does when a big app loads and runs

Here is the whole journey from typing `exec bigapp.elf` to cleanup.

### 1. `exec` picks a free process slot and reads the file

The shell:

1. Looks for a free process slot (`pico2`: up to 3, `weact-rp2350`: up to 5).
2. Reads the `.elf` file directly from the SD card.
3. Reads the app's declarations (`UNIX_APP_NEEDS`) for stack, heap, thread
   stack and special flags.
4. Checks the file's CPU type:
   - same CPU as the root → runs as a normal local app;
   - other CPU → runs as a guest on the second core.

### 2. It looks in the flash app store first

The OS keeps a copy of already-linked apps in a reserved part of flash:

- `pico2`: 1 MB,
- `weact-rp2350`: 12 MB.

It checks whether this exact file is already there:

- same name,
- same size,
- same contents checksum,
- same CPU type,
- same OS build.

If found, it reuses that copy. If not, it links the app and writes a new copy
into flash.

The flash copy is written through a small directory with checksums, so a
power loss during writing does not corrupt the store. Only one copy of an app
runs from flash at a time; a second copy falls back to another loading path.

### 3. For a normal big app: code goes to flash, data goes to fast memory

On the normal path:

- The **instructions and constants** are linked directly for their flash
  address and written into the flash app store. They are not copied into
  RAM. The CPU runs them straight from flash.
- The **writable data** (initial values of variables) is copied into a
  24 KB shared block in fast SRAM. This is called the cache-data area.
- The **heap and main stack** are taken from the shared SRAM pool as
  separate blocks. Their sizes come from the app's declaration or the profile
  defaults (`pico2`: 4 KB heap + 8 KB stack; `weact-rp2350`: 6 KB heap +
  12 KB stack).
- A second thread, if the app creates one, gets another small stack block
  from the pool when needed.

So a big program can have a lot of code because the code stays in flash. Its
live data must fit in the 24 KB shared data area, and its heap and stack must
fit in the SRAM pool.

If the app cannot use the shared data area, the OS has a fallback: it loads
the whole app into one large block of the SRAM pool. That is much more limited
because RAM is small.

### 4. For a paged app: code is split into 4 KB pieces

If the app is built in the special paged layout (`UNIX_CODE_PAGED`), the OS
does something different.

The code arena is 64 KB of fast SRAM, divided into 16 boxes of 4 KB. The OS:

1. Links the app's code for a position inside this arena.
2. Stores the resulting code pages in a flash app-store entry, together with
   a checksum for each 4 KB piece.
3. Reserves a span of arena pages for this app. At most 16 pages fit because
   the whole arena is 64 KB.
4. Copies fixed read-only data pages into the arena and keeps them
   permanently.
5. Fills the executable code pages with stop markers instead of real code.
6. If it declared an overlay window, reserves those trailing pages too,
   initially as empty stop-marker pages.
7. Puts the app's variables in the 24 KB shared data area, and its heap and
   stack in the SRAM pool.

The app's base span (including any reserved overlay window) must stay within
the 16 available pages. A single overlay image must fit inside the window.
Many overlay images can share that window one after another, and the system
caches each overlay's linked pages in flash so switching back is fast.
Normal flash-running apps do not have that 64 KB code limit; they can use
the whole app store.

### 5. Starting the app

The OS then starts the app:

- local app → creates one thread with the app's stack and calls its entry
  point;
- guest app → puts the app's details in the mailbox and wakes the guest
  supervisor on the second core.

From the app's point of view, it is just a normal program starting.

### 6. While a normal big app runs

The CPU fetches instructions directly from flash. That is slower than fast
SRAM when the small flash cache misses, but it means huge instruction lists
do not have to fit in RAM.

When the app uses memory, the OS still manages it:

- ordinary variables, heap and stack are in SRAM;
- large virtual-memory areas (`mmap`, very large allocations) are backed by
  the software memory manager;
- when that manager runs out of SRAM frames, dirty pages are written to the
  SD-card swap area, and read back when needed;
- code never runs from that virtual-memory area; only data can live there.

### 7. While a paged app runs

The first time the CPU reaches a code page that still has a stop marker:

1. The CPU traps.
2. The OS sees which app and page is missing.
3. If another core is already loading that page, it briefly waits and tries
   again.
4. Otherwise it copies the 4 KB piece from flash through a small staging
   buffer into the arena page.
5. It updates the instruction-fetch state.
6. It marks the page as loaded and retries the same instruction.

When the page is loaded, it runs at normal speed until another unloaded page
is reached.

If the app has a resident-page limit set with `code limit`, the OS may first
throw out the least-recently-used code page of that app, then load the new
one. Fixed pages are never thrown out. If the app is a guest, the guest asks
the main core to do the load, because the main core owns the flash store and
arena.

For an overlay paged app, the app calls `sys_overlay_load(name)` before it
calls into an overlay. The OS (on the main core, even for a guest app) looks
up or builds the overlay's flash entry, replaces all pages in the reserved
overlay window with the new image's stop markers (and installs its fixed
read-only page), and returns the new entry point. If a guest asks for an
overlay that is not cached yet, the main core has to write flash; while the
guest waits for that RPC it parks the same way the supervisor does during a
normal flash write, so the write can safely turn XIP off and then resume the
guest.

### 8. When the app ends or is killed

The OS cleans up:

- closes its terminal;
- destroys its address space and frees its SRAM frames and swap slots;
- frees its heap, stack and second-thread stack blocks;
- frees its code-arena pages, so they return to the free pool;
- frees its saved code/backing information;
- removes its process-table entry.

The cached copy in flash is normally kept for the next run. It is only
removed when the store needs room, when you clear/remove it, or when the OS
build changes and the entry is stale.

### The short version

- **Normal big app:** stream-link it once into flash, keep code in flash,
  put variables in the 24 KB data area and heap/stack in SRAM; then run
  directly from flash.
- **Paged app:** keep code in flash as 4 KB pieces, put a 16-page (64 KB)
  workbench in fast SRAM, load pieces when first used, throw out old pieces
  when needed, and keep checksums so bad flash data is caught.
- **Paged app with overlays:** reserve a fixed overlay window inside those
  16 pages and call `sys_overlay_load` to swap in a new overlay image from
  flash; many overlay files can therefore pass through one window, so total
  logical code can exceed the 64 KB arena.
- **OS job during the whole time:** find/cache the app, link it, allocate
  memory, start it on the right core, handle missing code pieces or data
  pages, swap overlay windows on request, and clean everything up on exit
  or kill.

## How the overlay feature is tested

The overlay support has dedicated tests at four levels, and the same
fixtures and checks are used on the no-PSRAM and PSRAM projects.

### Core unit test (`tests/code-vmem`)

`test_overlay_remap()` tests the remapper directly:

- allocate an 8-page span with an overlay window;
- pin/load main pages and remap window pages 4..7 to a new backing;
- verify main fixed/RX pages stay resident across the remap;
- verify window pages begin as trap stubs, fault in from the new backing
  and contain the new bytes;
- set an eviction limit, swap in a second overlay, verify previously
  resident overlay pages become trap stubs again and the new overlay faults
  in from its backing;
- reject invalid remaps (too many used pages, window past span end,
  unknown ISA, unknown owner);
- free the span and verify every page returns to the free pool.

### A/B/A overlay fixture

`overlay_main.c` is a paged base app with **5 base pages + an 8-page
overlay window (13 pages)**. Two 8-page read-only overlay images,
`overlay_a.c` and `overlay_b.c`, are linked for the same window address.
Each overlay has six page-aligned helper functions plus `overlay_entry` and
one aligned `.rodata` tag (`OVLA` / `OVLB`). The base app checks its own
functions, then:

1. loads overlay A and checks its distinct result;
2. replaces the window with overlay B at the same fixed address and checks
   its distinct result;
3. reloads overlay A (cached Flash entry) and checks its result again;
4. checks the combined base + A + B + A result and prints `PAGED OVERLAY OK`.

The base app returns different error codes for each failure step. The
fixture is **21 logical pages** (5 + 8 + 8), larger than the no-PSRAM
16-page / 64 KB arena while reserving only 13 pages.

### Boot/runtime self-test and shell tests

When the fixtures are seeded, the boot self-test:

- runs the native overlay app A/B/A,
- runs it a second time (cached overlay reuse),
- verifies all arena pages are free, resident count 0 and stubbed count 0
  after exit,
- runs the guest overlay app and guest overlay images through the
  supervisor `RV_RPC_OVERLAY_LOAD` path,
- runs `flash check`, which validates paged and overlay Flash entries and
  their per-page CRC-32 manifests.

`test-shell.py` also runs `paged-overlay-arm.elf` and
`paged-overlay-riscv.elf` and requires `PAGED OVERLAY OK` from each. With
all ten paged/overlay fixture ELFs seeded, `test-shell.py` reports
**54/54** (52/52 with only the four base paged fixtures).

### What is not yet tested automatically

There is not yet an automated fault-injection/negative test for every
error path. In particular, no test deliberately corrupts an overlay Flash
page CRC, requests an overlay with the wrong ISA / missing
`UNIX_CODE_OVERLAY` / writable data / too-small window, attempts `exec`
directly on an overlay ELF, or tests using a pointer into the previous
overlay after a switch (that is invalid by design; the unit test instead
checks old pages return to trap stubs). Those runtime checks exist but are
covered by code review and diagnostics rather than dedicated failing-board
tests.

## How to run the tests on this no-PSRAM project

Run from `/home/dan/Downloads/PICO2/mmu-pico2` with the board connected and
no other program holding the serial port:

```sh
cd /home/dan/Downloads/PICO2/mmu-pico2

# Host tests (no board needed)
make -C tests/code-vmem test               # 191 checks, 0 failed
make -C tests/rp2350-unix-mixt/host test   # 42 passed, 0 failed

# Build all ten paged + overlay fixture ELFs
make -C tests/rp2350-unix-mixt/paged all
PAGED="$PWD/tests/rp2350-unix-mixt/paged"

# Build, flash and run the board suites with all ten fixtures
./shell.sh --board pico2 --root arm --test --dev /dev/ttyACM0 \
  --app "$PAGED/paged-arm.elf" \
  --app "$PAGED/paged-riscv.elf" \
  --app "$PAGED/paged-main-arm.elf" \
  --app "$PAGED/paged-main-riscv.elf" \
  --app "$PAGED/paged-overlay-arm.elf" \
  --app "$PAGED/paged-overlay-riscv.elf" \
  --app "$PAGED/paged-ovl-a-arm.elf" \
  --app "$PAGED/paged-ovl-b-arm.elf" \
  --app "$PAGED/paged-ovl-a-riscv.elf" \
  --app "$PAGED/paged-ovl-b-riscv.elf"
```

Repeat with `--board pico2 --root riscv` or
`--board weact-rp2350 --root arm|riscv` for the other root/profile. If the
board is already running an image with the ten fixtures and is sitting at
the shell prompt, run only the tests with
`./shell.sh --test --dev /dev/ttyACM0`.

Expected:
- `codetest: page-in=OK value=42 loads=1 faults=1 free=OK`;
- both overlay fixtures print `PAGED OVERLAY OK`;
- `mux.py --test` **19/19** and `test-shell.py` **54/54** (the boot
  self-test also includes paged/overlay checks when the fixtures are
  seeded);
- final line `==> --test: both tests PASS`.

Manual overlays from the board shell: load the overlay files on the card,
then run `exec paged-overlay-arm.elf` (or `paged-overlay-riscv.elf` on the
RISC-V root), `wait`, `free`, and `flash check`.

## Quick checks

```text
codetest                         # loads one test piece and checks the path
code stats                       # shows how many boxes are free/loaded
code limit 4                     # limit loaded pieces to 4 (evict old ones)
exec paged-main-arm.elf          # run a normal multi-piece test program
wait
exec paged-overlay-arm.elf       # base app + overlay A, B, then A again
wait
flash check                      # verify the stored piece checksums
```

The overlay fixture needs its two overlay files on the card as well:
`paged-ovl-a-arm.elf` and `paged-ovl-b-arm.elf` (use `paged-overlay-riscv.elf`
with the `-riscv` overlay names on a RISC-V guest/root). It prints
`PAGED OVERLAY OK`. Only 13 of the 16 arena pages are reserved, while the
base + A + B code is 21 logical pages.

Host checks (no board): `make -C tests/code-vmem test` (191 checks) and
`make -C tests/rp2350-unix-mixt/host test` (42 checks). Board test commands
are in `README.md` §7.5.1 and `BUILD_AND_TEST_COMMANDS.md` §2.1.
