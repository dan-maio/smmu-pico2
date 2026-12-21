---
title: "Pico 2 / WeAct RP2350 no-PSRAM port: code-VMEM, overlays and streamed relocation"
subtitle: "How it is built, flashed and tested: xpm tools, µOS++ IIIe SMP, CMake profiles, code-VMEM arena, Level-2A overlays and the Flash app store"
date: "21 December 2026"
---

> **Board profiles note:** This tree builds two no-PSRAM profiles from the same source and the selected JSON: **`pico2`** (default; standard Raspberry Pi Pico 2, RP2350A, 520 KB SRAM, 4 MB QSPI Flash, UART0 GPIO0/1, LED GPIO25, `os_config.json`) and **`weact-rp2350`** (WeAct RP2350B, 520 KB SRAM, 16 MB QSPI Flash, UART0 GPIO0/1, LED GPIO25, `os_config-weact-rp2350.json`). Both use microSD on **SPI0 GPIO16-19 (12 MHz)**; PSRAM-dependent features (PSRAM app area, PSRAM fast swap tier, PSRAM heap, PSRAM library windows) are **disabled** by `PICO2_NO_PSRAM=1`. Both profiles enable the **streamed flash app cache** (`flash_app_cache=1`, SCL patch 0007; code/exports in flash XIP, globals in the 24 KB SRAM cache-globals region) and the **FK_LIBFILE `.lib` cache**; `weact-rp2350` also enables **flash data files** (`flash put`, `sys_flash_map`/`mmap`) in its 12 MB app store at `0x10400000`, while `pico2` keeps data files disabled and uses its 1 MB app store at `0x10300000` for app/unit/libfile entries. Both have a **32 MB VRAM window** with **48 SRAM 2 KB page tables (96 KB)**, SHM at `0x61F00000` (1 MB) and the 4 MB fixed shared-library data window at `0x61B00000`–`0x61EFFFFF`. Both share one SRAM arena between TLB frames and the process pool with a 64 KB TLB floor (`frames_min_kb=64`), and both enable a **64 KB SRAM code-VMEM arena** (`code_arena_kb=64`, carved from the top of the same `s_sram` storage; `UNIX_CODE_PAGED` apps page in from Flash app-store extents). Unless stated otherwise, numbers below are the `pico2` profile: `max_procs = 3`, defaults 8 KB main stack / 4 KB heap / 2 KB thread stack, SRAM configured pools 160 KB ARM / 128 KB RISC-V (effective 96/64 KB with the 64 KB code arena), usable TLB/pool arena 160 KB ARM / 128 KB RISC-V (40 / 32 × 4 KB frames when the pool is empty) plus the 64 KB SRAM code arena carved from the same 224/192 KB s_sram storage, 58 seeded files. The `weact-rp2350` profile has `max_procs = 5`, defaults 12/6/3 KB, `uos_threads_per_proc = 2`, SRAM configured pools 160 KB ARM / 120 KB RISC-V (effective 96/56 KB with the 64 KB code arena), usable TLB/pool arena 160 KB ARM / 120 KB RISC-V (40 / 30 × 4 KB frames when the pool is empty) plus the 64 KB SRAM code arena carved from the same 224/184 KB s_sram storage, 16 MB Flash, and a 12 MB app store at `0x10400000`; 58 seeded files. Default 58-seed image ends: `pico2` ARM `0x100f17a8`, RISC-V `0x10103f18`; `weact-rp2350` ARM `0x100f250c`, RISC-V `0x10104bd8`; the workspace all-ten-fixture (68-seeded-file) build ends at `0x10138ed4` (pico2 ARM) / `0x1014b738` (pico2 RISC-V); `rv_sup_xip` is in a 64 KB slot at `0x102F0000`. See [`README-PICO2.md`](README-PICO2.md) for the full profile summary. Build with `cmake --preset weact-arm` / `weact-riscv` or `./shell.sh --board weact-rp2350 --root arm|riscv`.


# Pico 2 (no PSRAM, 4 MB Flash) port

This copy is adapted for a standard Raspberry Pi Pico 2 (RP2350A, 4 MB
Flash, no PSRAM, microSD on SPI0 GPIO16-19). See [`README-PICO2.md`](README-PICO2.md)
for the port details, wiring, build/flash commands, memory limits and
changed files. The documentation below is updated for this Pico 2 target;
upstream PSRAM-only design notes are marked where they remain for reference.

---


# 1. What this is

`micro-os-tlb-smmu-elf-opt` is the branch of `micro-os-tlb-smmu-elf` for
variable-size process slots, `.ELF` apps and shared libraries, now updated
with the PSRAM code-VMEM/overlay tree (`micro-os-tlb-smmu-code-reloc-dyn`) for the Pico 2 / WeAct no-PSRAM targets. On this
standard Raspberry Pi Pico 2 port there is **no PSRAM** and **4 MB of QSPI
Flash**: the upstream PSRAM app area, PSRAM swap tier, PSRAM heap and
PSRAM library windows are disabled (`PICO2_NO_PSRAM=1`), but the **streamed
flash app cache** (SCL patch 0007, code in flash XIP, globals in 24 KB SRAM
cache) and `.unix_share` fixed-VA shared libraries work without PSRAM.
The port also includes the **code-VMEM demand-paging implementation**
(`tlb_smmu/code_vmem.c` + host test `tests/code-vmem`, `UNIX_CODE_PAGED`
Flash-backed paged apps, ARM/RISC-V fault hooks, LRU eviction and guest
`RV_RPC_CODE_FAULT`) adapted to a **64 KB SRAM executable arena** (Flash
extent backing, no PSRAM; see README-PICO2.md and §6.6). **Level-2A
explicit overlays** (`UNIX_CODE_OVERLAY`, `.overlay_pages`,
`sys_overlay_load`, guest RPC 31, store format v5) let a paged app reserve a
fixed overlay window and swap in page-separated read-only overlay images,
so its total logical code can exceed the 16-page arena. A plain-English
guide to how normal large programs, the paged mode and overlays work is in
[`docs/code_vmem_plain_english.md`](docs/code_vmem_plain_english.md).
The VRAM window is **32 MB** (`0x60000000`–`0x61FFFFFF`, with SHM at
`0x61F00000`–`0x61FFFFFF` and the 4 MB fixed shared-library window at
`0x61B00000`–`0x61EFFFFF`) with 48 SRAM 2 KB tables (96 KB), a shared SRAM
arena of 160 KB ARM / 128 KB RISC-V with a 64 KB TLB floor (40 / 32 frames
when the pool is empty) and a **1 GB microSD cold-swap partition** (optional).
Up to **3 apps** run at once (`max_procs = 3`, `guest_max_tasks = 3`), each
taking what it needs (globals, heap and stacks; code in its flash extent)
from an **SRAM pool** (160 KB on ARM, 128 KB on RISC-V); an app may declare
its needs with `UNIX_APP_NEEDS` (`docs/new_app.md` §13.1). **Shared libraries** (`.lib` files
found by symbol at `exec`, `docs/libraries.md`) work without PSRAM: the
app and its needed libraries are streamed into a flash extent (cached app
globals live in the 24 KB SRAM region), or into one SRAM pool block on
fallback/`UNIX_CODE_IN_SRAM`; `.unix_share` libraries map fixed VAs in the
4 MB shared-library data window. The **µOS++ API** for native ARM apps and
the build settings in **`os_config.json`** (Section 6.6) are also available.
The `pico2` 1 MB flash app store at `0x10300000` holds the streamed app
cache, `.lib` cache and shared units with data files disabled; `weact-rp2350`
uses a 12 MB store at `0x10400000` with data files enabled. The flash-safe
writer remains in the tree for store operations and diagnostics.
**Every app is an `.ELF`**: an ELF relocatable object, a normal C or C++
program with `main (argc, argv)` and `printf` (libunix), placed and linked
at `exec` by SCL's `scl::reloc`. ARM and RISC-V apps run on both roots:
natively when the app is of the root's ISA, else as a guest on Core 1. C++
apps of both ISAs (globals, `new`/`delete`, exceptions, RTTI) run on both
roots: the C++ runtime is in each root's kernel for native apps, in
`arm_sup` for ARM guests and in `rv_sup` for RISC-V guests
(`docs/cpp_apps_design.md`, `docs/elf_combinations.md`). The shared-library
fixtures and test apps from `tests/rp2350-unix-mixt/libs` are built for
both ISAs by CMake.
It is a self-contained, portable copy of **RP2350-UnixMixt**, the OS of
`mmu/tlb_smmu/tests/rp2350-unix-mixt` in the original tree. It runs on µOS++ IIIe SMP with
the software MMU library `libtlb_smmu`, and is built with CMake. One set of
sources gives two firmware images, called *roots*:

| Root   | CMake preset | Kernel cores  | Core 1 for apps of the other ISA  | Image |
|--------|--------------|---------------|-----------------------------------|-------|
| ARM    | `arm`        | 2x Cortex-M33 | Hazard3, for RISC-V apps (`rv_sup`) | `build/arm/rp2350-unix-lite.elf` |
| RISC-V | `riscv`      | 2x Hazard3    | Cortex-M33, for Arm apps (`arm_sup`) | `build/riscv/rp2350-unix-mixt-rv.elf` |

Each image always carries the guest supervisor for the other ISA. It also
carries the seeded test files, which it writes to the SD card at every boot.
The default `APPS=all` seeds 58 files (Section 7.7):
- 14 built-in apps: `hello`, `vmem`, `smp`, `prod`, `cons`, `quiet`, `case`
  for both ISAs;
- `mat-arm.elf` and `mat-riscv.elf` (1000x1000 solvers; 16 KB stack), plus
  the portable C `smp_mat_clean_arm.elf` / `smp_mat_clean_rv.elf` and C++
  `smp_mat_cpp_arm.elf` / `smp_mat_cpp_rv.elf` (N=1000, B=40 two-thread
  parallel block solvers; 8 KB stack + 8 KB worker stack);
- 14 shared-library test apps: `sa`, `sb`, `sh-cppsh`, `cb`,
  `myl-fmif-myl1-myl2`, `pc-prov-cons` for both ISAs;
- 22 `.lib` fixtures: `shp`, `shq`, `shc`, `cppsh`, `cbk`, `fmif`, `myl1`,
  `myl2`, `prov`, `cons`, `m` for both ISAs.
Use `--apps` to seed a smaller set, or `--app FILE` to add your own app or
library (`tests/rp2350-unix-mixt/`, `docs/new_app.md`).

**Tested on the board:** all four images (`pico2` ARM/RISC-V and
`weact-rp2350` ARM/RISC-V) build, flash and boot on a WeAct RP2350B
(16 MB flash); `mux.py --test` passes 19/19 and `test-shell.py` 46/46 for
every profile/root. The `pico2` profile was exercised on the same board
(RP2350 UART/SD pins and the first 4 MB flash layout match); a standard
4 MB Pico 2 board was also tested with `code_arena_kb = 64` (ARM and
RISC-V roots: `codetest`, native/guest paged and overlay fixtures, cached
reuse, LRU eviction/refill, paged kill cleanup and `flash check` CRC OK;
`test-shell.py` 54/54 with the ten paged + overlay fixtures). The RISC-V no-PSRAM
`.data.amo` AMO copy fix is included. The Linux host gate is 42/42.

The four steps, each described below:

```
 1. xpm install            compilers + OpenOCD      -> xpacks/.bin/
 2. scripts/clone-deps.sh  µOS++ IIIe SMP (git)     -> build/xpacks/@micro-os-plus/
    (+ patches)            cpu_online(), wake placement, PSRAM fixes, on branch tlb-smmu-local
 3. cmake --preset <root>  configure + build        -> build/<root>/*.elf
 4. ./shell.sh --root <root> [--mux]   build, flash with OpenOCD, open the terminal
```

`./shell.sh` does steps 1 to 3 by itself when something is missing. Nothing
in the project depends on a path of one machine: everything is relative to
this folder.

# 2. What you need on the PC

| Tool | Used for |
|---|---|
| `xpm` (Node.js package manager for xPacks), 0.23.2 or newer | installing the compilers and OpenOCD (Section 3) |
| `git` | cloning µOS++ (Section 4) |
| `cmake` ≥ 3.25, `ninja` | building (Section 6) |
| `python3` | `cmake/seed-apps.py`, and the host tools `mux.py`, `xfer.py`, `term.py` |
| a CMSIS-DAP probe (Raspberry Pi Debug Probe `2e8a:000c` or XV-Link `0416:5951`) on the board's SWD and UART0 | flashing, and the serial terminal |

