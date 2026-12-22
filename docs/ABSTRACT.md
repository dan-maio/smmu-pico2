---
title: "RP2350 Software MMU, Soft-TLB & Dual-Root Heterogeneous Unix-Lite OS"
subtitle: "Plain-English Technical Abstract: Virtual Memory, POSIX Shell, Multiplexed Terminals, OpenOCD Workflow, and Userland App Development"
date: "22 December 2026"
---

> **Board profiles note:** This tree builds two no-PSRAM profiles from the same source and the selected JSON: **`pico2`** (default; standard Raspberry Pi Pico 2, RP2350A, 520 KB SRAM, 4 MB QSPI Flash, UART0 GPIO0/1, LED GPIO25, `os_config.json`) and **`weact-rp2350`** (WeAct RP2350B, 520 KB SRAM, 16 MB QSPI Flash, UART0 GPIO0/1, LED GPIO25, `os_config-weact-rp2350.json`). Both use microSD on **SPI0 GPIO16-19 (12 MHz)**; PSRAM-dependent features (PSRAM app area, PSRAM fast swap tier, PSRAM heap, PSRAM library windows) are **disabled** by `PICO2_NO_PSRAM=1`. Both profiles enable the **streamed flash app cache** (`flash_app_cache=1`, SCL patch 0007; code/exports in flash XIP, globals in the 24 KB SRAM cache-globals region) and the **FK_LIBFILE `.lib` cache**; `weact-rp2350` also enables **flash data files** (`flash put`, `sys_flash_map`/`mmap`) in its 12 MB app store at `0x10400000`, while `pico2` keeps data files disabled and uses its 1 MB app store at `0x10300000` for app/unit/libfile entries. Both have a **32 MB VRAM window** with **48 SRAM 2 KB page tables (96 KB)**, SHM at `0x61F00000` (1 MB) and the 4 MB fixed shared-library data window at `0x61B00000`–`0x61EFFFFF`. Both share one SRAM arena between TLB frames and the process pool with a 64 KB TLB floor (`frames_min_kb=64`), and both enable a **64 KB SRAM code-VMEM arena** (`code_arena_kb=64`, carved from `s_sram`; `UNIX_CODE_PAGED` apps page in from Flash app-store extents). Unless stated otherwise, numbers below are the `pico2` profile: `max_procs = 3`, defaults 8 KB main stack / 4 KB heap / 2 KB thread stack, SRAM configured pools 160 KB ARM / 128 KB RISC-V (effective 96/64 KB with the 64 KB code arena), usable TLB/pool arena 160 KB ARM / 128 KB RISC-V (40 / 32 × 4 KB frames when the pool is empty) plus the 64 KB SRAM code arena carved from the same 224/192 KB s_sram storage, 58 seeded files. The `weact-rp2350` profile has `max_procs = 5`, defaults 12/6/3 KB, `uos_threads_per_proc = 2`, SRAM configured pools 160 KB ARM / 120 KB RISC-V (effective 96/56 KB with the 64 KB code arena), usable TLB/pool arena 160 KB ARM / 120 KB RISC-V (40 / 30 × 4 KB frames when the pool is empty) plus the 64 KB SRAM code arena carved from the same 224/184 KB s_sram storage, 16 MB Flash, and a 12 MB app store at `0x10400000`; 58 seeded files. Default 58-seed image ends: `pico2` ARM `0x100f17a8`, RISC-V `0x10103f18`; `weact-rp2350` ARM `0x100f250c`, RISC-V `0x10104bd8`; the workspace all-ten-fixture (68-seeded-file) build ends at `0x10138ed4` (pico2 ARM) / `0x1014b738` (pico2 RISC-V); `rv_sup_xip` is in a 64 KB slot at `0x102F0000`. See [`README-PICO2.md`](../README-PICO2.md) for the full profile summary. Build with `cmake --preset weact-arm` / `weact-riscv` or `./shell.sh --board weact-rp2350 --root arm|riscv`.


*This copy belongs to `micro-os-tlb-smmu-elf-opt`: paths are relative to that folder, and the OS is built with CMake on µOS++ IIIe SMP, fetched by `scripts/clone-deps.sh` (Section 5.3).*


> **Code-VMEM (no-PSRAM adaptation):** this branch adds the portable code-VMEM demand-paging core (`tlb_smmu/code_vmem.c`, host test `tests/code-vmem`, 191 checks), an opt-in **SRAM executable arena** (`code_arena_kb = 64`, carved from the top of `s_sram`; 16 × 4 KB pages), Flash app-store page backing with per-page CRC-32 manifests (`dyn-share-objhdr-v5`), `UNIX_CODE_PAGED` paged fixtures (`tests/rp2350-unix-mixt/paged/`), ARM UsageFault / RISC-V illegal-instruction hooks, guest `RV_RPC_CODE_FAULT`, Level-2A explicit overlays (`UNIX_CODE_OVERLAY`, `.overlay_pages`, `sys_overlay_load`, `code_vmem_remap_pages`) and `RV_RPC_OVERLAY_LOAD`, LRU eviction/refill and the `codetest` / `code` shell commands. No PSRAM is used; see `README-PICO2.md` and `BUILD_AND_TEST_COMMANDS.md`.

# 1. Executive Summary

This project turns a **Raspberry Pi RP2350A microcontroller** (standard
Raspberry Pi Pico 2: 520 KB SRAM, 4 MB QSPI Flash, no PSRAM, microSD slot,
**no hardware MMU**) running at **250 MHz** into a Linux-style virtual-memory
operating system (**RP2350-UnixMixt**) that boots from a **single C++ codebase**
as either **2× Arm Cortex-M33 SMP** or **2× Hazard3 RISC-V SMP**, while
transparently running apps compiled for the **other** architecture by
hot-switching Core 1 on the fly without rebooting.

Every process — whether Arm or RISC-V — sees a **27 MB private virtual
address space** (`0x60000000`–`0x61EFFFFF`), **1 MB of global POSIX shared
memory** (`0x61F00000`–`0x61FFFFFF`), a **FAT32 filesystem**, and its own
**interactive terminal window** over a single 115200-baud UART wire.

Every app is an **`.ELF` file**, the compiler's relocatable object, written
as a normal C or C++ program (`main (argc, argv)`, `printf`) with the small
C library libunix. The OS places and links it at `exec` (SCL's
`scl::reloc`). C++ apps of both ISAs get global objects, `new` / `delete`,
exceptions and RTTI on both roots. Apps share libraries (`.lib` files)
that `exec` finds from their symbols and links at run time. On the no-PSRAM
Pico 2 / WeAct profiles the streamed flash cache links the app and its needed
libraries into a flash extent (cached app globals live in the 24 KB SRAM
cache-globals region), or into the process's SRAM pool block on fallback;
`.unix_share` libraries map fixed VAs in the 4 MB shared-library window.
Among the libraries is all of newlib (`libc-arm.lib`, `libc-riscv.lib`)
(Section 6).

On the no-PSRAM profiles the streamed Flash app cache is the normal code
path, and the same branch adds an opt-in **code-treatment layer**: whole-app
`UNIX_CODE_IN_SRAM` loading, **Code-VMEM demand paging** (`UNIX_CODE_PAGED`)
from a 64 KB executable SRAM arena carved from `s_sram` with Flash-backed
per-page CRC-32 manifests, and **Level-2A read-only overlays**
(`UNIX_CODE_OVERLAY`, `.overlay_pages`, `sys_overlay_load()`) that let
logical paged code exceed the 16-page arena. Section 2.8 explains the
mechanism, state machine and limits; Section 6.7 covers building and running
the fixtures, and `docs/code_vmem_plain_english.md` is the plain-English
guide.

| Capability | Design | Hardware-Verified Result (250 MHz) |
|---|---|---|
| Virtual address window | 32 MB (`0x60000000`–`0x61FFFFFF`), 4 KB pages | 27 MB private / ASID + 1 MB global SHM |
| Page tables & Soft-TLB | 2-level demand `L1 → L2` with L2 table pool in 96 KB SRAM (48 × 2 KB) + per-core 32-entry 2-way ASID TLB | `~2.12 µs` TLB hit; 32 MB virtual window; 96 KB SRAM page-table pool |
| 2-tier memory backing (no PSRAM) | Shared SRAM arena (TLB floor 64 KB / 16 frames; 40/32 Pico 2 ARM/RV, 40/30 WeAct ARM/RV × 4 KB frames when idle) + **1 GB microSD cold swap** (SPI0 @ 12 MHz) | SD SPI0 ~3.44 MB/s read; no PSRAM fast tier; if Partition 2 is absent only the arena's resident frames are available |
| Dual-root SMP + cross-ISA | Unpinned µOS++ IIIe SMP; live `ARCHSEL` Core 1 switch | Lean Pico 2 boot skips the full PSRAM self-test and enters the shell; both roots boot, cross-ISA `hello` and shared-library tests are seeded |
| Code treatment (no-PSRAM Code-VMEM) | Normal Flash XIP streamed cache; `UNIX_CODE_IN_SRAM` whole-app pool block; `UNIX_CODE_PAGED` 64 KB SRAM arena (16 × 4 KB pages) backed by persistent Flash extents/per-page CRC-32 + LRU eviction; `UNIX_CODE_OVERLAY`/`sys_overlay_load()` fixed window | host core test **191 checks / 0 failed**; both roots pass paged + overlay A/B/A, `code limit 4` LRU refill, kill/arena-full cleanup and `flash check` CRC; all-ten-fixture board suites **19/19** mux / **54/54** shell on both roots |
| Real 1000×1000 float solvers | `mat-arm.elf` (6.4 MB, hw FPU) & `mat-riscv.elf` (4.0 MB, soft-float) | seeded by default; they need the raw SD swap partition on Pico 2 (no PSRAM fast tier) and run slowly, especially the soft-float solver |

# 2. Virtual Memory: Software MMU (`libtlb_smmu`) & Soft-TLB Techniques

## 2.1 Hardware Trap Tripwire (No Hardware MMU Required)

The RP2350 has no hardware MMU, so `libtlb_smmu` turns hardware memory
protection into an invisible trap window covering `0x60000000`–`0x61FFFFFF`:

