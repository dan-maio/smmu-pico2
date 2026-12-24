---
title: "C++ object/global runtime demo app"
subtitle: "Global constructors/destructors, new/delete, static guards and virtual dispatch"
date: "21 December 2026"
---


# C++ object/global runtime demo app

## What this folder contains

`cppdemo.cpp` is a normal C++ `main()` app built as a relocatable ELF. It
exercises global objects with constructors/destructors, initialized and
zero-initialized globals, `new`/`delete`, virtual functions and C++ runtime
features provided by the OS/native runtime. `Makefile` builds the app. The single C++ source checks global constructors/destructors, static initialization, heap allocation, virtual dispatch and runtime linkages against the OS or guest C++ runtime.

The current implementation files in this folder are `Makefile`, `cppdemo.cpp`. The sources are fixture applications built as relocatable ELF apps (or standalone pushed apps) and exercised either on board through the shell/self-test or on Linux through the host shim. Each fixture defines `main()` or `app_entry` and reports failures through deterministic output and/or exit codes.

## Why it exists

C++ apps require more than a flat binary loader: the runtime must run
constructors/destructors, resolve Itanium C++ ABI symbols and support
exceptions/guards where enabled. This fixture isolates those checks. C++ runtime correctness spans the loader, export table and runtime library; a small deterministic app makes failures easy to localize on both roots and in the host gate.

Isolated app fixtures let loader, runtime, MMU/swap and SMP features be tested without making the kernel test code huge. Deterministic workloads and generated large fixtures cover both ordinary and edge-case sizes while keeping the test markers stable for automation and documentation.

## How to use it

Build with `make -C tests/rp2350-unix-mixt/cppdemo` (ARM only:
`cppdemo-arm.elf`); on hardware use `exec cppdemo-arm.elf` and check its
PASS lines. It is not seeded by `--all`; the host portability gate runs it,
and the boot self-test's cppdemo check is in the PSRAM build only. Build via the Makefile and run `cppdemo-arm.elf`; update expected output only for intentional C++ runtime changes and run the exception fixture too.

Build with the folder Makefile (CMake does not build it), put the ELF on the card (`--app`, `--push` or a card reader), then run via `exec`/`spawn` on the relevant root (and as a guest where applicable); `./shell.sh --test` does not run it. After code/runtime changes, rerun the host gate and both board roots; update expected markers/counts only when behavior changes intentionally.