The compilers and OpenOCD are **not** taken from the system: xpm installs
them (Section 3).

**The SD card** needs two partitions: partition 1 FAT32 (the files and the
apps), partition 2 raw swap (1 GB). Prepare a blank card once, on Linux,
with the card in a USB reader:

```sh
lsblk                                        # find the card, e.g. /dev/sdX
sudo scripts/format-sdcard.sh /dev/sdX 1024  # ALL DATA ON IT IS ERASED
```

The script refuses a device that is not removable or has a partition
mounted, and asks you to type `YES`. Then it writes the MBR (4 MiB
aligned), formats partition 1 as FAT32 (label `RP2350DATA`, 32 KB
clusters), and makes partition 2 the swap area (1024 MiB by default; 16 to
1024). Partition 2 is optional on this port: without it the OS boots with
no swap and is limited to the arena's resident SRAM frames. The swap allocator reserves
the last 256 KB of the partition, so a 1,024 MiB partition gives 262,080
slots (the `free` total shows 1023 MiB). The board finds both
partitions from the MBR at boot. It needs `wipefs`, `sfdisk`, `mkfs.vfat`
and `partprobe`.

# 3. The tools, with xpm

## 3.1 What xpm does here

xPacks are binary tool packages: GCC, OpenOCD, QEMU, CMake and others. `xpm`
installs them by version, the way `npm` installs JavaScript packages:
- **`package.json`** lists the versions a project needs;
- **`xpm install`** makes them available inside the project.

`package.json` pins the three tools both roots need:

```json
"xpack": {
  "minimumXpmRequired": "0.23.2",
  "devDependencies": {
    "@xpack-dev-tools/arm-none-eabi-gcc": "15.2.1-1.1.1",
    "@xpack-dev-tools/riscv-none-elf-gcc": "15.2.0-1.1",
    "@xpack-dev-tools/openocd": "0.12.0-7.1"
  }
}
```

| Tool | Why |
|---|---|
| Arm GCC `15.2.1-1.1.1` | the ARM root, and the Arm apps and `arm_sup` of the RISC-V root |
| RISC-V GCC `15.2.0-1.1` | the RISC-V root, and the RISC-V apps and `rv_sup` of the ARM root |
| OpenOCD `0.12.0-7.1` | flashing; it has the RP2350 target (`target/rp2350.cfg`) |

Each root needs **both** compilers: it also builds the apps of the other ISA.

## 3.2 Installing

```sh
cd /home/dan/Downloads/PICO2/mmu-pico2
xpm install
```

`xpm install` works in two places:
1. **The global store `~/.local/xPacks/`.** It downloads each tool version
   that is not there yet. A version already there, for example installed for
   another project, is reused and not downloaded again.
2. **The project.** It links each tool into `xpacks/@xpack-dev-tools/<tool>`,
   and every executable into **`xpacks/.bin/`**:

```
xpacks/.bin/arm-none-eabi-gcc   -> ../@xpack-dev-tools/arm-none-eabi-gcc/.content/bin/arm-none-eabi-gcc
xpacks/.bin/riscv-none-elf-gcc  -> ../@xpack-dev-tools/riscv-none-elf-gcc/.content/bin/riscv-none-elf-gcc
xpacks/.bin/openocd             -> ../@xpack-dev-tools/openocd/.content/bin/openocd
```

`xpacks/` is in `.gitignore`: each machine creates it with `xpm install`.

## 3.3 Who uses `xpacks/.bin`

- **`CMakePresets.json`** puts `${sourceDir}/xpacks/.bin` first in `PATH`, so
  the toolchain files find `arm-none-eabi-gcc` / `riscv-none-elf-gcc` there.
  CMake stores the full path of the compiler it found.
- **`CMakeLists.txt`** stops configuring if that compiler is not in
  `xpacks/.bin`, so a system compiler is never used by mistake.
- **`cmake/guest-apps.cmake`** finds the compilers for the apps
  (`ARM_GCC`, `RV_GCC` and the two `objcopy`) only in `xpacks/.bin`.
- **`shell.sh`** puts `xpacks/.bin` first in `PATH`, runs `xpm install` if
  one of the three tools is missing there, and flashes with
  `xpacks/.bin/openocd`. `OPENOCD=<file>` overrides it.

## 3.4 Changing a tool version

1. Edit the version in `package.json`.
2. Run `xpm install` again.
3. Start the builds from scratch, so CMake takes the new compiler:

```sh
cmake --fresh --preset arm
cmake --fresh --preset riscv
```

To rebuild the links from nothing, run `rm -rf xpacks && xpm install`. This
deletes only the links; the global store keeps the tools.

# 4. Cloning µOS++ IIIe SMP

## 4.1 The procedure: `scripts/clone-deps.sh`

```sh
scripts/clone-deps.sh            # default folder: build
```

It clones **only the packages the two roots use**, from
`https://github.com/dan-maio`. They go into `build/xpacks/@micro-os-plus/`:

| Package (git repository) | Branch | Gives (CMake INTERFACE target) | Used by |
|---|---|---|---|
| `micro-os-plus-iii` | `smp-2026-11-27` | `micro-os-plus::iii`: the kernel; plus the board files in its `tests/platforms/` | both roots |
| `micro-os-plus-iii-cortexm` | `smp` | `micro-os-plus::cortexm-rp2350`: the Cortex-M33 port, RP2350 variant | ARM root |
| `micro-os-plus-iii-devices-rp2xxx` | `smp` | `micro-os-plus::soc-rp2350`: the RP2350 CMSIS device headers, `system_rp2350.c` | ARM root |
| `micro-os-plus-iii-riscv` | `smp` | `micro-os-plus::riscv`: the RISC-V port | RISC-V root |

The `build/xpacks/@micro-os-plus/<package>` folder layout is the one that
`xpm run link-deps` creates in the µOS++ tests. Each package keeps its own
`CMakeLists.txt`, and the project uses it as it is (Section 6.2).

## 4.2 Details

- **Real clones:** these are full git clones of their branches, so
  `git log`, `git diff` and `git pull` work in them.
- **Re-running:** running the script again is safe. A package already cloned
  is left alone, and the patches are not applied twice (Section 5).
- **Other branches or a mirror:** set them from the environment:

```sh
UOS_GIT_BASE=https://github.com/dan-maio \
UOS_KERNEL_BRANCH=smp-2026-11-27 UOS_CORTEXM_BRANCH=smp \
UOS_RISCV_BRANCH=smp UOS_RP2XXX_BRANCH=smp  scripts/clone-deps.sh
```

- **Starting over:** `rm -rf build/xpacks`, then run the script again. The
  build folders `build/arm` and `build/riscv` can stay.

# 5. Patching the kernel

## 5.1 The six patches

`main.cpp` needs two kernel changes that are not on the dan-maio branch, and
the platforms' PSRAM and Core 1 launch code get three fixes, and a mutex
built before the scheduler starts takes no kernel lock. They are kept as
`git format-patch` files in `patches/micro-os-plus-iii/`:

| Patch | Files | What it does |
|---|---|---|
| `0001-rtos-SMP-CPU-hot-plug-scheduler-cpu_online.patch` | `include/cmsis-plus/rtos/os-sched.h`, `src/rtos/os-core.cpp`, `src/rtos/os-thread.cpp` | `scheduler::cpu_online (cpu, false/true)` takes a CPU out of thread scheduling and brings it back, without touching any thread's affinity. An offline CPU runs only its idle thread. `cpu_online (cpu)` reads the state. |
| `0002-rtos-SMP-wake-placement-a-woken-thread-goes-to-an-id.patch` | `src/rtos/os-thread.cpp` | In `thread::resume()`, a woken thread is offered first to another online CPU that is idle (an IPI to it). Without this, every woken thread lands on the CPU that runs the clock. |
| `0003-pico2-psram-no-on-a-volatile-loop-counter-C-20-Wvola.patch` | `tests/platforms/cortexm-pico2/glue/psram.cpp`, `tests/platforms/riscv-pico2/src/psram.cpp` | The PSRAM reset delays no longer use `++` on a volatile counter (deprecated in C++20, `-Wvolatile`); the delays are the same. |
| `0004-cortexm-pico2-psram-really-drain-the-direct-mode-RX-.patch` | `tests/platforms/cortexm-pico2/glue/psram.cpp` | ARM root: `(void) reg (QMI_DIRECT_RX)` did not read the register in C++, so the RX FIFO was never drained (after the reset commands and the ID read's header). A `drain_rx ()` helper reads it, as the RISC-V platform does. |
| `0005-cortexm-pico2-multicore-no-on-a-volatile-guard-count.patch` | `tests/platforms/cortexm-pico2/glue/multicore.cpp` | ARM root: the Core 1 launch's guard counter no longer uses `++` on a volatile (`-Wvolatile`); the same wait. |
| `0006-rtos-mutex-no-kernel-lock-before-the-scheduler.patch` | `src/rtos/os-core.cpp`, `src/rtos/os-mutex.cpp` | A mutex constructed before the scheduler runs (a static one, before `main`) no longer calls `resume_all ()`: its list is empty, and taking the SMP kernel lock there can deadlock on the RP2350's hardware spinlock while the other core is still in its boot ROM. |

`main.cpp` calls `cpu_online (1, false)` before Core 1 switches ISA to run a
guest app, and `cpu_online (1, true)` when Core 1 comes back. Meanwhile
Core 0 runs every thread.

## 5.2 How they are applied

After cloning, `clone-deps.sh` does this in the kernel clone:

```sh
git switch -c tlb-smmu-local               # a local branch on smp-2026-11-27
git am patches/micro-os-plus-iii/*.patch   # one commit each, author and message kept
```

- **If a patch does not apply:** the script undoes the `git am`, deletes the
  branch and stops with an error.
- **Already patched:** if the branch `tlb-smmu-local` exists, only the
  patches whose subject is not on it yet are applied (so a new patch reaches
  an existing clone at the next run); with none missing, nothing is done.
- **To see them:**

```sh
git -C build/xpacks/@micro-os-plus/micro-os-plus-iii log --oneline -5
```

## 5.3 Where the patches come from

Patches 1 and 2 are the commits `94f3ae66` (`cpu_online()`) and `aa8d0247`
(wake placement) of the local µOS++ work tree, rebased onto
`smp-2026-11-27`; patches 3–6 were made in the clone's
`tlb-smmu-local` branch.
- **Patch 1** applied as it was.
- **Patch 2** had one moved context line. The code change is the same.

To refresh them after changing the kernel branch:
1. Apply them there, fixing any conflict by hand.
2. Run `git format-patch <branch>..tlb-smmu-local` again into
   `patches/micro-os-plus-iii/`.

# 6. Building with CMake

> For a detailed walkthrough of the source layout, CMake configure pipeline,
> generated files, app/supervisor build rules and profile JSON validation,
> see [`docs/code_organization_and_build.md`](docs/code_organization_and_build.md).

## 6.1 The commands

```sh
# Pico 2 profile (default: os_config.json, 4 MB flash, UART0 GPIO0/1)
cmake --preset arm   && cmake --build --preset arm     # -> build/arm/rp2350-unix-lite.elf
cmake --preset riscv && cmake --build --preset riscv   # -> build/riscv/rp2350-unix-mixt-rv.elf

# WeAct RP2350B profile (os_config-weact-rp2350.json, 16 MB flash, UART0 GPIO0/1)
cmake --preset weact-arm   && cmake --build --preset weact-arm     # -> build/weact-arm/rp2350-unix-lite.elf
cmake --preset weact-riscv && cmake --build --preset weact-riscv   # -> build/weact-riscv/rp2350-unix-mixt-rv.elf
```

`CMakePresets.json` defines, for each root and profile:
- the generator, Ninja;
- the build folder: `build/arm` / `build/riscv` for `pico2` and
  `build/weact-arm` / `build/weact-riscv` for `weact-rp2350`;
- the toolchain file: `cmake/toolchains/arm-none-eabi-gcc.cmake` or
  `riscv-none-elf-gcc.cmake`, copied from the µOS++ tests;
- `PATH`, with `xpacks/.bin` first;
- `INTERACTIVE_SHELL=ON`, and `BOARD_PROFILE=pico2` or `weact-rp2350`.

For a custom build folder, pass `-DBOARD_PROFILE=pico2` or
`-DBOARD_PROFILE=weact-rp2350` at configure time. The ISA of a build is the
toolchain's: `CMAKE_SYSTEM_PROCESSOR` is `arm` or `riscv`.

### Host-Linux portability gate

Every C/C++ app and library source must also build and run on hosted Linux.
The host build uses `tests/rp2350-unix-mixt/host/unix_host.h` (shimming
libunix with POSIX/threads/SHM) and builds all apps, library fixtures and
library test apps as Linux binaries/shared objects:

```sh
make -C tests/rp2350-unix-mixt/host test
```

See `tests/rp2350-unix-mixt/host/README.md` and `docs/new_app.md` §2.1.

## 6.2 What the configure step does (`CMakeLists.txt`)

1. **Checks** that the compiler is the xPack in `xpacks/.bin` (Section 3.3).
2. **Reads the options** (Section 6.5).
3. **Adds the µOS++ clones** with `add_subdirectory()`. The ARM root adds
   `micro-os-plus-iii`, `-cortexm` and `-devices-rp2xxx`; the RISC-V root
   adds `micro-os-plus-iii` and `-riscv`. If one is missing, configuring
   stops: "run scripts/clone-deps.sh first".
4. **Defines the board** `micro-os-plus::board` with
   `cmake/board-rp2350-arm.cmake` or `cmake/board-rp2350-riscv.cmake`;
   the selected profile JSON selects the UART pins (GPIO0/1 on both `pico2`
   and `weact-rp2350`) and LED (GPIO25).
5. **Adds the MMU library** `tlb-smmu::tlb-smmu` (`tlb_smmu/CMakeLists.txt`).
6. **Reads the selected profile JSON** (`os_config.json` for `pico2`,
   `os_config-weact-rp2350.json` for `weact-rp2350`) and writes
   `gen/os_config.h` (`cmake/os-config.cmake`, Section 6.6).
7. **Adds the apps** and the seed header (`cmake/guest-apps.cmake`).
8. **Defines the OS image** (`add_executable`): `main.cpp` and `fat32.cpp`,
   linked with `tlb-smmu::tlb-smmu`, `micro-os-plus::board` and `-lm`.

## 6.3 The libraries: µOS++-style INTERFACE targets

Everything is an **INTERFACE library**, as in µOS++. A target only lists its
sources, include folders, definitions and flags. Its sources are compiled
into the image that links it, with the image's flags (`-O2 -g3`, `gnu11` /
`gnu++20`, `-ffunction-sections`, ...), so there is no static library.

