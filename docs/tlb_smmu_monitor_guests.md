---
title: "Soft-MMU, OS Monitor & Cross-ISA Guests on Pico 2 / WeAct (No PSRAM)"
subtitle: "A concise plain-English guide to libtlb_smmu in 520 KB SRAM, dual-root SMP monitoring, SPI0 SD swap, and running ARM and RISC-V apps side by side"
date: "27 December 2026"
---

# 1. The Big Idea: Virtual Memory & Dual-ISA Without PSRAM

The `/home/dan/Downloads/PICO2/mmu-pico2` port brings the full **RP2350-UnixMixt** architecture to standard **no-PSRAM RP2350 boards** (`PICO2_NO_PSRAM=1`):

- **`pico2` (default, `os_config.json`):** Standard **Raspberry Pi Pico 2 (RP2350A)** — **4 MB Flash**, 1 MB app store (`0x10300000`), up to **3 concurrent processes**, defaults **8 KB stack / 4 KB heap / 2 KB 2nd-thread stack**, `uos_threads_per_proc = 1`.
- **`weact-rp2350` (`os_config-weact-rp2350.json`):** **WeAct RP2350B Core Board** — **16 MB Flash**, 12 MB app store (`0x10400000`, `flash_data_files = 1`), up to **5 concurrent processes**, defaults **12 KB stack / 6 KB heap / 3 KB 2nd-thread stack**, `uos_threads_per_proc = 2`.

Both boards share **520 KB internal SRAM**, **no external PSRAM**, **microSD over SPI0 (GPIO16–19, 12 MHz)**, **UART0 (GPIO0/1)**, and **LED GPIO25**. With no hardware MMU and no PSRAM:

1. **`libtlb_smmu` (Software MMU + Soft-TLB)** traps data accesses to a **32 MB virtual window** (`0x60000000`–`0x61FFFFFF`) using **96 KB of SRAM page tables** (`48 × 2 KB`), an elastic SRAM frame arena, and an optional **1 GB raw microSD swap partition**.
2. **The OS Monitor** boots as 2-core **µOS++ IIIe SMP** (ARM root or RISC-V root from one source file), provides hardware user-mode sandboxing (`exec -u`), and hot-switches Core 1's ISA via **`ARCHSEL`** whenever an opposite-ISA app starts.
3. **Guest Supervisors (`rv_sup` / `arm_sup`)** run opposite-ISA apps natively on Core 1 and forward syscalls, VRAM traps, and heap growth back to Core 0 over a **1 KB shared SRAM mailbox** (`0x2007F000`).

> *Scope note:* For how `.lib` shared libraries are discovered on the SPI0 SD card, streamed to Flash XIP, and shared as single-copy `FK_LIBSHARE` units in `0x61B00000`–`0x61EFFFFF`, see the companion guide **`docs/shared_libraries_explained.md`**.

**Code:** `os_config.json`, `os_config-weact-rp2350.json`, `cmake/os-config.cmake` (`BOARD_PROFILE`, `PICO2_NO_PSRAM`); `tlb_smmu/include/tlb_smmu/tlb_smmu.h` & `posix.h`; `tests/rp2350-unix-lite/main.cpp`; `tests/rp2350-unix-mixt/shared/guest_bridge.h`.

---

# 2. Software MMU & Soft-TLB in 520 KB SRAM (`libtlb_smmu`)

Without PSRAM, every page table and active frame must fit cleanly inside internal SRAM—shrinking the virtual window from 256 MB to a lean, rock-solid **32 MB per process**.

![Software MMU and Soft-TLB translation pipeline on no-PSRAM Pico 2 and WeAct](figures/smmu_guide/01_smmu_va_translation.svg){width=100%}

## 2.1 Hardware Trap Fence (Data Only, No Execution in VRAM)

Each core calls `tlb_mpu_install()` to block direct CPU access to `0x60000000`–`0x61FFFFFF`:

