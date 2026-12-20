---
name: Pico 2 / WeAct UnixMixt Development
description: Work safely in the RP2350 Pico 2 and WeAct RP2350B no-PSRAM UnixMixt port: profiles and os_config JSON, SRAM/flash/SD layouts, CMake presets, loader/guest/scheduler behavior, build/address bookkeeping, docs and host tests. Use for kernel/OS, TLB/SMMU, supervisor, profile, build, script or documentation changes in this repository.
---

# Pico 2 / WeAct UnixMixt Development

Use this skill whenever you change this repository: kernel OS
(`tests/rp2350-unix-lite/main.cpp`), `fat32.cpp`, `tlb_smmu`, guest
supervisors (`rv_sup`, `arm_sup`), profile JSON, CMake/build scripts, host
tools, docs, or seeded apps.

For implementing a new app or shared library, also load the companion skill
`unixmixt-portable-app`.

## 1. Read before editing

- `docs/code_organization_and_build.md` — repository tree, CMake pipeline,
  profile JSON, generated files, app/library/supervisor build rules.
- `README-PICO2.md` — the two profiles, RAM/flash/SD budgets, build/flash
  commands, known limits.
- `docs/TLB-SMMU-MIXT.md` — full OS, loader, guest switch, scheduler and
  hardware behavior.
- `docs/new_app.md` — app ABI, `.unix_needs`, portable C/C++ pattern.
- `docs/libraries.md` — shared-library rules and layout.
- `docs/psram_flash_apps_design.md` — flash store/directory/extent details.
- `docs/elf_combinations.md`, `docs/cpp_apps_design.md` — native/guest
  combinations, shared libraries, C++ runtime/exceptions.
- `references/configuration-and-build-reference.md` — verified complete
  table of `os_config*.json` keys/values/validation, derived values, CMake
  options and flags, generated outputs, seed list, `shell.sh` options,
  tool/clone/patch versions and current image addresses.

Do not modify or delete untracked backup folders such as
`tests/rp2350-unix-mixt/solver (copy 1)/` — they are user/stale backups.

## 2. Hard project facts

### Roots, profiles and builds

There are two root ISAs and two board/resource profiles:

| Preset | Root | Profile | Build folder | Output image |
|---|---|---|---|---|
| `arm` | ARM | `pico2` | `build/arm` | `rp2350-unix-lite.elf` |
| `riscv` | RISC-V | `pico2` | `build/riscv` | `rp2350-unix-mixt-rv.elf` |
| `weact-arm` | ARM | `weact-rp2350` | `build/weact-arm` | `rp2350-unix-lite.elf` |
| `weact-riscv` | RISC-V | `weact-rp2350` | `build/weact-riscv` | `rp2350-unix-mixt-rv.elf` |

- `os_config.json` is `pico2`; `os_config-weact-rp2350.json` is WeAct.
- `cmake/os-config.cmake` converts the selected JSON into
  `build/<preset>/gen/os_config.h` and `CFG_*` CMake variables, with
  validation checks. Never hard-code sizes in `main.cpp`; use `os_config`
  values/generated defines or `CFG_*` in CMake.
- After ANY change that can affect the firmware or seeded app/library bytes,
  rebuild **all four presets**:
  ```sh
  # first time in a fresh tree (or after --fresh):
  cmake --preset arm; cmake --preset riscv
  cmake --preset weact-arm; cmake --preset weact-riscv
  # build all four:
  cmake --build --preset arm -j4
  cmake --build --preset riscv -j4
  cmake --build --preset weact-arm -j4
  cmake --build --preset weact-riscv -j4
  ```
- Do not run board tests yourself unless the user explicitly says the
  environment can do so; normally build/analyze only and let the user run
  the board. Check the latest images exist before finishing.

### Memory and storage layout

- **pico2:** 4 MB flash; 32 MB VRAM window with 48 SRAM 2 KB page tables
  (96 KB); shared `s_sram` storage 224/192 KB with floor 64 KB (`frames_min_kb=64`)
  and `code_arena_kb=64` carved from its top: usable arena 160 KB ARM /
  128 KB RISC-V (40 / 32 × 4 KB frames when pool empty) plus 64 KB SRAM
  code-VMEM arena; configured pools 160/128 KB (effective 96/64 KB); 3 processes; streamed flash app cache
  enabled (`flash_app_cache=1`, SCL patch 0007) with a 24 KB SRAM
  cache-globals region and 1 MB app store at `0x10300000`–`0x103FFFFF`;
  data files disabled; raw `.lib` files cached as `FK_LIBFILE`; `.unix_share`
  libraries are global `FK_LIBSHARE` units; fixed shared data window 4 MB at
  `0x61B00000`–`0x61EFFFFF`; SHM at `0x61F00000`. SD Partition 1 FAT32 holds
  seeded/user files; optional raw Partition 2 is VRAM swap. See
  `references/configuration-and-build-reference.md` for every key, CMake
  option, validation rule, generated file and shell option.