| Target | Defined in | Contents |
|---|---|---|
| `micro-os-plus::iii` | the kernel clone | the µOS++ IIIe SMP kernel, with the patches |
| `micro-os-plus::cortexm-rp2350` | `micro-os-plus-iii-cortexm` | Cortex-M33 port (`os-core-rp2350.cpp`, `semihosting-exit.cpp`) |
| `micro-os-plus::soc-rp2350` | `micro-os-plus-iii-devices-rp2xxx` | RP2350 device headers, `system_rp2350.c` |
| `micro-os-plus::riscv` | `micro-os-plus-iii-riscv` | RISC-V port (startup, trap, CLINT, ...) |
| `micro-os-plus::board` (ARM) | `cmake/board-rp2350-arm.cmake` | the kernel's `tests/platforms/cortexm-pico2` files (multicore, PSRAM, UART, clocks, LED, `boot.S`, vectors), the pins, the clock (`PICO2_SYS_CLK_KHZ`), `-mcpu=cortex-m33 -mfloat-abi=hard` |
| `micro-os-plus::board` (RISC-V) | `cmake/board-rp2350-riscv.cmake` | the kernel's `tests/platforms/riscv-pico2` files, `tests/rp2350-unix-mixt/root-rv/include` (`os-app-config.h`), the pins, the clock, `-march=rv32ima_..._zcmp` |
| `tlb-smmu::tlb-smmu` | `tlb_smmu/CMakeLists.txt` | `libtlb_smmu`: the core, the VMA and SHM code, plus `tlb_mpu.c` / `tlb_fault_m33.S` (Arm) or `tlb_pmp_rv.c` (RISC-V), the tiered swap, and the SD backend chosen by `SD_PIO_SDIO` |

**SRAM placement.** The linker scripts keep the MMU code in SRAM:
- `tests/rp2350-unix-lite/unix.ld` for the ARM root;
- `tests/rp2350-unix-mixt/root-rv/unix_rv.ld` for the RISC-V root.

They select its objects by path, `*/tlb_smmu/src/*`, in place of the old
archive name `libtlb_smmu.a`.

## 6.4 The apps and the seed header (`cmake/guest-apps.cmake`)

The apps are freestanding: no kernel, no libc. Every one is an `.ELF`,
a relocatable object with `main (argc, argv)` and libunix. On this no-PSRAM
port, `exec` reads the file into the largest free block of the SRAM pool
and places the app, any needed shared libraries, its globals, heap and main
stack there; the file must fit in that block (at most the pool: `pico2`
160 KB on ARM / 128 KB on RISC-V; `weact-rp2350` 160 KB / 120 KB, with
flash-cached apps keeping only globals in a 24 KB SRAM cache region and
heap/stack in the pool). The build
refuses a seeded app bigger than the root's pool − 1 byte. Half of them are for the other ISA, so they are built
with custom commands that call both compilers from `xpacks/.bin`:
`app_elf()` builds libunix for both ISAs, links each app with it (`gcc -r`,
`apps/app_elf.ld`) and strips it; `app_lib()` builds the `.lib` fixtures.
`sup_bin()` builds the guest supervisor, the one raw binary left (not an
app, not a file on the card):

