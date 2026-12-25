---
title: "Pico 2 / WeAct no-PSRAM port: profiles, memory, build and test reference"
subtitle: "Profile summary, memory/flash/SD layouts, build/flash/test commands and validation for /home/dan/Downloads/PICO2/mmu-pico2"
date: "22 December 2026"---

# RP2350-UnixMixt on Pico 2 and WeAct RP2350B (lean, no PSRAM)

This directory is the no-PSRAM port of `micro-os-tlb-smmu-elf-opt` from the
Waveshare RP2350-PiZero (RP2350B, 16 MB Flash, 8 MB PSRAM). The same source
tree builds **two board/resource profiles**, selected by `BOARD_PROFILE`
and two JSON parameter files:

- **`pico2` (default)** — standard **Raspberry Pi Pico 2 (RP2350A)**:
  `os_config.json`, **4 MB QSPI Flash** (`0x10000000`–`0x103FFFFF`),
  UART0 GPIO0/1, at most 3 processes, SRAM pools 160/128 KB, apps run
  from flash (1 MB app store) with a 24 KB SRAM cache-globals region, and 48
  SRAM 2 KB page tables (96 KB) for the 32 MB VRAM window.
- **`weact-rp2350`** — **WeAct RP2350B Core Board (16 MB Flash, no PSRAM)**:
  `os_config-weact-rp2350.json`, **16 MB QSPI Flash**
  (`0x10000000`–`0x10FFFFFF`), UART0 GPIO0/1, at most 5 processes, defaults
  12/6/3 KB, SRAM pools 160/120 KB, apps run from flash (code and linked
  libraries in flash, globals in the 24 KB SRAM cache region) and
  **flash data files** enabled in the 12 MB app store.

Both profiles have **520 KB SRAM**, **no PSRAM**, **microSD over SPI0**
(external 6-pin adapter, as in
`/home/dan/Downloads/PICO2/sd-card-pico2/`), **UART0 at 115200 8N1**, and
the **onboard LED on GPIO25**. The PSRAM bring-up and PSRAM-dependent
areas (PSRAM app area, fast swap tier, PSRAM heap, PSRAM library windows)
are compiled out by `PICO2_NO_PSRAM=1`; the flash app store, the global
fixed-VA `.unix_share` library units and the flash `.lib` copies work
without PSRAM.

**Code and data, the rule (as on the PiZero, `docs/big_code_and_data.md`):**
code runs only from flash (XIP). App and library files stay on the SD card;
`exec` links the app and the libraries it uses (chosen from their symbol
tables on the card) into the flash app store, then runs it there. Globals go
to the 24 KB SRAM cache-globals region, heap and stack to the SRAM pool. Big
data lives in VMEM (32 MB window, SRAM frames, SD swap partition). There is
no RAM loader: an app that cannot be placed in flash does not run
(`exec: cannot run 'X' from flash: <reason>`).

## Two build profiles (same source, selected JSON)

