# RP2350-UnixMixt on Pico 2 and WeAct RP2350B (lean, no PSRAM)

This directory is the no-PSRAM port of `micro-os-tlb-smmu-elf-opt` from the
Waveshare RP2350-PiZero (RP2350B, 16 MB Flash, 8 MB PSRAM). The same source
tree builds **two board/resource profiles**, selected by `BOARD_PROFILE`
and two JSON parameter files:

- **`pico2` (default)** — standard **Raspberry Pi Pico 2 (RP2350A)**:
  `os_config.json`, **4 MB QSPI Flash** (`0x10000000`–`0x103FFFFF`),
  UART0 GPIO0/1, 16 SRAM frames, 3 processes, pools 160/128 KB.
- **`weact-rp2350`** — **WeAct RP2350B Core Board (16 MB Flash, no PSRAM)**:
  `os_config-weact-rp2350.json`, **16 MB QSPI Flash**
  (`0x10000000`–`0x10FFFFFF`), UART0 GPIO0/1, 24 SRAM frames,
  5 processes, defaults 12/6/3 KB, pools 160/120 KB, **flash app cache**
  (code/linked libraries run from flash, globals in 24 KB SRAM cache
  region) and **flash data files** enabled in the 12 MB app store.

Both profiles have **520 KB SRAM**, **no PSRAM**, **microSD over SPI0**
(external 6-pin adapter, as in
`/home/dan/Downloads/PICO2/sd-card-pico2/`), **UART0 at 115200 8N1**, and
the **onboard LED on GPIO25**. PSRAM-dependent features (PSRAM app area,
PSRAM fast swap tier, PSRAM heap, PSRAM library windows, flash code cache)
are disabled in both by `PICO2_NO_PSRAM=1`.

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
| SRAM VRAM frames | 16 × 4 KB = **64 KB** (`frames_kb = 64`) | 24 × 4 KB = **96 KB** (`frames_kb = 96`) |
| Process slots | **3** (`max_procs = guest_max_tasks = 3`) | **5** (`5 / 5`) |
| App defaults (stack / heap / thread stack) | **8 / 4 / 2 KB** | **12 / 6 / 3 KB** |
| µOS++ API threads per process | 1 | 2 |
| SRAM process pool | **160 KB ARM / 128 KB RISC-V** | **160 KB ARM / 120 KB RISC-V** |
| Flash app cache / data files | app cache and data files disabled; library-file cache **enabled** (`flash_libfile_cache=1`) | **all enabled** (`flash_app_cache=1`, `flash_data_files=1`, `flash_libfile_cache=1`) |
| SRAM cache globals | 0 KB | **24 KB** (`flash_cache_globals_kb=24`) |
| L2 tables / VRAM window | 32 / **32 MB** | 32 / **32 MB** (SHM stays at `0x61F00000`) |
| Default seed set | 54 files (`APPS=all`) | 54 files (`APPS=all`) |
| PSRAM | none | none |
| Image end (54 seeds) | ARM `0x100D41A0`, RISC-V `0x100E5888` | ARM `0x100D99B0`, RISC-V `0x100EB2A0` |
| Link headroom | ARM 71,888 B spare; RISC-V heap 110,512 B (assert ≥46 KB) | ARM 6,432 B spare; RISC-V heap 53,008 B (assert ≥46 KB) |

Native app/worker threads are created with a one-shot placement hint for
an idle online core (then immediately restored to `AFF=0+1`), so two apps
spawned together start on different cores when both are idle and remain
unpinned afterwards.

