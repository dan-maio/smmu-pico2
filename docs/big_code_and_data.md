---
title: "Big code and big data, in plain English"
subtitle: "Code and libraries run from flash; data goes to VMEM; the bigcpp test and its benchmarks"
date: "22 December 2026"
---

# Big code and big data, in plain English

## The rule

| What | Where it is kept | Where it runs / lives while used |
|---|---|---|
| App files (`.elf`) and libraries (`.lib`) | the SD card | **flash** (the app store: 1 MB on the Pico 2, 12 MB on the WeAct RP2350B), run in place (XIP) |
| Big data | | **VMEM**: a 32 MB window, paged in SRAM frames, swapped to the SD card's swap partition |
| Small data (globals, heap, stack) | | the 24 KB SRAM cache-globals region (globals of an app in flash) and the SRAM pool (heap, stack) |

These boards have no PSRAM; the rule is the same as on the PiZero. Code
never runs from SRAM. There is no code paging and there are
no overlays: an app's code is in flash whole, or the app does not run.

## What happens at `exec`

1. The OS opens the app file on the SD card and computes its key (size,
   CRC-32, ISA, the OS build).
2. **The app has a copy in flash with that key** (an earlier run made it):
   the OS copies its initial globals into the SRAM cache-globals region, takes a heap and a stack
   from the SRAM pool, and starts it. Nothing is read from the card but
   the file's key.
3. **No copy yet:** the OS reads the app's imports and the symbol tables
   of the `.lib` files on the card (names only), and chooses the libraries
   that define what the app imports (and what those import). Only these are
   copied into the store; the other libraries on the card are not touched.
   It links app and libraries straight into a free part of the flash store
   (no copy of the code in RAM), writes the directory entry last, then
   starts the app as in 2. A shared library is linked into flash once and
   used by every app that imports from it. Without PSRAM there is no
   library window: a library is linked with the app into its flash copy,
   unless it is a fixed-VA shared library (`.unix_share`).
4. **The app is already running:** its flash copy is linked for its own
   globals block, so a second instance gets a second copy (2 or 3).
5. **The store is full:** copies that are not running are dropped, oldest
   first, until the new one fits. The SD card always keeps the files, so a
   dropped app or library is simply linked again at its next `exec`.
6. **It still does not fit** (or its globals do not fit the 24 KB region):
   `exec` refuses it and says why (`exec: cannot run 'x' from flash: ...`).

So the SD card is where code is kept, flash is where it runs, and the flash
store works as a cache of the card: after the first run, an app starts
without reading the card.

## Big data

An app gets big data from `sys_vmalloc` (or `mmap`). Every load or store in
that window traps; the OS finds the page, brings it into an SRAM frame
(from the SD swap partition), and does the access: about 2 µs when
the page is in SRAM. So big data is worked on in **blocks**:
`sys_vread` / `sys_vwrite` copy a block (for example 4 KB) between VMEM and
a buffer in RAM with one page lookup per page, then the app computes on
the buffer at full speed.

## The test: `bigcpp`

`tests/rp2350-unix-mixt/bigcpp/` is a C++ app written like a real one (no
generated code), with three shared C++ libraries. All of it is on the SD
card until `exec`.

| Part | What it does | Uses |
|---|---|---|
| interp | a small interpreter (lexer, parser, a tree of node classes with virtual `eval`, functions, arrays) runs four scripts: `fib (20)`, a prime sieve, a quicksort, the longest Collatz chain; each result is compared with the same computation in C++; two scripts with errors must be caught | the app's own code |
| data | 65,536 records (2 MB) in VMEM, in 4 KB blocks: fill, read back (CRC-32), per-key totals in a hash map against reference totals, an external sort by (key, id): 16 sorted runs in VMEM merged into another VMEM area, then 1,024 sorted pairs checked against their records | VMEM; `bcsha` (CRC-32) |
| text | 256 KB of generated text in VMEM: a word count in a hash map against the generator's counts, LZ compression of every 8 KB chunk, decompression, SHA-256 before and after | VMEM; `bclz`, `bcsha` |
| num | a 1,024-point FFT (impulse, round trip, Parseval) and 20 linear systems of 40 equations (LU) | `bcmath` |