| | `pico2` (default) | `weact-rp2350` |
|---|---|---|
| JSON parameters | `os_config.json` | `os_config-weact-rp2350.json` |
| Configure/build presets | `arm`, `riscv` | `weact-arm`, `weact-riscv` |
| Build folders | `build/arm`, `build/riscv` | `build/weact-arm`, `build/weact-riscv` |
| `shell.sh` selector | `--board pico2` (default) | `--board weact-rp2350` |
| Flash / app store | 4 MB, 1 MB at `0x10300000` | 16 MB, 12 MB at `0x10400000` |
| OpenOCD `FLASHSIZE` | `0x400000` | `0x1000000` |
| UART0 TX / RX | GPIO0 / GPIO1 (`uart_tx_pin=0`, `uart_rx_pin=1`) | GPIO0 / GPIO1 (`uart_tx_pin=0`, `uart_rx_pin=1`) |
| LED | GPIO25 (`led_pin=25`) | GPIO25 (`led_pin=25`) |
| microSD | SPI0 GPIO16–19, 12 MHz | SPI0 GPIO16–19, 12 MHz |
| SRAM TLB/pool arena | floor 64 KB (`frames_min_kb = 64`) + pool 160 KB ARM / 128 KB RV (56 / 48 frames when the pool is empty) | floor 64 KB + pool 160 KB ARM / 120 KB RV (56 / 46 frames) |
| Processes | at most **3** (`max_procs`, a cap on dynamic admission; up to 16 descriptors) | at most **5** |
| App defaults (stack / heap / thread stack) | **8 / 4 / 2 KB** | **12 / 6 / 3 KB** |
| µOS++ API threads per process | 1 | 2 |
| SRAM process pool | **160 KB ARM / 128 KB RISC-V** | **160 KB ARM / 120 KB RISC-V** |
| Flash app cache / data files / `.lib` cache | app cache **enabled**, data files **disabled**, library-file cache **enabled** | all three enabled (`flash_data_files=1`) |
| SRAM cache globals | **24 KB** (`flash_cache_globals_kb=24`) | **24 KB** (`flash_cache_globals_kb=24`) |
| Page-table pool / VRAM window | 48 × 2 KB = **96 KB SRAM** / **32 MB** (SHM at `0x61F00000`) | same 48 tables / 32 MB |
| Fixed shared-VA data window | **4 MB** `0x61B00000`–`0x61EFFFFF` | **4 MB** `0x61B00000`–`0x61EFFFFF` |
| Default seed set | **64 files** (`APPS=all`; `--all` adds `bigcpp`, `guard`, `files`: 76) | **64 files** (76 with `--all`) |
| PSRAM | none | none |
| Image end (`--all`, 76 files) | ARM `0x1013b32c`, RISC-V `0x1014d8c0` | ARM `0x1013be54`, RISC-V `0x1014e410` |

Native app/worker threads are created with a one-shot placement hint for
an idle online core (then immediately restored to `AFF=0+1`), so two apps
spawned together start on different cores when both are idle and remain
unpinned afterwards.

Shared libraries (`.lib`) work without PSRAM on both profiles. Raw `.lib`
files are cached in the app store (`FK_LIBFILE`). On the flash-cache path
SCL patch 0007 streams the
app and its per-app libraries into a flash extent and the code runs XIP;
the `.data`/`.bss` globals live in a block reserved in the 24 KB SRAM
cache-globals region (`flash_cache_globals_kb=24`). A library marked
`.unix_share` is linked once as a global `FK_LIBSHARE` unit: its code is in
flash and its data template is in the extent, mapped at the fixed 4 MB VA
window `0x61B00000`–`0x61EFFFFF` (copy-on-write private pages per process).
Libraries that are not `.unix_share` are linked with the app in its entry
(there is no PSRAM library window).
Both profiles keep the 32 MB window and SHM at `0x61F00000`, while WeAct
gives more process slots, larger default stacks/heaps/threads, a 12 MB app
store and flash data files.

## Wiring (standard Pico 2, `pico2` profile)

| Adapter | Pico 2 GPIO | Physical pin |
|---|---:|---:|
| MISO / DO | GPIO16 | 21 |
| CS | GPIO17 | 22 |
| SCK | GPIO18 | 24 |
| MOSI / DI | GPIO19 | 25 |
| VCC | 3V3(OUT) | 36 |
| GND | GND | 38 (any GND) |

SD card: FAT32 Partition 1 (MBR type `0x0C`, label `RP2350DATA`, 4 MiB aligned,
as produced by the `sd-card-pico2` test). A raw swap Partition 2 (type `0x82`)
is **optional**: if absent, the OS boots with no swap and works within the
SRAM arena frames (56 Pico 2 ARM / 48 Pico 2 RISC-V / 56 WeAct ARM / 46
WeAct RISC-V). Big-data apps such as `bigcpp` and the `mat` solvers need the
swap partition. To create a two-partition card with
1 GB raw swap, run `sudo ./scripts/format-sdcard.sh /dev/sdX 1024` (erases the
card).

For the **WeAct RP2350B (`weact-rp2350`)** profile, UART0 is on the same
pins as Pico 2: **GPIO0 (TX) / GPIO1 (RX)**, LED GPIO25. Keep microSD on
SPI0 **GPIO16–19**. The onboard 16 MB QSPI Flash is addressed with OpenOCD
`FLASHSIZE 0x1000000`. Both board profiles use the same UART0 and SD
partition layout.

## What changed from `micro-os-tlb-smmu-elf-opt`