- **ARM Cortex-M33 (`tlb_mpu.c`):** Two overlapping MPU regions (`XN=1, AP=00`, ARMv8-M rule RLLLP) trigger a `MemManage` data fault on every load/store inside VRAM while `PRIVDEFENA` leaves Flash XIP and SRAM at full speed.
- **Hazard3 RISC-V (`tlb_pmp_rv.c`):** PMP NAPOT entry 0 + Hazard3's **`PMPCFGM0`** (`0xBD0`) traps both M-mode and U-mode loads/stores (`mcause` 5/7).

Instruction fetches in VRAM are never emulated: executable code always runs directly from Flash XIP.

**Code:** `tlb_smmu/src/tlb_mpu.c` (`tlb_mpu_install()`); `tlb_smmu/src/tlb_pmp_rv.c` (`tlb_mpu_install()`).

## 2.2 Per-Core ASID-Tagged Soft-TLB (32 Entries)

Each core holds a **16-set × 2-way (LRU) = 32-entry Software TLB** in SRAM, tagged with `(ASID << 16) | VPN`:

- **Zero context-switch flushes** (entries carry the 16-bit ASID).
- **Zero-IPI SMP shootdowns:** Both cores share SIO hardware spinlock 31 (`tlb_port_lock`); `tlb_shootdown_page_l()` clears matching entries on both cores directly under the lock.
- **Fast hit latency:** **~2.12 µs** native end-to-end (trap entry, Soft-TLB lookup, instruction emulation in `tlb_emulate.c` / `tlb_emulate_rv.c`, and return). ARM's `tlb_fault_m33.S` saves `s0–s31` lazily *only* when the faulting instruction is a VFP load/store (`0xECxx`/`0xEDxx`).

**Code:** `tlb_smmu/src/tlb_internal.h` (`tlb_entry_t`, `tlb_set_t`); `tlb_smmu/src/tlb_core.c` (`tlb_lookup_l()`, `tlb_insert_l()`, `tlb_shootdown_page_l()`); `tlb_smmu/src/tlb_fault_m33.S` (`tlb_memmanage_entry`); `tlb_smmu/src/tlb_emulate.c` (`tlb_fault_dispatch()`, `tlb_emulate_l()`); `tlb_smmu/src/tlb_emulate_rv.c` (`riscv_trap_exception_hook()`).

## 2.3 Lazy 2-Level Page Tables in SRAM (`g_l2_sram[48]`)

On a Soft-TLB miss, `tlb_touch_l()` walks a 2-level table pulled on demand from a **96 KB SRAM pool (`l2_tables = 48` × 2 KB)**:

- **32-bit VA split:** `0x60..0x61` (32 MB window) | **5-bit L1 index** (32 × 1 MB chunks) | **8-bit L2 index** (256 × 4 KB pages) | **12-bit offset**.
- **On-demand allocation:** A fresh `tlb_space_t` costs 16 B of SRAM; its 2 KB VMA table (85 VMAs), 2 KB L1 directory, and 2 KB L2 tables (256 × 8 B PTEs) are taken from the 48-table pool only when touched and returned immediately on `tlb_space_destroy()`.
- **32 MB Virtual Layout:**
  - `0x60000000`–`0x61AFFFFF` (**27 MB**): Private per-ASID auto `mmap()` / `sys_vmalloc` / WeAct `sys_flash_mmap`.
  - `0x61B00000`–`0x61EFFFFF` (**4 MB**): Fixed-VA Shared Library Data Window (`TLB_LIB_FIXED_BASE`, `TLB_MAP_LIB`).
  - `0x61F00000`–`0x61FFFFFF` (**1 MB**): **Global Named SHM (`ASID 0`)**—fallback when no private VMA matches, letting native ARM and guest RISC-V apps share lock-free rings seamlessly!

