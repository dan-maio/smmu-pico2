---
title: "How Shared Libraries Work on Pico 2 & WeAct RP2350 (No PSRAM)"
subtitle: "From SPI0 microSD discovery and Flash XIP streaming to executing many apps with one single library copy via the Software MMU"
date: "27 December 2026"
---

# 1. The Big Picture (Plain English)

This repository (`/home/dan/Downloads/PICO2/mmu-pico2`) is the **no-PSRAM port** (`PICO2_NO_PSRAM=1`) of **RP2350-UnixMixt** for boards that have only the RP2350's **520 KB internal SRAM**, **QSPI Flash**, and a **microSD card over SPI0**—with **zero external PSRAM**.

The exact same source tree builds **two board profiles** (`BOARD_PROFILE`):

| Feature | **`pico2`** *(default)* | **`weact-rp2350`** |
|---|---|---|
| Board & MCU | Raspberry Pi Pico 2 (RP2350A) | WeAct RP2350B Core Board |
| Config file & presets | `os_config.json` (`arm`, `riscv`) | `os_config-weact-rp2350.json` (`weact-arm`, `weact-riscv`) |
| QSPI Flash | **4 MB** (`0x10000000`–`0x103FFFFF`) | **16 MB** (`0x10000000`–`0x10FFFFFF`) |
| Flash App Store | **1 MB** at `0x10300000` (`flash_data_files = 0`) | **12 MB** at `0x10400000` (`flash_data_files = 1`: `flash put` enabled) |
| SRAM / PSRAM | **520 KB SRAM**, **no PSRAM** | **520 KB SRAM**, **no PSRAM** |
| Max concurrent processes | **3** (`max_procs = 3`, defaults 8 / 4 / 2 KB) | **5** (`max_procs = 5`, defaults 12 / 6 / 3 KB) |
| SRAM Cache Globals | **24 KB** (`flash_cache_globals_kb = 24`) | **24 KB** (`flash_cache_globals_kb = 24`) |
| Soft-MMU VRAM / Page Tables | **32 MB** (`0x60000000`–`0x61FFFFFF`) / **96 KB SRAM** (48 × 2 KB) | **32 MB** / **96 KB SRAM** (48 × 2 KB) |
| Fixed Shared-Lib VA Window | **4 MB** (`0x61B00000`–`0x61EFFFFF`) | **4 MB** (`0x61B00000`–`0x61EFFFFF`) |
| Named Global SHM | **1 MB** (`0x61F00000`–`0x61FFFFFF`) | **1 MB** (`0x61F00000`–`0x61FFFFFF`) |
| microSD & Console | SPI0 GPIO16–19 (12 MHz), UART0 GPIO0/1, LED GPIO25 | SPI0 GPIO16–19 (12 MHz), UART0 GPIO0/1, LED GPIO25 |

## Why Shared Libraries Are Different Without PSRAM

On the RP2350 there is **no hardware MMU**. All executable code runs **Execute-in-Place (XIP) from QSPI Flash**, while writable globals must live in RAM. On boards with 8 MB PSRAM, the OS can hand every process slot a 64 KB direct PSRAM library window (`FK_LIBUNIT`).

**Without PSRAM, there are no 64 KB PSRAM library windows.** Every byte of RAM has to come out of the 520 KB internal SRAM! That simplifies shared libraries on Pico 2 and WeAct into **two clean flavors**:

| Library Flavor (No PSRAM) | Flash Store Kind | Code Copies | Where Writable Globals Live | Best Suited For |
|---|---|---|---|---|
| **1. App-Linked Library** *(default for unmarked & callback libs)* | Linked inside `FK_APP` | 1 per app that uses it | App's block in the **24 KB SRAM Cache Globals** region (`s_sram_cdata_storage`) | Fast, zero-trap libraries (`shp`, `shq`, `bigcpp` libs `bcsha`/`bclz`/`bcmath`, and app-callback libs like `cbk`) |
| **2. Globally Shared Fixed-VA** *(single copy!)* | `FK_LIBSHARE` (kind `5`) | **1 single copy globally** across all apps & slots | **Fixed virtual address (`0x61B01000+`)**, mapped **Copy-on-Write** per process via `libtlb_smmu` | **True single-copy sharing** on both ARM and RISC-V with `-fno-pic` (`shc`, `cppsh`); saves precious Flash in Pico 2's 1 MB store |