### No PSRAM

- **L2 page tables move to SRAM**: both JSON profiles set `l2_tables = 48`
  (48 × 2 KB = 96 KB SRAM: 32 tables for the 32 MB window plus extra
  per-space L1/VMA tables), giving a **32 MB virtual window**
  (`0x60000000`–`0x61FFFFFF`, the top 1 MB is the global SHM window at
  `0x61F00000` and the 4 MB fixed shared-library data window is
  `0x61B00000`–`0x61EFFFFF`). The 256 MB PSRAM-window default is gone.
- The PSRAM bring-up/QMI tuning code is compiled out (`PICO2_NO_PSRAM=1`);
  the PSRAM app area, PSRAM library windows, PSRAM heap and fast tier are
  unused.
- **Streamed flash code cache works without PSRAM**: SCL patch 0007
  (`measure_split_set_no_init` / `load_split_set_stream_no_init`) streams
  code and exports from the FAT file / cached `.lib` byte sources directly
  into a flash extent; cached apps run XIP from flash and their globals live
  in the 24 KB SRAM cache-globals region (`flash_cache_globals_kb=24`).
  `pico2` has the cache enabled in its 1 MB app store (data files remain
  disabled); `weact-rp2350` has the cache and flash data files enabled in
  its 12 MB app store. There is no RAM loader.
- **Shared libraries (.lib) work without PSRAM**: raw `.lib` files are
  cached in the app store (`FK_LIBFILE`); `.unix_share` libraries become
  global fixed-VA `FK_LIBSHARE` units (fixed data window 4 MB at
  `0x61B00000`); other libraries link with the app in its flash extent. Constructors and destructors run for
  all of them; the shared-library fixtures test apps from
  `tests/rp2350-unix-mixt/libs` are built by CMake for both ISAs.
- **SRAM budget** (`os_config.json`, `pico2` profile):
  - TLB floor **64 KB** (`frames_min_kb: 64`) + SRAM process pool
    **160 KB ARM / 128 KB RISC-V** in one arena (56 / 48 × 4 KB frames when
    the pool is empty)
  - max processes: **3** (`max_procs`)
  - defaults: 8 KB main stack, 4 KB heap, 2 KB second-thread stack
  - 96 KB SRAM L2 page-table pool (48 tables), 24 KB SRAM cache globals
- **WeAct profile SRAM budget** (`os_config-weact-rp2350.json`):
  - TLB floor **64 KB** (`frames_min_kb: 64`) + SRAM process pool
    **160 KB ARM / 120 KB RISC-V** in one arena (56 / 46 frames)
  - **24 KB SRAM cache-globals region** (`flash_cache_globals_kb: 24`)
    for cached apps' `.data`/`.bss` and library headers/globals
  - max processes: **5** (`max_procs`)
  - defaults: **12 KB** main stack, **6 KB** heap, **3 KB** second-thread stack
  - µOS++ API threads per process: **2** (`uos_threads_per_proc: 2`)
  - 96 KB SRAM L2 page-table pool (48 tables), same 32 MB window/SHM
- `.vram_bss` scratch is reduced from 16 MB to 1 MB; `vtest` tests 1 MB.

### Flash: 4 MB (Pico 2) or 16 MB (WeAct)

- Linker scripts `tests/rp2350-unix-lite/unix.ld` and
  `tests/rp2350-unix-mixt/root-rv/unix_rv.ld` take `FLASH LENGTH` from
  `FLASH_MB` in the selected JSON (`__os_flash_len`: 4 MB or 16 MB).
  On the RISC-V root (`unix_rv.ld`), `.data.amo` / `.bss.amo` (the port's
  AMO lock word `smp_klock`) now fold into the normal `.data` / `.bss`
  sections instead of the PSRAM-only `.psram_ram` copy section, because the
  RISC-V board target does not compile `psram.cpp`.
- ARM root `rv_sup_xip` (RISC-V guest C++ runtime) moved from `0x103F0000`
  to `0x102F0000` (64 KB slot below either app store); updated in
  `rv_bridge.h`, `guest_bridge.h`, `rv_sup.ld` and `unix.ld`.