- **weact-rp2350:** 16 MB flash; same 48-table 32 MB window and 4 MB fixed
  shared-VA window; floor 64 KB, usable TLB/pool arena 160 KB ARM / 120 KB RISC-V
  (40 / 30 × 4 KB frames) plus 64 KB SRAM code arena; configured pools
  160/120 KB (effective 96/56 KB); 5 processes; 12 MB app store at `0x10400000`; streamed flash
  app cache, flash data files and libfile cache enabled; 24 KB SRAM
  cache-globals region (`flash_cache_globals_kb=24`). Cached app/library
  code runs XIP from flash; writable globals live in the 24 KB SRAM cache
  region; heap and stacks come from the SRAM pool. Uncached/`UNIX_CODE_IN_SRAM`
  apps fall back to SRAM loading.
- **Code-VMEM:** `tlb_smmu/code_vmem.c` + host test `tests/code-vmem`
  (191 checks; `make -C tests/code-vmem test`); `code_arena_kb=64` SRAM
  arena; persistent Flash app-store page backing with per-page CRC
  manifests (`dyn-share-objhdr-v5`). Paged fixtures in
  `tests/rp2350-unix-mixt/paged/` (build all ten with
  `make -C tests/rp2350-unix-mixt/paged all`; seed explicitly with `--app`):
  `paged-{arm,riscv}.elf` + `paged-main-{arm,riscv}.elf` (10 pages each),
  `paged-overlay-{arm,riscv}.elf` (5 base pages + 8-page reserved overlay
  window), and `paged-ovl-{a,b}-{arm,riscv}.elf` (8 read-only pages each).
  Level-2A explicit overlays: `UNIX_APP_NEEDS` v2 `.overlay_pages`,
  `UNIX_CODE_OVERLAY`, `sys_overlay_load`/`RV_RPC_OVERLAY_LOAD = 31`,
  `code_vmem_remap_pages`; overlays are self-contained read-only
  code/rodata (no `.data`/`.bss`, no `.lib` imports), all linked for the
  same window; old overlay pointers become invalid after switching.
  Guest overlay Flash writes park in the supervisor RPC wait loop on
  `sup_halt_req` while Core 0 writes Flash with XIP off. A/B/A uses 21
  logical pages (> 16-page/64 KB arena); `flash check` validates overlay
  entries and CRC. Hooks ARM `tlb_usagefault_hook`/RISC-V
  `tlb_code_fault_rv`, guest `RV_RPC_CODE_FAULT`; shell `codetest` and
  `code [info|stats|limit <n>|evict <pid> [page]|reset]`; board-verified
  on Pico 2 ARM/RISC-V (and all four profile/root images): native/guest
  paged and overlay fixtures, cached overlay reload, LRU eviction/refill,
  paged kill, `flash check` CRC OK; `test-shell.py` 52/52 with the four
  paged fixtures, 54/54 with all ten fixtures too.
- Seeded app files are embedded in the kernel image as byte arrays and
  rewritten to FAT32 at every boot. Seeded files count is currently 58
  (`APPS=all`); keep docs/counts/addresses consistent if you change it.
- Kernel image ends and `.xip` slot addresses are link-time facts:
  - `pico2`: ARM `0x100f17a8`, RISC-V `0x10103f18`, `rv_sup_xip` at
    `0x102F0000`
  - `weact-rp2350`: ARM `0x100f250c`, RISC-V `0x10104bd8`
  - Update these addresses in docs/figures whenever the image changes.

### Scheduler and guests

- Native threads are unpinned (`AFF=0+1`); µOS++ SMP schedules them.
  `idle_start_cpu()` gives new app/worker threads a one-shot initial
  placement hint; their trampolines restore `AFF=0x3`.
- On the first guest app, `core1_enter_guest()` takes Core 1 offline
  (`cpu_online(1,false)`), waits up to 2 s for Core 1 to leave a
  PRIMASK/swap critical section, copies the supervisor, switches ARCHSEL
  and launches Core 1. While a guest is active, all native threads and
  `guest-proxy` share Core 0.