> **The core trick behind single-copy sharing without PSRAM (`FK_LIBSHARE`):** When a self-contained library carries the two-line `.unix_share` marker, the OS links it **once** into Flash XIP with its writable data relocated to a **fixed virtual address inside the 4 MB Soft-MMU library window** (`0x61B01000`–`0x61EFFFFF`, while page `0x61B00000` holds per-process `__unix_sys`). Every process executes those exact same Flash instructions natively at full XIP speed—but whenever those instructions read or write `0x61B01000`, the Software MMU intercepts the access and maps **Process A (ASID 1)** and **Process B (ASID 2)** to **completely separate physical 4 KB SRAM frames**, lazily copied from a read-only Flash template!

![End-to-end lifecycle of a single-copy shared library on no-PSRAM Pico 2 and WeAct](figures/shlib_guide/01_big_picture.svg){width=100%}

**Code:** `os_config.json`, `os_config-weact-rp2350.json`, `cmake/os-config.cmake` (`BOARD_PROFILE`, `PICO2_NO_PSRAM`); `tlb_smmu/include/tlb_smmu/posix.h` (`TLB_LIB_FIXED_BASE = 0x61B00000`, `TLB_LIB_FIXED_SIZE = 4 MB`, `TLB_MAP_LIB`); `tests/rp2350-unix-lite/main.cpp` (`flash_kind_t`, `s_sram_cdata_storage`, `cache_data_area()`).

---

# 2. Anatomy of a `.lib` File (Before It Reaches the Board)

On the microSD card's FAT32 Partition 1 (`RP2350DATA`), apps and libraries sit side by side using case-insensitive FAT32 long names (up to 63 characters):

- **Apps:** `name-arm.elf` (ARM Cortex-M33) or `name-riscv.elf` (Hazard3 RV32)
- **Libraries:** `name-arm.lib` or `name-riscv.lib`

## Partially Linked Relocatable ELF (`ET_REL`), Not a Linux `.so`

A `.lib` file is an unlinked relocatable ELF object (`ET_REL`), compiled with `-fno-pic` and partially linked with `-r` (`tests/rp2350-unix-mixt/elf-app.mk`):

- **No `crt0`, no `main()`:** Passive code and data called by apps or other libraries.
- **Full 32-bit reach without PIC/GOT/PLT:**
  - **ARM:** `-mcpu=cortex-m33 -mthumb -mfloat-abi=hard -mfpu=fpv5-sp-d16 -mlong-calls` (32-bit `R_ARM_ABS32` calls reach across Flash `0x10xxxxxx`, SRAM `0x20xxxxxx`, and VRAM `0x61xxxxxx`).
  - **RISC-V:** `-march=rv32imac_zicsr_zifencei_zba_zbb_zbs -mabi=ilp32 -mcmodel=medany -mno-relax -msmall-data-limit=0` (`auipc` pairs reach ±2 GB).
- **Section merging (`app_elf.ld` / `app_elf_eh.ld`):** Collapses C++ COMDAT/template sections into ≤64 sections for `scl::reloc`.
- **Clean exports (`--localize-symbols`):** Bundled `libunix` and `libgcc-app` symbols are demoted to *local* via `objcopy --localize-symbols=loc-<isa>.txt` (generated by `cmake/gen-lib-loc.py`), leaving only the library's own globals as exports (`T`/`D`/`B`) and unresolved dependencies (`U`, including `__unix_sys`) as imports.

## Opting Into Single-Copy Global Sharing (`.unix_share`)

To turn a self-contained library into a **single-copy `FK_LIBSHARE` unit**, add two lines in any source file of the library (as in `tests/rp2350-unix-mixt/libs/shared/shc.c` and `libs/libcppsh/src/widget.cpp`):

```c
__attribute__ ((section (".unix_share"), used))
static const char shc_share_marker[] = "unix-smmu-share-1";
```

Both `app_elf.ld` and `app_elf_eh.ld` preserve `.unix_share` via `KEEP(*(.unix_share))`. No compiler flag changes or ABI modifications are required.

**Code:** `tests/rp2350-unix-mixt/elf-app.mk`, `cmake/guest-apps.cmake`, `cmake/gen-lib-loc.py` (`--localize-symbols`); `tests/rp2350-unix-lite/apps/app_elf.ld`, `app_elf_eh.ld` (`KEEP(*(.unix_share))`); `tests/rp2350-unix-mixt/libs/shared/shc.c`, `libs/libcppsh/src/widget.cpp`.

---

# 3. Step 1: Discovery on the SPI0 microSD Card & Copying to Flash

When you run `exec shx-arm.elf` (or `exec -l alt2-arm.lib alt-arm.elf`), there is no manifest or `DT_NEEDED` list: the OS discovers libraries purely from **unresolved symbols**.

![Symbol-driven discovery on SPI0 microSD and copying to the Flash app store](figures/shlib_guide/02_sd_to_flash.svg){width=100%}

