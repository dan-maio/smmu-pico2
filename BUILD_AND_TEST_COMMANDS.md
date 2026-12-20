---
title: "Pico 2 and WeAct RP2350B: build and test commands"
subtitle: "All build, flash, automated-test and manual-test commands for both board profiles"
date: "19 December 2026"
---

# Pico 2 / WeAct build and test command reference

This project builds two profiles from the same source code:

| | `pico2` (default) | `weact-rp2350` |
|---|---|---|
| Parameters | `os_config.json` | `os_config-weact-rp2350.json` |
| Configure/build presets | `arm`, `riscv` | `weact-arm`, `weact-riscv` |
| Build folders | `build/arm`, `build/riscv` | `build/weact-arm`, `build/weact-riscv` |
| Board flash | 4 MB | 16 MB |
| App store | 1 MB reserved at `0x10300000` | 12 MB active at `0x10400000` |
| UART0 | GPIO0 TX / GPIO1 RX | GPIO0 TX / GPIO1 RX |
| LED | GPIO25 (`led_pin=25`) | GPIO25 (`led_pin=25`) |
| microSD | SPI0 GPIO16–19, 12 MHz | SPI0 GPIO16–19, 12 MHz |
| Flash app cache / data files | app cache enabled, data files disabled | app cache and data files enabled (`flash put`, `sys_flash_map`/`mmap`) |
| Library-file cache | enabled (`FK_LIBFILE`, 1 MB app store) | enabled (`FK_LIBFILE`, 12 MB app store) |
| SRAM arena (TLB floor + pool) | floor 64 KB; usable TLB/pool arena 160 KB ARM / 128 KB RV (40 / 32 frames) plus 64 KB SRAM code arena | floor 64 KB; usable TLB/pool arena 160 KB ARM / 120 KB RV (40 / 30 frames) plus 64 KB SRAM code arena |
| Code-VMEM arena (`code_arena_kb`) | 64 KB SRAM (16 × 4 KB pages) | 64 KB SRAM (16 × 4 KB pages) |
| L2 tables / window | 48 × 2 KB = 96 KB / 32 MB | 48 × 2 KB = 96 KB / 32 MB |
| Cache globals | 24 KB SRAM | 24 KB SRAM |
| Processes | 3 | 5 |
| SRAM pools | 160 KB ARM / 128 KB RISC-V | 160 KB ARM / 120 KB RISC-V |

All commands below are run from the project directory:

```sh
cd /home/dan/Downloads/PICO2/mmu-pico2
```

Both boards use the same UART0 wiring: connect the CMSIS-DAP probe's serial
wires to **GPIO0 (TX) / GPIO1 (RX)**. Board pins are parameters in the
selected JSON (`board.uart_tx_pin = 0`, `board.uart_rx_pin = 1`,
`board.led_pin = 25` for both profiles). `shell.sh` selects the right board
profile and OpenOCD `FLASHSIZE` (`0x400000` for `pico2`, `0x1000000` for
`weact-rp2350`) automatically from `--board`.

# 1. One-time tools and SD card

The compilers and OpenOCD are installed into `xpacks/.bin` by xpm:

```sh
xpm install
```

`shell.sh` runs `xpm install` automatically if `xpacks/.bin` is incomplete.
The µOS++ and SCL dependencies are cloned/patched into `build/xpacks` by:

```sh
scripts/clone-deps.sh
```

`shell.sh` also runs this automatically if `build/xpacks` is missing.

Prepare a microSD card (this erases it; adapt `/dev/sdX`):

```sh
lsblk
sudo ./scripts/format-sdcard.sh /dev/sdX 1024
```

This creates a 4 MiB-aligned FAT32 Partition 1 (apps and files) and a
1 GiB raw swap Partition 2. Partition 2 is optional at run time; without it
VRAM uses only the arena's resident SRAM frames (`40/40` Pico 2 ARM, `32/32`
Pico 2 RISC-V, `40/40` WeAct ARM, `30/30` WeAct RISC-V when the pool is empty
with `code_arena_kb = 64`).