Shared libraries (`.lib`) continue to work without PSRAM on both profiles:
on `pico2`, `exec` links the app and its libraries into the same SRAM pool
block while the raw `.lib` files stay cached in the 1 MB app store
(`FK_LIBFILE`, `flash_libfile_cache=1`), so library files do not consume
pool space (only linked library code, globals, heap and stack do). On `weact-rp2350`, the flash cache links the app and its needed
libraries together into one flash extent (library files are also cached in
flash as `FK_LIBFILE` entries), the code runs in place from flash, and the
globals live in a block reserved in the 24 KB SRAM cache-globals region;
uncached apps (e.g. `UNIX_CODE_IN_SRAM`) still use the SRAM loader. The
WeAct profile keeps the 32 MB window and 32 L2 tables so SHM and existing
apps are unchanged, while giving more resident frames, concurrent process
slots, larger default stacks/heaps/threads, and flash-backed code and data
storage.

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
is **optional**: if absent, the OS boots with no swap and works within the 16
SRAM VRAM frames (24 on `weact-rp2350`). To create a two-partition card with
1 GB raw swap, run `sudo ./scripts/format-sdcard.sh /dev/sdX 1024` (erases the
card).

For the **WeAct RP2350B (`weact-rp2350`)** profile, UART0 is on the same
pins as Pico 2: **GPIO0 (TX) / GPIO1 (RX)**, LED GPIO25. Keep microSD on
SPI0 **GPIO16–19**. The onboard 16 MB QSPI Flash is addressed with OpenOCD
`FLASHSIZE 0x1000000`. Both board profiles use the same UART0 and SD
partition layout.

## What changed from `micro-os-tlb-smmu-elf-opt`

### No PSRAM

- **L2 page tables move to SRAM**: `os_config.json` sets `l2_tables = 32`
  (32 × 2 KB = 64 KB SRAM), giving a **32 MB virtual window**
  (`0x60000000`–`0x61FFFFFF`, the top 1 MB is the global SHM window at
  `0x61F00000`). The 256 MB PSRAM-window default is gone.
- The PSRAM bring-up/QMI tuning code is compiled out (`PICO2_NO_PSRAM=1`);
  the PSRAM app area, PSRAM library windows and 1 MB PSRAM heap are unused.
- **Flash code cache is disabled**: the code cache needs a PSRAM globals
  block and app-area link buffer, so `app_area_ok()` is false. `exec` uses
  the no-PSRAM path: the **whole app** (ELF file during load, then code +
  globals + heap + main stack) lives in one **SRAM pool block**.
- **Shared libraries (.lib) work without PSRAM**: `exec` scans the card's
  `*-arm.lib` / `*-riscv.lib` files, links the app and the libraries it needs
  into the same SRAM pool block (library header + shared globals, app/per-app
  library globals, code, heap, stack), and runs their constructors and
  destructors. No PSRAM library window or flash code cache is used. The
  shared-library fixtures and test apps from `tests/rp2350-unix-mixt/libs`
  are built by CMake for both ISAs.
- **SRAM budget** (`os_config.json`, `pico2` profile):
  - **16 TLB frames** × 4 KB = **64 KB** (`frames_kb: 64`)
  - SRAM process pool: **160 KB ARM / 128 KB RISC-V**
  - max processes: **3** (`max_procs`, `guest_max_tasks`)
  - defaults: 8 KB main stack, 4 KB heap, 2 KB second-thread stack
  - 64 KB SRAM L2 pool (32 tables)
- **WeAct profile SRAM budget** (`os_config-weact-rp2350.json`):
  - **24 TLB frames** × 4 KB = **96 KB** (`frames_kb: 96`)
  - SRAM process pool: **160 KB ARM / 120 KB RISC-V**
  - **24 KB SRAM cache-globals region** (`flash_cache_globals_kb: 24`)
    for cached apps' `.data`/`.bss` and library headers/globals
  - max processes: **5** (`max_procs`, `guest_max_tasks`)
  - defaults: **12 KB** main stack, **6 KB** heap, **3 KB** second-thread stack
  - µOS++ API threads per process: **2** (`uos_threads_per_proc: 2`)
  - 64 KB SRAM L2 pool (32 tables), same 32 MB window and SHM address
- `.vram_bss` scratch is reduced from 16 MB to 1 MB; `vtest` tests 1 MB.