| Built | From | Flags |
|---|---|---|
| 7 Arm apps + `mat_arm` | `tests/rp2350-unix-lite/apps/*.c`, `tests/rp2350-unix-mixt/solver/mat_arm.c` | Cortex-M33, hard float, `-Os -fno-pic -mlong-calls`, `-r`, `apps/app_elf.ld` |
| 7 RISC-V apps + `mat_rv` | `tests/rp2350-unix-lite/apps_rv/*.c`, `solver/mat_rv.c` (+ `-lgcc`, soft float) | `rv32imac_zba_zbb_zbs`, `-Os -mcmodel=medany -mno-relax`, `-r`, `apps/app_elf.ld` |
| Library test apps and `.lib` fixtures | `tests/rp2350-unix-mixt/libs/` (both ISAs: `sa`, `sb`, `sh-cppsh`, `cb`, `myl-fmif-myl1-myl2`, `pc-prov-cons` and `shp`, `shq`, `shc`, `cppsh`, `cbk`, `fmif`, `myl1`, `myl2`, `prov`, `cons`, `m`) | same flags; C++ with `-std=gnu++20 -fno-exceptions -fno-rtti -fno-threadsafe-statics -fno-use-cxa-atexit`; libunix/libgcc symbols localized |
| `rv_sup` (ARM root only; with the C/C++ runtime of RISC-V guests) | `tests/rp2350-unix-lite/rv_sup/` | `rv_sup.ld`: 8 KB at `0x2007C000` (SRAM), its C++ runtime (libsupc++, the DWARF unwinder) at `0x102F0000` (flash, in the ARM root's image) |
| `arm_sup` (RISC-V root only; with the C++ runtime of ARM guests) | `tests/rp2350-unix-mixt/arm_sup/` | `arm_sup.ld`, at `0x2007A000` (20 KB) |

Only the apps chosen with `APPS` (default `all`) are built. The prebuilt
files of `EXTRA_APPS` are added to them (Section 7.7). `cmake/seed-apps.py`
then packs them into `build/arm/gen/seed_apps.h`
(`build/riscv/gen/seed_apps_rv.h` for the RISC-V root): one array per app,
plus a table `g_seed_apps[]` of names, data and sizes (`SEED_NAPPS` rows).
The guest supervisor gets its own array (`g_seed_rv_sup_bin[]` /
`g_seed_arm_sup_bin[]`; `rv_sup`'s flash part, `g_seed_rv_sup_xip_bin[]`,
is placed at `0x102F0000` by `unix.ld`). `main.cpp` includes the header, so the apps are
inside the firmware. At every boot, `main.cpp` writes every app in the table
to the FAT32 partition of the SD card.

### 6.4.1 Build categories and host apps

The project builds three different kinds of binaries, plus two kinds of
tests. They must not be confused: only the **built-in** apps are compiled by
CMake into the firmware, while the **standalone** apps and libraries are built
by their own Makefiles and are only added to the image/card by `shell.sh`
options. The **host** build is a separate Linux portability test, not an
RP2350 executable.

| Category | Source | Built by | Output location | Use |
|---|---|---|---|---|
| **Built-in apps** | `tests/rp2350-unix-lite/apps/`, `apps_rv/`, `tests/rp2350-unix-mixt/solver/`, `tests/rp2350-unix-mixt/shm_cpp/` | CMake `cmake/guest-apps.cmake` (`BUILTIN_APPS`) | `build/<root>/apps/<name>.ELF` (and `.elf.full` intermediate) | Embedded in the firmware image; selected by `APPS` / `--apps` / `--all` and seeded to FAT32 at every boot |
| **Standalone examples** | `calc/`, `oper/`, `tpc/`, `tpc-split/`, `cppdemo/`, `cppeh/`, `uosapi/`, `fmap/`, `insram/`, `big/` | Their local `Makefile` | Inside each source folder (`*.elf`, `*.lib`) | Added with `shell.sh --all` (`EXTRA_APPS`) or copied once with `--push` |
| **Library test fixtures/apps** | `tests/rp2350-unix-mixt/libs/` | `libs/Makefile` | Inside `libs/` (`*-arm.lib`, `*-riscv.lib`, `*.elf`) | Shared-library tests (`sa`, `sb`, `sh`, `cb`, `shx`, `myl`, `pc`); added with `--all` or `--push` |
| **Host apps & libraries** | Same C/C++ app/library sources, plus `tests/rp2350-unix-mixt/host/` | `make -C tests/rp2350-unix-mixt/host` (host `gcc`/`g++`) | `build/host/bin/`, `build/host/lib/` | Linux portability gate only; never embedded in the firmware or put on the SD card |
| **Board tests** | `mux.py --test`, `test-shell.py` | Python scripts on the PC | Host side; talk to the board over UART0 | `shell.sh --root <root> --flash --test` |
| **Host tests** | `tests/rp2350-unix-mixt/host/run_host_tests.py` + host shim `unix_host.h` | `make -C tests/rp2350-unix-mixt/host test` | `build/host/run/` | Run the app/library logic on Linux without a board |

**Built-in apps** (`hello`, `vmem`, `smp`, `prod`, `cons`, `quiet`, `case`,
`mat_arm`, `mat_rv`, `smp_mat_cpp_arm`, `smp_mat_cpp_rv`, `shm_cpp_prod-arm`,
`shm_cpp_cons-riscv`) are compiled by
CMake into `build/<root>/apps/`, packed into `gen/seed_apps*.h`, and copied
onto the SD card at boot only when selected. They are part of the firmware
image.

**Standalone apps** and **library fixtures** are normal Makefile programs:
they keep their output in their source folders, and `shell.sh --all` builds
them with `make` and passes them to CMake as `EXTRA_APPS`. They are not
compiled by CMake's `BUILTIN_APPS` rules. `--push` copies a single file to
the card without reflashing.

**Host apps** are the same sources compiled as ordinary Linux executables
and shared libraries with `tests/rp2350-unix-mixt/host/unix_host.h` under
`#ifdef __linux__` instead of libunix. The shim maps the small libunix
surface onto POSIX (pthreads, `mmap`/`malloc`, POSIX shared memory, flat
files, `SIGINT`/`SIGTERM` stop requests, atomic adds) and `sys_getasid()`
returns 1; host `mmap` treats `MAP_FIXED` as a hint. The host build is a
**portability and logic gate**, not an RP2350 emulator: it does not emulate
the MMU/SD swap, guest supervisors, hardware registers, or flash app store.
Target `.ELF` files cannot be executed directly on Linux; the host gate
rebuilds the sources with the host compilers and runs them under
`build/host/bin/`. The target-only newlib shim (`libs/libc/sys.c`) is empty
on Linux, and host builds use the system libc.

## 6.5 Options

Give them with `-D` when configuring. `shell.sh` passes its own options this
way. Changing one reconfigures the same build folder, and Ninja recompiles
only what changed.

| Option | Default | Meaning |
|---|---|---|
| `BOARD_PROFILE` | `pico2` | board/resource profile and JSON file: `pico2` (`os_config.json`, 4 MB Flash, UART0 GPIO0/1) or `weact-rp2350` (`os_config-weact-rp2350.json`, 16 MB Flash, UART0 GPIO0/1) |
| `PICO2_NO_PSRAM` | `ON` | no PSRAM on both profiles: SRAM L2 table pool, lean boot, streamed flash app cache with SRAM cache globals (data files off on pico2) |
| `SYS_KHZ` | `250000` | system clock, kHz |
| `SD_SPI_MHZ` | `12` | SD clock, MHz (`shell.sh --sd-mhz`; 12 MHz validated on Pico 2) |
| `SD_PIO_SDIO` | `OFF` | Rejected when `ON`: external microSD is SPI0 GPIO16-19 only on both boards |
| `INTERACTIVE_SHELL` | `ON` in the presets | `OFF` = non-interactive; on no-PSRAM builds it exits after lean init (upstream PSRAM build runs self-test) |
| `EXTRA_DEFS` | empty | extra definitions, a `;` list, e.g. `UNIX_SWAP_KIND=TLB_SWAP_SDCARD` |
| `APPS` | `all` | built-in apps, mat solvers and shared-library tests/libs in the image and on the card: `all`, `none`, or names (`--all`, `--apps`, Section 7.7) |
| `EXTRA_APPS` | empty | your own prebuilt apps, absolute paths, a `;` list (`--app`, Section 7.7) |
| `UOS_XPACKS_DIR` | `build/xpacks` | where `@micro-os-plus/` is |

The OS's sizes are not `-D` options: they are in the selected JSON
(`os_config.json` for `pico2`, `os_config-weact-rp2350.json` for
`weact-rp2350`; Section 6.6).

Example, build with only the hello and mat apps:

```sh
cmake --preset arm -DAPPS="hello-arm hello-riscv mat-arm mat-riscv" && cmake --build --preset arm
```

`-DSD_PIO_SDIO=ON` is refused for the standard Pico 2 (SPI0 GPIO16-19 only).


## 6.6 The OS constants (`os_config*.json`, `BOARD_PROFILE`)

The sizes the OS is built with are in the selected JSON file at the top of
the folder: **`os_config.json`** for `BOARD_PROFILE=pico2` (default) and
**`os_config-weact-rp2350.json`** for `BOARD_PROFILE=weact-rp2350`. The two
files have the same schema and the same source code; only their parameters
and the profile's board pins differ. At configure time `cmake/os-config.cmake`
reads the selected file, checks it, and writes `build/<preset>/gen/os_config.h`:
one `#define` per key, the key in upper case (`max_procs` → `MAX_PROCS`).
`main.cpp`, `rv_sup` and `arm_sup` include that header; `xfer.py` reads the
selected file for its size limit. Editing a file re-runs the configure step
at the next build; a value the code cannot take (an app area outside
PSRAM's free gap, a frame count that is not a multiple of 4 KB, too many
guest tasks for the mailbox, ...) stops the configure step with a message.
A value is a number, or a `"0x..."` string; each key has a `doc` line.

The table gives the `pico2` value with the `weact-rp2350` value in brackets
where different:

| Key | `pico2` [`weact-rp2350`] | Meaning |
|---|---|---|
| `uart_tx_pin`, `uart_rx_pin`, `led_pin` | `0`, `1`, `25` [same] | Board pins: UART0 console TX/RX and onboard LED GPIO (0–47) |
| `frames_kb` | `64` [`64`] | nominal 4 KB frames in the shared SRAM arena (multiple of 4) |
| `frames_min_kb` | `64` [`64`] | TLB floor kept in the shared arena (16 × 4 KB) |
| `code_arena_kb` | `64` [`64`] | SRAM code-VMEM arena carved from the top of `s_sram` for `UNIX_CODE_PAGED` apps (0 = off; multiple of 4 KB; 0–512 KB; must leave at least one default app in each profile pool); reduces the usable TLB/pool arena by this many KB |
| `max_procs` | `3` [`5`] | apps running at once: each has a process-table entry (about 3 KB) and takes its memory from the SRAM pool |
| `default_stack_kb` | `8` [`12`] | main-thread stack of an app that declares none (`UNIX_APP_NEEDS`, `docs/new_app.md` §13.1) |
| `thread_stack_kb` | `2` [`3`] | second-thread stack of an app that declares none; taken from the pool at `thread_create` |
| `default_heap_kb` | `4` [`6`] | heap of an app that declares none (both ISAs) |
| `uos_threads_per_proc` | `1` [`2`] | threads an app may create through the µOS++ API (ARM root), besides its main and second threads; libtlb_smmu gets `max_procs × (2 + this)` = 9 [`20`] thread binds |
| `sram_pool_kb_arm`, `sram_pool_kb_riscv` | `160`, `128` [`160`, `120`] | configured SRAM pool budget of each root: every app's block (code, libraries, globals, heap, main stack), second-thread stacks, and `rx` / `tx`. With `code_arena_kb = 64` the effective pool is **96/64 KB** on `pico2` and **96/56 KB** on `weact-rp2350`. Smaller on RISC-V so its µOS++ heap stays usable |
| `guest_max_tasks` | `3` [`5`] | mailbox task slots for guests on Core 1 (must be >= `max_procs`; at most 11) |
| `l2_tables`, `vram_window_mb` | `48`, `32` [same] | SRAM 2 KB page-table pool (48 × 2 KB = 96 KB: 32 for the 32 MB window plus per-space L1/VMA tables; SHM at `0x61F00000`, fixed shared-library window 4 MB at `0x61B00000`–`0x61EFFFFF`) |
| `app_area_base`, `app_area_kb`, `app_area_align`, `app_area_blocks` | `"0x11080000"`, `512`, `32`, `96` [same] | PSRAM app-area keys retained for validation; **unused on both profiles** (`PICO2_NO_PSRAM=1`) |
| `lib_window_base`, `lib_window_kb`, `lib_area_kb`, `psram_heap_kb` | `"0x11100000"`, `64`, `512`, `1024` [same] | PSRAM library-window/heap keys retained for validation; **unused on both profiles** (non-share libraries link with the app in flash extents; `.unix_share` units use the fixed-VA window; fallback loads into the SRAM pool block) |
| `flash_base`, `flash_mb` | `"0x10000000"`, `4` [`16`] | Pico 2 4 MB [`WeAct RP2350B 16 MB`] QSPI Flash |
| `app_store_base`, `app_store_mb` | with care | must stay above the kernel image (the link checks it): with the default 58-file seed set `pico2` ends at `0x100f17a8` (ARM) / `0x10103f18` (RISC-V), and on the ARM root `rv_sup` occupies the 64 KB slot at `0x102F0000`; its app store is 1 MB at `0x10300000`–`0x103FFFFF` (streamed app cache, `.lib` cache, shared units; data files disabled). `weact-rp2350` uses 12 MB at `0x10400000`–`0x10FFFFFF` (ends `0x100f250c` / `0x10104bd8`) with app cache, data files and `.lib` cache enabled |
| `flash_app_cache` | `1` [`1`] | `1` caches linked apps (and their needed libraries) in flash extents with streamed relocation (SCL patch 0007) and runs their code in place; globals live in the 24 KB SRAM cache region on both no-PSRAM profiles |
| `flash_data_files` | `0` [`1`] | `1` enables `flash put` / data files in the app store and `sys_flash_map` / `sys_flash_mmap` / `sys_flash_mmap_rw`; `0` disables them |
| `flash_libfile_cache` | `1` [same] | `1` caches raw `.lib` files in the app store as FK_LIBFILE extents; keeps library files out of the SRAM process block (important on Pico 2's 128 KB RISC-V pool) |
| `flash_cache_globals_kb` | `24` [`24`] | SRAM region for cached apps' globals when `flash_app_cache=1` without PSRAM (must be a multiple of 4 KB) |

The PSRAM keys are kept because the same JSON schema is shared with the
upstream PSRAM build; `PICO2_NO_PSRAM=1` makes them unused. Section 6.6.1
says what each change costs and what checks it.

### 6.6.1 Changing a value: what is safe, what is not

**Who checks what.** Three checks run at build time; nothing checks at
run time that a value suits the apps:

| When | What it refuses |
|---|---|
| configure (`cmake/os-config.cmake`) | a key missing or not a number; `frames_kb` not a multiple of 4 or above 2048 (`TLB_MAX_FRAMES` 512); `max_procs` 0; `max_procs × (2 + uos_threads_per_proc)` above 64 (libtlb_smmu's thread binds); `default_stack_kb` or `thread_stack_kb` 0 or above 64; a pool not a multiple of 4, or smaller than `default_stack_kb + default_heap_kb + thread_stack_kb`; `guest_max_tasks` below `max_procs` or above 11; `app_area_align` not a power of two, or below 8; `app_area_base` not aligned to it; an app area outside PSRAM's free gap `0x11080000`–`0x110FFFFF`, or under 320 KB (256 KB of it hold the cached apps' globals); `code_arena_kb` not a multiple of 4, outside 0–512 KB, or leaving less than one default app in `sram_pool_kb_arm`/`sram_pool_kb_riscv`; `app_area_blocks` below 2; `lib_window_base` not `0x11100000`; `lib_window_kb` not a multiple of 4; `lib_area_kb` not a multiple of 4, above 4096 or below `max_procs × lib_window_kb`; `psram_heap_kb` not a multiple of 4, or `lib_area_kb + psram_heap_kb` above 4096; an app store not 4 KB aligned or outside the flash |
| compile | the mailbox above 1 KB; `guest_max_tasks` below `max_procs`; fewer thread binds than threads; an app area under 320 KB |
| link | ARM root: SRAM overflow (`region 'RAM' overflowed`). RISC-V root: less than 46 KB of µOS++ heap left (`unix_rv.ld` assert). Both: the kernel image running into the app store |

**The SRAM budget.** The static costs are the shared SRAM arena
`(frames_kb + sram_pool_kb_root) × 1024` (the TLB keeps at least
`frames_min_kb` = 64 KB and lends the rest to the process pool); when
`code_arena_kb > 0`, the top `code_arena_kb` of the same `s_sram` storage is
the executable code-VMEM arena (64 KB default, 16 pages, with a static
descriptor array and 4 KB SRAM staging buffer), so the usable TLB/pool arena
is that much smaller (40/32 frames on pico2, 40/30 on WeAct). Other static
costs are the 48-table SRAM page-table pool (96 KB), the 32 KB swap bitmap,
the 24 KB SRAM cache-globals region, and `max_procs` table entries. The pool
is shared at run time: a cached app's globals live in its reserved
cache-globals block and the pool supplies heap + main stack (and the
second-thread stack while that thread exists); fallback/`UNIX_CODE_IN_SRAM`
apps place code, libraries and globals in one pool block. With the default
`code_arena_kb = 64`, the effective pools are 96/64 KB (`pico2`) and 96/56 KB
(`weact-rp2350`); the self-test limits concurrent `case` apps to what the
pool holds (3 on `pico2`, up to 5/3 depending on profile/pool).
`exec` refuses an app that does not fit, naming what it needs and the
largest free block. What is left with today's values (the `--all` build):

| Root | `pico2` spare SRAM | `weact-rp2350` spare SRAM |
|---|---|---|
| ARM | 14,720 B between the linker stack top (`__StackTop` `0x20078680`) and RAM end `0x2007C000` (µOS++ heap 32 KB, boot stack 8 KB; arena, 48 table slots, swap bitmap and 24 KB cache globals are inside `.bss`, already counted) | 12,256 B (`__StackTop` `0x20079020`; 224 KB ARM `s_sram` storage (160 KB usable arena + 64 KB code arena), 48 table slots 96 KB, 24 KB SRAM cache globals in `.bss`) |
| RISC-V | µOS++ heap = **51,264 B (~54 KB)** from `_Heap_Begin` `0x2006D7C0` to `_Heap_Limit` `0x2007A000` in the current build; link refuses less than 46 KB | µOS++ heap = **59,296 B (~62 KB)** from `_Heap_Begin` `0x2006B860` to `_Heap_Limit` `0x2007A000`; above the 46 KB link assert |

The RISC-V heap is used at run time (µOS++, `new`). The ARM root runs
with 32 KB (its main/shell thread stack is 16 KB; the RISC-V root's is
8 KB in CMake). Spend that margin with care; the WeAct profile has less
static margin than Pico 2 (especially on ARM), though both build cleanly.

**Key by key:**

| Key | Change freely? | What a change does |
|---|---|---|
| `frames_min_kb` / `sram_pool_kb_*` | yes, within the SRAM budget | `frames_min_kb` is the TLB floor (64 KB / 16 frames); `frames_kb` adds to the shared arena. `test-shell.py` and `mux.py --test` read the board's frame count from `free` and check all frames return free (`40/40` ARM, `32/32` Pico 2 RV, `30/30` WeAct RV when the pool is empty with `code_arena_kb=64`) |
| `code_arena_kb` | yes, 0–512 KB in multiples of 4 KB | reserves that much of the shared `s_sram` storage as the executable code-VMEM arena (0 = compile out runtime integration and run `UNIX_CODE_PAGED` apps through the ordinary loader/cache); reduces both TLB/pool arena frames and the effective process pool by the same amount; configure also refuses a value leaving less than one default app in either profile pool |
| `max_procs` | yes, 3 to 11 | set `guest_max_tasks` to the same value (configure stops if it is smaller; at most 11, the mailbox). Each process costs a table entry (about 3 KB of SRAM; on RISC-V it comes off the µOS++ heap), `2 + uos_threads_per_proc` thread binds and `DL_EXIDX_MAX = max(16, 4 × max_procs)` registered unwind tables. More processes do not make the pool bigger: they share it. `pico2` defaults to **3** (`guest_max_tasks = 3`); `weact-rp2350` uses **5** (`guest_max_tasks = 5`); `test-shell.py` and `mux.py --test` spawn 3 apps at once on both. Raising it costs process-table SRAM (about 3 KB per slot, and on RISC-V it comes off the µOS++ heap) and thread binds; above 8 an app gets no `mux` terminal (8 channels). Keep `max_procs` and `guest_max_tasks` equal |
| `default_stack_kb` | with care | the main-thread stack of every app that declares none, native or guest. `pico2` default is 8 KB, `weact-rp2350` is 12 KB; `mat-arm`/`mat-riscv` declare 16 KB; a stack overflow is not caught at build time and can corrupt memory at run time |
| `thread_stack_kb` | with care | the second thread of a native app that declares none; `pico2` default is 2 KB, `weact-rp2350` is 3 KB, same risk |
| `default_heap_kb` | with care | the heap of an app that declares none: `new` / `malloc` fail when it is full. `pico2` default is 4 KB, `weact-rp2350` is 6 KB |
| `uos_threads_per_proc` | yes, within the binds | configure checks `max_procs × (2 + n) ≤ 64`. Each costs 24 B of SRAM per process and a thread bind; the threads' stacks come from the app's heap, 2 KB default unless the app asks for another size. `pico2` uses 1, `weact-rp2350` uses 2 |
| `sram_pool_kb_arm`, `sram_pool_kb_riscv` | yes, within the SRAM budget | smaller: fewer apps at once; larger: bigger arena, less link/heap headroom. ARM: bigger until the link overflows. RISC-V: every KB comes off the µOS++ heap. `pico2` 160/128 KB, `weact-rp2350` 160/120 KB (cached apps use heap/stack from the pool; globals are in the 24 KB SRAM cache region) |
| `guest_max_tasks` | yes, from `max_procs` to 11 | above `max_procs` it only costs 80 B of mailbox and a few words in `rv_sup` / `arm_sup` per task, unused (`pico2` 3, `weact-rp2350` 5) |
| `app_area_base`, `app_area_kb` | PSRAM-only keys | Retained for validation compatibility; no PSRAM app area on either profile (`PICO2_NO_PSRAM=1`). Cached apps stream to flash extents with globals in the 24 KB SRAM cache region; fallback/`UNIX_CODE_IN_SRAM` loads use one SRAM pool block |
| `app_area_align` | PSRAM-only key | `32`; unused without PSRAM (cache-globals blocks use the same alignment) |
| `app_area_blocks` | PSRAM-only key | `96`; unused without PSRAM |
| `lib_window_base` | PSRAM-only key | `0x11100000`; unused without PSRAM (ordinary libraries link with the app; `.unix_share` units use the fixed-VA window) |
| `lib_window_kb` | PSRAM-only key | `64`; unused without PSRAM |
| `lib_area_kb` | PSRAM-only key | `max_procs × lib_window_kb` validation remains; unused without PSRAM |
| `flash_base` | **no** | the hardware's XIP address |
| `flash_mb` | only to match the chip | **4 MB** on the standard Pico 2 (`pico2`), **16 MB** on the WeAct RP2350B (`weact-rp2350`). `free` and the flash writer use it; a value bigger than the chip would write past it. The linker `FLASH` length also follows it (`__os_flash_len`) |
| `app_store_base`, `app_store_mb` | with care | must stay above the kernel image (the link checks it): with the default 58-file seed set the `pico2` image ends at `0x100f17a8` (ARM, ~0.94 MB) and `0x10103f18` (RISC-V, ~1.02 MB), and on the ARM root `rv_sup`'s flash part takes the 64 KB at `0x102F0000`, so the 1 MB base `0x10300000` leaves room. `weact-rp2350` uses `0x10400000` / 12 MB (images end `0x100f250c` / `0x10104bd8`) for the active flash app cache, `.lib` cache, shared units and data files. `pico2` keeps data files disabled; its 1 MB app store holds the streamed app cache and `FK_LIBFILE` `.lib` copies (`flash_libfile_cache=1`). |
| `flash_app_cache`, `flash_data_files`, `flash_libfile_cache`, `flash_cache_globals_kb` | per profile | `pico2`: `1`, `0`, `1`, `24` (streamed flash app cache + library-file cache in the 1 MB app store, data files off). `weact-rp2350`: `1`, `1`, `1`, `24` (streamed app cache + data files + library file cache in the 12 MB app store). `flash_cache_globals_kb` must be a multiple of 4 KB when the cache is on without PSRAM |

**What the file does not set.** These are fixed in the code and the
linker scripts, not in `os_config.json`: the PSRAM map is disabled on Pico 2
(no PSRAM; 48 L2 tables = 96 KB live in SRAM), the SRAM reserved for the
guest supervisors and mailbox (`0x2007A000` / `0x2007C000` up; `rv_sup`'s
flash part at `0x102F0000`), the clock and SD options (`-D`, Section 6.5),
and the app ABI.

**After a change:** build both roots (`cmake --build --preset arm`,
`--preset riscv`), which runs the three checks, then test on the board with
`./shell.sh --root arm --test` or `--root riscv --test` (`mux.py --test`
and `test-shell.py`; add `--mat` to `test-shell.py` for the long solvers).

## 6.7 What a build leaves

| File | What |
|---|---|
| `build/<root>/*.elf` | the image to flash (`rp2350-unix-lite.elf` / `rp2350-unix-mixt-rv.elf`) |
| `build/<root>/*.map` | the linker map |
| `build/<root>/apps/*.ELF`, `*.LIB` | built-in apps, mat solvers, shared-library test apps and `.lib` fixtures |
| `build/<root>/apps/arm_sup.bin` / `rv_sup.bin` | the guest supervisor (a raw binary copied to Core 1's address; not an app) |
| `build/<root>/gen/seed_apps*.h` | the seed header |

`__FILE__` is relative to the project (`-fmacro-prefix-map`), so the flash
image is byte-identical whatever folder the project is in.

# 7. Flashing and running

## 7.1 `shell.sh`

```sh
./shell.sh --root arm --mux        # build + flash the Pico 2 ARM root, then the split-screen terminal
./shell.sh --root riscv --mux      # the same for the RISC-V root
./shell.sh --root arm              # plain terminal (full boot log)
./shell.sh --root riscv --pty      # Linux pseudo-terminals instead of split screen
./shell.sh --root arm --test       # build + flash (or reset), then the two board tests (Section 7.5)
./shell.sh --root arm --spi        # SD over SPI0 (the default)
./shell.sh --root arm --flash      # flash even if the image did not change (else only an SWD reset)
./shell.sh --root arm --sd-mhz 12  # SD clock (12 MHz validated)
./shell.sh --root arm --all        # all apps + mat + shared-library tests/libs (also the default)
./shell.sh --root arm --apps "hello-arm mat-arm" --app myapp-arm.elf   # some apps (Section 7.7)
./shell.sh --mux                   # attach to the running board, no build, no flash
./shell.sh --attach                # plain terminal on the running board
./shell.sh --test                  # the two board tests on the running board
./shell.sh --push FILE.elf         # copy a file to the SD card over UART0
./shell.sh --pull FILE [local]     # copy a file from the SD card to the PC
./shell.sh --cmd "ls"              # run one shell command, print the reply
./shell.sh --dev /dev/ttyACM1 ...  # serial port (default: auto-detect CMSIS-DAP probe)

# WeAct RP2350B profile (16 MB flash, UART0 GPIO0/1, higher SRAM limits)
./shell.sh --board weact-rp2350 --root arm --mux
./shell.sh --board weact-rp2350 --root riscv --test
```

`--board` accepts `pico2` (default) or `weact-rp2350`; it selects the
`arm`/`riscv` or `weact-arm`/`weact-riscv` presets, build folders, JSON
file, board pins, and OpenOCD `FLASHSIZE` (`0x400000` or `0x1000000`).

## 7.2 What `./shell.sh --root <root>` does, in order

1. **Tools.** If `xpacks/.bin` lacks a compiler or OpenOCD, it runs
   `xpm install`. If OpenOCD is still missing, it stops.
2. **µOS++.** If `build/xpacks/@micro-os-plus/micro-os-plus-iii` is missing,
   it runs `scripts/clone-deps.sh` (clone + patches).
3. **Build:**
   `cmake --preset <board-prefix><root> -DBOARD_PROFILE=<board> -DSYS_KHZ=… -DSD_SPI_MHZ=… -DSD_PIO_SDIO=… -DINTERACTIVE_SHELL=ON -DAPPS=… -DEXTRA_APPS=…`,
   then `cmake --build --preset <board-prefix><root>`.
   **If the image is unchanged, the flash is skipped.** `shell.sh`
   keeps the board profile, root and a SHA-256 of the ELF it last flashed in
   `build/.flashed`. When the new build has the same root and the same
   hash, it prints `Image unchanged since the last flash ...: not flashing`,
   resets the board over SWD (the same rescue reset and `reset run`, without
   `program`), so it boots again, and goes on to step 6. `--attach` builds nothing and does not reset: it joins the
   board as it runs. Every change that matters changes the ELF:
   sources, `--sd-mhz`, `--all` / `--apps` / `--app`.
   `--flash` flashes anyway; use it when something else flashed the board
   since (`run.sh`, another tool, another copy of the project), because
   `build/.flashed` cannot know that. The file is written only after a
   verified flash.
4. **Rescue reset** with OpenOCD (`set RESCUE 1`). This brings the chip back
   to its boot ROM, whatever it was running, RISC-V included.
5. **Flash** with `xpacks/.bin/openocd`:
   - halt Core 0;
   - set `ARCHSEL = 0` (both cores Arm), and pulse the Core 1 reset;
   - `reset init`, then `program <ELF> verify`, then `reset run`.

   The boot ROM reads the image's `IMAGE_DEF` and starts it as Arm or as
   RISC-V. The result is judged by the `Verified OK` line, not by OpenOCD's
   exit code: after `reset run`, a RISC-V image takes the Arm debug port
   away, and OpenOCD then exits with 1 although the flash worked.
6. **Terminal.** It opens the serial port with `term.py`, `mux.py` (split
   screen) or `mux.py --pty`. These tools are in `tests/rp2350-unix-mixt/`.
   With `--test`, it runs the two board tests instead (Section 7.5).

## 7.3 After the flash

- **Lean boot (Pico 2 / WeAct, `PICO2_NO_PSRAM=1`):** the full PSRAM/52-app
  self-test is skipped. The boot initializes clocks/UART/LED, Core 1 SMP,
  SD/FAT32, prints `Flash: JEDEC ... 4 MB` (or `16 MB` on WeAct), writes the
  seeded apps/libs (58 files) and README.TXT to FAT32, prints the compact
  status block and enters the interactive shell directly (`Interactive shell
  ready on UART0 (115200 8N1). Type 'help'.`). Both profiles report the
  streamed flash store; on `weact-rp2350` the banner says `WeAct RP2350B`,
  `free` shows 40/40 frames (ARM) or 30/30 (RISC-V), 160/120 KB pools and
  24 KB SRAM Cache Data, and the flash store line reports app cache + data
  files on (on `pico2`: 40/40 ARM or 32/32 RV, 160/128 KB pools, data files
  off).
- **Prompt:** with `--mux`, `mux.py` waits for the idle prompt, then switches
  the line to framed mode. The prompt shows the root: `rp2350-arm:/#` or
  `rp2350-riscv:/#`.
- **Running the two solvers together**, each in its own window:

```
rp2350-arm:/# spawn mat-arm.elf mat-riscv.elf
rp2350-arm:/# wait
```

  One solver runs natively. The other runs as a guest on Core 1, which
  switches ISA for it.
- **`wait`** blocks until every running app has finished. It reaps each one
  with a `done [pid=… cpus=… asid=…] NAME (exit 0x…)` line. Ctrl-C asks
  every app to stop: the apps that check `should_stop()` end, and `wait`
  reaps them. Without `wait`, finished apps are reaped later by `ps`,
  `free`, or the next `exec` / `spawn`.
  - **Input is lost meanwhile:** while `wait` runs, it reads the UART
    directly to catch Ctrl-C, so keyboard input to an app window is lost.
- **Close other terminals first:** close any other program that has the
  serial port open before `--mux` or `--pty`. Two readers split the bytes
  between them.

## 7.4 A new app without reflashing

`docs/new_app.md` goes through it step by step: the rules for
apps, building on its own with `make`, checking the binary, the three ways
onto the SD card, and running it. It uses three example apps in
`tests/rp2350-unix-mixt/`: OPER (`oper/`, the smallest, C++), TPC (`tpc/`,
two threads) and TPC-SPLIT (`tpc-split/`, two apps over shared memory).
A fourth one, CALC (`calc/`, ARM only, FPU sum over 8 MB of virtual memory),
has a Makefile of the same kind.
**Apps are `.ELF` files:** a relocatable ELF object (`gcc ... -r`),
loaded by SCL's `scl::reloc` in the OS. A C app is a normal program,
`int main (int argc, char** argv)` with `printf`, `mmap`, `getpid`, ...
from **libunix** (`tests/rp2350-unix-lite/libunix/`, `new_app.md` §4);
`exec myapp-arm.elf a b c` passes the arguments. A C++ app may also use global
objects with constructors and destructors, `new` / `delete`, virtual
functions, exceptions and RTTI: CPPDEMO (`cppdemo/`) and CPPEH (`cppeh/`),
in `new_app.md` §12. They are ARM apps and run on both roots (natively on
the ARM root, as guests on the RISC-V root). The design is in
`docs/cpp_apps_design.md`, the four ARM/RISC-V cases and the limits in
`docs/elf_combinations.md`. On the ARM root a native app may also use
µOS++ itself: threads, mutexes, semaphores, queues, timers, its C API.
UOSAPI (`uosapi/`) is the example; it is built with `ARM_UOS_APP_FLAGS`
from `elf-app.mk`. The threads it creates belong to its process, and
what it leaves is cleaned up when it ends (`docs/psram_flash_apps_design.md`,
"The µOS++ API for apps"). The same C source also builds as a RISC-V
`.ELF` (`oper-riscv.elf`, ...): `tests/rp2350-unix-mixt/elf-app.mk` holds
the flags of both ISAs.
In short:

1. Build the `.ELF` on its own: copy `tests/rp2350-unix-mixt/calc/` (source +
   `Makefile`) and run `make` there.
2. Copy it to the board with `./shell.sh --push myapp-arm.elf` (Section 7.6).
3. Run `exec myapp-arm.elf` (with arguments if you like) or `spawn myapp-arm.elf`
   in the shell.

To put the app into the firmware instead, so it is on the card after every
boot: `./shell.sh --root arm --app myapp-arm.elf` (Section 7.7). To make it a
built-in app compiled from source, add its source to `BUILTIN_APPS` in
`cmake/guest-apps.cmake`. `main.cpp` needs no change.

## 7.5 Board tests: `--test`

```sh
./shell.sh --root arm --test       # build + flash the ARM root, then test it
./shell.sh --root riscv --test     # the same for the RISC-V root
./shell.sh --test                  # test the board that is already running
```

`--test` runs two automated tests over the serial line, one after the other.
The result is printed as `[PASS]` / `[FAIL]` lines per check, then a summary.
`shell.sh` exits with 0 only if both pass.

| Order | Test | What it checks |
|---|---|---|
| 1 | `mux.py --test` | It waits for the idle prompt (after a flash or a reset, the lean boot enters the shell directly), then switches to framed mode (`mux on`). It checks that `exec` of the two-thread app returns at once, that `ps` and `kill` work (`cpus=0+1`), and that three apps at once (`spawn hello-arm.elf vmem-arm.elf <smp>`) each open and close a window. It also checks the shared-memory ring of `prod-arm.elf` / `cons-arm.elf` on `ipc0`, and `shm rm`. It checks that the headless `quiet-arm.elf` opens no window and writes `/XXX.TXT`, then the keyboard input of a window (`case-arm.elf`), and that `free` shows all arena frames free (`40/40` ARM, `32/32` Pico 2 RV, `30/30` WeAct RV when idle) and 0 SD errors. At the end it switches back with `mux off`. |
| 2 | `test-shell.py` | Plain mode. It checks the shell commands: `help`, `uname`, `echo`, `ls`, then `write` / `cat` / `rm` on FAT32. Then the apps: `exec hello-arm.elf` and `wait` (exit `0x100` + ASID, `/HELLO.LOG`), `kill <smp>` (both cores), `spawn prod-arm.elf cons-arm.elf` with `shm` and `kill`, three apps with `kill all`. Then `shm_cpp`, the 14 shared-library test apps (`sa`, `sb`, `sh-cppsh`, `cb`, `shx`, `myl`, `pc` for both ISAs), `vtest` (1 MiB `new[]` / `delete[]` + 1 MiB `.vram_bss`), `ps`, `free` (all frames free; count read from the board), `shm` at `0x61F00000`, an unknown command, and line editing (backspace, Left arrow, Up-arrow history). When the four `paged-*.elf` fixtures are seeded with `--app`, it also runs each fixture, a `code limit 4` LRU eviction/refill check, and a paged kill/cleanup check (46 checks default, 52 with all four paged fixtures); seeding the six overlay files (`paged-overlay-{arm,riscv}.elf` + `paged-ovl-{a,b}-{arm,riscv}.elf`) adds native and guest overlay-window runs (54 checks total). `test-shell.py ... --mat` additionally waits for both 1000×1000 solvers (up to 300 s each; raw swap Partition 2 required). |

`test-shell.py` uses the ARM apps `hello-arm vmem-arm prod-arm cons-arm` plus the
native two-thread app `<smp>` of each root; `mux.py --test` uses those and also
`quiet-arm` and `case-arm`. `<smp>` is `smp-arm.elf` on the ARM root and
`smp-riscv.elf` on the RISC-V root (a guest on Core 1 gets no threads). The
scripts choose it from the prompt. With `--root`, `--test` therefore
implies `--all` (Section 7.7). Without
`--root`, those apps must already be on the card.

`mux.py --test` runs first because it waits for the end of the boot, and it
leaves the shell in plain mode, which is what `test-shell.py` expects. Like
`--mux`, the tests need the serial port for themselves: close any other
terminal first. Each script can also be run alone:

```sh
tests/rp2350-unix-mixt/mux.py --test /dev/ttyACM0
tests/rp2350-unix-mixt/test-shell.py /dev/ttyACM0
tests/rp2350-unix-mixt/test-shell.py /dev/ttyACM0 --mat   # include the long solvers
```

### 7.5.1 Quick hardware test route (host, board and code-VMEM paged tests)

Prerequisites: the Pico 2 / WeAct board connected over CMSIS-DAP/SWD and
UART0 (USB serial), the microSD card inserted, and no other program holding
the serial port. The scripts auto-detect the serial device; if needed pass
`DEV=/dev/ttyACM0` (or your `ttyACM*`).

The host test tools are in `tests/rp2350-unix-mixt/`:

- `tests/rp2350-unix-mixt/mux.py` — split-screen TUI, Linux PTYs and the
  automated mux/kill/SHM test (`--test`).
- `tests/rp2350-unix-mixt/test-shell.py` — automated shell/FAT32/apps/
  library/code-VMEM shell test.
- `tests/rp2350-unix-mixt/term.py` — plain UART terminal.
- `tests/rp2350-unix-mixt/xfer.py` — push/pull/cmd over the shell prompt
  (`./shell.sh --cmd "..."` uses it).

Host tests (no board needed):

```sh
cd /home/dan/Downloads/PICO2/mmu-pico2

make -C tests/code-vmem test
# code-vmem host test: 191 checks, 0 failed

make -C tests/rp2350-unix-mixt/host test
# Host tests: 42 passed, 0 failed

make -C tests/rp2350-unix-mixt/paged all
# builds paged-{arm,riscv}, paged-main-{arm,riscv},
#        paged-overlay-{arm,riscv}, paged-ovl-{a,b}-{arm,riscv}
```

Check the code-VMEM configuration (both profiles commit `code_arena_kb = 64`,
i.e. 16 SRAM pages, carved from `s_sram`):

```sh
grep -A2 '"code_arena_kb"' os_config.json              # pico2
grep -A2 '"code_arena_kb"' os_config-weact-rp2350.json # weact-rp2350
```

Run the complete board tests with native and guest paged + overlay fixtures
seeded. Set `PAGED="$(pwd)/tests/rp2350-unix-mixt/paged"` and pass the ten
`--app` options (or just the four `paged-*`/`paged-main-*` files for 52
checks). `--root ... --test` builds and flashes (if the image changed),
resets the board, implies `--all`, and runs both suites. Add
`--board weact-rp2350` for the WeAct profile:

```sh
PAGED="$(pwd)/tests/rp2350-unix-mixt/paged"
APPS="--app $PAGED/paged-arm.elf --app $PAGED/paged-riscv.elf \
      --app $PAGED/paged-main-arm.elf --app $PAGED/paged-main-riscv.elf \
      --app $PAGED/paged-overlay-arm.elf --app $PAGED/paged-overlay-riscv.elf \
      --app $PAGED/paged-ovl-a-arm.elf --app $PAGED/paged-ovl-b-arm.elf \
      --app $PAGED/paged-ovl-a-riscv.elf --app $PAGED/paged-ovl-b-riscv.elf"

# Pico 2 ARM root:
./shell.sh --root arm --test $APPS

# Pico 2 RISC-V root:
./shell.sh --root riscv --test $APPS

# WeAct RP2350B (same pins/SD; 16 MB flash):
./shell.sh --board weact-rp2350 --root arm --test $APPS
```

If the serial port is not auto-detected:

```sh
DEV=/dev/ttyACM0 ./shell.sh --root arm --test --app ...
```

Force a reflash when the built image matches the last flashed one:

```sh
./shell.sh --root arm --flash --test --app ...
```

Expected results with the four paged + six overlay fixtures:

- `mux.py --test`: **19/19** (dynamic PTYs, SHM, keyboard/kill, all frames
  free in `free`, 0 SD errors).
- `test-shell.py`: **54/54** with all ten paged/overlay fixtures (**52/52**
  with the four `paged*` fixtures only, **46/46** without them, since those
  checks are optional).
- final line: `==> --test: both tests PASS`.
- The lean boot enters the interactive shell directly; it does not run the
  full PSRAM/52-app self-test. The code-VMEM self-test checks in `main.cpp`
  are compiled when `INTERACTIVE_SHELL=OFF` and `code_arena_kb > 0`.

The two scripts can also be run directly on the serial port (close other
terminals first):

```sh
python3 tests/rp2350-unix-mixt/mux.py --test /dev/ttyACM0
python3 tests/rp2350-unix-mixt/test-shell.py /dev/ttyACM0
# optional long 1000x1000 solvers:
python3 tests/rp2350-unix-mixt/test-shell.py /dev/ttyACM0 --mat
```

To test an already-running board without rebuilding or flashing:

```sh
./shell.sh --test     # runs mux.py --test + test-shell.py on the current image
./shell.sh --attach   # interactive shell prompt (term.py)
./shell.sh --mux      # split-screen TUI
```

Manual code-VMEM checks from the running shell (or with `./shell.sh
--cmd "..."`, which sends one command through `xfer.py`):

```text
codetest
code stats
code info
free
exec paged-arm.elf
wait
exec paged-riscv.elf
wait
exec paged-main-arm.elf
wait
exec paged-main-riscv.elf
wait
exec paged-overlay-arm.elf
wait
exec paged-overlay-riscv.elf
wait
code limit 4
exec paged-main-arm.elf
wait
code limit 0
flash check
```

Expected:

- `codetest` prints `page-in=OK value=42 loads=1 faults=1 free=OK`.
- Paged fixtures print `PAGED OK` / `PAGED MAIN OK`; the optional `wait`
  mode (`exec paged-main-arm.elf wait`) prints `PAGED WAIT` and can be
  stopped with `kill paged-main-arm.elf`.
- Overlay fixtures print `PAGED OVERLAY OK`: the base app reserves 8 pages
  (5 base + 8 overlay window), loads overlay A, switches to B at the same
  window address, then swaps cached A back; logical code is 5 + 8 + 8 = 21
  pages (84 KB) while only 13 of the 16 arena pages are reserved. Seed
  `paged-ovl-{a,b}-{arm,riscv}.elf` alongside the overlay main apps.
- `code stats` shows `Code Arena : 16 pages (64 KB)`, with `stubbed 0
  resident 0` and `free 16` after exit; `code limit 4` causes `evictions` >
  0 during a multi-page fixture run (LRU eviction/refill).
- `free` reports the SRAM code arena plus the usable arena/frames and
  effective pool:
  - Pico 2 ARM: `TLB Frames 160 KB (40/40)`, `Proc Pool 96 KB`,
    `Code Arena 64 KB`, `Cache Data 24 KB`;
  - Pico 2 RISC-V: `TLB Frames 128 KB (32/32)`, `Proc Pool 64 KB`,
    `Code Arena 64 KB`;
  - WeAct ARM / RISC-V: `TLB Frames 160 KB (40/40)` / `128 KB (30/30)`,
    `Proc Pool 96 KB` / `56 KB`, `Code Arena 64 KB`.
- `flash check` reports `OK`; it verifies the per-page CRC-32 manifests in
  persistent `dyn-share-objhdr-v5` app-store entries (including overlay
  entries).
- With `code_arena_kb = 0` (off), `codetest` and `code` print a disabled
  message and `UNIX_CODE_PAGED` apps run through the ordinary loader/cache
  path; the code-VMEM host test still passes 191/191.

**Hardware results recorded for this branch:** on a standard 4 MB Pico 2
board, both ARM and RISC-V roots (with `code_arena_kb = 64`) ran the native
and guest `paged-*.elf` / `paged-main-*.elf` fixtures, native and guest
`paged-overlay-*.elf` overlay fixtures (A/B/cached-A switching, guest
overlay Flash write accepted through the RPC park loop), cached entry reuse,
`code limit 4` LRU eviction/refill, paged `wait`/kill cleanup, and
`flash check` CRC verification; `mux.py --test` was 19/19 and
`test-shell.py` 54/54 with all ten fixtures on both roots.

### Overlay-specific tests and coverage

The overlay support has dedicated tests at four levels; the same fixture
sources and checks are used on the no-PSRAM and PSRAM projects.

- **Core unit test** (`tests/code-vmem/test_code_vmem.c`,
  `test_overlay_remap()`): allocates an 8-page span with an overlay window,
  remaps window pages 4..7 to a new backing, verifies main fixed/RX pages
  stay resident across the remap, verifies window pages start as trap stubs
  and fault in with the new bytes, swaps a second overlay under an eviction
  limit and checks previously resident overlay pages become trap stubs
  again, rejects invalid remaps (too many used pages, window past span end,
  unknown ISA/owner), frees the span and verifies every page returns to the
  free pool.
- **A/B/A fixture** (`tests/rp2350-unix-mixt/paged/overlay_main.c`,
  `overlay_a.c`, `overlay_b.c`): the base app reserves 5 pages + an 8-page
  overlay window (13 pages). Two 8-page read-only overlay images (six
  page-aligned helpers + `overlay_entry` + one aligned `.rodata` tag
  `OVLA`/`OVLB`) link for the same window address. The base checks its own
  functions, loads A, checks its result, switches to B at the same address
  and checks its result, reloads cached A and checks it again, verifies
  the combined base+A+B+A result and prints `PAGED OVERLAY OK`; distinct
  error codes identify each failing step. The fixture is 21 logical pages
  (5 + 8 + 8).
- **Boot/runtime self-test:** runs the native overlay app A/B/A, runs it a
  second time for cached overlay reuse, checks the arena is left with all
  pages free / 0 resident / 0 stubbed after exit, runs the guest overlay
  app and guest overlay images through `RV_RPC_OVERLAY_LOAD`, and runs
  `flash check` to verify paged and overlay Flash entries and their per-page
  CRC manifests.
- **Shell test:** `test-shell.py` runs `paged-overlay-arm.elf` and
  `paged-overlay-riscv.elf` and requires `PAGED OVERLAY OK`; with all ten
  paged/overlay fixtures seeded it reports 54/54 (52/52 with only the four
  base paged fixtures).

Not yet covered by dedicated automated negative/fault-injection tests:
deliberately corrupting an overlay Flash page CRC, requesting an overlay
with the wrong ISA / missing `UNIX_CODE_OVERLAY` / writable data / a
too-small window, running `exec` directly on an overlay ELF, or using a
pointer into the previous overlay after a switch (invalid by design; the
unit test checks old pages become trap stubs). Those runtime diagnostics
exist, but are currently covered by code review rather than separate
failing-board tests.

How to run them from `/home/dan/Downloads/PICO2/mmu-pico2`: the host and
fixture build commands and the ten-`--app` board test commands are in
§7.5.1 above (`make -C tests/code-vmem test`, `make -C tests/rp2350-unix-mixt/paged all`,
`./shell.sh --root arm|riscv --test $APPS`). The expected shell result with
all ten fixtures is `test-shell.py` **54/54** and `mux.py --test`
**19/19**, with `PAGED OVERLAY OK` from the native and guest overlay
fixtures; manual overlay check: `exec paged-overlay-arm.elf` / `wait` and
`exec paged-overlay-riscv.elf` / `wait`, then `free` and `flash check`.

## 7.6 Files without reflashing

```sh
./shell.sh --push myapp-arm.elf [NAME]   # PC -> SD card (FAT32)
./shell.sh --pull NAME [local]       # SD card -> PC
./shell.sh --cmd "ls"                # one shell command, print the reply
```

`xfer.py` (in `tests/rp2350-unix-mixt/`) uses two shell commands of the
board:
- **push:** `rx NAME SIZE`. It sends the file in 64-byte chunks, each with a
  CRC32 and ACK/NAK retry. The board checks a CRC32 of the whole file before
  it writes it to FAT32.
- **pull:** `tx NAME`, the same way back.
- **cmd:** runs one shell command and prints the reply.

The OS keeps running meanwhile: a pushed app can be run with `exec` at once.

There are three ways to get a file onto the board:

| Way | Reflash? | Notes |
|---|---|---|
| `xfer.py push` (`./shell.sh --push FILE [NAME]`) | no | over the serial line; the card stays in the board; at most the largest free block of the board's SRAM pool per file (`rx` borrows it; `xfer.py` stops above the smaller root's pool from the selected JSON: 128 KB on `pico2`, 120 KB on `weact-rp2350`; the board still answers `RX_ERR` with its real limit) |
| SD card in a PC card reader | no | partition 1 is ordinary FAT32: copy the files, put the card back, reset the board; no size limit |
| built into the firmware (`./shell.sh --root … --app FILE`, Section 7.7) | yes | the way `hello-arm.elf` … `mat-riscv.elf` get there |

Rules for files on the card:

- **Long names.** The board's FAT32 code reads and writes long names (up
  to 63 characters) in the root folder; a name matches in any case, and a
  file can also be named by its 8.3 short name (`HELLO-~1.ELF`). Apps are
  `name-arm.elf` / `name-riscv.elf`, libraries `name-arm.lib` /
  `name-riscv.lib` (`docs/libraries.md`). Wildcards in `rm` match the long
  name and are case-insensitive: `rm *.ELF` also removes `hello-arm.elf`.
- **Not the names of apps built into the image.** At every boot `main.cpp`
  writes the apps built into the image (`--all`, `--apps`, `--app`) again,
  without checking first. A file with one of those names is replaced at the
  next boot. Other names stay, whichever way they got there. By default the
  image seeds the 58 files above, so those names are replaced; with
  `--apps none` no seeded app is replaced.
- **Partition 2 is swap.** It is the 1 GB swap area, not a file system: do
  not format or write it from the PC.
- **One program on the serial port.** `xfer.py` needs the port for itself
  and the board in plain mode: quit `--mux` / `--pty` first.

## 7.7 Choosing the apps on the SD card: `--all`, `--apps`, `--app`

**By default, `shell.sh` seeds all built-in apps, both `mat` solvers, the
shared-library test apps and their `.lib` fixtures (58 files).** They are
built into the image, and `main.cpp` writes them to FAT32 at every boot:

```sh
./shell.sh --root arm                                   # all seeded files (default)
./shell.sh --root arm --all                             # same
./shell.sh --root arm --apps "hello-arm mat-arm mat-riscv"     # only these built-in apps
./shell.sh --root riscv --app ../myapp-arm.elf              # only your app
./shell.sh --root arm --apps "hello-arm hello-riscv" --app ~/x/a-arm.elf --app ~/x/b-arm.elf
```

- **`--all` (and default)**: all 58 seeded files:
  - 14 built-in apps: `hello`, `vmem`, `smp`, `prod`, `cons`, `quiet`, `case`
    for both ISAs (7 each);
  - 6 solvers: `mat-arm.elf`/`mat-riscv.elf` (1000×1000; 16 KB stack),
    `smp_mat_clean_arm.elf`/`smp_mat_clean_rv.elf` (portable C) and
    `smp_mat_cpp_arm.elf`/`smp_mat_cpp_rv.elf` (portable C++) two-thread
    parallel block solvers;
  - 2 `shm_cpp` apps: `shm_cpp_prod-arm.elf` / `shm_cpp_cons-riscv.elf`
    (portable C++ shared-memory producer/consumer example);
  - 14 shared-library test apps: `sa`, `sb`, `sh-cppsh`, `cb`, `shx`,
    `myl-fmif-myl1-myl2`, `pc-prov-cons` for both ISAs;
  - 22 `.lib` fixtures for both ISAs: `shp`, `shq`, `shc`, `cppsh`, `cbk`,
    `fmif`, `myl1`, `myl2`, `prov`, `cons`, `m`.
  Total: **58 seeded files** (36 apps + 22 libraries, plus `README.TXT`
  written separately). CMake `APPS` names are the case-insensitive file
  stems without `.elf` (e.g. `sa-arm`, `myl-fmif-myl1-myl2-riscv`).
- **`--test` with `--root` implies `--all`**: the board tests run the seeded
  apps. `--test` without `--root` builds nothing; it tests the running board.
- **`--apps "LIST"`** (CMake `APPS`): names of built-in/test apps, separated
  by spaces or commas. Case and the `.elf` extension do not matter. `all`
  means all apps + libraries; `none` seeds no files. An unknown name stops
  the configure step and lists the known names.
- **`--app FILE`** (CMake `EXTRA_APPS`, a `;` list of absolute paths; can be
  repeated): a prebuilt app or library, written to the card under its file
  name. A relative path is taken from the folder `shell.sh` is called from.
  The name is at most 63 characters of letters, digits, `-` and `_`, with one
  dot (`myapp-arm.elf`), and must not duplicate a seeded name or `README.TXT`.
  With the streamed flash cache on, a seeded app file is limited by the
  app store (`app_store_mb × 1024 × 1024`: 1 MB `pico2`, 12 MB
  `weact-rp2350`); a cache-off/fallback build instead limits it to the
  root's SRAM pool − 1 (163,839 B ARM, 131,071 B RISC-V). Libraries may be
  up to 1 MB. Pushed files are limited by the free pool block (`xfer.py`
  caps at 128 KB on `pico2`, 120 KB on `weact-rp2350`).
- **Only the chosen apps/libraries are compiled** and put in flash. The boot
  log lists the seeded apps under `Installed apps (N):` and their `.lib`
  files alongside them.
- **They are rewritten at every boot.** Files already on the card with
  other names stay until you `rm` them. `rm` takes several names and
  wildcards `*` / `?` (e.g. `rm *.LOG`).
- **`README.TXT`** (a one-line banner) is written at every boot. It is not
  an app.
- **The lean boot does not run the full PSRAM/flash self-test**; the board
  tests are `./shell.sh --test` (`mux.py --test` + `test-shell.py`). The
  full self-test code remains in `main.cpp` (and includes the code-VMEM
  checks when built with `INTERACTIVE_SHELL=OFF` and `code_arena_kb > 0`).
- `shell.sh` always passes `-DAPPS=... -DEXTRA_APPS=...` (`all` and empty
  by default), so a list from an earlier build does not stay in the CMake
  cache. When you call `cmake --preset` yourself, the CMake default is
  `APPS=all`.

## 7.8 Limits of streamed loading

Streaming removes the 256 KB code-staging limit for cached apps, but not
every limit:

- **SCL patch 0007 limits:** `MAX_SECTIONS = 64`, `MAX_SET = 16` (app + at
  most 15 libraries); code must stream into one contiguous final range in
  ascending run-address order (the sorted `.ARM.exidx` is appended at its
  end; no scatter/back-patch); the caller supplies relocation `scratch`
  (≥32 B), `exidx` scratch (8 B per entry, 4-byte aligned) and RAM for
  writable data. The loader is freestanding (no heap), applies only
  supported non-PIC ARM/RISC-V relocations (no GOT/TLS), and does not
  register unwind tables, run constructors or commit/roll back store
  metadata. Sources are random-access `byte_source`s (FAT with one sector
  cache, or a flash-XIP memory view) and must stay valid for later
  symbol/section queries. Loads are serialized.
- **Fallback still needs RAM:** cache-off/failed loads and
  `UNIX_CODE_IN_SRAM` still read the whole file plus library files into the
  SRAM pool's largest free block; on no-PSRAM profiles there is no PSRAM
  app area.
- **RAM still needed:** cached apps need a globals block in the 24 KB SRAM
  cache region plus heap + stack in the SRAM arena; fallback needs the
  whole file/linked image in one pool block. Defaults: usable TLB/pool arena 160 KB
  ARM / 128 KB RISC-V `pico2` (40/32 × 4 KB frames idle) plus 64 KB SRAM
  code arena, and 160 KB ARM / 120 KB RISC-V `weact-rp2350` (40/30 frames)
  plus 64 KB code arena, TLB floor 64 KB (16 frames); configured pools
  160/128 KB (`pico2`, effective 96/64 KB), 160/120 KB (`weact-rp2350`,
  effective 96/56 KB); 48 SRAM 2 KB page tables (96 KB); 32 KB swap bitmap; 24 KB cache globals; `max_procs`
  3 (`pico2`) / 5 (`weact-rp2350`), guest mailbox up to 11, 8 app
  terminals.
- **Store and seeding limits:** `pico2` app store 1 MB at `0x10300000`
  (`flash_data_files=0`); `weact-rp2350` 12 MB at `0x10400000`
  (`flash_data_files=1`, `flash put`/data files enabled). Both have 256
  directory entries (253 usable, two 16 KB copies), 4 KB extents, at most
  48 cached-app entries, one flash instance of an app at a time, seeded
  `.lib` ≤ 1 MB, seeded app ≤ app-store size (kernel and `rv_sup_xip` must
  fit below the store); `xfer.py --push` ≤128 KB `pico2` / 120 KB
  `weact-rp2350` (`rx` borrows the largest free pool block, so it may be
  smaller).
- **Flash/code costs:** cache misses erase/program flash and park Core 1
  per XIP-off sector (up to ~81 ms erase; typed UART can be lost); cached
  code runs XIP from flash (slower on XIP-cache miss than SRAM) and cannot
  run from VRAM.
- **Validation:** Linux host gate 42 passed / 0 failed (including `huge`);
  portable code-VMEM host test `make -C tests/code-vmem test` 191/191.
  On a WeAct RP2350B (16 MB flash), all four profile/root images boot and
  pass `mux.py --test` 19/19 and `test-shell.py` 46/46 (52/52 when the four
  paged fixtures are seeded, 54/54 with the overlay fixtures too); with
  `code_arena_kb = 64` on a Pico 2 board the native/guest paged and overlay
  fixtures, cached reuse, LRU eviction/refill, paged kill cleanup and
  `flash check` page CRCs all passed. Optional `huge`
  fixture source is in `tests/rp2350-unix-mixt/huge/` (8,000 functions +
  32,768-word table; loaded ~306,944 B ARM / 363,614 B RISC-V; file
  587,388 B / 687,192 B). **It is not in the default 58-file seed, so a
  normal flash does not put it on the board.** Build with
  `make -C tests/rp2350-unix-mixt/huge`, then either copy both `.elf` files
  to the FAT32 SD card root with a card reader (no reflash) or embed them
  with `./shell.sh --app ...` (reflash; changes image-end addresses).
  `--push` is below their size limit (128 KB `pico2` / 120 KB WeAct).
  `test-shell.py` auto-detects `huge-arm.elf` and runs both `huge` apps
  when present; otherwise those two checks are skipped.

# 8. Folder layout

The detailed component map and build-configuration reference is
[`docs/code_organization_and_build.md`](docs/code_organization_and_build.md),
which also lists the project skills and agent under `.opencode/` (§10).
The short tree below is the orientation view.

```
package.json                pinned xPack tools  ->  xpacks/.bin  (xpm install)
CMakeLists.txt              options, µOS++ packages, the OS image
CMakePresets.json           presets arm / riscv / weact-arm / weact-riscv -> build/{arm,riscv,weact-arm,weact-riscv}
cmake/toolchains/           arm-none-eabi-gcc.cmake, riscv-none-elf-gcc.cmake (from the µOS++ tests)
cmake/board-rp2350-*.cmake  micro-os-plus::board of each root
cmake/guest-apps.cmake      apps, solvers, shared-library fixtures/tests, rv_sup / arm_sup, seed header
cmake/gen-lib-loc.py        localizes libunix/libgcc symbols in .lib fixtures
cmake/seed-apps.py          writes seed_apps*.h
cmake/os-config.cmake       selected os_config*.json -> gen/os_config.h (Section 6.6)
os_config.json              the OS constants for pico2: processes, SRAM pool, stacks, frames, app area, flash
os_config-weact-rp2350.json the OS constants for weact-rp2350 (same schema, 16 MB flash, larger SRAM resources)
scripts/clone-deps.sh       clone + patch procedure (µOS++ and SCL)
scripts/format-sdcard.sh    prepares the SD card (FAT32 + 1 GB swap)
patches/micro-os-plus-iii/  the six µOS++ patches (kernel, PSRAM, multicore)
patches/SCL-shared-new/     the seven SCL reloc patches (load_no_init, module::used, RISC-V,
                            split code/data, module groups, ext_first lookup order,
                            streamed split-set)
patches/elf32_read_parse-new/  the common-elf-reader patch (THM_JUMP24)
tlb_smmu/                   libtlb_smmu (include/, src/, CMakeLists.txt)
tests/rp2350-unix-lite/     main.cpp (the OS, both roots), fat32, unix_abi.h, unix.ld,
                            libunix/, apps/ (app_elf.ld), apps_rv/, rv_sup/
tests/rp2350-unix-mixt/     elf-app.mk, arm_sup/, shared/, solver/, shm_cpp/, calc/, oper/, tpc/, tpc-split/, cppdemo/, cppeh/,
                            uosapi/, fmap/, insram/, big/, huge/, libs/,
                            root-rv/ (unix_rv.ld, include/),
                            mux.py, xfer.py, term.py, test-shell.py
shell.sh                    build + flash + terminal / board tests
README.md                   this document (PDFs can be generated with docs/build-pdf.sh)
docs/                       ABSTRACT, ABSTRACT_explained, TLB-SMMU-MIXT, new_app,
                            cpp_apps_design, elf_combinations, psram_flash_apps_design,
                            code_organization_and_build, dynamic_design, libraries,
                            figures/, build-pdf.sh
diagrams/                   address-space, tiers, fault-flow, libs, multiapp, flash,
                            overview, pool, sram, sharedlib (DOT + SVG)
execution_steps_figures/    SVG figures for execution_steps.md
.opencode/skills/           project skills: pico2-unixmixt-dev, unixmixt-portable-app,
                            unixmixt-dyn-dev, unixmixt-docs-and-tests
.opencode/agents/           project agents: unixmixt-app-builder, unixmixt-os-developer
xpacks/                     (not in git) the linked tools
build/xpacks/               (not in git) the µOS++ and SCL clones
build/arm, build/riscv      (not in git) the two builds
```

## 8.1 `tests/rp2350-unix-lite/`: the OS, despite the name

The folder holds **the OS itself**, not an old test. It is the "lite" part
of the original tree (`mmu/tlb_smmu/tests/rp2350-unix-lite`), on which
RP2350-UnixMixt was built, copied with its original name. The build cannot
work without it:

| File / folder | Used by | What it is |
|---|---|---|
| `main.cpp` | `CMakeLists.txt` (both roots) | the OS: shell, process table and SRAM pool, system calls (`g_unix_api`), Core 1 switching, boot self-test |
| `fat32.cpp`, `fat32.h` | `CMakeLists.txt` | the FAT32 driver for SD partition 1 |
| `unix.ld` | `CMakeLists.txt` (ARM root) | the linker script of the ARM root (the RISC-V root uses `tests/rp2350-unix-mixt/root-rv/unix_rv.ld`) |
| `unix_abi.h` | the OS, libunix, the supervisors | the app ABI: the `unix_api_t` table and the argument block |
| `libunix/` | `cmake/guest-apps.cmake`, the example Makefiles (`elf-app.mk`) | the C library of the apps, for both ISAs: `crt0` (`main (argc, argv)`), `printf`, strings, the calls into the OS |
| `apps/*.c`, `apps/ipc_ring.h`, `apps/app_elf.ld` | `cmake/guest-apps.cmake`, the example Makefiles (`app_elf.ld`) | the 7 built-in ARM apps and the `.ELF` app linker script (both ISAs) |
| `apps_rv/*.c` | `cmake/guest-apps.cmake` | the 7 built-in RISC-V apps |
| `rv_sup/` | `cmake/guest-apps.cmake` (ARM root) | the RISC-V guest supervisor (`rv_sup.c`, `rv_entry.S`, `rv_sup.ld`); `rv_bridge.h` gives the mailbox |

The original tree also had `apps/calc.c`, an ARM FPU demo app that was
never part of the normal build (only an optional `make app-calc` target).
It is now an example of its own, `tests/rp2350-unix-mixt/calc/`, with a
`Makefile` like the others.

The example apps in `tests/rp2350-unix-mixt/` (`calc/`, `oper/`, `tpc/`,
`tpc-split/`, `cppdemo/`, `cppeh/`) use this folder as their `SDK`
(`make SDK=...`), through `elf-app.mk`: libunix, `unix_abi.h` and
`apps/app_elf.ld`. The ARM image
also keeps the name: `build/arm/rp2350-unix-lite.elf`.

# 9. Differences from the Makefile build in `mmu/tlb_smmu/tests/`

| | Makefile build | This build |
|---|---|---|
| Kernel and ports | local copies (Desktop), the cortexm and rp2xxx copies via xpacks symlinks | dan-maio's branches and SCL, cloned and patched |
| Board files | Desktop kernel, and the old riscv `test/boards/pico2` | the dan-maio kernel's `tests/platforms/cortexm-pico2`, `riscv-pico2` (the Arm ones identical; on RISC-V, `clocks.cpp` and `uart.hpp` are newer) |
| RISC-V `__ARM_EABI__` workaround | `-D__ARM_EABI__` + `riscv-eabi-compat.h` | not needed: the kernel sets `OS_BARE_METAL` for RISC-V |
| `libtlb_smmu` | `libtlb_smmu.a` / `libtlb_smmu_rv.a`, `--whole-archive` | INTERFACE target, compiled into the image; placed in SRAM by object path |
| Tools | absolute paths in the Makefiles and `shell.sh` | xPacks of `package.json`, in `xpacks/.bin` |
| Build folders | one per clock / SD mode (`build-arm-interactive-250000-spi42`, ...) | one per root/profile (`arm`, `riscv`, `weact-arm`, `weact-riscv`); options reconfigure it |
| Apps | the original tree's own format | `.ELF` relocatable objects, loaded by `scl::reloc` (Section 6.4) |

# 10. When something goes wrong

| Message | Cause | Fix |
|---|---|---|
| `xpacks/.bin/... is missing: run 'xpm install' first.` | tools not installed | `xpm install` |
| `The compiler is ..., not the xPack in .../xpacks/.bin` | an old build folder, or no preset | `cmake --fresh --preset <root>` |
| `... micro-os-plus-iii is missing: run scripts/clone-deps.sh first.` | µOS++ not cloned | `scripts/clone-deps.sh` |
| `ERROR: the kernel patches do not apply` | another kernel branch | refresh the patches (Section 5.3) |
| `ERROR: OpenOCD not found` | `xpm install` failed, or a wrong `OPENOCD` | `xpm install`; unset `OPENOCD` |
| `ERROR: flashing failed` + OpenOCD log | probe not connected, or the chip is locked up | check the cable; a rescue reset is part of the next attempt |
| `--mux`: `board did not respond` | another program has the serial port open | close it and try again |

The full handbook of the OS (shell, terminals, OpenOCD, writing apps) is
`docs/TLB-SMMU-MIXT.md`. The overview is `docs/ABSTRACT.md`.