**Code:** `tlb_smmu/src/ports/rp2350_uos_smp.cpp` & `rp2350_uos_smp_rv.cpp` (`g_l2_sram[]`, `tlb_uos_smp_init()`); `tlb_smmu/src/tlb_core.c` (`tlb_touch_l()`, `tlb_pte_get_l()`, `tlb_table_alloc_l()`, `tlb_space_init()`, `tlb_space_destroy()`); `tlb_smmu/src/tlb_vma.c` (`tlb_vma_find_l()`, `tlb_mmap_in()`); `tlb_smmu/src/tlb_shm.c` (`tlb_shm_open()`).

---

# 3. Elastic SRAM Arena & Optional Single-Tier SPI0 microSD Swap

Without an 8 MB PSRAM chip, there is no fast PSRAM swap tier: the **unified SRAM arena** handles hot pages and process blocks, while dirty evictions go straight to **microSD Partition 2 over SPI0** (when present).

![Elastic SRAM arena and optional single-tier SPI0 microSD swap](figures/smmu_guide/02_arena_and_swap.svg){width=100%}

## 3.1 One Elastic SRAM Arena (`s_sram`)

Both `pico2` and `weact-rp2350` unify the Soft-MMU frames and the process pool into one SRAM arena: **224 KB on ARM (56 × 4 KB frames)** and **192 KB on RISC-V (48 × 4 KB frames)**:

- **Hard SMMU floor (`frames_min_kb = 64`):** The Soft-MMU always keeps at least **16 frames (64 KB)** that the process pool may never borrow.
- **Dynamic lending (`tlb_frames_lend`):** When idle, `libtlb_smmu` uses all **56 ARM / 48 RISC-V frames** as its VRAM cache. When apps run, the process pool borrows up to **160 KB (ARM) / 128 KB (RISC-V)** for descriptors, stacks, and heaps (evicting VRAM pages cleanly first) and returns frames immediately at exit.
- **SRAM neighbors (replacing PSRAM):** 96 KB SRAM page-table pool (`g_l2_sram[48]`), **24 KB SRAM Cache Globals** (`s_sram_cdata_storage` for cached `FK_APP` globals), and a **32 KB SRAM swap bitmap** (`g_swap_bitmap`, tracking up to 262,144 × 4 KB = 1 GB).

**Code:** `tlb_smmu/src/tlb_core.c` (`tlb_frames_lend()`, `tlb_frame_meta_t`); `tlb_smmu/src/ports/rp2350_uos_smp.cpp` & `rp2350_uos_smp_rv.cpp` (`g_l2_sram`, `g_swap_bitmap`); `tests/rp2350-unix-lite/main.cpp` (`s_sram`, `s_sram_cdata_storage`, `blk_alloc()`, `blk_free()`).

## 3.2 Clock Eviction & Optional SPI0 microSD Swap

When all unlent frames are full, `frame_alloc_l()` runs a second-chance clock sweep:

1. Skips `TLB_PTE_ACCESSED` frames (clearing the bit), then shoots down both cores' Soft-TLBs.
2. **Clean pages (`!TLB_PTE_DIRTY`):** Dropped immediately (**zero SD writes**).
3. **Dirty pages:** Written directly to **MBR Partition 2 (type `0x82`, up to 1 GB)** over **SPI0 GPIO16–19 at 12 MHz** (flashing the onboard GPIO25 LED; PIO 4-bit SDIO is disabled on Pico 2 wiring). `tlb_prepare_l()` releases the spinlock during slow SPI0 I/O so the other core stays responsive.
4. **Card-ready no-swap fallback:** If Partition 2 is absent on the SD card, `tlb_sd_init()` boots cleanly with **FAT32 only (no swap)**—small apps (`hello`, `quiet`, `shx`, `cb`) work inside the 56/48 SRAM frames, while big-data apps (`bigcpp` 2 MB VMEM, `mat` 1000×1000 solvers) simply require a swap partition (`scripts/format-sdcard.sh`).

**Code:** `tlb_smmu/src/tlb_core.c` (`frame_alloc_l()`, `tlb_prepare_l()`); `tlb_smmu/src/backends/backend_sdcard.cpp` (`tlb_sd_init()` — SPI0 GPIO16–19 @ 12 MHz, LED GPIO25); `scripts/format-sdcard.sh`.