The libraries: `bcsha` (SHA-256 and CRC-32, a class and a table built by a
global constructor), `bclz` (LZ77 with hash chains), `bcmath` (FFT and LU
solver, float). The app's own containers (a growable array, a hash map, a
string, an introsort) are templates. The app returns the number of failed
checks (24 checks) and writes its part times to `BCARM.TXT` / `BCRV.TXT`.

The same sources build for host Linux (`make -C tests/rp2350-unix-mixt/host
test`: the libraries become `.so` files).

The short boot self-test of these boards runs `bigcpp` (when it is in the
image, `--all`, and the card has a swap partition) natively and as a guest of the
other ISA on Core 1, each one cold (the flash store cleared first, so the
app and its three libraries are read from the SD card and linked into
flash) and then three times cached. The shell command `bench APP [runs]`
does the same for any app.

## Benchmarks

Raspberry Pi Pico 2 (4 MB flash, no PSRAM), 22 December 2026, first boot
after flashing. "cold": the flash store cleared, the app and its libraries
linked from the SD card into flash; "cached": run from the flash copy (best
of 3). "run" is the app's own time; "exec" adds loading.

| Root | App | Cold run | Cold exec | Cached run | Cached exec | Checks |
|---|---|---|---|---|---|---|
| ARM | `bigcpp-arm.elf` (native) | 14.96 s | 17.20 s | 15.09 s | 15.21 s | 24 / 0 |
| ARM | `bigcpp-riscv.elf` (guest, Core 1) | 18.57 s | 23.44 s | 18.29 s | 18.51 s | 24 / 0 |
| RISC-V | `bigcpp-riscv.elf` (native) | 16.95 s | 21.75 s | 17.19 s | 17.41 s | 24 / 0 |
| RISC-V | `bigcpp-arm.elf` (guest, Core 1) | 17.57 s | 19.80 s | 16.98 s | 17.10 s | 24 / 0 |

The app's parts, in millions of cycles (250 MHz):

| Instance | Interpreter | VMEM data | Text | Numbers (FFT, LU) |
|---|---|---|---|---|
| ARM native | 197 | 3,180 | 351 | 12 |
| RISC-V guest on the ARM root | 422 | 3,256 | 535 | 304 |
| RISC-V native | 236 | 3,293 | 388 | 351 |
| ARM guest on the RISC-V root | 214 | 3,569 | 399 | 29 |

What the numbers say:

- The VMEM data part takes most of the time: without PSRAM its pages are
  swapped to the SD card (3.2 to 3.6 G cycles here, under 1 G on the PiZero
  with PSRAM swap).
- On the ARM instances the interpreter takes the same cycles as on the
  PiZero (`cortex-m33-pico2`, `docs/big_code_and_data.md`): 197 against
  193 M native, 214 against 215 M as a guest. The RISC-V instances differ
  between the two boards, in both directions (interpreter 236 against
  440 M native, 422 against 344 M as a guest); this was not analysed.
- A cold exec adds 2 to 5 s: reading the app and its three libraries from
  the card, linking them and writing them to flash. A cached exec costs
  about 0.1 to 0.2 s more than the run.

## Limits

- An app (with its libraries) must fit the flash store (1 MB on the Pico 2,
  12 MB on the WeAct RP2350B, less what other running apps use).
- A cached app's globals sit in the 24 KB SRAM cache-globals region
  (`flash_cache_globals_kb`), shared by every copy in flash.
- Big data needs the SD swap partition beyond what the SRAM frames hold.
- Writing a copy to flash costs time once (sector erases and page
  programs); the store's sectors endure about 100,000 erases each.