# 2. Build only (no board, no flashing)

Build both roots for both profiles:

```sh
# Pico 2 (default profile: 4 MB flash, UART0 GPIO0/1)
cmake --preset arm
cmake --build --preset arm -j4

cmake --preset riscv
cmake --build --preset riscv -j4

# WeAct RP2350B (16 MB flash, UART0 GPIO0/1)
cmake --preset weact-arm
cmake --build --preset weact-arm -j4

cmake --preset weact-riscv
cmake --build --preset weact-riscv -j4
```

Custom build folder equivalent:

```sh
cmake -S . -B build/my-profile -DBOARD_PROFILE=pico2 \
      -DCMAKE_TOOLCHAIN_FILE=cmake/toolchains/arm-none-eabi-gcc.cmake \
      -DINTERACTIVE_SHELL=ON
cmake --build build/my-profile -j4
```

Built images:

- Pico 2 ARM: `build/arm/rp2350-unix-lite.elf`
- Pico 2 RISC-V: `build/riscv/rp2350-unix-mixt-rv.elf`
- WeAct ARM: `build/weact-arm/rp2350-unix-lite.elf`
- WeAct RISC-V: `build/weact-riscv/rp2350-unix-mixt-rv.elf`

# 3. Flash and open the interactive shell

`shell.sh` builds, flashes when the ELF changed, resets the board and opens
the UART terminal at 115200 8N1. If the image is unchanged, it skips
flashing but still resets the board.

## Pico 2 (`pico2`, default)

```sh
# ARM root
./shell.sh --board pico2 --root arm

# RISC-V root
./shell.sh --board pico2 --root riscv
```

`--board pico2` is the default, so these are equivalent:

```sh
./shell.sh --root arm
./shell.sh --root riscv
```

## WeAct RP2350B (`weact-rp2350`)

```sh
# ARM root (UART0 GPIO0/1)
./shell.sh --board weact-rp2350 --root arm

# RISC-V root
./shell.sh --board weact-rp2350 --root riscv
```

## Useful shell.sh options

```sh
./shell.sh --board weact-rp2350 --root arm --mux
./shell.sh --board weact-rp2350 --root riscv --pty
./shell.sh --board weact-rp2350 --root arm --flash
./shell.sh --board weact-rp2350 --root arm --dev /dev/ttyACM1
./shell.sh --help
```

- `--flash` forces a flash even when the image hash is unchanged.
- `--dev /dev/ttyACMx` selects the serial port explicitly.
- `--board` is remembered in the `build/.flashed` stamp, so switching
  between Pico 2 and WeAct always flashes the matching image.

## 2.1 Code-VMEM host test and paged fixtures

The portable code-VMEM core is host-tested with:

```sh
make -C tests/code-vmem test
# code-vmem host test: 191 checks, 0 failed
```

Build the page-separated paged and Level-2A overlay fixtures for both ISAs:

```sh
make -C tests/rp2350-unix-mixt/paged all
# paged-{arm,riscv}.elf, paged-main-{arm,riscv}.elf,
# paged-overlay-{arm,riscv}.elf, paged-ovl-{a,b}-{arm,riscv}.elf
```

Seed them with `--app` on `shell.sh`, e.g.:

```sh
PAGED="$(pwd)/tests/rp2350-unix-mixt/paged"
APPS="--app $PAGED/paged-arm.elf --app $PAGED/paged-riscv.elf \
      --app $PAGED/paged-main-arm.elf --app $PAGED/paged-main-riscv.elf \
      --app $PAGED/paged-overlay-arm.elf --app $PAGED/paged-overlay-riscv.elf \
      --app $PAGED/paged-ovl-a-arm.elf --app $PAGED/paged-ovl-b-arm.elf \
      --app $PAGED/paged-ovl-a-riscv.elf --app $PAGED/paged-ovl-b-riscv.elf"
./shell.sh --root arm --test $APPS
```