---

# 4. The OS Monitor: Dual-Root SMP, User Mode & Core 1 ISA Switch

One codebase (`main.cpp`, switched by `ROOT_RV`) builds both ARM and RISC-V roots for both `pico2` and `weact-rp2350`.

![OS Monitor dual-root SMP, profile limits, user mode, and Core 1 ISA hot-switch](figures/smmu_guide/03_os_monitor_dual_root.svg){width=100%}

## 4.1 Unpinned Dual-Core SMP & Idle-Core Placement

- Normally both cores run the root ISA (`ARCHSEL = 0x0` ARM+ARM or `0x3` RV32+RV32) sharing one **µOS++ IIIe SMP** ready queue (`AFF=0+1`; IPIs via ARM SIO FIFO or RISC-V CLINT `msip`).
- Native app/worker threads get a **one-shot placement hint** toward an idle online core (immediately restored to `AFF=0+1`), so two spawned apps start on separate cores without ever pinning threads.
- **Process caps:** `max_procs = 3` on `pico2` (8/4/2 KB defaults) and `max_procs = 5` on `weact-rp2350` (12/6/3 KB defaults), with `memstat` learning actual stack/heap peaks at exit.
- **Flash-write parking:** Erasing/programming a 4 KB Flash sector parks Core 1 briefly in SRAM (`cpu_online(1, false)` for native SMP, or `sup_halt_req` for a guest supervisor).

**Code:** `tests/rp2350-unix-lite/main.cpp` (`ROOT_RV`, `proc_spawn()`, `proc_launch()`, `flash_txn_begin()`); `tlb_smmu/src/ports/rp2350_uos_smp.cpp` & `rp2350_uos_smp_rv.cpp` (`tlb_uos_smp_init()`, `tlb_uos_bind_thread()`, `tlb_uos_core1_park_request()`); `tlb_smmu/src/ports/flash_rp2350.cpp` (`mu_flash_run()`).

## 4.2 Hardware User-Mode Monitor (`exec -u`)

Launching a native app with **`exec -u`** (or `UNIX_NEEDS_USER`) enables hardware sandboxing (`user_mode.hpp`):

- **ARM:** `CONTROL.nPRIV = 1` + hardware `PSPLIM` + MPU allowing only app Flash R-X and that process's own SRAM blocks (no execute).
- **RISC-V:** U-mode + PMP entries `2..5` for process blocks + entry 7 hiding RP2350's hardwired ROM/peripheral entries `8..10`.
- **Dual-stack gate:** Syscalls cross a single verified `svc` / `ecall` in `user_gate`, switching from user stack (`usp`) to kernel stack (`kstack`). Illegal accesses terminate only the offending app.

**Code:** `tests/rp2350-unix-lite/user_mode.hpp` — `user_t`, `user_prepare()`, `user_mpu_load()`, `user_switch_in()`, `user_gate`, `tlb_port_user_access()`.

## 4.3 Dynamic Core 1 ISA Hot-Switch (`core1_enter_guest` / `core1_leave_guest`)

When the first opposite-ISA app runs:

1. `core1_enter_guest()` takes Core 1 offline (`cpu_online(1, false)`) and waits **up to 2 seconds** for Core 1 to finish any in-flight SPI0 SD-swap syscall and enter its idle thread (Core 0 keeps running all native apps).
2. Copies the guest supervisor to top-of-SRAM (`rv_sup` @ `0x2007C000` with its Flash C++ runtime `rv_sup_xip` at **`0x102F0000`**, or `arm_sup` @ `0x2007A000`), clears the 1 KB mailbox at `0x2007F000`, writes `ARCHSEL` (`0x2` or `0x1`), pulses `PSM_FRCE_OFF.PROC1` (`0x40018004` bit 24), and boots Core 1 via the 6-word SIO FIFO sequence.
3. Within ~1 ms, the supervisor writes `"RV32"` or `"ARM3"` into `sup_alive`. When the last guest exits, `core1_leave_guest()` parks Core 1, restores `ARCHSEL`, resets Core 1 into the native kernel, reinstalls its MPU/PMP fence, and calls `cpu_online(1, true)`.

