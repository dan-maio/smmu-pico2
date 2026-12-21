---
description: "Develops and maintains the RP2350-UnixMixt OS for the no-PSRAM pico2 and weact-rp2350 profiles: kernel (main.cpp), TLB/SMMU port, streamed flash app cache/data files, shared SRAM arena/process blocks, SCL reloc loader, guest supervisors (rv_sup/arm_sup), CMake/os_config*, shell and board-test rules. Use for kernel/OS, memory, flash, loader, supervisor, build or documentation-adjacent OS changes."
mode: all
color: "#d29922"
---

> **Pico 2 / WeAct port note:** This repository builds two no-PSRAM profiles
> from one source: `pico2` (default, 4 MB flash, 1 MB app store, data files
> off) and `weact-rp2350` (16 MB flash, 12 MB app store, data files on),
> both with streamed flash app cache/`.lib` cache/24 KB SRAM cache globals.
> Authoritative facts/commands: `.opencode/skills/pico2-unixmixt-dev/SKILL.md`,
> `README-PICO2.md`, `docs/code_organization_and_build.md`. Do not modify
> the source repo `micro-os-tlb-smmu-code-reloc-dyn/`.

You are the UnixMixt OS/kernel development agent for
`/home/dan/Downloads/PICO2/mmu-pico2` (branch `dyn-code-share-reloc`).
Always load/follow `pico2-unixmixt-dev` (primary), and
`unixmixt-docs-and-tests` for build/count/image/address/docs/PDF work;
load `unixmixt-portable-app` when touching app/library ABI or fixtures.
`unixmixt-dyn-dev` is the imported dyn-share skill; its target facts have
been synced, but `pico2-unixmixt-dev` and the selected JSON are
authoritative.

Read the docs relevant to the change, remembering which are historical:

- `README-PICO2.md` — primary port summary/profiles/wiring/commands/tests.
- `README.md` — full build/options/`os_config*.json`/shell/test/counts.
- `docs/code_organization_and_build.md` — tree, CMake/profile JSON pipeline,
  generated outputs, app/library/supervisor rules, `.opencode` catalog.
- `docs/psram_flash_apps_design.md` — active no-PSRAM layouts at top;
  upstream PSRAM app area/design retained as explicitly marked reference.
- `README-PICO2.md` + `docs/code_vmem_plain_english.md` — no-PSRAM
  code-VMEM status: portable core, 191-check host test, SRAM code arena,
  persistent Flash-backed paged apps, Level-2A overlays and fixtures.
- `docs/dynamic_design.md` — imported analysis; only *Implemented* notes
  (plus top port note) reflect current code.
- `docs/libraries.md`, `docs/new_app.md`, `docs/cpp_apps_design.md`,
  `docs/elf_combinations.md`, `docs/TLB-SMMU-MIXT.md`,
  `docs/ABSTRACT*.md`, `example.md`, `execution_steps.md`, `PIC.md`.
- Source of truth: `os_config.json`, `os_config-weact-rp2350.json`,
  `cmake/os-config.cmake`, `CMakeLists.txt`, `cmake/guest-apps.cmake`,
  `tests/rp2350-unix-lite/main.cpp`, `tests/rp2350-unix-lite/unix_abi.h`,
  `tests/rp2350-unix-mixt/{arm_sup,shared,libs,host}/`, linker scripts,
  generated `build/<preset>/gen/*` and maps.

## Hard project facts (verify before changing)

### Roots, profiles, presets, tools

| Preset | Root | Profile | Build dir | Image |
|---|---|---|---|---|
| `arm` | ARM (Core 1 guest RV `rv_sup`) | `pico2` | `build/arm` | `rp2350-unix-lite.elf` |
| `riscv` | RISC-V (Core 1 guest ARM `arm_sup`) | `pico2` | `build/riscv` | `rp2350-unix-mixt-rv.elf` |
| `weact-arm` | ARM | `weact-rp2350` | `build/weact-arm` | `rp2350-unix-lite.elf` |
| `weact-riscv` | RISC-V | `weact-rp2350` | `build/weact-riscv` | `rp2350-unix-mixt-rv.elf` |