- **On Arm Cortex-M33:** two overlapping ARMv8-M MPU regions cover the 32 MB
  window; every load, store, FPU load/store (`vldr`/`vstr`), or exclusive atomic
  (`ldrex`/`strex`) raises a synchronous **`MemManage`** fault before hitting
  the bus.
- **On Hazard3 RISC-V:** two locked M-mode NAPOT PMP entries mark the same
  32 MB window No-Access, raising synchronous Load/Store access faults
  (`mcause = 5` / `7`).

Inside the fault handler, `libtlb_smmu` decodes the faulting Thumb-2 or
RV32I/RV32C instruction, translates the virtual address to a resident 4 KB SRAM
frame (paging in from microSD if needed), emulates the exact memory
access, advances `PC`, and returns seamlessly to user C/C++ code.

## 2.2 2-Level Demand Page Tables (`L1 → L2`)

A flat page table for 32 MB (`65,536 × 8 B`) would consume 512 KB of SRAM —
almost the entire chip. Like Linux and Arm Cortex-A, `libtlb_smmu` splits the
table into two levels:

- **L1 Directory (`1 KB` per address space):** 256 pointers, each representing
  a 1 MB chunk (the Pico 2 window uses 32 of them).
- **L2 Page Tables (`2 KB` each, 256 PTEs):** allocated **lazily on first
  touch** from a shared pool of **48 tables (`96 KB`) in SRAM**
  (`g_l2_sram`, `l2_tables = 48`: 32 for the 32 MB window plus per-space
  L1/VMA tables). The upstream PSRAM L2 pool is disabled on both no-PSRAM
  profiles (`PICO2_NO_PSRAM=1`). Result: the 32 MB window needs only the
  96 KB SRAM table pool, and sparse mappings inside it are cheap.

## 2.3 Per-Core 32-Entry ASID Software TLB & Zero-IPI Shootdown

Walking `L1 → L2` in SRAM on every trapped access still costs traps and decoder work. Each CPU core therefore keeps a **32-entry, 2-way set-associative Software TLB** (`16 sets ×
2 ways`) in zero-wait-state SRAM, tagged with **`(ASID, VPN)`**:

- **No TLB flush on context switch:** because each process carries a unique
  16-bit ASID, µOS++ IIIe SMP thread switches leave both cores' TLBs intact.
- **Zero-IPI cross-core shootdown:** all page-table mutations (`tlb_munmap`,
  `tlb_mprotect`, Clock-LRU eviction) hold RP2350 hardware **SIO spinlock 31**.
  Because both cores' Software TLBs live in shared SRAM, the mutating core
  clears stale entries in **both** Core 0 and Core 1 TLBs directly — no
  inter-processor interrupts required.

## 2.4 Two-Tier Physical Memory Hierarchy (Pico 2: no PSRAM)

| Tier | Physical Medium | Capacity | Role & Throughput |
|---|---|---:|---|
| **Tier 1 (Hot)** | Internal SRAM arena | floor `64 KB` (`16 × 4 KB` frames); up to `40` Pico 2 ARM / `32` Pico 2 RV / `40` WeAct ARM / `30` WeAct RV frames when the process pool is empty (the 64 KB code arena is separate) | Resident active pages, Clock-LRU eviction |
| **Tier 2 (Cold Swap)** | microSD MBR Partition 2 (`0x82`) | **`1 GB`** (`262,080` slots) | Dirty evictions go here when the resident SRAM frames are full; **SPI0 @ 12 MHz** on the external Pico 2 / WeAct adapter (GPIO16 MISO, GPIO17 CS, GPIO18 SCK, GPIO19 MOSI) |

On the standard Pico 2 there is **no PSRAM** and therefore no PSRAM fast
swap tier. `swap_alloc_l()` allocates only SD slots; when the raw swap
Partition 2 is absent the OS boots with no swap backend and is limited to
the arena's resident frames. The 48 page tables (48 × 2 KB = 96 KB) also
live in SRAM, not in PSRAM. The former PSRAM tier (5.5 MB ARM / 6.5 MB
RISC-V) was a feature of the upstream PSRAM board and is compiled out by
`PICO2_NO_PSRAM=1`. Executable code treatment is a separate managed arena,
not a data-swap tier: the optional 64 KB SRAM code arena is carved from the
top of `s_sram`, reducing the shared TLB/pool arena by exactly
`code_arena_kb`; its mechanism, Flash-backed paging/CRC and overlays are
described in Section 2.8.

## 2.5 Kernel C++ Virtual Memory & POSIX Virtual-Memory API

- **Linker-placed globals (`TLB_VRAM_BSS` / `TLB_VRAM_DATA`):** linker scripts
  define a `VRAM` region (`0x60000000`, `32M`, `NOLOAD` for `.vram_bss`),
  allowing multi-megabyte C/C++ arrays (e.g. `static float A[2000][2000]`)
  without overflowing Flash or SRAM.
- **Transparent `new[]` / `delete[]`:** a hybrid µOS++ `pmr::memory_resource`
  routes small allocations (`< 8 KB`) to SRAM and large allocations (`>= 8 KB`)
  to `tlb_vmalloc_global()` with automatic trailing 4 KB guard pages.
- **POSIX VM & Shared Memory IPC (`tlb_smmu/include/tlb_smmu/posix.h`):** `tlb_mmap`,
  `tlb_munmap`, `tlb_mprotect`, `tlb_msync`, `tlb_madvise`, `tlb_vmalloc`,
  `tlb_vfree`, plus **named shared memory** (`tlb_shm_open`/`close`/`unlink`)
  in the global ASID-0 window `0x61F00000`–`0x61FFFFFF` (1 MB) visible at the
  exact same virtual address to all Arm and RISC-V apps.

## 2.6 Mechanics & Operation Diagram (With a Real Worked Example)

Inside the 32 MB Pico 2 window, a virtual address splits into a **5-bit L1
index** (0..31, indexing the 256-entry L1 directory), an **8-bit L2 index**
(0..255), and a **12-bit byte offset** inside a 4 KB page (13 VPN bits,
0..8191):

![The 32-bit virtual address: L1 index, L2 index, page offset](figures/va-bits.svg){width=100%}

End-to-end operation from hardware trap through Soft-TLB, 2-level walk,
Clock-LRU eviction, zero-IPI shootdown, and SRAM/SD swapping:

![One VRAM access: trap, Soft-TLB, page walk, eviction, swap](figures/trap-flow.svg){width=85%}

**Worked path on Pico 2 (`mat-arm.elf`, `ASID = 3`, Core 0, `va = 0x60205028`):**

1. **Bit split:** `rel = 0x00205028` → `VPN = 0x0205` (page 517), `L1 = 2`,
   `L2 = 5`, `offset = 0x028` (byte 40), `tag = 0x00030205`,
   `set = (0x0205 ^ 0x0020 ^ 0x0003) & 0xF = 6`.
2. **Fast path (TLB hit, `~2.12 µs`):** the per-core Soft-TLB matches
   `0x00030205` → SRAM frame (`0x200xxxxx`). The handler reads 4 bytes from
   the frame, advances `PC`, and returns with no SD traffic.
3. **Cold swap path (TLB miss + all resident SRAM frames full):**
   - Page walk reads `space->l1[2]` (SRAM) → L2 table in the 96 KB SRAM L2
     pool → `pte[5]` = `SWAPPED(slot)`.
   - Clock-LRU picks a dirty victim among the resident frames, shoots down its
     tag in both cores' TLBs, and writes the 4 KB page to the SD swap slot
     (`LBA = swap_lba + slot * 8`) with one `CMD25` multi-block write.
   - The required page is read back with `CMD18` into an SRAM frame, its
     PTE becomes resident, the Soft-TLB gets `0x00030205`, and the load
     resumes.
   - `sys_vread (TILE (k, k), C, sizeof (tile_t))` pays this page lookup
     once per 2,500-byte tile instead of 625 individual traps.

## 2.7 How the 1 GB microSD Swap Works

On the no-PSRAM profiles every dirty page evicted from the resident SRAM frames goes to a
dedicated raw partition on the onboard microSD card (for example during
`vtest`'s 1 MiB `new[]`/VRAM test or `vmem-arm.elf`'s 16 MB working set):

![The microSD card: FAT32 partition, raw swap partition, the swap slots](figures/sd-layout.svg){width=100%}

**How it operates step by step:**

1. **Zero-FS-corruption MBR discovery at boot (`backend_sdcard.cpp`):** the
   driver reads Sector 0 (MBR), checks `0x55AA`, and scans the four primary
   entries for Linux swap (`type == 0x82`, `>= 16 MiB`). It locks onto
   that partition's first sector (`swap_lba`, then `base_lba` of the
   backend; capped at `1,024 MiB`), leaving Partition 1 (`FAT32`, mounted
   by `fat32.cpp`) completely untouched by paging traffic.
2. **32 KB unified swap bitmap (`g_swap_bitmap[8192]`):** tracks all
   `262,144` × 4 KB slots (`1 bit/slot`); on a 1,024 MiB SD partition the
   backend uses 262,080 slots and reserves the last 256 KB. On every dirty eviction,
   `swap_alloc_l()` allocates an SD slot via a **circular rover**
   (`G.swap_hand`, up to `262,143`), spreading writes evenly across the
   partition on top of the card's internal FTL. There is no PSRAM fast-slot
   range on Pico 2.
3. **One multi-block transfer per 4 KB page:** each 4 KB page equals exactly
   **8 consecutive 512-byte sectors** (`LBA = base_lba + (soff >> 9)`),
   transferred in a single SD transaction:
   - **Swap-in (read):** `CMD18` (Read Multiple Block) + `CMD12` (Stop) on
     hardware SPI0 at the validated 12 MHz.
   - **Swap-out (write):** `CMD25` (Write Multiple Block) + `0xFD` stop token
     on SPI0 at 12 MHz.
   - **Pins & LED:** external microSD adapter: `GPIO16=MISO`, `GPIO17=CS`,
     `GPIO18=SCK`, `GPIO19=MOSI` on hardware SPI0 (`0x40080000`, reset bit 18).
     PIO 4-bit SDIO is rejected on standard Pico 2 wiring. `GPIO25` (onboard
     LED) flickers during SD transfers. SPI0 is independent of QSPI Flash.