- `pico2`: 1 MB app store at `0x10300000`–`0x103FFFFF` holds the streamed
  app cache (`FK_APP`), raw `.lib` copies (`FK_LIBFILE`) and shared
  fixed-VA library units (`FK_LIBSHARE`); flash data files remain disabled
  (`flash_data_files=0`).
- `weact-rp2350`: **12 MB app store active at `0x10400000`–`0x10FFFFFF`**
  (matches the upstream 16 MB layout); `free` and the flash writer see
  16 MB. First `exec` of an app streams its code and needed libraries into a
  flash extent and writes the globals template; later `exec`s run in place
  from flash (globals copied into its reserved SRAM cache block). Shared
  library files are also copied into the app store (as `FK_LIBFILE`) and
  pinned during linking. `flash put FILE [NAME]` reads a FAT32 file into an
  SRAM block and writes it into the store; `sys_flash_map`, `sys_flash_mmap`,
  `sys_flash_mmap_rw` work from flash data files.
- Default seeded files (**64**): 14 built-in apps (7 × both ISAs), both
  1000x1000 `mat` solvers, `smp_mat_clean` and `smp_mat_cpp` (ARM/RISC-V),
  `shm_cpp` producer/consumer, 16 shared-library test apps (`myl`, `pc`,
  `sh`, `cb`, `sa`, `sb`, `shx`, `alt` × both ISAs) and 26 `.lib` fixtures
  (`fmif`, `myl1`, `myl2`, `prov`, `cons`, `shc`, `cbk`, `alt1`, `alt2`,
  `shp`, `shq`, `cppsh`, `m` × both ISAs). The mat test apps declare a 16 KB stack; all
  other apps use the profile defaults. `--all` adds `bigcpp` (the app and
  its three libraries, both ISAs: 76 files).

### microSD from `sd-card-pico2`

- `tlb_smmu/src/backends/backend_sdcard.cpp` now drives **SPI0**
  (`0x40080000`, reset bit 18) with:
  - MISO = GPIO16, CS = GPIO17, SCK = GPIO18, MOSI = GPIO19
  - CS as SIO output, SPI function 1
  - SPI clock default **12 MHz** (validated in the sd-card-pico2 test;
    `SD_SPI_MHZ` override available)
  - LED activity on **GPIO25** (standard Pico 2 LED)
- The PIO 4-bit SDIO backend (`--sdio`) is not built/supported on the
  standard Pico 2 wiring (SPI0 GPIO16–19 only); CMake rejects `SD_PIO_SDIO=ON`.
- `tlb_sd_init()` treats a missing raw swap Partition 2 as "card ready, no
  swap" rather than fatal; both roots continue with no swap backend.

### Lean boot

- With `PICO2_NO_PSRAM`, the full PSRAM self-test is skipped. The boot
  initializes clocks/UART/LED, Core 1 SMP, SD card/FAT32, seeds the files
  built into the image (`--all`: 72), prints a compact status block, runs
  `bigcpp` natively and as a guest (skipped without the SD swap partition or
  without `bigcpp` in the image), then the `exec -l` library-choice test
  (`alt` with `alt1`/`alt2`), prints `RESULT: PASS|FAIL (pass, fail,
  skip)` and enters the interactive shell.
- UART0 shell, `exec`, `spawn`, `kill`, `wait`, `ps`, `free`, `ls`, `cat`,
  `write`, `rm`, `rx`, `tx`, `uname`, `arch`, `mux` work with the lean
  limits. `free` shows the SRAM pool and SRAM L2/VRAM window.

## Build

The detailed source map, CMake configure/build pipeline, generated-file flow
and all build options are in
[`docs/code_organization_and_build.md`](docs/code_organization_and_build.md).
Project skills and the app/library agent for coding assistants live in
`.opencode/` (OpenCode) and `.claude/` (Claude Code: skill `mmu-pico2`,
agent `build-test`) and are described in that document §10.

Tools come from `xpacks/.bin` (already linked in this copy; `xpm install` if
missing). Dependencies are in `build/xpacks` (already cloned/patched). The
`pico2` profile selects `os_config.json`; `weact-rp2350` selects
`os_config-weact-rp2350.json`. Each profile has its own build folder, so
both can coexist.