- Guest apps are not µOS++ threads: `rv_sup`/`arm_sup` run on Core 1 with a
  cooperative task scheduler; `sys_thread_create()` returns `-1` for
  guests. Guest syscalls and VRAM traps are synchronous RPCs to
  `guest-proxy` on Core 0. Every guest `vread`/`vwrite`/`atomic_add`/print
  waits for it.
- RISC-V/Hazard3 has no FPU: float operations call software routines in
  libgcc/`rv_sup_xip`; ARM has hardware single-precision FPU. A
  single-thread RISC-V guest doing heavy FP math will appear much slower
  than a two-thread native ARM app; that is expected, not a scheduler bug.
  Progress lines in guest/single-thread solvers exist to show liveness.
- When the last guest exits, `core1_leave_guest()` restores Core 1 to
  native µOS++ SMP (`cpu_online(1,true)`).
- `shprintf` formats into a fixed 256-byte buffer. Never print long
  multi-line help text in one `shprintf`; split into per-line calls or it
  truncates (`sdrp2350` incident).

## 3. Change-specific rules

### Kernel / TLB / supervisor / scheduler edits

- Preserve both root ISAs: guard ISA-specific code with `ROOT_RV`,
  `__riscv` or CMake `CMAKE_SYSTEM_PROCESSOR`, and compile all four presets.
- `tlb_port_lock()` masks interrupts and takes SIO spinlock 31; keep lock
  hold times bounded and never sleep/yield while holding it.
- Flash writes park Core 1 per XIP-off sector; do not hold TLB/locks across
  a flash park or assume XIP while writing.
- Preserve `TLB_MAX_THREAD_BINDS = max_procs * (2 + uos_threads_per_proc)`
  and `DL_EXIDX_MAX` checks if changing process/thread counts.
- `core1_enter_guest()` waiting for core offline must tolerate long
  interrupt-masked SD swap operations; keep a generous timeout and error.
- `guest_proxy_func()` must remain responsive to guest RPCs; avoid
  busy-holding Core 0 or deadlocking on mutexes.

### Shell/help/command edits

- Test `help` output contains the final commands (`lib [ls|rm ...]`), not
  just `Commands:`; remember `shprintf`'s 256-byte limit.
- Keep shell commands compatible with `test-shell.py`/`mux.py --test`
  (prompt `:/# `, markers, timeouts, FRAME counts, etc.).
- Python host tools: run `python3 -m py_compile <file>` after edits.

### App/build seed changes

- App/library source changes alter embedded seed arrays and can move all
  four image ends; `rv_sup` changes affect the two ARM-root images, `arm_sup`
  changes the two RISC-V-root images. After rebuild, update addresses in:
  `README-PICO2.md`, `README.md`, `example.md`, `execution_steps.md`,
  `docs/ABSTRACT.md`, `docs/ABSTRACT_explained.md`, `docs/TLB-SMMU-MIXT.md`,
  `docs/cpp_apps_design.md`, `docs/elf_combinations.md`,
  `docs/libraries.md`, `docs/new_app.md`,
  `docs/psram_flash_apps_design.md`, `docs/figures/make-figures.py`;
  then run `python3 docs/figures/make-figures.py`.
- With `flash_app_cache=1` seeded app files are limited by the app-store
  size (`app_store_mb * 1024 * 1024`: 1 MB `pico2`, 12 MB `weact-rp2350`,
  checked by `cmake/seed-apps.py`); fallback/cache-off builds limit them to
  `pool_kb*1024 - 1`. `.lib` files up to 1 MB. Names: letters/digits/
  `-`/`_`, one dot, ≤63 chars; no duplicates or `README.TXT`. The optional
  `tests/rp2350-unix-mixt/huge/` fixture (`huge-arm.elf`/`huge-riscv.elf`,
  8,000 functions + 32,768-word table; ~306,944 B ARM / ~363,614 B RV
  loaded; 587,388 B / 687,192 B files, built by its Makefile or Linux host
  gate) is **not** seeded by the default 58-file set and must run through
  the streamed flash cache. It is absent from the board after a normal
  flash: copy both ELF files to FAT32 Partition 1 via a card reader (no
  reflash) or embed with `--app` (reflash changes image ends); `--push`
  cannot carry them (>128 KB serial limit). `test-shell.py` detects
  `huge-arm.elf` and runs both optional checks only when present.
- `APPS=all` currently means 58 files (14 built-ins + 6 mat/smp_mat
  solvers + 2 `shm_cpp` apps + 14 shared-library test apps + 22 `.lib`
  fixtures), plus `README.TXT` written separately.