4. **Immediate reclamation, reboot reset & one-time card setup:** when an app
   calls `munmap`/`vfree` or exits, `swap_free_l()` clears its bitmap bits
   (`free` returns to `0 KB` used). On every reboot, `tlb_init()`
   zeroes the entire 32 KB swap bitmap (freeing all 1 GB instantly) and
   `tlb_sd_clean_swap()` scrubs the first and last 64 KB of Partition 2
   without touching Partition 1 (FAT32). To prepare a blank card once on Linux:

```sh
sudo scripts/format-sdcard.sh /dev/sdX 1024
```

## 2.8 Executable Code Treatment: SRAM Code-VMEM, Paged Apps and Overlays

On the no-PSRAM Pico 2 / WeAct profiles the normal executable-code path is
the **streamed Flash app cache**: first `exec` stream-links the relocatable
ELF (and its libraries) into an app-store `FK_APP` extent and code runs XIP,
with globals in the 24 KB SRAM cache-globals region and heap/stack in the
shared SRAM pool. The new code-treatment layer keeps that path intact and
adds three explicit options in the version-2 28-byte `.unix_needs` record
(`UNIX_APP_NEEDS`: magic/version, stack, heap, thread_stack, flags,
overlay_pages; v1 accepted with `overlay_pages = 0`):

| Path | How code is placed | Intended use / limit |
|---|---|---|
| **Normal cached app** (default) | first `exec` stream-links app/libraries into a Flash `FK_APP` extent (`dyn-share-objhdr-v5`); code runs XIP, globals in the 24 KB SRAM cache-globals region, heap + stack in the shared SRAM pool; full `.lib`/newlib support | ordinary apps; bounded by the profile's Flash app store (1 MB `pico2`, 12 MB WeAct) and 24 KB cache globals/pool |
| **`UNIX_CODE_IN_SRAM`** | the whole app (code, globals, heap, main stack) loads into one block of the SRAM process pool and is never cached | SRAM speed for small/self-contained apps; no libraries; limited by one pool block |
| **`UNIX_CODE_PAGED`** | first `exec` stream-links page-separated code into a persistent Flash `FK_APP` extent and reserves a contiguous span in the 64 KB SRAM code arena; fixed `.rodata`/metadata pages stay resident/pinned, RX `.text` pages start as trap stubs and fault in from Flash through 4 KB SRAM staging | native or guest single-module app; whole span (main + window) must fit the 16-page arena; page-separated layout required; no `.lib` imports yet |
| **Paged + Level-2A overlay** | the base app reserves `.overlay_pages` trailing pages; read-only `UNIX_CODE_OVERLAY` images are loaded with `sys_overlay_load()` into their own Flash `FK_APP` entries and remapped into that fixed window | base + one overlay must fit the 16-page span, while total logical code across any number of overlay files can exceed 64 KB; overlays have no writable data/imports |

**Where the SRAM arena lives.** `s_sram` holds `(FRAMES_KB +
SRAM_POOL_KB) * 1024` bytes: 224 KB on `pico2` ARM, 192 KB on `pico2`
RISC-V, 224/184 KB on WeAct ARM/RISC-V. When `code_arena_kb = 64` (the
checked-in setting; `0` disables), the top 64 KB of that storage is the
executable code arena (`code_arena_base_runtime() = s_sram + kArenaBytes`)
and the remaining usable TLB/pool arena is 160 KB ARM / 128 KB RISC-V on
`pico2` and 160/120 KB on WeAct. With the 64 KB TLB floor (`16` frames),
the effective process pool is 96/64 KB on `pico2` and 96/56 KB on WeAct
(configured pools 160/128 and 160/120 KB). The 16-byte `code_page_t`
descriptor array (`s_code_pages[16]`) and the 4 KB SRAM staging buffer
(`s_code_stage`) are small static `.bss` objects; the arena itself is the
carved `s_sram` region. CMake validates `code_arena_kb` as a multiple of
4 KB in 0..512 that still leaves room for one default app in the configured
pool. There is no PSRAM code/swap tier; code backing is only the Flash
app-store extent.

**Portable core and page states.** `tlb_smmu/code_vmem.c` (public API in
`tlb_smmu/include/tlb_smmu/code_vmem.h`, host test `tests/code-vmem`, 191
checks / 0 failed) owns no memory and no RP2350 register access. It manages
a fixed arena base/page count, contiguous per-owner spans
(`code_vmem_alloc_span`, `_isa`, `_at_isa` for cached fixed `code_base`
reuse), and a descriptor per page carrying backing reference, owner/span
index, state, pin flag, wrap-aware LRU generation and per-span ISA. Pages
move `FREE → STUBBED → LOADING → RESIDENT`, with `FAULTED` on failed
read/install/verify. Every span is filled with the selected ISA's repeat-trap
halfword (ARM Thumb UDF `0xDE00` or RISC-V illegal `0x0000`). On a fetch
fault at `pc`, `code_vmem_fault()` returns `NOT_ARENA`/`NOT_OWNED`/`REAL`/
`LOADED`/`FAULTED`/`BUSY`/`INVAL`: the handler retries `BUSY`, rejects
`NOT_OWNED`/`FAULTED` as app faults, treats `REAL` as a genuine resident
instruction fault, and returns to retry the same `PC` after `LOADED`.
A single arena can mix ARM and RISC-V spans using per-span trap stubs.

**Paged app lifecycle and integrity.** A paged app is built page-separated:
every retained function starts on a 4 KB boundary (`-O2
-ffunction-sections -falign-functions=4096`; `app_elf_paged.ld` uses
`SUBALIGN(4096)` and a kept `.rodata.paged_align`), `.rodata` starts on a
fresh page, no function crosses a page, and the app is single-module with no
`.lib` imports. `paged_elf_layout()` computes a per-page fixed/RX map:
`.rodata`/`.unix_needs`/exidx pages stay resident and pinned, executable-only
pages are demand-paged RX stubs, and a page mixing executable and fixed
bytes stays resident. The first `exec` with `code_arena_kb > 0` checks the
Flash app cache, measures the layout, allocates an arena span and a 24 KB
cache-globals block, and stream-links the app (SCL patch 0007) into a new
persistent `FK_APP` extent containing linked page images at `code_off`, the
initial globals image at `data_off`, and a persistent per-page CRC-32
manifest at `page_crc_off` (`page_crc_count = span_pages`). The header
records `paged = 1`, `code_base`, `rx_pages`, `span_pages`, `overlay_pages`,
CRC offsets/count and needs; globals use a persistent block in the 24 KB
SRAM cache-globals region (not PSRAM). Later runs reuse the entry and fixed
`code_base` span via `code_vmem_alloc_span_at_isa()` (or allocate a new
span/extent if that span is busy); stale build/root/layout entries are
dropped at boot. With `code_arena_kb = 0` paged apps fall back to the normal
loader/cache path; when the paged path is selected without usable Flash
cache it reports that it needs the Flash app cache.

Each page-in (`code_vm_read_page`) reads the page from the Flash XIP view,
checks it against the per-page CRC-32 manifest, copies it into the 4 KB
SRAM `s_code_stage`, then `code_vm_install_page` copies it into the
executable SRAM arena and synchronizes instruction fetch (`cpu_mb`,
`cpu_sync_i`; no PSRAM/XIP cache maintenance is needed for SRAM writes);
`code_vm_verify_page` compares the installed bytes. A global code lock
serializes staging, installs, span allocation/free and eviction across both
cores; ARM reaches the manager through the UsageFault hook
(`tlb_usagefault_hook`, `USGFAULTENA` enabled by MPU install) and RISC-V
through the illegal-instruction hook in `tlb_emulate_rv.c`. Resident RX
pages can be reclaimed to stubs by `code limit N`/`code evict`, with
`code_vm_can_evict()` protecting pinned pages and active multi-threaded/
non-blocked-guest owners; refill happens on the next fetch. `code evict` is
never done by the shell itself: the app does it at its next safe point (its
own `sleep`/`yield`/`should_stop` call, or Core 0 serving its next guest
RPC), so no core runs a page while it turns into stubs (`busy` after 500 ms
without one). On exit/kill,
`elf_release()` frees the live arena span, backing token and descriptors
while the Flash entry and its SRAM cache-globals block stay cached for reuse.

**Guest paging and Level-2A overlays.** A guest paged app traps on Core 1
and sends `RV_RPC_CODE_FAULT` (mailbox opcode 30) to Core 0's guest proxy,
which performs the page-in in the shared arena and returns success so the
supervisor retries the same instruction. Overlays are explicit: the base
paged app sets `.flags = UNIX_CODE_PAGED` and `.overlay_pages = N`, reserving
trailing pages of its span as a fixed window. Overlay images set
`UNIX_CODE_OVERLAY`, contain only self-contained read-only page-separated
code/rodata (no `.data`/`.bss`, no `.lib` imports) and link for the same
window address (`overlay_entry`, fallback `app_entry`). The app calls
`sys_overlay_load(name)` (libunix wrapper for `sys->overlay_load`; guest RPC
`RV_RPC_OVERLAY_LOAD = 31`); the OS validates caller/window/ISA/flg/layout
and size, looks up or stream-links the overlay into its own `FK_APP` extent
(`paged = 1`, `overlay = 1`, same per-page CRC manifest), calls
`code_vmem_remap_pages()` to stub/replace the window backing, installs and
pins the overlay's fixed pages, and returns its entry pointer. Switching
releases the old overlay backing token and invalidates all old pointers;
reloading the active overlay returns the existing entry without relinking or
duplicating the directory entry; overlay loads and shell Flash-store
mutations are serialized; active extents are protected from eviction; a
guest overlay load needing a Flash write parks in the supervisor wait loop
on `sup_halt_req` while Core 0 performs the XIP-off write. Direct `exec` of
an overlay image is rejected. The fixtures `paged-overlay-{arm,riscv}` (5
base + 8-page window = 13 pages) with `paged-ovl-{a,b}-{arm,riscv}` (8
pages each: 7 RX + 1 fixed) perform A→B→A switching and cached reload,
printing `PAGED OVERLAY OK`; base + A + B = 21 logical pages (84 KB)
exceeds the 16-page (64 KB) SRAM arena, proving true beyond-arena execution.