```sh
cd /home/dan/Downloads/PICO2/mmu-pico2

# Pico 2 profile (default) — 4 MB Flash, UART0 GPIO0/1
cmake --preset arm
cmake --build --preset arm -j4
cmake --preset riscv
cmake --build --preset riscv -j4

# WeAct RP2350B profile — 16 MB Flash, UART0 GPIO0/1, higher SRAM limits
cmake --preset weact-arm
cmake --build --preset weact-arm -j4
cmake --preset weact-riscv
cmake --build --preset weact-riscv -j4

# Equivalent CMake cache variable for a custom build folder:
#   cmake -S . -B build/my -DBOARD_PROFILE=weact-rp2350 ...
```

Images:

- Pico 2 ARM: `build/arm/rp2350-unix-lite.elf` — image used through
  `0x100f0e94`, with `rv_sup_xip` separately at `0x102F0000` (the `--all`
  build with 76 seeded files ends at ARM `0x1013b32c` / RISC-V `0x1014d8c0`)
- Pico 2 RISC-V: `build/riscv/rp2350-unix-mixt-rv.elf` — image used through
  `0x10102298`
- WeAct ARM: `build/weact-arm/rp2350-unix-lite.elf` — image used through
  `0x100f19ac`
- WeAct RISC-V: `build/weact-riscv/rp2350-unix-mixt-rv.elf` — image used
  through `0x10102de8`

## Flash with OpenOCD

`./shell.sh --board pico2|weact-rp2350 --root arm|riscv` builds, flashes
with the matching `FLASHSIZE` (`0x400000` for Pico 2, `0x1000000` for WeAct)
using the two-step RP2350 rescue reset, resets and opens the terminal:

```sh
# Pico 2 (default --board pico2)
./shell.sh --root arm
./shell.sh --root riscv --mux
./shell.sh --push myapp-arm.elf      # running board: upload, then terminal (no build/flash)

# WeAct RP2350B (16 MB flash)
./shell.sh --board weact-rp2350 --root arm
./shell.sh --board weact-rp2350 --root riscv --mux
./shell.sh --board weact-rp2350 --root arm --test
```

OpenOCD is looked up in `xpacks/.bin/openocd` or `$OPENOCD`. The boot ROM
reads `IMAGE_DEF` from Flash and starts either ARM or RISC-V root. The
`build/.flashed` stamp includes the board profile, so switching between
Pico 2 and WeAct always flashes the matching image.

## Apps on Pico 2 / WeAct (no PSRAM)

- Build apps as usual (`tests/rp2350-unix-mixt/elf-app.mk`), push with
  `./shell.sh --push myapp-arm.elf` (or use `--app` to embed) and run
  `exec myapp-arm.elf`.
- **Limits**:
  - on either profile a cached app needs only its globals block in the 24 KB
    SRAM cache-globals region plus heap + stack from the SRAM pool; a cached
    entry is limited by the app store (1 MB Pico 2 / 12 MB WeAct) and each
    extent's sectors;
  - an app's heap and stack must fit the SRAM pool (160 KB ARM / 128 KB
    RISC-V on `pico2`, 160 / 120 KB on WeAct); there is no RAM loader;
  - `UNIX_APP_NEEDS` (`docs/new_app.md` §13.1) can shrink/grow stack/heap;
    `mat-arm.elf` and `mat-riscv.elf` ask for a 16 KB stack; seeded app
    size is checked against the app store size (`cmake/seed-apps.py --max`);
  - libraries (`.lib`) are cached in the flash app store and linked into the
    app's flash extent; `.unix_share` libraries use the 4 MB fixed-VA data
    window `0x61B00000`–`0x61EFFFFF`;
  - SRAM arena frames: 56 Pico 2 ARM / 48 Pico 2 RISC-V / 56 WeAct ARM /
    46 WeAct RISC-V when the pool is empty (TLB floor 64 KB); without a raw
    SD swap partition only the resident frames hold dirty pages (use smaller
    VRAM working sets or add a swap partition);
  - executable code cannot live in VRAM (app code runs only from flash);
  - built-in `hello` maps 4 MB/touches 12 pages; `quiet` maps 1 MB/touches 2
    pages — both fit the arena frames. `mat-arm`/`mat-riscv` map 6.4 MB/4 MB and
    page through the raw SD swap partition (so run them with Partition 2
    present; they are slow, especially the soft-float RISC-V solver).
    `smp_mat_clean_arm`/`smp_mat_clean_rv` and `smp_mat_cpp_arm`/`smp_mat_cpp_rv`
    (N=1000, B=40, two threads natively; single-thread fallback as a guest) map 10 MB
    and likewise need the raw swap partition; run the ISA matching the root.
  - mixed native + guest runs: when a guest runs, Core 1 is the guest ISA
    and all native µOS++ threads plus `guest-proxy` share Core 0. Every guest
    syscall and VRAM copy (`sys_vread`/`sys_vwrite`, trap emulation, `printf`)
    is a synchronous RPC to `guest-proxy`. A two-thread native solver and a
    single-thread guest solver therefore both make progress, but the guest
    gets one thread's share of Core 0 proxy time on top of Core 1 compute and
    is much slower; when the native app finishes, the proxy gets all of
    Core 0 and the guest speeds up. In single-thread guest mode the
    `smp_mat_clean`/`smp_mat_cpp` solvers print progress after every row
    block (`[SMP-MAT] eliminate block k / 24 row r / n`) so the guest's slow
    first elimination pass is visible while a native solver is still
    running. If a guest did not start at all while a native app was
    running, check for `[hetero] ERROR: Core 1 did not leave the scheduler`
    (the switch waits up to 2 s for Core 1's current SD-swap syscall to
    finish).