### Flash: 4 MB (Pico 2) or 16 MB (WeAct)

- Linker scripts `tests/rp2350-unix-lite/unix.ld` and
  `tests/rp2350-unix-mixt/root-rv/unix_rv.ld` take `FLASH LENGTH` from
  `FLASH_MB` in the selected JSON (`__os_flash_len`: 4 MB or 16 MB).
  `.data.amo` / `.bss.amo` (the port's AMO lock word `smp_klock`) now fold
  into the normal `.data` / `.bss` sections instead of the PSRAM-only
  `.psram_ram` copy section, because `psram.cpp` is not compiled on a
  no-PSRAM build.
- ARM root `rv_sup_xip` (RISC-V guest C++ runtime) moved from `0x103F0000`
  to `0x102F0000` (64 KB slot below either app store); updated in
  `rv_bridge.h`, `guest_bridge.h`, `rv_sup.ld` and `unix.ld`.
- `pico2`: 1 MB app store at `0x10300000`–`0x103FFFFF` caches raw `.lib`
  files as `FK_LIBFILE` (`flash_libfile_cache=1`), keeping them out of the
  128 KB RISC-V SRAM pool; app code cache and data files remain disabled
  (`flash_app_cache=0`, `flash_data_files=0`).
- `weact-rp2350`: **12 MB app store active at `0x10400000`–`0x10FFFFFF`**
  (matches the upstream 16 MB layout); `free` and the flash writer see
  16 MB. First `exec` of an app links its code and needed libraries for a
  flash address and writes the extent; later `exec`s run in place from
  flash (globals copied into its reserved SRAM cache block). Shared library
  files are also copied into the app store (as `FK_LIBFILE`) and pinned
  during linking. `flash put FILE [NAME]` streams a FAT32 file in 4 KB
  chunks into the store (no whole-file SRAM buffer); `sys_flash_map`,
  `sys_flash_mmap`, `sys_flash_mmap_rw` work from flash data files.
- Default seeded files: all built-in apps (`hello`, `quiet`, `vmem`, `smp`,
  `prod`, `cons`, `case` for both ISAs), both 1000x1000 `mat` solvers, the
  shared-library test apps (`myl`, `pc`, `sh`, `cb`, `sa`, `sb` for both ISAs)
  and their `.lib` fixtures (`fmif`, `myl1`, `myl2`, `prov`, `cons`, `shc`,
  `cbk`, `shp`, `shq`, `cppsh`, `m` for both ISAs). The mat test apps declare a
  16 KB stack; all other apps use the 8 KB default.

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

- With `PICO2_NO_PSRAM`, the full PSRAM/52-app self-test is skipped. The boot
  initializes clocks/UART/LED, Core 1 SMP, SD card/FAT32, seeds the default
  54 files (apps, mat solvers, shared-library test apps and `.lib` fixtures),
  prints a compact status block and enters the interactive shell directly.
- UART0 shell, `exec`, `spawn`, `kill`, `wait`, `ps`, `free`, `ls`, `cat`,
  `write`, `rm`, `rx`, `tx`, `uname`, `arch`, `mux` work with the lean
  limits. `free` shows the SRAM pool and SRAM L2/VRAM window.

## Build

The detailed source map, CMake configure/build pipeline, generated-file flow
and all build options are in
[`docs/code_organization_and_build.md`](docs/code_organization_and_build.md).
Project skills and the app/library agent for coding assistants live in
`.opencode/` and are described in that document §10.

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
  `0x100D41A0` (~0.67 MB, with `rv_sup_xip` separately at `0x102F0000`)
- Pico 2 RISC-V: `build/riscv/rp2350-unix-mixt-rv.elf` — image used through
  `0x100E5888` (~0.75 MB)
- WeAct ARM: `build/weact-arm/rp2350-unix-lite.elf` — image used through
  `0x100D99B0`
- WeAct RISC-V: `build/weact-riscv/rp2350-unix-mixt-rv.elf` — image used
  through `0x100EB2A0`

## Flash with OpenOCD

`./shell.sh --board pico2|weact-rp2350 --root arm|riscv` builds, flashes
with the matching `FLASHSIZE` (`0x400000` for Pico 2, `0x1000000` for WeAct)
using the two-step RP2350 rescue reset, resets and opens the terminal:

```sh
# Pico 2 (default --board pico2)
./shell.sh --root arm
./shell.sh --root riscv --mux
./shell.sh --root arm --push myapp-arm.elf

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
  - on `pico2` the whole app file + linked code + libraries' code/globals +
    heap + stack must fit one SRAM pool block (160 KB ARM / 128 KB RISC-V,
    defaults 8+4+2 KB);
  - on `weact-rp2350` cached apps need only their globals block in the 24 KB
    SRAM cache region plus heap + stack from the 160 KB ARM / 120 KB RISC-V
    pool (defaults 12+6+3 KB); an app that is not cached (e.g.
    `UNIX_CODE_IN_SRAM`) or lacks cache-area/globals space falls back to the
    full SRAM block path;
  - `UNIX_APP_NEEDS` (`docs/new_app.md` §13.1) can shrink/grow stack/heap; `UNIX_CODE_IN_SRAM` is the
    only mode (always whole-app-in-SRAM here); `mat-arm.elf` and
    `mat-riscv.elf` ask for a 16 KB stack;
  - libraries (`.lib`) are supported on both profiles; on `pico2` they are
    loaded from the SD card into the SRAM pool block, while on
    `weact-rp2350` library files are cached in the flash app store and
    linked into the app's flash extent. On `pico2` there is no flash cache,
    so all `.lib` files of the ISA on the card must have room in the pool
    while `exec` scans them; the seeded shared-library fixtures fit, and
    avoid adding very large extra libraries when using the smaller RISC-V
    pool;
  - 16 SRAM VRAM frames on `pico2` (24 on `weact-rp2350`); without a raw SD
    swap partition only that many dirty pages can be resident (use smaller
    VRAM working sets or add a swap partition);
  - executable code cannot live in VRAM (only Flash/SRAM);
  - built-in `hello` maps 4 MB/touches 12 pages; `quiet` maps 1 MB/touches 2
    pages — both fit 16 frames. `mat-arm`/`mat-riscv` map 6.4 MB/4 MB and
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
`16/16` on Pico 2, `24/24` on WeAct), SHM at `0x61f00000` (unchanged on both
profiles), and all 12 shared-library test apps (it does not run
`hello-riscv.elf` specifically). `--mat` additionally waits for the two mat
solvers (up to 300 s each). `mux.py --test` covers dynamic PTY windows, SHM
IPC, keyboard input and kill/reap, and checks all frames are free without
hardcoding 16.

## Hardware validation

Validated on a standard Pico 2 (RP2350A, 4 MB flash, no PSRAM) with a
Raspberry Pi Debug Probe (CMSIS-DAP) and the external SPI0 microSD adapter:

- Both roots flash with OpenOCD (`FLASHSIZE 0x400000`) and boot to the shell.
- `uname` reports `flash ef4016 4 MB | SD SPI0 11.36 MHz`.
- `free` reports 16 frames (64 KB), 32 MB VRAM window, 32 SRAM L2 tables,
  160 KB ARM / 128 KB RISC-V pool, and the 1023 MiB SD swap partition.
- `ls`, `exec hello-arm.elf`, `exec hello-riscv.elf`, `wait`, `cat` and
  `ps` pass on both roots (cross-ISA Core 1 switch verified both ways).
- Raw swap Partition 2 is present on the test card; the no-swap path returns
  success with `sd.ready == 0` and is not separately hardware-tested here.
- The shared-library SRAM loader was also validated on the ARM root with the
  `shp`/`shq`/`shc`/`cbk` fixtures (`sa-arm`, `sb-arm`, `cb-arm`: all checks
  passed). The expanded default seed set (mat + both-ISA library suite) was
  built locally; a full hardware run of that seed set is still to be done.

The **`weact-rp2350`** profile is built and link-budget checked for both
roots (ARM image ends `0x100D99B0` with 6,432 B linker spare; RISC-V image
ends `0x100EB2A0` with 53,008 B µOS++ heap, above the 46 KB assert), but has
not been flashed or hardware-tested in this workspace. Its expected boot
report is `flash ... 16 MB`, `24/24` free frames, `free` showing 160 KB ARM /
120 KB RISC-V pools and 24 KB SRAM Cache Data, and UART0 on GPIO0/1. The
WeAct profile also enables the flash app cache and data files:
`exec hello-arm.elf` prints `caching hello-arm.elf in flash (...)` on the
first run and runs from flash on later runs; `flash ls` shows the entries;
`flash put README.TXT README.TXT` / `flash rm README.TXT` exercise data
files. Use `./shell.sh --board weact-rp2350 --root arm --test` (or
`--root riscv`) to validate on the board.

## Files changed in this port

- `os_config.json` — Pico 2 SRAM/flash/no-PSRAM constants; `l2_tables`,
  `vram_window_mb`, reduced pool/frames/procs/app defaults, 4 MB flash,
  app store `0x10300000` / 1 MB.
- `os_config-weact-rp2350.json` — WeAct RP2350B profile: 16 MB flash,
  app store `0x10400000` / 12 MB, **flash app cache and data files enabled**
  with a 24 KB SRAM cache-globals region, 24 frames (96 KB), 5 processes,
  defaults 12/6/3 KB, `uos_threads_per_proc` 2, pools 160 KB ARM / 120 KB
  RISC-V, same 32 MB window / L2 tables and no PSRAM.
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
  L2 pool (32 tables), 32 MB window, optional SD swap.
- `tlb_smmu/src/backends/backend_sdcard.cpp` — SPI0 GPIO16–19, 12 MHz,
  card-ready-without-swap behavior.
- `tests/rp2350-unix-lite/unix.ld`, `tests/rp2350-unix-mixt/root-rv/unix_rv.ld`,
  `tests/rp2350-unix-lite/rv_sup/rv_sup.ld`,
  `rv_sup/rv_bridge.h`, `tests/rp2350-unix-mixt/shared/guest_bridge.h` —
  flash length from selected JSON (`__os_flash_len`), `rv_sup_xip` at
  `0x102F0000`.
- `tests/rp2350-unix-lite/main.cpp` — 32 MB window checks, SRAM L2 reporting,
  1 MB `vram_bss`/vtest, lean `PICO2_NO_PSRAM` boot path, profile-aware
  title/README/flash strings, shared libraries in the no-PSRAM SRAM pool
  block, and no-PSRAM flash cache support (`cache_build_sram` links apps and
  all needed libraries into flash extents with globals in the SRAM cache
  area; `flash_put` streams data files in 4 KB chunks).
- `cmake/guest-apps.cmake`, `cmake/gen-lib-loc.py` — build the shared-library
  fixtures (`.lib`) and test apps for both ISAs, C/C++ flags, libgcc-app-RV,
  and seed all of them by default.
- `tests/rp2350-unix-mixt/solver/mat_arm.c`, `mat_rv.c` — 16 KB stack need
  for the 10 KB/8 KB local solver buffers.
- `tests/rp2350-unix-mixt/test-shell.py`, `mux.py`, `xfer.py` — profile-aware
  free-frame checks and selected JSON limit; updated for no-PSRAM Pico 2 /
  WeAct (1 MiB vtest, SHM at `0x61f00000`), plus the 12 library-test apps
  and optional `--mat`.
- `shell.sh` — `--board pico2|weact-rp2350` (presets, build folders,
  OpenOCD `FLASHSIZE`, flash stamp profile), defaults (SD 12 MHz, all
  built-in + mat + library tests, SPI0 wording), `--sdio` rejected.