**Diagnostics, tests and limits.** `codetest` allocates/faults/loads/frees
one page (`page-in=OK value=42 loads=1 faults=1 free=OK`); `code info` shows
arena base/pages/owner spans; `code stats` shows faults/loads/failures/
evictions/BUSY/timing; `code limit N` sets the LRU resident limit; `code
evict <pid> [page]` forces a page back to a stub; `code reset` clears
stats; `free` reports the 64 KB SRAM Code Arena/free/stubbed/resident
pages; `flash check` validates paged/overlay entries and every page CRC.
The ten paged/overlay fixtures are not in the default 58-file seed; build
with `make -C tests/rp2350-unix-mixt/paged all` and seed via `--app`. On
both roots the board suites pass `mux.py --test` 19/19 and
`test-shell.py` 54/54 with all ten fixtures (52/52 with the four base
paged fixtures); the host gate passes 42/42 and `tests/code-vmem` 191/191.
The 64 KB code arena costs 64 KB of potential TLB/pool SRAM (the shared
usable arena drops from 224/192 KB storage to 160/128 KB on `pico2`,
160/120 KB on WeAct; pools are 96/64 and 96/56 KB effective) and its
static staging/descriptor objects occupy small `.bss` space; resident code
runs from zero-wait SRAM, while a page-in copies from Flash through staging
and verifies CRC before execution. Native apps remain privileged (no
hardware W^X or per-app code isolation), matching the existing protection
model. Future work remains general SCL arbitrary-layout page-aware loading,
`.lib` modules inside paged apps and hardware W^X; the current
implementation is complete for single-module page-separated SRAM-paged apps
and read-only overlays (`code-vmem-smmu.md` §11).

# 3. Dual-Root Heterogeneous SMP OS & POSIX-Style Shell

## 3.1 One Source File, Two Boots (`ARM Root` or `RISC-V Root`)

`tests/rp2350-unix-lite/main.cpp` compiles for either ISA (`__riscv`
selects `ROOT_RV = 1`):

- **ARM root (`rp2350-arm:/# `):** 2× Cortex-M33 running µOS++ IIIe SMP from
  SRAM. Arm apps (`.ELF`, `e_machine` = ARM) run natively as unpinned SMP
  threads across both cores (`AFF=0+1`). Launching a RISC-V app takes Core 1
  offline via
  `scheduler::cpu_online(1, false)`, loads the Hazard3 guest supervisor
  (`rv_sup.bin`, 5.5 KB at `0x2007C000`; its C++ runtime runs from flash at
  `0x102F0000`), sets `ARCHSEL = 0x2`, resets Core 1, and
  serves its syscalls/VRAM traps through the shared `0x2007F000` mailbox. When
  the last RISC-V app exits or is killed, Core 1 automatically switches back to
  Cortex-M33 SMP.
- **RISC-V root (`rp2350-riscv:/# `):** 2× Hazard3 RV32 running µOS++ IIIe SMP
  from XIP Flash. RISC-V apps run natively on both cores; Arm apps hot-switch
  Core 1 to Cortex-M33 via the `arm_sup.bin` supervisor (`0x2007A000`,
  20 KB, with the C++ runtime of ARM guests; `ARCHSEL = 0x1`) and switch back automatically when done.
- **Zero thread pinning:** no user or kernel thread is ever pinned to Core 0;
  µOS++ wake placement dispatches woken threads to idle peer cores via IPI.

## 3.2 Interactive Shell Commands

The shell provides full line editing (arrow keys, Home/End, Delete, 16-entry
history, `Ctrl-C`, `Ctrl-L`) and non-blocking multitasking for up to **3
concurrent processes** (`kMaxProcs`, `max_procs = 3` in `os_config.json`):

| Group | Commands | Purpose |
|---|---|---|
| Files (FAT32 Part 1) | `ls`, `cat <f>`, `write <f> <txt>`, `rm <f>` | Inspect and edit files on the SD card |
| Host file transfer | `rx <f> <sz>`, `tx <f>` | CRC32-checked UART0 upload/download (`xfer.py`) |
| Process control | `exec <app> [args]`, `spawn <a1..a3>`, `ps`, `kill <id\|name\|all>`, `wait` | Launch any mix of ARM + RV32 `.ELF` apps; prompt returns immediately |
| Memory & IPC | `free`, `shm [rm\|clear]`, `vtest`, `sdbench`, `codetest`, `code [info\|stats\|limit <n>\|evict <pid> [page]\|reset]`, `flash [ls\|test\|check\|put <f> [name]\|rm <name>\|clear\|evtest\|pctest]`, `lib [ls\|rm <name.lib>]`, `bench <app> [runs]` | Live SRAM/SD/TLB counters, SHM segments, 1 MiB `new[]`/VRAM test, 256 KB SD benchmark, flash app-store/data-file commands (streamed app cache on both profiles; data files disabled on Pico 2) |
| Code treatment | `codetest`, `code [info\|stats\|limit <n>\|evict <pid> [page]\|reset]`, `flash check` | Probe SRAM arena alloc/page-in/free, show spans/page states/evictions/timings, set LRU resident limit, evict a page, reset code stats, verify paged/overlay CRC manifests (`code-vmem-smmu.md` §11) |
| System & terminals | `uname`, `arch`, `echo <txt>`, `mux [on\|off]`, `help`, `exit` | Root ISA/clocks, live `ARCHSEL_STATUS` & switch count, framed mux mode |

# 4. Multiplexed Multi-Window Terminals (`mux.py`, `term.py`, `xfer.py`)

## 4.1 One UART Wire, Up to 8 Dynamic App Windows

The RP2350 has a single 115200 8N1 serial link (UART0 on `GPIO0`/`GPIO1`)
bridged to Linux via a CMSIS-DAP probe (Raspberry Pi Debug Probe or XV-Link; `/dev/ttyACMx`). Terminal
channels are completely decoupled from CPU count:

- **Channel `0`:** always the root shell (`rp2350-arm:/# ` or
  `rp2350-riscv:/# `).
- **Channels `1..8`:** assigned lazily on the **first** `puts`/`getc` call of
  an app (ARM or RISC-V) and closed automatically on exit or `kill`. Headless
  apps (like `quiet-arm.elf`) open **zero** windows.
- **Atomic framing (`mux on`):** frames are bracketed by ASCII `RS` (`0x1E`)
  and `US` (`0x1F`) under RP2350 SIO spinlock 1 so dual-core prints never
  interleave:
  - Board → PC: `<RS><ch><text><US>` (data), `<RS>O<ch><pid>:<name><US>`
    (open pane), `<RS>C<ch>[K:]<exit><US>` (close pane).
  - PC → Board: plain bytes go to the root shell; `<RS>I<ch><keys><US>` routes
    keystrokes directly into app `<ch>`'s 64-byte stdin ring (`sys->getc()`).

## 4.2 Host Views & CMSIS-DAP Probe Reliability Fixes

- **Split-screen TUI (`./shell.sh --root arm --mux`):** left pane = shell,
  right stack = live app windows; switch keyboard focus with `Ctrl-W`, `F2`, or
  mouse click; `PgUp`/`PgDn` or the mouse wheel scrolls each pane's own
  scrollback; `Ctrl-K` clears exited panes; a mouse drag copies text
  (OSC 52 / `wl-copy` / `xclip`), a middle or right click or the terminal's
  paste types it into a window, paced; `Ctrl-]` quits cleanly (sends
  `mux off`).
- **Linux PTYs (`./shell.sh --root riscv --pty`):** exposes `/tmp/rp2350-root`
  and dynamic `/tmp/rp2350-tty1..N` for standard terminal tools (`screen`,
  `tio`, `cat`).
- **Plain terminal (`./shell.sh --root arm` / `--attach`) & file transfer
  (`--push` / `--pull` / `--cmd`):** exclusive `TIOCEXCL` serial access via
  `term.py` and `xfer.py`.
- **XV-Link (`0416:5951`) 1 KB ring-buffer fix:** if >1 KB arrives while
  `/dev/ttyACMx` is closed, XV-Link's internal CDC-ACM ring wraps by 1 KB
  because Linux `cdc_acm` skips USB `SET_LINE_CODING` when reopening at cached
  `115200`. All host tools (`mux.py`, `term.py`, `xfer.py`) automatically
  bounce **`9600 → 115200`** on open to force `SET_LINE_CODING` and reset the
  probe to 0-byte lag, `main.cpp` pauses 2 s before printing in `INTERACTIVE_SHELL=ON`
  builds, and `shell.sh` auto-detects `/dev/serial/by-id/*XV-Link*` or
  `/dev/serial/by-id/*CMSIS-DAP*` (Raspberry Pi Debug Probe).

# 5. Building, Flashing & OpenOCD Workflow

## 5.1 Everyday Launcher (`shell.sh`)

```sh
cd /home/dan/Downloads/PICO2/mmu-pico2
xpm install                          # once: compilers + OpenOCD (Section 5.3)
scripts/clone-deps.sh                # once: fetch µOS++ (Section 5.3)

./shell.sh --root arm --mux          # ARM root (no PSRAM, SPI0 12 MHz)
./shell.sh --root riscv --mux        # RISC-V root (same defaults)
./shell.sh --root arm                # plain terminal
./shell.sh --root arm --test         # mux.py --test + test-shell.py
./shell.sh --mux                     # attach split-screen UI (no flash)
./shell.sh --push myapp-arm.elf          # upload custom app over UART0
```

## 5.2 How OpenOCD Safely Flashes Both ARM and RISC-V Images

Switching between ARM and RISC-V firmware uses a **two-step OpenOCD sequence**
through the XV-Link CMSIS-DAP probe (`0416:5951`, SWD 2 MHz, `FLASHSIZE
0x400000`, executed automatically by `shell.sh`):