- Keep both `os_config.json` and `os_config-weact-rp2350.json` compatible
  with shared code; profile-specific behavior must key off `CFG_*` /
  `FLASH_APP_CACHE` / `FLASH_DATA_FILES` / `FLASH_CACHE_GLOBALS_KB`, not
  board names.

### Docs and commit bookkeeping

- Build the four presets before updating addresses; grep old addresses to
  ensure no stale copies remain.
- Run `git diff --check`; update generated figures and commit/push on
  `dyn-code-share-reloc` (remote `origin`) when the task changes this repo
  (follow user scope).
- Keep docs statements synced across `README.md`, `README-PICO2.md`,
  `docs/TLB-SMMU-MIXT.md`, `docs/new_app.md`, `docs/code_organization_and_build.md`.

## 4. Linux and host-side checks

- Code-VMEM core host test: `make -C tests/code-vmem test` (191 checks).
- Portable app sources must compile/run on Linux with standard tools:
  ```sh
  gcc -O2 -pthread tests/rp2350-unix-mixt/solver/smp_mat_clean.c -o /tmp/opencode/smp_mat_clean
  g++ -O2 -std=c++20 -pthread tests/rp2350-unix-mixt/solver/smp_mat_cpp.cpp -o /tmp/opencode/smp_mat_cpp
  ```
  Both must print `PASS` and `max|x-x_true| ≈ 2e-6`.
- Board tests (run by user):
  ```sh
  ./shell.sh --board pico2       --root arm   --test --dev /dev/ttyACM0
  ./shell.sh --board pico2       --root riscv --test --dev /dev/ttyACM0
  ./shell.sh --board weact-rp2350 --root arm   --test --dev /dev/ttyACM0
  ./shell.sh --board weact-rp2350 --root riscv --test --dev /dev/ttyACM0
  ```
- Paged/overlay fixtures are not in the 58-file default seed: build
  `make -C tests/rp2350-unix-mixt/paged all`, then add the four paged and
  six overlay ELFs with `--app /abs/.../paged/<name>.elf` (or copy them to
  the FAT32 root) before running the board tests; `test-shell.py` then
  reports 54/54 instead of 52/52.
- Manual solvers: `./shell.sh --board ... --root ... --mux`, then
  `spawn smp_mat_cpp_arm.elf smp_mat_cpp_rv.elf`; or `--apps` to reduce
  the seeded set while iterating.

## 5. Fast troubleshooting

| Symptom | Cause / fix |
|---|---|
| HardFault `CFSR=0x00040000` (`INVPC`), bad PC/LR after `sys_thread_create` | Worker stack overflow; add/raise `.stack` and `.thread_stack` in `UNIX_APP_NEEDS` (`smp_mat_clean`: 8 KB + 8 KB, heap 512). |
| `help` ends at `sdrp2350-arm:/#` | `shprintf` 256 B truncation; print each help line separately. |
| Guest launch error `[hetero] ERROR: Core 1 did not leave the scheduler` | Native Core 1 thread held interrupts for a long SD-swap syscall; timeout is now 2 s; check lock hold times. |
| `exec: 'app': UNIX_CODE_PAGED needs page-separated .text/.rodata ...` | Build paged fixtures with the `-O2 -falign-functions=4096 -ffunction-sections` Makefile (`tests/rp2350-unix-mixt/paged/`); no `.lib` imports or writable data in paged/overlay images. |
| `overlay: ...` / `overlay window remap failed` / `code arena has no N-page span` | Parent did not reserve enough `.overlay_pages`, overlay image is not self-contained/read-only or linked for the wrong window, arena is full/busy, or `span_pages + overlay_pages > CODE_ARENA_PAGES` (16 pages on no-PSRAM); free/kill other paged apps and verify overlay flags/flash entry. |
| RISC-V guest looks stalled beside native ARM solver | Same reasons as above: single-thread guest + software float + Core 0 RPC proxy share; check `[SMP-MAT] eliminate block k / 24 row r / n` progress lines and `ps`. |
| `exec: no free SRAM in the pool` / needs N bytes | Reduce app globals/stack/heap (`UNIX_APP_NEEDS`), kill apps (`ps`/`kill`), or check `free`. |
| `flash put` fails on pico2 | `flash_data_files=0` on pico2; only `weact-rp2350` enables flash data files. |
| App runs from SRAM on pico2 | Expected only for `UNIX_CODE_IN_SRAM` or fallback after a cache/space miss; pico2 does have the streamed flash app cache enabled in its 1 MB app store. |
| Image address mismatch in docs | Rebuild all four presets and update every doc `__flash_image_end` occurrence + figures. |
