---
title: "Large streamed-relocation fixture (`huge`)"
subtitle: "Generated 8000-function app that exceeds the PSRAM app area and must stream-link to flash"
date: "21 December 2026"
---


# Large streamed-relocation fixture (`huge`)

## What this folder contains

`gen.py` generates `huge_gen.c` (8000 functions and a 128 KB constant table);
`huge.c` checks every function/table entry. Its loaded code exceeds 300 KB
and its ELF is over 500 KB, larger than the legacy PSRAM app area. `Makefile`
builds the fixture for ARM/RISC-V and the host gate. The generated fixture has thousands of functions and a large constant table, forcing streamed ELF relocation into a Flash XIP extent instead of a whole-file RAM copy; the app verifies all generated computations.

The current implementation files in this folder are `Makefile`, `gen.py`, `huge.c`, `huge_gen.c`. The sources are fixture applications built as relocatable ELF apps (or standalone pushed apps) and exercised either on board through the shell/self-test or on Linux through the host shim. Each fixture defines `main()` or `app_entry` and reports failures through deterministic output and/or exit codes.

## Why it exists

It proves the SCL streamed loader can link a large app directly into a flash
extent/XIP without first copying the whole app into RAM, and exercises the
loader's scratch/exidx handling for large inputs. It is the stress test for the streamed loader path, scratch/exidx sizing and large binary handling that the normal seed set cannot cover; the host gate runs it as a native Linux app.

Isolated app fixtures let loader, runtime, MMU/swap and SMP features be tested without making the kernel test code huge. Deterministic workloads and generated large fixtures cover both ordinary and edge-case sizes while keeping the test markers stable for automation and documentation.

## How to use it

`huge-arm.elf` / `huge-riscv.elf` are optional and not part of the default
64-file seed (`APPS=all`) nor of `--all`; build with `make -C tests/rp2350-unix-mixt/huge` and
pass with `--app` or copy them to the card with a card reader (`--push` is
capped at the SRAM pool, 128/120 KB). The host portability gate runs the
native `huge` build. Run on board with `exec huge-arm.elf` /
`huge-riscv.elf`. Build with the folder Makefile, pass it explicitly with `--app` on board (it is not in the default 64-file seed), and run host tests after loader changes.

Build with the folder Makefile (CMake does not build it), put the ELFs on the card (`--app` or a card reader; `--push` is too small for them), then run via `exec`/`spawn` on the relevant root (and as a guest where applicable); `./shell.sh --test` runs them only when `huge-arm.elf` is on the card. After code/runtime changes, rerun the host gate and both board roots; update expected markers/counts only when behavior changes intentionally.