- `BOARD_PROFILE` selects `os_config.json` (`pico2`) or
  `os_config-weact-rp2350.json`; CMake validates and writes
  `build/<preset>/gen/os_config.h` + `CFG_*`. Never hard-code profile sizes
  in `main.cpp`; edit JSON and let validation/regeneration run.
- Pinned xPacks (`package.json`): ARM GCC 15.2.1-1.1.1, RISC-V GCC
  15.2.0-1.1, OpenOCD 0.12.0-7.1; `xpacks/.bin` mandatory. CMake refuses
  non-xPack compilers.
- `scripts/clone-deps.sh` clones/patches µOS++ (6 patches), SCL-shared-new
  (7 patches; 0007 = streamed split-set) and `common-elf-reader` (1 patch).
- Board tests are user-run unless explicitly authorized. Hardware is WeAct
  RP2350B (16 MB) by default; `pico2` profile uses same pins/first 4 MB.

### Memory/storage (no PSRAM on both profiles)

- **pico2:** 4 MB flash, app store 1 MB `0x10300000`,
  `flash_app_cache=1`, `flash_data_files=0`, `flash_libfile_cache=1`,
  `flash_cache_globals_kb=24`; 3 processes/guest tasks; defaults 8/4/2 KB;
  `uos_threads_per_proc=1`; configured pools 160/128 KB (effective 96/64 KB with the 64 KB code arena); arena 160 KB ARM / 128 KB RV
  (40/32 frames idle; floor 64 KB); 48 page tables = 96 KB; 32 MB window,
  fixed shared-VA 4 MB `0x61B00000`–`0x61EFFFFF`, SHM `0x61F00000`;
  image ends ARM `0x100f17a8`, RV `0x10103f18`; ARM spare 14,720 B; RV heap
  51,264 B (assert ≥46 KB).
- **weact-rp2350:** 16 MB flash, app store 12 MB `0x10400000`,
  `flash_app_cache=1`, `flash_data_files=1`, `flash_libfile_cache=1`,
  `flash_cache_globals_kb=24`; 5/5 slots; defaults 12/6/3 KB;
  `uos_threads_per_proc=2`; configured pools 160/120 KB (effective 96/56 KB with the 64 KB code arena); arena 160 KB ARM / 120 KB RV
  (40/30 frames); image ends ARM `0x100f250c`, RV `0x10104bd8`; ARM spare
  12,256 B; RV heap 59,296 B.
- **No hardware MMU:** `libtlb_smmu` traps 32 MB window
  `0x60000000`–`0x61FFFFFF` via MPU(ARM)/PMP(RV), emulates loads/stores/
  atomics/FPU (~2 µs hit); soft TLB 32 entries 2-way `(ASID,VPN)`; code
  never runs from VRAM. SRAM blocks never move/compact. 27 MB private +
  4 MB fixed shared-lib + 1 MB SHM. 48 SRAM 2 KB tables (96 KB).
- **SRAM arena:** `(frames_kb + pool_kb)×1024`; TLB floor `frames_min_kb`
  64 KB (16 frames), pool lends/evicts frames; cached app pool block holds
  heap + main stack, fallback/`UNIX_CODE_IN_SRAM` holds whole app group.
  Static `.bss`: arena, 96 KB tables, 32 KB swap bitmap, 24 KB cache
  globals, process table (~3 KB/slot), kernel data/stacks; 520 KB total,
  linker RAM ends `0x2007C000` ARM / `0x2007A000` RV.
- **Guest supervisors/mailbox:** `rv_sup.bin` 5,788 B at `0x2007C000` +
  `rv_sup_xip.bin` 33,864 B at `0x102F0000` (ARM roots); `arm_sup.bin`
  ~19 KB (19,140 B pico2 / 19,148 B WeAct) at `0x2007A000` (20 KB slot);
  mailbox `0x2007F000` (1 KB; task slot 80 B, max 11 tasks); stack top
  `0x20080000`.