```sh
# Step 1: Hardware rescue reset (works even if board is running RISC-V)
openocd \
  -f interface/cmsis-dap.cfg \
  -c "adapter speed 2000" -c "set FLASHSIZE 0x400000" \
  -c "set RESCUE 1" \
  -c "gdb port disabled" -c "telnet port disabled" -c "tcl port disabled" \
  -f target/rp2350.cfg -c "init; shutdown"

# Step 2: Force ARCHSEL=0, pulse PROC1 reset, program + verify, run
openocd \
  -f interface/cmsis-dap.cfg \
  -c "adapter speed 2000" -c "set FLASHSIZE 0x400000" \
  -c "set USE_CORE { cm0 cm1 }" -c "set USE_SMP 0" \
  -c "gdb port disabled" -c "telnet port disabled" -c "tcl port disabled" \
  -f target/rp2350.cfg \
  -c "init" \
  -c "targets rp2350.cm0; halt; mww 0x40120158 0; \
      mww 0x40018004 0x01000000; mww 0x40018004 0; \
      rp2350.cm1 arp_examine" \
  -c "reset init" -c "program $ELF verify" -c "reset run" -c "shutdown"
```

**What each step does:**

1. **Rescue reset (`set RESCUE 1`):** halts RP2350 in its boot ROM so the Arm
   debug ports are reachable even if the chip was previously running Hazard3
   RISC-V.
2. **Clean dual-core program:** halts `rp2350.cm0`, forces `ARCHSEL = 0`
   (`mww 0x40120158 0`), pulses `PSM_FRCE_OFF.PROC1` (`0x40018004` bit 24) so
   Core 1 re-attaches cleanly (`rp2350.cm1 arp_examine`), then runs
   `reset init; program $ELF verify; reset run; shutdown`.
   - *RISC-V note:* right after `reset run`, a RISC-V `IMAGE_DEF` switches the
     cores to Hazard3 and drops the Arm DAP, so OpenOCD exits with status 1
     even though flashing succeeded; `shell.sh` checks for `Verified OK` in
     OpenOCD's log.
3. **Automated semihosting run & live SWD inspection:** `run.sh` of the wider tree (`mmu/tlb_smmu/tests/rp2350-unix-lite/run.sh`)
   (in the original `mmu/tlb_smmu/tests/` tree, not in this folder) replaces `-c "reset run"` with `-c "reset init" -c "targets rp2350.cm0"
   -c "arm semihosting enable" -c "resume"` for `INTERACTIVE_SHELL=OFF` ARM tests.
   Live status can also be read non-intrusively via `mdw` on `ARCHSEL_STATUS`
   (`0x4012015C`) or `UART0` registers (`0x40070018..30`).

## 5.3 Configuration & Building (Board Shell, Kernel & Userland Apps)

Everything builds with CMake. µOS++ IIIe SMP comes from
`scripts/clone-deps.sh`: it clones, once, only the packages the two roots use
from `github.com/dan-maio` into `build/xpacks/@micro-os-plus/`:
- the kernel `micro-os-plus-iii` (branch `smp-2026-11-27`), with the local
  `cpu_online()` and wake-placement patches of `patches/micro-os-plus-iii/`;
- `micro-os-plus-iii-cortexm`, `-riscv` and `-devices-rp2xxx` (branch `smp`).

The compilers and OpenOCD are xPacks, pinned in `package.json`: Arm GCC
`15.2.1-1.1.1`, RISC-V GCC `15.2.0-1.1` and OpenOCD `0.12.0-7.1`. `xpm
install` links them into `xpacks/.bin/`, so the project has no
machine-specific paths. One preset per root selects the toolchain and the
build folder, with `xpacks/.bin` first in `PATH`:

```sh
cmake --preset arm   && cmake --build --preset arm     # build/arm/rp2350-unix-lite.elf
cmake --preset riscv && cmake --build --preset riscv   # build/riscv/rp2350-unix-mixt-rv.elf
```

`shell.sh` runs these commands itself. The options are CMake cache variables,
given with `-D` at configure time. Changing one reconfigures the root's
folder, and CMake recompiles only what the change affects:

| Option (`-D`) | Default | Effect |
|---|---|---|
| `SYS_KHZ` | `250000` | RP2350 system clock (`250 MHz`); no PSRAM QMI tuning on Pico 2 |
| `SD_PIO_SDIO` | `OFF` | rejected when `ON` on standard Pico 2: external microSD is SPI0 GPIO16-19 only |
| `SD_SPI_MHZ` | `12` | microSD bus clock (12 MHz validated on Pico 2) |
| `INTERACTIVE_SHELL` | `ON` (presets, `shell.sh`) | `ON` = lean Pico 2 boot enters the interactive shell; `OFF` = non-interactive exit after lean init (upstream PSRAM build runs self-test) |
| `frames_kb`, `frames_min_kb` (`os_config.json`, not `-D`) | `64`, `64` | Shared SRAM arena (floor `64 KB` = 16 × 4 KB frames; pool adds to it) |
| `UNIX_SWAP_KIND` | `TLB_SWAP_TIERED` (falls back to SD) | On Pico 2 no PSRAM exists, so swap is the 1 GB microSD partition (or none if Partition 2 is absent) |

**What one root build compiles (µOS++-style INTERFACE libraries):**

1. **µOS++ IIIe SMP:** `micro-os-plus::iii` (the kernel), plus
   `micro-os-plus::cortexm-rp2350` and `micro-os-plus::soc-rp2350` (ARM root)
   or `micro-os-plus::riscv` (RISC-V root). The board target
   `micro-os-plus::board` is in `cmake/board-rp2350-arm.cmake` /
   `cmake/board-rp2350-riscv.cmake`. It holds the kernel's
   `tests/platforms/cortexm-pico2` / `riscv-pico2` files, the pins, the clock
   and the CPU flags.

2. **MMU library `tlb-smmu::tlb-smmu`** (`tlb_smmu/CMakeLists.txt`): the
   sources for the root's ISA (`tlb_mpu.c` + `tlb_fault_m33.S`, or
   `tlb_pmp_rv.c`), plus the SD backend chosen by `SD_PIO_SDIO`. They are
   compiled into the image; there is no `.a`. The linker script finds their
   objects by path (`*/tlb_smmu/src/*`) and puts that code in SRAM.

3. **Opposite-ISA guest supervisor:** compiles `rv_sup.bin` (with
   `riscv-none-elf-gcc`, for ARM root) or `arm_sup.bin` (with
   `arm-none-eabi-gcc`, for RISC-V root) and embeds it as a C array.

4. **The apps:** `cmake/guest-apps.cmake` (`app_elf()`) builds libunix for
   both ISAs, then every app of `apps/`, `apps_rv/`, `solver/` and
   `tests/rp2350-unix-mixt/` into a relocatable `.ELF` (at most the 12 MB app store size; the kernel image must fit below it).
   Then `cmake/seed-apps.py` packs them into `build/<root>/gen/seed_apps.h`
   (`seed_apps_rv.h` for the RISC-V root), so the board seeds FAT32
   Partition 1 at boot. Only the apps chosen with `APPS` / `EXTRA_APPS` are
   built in (default `all`: 58 files = built-in apps, mat solvers, library test apps and `.lib` fixtures).

5. **Board OS & shell ELF:** compiles `main.cpp` and `fat32.cpp` together
   with the libraries above. The result is `build/arm/rp2350-unix-lite.elf`
   (ARM root) or `build/riscv/rp2350-unix-mixt-rv.elf` (RISC-V root).

**Standalone app iteration without reflashing:** once the board shell is
running, you only rebuild your app (Section 6.4) and upload its `.ELF` live
over UART0 with `./shell.sh --push myapp-arm.elf`, then run `exec myapp-arm.elf`
immediately in the shell.

## 5.4 Board OS / Shell Linker Scripts (`unix.ld` & `unix_rv.ld`)

Both roots (`rp2350-unix-lite/unix.ld` for ARM, `root-rv/unix_rv.ld` for
RISC-V) declare **three** `MEMORY` regions instead of the usual two, adding a
`256M` virtual region (`VRAM`) and reserving top SRAM for the opposite-ISA
guest supervisor + `0x2007F000` mailbox:

```ld
/* ARM root (unix.ld) — RISC-V root (unix_rv.ld) differs only in sizes */
MEMORY {
  FLASH (rx)  : ORIGIN = 0x10000000, LENGTH = 4M
  RAM   (rwx) : ORIGIN = 0x20000000, LENGTH = 496K /* RV32 root: 488K */
  VRAM  (rw)  : ORIGIN = 0x60000000, LENGTH = 32M /* virtual window! */
}

SECTIONS {
  .text : ALIGN(4) {
    KEEP(*(.vectors)) KEEP(*(.embedded_block))      /* IMAGE_DEF      */
    *(EXCLUDE_FILE(*/tlb_smmu/src/*) .text*)       /* cold code->XIP */
    *(.rodata*)                                     /* + seed_apps.h  */
  } > FLASH

  /* Hot trap/Soft-TLB engine & .psram_ram copied to 0-wait SRAM!     */
  .data : ALIGN(4) {
    __data_start__ = .;
    *(.data*) *(.sram_text*) *(.psram_ram)
    */tlb_smmu/src/*(.text .text.*)                 /* hot MMU in RAM */
    __data_end__ = .;
  } > RAM AT > FLASH

  .bss  : ALIGN(4)  { *(.bss*) *(COMMON) } > RAM
  .heap (NOLOAD)    : ALIGN(8) { . += 0x8000; } > RAM /* 32 KB SRAM   */
  .stack (NOLOAD)   : ALIGN(8) { . += 0x2000; } > RAM /* RV32: 2x8 KB */

  /* Virtual memory sections: 4 KB aligned, 0 bytes of SRAM at boot!  */
  .vram_data : ALIGN(4096) { *(.vram_data*) } > VRAM AT > FLASH
  .vram_bss (NOLOAD) : ALIGN(4096) {
    __vram_bss_start__ = .;
    *(.vram_bss*)                                   /* e.g. 1 MiB!   */
    __vram_bss_end__ = .;
  } > VRAM
}
```