**Code:** `tests/rp2350-unix-lite/main.cpp` — `core1_enter_guest()`, `core1_leave_guest()`; `tests/rp2350-unix-lite/rv_sup/rv_sup.ld` (`rv_sup_xip` @ `0x102F0000`).

---

# 5. Cross-ISA Guest Execution & the 1 KB SRAM Mailbox

Core 1's supervisor and Core 0's **`guest-proxy`** thread communicate through **`rv_bridge_t`** (1 KB at `0x2007F000`, `guest_bridge.h`), identical in layout on both little-endian ILP32 CPUs.

![Cross-ISA guest execution through the 1 KB shared SRAM mailbox](figures/smmu_guide/04_guest_mailbox_rpc.svg){width=100%}

## 5.1 Core 1 Supervisors (`rv_sup` & `arm_sup`) & Core 0 Proxy

| Supervisor | Root OS | SRAM Slot | Flash Companion | Concurrent Guest Tasks |
|---|---|---|---|---|
| **`rv_sup`** (`rv_sup.c`) | ARM root | 8 KB @ `0x2007C000` | `rv_sup_xip` (37 KB @ `0x102F0000`) | **3** (`pico2`) / **5** (`weact-rp2350`) |
| **`arm_sup`** (`arm_sup.c`) | RISC-V root | 20 KB @ `0x2007A000` | *(all in SRAM)* | **3** (`pico2`) / **5** (`weact-rp2350`) |