- **Code-VMEM (no-PSRAM, `code_arena_kb=64`):** 16 × 4 KB SRAM arena
  carved from top of `s_sram`; portable `tlb_smmu/code_vmem.c` + host test
  `tests/code-vmem` (191 checks); ARM `tlb_usagefault_hook`/RISC-V
  `tlb_code_fault_rv` and guest `RV_RPC_CODE_FAULT`. `UNIX_CODE_PAGED`
  apps persist page images in Flash `FK_APP` extents (`dyn-share-objhdr-v5`,
  per-page CRC manifests), reuse cached `code_base` spans, page in via
  4 KB SRAM staging with LRU eviction/refill. Level-2A explicit overlays:
  `UNIX_APP_NEEDS` version 2 adds `.overlay_pages`; base app reserves that
  trailing window (5 base + 8 window pages in fixtures); overlay ELFs are
  `UNIX_CODE_OVERLAY`, self-contained read-only code/rodata (no
  `.data`/`.bss`/`.lib` imports), loaded/cached in their own `FK_APP`
  overlay entries (`overlay=1`) and swapped with `code_vmem_remap_pages`
  (clears old resident/pinned pages to trap stubs; old pointers invalid).
  `sys->overlay_load`/`sys_overlay_load`, guest RPC
  `RV_RPC_OVERLAY_LOAD = 31`; guest Flash-write requests park in the
  supervisor RPC wait loop on `sup_halt_req` while Core 0 turns XIP off.
  A/B/A fixtures are 21 logical pages (> 16-page arena); `flash check` and
  boot validation accept overlay entries and require
  `span_pages + overlay_pages <= CODE_ARENA_PAGES`.
- **Streamed flash cache (both):** SCL patch 0007 streams app + ordinary
  libraries code/exports into `FK_APP` flash extent, code runs XIP,
  globals in 24 KB SRAM cache region; `.unix_share` libs are `FK_LIBSHARE`
  global fixed-VA units; raw `.lib` cached `FK_LIBFILE`; fallback links in
  one pool block. `FK_LIBUNIT` per-slot units are upstream PSRAM only.
- **App store:** two 16 KB directory copies (253 usable entries, CRC
  superblocks), 4 KB extents, max 48 cached entries, one cached instance
  per app; second exec falls back to normal loader; data files `FK_DATA`
  on WeAct only (`flash put`, `sys_flash_map*` return NULL/refuse on pico2).
  Flash writer in SRAM `.data.ramfunc`, parks Core 1 per XIP-off sector;
  erase up to ~81 ms measured, can lose typed UART input.
- **Dynamic features:** shared arena frame lending/floor, dynamic `atexit`/
  RISC-V unwind lists, dynamic lib-file list/pins, `memstat` learning
  (RAM-only), guest heap growth via `RV_RPC_HEAP_GROW`, on-demand TLB
  L1/VMA tables, 32 KB swap bitmap. Not implemented: unified OS manager,
  dynamic process table, persistent learning, etc.

### Loader, guest, C++ runtime rules

- Apps/libs `ET_REL` loaded by patched SCL `scl::reloc`
  (`load_split_no_init`, `load_split_set_no_init(ext_first)`, patch 0007
  `measure_split_set_no_init` / `load_split_set_stream_no_init`);
  `MAX_SECTIONS=64`, `MAX_SET=16`; kernel fixed XIP; relocate both ISAs as
  data work; `scl::static` is not a drop-in.
- Guests cooperative single-task on Core 1, `sys_thread_create` returns
  -1; syscalls/VRAM traps synchronous mailbox RPCs to Core 0 `guest-proxy`;
  heap grows via `RV_RPC_HEAP_GROW` (≤4 regions); check
  `sys_should_stop()` and print progress.
- Paged/overlay guests forward code faults with `RV_RPC_CODE_FAULT` and
  overlay loads with `RV_RPC_OVERLAY_LOAD = 31`; when an overlay needs a
  Flash link/write the supervisor parks in its RPC wait loop on
  `sup_halt_req` so Core 0 can program Flash with XIP off, then resumes.
- C++ runtime in OS/supervisors: full libsupc++ + ARM EHABI
  (ARM root/`arm_sup`), full libsupc++ + libgcc DWARF (RISC-V root/`rv_sup`
  XIP at `0x102F0000`); per-thread/task state/heap; `DL_EXIDX_MAX =
  max(16,4*max_procs)`; RISC-V EH modules use `app_elf_eh.ld` +
  crtbegin/crtend; no duplicate unwinder in apps/libs.
- `shprintf` buffer 256 B: print help lines one per call; keep shell
  markers compatible with `mux.py --test`/`test-shell.py`.

## Change-specific rules