With `code_arena_kb = 64`, the boot/shell can be checked manually with:

```text
codetest
code stats
exec paged-arm.elf
wait
exec paged-riscv.elf
wait
exec paged-main-arm.elf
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

Expected: `codetest` prints `page-in=OK value=42 loads=1 faults=1 free=OK`;
paged fixtures print `PAGED OK` / `PAGED MAIN OK`; overlay fixtures print
`PAGED OVERLAY OK` (base 5 pages + 8-page overlay window; overlays A/B are
8 pages each, 21 logical pages > the 16-page arena); `code limit 4` makes
`code stats` show `evictions` > 0; `free` shows `Code Arena` back at 0 KB
used/free 16 pages after exit; `flash check` verifies the per-page CRC
manifests (including overlay entries) and reports OK. `test-shell.py`
automatically runs the four paged fixtures, an LRU eviction check and a
paged kill/arena-free check when they are on the card (52 checks), plus the
native/guest overlay checks when the six overlay files are present (54
checks total).

# 4. Automated board tests

Run the two automated UART tests (`mux.py --test` then `test-shell.py`):

```sh
# Pico 2
./shell.sh --board pico2 --root arm --test
./shell.sh --board pico2 --root riscv --test

# WeAct RP2350B
./shell.sh --board weact-rp2350 --root arm --test
./shell.sh --board weact-rp2350 --root riscv --test
```

`--test` implies `--all` (58 seeded files: built-in apps, solvers,
`shm_cpp`, shared-library test apps and `.lib` fixtures).

What is tested:

| Test | Checks |
|---|---|
| `mux.py --test` | non-blocking `exec`/`spawn`, live `ps`/`kill`, `cpus=0+1`, dynamic PTY windows, headless app, keyboard input, SHM/IPC, `shm rm`, all SRAM arena frames free (`40/40` ARM, `32/32` Pico 2 RV, `30/30` WeAct RV), 0 SD errors |
| `test-shell.py` | `help`, `uname`, `echo`, FAT32 `write`/`cat`/`rm`, `exec hello`, `kill`, `spawn prod/cons`, `kill all`, `shm_cpp`, 14 shared-library test apps (both ISAs, including fixed-VA `shx`), `vtest`, `ps`, `free`, `shm` at `0x61F00000`, unknown command, line editing/history |

## Run the test scripts alone (running board)

```sh
# Both tests on an already-running board (no build, no flash)
./shell.sh --test

# Individual scripts
python3 tests/rp2350-unix-mixt/mux.py --test /dev/ttyACM0
python3 tests/rp2350-unix-mixt/test-shell.py /dev/ttyACM0

# Include the long 1000x1000 solvers (needs raw swap Partition 2)
python3 tests/rp2350-unix-mixt/test-shell.py /dev/ttyACM0 --mat
```

The test scripts read the profile's frame count and window geometry from
the board automatically, so the same scripts work for Pico 2 and WeAct.

# 5. Manual checks at the shell prompt

After flashing with `./shell.sh --board ... --root ...`, the prompt is
`rp2350-arm:/#` or `rp2350-riscv:/#`.

## 5.1 Basic boot and resources

```text
help
uname
free
ls
```

Expected on WeAct:

- banner starts `WeAct RP2350B`
- `Flash: JEDEC ..., 16 MB`
- `Flash store: app cache on, data files on; 24 KB SRAM cache globals`
- `free` shows `40/40` frames on ARM or `30/30` on RISC-V when idle,
  `Proc Pool` 160 KB ARM / 120 KB RISC-V, `Cache Data : 24 KB`,
  `App Store : 12288 KB`

Expected on Pico 2:

- banner starts `Pico 2`
- `Flash: JEDEC ..., 4 MB`
- `Flash store: app cache on; 24 KB SRAM cache globals` (data files off)
- `free` shows `40/40` frames on ARM or `32/32` on RISC-V when idle, pool
  160 KB ARM / 128 KB RISC-V, `Cache Data : 24 KB`, `App Store : 1024 KB`

## 5.2 Cross-ISA apps, vtest, processes

```text
exec hello-arm.elf
wait
cat HELLO.LOG
exec hello-riscv.elf
wait
cat HELLORV.LOG
vtest
spawn prod-arm.elf cons-arm.elf
shm
kill prod-arm.elf cons-arm.elf
```

Expected: both architectures run natively on their root and as guests on
the other root; `vtest` prints
`vtest: 1 MiB new float[256K]/delete[] + 1 MiB .vram_bss: OK`; `shm` shows
`ipc0` at `0x61f00000`; `kill` reaps both apps cleanly.

## 5.3 Shared-library test apps (both roots and both ISAs)

```text
exec sa-arm.elf
exec sb-arm.elf
exec sh-cppsh-arm.elf
exec cb-arm.elf
exec shx-arm.elf
exec myl-fmif-myl1-myl2-arm.elf
exec pc-prov-cons-arm.elf
exec sa-riscv.elf
exec sb-riscv.elf
exec sh-cppsh-riscv.elf
exec cb-riscv.elf
exec shx-riscv.elf
exec myl-fmif-myl1-myl2-riscv.elf
exec pc-prov-cons-riscv.elf
```

Each app prints its checks and ends with
`<app>: 0 check(s) failed`. On both profiles the first execution also
exercises flash-cache building of the app and its libraries; the second
execution is a cache hit.

## 5.4 Flash app cache (both profiles)

Both `pico2` and `weact-rp2350` enable the streamed flash app cache
(`flash_app_cache=1`, SCL patch 0007; 24 KB SRAM cache globals). `pico2`
uses its 1 MB store at `0x10300000`; WeAct uses its 12 MB store at
`0x10400000`:

```text
flash clear
flash
exec hello-arm.elf
wait
flash
exec hello-arm.elf
wait
flash
```

Expected:

- The first `exec hello-arm.elf` prints `caching hello-arm.elf in flash
  (...)`.
- The first `flash` after it lists an `app` entry for `hello-arm.elf` and
  shows a cache miss.
- The second `exec` does **not** print `caching`; the next `flash` shows an
  increased `cache hits` count and no new miss for that app.

Guest and shared-library cache test:

```text
exec hello-riscv.elf
wait
exec hello-riscv.elf
wait
exec sa-arm.elf
exec sa-arm.elf
exec sa-riscv.elf
exec sa-riscv.elf
flash
flash check
```

Expected: `flash` lists cached `app` entries and `file` entries for the
cached `.lib` files; the second execution of each app is a cache hit;
`flash check` prints `...: OK`.

Persistence across reboot: run the same `shell.sh` command again (the
unchanged image only resets the board) or power-cycle. `flash` should
still list the cache entries, and `exec hello-arm.elf` should be a hit.
Changing the firmware build ID or a cached app/library file causes a new
cache entry on the next `exec`.

## 5.5 WeAct flash data files

WeAct only:

```text
flash put README.TXT README.TXT
flash
flash put README.TXT DEMO.DAT
flash
flash rm DEMO.DAT
flash
flash check
```

Expected:

- `flash: 'README.TXT' stored (... bytes at 0x10...)`
- `flash` shows a `data` entry.
- `flash rm DEMO.DAT` drops that entry; other entries remain.
- `flash check` reports `OK`.

Pico 2 check (data files disabled):

```text
flash put README.TXT README.TXT
```

Expected on `pico2`:
`flash put: data files are disabled in this profile (flash_data_files=0)`.

## 5.6 Optional flash store stress/diagnostic commands

```text
# Erase/program/read back the scratch sector (works on both profiles)
flash test

# Verify store consistency: headers, extents, overlaps, data CRCs
flash check

# Power-cut simulation of data-file put/rm (WeAct; close all apps first,
# takes many flash operations)
flash pctest
```