## 3.1 Cache Hit Fast Path (`cache_lookup`)

First, `proc_spawn_inner()` opens the `.elf` file on FAT32 as a streaming `fat_byte_source`, computes its size and CRC32, and checks `cache_lookup()`. If an up-to-date `FK_APP` entry already exists in the Flash App Store (1 MB on Pico 2 / 12 MB on WeAct) with matching OS build ID, `-l` key, and unchanged `.lib` CRCs (and is not currently running), `exec` skips scanning and linking completely and launches straight from Flash XIP!

**Code:** `tests/rp2350-unix-lite/main.cpp` — `proc_spawn()`, `proc_spawn_inner()`, `cache_lookup()`, `cache_start()`; `tests/rp2350-unix-lite/fat32.cpp` — `fat32_file_open()`, `fat32_file_chain()`, `fat32_file_read_at()`.

## 3.2 Lightweight Symbol Hash Scan (`lib_scan` & `lib_card_syms`)

On a cache miss, `cache_build()` borrows a temporary workspace from the SRAM pool (`tmp_mem`) and runs `lib_scan()`:

1. Collects every undefined global symbol of the app that is **not** provided by the OS or guest supervisor (`lib_os_has`). Native apps receive OS libm, `malloc`/`free`, C++ runtime, `__errno`, `__unix_exit`, and µOS++ APIs; Core 1 guests receive `arm_sup`/`rv_sup` exports and automatically pull in `m-arm.lib`/`m-riscv.lib` for math functions.
2. Lists all `*-arm.lib` (or `*-riscv.lib`) files in the FAT32 root directory, moving any `exec -l LIB` overrides to the front.
3. Calls `lib_card_syms()` on each candidate `.lib` via `fat_byte_source`—reading **only** the ELF header, `.unix_share` section check, global `.symtab`, and `.strtab`—to hash exported symbol names into compact 32-bit `sym_hash[]` arrays. Unused `.lib` files are never copied!

**Code:** `tests/rp2350-unix-lite/main.cpp` — `lib_scan()`, `elf_each_global()`, `lib_os_has()`, `guest_sup_resolve()`, `lib_list_cb()`, `lib_card_syms()`, `elf_has_section()`; `tests/rp2350-unix-lite/fat32.cpp` — `fat32_list_root()`.

## 3.3 BFS Closure & Copying to Flash (`libfile_get`)

Walking unresolved imports breadth-first (up to 15 libraries per app):

1. Only when a `.lib` file's precomputed hash matches a needed symbol does `libfile_get()` fetch or copy it into Flash as an **`FK_LIBFILE`** extent (keyed by `(name, size, CRC32)`, build-independent so raw `.lib` copies survive OS reflashes).
2. On a miss or modified file on SD, `libfile_get()` streams 512-byte FAT32 reads into a 4 KB SRAM staging sector, writes sectors to Flash (`flash_write_bytes`, parking Core 1 per sector), verifies CRC32 straight from Flash XIP, commits the directory atomically (`dir_add`), and prints:
   ```text
   copying shc-arm.lib to the app store (4 KB)
   ```
3. **Why this is crucial without PSRAM:** Once copied to `FK_LIBFILE`, the linker reads the raw `.lib` directly from Flash XIP via `loader::memory_byte_source`—consuming **zero bytes of the 520 KB SRAM** to hold the file!

**Code:** `tests/rp2350-unix-lite/main.cpp` — `libfile_get()`, `elf_defines()`, `pin_extent()`, `extent_alloc()`, `dir_add()`; `tests/rp2350-unix-lite/fat32.cpp` — `fat32_read_chunks()`.

---

# 4. Step 2: Dependency Graph & Two-Way Classification (No PSRAM)

After `lib_scan()` builds the directed import graph `dep[q][d]`, computes transitive reachability `reach[q][d]`, detects app-callback libraries (`app_dep[q]`, e.g., `cbk` → `cb`), collapses mutual cycles into atomic units (`unit[q]`), and checks `.unix_share` purity (`unit_share[u]`), **`cache_build()` applies the no-PSRAM rule** (`tests/rp2350-unix-lite/main.cpp`, lines 6565–6577):

```c
/* Without PSRAM there is no library window: a library is linked with the
 * app (its globals in the app's block), unless it is a fixed-VA shared
 * unit (.unix_share: data mapped per process from its flash template). */
if (!app_area_ok ())
  {
    s.napp = 0u;
    for (unsigned q = 0u; q < s.n; ++q)
      {
        if (!s.unit_share[s.unit[q]])
          s.shared[q] = false;
        if (!s.shared[q])
          s.napp++;
      }
  }
```