- The WeAct profile allows 5 concurrent apps (`max_procs = 5`) and 2
  µOS++ API threads per process besides its main/second threads; its larger
  defaults (12 KB stack / 6 KB heap / 3 KB thread stack) also apply to apps
  that do not declare `UNIX_APP_NEEDS`.

## Testing the seeded tests

At the shell prompt (`rp2350-arm:/#` or `rp2350-riscv:/#`):

```text
ls
free
exec hello-arm.elf
wait
cat HELLO.LOG
exec hello-riscv.elf
wait
cat HELLORV.LOG

# shared libraries / multi-library fixtures (each ends "0 check(s) failed")
exec sa-arm.elf
exec sb-arm.elf
exec sh-cppsh-arm.elf
exec cb-arm.elf
exec myl-fmif-myl1-myl2-arm.elf
exec pc-prov-cons-arm.elf
# the same with -riscv.elf on either root

# 1000x1000 solvers (long; need raw swap Partition 2)
exec mat-arm.elf
exec mat-riscv.elf
```

Automated UART tests (from the project directory; use `--dev /dev/ttyACMx`
if auto-detection picks the wrong port):

```sh
./shell.sh --root arm --test       # mux.py --test + test-shell.py
./shell.sh --root riscv --test
python3 tests/rp2350-unix-mixt/test-shell.py /dev/ttyACM0 --mat  # include mat
```

`test-shell.py` reads the active profile's frame count and window from
`free` on the board, then checks the shell, FAT32 file commands, `vtest`
(1 MiB `new[]`/`delete[]` + 1 MiB `.vram_bss`), `free` (all frames free:
`56/56` Pico 2 ARM, `48/48` Pico 2 RISC-V, `56/56` WeAct ARM, `46/46` WeAct
RISC-V), SHM at `0x61f00000`, `shm_cpp`, all 14
shared-library test apps (`sa`, `sb`, `sh-cppsh`, `cb`, `shx`, `myl`, `pc`
for both ISAs). `--mat`
additionally waits for the mat/smp_mat solvers (up to 300 s each).
`mux.py --test` covers dynamic PTY windows, SHM IPC, keyboard input and
kill/reap, and checks all frames are free dynamically.

**Optional `huge` fixture (streamed-relocation stress test):**
`tests/rp2350-unix-mixt/huge/` builds `huge-arm.elf` / `huge-riscv.elf`
(8,000 functions + a 32,768-word table; loaded size about 306,944 B ARM /
363,614 B RISC-V, file 587,388 B / 687,192 B, larger than the old PSRAM
app area and the SRAM pool). **It is not in the default seed set,
so a normal flash does not put it on the board.** It runs only through the
no-PSRAM streamed flash cache (`FK_APP` extent, globals in the 24 KB SRAM
cache, fits the 1 MB Pico 2 store). Build it on the PC first:

```sh
make -C tests/rp2350-unix-mixt/huge
ls -l tests/rp2350-unix-mixt/huge/huge-arm.elf tests/rp2350-unix-mixt/huge/huge-riscv.elf
```

Then put both files on the board in one of two ways:

1. **Copy to the SD card (no reflash, recommended):** put the card in a PC
   reader and copy `huge-arm.elf` and `huge-riscv.elf` into the root of
   FAT32 Partition 1. Power on (or reset); `ls` on the board then shows them.
2. **Seed them into a firmware build (reflash):**
   ```sh
   ./shell.sh --board weact-rp2350 --root arm \
     --app "$PWD/tests/rp2350-unix-mixt/huge/huge-arm.elf" \
     --app "$PWD/tests/rp2350-unix-mixt/huge/huge-riscv.elf"
   ```
   `--app` embeds the files in the image, so that build differs from the
   default image (and its image-end addresses/headroom must be
   rechecked). `./shell.sh --push` cannot be used: serial transfer is capped
   at 128 KB (`pico2`) / 120 KB (`weact-rp2350`), below these files.

When `huge-arm.elf` is on the card, `test-shell.py` detects it via `ls` and
runs both `huge-arm.elf` and `huge-riscv.elf` (expecting `HUGE: 0 failed`);
without it those two checks are skipped. The Linux host gate always builds
and runs the portable `huge` fixture (44 passed / 0 failed).

## Hardware validation

Raspberry Pi Pico 2 (W25Q32, 4 MB flash, no PSRAM), Raspberry Pi Debug
Probe, SPI0 microSD with a raw swap partition, `--all` (72 files), 22
December 2026, first boot after flashing:

- Boot self-test: ARM root 87 / 0, RISC-V root 86 / 0 (with the 76 files
  of 25 December 2026: 144 / 0 on both). It includes
  `bigcpp` natively and as a guest, cold (flash store cleared: the app and
  its three libraries linked from the SD card into flash) and three times
  cached, 24 checks each.
- `bigcpp` timings (run / exec, seconds):

| Root | Instance | Cold run | Cold exec | Cached run | Cached exec |
|---|---|---|---|---|---|
| ARM | native | 14.96 | 17.20 | 15.09 | 15.21 |
| ARM | RISC-V guest | 18.57 | 23.44 | 18.29 | 18.51 |
| RISC-V | native | 16.95 | 21.75 | 17.19 | 17.41 |
| RISC-V | ARM guest | 17.57 | 19.80 | 16.98 | 17.10 |

  The data part (2 MB of records in VMEM) is most of the time: without PSRAM
  its pages go to the SD swap partition (3.2 G cycles of 3.7 G for the ARM
  native run, against 0.3 G on the PiZero). The ARM interpreter takes the
  same cycles as on the PiZero (197 against 193 M); the RISC-V instances
  differ between the boards in both directions.

Earlier validation (before the code-in-flash change) was done on a WeAct
RP2350B (16 MB) with both profiles: `mux.py --test` 19 pass and
`test-shell.py` 46 pass on each root.

## Files changed in this port

- `os_config.json` — Pico 2 SRAM/flash/no-PSRAM constants: `l2_tables = 48`
  (96 KB, 32 MB window), `frames_kb = frames_min_kb = 64`, pools 160/128
  KB, at most 3 processes, 4 MB flash, 1 MB app store at
  `0x10300000`, streamed flash app cache enabled, 24 KB SRAM cache-globals
  region, data files disabled.
- `os_config-weact-rp2350.json` — WeAct RP2350B profile: 16 MB flash,
  app store `0x10400000` / 12 MB, streamed flash app cache and data files
  enabled with a 24 KB SRAM cache-globals region, `frames_kb =
  frames_min_kb = 64`, 5 processes, defaults 12/6/3 KB,
  `uos_threads_per_proc` 2, pools 160 KB ARM / 120 KB RISC-V, same 48-table 32 MB window and no
  PSRAM.
- `cmake/os-config.cmake`, `CMakeLists.txt`, `cmake/guest-apps.cmake` — new
  config keys, `BOARD_PROFILE` JSON selector (`pico2` / `weact-rp2350`),
  profile metadata/board pins, `PICO2_NO_PSRAM=1`, defaults, app list,
  parameterized flash length/app-store checks.