**Why each piece matters:**

- **`.embedded_block` in `FLASH`:** carries the RP2350 `IMAGE_DEF` block telling
  the boot ROM whether to start both cores as Arm Cortex-M33 or Hazard3 RISC-V.
- **Top-of-SRAM reservation:** on the ARM root `RAM` stops at `496K`
  (`0x2007C000`); the next 16 KB (`0x2007C000`–`0x20080000`) hold `rv_sup.bin`
  (8 KB), the mailbox and stack. On the RISC-V root `RAM` stops at `488K`
  (`0x2007A000`); the next 24 KB hold `arm_sup.bin` (20 KB), the mailbox and
  stack. The final 8 KB of the 520 KB SRAM (`0x20080000`–`0x20081FFF`) is not
  referenced by either kernel linker script.
- **Hot `libtlb_smmu` in `RAM AT > FLASH`:** `EXCLUDE_FILE` moves
  `libtlb_smmu`'s fault handler and Soft-TLB into zero-wait-state SRAM for
  `~2.12 µs` TLB hits. On upstream PSRAM boards `.psram_ram` also keeps
  `psram::init()` in SRAM; on Pico 2 that code is compiled out and on RISC-V
  the `.data.amo`/`.bss.amo` objects fold into `.data`/`.bss`.
- **`.vram_bss (NOLOAD) > VRAM`:** marks multi-megabyte virtual globals
  (`TLB_VRAM_BSS`, e.g. `1 MiB` in `vtest`) so OpenOCD never flashes 1 MiB of
  zeroes; at boot `tlb_uos_smp_init()` registers `[__vram_bss_start__ ..
  __vram_bss_end__]` as demand-zero virtual memory (`0 B` SRAM until touched).
- **`.heap`:** 32 KB on ARM / remaining SRAM on RISC-V; serves small RTOS/C++ objects; large `new[]` is routed to VRAM.
  `>= 8 KB` from `new[]` is routed automatically to `VRAM` by the hybrid
  `pmr::memory_resource`.

# 6. Userland App Development (`.ELF` apps, ARM & RISC-V)

## 6.1 The App File & Rules

Every app on FAT32 Partition 1 is an **`.ELF` file**: the relocatable object
the compiler makes with `-r` (`ET_REL`), with no packer and no host tool. At
`exec`, the OS:

- on the active **streamed Flash cache** path opens it as a FAT `byte_source`
  and stream-links code/exports directly into the profile's Flash app-store
  extent (SCL patch 0007), with writable globals in the 24 KB SRAM
  cache-globals region and heap + main stack in the shared SRAM pool; only
  the fallback (cache off/unavailable) or `UNIX_CODE_IN_SRAM` reads the file
  into one block of the SRAM pool;
- runs it natively if its `e_machine` is the root's ISA, else as a guest on
  Core 1 — the app source does not need to know which root is booted;
- resolves its imports by name and applies its relocations (SCL's
  `scl::reloc`; ARM `SHT_REL`, RISC-V `SHT_RELA`); the streamed cache path
  also handles `.lib` files and `.unix_share` fixed-VA units;
- calls `app_entry (sys, arg)`: libunix's `crt0` keeps `sys` and calls
  `main (argc, argv)`. The value `main` returns is the exit code.

The version-2 `.unix_needs` record (`UNIX_APP_NEEDS`: magic/version, stack,
heap, thread_stack, flags, overlay_pages; v1 accepted with 0) selects the
code treatment in Section 2.8: normal cached XIP, `UNIX_CODE_IN_SRAM`,
`UNIX_CODE_PAGED` (SRAM code arena when `code_arena_kb > 0`; otherwise the
normal loader/cache path), and `UNIX_CODE_OVERLAY` / `.overlay_pages` for
read-only overlay images loaded by `sys_overlay_load()` (direct `exec` is
rejected). Paged apps are single-module and reject `.lib` imports for now;
cached/in-SRAM apps keep full library/newlib support.

**Stacks & float:** 8 KB main stack, 4 KB heap and 2 KB for a native app's
optional second thread on Pico 2 (an app can ask for other sizes with
`UNIX_APP_NEEDS`; `mat` declares a 16 KB stack). Arm apps use the hardware
single-precision FPU (`-mfloat-abi=hard -mfpu=fpv5-sp-d16`); Hazard3 has no
FPU, so RISC-V apps link libgcc's soft float into the app (`-lgcc`).

**C++:** apps of both ISAs may use global objects, `new` / `delete`,
exceptions and RTTI. The runtime is not in the app. It is in the OS of
each root for native apps, in `arm_sup` for ARM guests on the RISC-V root
(100 exported names, `arm_sup_exports.h`) and in `rv_sup` for RISC-V
guests on the ARM root (85 names, `rv_sup_exports.h`; its libsupc++ and
unwinder run from flash at `0x102F0000`). RISC-V unwinds with DWARF frame
tables: RISC-V code built with exceptions links the toolchain's
crtbegin/crtend, which register the module's tables at start.

## 6.2 How an App Is Built (`elf-app.mk`, `apps/app_elf.ld`)

`tests/rp2350-unix-mixt/elf-app.mk` holds the tools and the flags of both
ISAs; CMake builds the built-in apps the same way. The main points:

| | ARM | RISC-V |
|---|---|---|
| CPU flags | `-mcpu=cortex-m33 -mthumb -mfloat-abi=hard -mfpu=fpv5-sp-d16 -mlong-calls` | `-march=rv32imac_zicsr_zifencei_zba_zbb_zbs -mabi=ilp32 -mcmodel=medany -mno-relax -msmall-data-limit=0` |
| link | `-r -nostdlib -Wl,--force-group-allocation -T apps/app_elf.ld` + libunix-arm | same + libunix-rv + `-lgcc` |
| after | `objcopy --strip-unneeded` | same |

- **`-fno-pic`, `-r`:** plain code with relocations; the OS fixes the
  addresses when it places the app, so there is no GOT and no PLT.
- **`-mlong-calls`** (ARM): an imported function is reached through a
  literal word, at any address.
- **`-mno-relax`** (RISC-V): the loader does not shrink code like a linker.
- **`apps/app_elf.ld`** merges the sections into a few (SCL loads at most 64
  per object, and C++ makes one per inline function), puts RISC-V's
  small-data sections into `.data` / `.bss` (apps do not own `gp`) and drops
  `.eh_frame`; `apps/app_elf_eh.ld` keeps it, for RISC-V code built with
  exceptions.
- **libunix** calls the OS only through `sys`, so a C app imports nothing.

## 6.3 The 27-Entry System-Call ABI (`unix_abi.h`)

| Category | Calls | Highlights |
|---|---|---|
| Terminal | `puts`, `put_hex`, `put_dec`, `getc`, `getc_nonblock` | First call opens an on-demand `mux.py` window |
| Virtual memory | `mmap`, `munmap`, `mprotect`, `vmalloc`, `vfree` | Up to 27 MB private space at `0x60000000`, auto-freed on exit |
| Bulk VRAM copy | `vread(va, dst, len)`, `vwrite(va, src, len)` | Copies whole 4 KB tiles/rows between VRAM and stack in one call (1 page lookup per page instead of 1 trap per float) |
| Shared memory & atomics | `shm_open`, `shm_close`, `shm_unlink`, `atomic_add` | Coherent 1 MB `0x61F00000` IPC between Arm and RISC-V apps (under SIO spinlock 31) |
| Files, threads & control | `write_file`, `read_file`, `thread_create`/`join` (native), `getpid`/`getcpu`/`getasid`/`cycles`, `sleep_ms`, `yield`, `should_stop` | Check `should_stop()` for clean `kill`; yield/sleep in loops so guest apps share Core 1 cooperatively |

## 6.4 Build & Deploy a Custom App

```sh
cd tests/rp2350-unix-mixt/oper     # an example: one C++ source, both ISAs
make                               # oper-arm.elf (ARM) + oper-riscv.elf (RISC-V)
cd /home/dan/Downloads/PICO2/mmu-pico2
./shell.sh --push tests/rp2350-unix-mixt/oper/oper-arm.elf
./shell.sh --push tests/rp2350-unix-mixt/oper/oper-riscv.elf
# rp2350-arm:/# spawn oper-arm.elf oper-riscv.elf
```

A new app: copy the folder, rename, and change the source and the Makefile's
names; step by step in `docs/new_app.md`.

## 6.5 Seeded Apps and Libraries (58 files by default)

By default (`APPS=all`), every boot seeds these files onto FAT32 Partition 1:

- 14 built-in apps from `rp2350-unix-lite`: `hello`, `vmem`, `smp`, `prod`,
  `cons`, `quiet`, `case` for both ARM and RISC-V;
- `mat-arm.elf` / `mat-riscv.elf`: 1000×1000 float solvers (16 KB stack);
- `smp_mat_clean_arm.elf` / `smp_mat_clean_rv.elf` and `smp_mat_cpp_arm.elf` /
  `smp_mat_cpp_rv.elf`: two-thread parallel block solvers (N=1000, B=40;
  native root; 8 KB stack + 8 KB worker stack; the C and C++ versions also
  compile on Linux with threaded stdlib/pthreads);
- 14 shared-library test apps from `tests/rp2350-unix-mixt/libs`: `sa`, `sb`,
  `sh-cppsh`, `cb`, `myl-fmif-myl1-myl2`, `pc-prov-cons` for both ISAs;
- 22 `.lib` fixtures for both ISAs: `shp`, `shq`, `shc`, `cppsh`, `cbk`,
  `fmif`, `myl1`, `myl2`, `prov`, `cons`, `m`.

The upstream `--all` set (CALC, OPER, TPC, TPC-SPLIT, CPPDEMO, CPPEH, UOSAPI,
FMAP, INSRAM, BIG, 52 apps and 34 libraries) is not seeded by default in the
no-PSRAM build; the default seed set is 58 files (14 built-in apps, 6
mat/smp_mat solvers, 2 `shm_cpp` apps, 14 shared-library test apps, 22 `.lib`
fixtures) plus README.TXT. Use `--apps` to choose a subset or `--app` to
add prebuilt files.