![Two-way library classification without PSRAM: App-linked vs Single-Copy Global FK_LIBSHARE](figures/shlib_guide/03_classification_graph.svg){width=100%}

That produces two clear paths:

1. **App-Linked inside `FK_APP` (`!unit_share[u]`):** Both app-callback libraries (`cbk`) *and* ordinary unmarked libraries (`shp`, `shq`, `myl1`, `myl2`, `prov`, `cons`, `bigcpp`'s `bcsha`/`bclz`/`bcmath`) are linked together with the app into its `FK_APP` Flash extent. Their globals sit in the app's block of the **24 KB SRAM Cache Globals** region—so they run at full native SRAM speed with **zero Soft-MMU traps**.
2. **Single-Copy Global `FK_LIBSHARE` (`unit_share[u] == true`):** Every unit whose members all carry `.unix_share`, import nothing from any app, and import only from other `.unix_share` units (such as `shc` and `cppsh`) is linked **once globally** in Flash and shared by **every** app and **every** process slot!

**Code:** `tests/rp2350-unix-lite/main.cpp` — `lib_scan()` (`dep[][]`, `reach[][]`, `app_dep[]`, `unit[]`, `uorder[]`, `unit_share[]`) and `cache_build()` (`!app_area_ok()` no-PSRAM downgrade of unmarked libraries to `s.shared[q] = false`).

---

# 5. Step 3: Streamed Linking Into Flash (`unit_get` & `cache_build`)

Because neither Pico 2 nor WeAct has PSRAM—and even SRAM has only 160 KB (ARM) / 128 KB (RISC-V) in the process pool—**SCL Patch 0007** (`measure_split_set_no_init` + `load_split_set_stream_no_init`) is what makes large apps and libraries (including the optional >300 KB `huge-arm.elf` stress fixture!) possible at all.

![Streamed linking pipeline and FK_LIBSHARE Flash extent layout on Pico 2 and WeAct](figures/shlib_guide/04_flash_extent_and_stream.svg){width=100%}

## 5.1 Linking One Global `FK_LIBSHARE` Unit (`unit_get`)

1. **Cache Lookup:** Computes `kcrc` over member `.lib` `(name, size, CRC)`, imported unit `(extent, generation)`, `"SHAR"` tag (`slot = 0`), ISA, and `g_build_id`. If already present in Flash—even from a prior boot or another app—returns immediately with zero Flash writes!
2. **Measure Pass (`measure_split_set_no_init`):** Reads `FK_LIBFILE` directly via XIP to get exact `code_bytes`, `data_bytes`, and `exidx_entries`.
3. **Fixed VA & Extent Allocation:**
   - Rounds `data_bytes` up to 4 KB (`share_bytes`) and calls `share_va_alloc()`, picking the lowest free page-aligned range inside the **4 MB fixed library window** starting at `kShareVaBase = 0x61B01000` (up to `0x61EFFFFF`; page `0x61B00000` is reserved for `__unix_sys`).
   - Allocates a 4 KB-aligned Flash extent in the 1 MB (`0x10300000`, Pico 2) or 12 MB (`0x10400000`, WeAct) store for Sector 0 (`flash_obj_hdr`), code sectors, export table sectors, and the page-aligned data template.
4. **Streamed Relocation (`load_split_set_stream_no_init`):**
   - **Code run address:** Permanent Flash XIP address (`app_store_base + extent + 0x1000`).
   - **Data run address:** Fixed virtual address `share_va` (e.g., `0x61B01000`), staged transiently in a temporary SRAM block (`tmp_mem`—no PSRAM window needed!) and written out as the read-only Flash template at `extent + data_off`.
   - **Symbol Lookup (`link_resolve`, SCL patch 0006 `ext_first = true`):**
     1. `__unix_sys` → **`0x61B00000` (`kShareSysVa`)** for `FK_LIBSHARE` (or `lib_hdr_t::sys` in the 24 KB SRAM cache block for app-linked libs).
     2. OS / guest supervisor exports (`os_resolve`).
     3. Previously linked `FK_LIBSHARE` units' **Flash XIP export tables**.
     4. Modules in the current group (app last).
   - Code and `.rodata` + sorted `.ARM.exidx` stream through a single **4 KB SRAM sector sink** straight into Flash (`flash_rp2350.cpp`), parking Core 1 in SRAM per sector (up to ~81 ms erase+program) and restoring QMI XIP cleanly after each sector.
   - Immediately after code, the export table (`{sym_hash, resolved_addr, name_off} × N` + names) streams through the same 4 KB sink.
5. **Power-Cut-Safe Directory Commit:** Writes Sector 0 (`flash_obj_hdr`) and the page-aligned data template, then commits the **alternate 16 KB directory copy** (superblock with all 4 sector CRCs written dead last).

**Code:** `tests/rp2350-unix-lite/main.cpp` — `unit_get()`, `share_va_alloc()`, `link_resolve()`, `unit_export_find()`, `flash_code_sink_write()`, `flash_txn_begin()`, `flash_write_bytes()`, `dir_add()`, `store_drop_cascade()`; `tlb_smmu/src/ports/flash_rp2350.cpp` (`mu_flash_run()`); `patches/SCL-shared-new/0007-reloc-streamed-split-set.patch` (`measure_split_set_no_init()`, `load_split_set_stream_no_init()`).

## 5.2 Linking the App (`cache_build`)

Next, `cache_build()` measures and streams the app plus any app-linked `.lib` files into an `FK_APP` Flash extent:

- Writable globals (`.data`, `.bss`, plus `lib_hdr_t` at offset 0 if libraries are used) are assigned a reserved block in the **24 KB SRAM Cache Globals** region (`s_sram_cdata_storage`, `flash_cache_globals_kb = 24`).
- Because no per-slot `FK_LIBUNIT` exists on no-PSRAM boards, **`bound` is always `false`**! Every cached `FK_APP` is stored with **`slot = 0` (global, usable from any process slot)**!

**Code:** `tests/rp2350-unix-lite/main.cpp` — `cache_build()`, `app_link_stream()`, `cache_data_area()`, `s_sram_cdata_storage`, `module_rt()`.

---

# 6. Step 4: Executing Many Apps With One Single Library Copy

Suppose **Process A (`cb-arm.elf`)** and **Process B (`shx-arm.elf`)** run **concurrently** on Pico 2 or WeAct. Both call `shc_sum()` / `shc_bump()` from the **exact same single `shc-arm.lib` extent in Flash** (`share_va = 0x61B01000`, `share_bytes = 4096`).

![Concurrent execution of cb-arm.elf and shx-arm.elf on one Flash copy of shc-arm.lib without PSRAM](figures/shlib_guide/05_single_copy_multi_app.svg){width=100%}

## 6.1 Launch & Virtual Mapping (`cache_setup` → `proc_launch` → `share_map_process`)

For each process independently:

1. **Pin & record metadata (`cache_setup`):** Copies the app's initial globals into its 24 KB SRAM cache block, records `{extent, generation}` of each `FK_LIBSHARE` unit in `p->shares[]` (so `share_busy()` protects it from eviction and `lib rm`), populates `p->lib_hdr->rt[]` with absolute fixed-VA `.init_array`/`.fini_array` pointers, and refcounts ARM `.ARM.exidx` ranges in `s_share_exidx[]`. **Zero bytes of `FK_LIBSHARE` data are copied yet!**
2. **Allocate private Soft-MMU space (`tlb_space_init`):** Assigns a unique 16-bit **ASID** (`ASID = 1` for Process A, `ASID = 2` for Process B). Its 2 KB L1, L2, and VMA tables will be pulled on demand from the **48-table (96 KB) SRAM page-table pool** (`g_l2_sram`).
3. **Map `share_va` Copy-on-Write (`share_map_process`):**
   ```c
   tlb_mmap_in (&p->space,
                (void*)(uintptr_t)h.share_va,         /* e.g. 0x61B01000 */
                h.share_bytes,                        /* e.g. 4096 bytes */
                TLB_PROT_RW,
                TLB_MAP_FIXED | TLB_MAP_PRIVATE | TLB_MAP_DIRECT | TLB_MAP_LIB,
                (const void*)(kAppStoreBase + e.extent + h.data_off), /* Flash template */
                0u);
   ```
   `TLB_MAP_LIB` is kernel-only: `tlb_vma.c` refuses any ordinary app `mmap()` overlapping `0x61B00000`–`0x61EFFFFF`.
4. **Map & Patch `__unix_sys` (`0x61B00000`):** Maps page `0x61B00000` (`kShareSysVa`) with `TLB_MAP_ANON | TLB_MAP_FIXED | TLB_MAP_PRIVATE | TLB_MAP_LIB` and writes that process's API table pointer (`&g_unix_api` for native, `guest_sup_word(GUEST_SUP_API_PTR)` for a Core 1 guest) using `tlb_write()`.

**Code:** `tests/rp2350-unix-lite/main.cpp` — `cache_setup()`, `proc_launch()`, `share_map_process()`, `share_ref_header()`, `guest_sup_word()`; `tlb_smmu/src/tlb_core.c` — `tlb_space_init()`, `tlb_write()`; `tlb_smmu/src/tlb_vma.c` — `tlb_mmap_in()`, `find_free_va_l()`.

## 6.2 Inside the Soft-MMU: Read, Write & Copy-on-Write Break

![Soft-MMU trap, SRAM page-table walk, and Copy-on-Write break without PSRAM](figures/shlib_guide/06_soft_mmu_trap_cow.svg){width=100%}

- **Instruction fetch & `.rodata`:** Direct QSPI Flash XIP (`0x103xxxxx` Pico 2 / `0x104xxxxx` WeAct) through the 16 KB XIP cache—**full native speed, zero traps**, shared byte-for-byte by Process A and Process B.
- **Process A reads `s_base` at `0x61B01000`:** Hardware MPU/PMP faults → Soft-TLB misses `(ASID=1, VPN=0x1B01)` → `tlb_touch_l()` allocates a 2 KB L2 table from `g_l2_sram[48]`, creates a PTE (`TLB_SRC_DIRECT | TLB_PTE_COW`), allocates a 4 KB SRAM frame (e.g., Frame `F6`) from `s_sram`, `memcpy`s the 4 KB Flash template (`s_base = 7`), inserts into Soft-TLB **read-only** (holding back write permission while `TLB_PTE_COW` is set), and emulates the load → Process A reads **`7`**.
- **Process B writes `s_base` at `0x61B01000` (`shc_bump()`):** `ASID = 2` misses Process A's entry, gets its own SRAM frame (`F11`) seeded from Flash (`7`), then on the store triggers the **CoW break**: clears `TLB_PTE_COW`, switches `src_kind` to `TLB_SRC_ANON`, sets `TLB_PTE_DIRTY`, upgrades Soft-TLB to `READ|WRITE`, and stores **`8`** into Frame `F11`.
- **Result:** Process A still reads **`7`** at `0x61B01000`; Process B reads **`8`** at the **exact same address `0x61B01000`**; the Flash template remains **`7`** untouched!
- **Under memory pressure (no PSRAM tier):** Clean `TLB_SRC_DIRECT` frames (Process A's `F6`) are dropped with zero I/O; dirty `TLB_SRC_ANON` frames (Process B's `F11`) evict directly to **SPI0 microSD Partition 2** (if present; otherwise stay resident inside the 56/48 SRAM arena frames).

**Code:** `tlb_smmu/src/tlb_mpu.c` & `tlb_pmp_rv.c` (`tlb_mpu_install()`); `tlb_smmu/src/tlb_core.c` — `tlb_touch_l()`, `tlb_lookup_l()`, `tlb_insert_l()`, `frame_alloc_l()`, `tlb_prepare_l()`; `tlb_smmu/src/tlb_emulate.c` (`tlb_fault_dispatch()`, `tlb_emulate_l()`); `tlb_smmu/src/tlb_emulate_rv.c` (`riscv_trap_exception_hook()`); `tlb_smmu/src/ports/rp2350_uos_smp.cpp` (`g_l2_sram`).

---

# 7. Constructors, C++ Exceptions & Core 1 Opposite-ISA Guests

- **Constructor / destructor order (`lib_hdr_t`):** Shared `FK_LIBSHARE` units run `.init_array` first (dependency order; pointers read cleanly through the process's `0x61B01000+` mapping while constructors execute in Flash XIP), then app-linked libs, then the app's `.init_array`. At exit, `atexit` + app `.fini_array` run first, followed by libraries' `.fini_array` in reverse.
- **Cross-library C++ exceptions:**
  - **ARM:** Sorted `.ARM.exidx` tables at the end of each Flash extent; `FK_LIBSHARE` code ranges are reference-counted in `s_share_exidx[]` (`share_exidx_ref` / `share_exidx_unref`) and listed in `lib_hdr_t::x[]` for `arm_sup`.
  - **RISC-V:** DWARF `.eh_frame` registered by `crtbegin-rv.o` via `__register_frame_info()` and automatically cleaned up on crash or `kill -9`.
- **Core 1 opposite-ISA guests (`rv_sup` / `arm_sup`):** On the ARM root, `rv_sup` lives at `0x2007C000` (8 KB SRAM) with its 34 KB C++ runtime `rv_sup_xip` placed at **`0x102F0000`** (fitting neatly below Pico 2's 1 MB app store at `0x10300000`). On the RISC-V root, `arm_sup` lives at `0x2007A000` (20 KB SRAM). When a guest executes a single-copy `FK_LIBSHARE` library, Core 1 runs its Flash XIP code directly and forwards any `0x61Bxxxxx` data trap as an `RV_RPC_VMEM_READ`/`WRITE` over the 1 KB mailbox (`0x2007F000`) to Core 0's `guest-proxy`—using the guest's exact `p->space` and its patched `__unix_sys` at `0x61B00000`.

**Code:** `tests/rp2350-unix-lite/main.cpp` — `lib_ctor_order()`, `elf_run_init()`, `elf_run_fini()`, `share_exidx_ref()`, `share_exidx_unref()`, `guest_proxy_func()`; `tests/rp2350-unix-mixt/shared/guest_bridge.h` (`lib_hdr_t`, `rv_bridge_t`); `tests/rp2350-unix-lite/rv_sup/rv_sup.c` (`rv_trap_handler()`, `rv_rpc()`, `rv_sup.ld` @ `0x102F0000`); `tests/rp2350-unix-mixt/arm_sup/arm_sup.c` (`arm_fault_handler()`, `arm_rpc()`).

---

# 8. Complete No-PSRAM Memory Map, Pinning & Teardown

![Complete no-PSRAM memory map for Pico 2 (4 MB), WeAct (16 MB), 520 KB SRAM, and 32 MB VRAM](figures/shlib_guide/07_memory_map_complete.svg){width=94%}

- **Cache hits across reboots:** Both Pico 2's 1 MB store (`0x10300000`) and WeAct's 12 MB store (`0x10400000`) sit above the ~1.0–1.3 MB kernel image and survive reboots and OpenOCD reflashes. Subsequent `exec`s verify SD CRCs and start immediately with zero relinking and zero Flash writes.
- **Pinning & eviction:** During `exec`, `s_pin[]` pins all active extents; while running, `share_busy()` prevents eviction or `lib rm` of any mapped `FK_LIBSHARE` unit, and `extent_running()` protects live `FK_APP` extents. When the 1 MB (Pico 2) or 12 MB (WeAct) store fills up, oldest idle entries are evicted in order: `FK_APP` → `FK_LIBFILE` → `FK_LIBSHARE` (via atomic `store_drop_cascade()`).
- **Clean exit:** `tlb_space_destroy(&p->space)` releases every private SRAM frame, returns all L1/L2/VMA tables to the 48-table SRAM pool, frees any SD swap slots, and flushes the ASID from both cores' Soft-TLBs; `share_unref_all(p)` drops `.ARM.exidx` refcounts. The single `FK_LIBSHARE` Flash copy stays ready for all other running and future apps.

**Code:** `tests/rp2350-unix-lite/main.cpp` — `cache_lookup()`, `share_busy()`, `extent_running()`, `cache_evict_one()`, `libfile_evict_one()`, `unit_evict_one()`, `store_drop_cascade()`, `elf_release()`, `share_unref_all()`; `tlb_smmu/src/tlb_core.c` (`tlb_space_destroy()`); `tests/rp2350-unix-lite/unix.ld` & `tests/rp2350-unix-mixt/root-rv/unix_rv.ld`.

---

# 9. Trade-Offs, Real Board Numbers & Shell Commands

| Property | App-Linked Library *(default, no PSRAM)* | Single-Copy Fixed-VA (`FK_LIBSHARE`, `.unix_share`) |
|---|---|---|
| **Flash code copies** | 1 per app (`FK_APP`) | **1 single copy globally** (saves Flash in Pico 2's 1 MB store!) |
| **Where globals live** | **24 KB SRAM Cache Globals** (`s_sram_cdata_storage`) | **4 MB fixed VRAM (`0x61B01000+`)**, CoW 4 KB SRAM frames |
| **Global access speed** | Full direct SRAM speed (**0 traps**) | ~2.12 µs native Soft-TLB hit (+ SPI0 SD swap if evicted; guest adds RPC) |
| **Supports app callbacks?** | **Yes** (`cbk` → `cb`) | No (auto-downgraded to app-linked) |
| **Best suited for** | Hot stateful libs (`shp`, `shq`, `bigcpp` libs `bcsha`/`bclz`/`bcmath`) | Cold / state-light shared libs (`shc`, `cppsh`, reusable utilities) |

**Measured board validation (Raspberry Pi Pico 2, 4 MB Flash, no PSRAM, SPI0 microSD with swap, 26 Dec 2026):**
- Boot self-test (28 December 2026, `--all` and the test apps, `brd.sh pico2`): **219 pass / 0 fail** on both ARM and RISC-V roots.
- `bigcpp` (app + 3 `.lib` libraries + 2 MB VMEM data): ARM native cold `exec` 17.20 s → cached `exec` **15.21 s** (most time is SPI0 SD swap for the 2 MB VMEM dataset; code linking/caching drops away completely on cache hit!).
- Useful shell commands: `exec shx-arm.elf`, `exec -l alt2-arm.lib alt-arm.elf`, `lib ls`, `lib rm shc-arm.lib`, `flash`, `free`.

**Code:** `tests/rp2350-unix-mixt/libs/shared/shc.c`, `libs/shx.c`, `libs/cb.c`, `libs/libcppsh/src/widget.cpp`, `tests/rp2350-unix-mixt/bigcpp/`; `tests/rp2350-unix-lite/main.cpp` (`lib ls`/`lib rm` & boot self-test); `tests/rp2350-unix-mixt/test-shell.py`.

---

# 10. Compiling & Running the Same Apps and Libraries on Native Linux

Every app and shared library in `/home/dan/Downloads/PICO2/mmu-pico2` must also **compile and execute natively on a standard Linux PC** (`tests/rp2350-unix-mixt/host/`). This catches compile errors, ABI bugs, and logic regressions in seconds before flashing Pico 2 or WeAct.

![One C/C++ source tree compiled for Pico 2 / WeAct (.elf/.lib) and native Linux (bin/.so)](figures/shlib_guide/08_host_linux_portability.svg){width=100%}

## 10.1 Portable `#ifdef __linux__` Pattern

```c
#ifdef __linux__
#include "../host/unix_host.h"   /* Maps libunix calls onto Linux POSIX/pthreads */
#else
#include "unix.h"                /* RP2350 libunix syscall table */
#endif

#ifndef __linux__
UNIX_APP_NEEDS (.stack = 8192, .heap = 512, .thread_stack = 8192);
#endif
```

- Library sources (`shc.c`, `shp.cpp`, `shq.cpp`, `cbk.c`, `cppsh`, `bcsha`/`bclz`/`bcmath`, `c1`/`c2`/`cpp3`) stay standard C/C++; `.unix_share` is harmlessly ignored by Linux `ld.so`.
- Target-specific assertions—like `shx.c` checking that `&s_base` lies inside `TLB_LIB_FIXED_BASE` (`0x61B00000`–`0x61EFFFFF`)—sit in tiny `#ifndef __linux__` guards while keeping every algorithmic check identical.

## 10.2 How No-PSRAM `.lib` Maps to Native Linux `.so`

| Feature | On Pico 2 / WeAct (No PSRAM) | On Native Linux (`host/Makefile`) |
|---|---|---|
| **Library build** | `-fno-pic -ffreestanding -r -T app_elf.ld` + `--localize-symbols` → `name-ISA.lib` | `gcc`/`g++ -O2 -fPIC -shared` → `build/host/lib/libname.so` |
| **App linking** | `exec` discovers `.lib` on SPI0 SD by unresolved symbols | Standard `-Lbuild/host/lib -Wl,-rpath,... -Wl,--no-as-needed -lshc` |
| **Single-copy code + private data** | Flash XIP `FK_LIBSHARE` + Soft-MMU CoW at `0x61B01000+` | Linux hardware MMU shares `.text` and maps `.data`/`.bss` private CoW |
| **App-callback (`cbk` → `cb`)** | Linked inside `cb`'s `FK_APP` extent | `cb` built with **`-rdynamic`** so `libcbk.so` resolves `app_cb`/`app_tag` |
| **Cycles & C++ EH** | Grouped by `lib_scan()`, `.ARM.exidx`/`.eh_frame` | Linked together (`-lc1 -lc2 -lcpp3`), `-fexceptions -frtti -fPIC -shared` |
| **`alt1`/`alt2` & `libc`** | `exec -l alt2-arm.lib`; `libc-ISA.lib` / `m-ISA.lib` | `-lalt1` (or `LD_PRELOAD`); host glibc & `-lm` |

## 10.3 Building & Running the Host Gate

```sh
make -C tests/rp2350-unix-mixt/host          # Builds build/host/bin/* and build/host/lib/*.so
make -C tests/rp2350-unix-mixt/host test     # Runs run_host_tests.py (44 passed / 0 failed)
./build/host/bin/shx                         # Directly runs against build/host/lib/libshc.so
./build/host/bin/cb                          # Directly runs against libcbk.so (-rdynamic) + libshc.so
./build/host/bin/bigcpp                      # C++ interpreter linked against libbc{sha,lz,math}.so
```

**Code:** `tests/rp2350-unix-mixt/host/unix_host.h` (`UNIX_APP_NEEDS`, `host_mmap()`); `tests/rp2350-unix-mixt/host/Makefile` (`.so` & host bin targets, `-rdynamic`, `HOST_RPATH`); `tests/rp2350-unix-mixt/host/run_host_tests.py`.