`flash evtest` is an optional cache-eviction test that requires
`calc-arm.elf` on the card; `calc-arm.elf` is not part of the default seed
set, so it is not run by default.

## 5.7 Optional `huge` streamed-relocation fixture

`tests/rp2350-unix-mixt/huge/` is the large-app stress fixture for the
streamed flash cache: 8,000 functions and a 32,768-word table; loaded code
is about 306,944 B ARM / 363,614 B RISC-V, and the ELF files are 587,388 B
ARM / 687,192 B RISC-V (larger than the old PSRAM app area and the SRAM
pool). **It is not in the default 58-file seed set, so it is absent from
the board after a normal flash.** `huge.c` compiles for Linux via
`host/unix_host.h` (always exercised by the host gate, 42/42) and its
target `Makefile` builds both ISAs on the PC:

```sh
make -C tests/rp2350-unix-mixt/huge
ls -l tests/rp2350-unix-mixt/huge/huge-arm.elf tests/rp2350-unix-mixt/huge/huge-riscv.elf
```

Put them on the board either by **copying both files to the FAT32
Partition 1 root with a card reader** (no reflash; then `ls` shows them),
or by **embedding them in a reflashed build**:

```sh
./shell.sh --board pico2 --root arm \
  --app "$PWD/tests/rp2350-unix-mixt/huge/huge-arm.elf" \
  --app "$PWD/tests/rp2350-unix-mixt/huge/huge-riscv.elf"
```

(use `--board weact-rp2350` for WeAct). `--app` changes the image contents
and image-end addresses/headroom versus the default 58-seed builds; re-check
the link addresses if you rely on documented image ends. `./shell.sh --push`
cannot transfer these files because the serial limit is 128 KB (`pico2`) /
120 KB (`weact-rp2350`). On the shell:

```text
exec huge-arm.elf
wait
exec huge-riscv.elf
wait
```

Expected: both print `[PASS] HUGE: all 8000 functions return the right value`
and `[PASS] HUGE: all 32768 table words are right`, ending
`HUGE: 0 failed`. On the no-PSRAM profiles this only fits through the
streamed flash app cache (`FK_APP` extent, globals in the 24 KB SRAM cache
region), not the SRAM fallback pool. When `huge-arm.elf` is on the card,
`test-shell.py` automatically runs both files as extra checks; otherwise
it skips them.

# 6. File transfer / new app checks (optional)

```sh
# Upload a prebuilt app or file over UART0
./shell.sh --board weact-rp2350 --root arm --push myapp-arm.elf

# Download a FAT32 file from the board
./shell.sh --board weact-rp2350 --root arm --pull HELLO.LOG

# Run one shell command without opening the terminal
./shell.sh --board weact-rp2350 --root arm --cmd "free"
```

Then at the shell:

```text
exec myapp-arm.elf
wait
```

On `weact-rp2350`, `xfer.py` reads the selected profile's smaller SRAM pool
limit (120 KB) from `os_config-weact-rp2350.json`; on `pico2` it reads the
128 KB RISC-V pool limit from `os_config.json`. The board still answers
`RX_ERR` with its real limit.

# 7. Quick copy-paste test sequence

Build and run the full automated tests on all four combinations:

```sh
cd /home/dan/Downloads/PICO2/mmu-pico2

./shell.sh --board pico2 --root arm --test
./shell.sh --board pico2 --root riscv --test
./shell.sh --board weact-rp2350 --root arm --test
./shell.sh --board weact-rp2350 --root riscv --test
```

Then for the WeAct manual cache/data-file smoke test, open a shell with
`./shell.sh --board weact-rp2350 --root arm` and enter:

```text
flash clear
free
exec hello-arm.elf
wait
exec hello-arm.elf
wait
flash
flash put README.TXT README.TXT
flash
flash rm README.TXT
flash check
```