- **Cooperative task scheduler:** Each guest task runs its Flash XIP code natively on Core 1 with its own SRAM stack, heap, `.init_array`/`.fini_array`, and C++ unwind tables. An unhandled fault aborts *only* that task (`exit_code = -99`, recording `bad_mcause`/`bad_va`).
- **Synchronous mailbox RPC (`rpc_req_seq` / `rpc_ack_seq`):**
  - Core 1 catches `0x60000000`–`0x61FFFFFF` traps locally and forwards `RV_RPC_VMEM_READ/WRITE/AMO/LR/SC` (plus `MMAP`/`SHM_OPEN` at `0x61F00000`) to Core 0's `guest-proxy` (up to 16 RPCs per burst), which executes them inside the guest's `p->space` via `libtlb_smmu`.
  - `RV_RPC_HEAP_GROW` grows a guest's heap by up to 4 extra regions from the **SRAM pool** (no PSRAM heap fallback).
  - `RV_RPC_CALL` forwards PTY, pipe, and SPI0 FAT32 syscalls (returning `-U_EAGAIN` instead of blocking Core 1's scheduler).
  - While spinning for `rpc_ack_seq`, Core 1 also polls `sup_halt_req` so Flash writes on Core 0 can safely park Core 1 in SRAM mid-RPC!
- **Note on mixed native + guest CPU sharing:** While a guest runs, all native µOS++ threads and `guest-proxy` share Core 0—so heavy native compute slows guest RPC throughput until the native task yields or finishes.

**Code:** `tests/rp2350-unix-mixt/shared/guest_bridge.h` & `tests/rp2350-unix-lite/rv_sup/rv_bridge.h` (`rv_bridge_t`, `rv_task_slot_t`, `RV_RPC_*`); `tests/rp2350-unix-lite/rv_sup/rv_sup.c` (`rv_sup_main()`, `rv_trap_handler()`, `rv_abort_task()`, `rv_rpc()`, `rv_heap_grow()`); `tests/rp2350-unix-mixt/arm_sup/arm_sup.c` (`arm_sup_main()`, `arm_fault_handler()`, `arm_mpu_install()`, `arm_rpc()`, `arm_heap_grow()`); `tests/rp2350-unix-lite/main.cpp` (`guest_proxy_func()`).

---

# 6. Compiling & Running OS Apps Natively on Linux (`host/unix_host.h`)

Every portable app in `mmu-pico2` also builds with your host `gcc`/`g++` and executes directly on **native Linux**—validating logic, threads, multi-process SHM, and C++ behavior in seconds before flashing Pico 2 or WeAct. *(See Section 10 of **`docs/shared_libraries_explained.md`** for `.lib` → `.so` shared library details.)*

![Mapping RP2350 libunix syscalls onto native Linux POSIX APIs via host/unix_host.h](figures/smmu_guide/05_linux_host_shim.svg){width=100%}

## 6.1 How `host/unix_host.h` Maps the OS Surface onto Linux

| RP2350-UnixMixt API | On Pico 2 / WeAct (No PSRAM) | On Native Linux (`host/unix_host.h`) |
|---|---|---|
| `mmap()` / `munmap()` | `libtlb_smmu` 32 MB trap window (`0x60000000+`) | `host_mmap()`: drops `MAP_FIXED` as a hint, adds `MAP_PRIVATE` when anonymous |
| `sys_vmalloc()` / `sys_vread()` / `sys_vwrite()` | Guarded VRAM allocation + Soft-MMU copy | Standard `malloc()` / `free()` and `memcpy()` |
| `sys_shm_open()` / `close()` / `unlink()` | Global ASID 0 SHM (`0x61F00000`, cross-ISA) | POSIX `shm_open("/unixmixt_...")` + `ftruncate()` + `mmap(MAP_SHARED)` in `/dev/shm` |
| `sys_thread_create()` / `sys_thread_join()` | µOS++ IIIe SMP thread on Core 0/1 | `pthread_create()` / `pthread_join()` (up to 8 threads) |
| `sys_atomic_add()` | ARM `LDREX`/`STREX` or RV32 `AMO` | `__atomic_fetch_add(..., __ATOMIC_SEQ_CST)` |
| `sys_should_stop()` / `sys_getc_nonblock()` | Shell `kill`/Ctrl-C & PTY input ring | `SIGINT`/`SIGTERM` handler + `select()` / non-canonical `termios` |
| `sys_write_file()` / `sys_read_file()` | FAT32 on SPI0 microSD | Translates 8.3 names (`"HELLO   LOG"` → `HELLO.LOG`) in current directory |
| `sys_flash_map()` / `sys_flash_mmap[_rw]()` | WeAct 12 MB Flash data files (`flash put`) | Reads ordinary file from current directory into `malloc` or `mmap` (`mprotect` RO) |
| `UNIX_APP_NEEDS(...)` / `sys_getasid()` | `.unix_needs` ELF section / 16-bit ASID | Empty macro / returns `1` |

## 6.2 Running the Host Gate vs. Board Tests

```sh
make -C tests/rp2350-unix-mixt/host          # Compiles binaries -> build/host/bin/, libs -> build/host/lib/
make -C tests/rp2350-unix-mixt/host test     # Runs run_host_tests.py (44 passed / 0 failed)
```

> **Portability gate vs. real hardware:** `unix_host.h` is a thin POSIX shim, **not** an RP2350 emulator. It verifies compilation, algorithms, multi-process `/dev/shm` IPC (`shm_cpp`, `tsnd`/`trcv`), 1000×1000 solvers, `huge`, and `.so` libraries in seconds—while SRAM page tables, SPI0 microSD swap, 1/12 MB Flash XIP streaming, `exec -u` MPU/PMP isolation, and Core 1 `ARCHSEL` guest switching are verified on hardware via `./shell.sh --board pico2|weact-rp2350 --root arm|riscv --test`.

**Code:** `tests/rp2350-unix-mixt/host/unix_host.h` (`host_mmap()`, `sys_vmalloc()`, `sys_vread()`, `sys_vwrite()`, `sys_shm_open()`, `sys_thread_create()`, `sys_atomic_add()`, `sys_should_stop()`, `sys_write_file()`, `sys_flash_map()`, `sys_flash_mmap()`, `sys_flash_mmap_rw()`); `tests/rp2350-unix-mixt/host/Makefile`, `run_host_tests.py`.