The ten **paged/overlay fixtures** under `tests/rp2350-unix-mixt/paged/`
are outside the default 58-file seed and exercise the no-PSRAM code-treatment
layer: `paged-arm`/`paged-riscv` (10 pages = 9 RX + 1 fixed),
`paged-main-arm`/`paged-main-riscv` (normal libunix apps: ARM 20 pages,
RISC-V 28 pages), `paged-overlay-arm`/`paged-overlay-riscv` (5 base pages
+ 8-page overlay window = 13 pages) and `paged-ovl-a-arm`/`paged-ovl-b-arm`/
`paged-ovl-a-riscv`/`paged-ovl-b-riscv` (8 pages each, 7 RX + 1 fixed).
Build them with `make -C tests/rp2350-unix-mixt/paged all` and seed all ten
with ten `--app` options; base + A + B = 21 logical pages exceeds the
16-page arena and proves true beyond-arena overlay switching. They print
`PAGED OK`, `PAGED MAIN OK`, and (overlay fixtures) `PAGED OVERLAY OK`.

## 6.6 Shared Libraries (`.lib` files)

A library (`name-arm.lib`, `name-riscv.lib`) is built like an app, an ELF
relocatable object with libunix and libgcc linked in and made local, but
without crt0. Its defined globals are its exports, its undefined ones its
imports. Nothing is declared ahead of time:

- **Finding:** `exec` takes the app's imports that the OS (or the guest
  supervisor) doesn't give, and looks for them in the card's library files
  of the app's ISA; each library found brings its own imports, until
  nothing more is missing (at most 15 libraries per app). Links go every
  way: app → library, library → library, library → app.
- **Sharing:** on the no-PSRAM profiles the streamed flash cache links the
  app and its needed libraries into a flash extent (or into the process's
  SRAM pool block on fallback); `.unix_share` self-contained units map fixed
  data VAs in the 4 MB shared-library window (`0x61B00000`–`0x61EFFFFF`). A
  library that imports from the app (a callback) stays with the app; a
  cycle of libraries is linked as one unit. The upstream PSRAM build shares
  units per process slot in flash.
- **Running:** the libraries' constructors run before the app's, a library
  after those it imports from; destructors in reverse at exit. C++
  exceptions cross libraries on both ISAs.
- **newlib:** `libc-arm.lib` and `libc-riscv.lib` are all of newlib-nano's
  libc, with system calls on libunix's API: an app built with crt0 and
  libgcc only gets `printf`, `fopen`, `strtod` and the rest from them.
- **Shell:** `lib ls` / `lib rm` list/remove flash-store library entries. Both
  no-PSRAM profiles cache raw `.lib` files in their app store (`FK_LIBFILE`:
  1 MB at `0x10300000` on `pico2`, 12 MB at `0x10400000` on `weact-rp2350`).

Libraries remain tied to the normal cached and in-SRAM app paths: paged
(`UNIX_CODE_PAGED`) apps are single-module and reject `.lib` imports, and
overlay images are self-contained read-only code/rodata with no imports.
Extending page-level paging/CRC manifests to library modules (with per-slot
and fixed-VA `.unix_share` placement rules) remains future work; all
non-paged apps retain full library/newlib support.

The fixtures (`tests/rp2350-unix-mixt/libs/`): a cycle (`c1`, `c2`,
`cpp3`), exceptions thrown in one library and caught in another (`cppeh`,
`ehx`), an ordinary shared library linked with two apps (`shp`, used by `sa` and
`sb`; upstream per-slot, app-linked on no-PSRAM), fixed-VA globally shared libraries (`shc`, used by `sb`, `cb` and
`shx`, and `cppsh`), one that calls back into its app (`cbk`), libm (`m-arm.lib`,
`m-riscv.lib`) and newlib. Details: `docs/libraries.md`.

## 6.7 Building and Running Paged and Overlay Apps

`tests/rp2350-unix-mixt/paged/` is the reference build for the no-PSRAM
code-treatment layer. `app_elf_paged.ld` keeps the partial-link model of
`app_elf.ld` with 4 KB function alignment (`SUBALIGN(4096)`, built with
`-O2 -ffunction-sections -falign-functions=4096`) and a kept
`.rodata.paged_align` so `.rodata` starts on a fresh page. `paged.c` defines
`app_entry` directly and uses the `unix_api_t` table; `paged_main.c` is a
normal libunix/crt0 app in the same layout; `overlay_main.c` reserves
`.overlay_pages = 8` and calls `sys->overlay_load()` for overlays A and B,
while `overlay_a.c`/`overlay_b.c` are read-only page-separated overlay
images exporting `overlay_entry`.

```sh
make -C tests/rp2350-unix-mixt/paged all
PAGED="$(pwd)/tests/rp2350-unix-mixt/paged"
APPS="--app $PAGED/paged-arm.elf --app $PAGED/paged-riscv.elf \
      --app $PAGED/paged-main-arm.elf --app $PAGED/paged-main-riscv.elf \
      --app $PAGED/paged-overlay-arm.elf --app $PAGED/paged-overlay-riscv.elf \
      --app $PAGED/paged-ovl-a-arm.elf --app $PAGED/paged-ovl-b-arm.elf \
      --app $PAGED/paged-ovl-a-riscv.elf --app $PAGED/paged-ovl-b-riscv.elf"
./shell.sh --root arm --test $APPS
./shell.sh --root riscv --test $APPS
# WeAct: add --board weact-rp2350
```

With `code_arena_kb = 64` the arena has 16 pages, so base + window must fit
16 pages and each overlay must fit the reserved window; the A/B fixture uses
5 base + 8 window = 13 pages, while base + A + B totals 21 logical pages
(84 KB) and exceeds the arena at run time. Manual checks: `codetest` probes
allocate/fault/page-in/free; `code info`, `code stats`, `code limit 4`,
`code evict <pid> [page]`, `code reset`, `free` (SRAM Code Arena row) and
`flash check` (paged/overlay bounds and per-page CRCs). With
`code_arena_kb = 0` the runtime compiles out (`code`/`codetest` print a
disabled message) and paged apps use the normal cache/loader path; with the
arena enabled the paged path requires a usable Flash app cache.

Expected board result with all ten fixtures seeded on both roots:
`mux.py --test` 19/19 and `test-shell.py` 54/54 (52/52 with only the four
base paged fixtures); host code-VMEM test `make -C tests/code-vmem test`
reports 191 checks / 0 failed and the host portability gate 42/42. App
author rules/troubleshooting are in `docs/new_app.md` §7.3/§14 and
`docs/code_vmem_plain_english.md`.

# 7. Pico 2 Performance Notes

The Pico 2 port keeps the software-MMU optimizations that do not depend on
PSRAM:

- **32-entry ASID Soft-TLB + zero-IPI shootdown:** translation hits stay in
  zero-wait-state SRAM; the 32 MB window uses 48 SRAM 2 KB page tables
  (96 KB).
- **Bulk VRAM copy (`vread`/`vwrite`) + Arm hardware FPU:** one page lookup
  per tile/row instead of one trap per element.
- **Unpinned µOS++ SMP wake placement:** native threads run on both cores;
  guest apps use Core 1 after the live `ARCHSEL` switch.
- **No PSRAM fast swap tier:** only the shared SRAM arena frames and the raw
  microSD swap partition (SPI0 @ 12 MHz). Workloads larger than the resident
  SRAM working set go to SD; `mat-arm`/`mat-riscv` therefore run slower than
  on the upstream PSRAM board. `vtest` is reduced to 1 MiB, and the PIO
  4-bit SDIO option is rejected on the standard Pico 2 wiring.
- **SRAM code-VMEM trade-off (no PSRAM):** the optional 64 KB SRAM code
  arena is carved from `s_sram` and reduces the shared TLB/pool storage by
  64 KB (current usable arena 160/128 KB `pico2` ARM/RV, 160/120 KB WeAct;
  effective pools 96/64 and 96/56 KB). Paged RX pages start as trap stubs,
  page in from Flash through 4 KB SRAM staging with per-page CRC-32 and
  installed-byte verification, and then execute directly from zero-wait SRAM;
  fixed `.rodata`/metadata pages stay resident and pinned; LRU eviction/refill
  (`code limit N`) bounds resident RX pages. Ordinary Flash-XIP apps remain
  the default when a bounded SRAM working set or overlays are unnecessary.
- **Serial:** CMSIS-DAP probe serial at 115200; host tools bounce baud to
  reset the probe's UART ring buffer.

The original upstream benchmark tables (PSRAM QMI 125 MHz, 56 MB/s DMA, 6.5
MB fast tier, PIO SDIO) remain in the upstream project; they do not apply
with `PICO2_NO_PSRAM=1`.

# 8. Further Reading in `docs/`

| Document | Focus |
|---|---|
| `mmu/docs/SOFTWARE-MMU.md` | Original Cortex-M33 fault-trap SMMU design, instruction decoder, and single-tier benchmarks |
| `mmu/docs/TLB-SMMU.md` | Full `libtlb_smmu` architecture: 2-level tables, 32-entry ASID Soft-TLB, POSIX VM/SHM API, SMP shootdown, and branch roadmap |
| `docs/TLB-SMMU-MIXT.md` | Complete plain-English handbook for `RP2350-UnixMixt`: ARM/RISC-V roots, `mux.py`, XV-Link probe notes, storage benchmarks, OpenOCD scripts, and writing apps |
| `mmu/docs/RP2350-PIZERO-SDSWAP.md` | microSD MBR Partition 1 (FAT32) + Partition 2 (1 GB swap) formatting and hardware wiring |
| `docs/new_app.md` | Writing, building and pushing an app: rules, `UNIX_APP_NEEDS`, the streamed flash code cache (both profiles) and data files (WeAct enabled; Pico 2 disabled) |
| `docs/libraries.md` | Libraries: building them, finding and sharing them per slot, newlib, the fixtures |
| `docs/cpp_apps_design.md` | The C++ runtime of apps on both roots and in the guest supervisors |
| `docs/elf_combinations.md` | Every app/root combination (native, guest, C, C++) and what it needs |
| `docs/psram_flash_apps_design.md` | Design record: apps in PSRAM, the flash code cache, the SRAM pool, plus active no-PSRAM code-VMEM SRAM arena layout |
| `docs/code_vmem_plain_english.md` | Plain-English explanation of how code runs on Pico 2/WeAct: Flash XIP vs 64 KB SRAM paged code, CRC safety, eviction, overlays, guest sharing and fixture/test workflow |
| `code-vmem-smmu.md` | Analysis/design and implementation status (§11): portable `tlb_smmu/code_vmem.c` core/state machine, host test, `code_arena_kb`, `UNIX_CODE_PAGED` Flash-backed path, Level-2A overlays/ABI v2, dynamic admission and remaining limits |