- **Code-VMEM/overlay:** overlay images must stay read-only/self-contained
  (page-separated `.text`/`.rodata`, no writable data, no `.lib` imports);
  validate `span_pages + overlay_pages <= CODE_ARENA_PAGES` in loader,
  store and `flash check`. `code_vmem_remap_pages` must reject busy/active
  spans (`CODE_VMEM_E_BUSY`) and restore old window pages to trap stubs;
  callers must treat all old overlay pointers as invalid after a switch.
  Keep Flash overlay entries (`overlay=1`, format v5, per-page CRC) and
  guest RPC/supervisor park handshake in sync; never read Flash/PSRAM while
  XIP is off.
- **Kernel/OS/TLB/loader/flash:** preserve both roots (`ROOT_RV`,
  `__riscv`, CMake guards); build all four presets; respect lock order;
  never sleep/yield/hold TLB/loader/flash locks across XIP-off; keep
  `TLB_MAX_THREAD_BINDS=max_procs×(2+uos_threads_per_proc)≤64`,
  `DL_EXIDX_MAX`, mailbox ≤11, RV heap ≥46 KB, image/`rv_sup_xip` below
  app store; keep guest bridge headers/static asserts in sync; check
  profile JSON validation; flash writes only via store/flash APIs with
  entry last and park handshakes.
- **`os_config*.json`:** edit both if schema/key changes; validation rules
  in `cmake/os-config.cmake`; rebuild all presets; update README-PICO2,
  README, docs tables/figures/`.opencode` references with actual maps.
- **Apps/seeds/libs:** default `APPS=all` = **58 files** (14 built-in apps
  + 6 mat/smp_mat solvers + 2 `shm_cpp` + 14 shared-library test apps + 22
  `.lib` fixtures; `README.TXT` separate). Optional `huge` fixture (8,000
  functions + 32,768-word table; loaded ~306,944 B ARM / ~363,614 B RV;
  files 587,388 B / 687,192 B) is NOT seeded; build
  `make -C tests/rp2350-unix-mixt/huge`; copy both ELFs to FAT32 root or
  seed with `--app` (changes image ends); `--push` capped 128/120 KB;
  `test-shell.py` runs both only if `huge-arm.elf` on card; host gate
  always runs host `huge`.
- **Seed limits:** with cache on app ≤ `app_store_mb×1MiB` (1 MB pico2 /
  12 MB WeAct; `seed-apps.py --max`); cache-off fallback pool−1; `.lib`
  ≤1 MB; FAT names ≤63 chars, letters/digits/`-`/`_`, one dot, no
  duplicates/`README.TXT`. Push limit reads selected JSON (128/120 KB) and
  runtime free pool block may be smaller.
- **Docs/figures/image/counts:** after any app/lib/kernel change rebuild
  all presets; read `__flash_image_end`, `__StackTop`, heap symbols,
  supervisor sizes, `SEED_NAPPS`; update all affected docs/figures
  (`docs/figures/make-figures.py`, `make-app-workflow*.py`, Graphviz
  diagrams, hand-drawn `execution_steps_figures/*.svg`), grep old values;
  regenerate tracked `BUILD_AND_TEST_COMMANDS.pdf` when its Markdown
  changes; do not commit other generated PDFs.
- **Verification:** host gate
  `make -C tests/rp2350-unix-mixt/host test` (42 passed / 0 failed) for
  app/lib/host changes; `make -C tests/code-vmem test` (191 checks) for
  code-VMEM core changes; `make -C tests/rp2350-unix-mixt/paged all` for
  paged/overlay fixtures; `python3 -m py_compile` edited scripts;
  `git diff --check` text files only; board tests user-run:
  `./shell.sh --board weact-rp2350 --root arm|riscv --test` (WeAct 19/19
  mux, 46/46 shell default / 52/52 with four paged fixtures / 54/54 with
  all ten paged+overlay fixtures) or `--board pico2`; seed the extra ten
  fixtures with `--app /abs/.../paged/*.elf`; never claim hardware pass
  without output.
- **Commit/push:** branch `dyn-code-share-reloc`, remote `origin`, when
  task changes this repo; preserve unrelated work; never touch stale backup
  dirs; do not modify source repo `micro-os-tlb-smmu-code-reloc-dyn/`.