- `CMakePresets.json` — `arm`/`riscv` (Pico 2) and `weact-arm`/`weact-riscv`
  (WeAct RP2350B) presets and build folders.
- `cmake/board-rp2350-arm.cmake`, `cmake/board-rp2350-riscv.cmake` — board
  pins from the selected JSON (`uart_tx_pin`/`uart_rx_pin`/`led_pin`: Pico 2
  UART0 GPIO0/1 + LED GPIO25; WeAct RP2350B UART0 GPIO0/1 + LED GPIO25),
  no PSRAM, no `PICO2_PSRAM_COPY`.
- `tlb_smmu/src/ports/rp2350_uos_smp.cpp`,
  `tlb_smmu/src/ports/rp2350_uos_smp_rv.cpp` — skip PSRAM bring-up, SRAM
  L2 table pool (48 tables from `l2_tables`), shared SRAM arena with frame
  borrowing, 32 MB window, SRAM swap bitmap, optional SD swap.
- `tlb_smmu/src/backends/backend_sdcard.cpp` — SPI0 GPIO16–19, 12 MHz,
  card-ready-without-swap behavior.
- `tests/rp2350-unix-lite/unix.ld`, `tests/rp2350-unix-mixt/root-rv/unix_rv.ld`,
  `tests/rp2350-unix-lite/rv_sup/rv_sup.ld`,
  `rv_sup/rv_bridge.h`, `tests/rp2350-unix-mixt/shared/guest_bridge.h` —
  flash length from selected JSON (`__os_flash_len`), `rv_sup_xip` at
  `0x102F0000`.
- `tests/rp2350-unix-lite/main.cpp` — streamed flash cache (SCL patch 0007)
  on both no-PSRAM profiles with SRAM cache globals, global fixed-VA
  `FK_LIBSHARE` units (4 MB window at `0x61B00000`), memstat and the shared
  SRAM arena, no RAM loader, 1 MB
  `vram_bss`/vtest, lean `PICO2_NO_PSRAM` boot path, profile-aware
  title/README/flash strings and `flash_put` data files.
- `patches/SCL-shared-new/0007-reloc-streamed-split-set.patch` — SCL streamed
  loader patch applied by `scripts/clone-deps.sh`.
- `cmake/guest-apps.cmake`, `cmake/gen-lib-loc.py` — build the 64 `APPS=all`
  files (built-ins, `mat`/`smp_mat_*` solvers, `shm_cpp`, shared-library
  fixtures and test apps for both ISAs), `TLB_LIB_FIXED_BASE` app define and
  `libgcc-app-rv.a`.
- `tests/rp2350-unix-mixt/solver/mat_arm.c`, `mat_rv.c` — 16 KB stack need
  for the 10 KB/8 KB local solver buffers.
- `tests/rp2350-unix-mixt/test-shell.py`, `mux.py`, `xfer.py` — profile-aware
  free-frame checks and selected JSON limit; updated for no-PSRAM Pico 2 /
  WeAct (1 MiB vtest, SHM at `0x61f00000`), `shm_cpp`, fixed-VA `shx` and
  14 library-test apps, optional `--mat`, and the optional `huge` pair when
  `huge-arm.elf` is on the card.
- `tests/rp2350-unix-mixt/huge/` — optional streamed-relocation stress
  fixture (8,000 functions + 32,768-word table, >300 KB code / >500 KB ELF),
  portable to Linux (`host/unix_host.h`) and checked by the host gate; not
  in the default seed (add with `--app`).
- `shell.sh` — `--board pico2|weact-rp2350` (presets, build folders,
  OpenOCD `FLASHSIZE`, flash stamp profile), defaults (SD 12 MHz, all
  built-in + mat + library tests, SPI0 wording), `--sdio` rejected.
- `README*.md`, `docs/`, `docs/figures/`, `diagrams/`,
  `execution_steps_figures/`, `.opencode/`, and `BUILD_AND_TEST_COMMANDS.pdf`
  — synchronized profile counts, addresses, SRAM/flash/cache layout, test
  validation, and generated figures/PDF.