# 9. Glossary

- **`ARCHSEL`:** RP2350 register (`0x40120158`) that chooses whether each of the two CPU sockets boots as Arm Cortex-M33 (`0`) or Hazard3 RISC-V (`1`) at its next reset; live state is read from `ARCHSEL_STATUS` (`0x4012015C`).
- **ASID (Address Space ID):** A 16-bit tag identifying a process's private virtual address space (`0` = global kernel/SHM, `1..65535` = private app). Lets both cores keep cached TLB entries across context switches without flushing.
- **Clock-LRU:** The page-replacement algorithm that picks which resident SRAM arena frame to evict to swap when all frames are full, scanning frames in a ring and giving recently accessed pages a "second chance."
- **CMSIS-DAP probe (Raspberry Pi Debug Probe / XV-Link):** USB debug probe providing SWD flashing/debugging and a USB-to-UART serial bridge (`/dev/ttyACMx`). `shell.sh` auto-detects both.
- **DMA (Direct Memory Access):** RP2350 hardware engine (`0x50000000`); the Pico 2 port does not use PSRAM DMA for swap (no PSRAM).
- **FAT32 (Partition 1):** Standard file-system partition on the microSD card storing the seeded `.ELF` apps, user files, and logs (`ls`, `cat`, `write`, `rm`, `--push`, `--pull`).
- **Guest Supervisor:** A small resident monitor (`rv_sup.bin`, 5,788 B / 5.5 KB, `rv_sup_xip.bin` 33,864 B, or `arm_sup.bin`, ~19 KB (19,140 B `pico2` / 19,148 B WeAct) with the C++ runtime of ARM guests) loaded into top SRAM when Core 1 switches to the opposite ISA; it runs guest apps cooperatively and forwards their syscalls and VRAM traps through the shared `0x2007F000` mailbox.
- **ISA (Instruction Set Architecture):** The machine-language "vocabulary" a CPU understands (its instructions, registers, and binary encoding). The RP2350 supports two different ISAs on the same silicon: **Arm Thumb-2** (Cortex-M33) and **RISC-V RV32** (Hazard3).
- **L1 / L2 Page Tables:** Two-level virtual-to-physical translation hierarchy: a 1 KB L1 directory per space points to 2 KB L2 tables (48 tables = 96 KB in SRAM on Pico 2, allocated lazily on first touch), each mapping 1 MB (256 × 4 KB pages).
- **MMU / SMMU:** Memory Management Unit / Software MMU. Because RP2350 lacks a hardware MMU, `libtlb_smmu` emulates one in software by trapping accesses to `0x60000000`–`0x61FFFFFF` and translating them in software.
- **MPU / PMP:** Hardware memory-protection units on Arm Cortex-M33 (MPU) and Hazard3 RISC-V (locked M-mode PMP), used here as an invisible "tripwire" that traps every access inside the 32 MB virtual window.
- **`mux` / `RS` & `US`:** Framed serial multiplexing mode (`mux on`) wrapping per-app terminal traffic in ASCII Record Separator (`0x1E`) and Unit Separator (`0x1F`) bytes so up to 8 app windows plus the root shell share one 115200 UART line cleanly.
- **`NOLOAD` / `.vram_bss`:** Linker-script section attribute placing multi-megabyte zero-initialized globals in the `0x60000000` virtual window without writing megabytes of zeroes into Flash or SRAM.
- **OpenOCD & `RESCUE`:** Host flashing/debugging tool talking SWD through the probe. Passing `set RESCUE 1` triggers RP2350's hardware rescue reset so Arm debug ports are reachable even after running a RISC-V image.
- **ET_REL (relocatable ELF object):** What `gcc -r` produces: sections, symbols and relocations, not yet at a fixed address. Every app is one; on the no-PSRAM profiles the OS places it and its needed libraries in a streamed flash extent (SRAM globals cache), or in one SRAM pool block on fallback, and fixes addresses at `exec`.
- **PIO 4-bit SDIO:** Not supported on the standard Pico 2 wiring; the external microSD adapter uses SPI0 GPIO16-19 only (`--sdio` is rejected).
- **POSIX `mmap` / `shm`:** Unix-style virtual-memory API (`tlb_mmap`, `tlb_vmalloc`, `tlb_shm_open`) giving processes isolated 27 MB mappings plus a 1 MB named shared-memory region at `0x61F00000` coherent across Arm and RISC-V.
- **PSRAM & QMI:** The Pico 2 and WeAct RP2350B profiles have **no PSRAM**; this build sets `PICO2_NO_PSRAM=1`, so QMI PSRAM bring-up and PSRAM L2/table/heap/swap use are compiled out. The streamed flash app cache and `.lib` cache remain active on both profiles.
- **PTE (Page Table Entry):** An 8-byte record inside an L2 page table storing a 4 KB page's permissions, state (unmapped, resident in SRAM frame, or paged out to a swap slot), and backing location.
- **PTY (Pseudo-Terminal):** A virtual Linux terminal device (`/tmp/rp2350-root`, `/tmp/rp2350-tty1..N`) created by `mux.py --pty` so standard Linux terminal programs (`screen`, `tio`, `cat`) can attach to individual RP2350 apps.
- **`SET_LINE_CODING`:** USB CDC-ACM control request sent when serial baud/framing changes. Bouncing `9600 → 115200` on open forces Linux `cdc_acm` to send it, resetting XV-Link's internal 1 KB UART-RX ring buffer to 0-byte lag.
- **SIO Spinlock:** RP2350 hardware atomic lock (`0xD0000100 + 4*n`) shared by both cores across both ISAs: lock 0 = µOS++ scheduler, lock 1 = UART0 console, lock 31 = `libtlb_smmu` page tables & cross-ISA atomics.
- **SMP & Unpinned Threads:** Symmetric Multi-Processing (µOS++ IIIe SMP): one shared ready list served by both cores. Every thread has affinity `0+1` (unpinned) and migrates freely; wake placement dispatches woken threads to idle peer cores via IPI.
- **Soft-TLB & Shootdown:** Per-core 32-entry 2-way SRAM translation cache (`~2.12 µs` hit). On unmap/evict/mprotect, the mutating core clears stale entries directly in both cores' SRAM TLBs under SIO spinlock 31 (**zero-IPI shootdown**).
- **SPI0:** RP2350 PL022 hardware SPI controller driving microSD at 12 MHz (default: `3.44 MB/s` read, zero reset quirks).
- **SWD (Serial Wire Debug):** Two-wire debug interface (`SWCLK`/`SWDIO`) used by OpenOCD for flashing, semihosting (`run.sh`), and live memory reads (`mdw`).
- **VPN (Virtual Page Number):** Upper bits of a virtual address (`(va - 0x60000000) >> 12`), identifying one 4 KB page inside the 32 MB virtual window (`0..8191`, 13 bits).
- **`vread` / `vwrite`:** Bulk syscalls copying a whole block (e.g. a 4 KB matrix row/tile) between VRAM and stack in one call, avoiding per-element traps.
- **XIP (Execute-In-Place):** Executing code directly from external QSPI Flash (`0x10000000`, via RP2350's XIP cache), keeping SRAM free for frames and apps.
- **Code-VMEM / SRAM code arena:** The opt-in executable demand-paging subsystem (`tlb_smmu/code_vmem.c`) for no-PSRAM boards: a fixed 64 KB executable SRAM arena (`code_arena_kb = 64` = 16 pages) carved from the top of `s_sram`, with dynamic per-owner spans, 16-byte page descriptors/state machine, trap-stub demand paging, per-page CRC integrity, LRU eviction and Level-2A overlay remapping. It is separate from the data VRAM/SMMU swap tiers and uses no PSRAM.
- **Trap stub / code page state:** A 4 KB executable page initially filled with the ISA's faulting halfword (`0xDE00` ARM UDF, `0x0000` RISC-V illegal). Descriptor states are `FREE`, `STUBBED`, `LOADING`, `RESIDENT` and `FAULTED`; fixed pages are `PINNED`, RX pages may be evicted back to `STUBBED`. On fault, `code_vmem_fault()` returns `LOADED` only after reading/installing/verifying the page, `BUSY` for concurrent load, `REAL` for a genuine resident-page fault, or `NOT_OWNED`/`FAULTED` for a clean failure.
- **Code page CRC-32 manifest:** The per-page checksum table stored at `page_crc_off` in a paged app/overlay's Flash `FK_APP` extent (`page_crc_count = span_pages`), verified before each page-in and by `flash check`; corruption is reported instead of executing bad code.
- **`UNIX_CODE_PAGED` / `UNIX_CODE_OVERLAY` / `.overlay_pages`:** ABI v2 `.unix_needs` flags/field selecting the code-treated app, marking read-only overlay images, and reserving trailing pages of a paged app's span for an overlay window; direct `exec` of an overlay image is rejected.
- **Level-2A overlay window / `sys_overlay_load()`:** A fixed trailing page range in a paged app's SRAM arena span; `sys_overlay_load(name)` (guest RPC `RV_RPC_OVERLAY_LOAD = 31`) links or reuses an overlay Flash `FK_APP` entry (`overlay = 1`, per-page CRCs), calls `code_vmem_remap_pages()`, installs/pins fixed pages and returns `overlay_entry` (fallback `app_entry`). Switching invalidates old overlay pointers; total logical code across overlay files can exceed the 16-page/64 KB arena while only base + one overlay occupies the span.
