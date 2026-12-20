# Configuration and build reference — no-PSRAM pico2 / weact-rp2350

Verified against `/home/dan/Downloads/PICO2/mmu-pico2` (branch
`dyn-code-share-reloc`) on 19 December 2026. Authoritative companion:
`../../pico2-unixmixt-dev/references/configuration-and-build-reference.md`.
If code/config changes, update both and re-check maps/generated headers.

## 1. Tools, clones and patches

- Pinned in `package.json`, linked into `xpacks/.bin/` by `xpm install`:
  ARM GCC `15.2.1-1.1.1`, RISC-V GCC `15.2.0-1.1`, OpenOCD `0.12.0-7.1`.
- `CMakeLists.txt` requires `CMAKE_C_COMPILER` under the project's
  `xpacks/.bin/`; `shell.sh` runs `xpm install` if tools are missing.
- Host requirements: CMake ≥3.25 for presets (minimum 3.20), Ninja, Python 3,
  Git, xpm.
- `scripts/clone-deps.sh` clones/patches under `build/xpacks/`:
  - `@micro-os-plus/micro-os-plus-iii` (`smp-2026-11-27`) + 6 patches in
    `patches/micro-os-plus-iii/` (local branch `tlb-smmu-local`);
  - `micro-os-plus-iii-cortexm`, `micro-os-plus-iii-riscv`,
    `micro-os-plus-iii-devices-rp2xxx` (`smp`);
  - `@dan-maio/SCL-shared-new` (`master`) + `common-elf-reader` submodule,
    7 patches in `patches/SCL-shared-new/` (0001–0007; 0007 = streamed
    split-set) and 1 in `patches/elf32_read_parse-new/`.
  - Overrides: `UOS_GIT_BASE`, `UOS_KERNEL_BRANCH`, `UOS_CORTEXM_BRANCH`,
    `UOS_RISCV_BRANCH`, `UOS_RP2XXX_BRANCH`, `SCL_GIT_BASE`, `SCL_BRANCH`.

## 2. Presets, profiles, final images

| Preset | Profile JSON | Root | Build dir | Final ELF |
|---|---|---|---|---|
| `arm` | `os_config.json` (`pico2`) | ARM | `build/arm` | `rp2350-unix-lite.elf` |
| `riscv` | `os_config.json` (`pico2`) | RISC-V | `build/riscv` | `rp2350-unix-mixt-rv.elf` |
| `weact-arm` | `os_config-weact-rp2350.json` | ARM | `build/weact-arm` | `rp2350-unix-lite.elf` |
| `weact-riscv` | `os_config-weact-rp2350.json` | RISC-V | `build/weact-riscv` | `rp2350-unix-mixt-rv.elf` |

Common preset: Ninja, `xpacks/.bin` first in PATH, `INTERACTIVE_SHELL=ON`,
`BOARD_PROFILE` set to `pico2` or `weact-rp2350`. Boards: standard Pi Pico 2
(RP2350A, 4 MB flash) and WeAct RP2350B (16 MB flash), both 520 KB SRAM, no
PSRAM, microSD SPI0 GPIO16–19 @12 MHz, UART0 GPIO0/1, LED GPIO25.

## 3. `os_config*.json` keys and values

Both files share the schema validated by `cmake/os-config.cmake`; keys become
uppercase defines in `<build>/gen/os_config.h` and decimal `CFG_<KEY>`.

| Key | `pico2` | `weact-rp2350` | Meaning |
|---|---:|---:|---|
| `board.uart_tx_pin` / `uart_rx_pin` / `led_pin` | 0 / 1 / 25 | same | UART0/LED pins |
| `sram.frames_kb` | 64 | 64 | nominal 4 KB frames in shared SRAM arena |
| `sram.frames_min_kb` | 64 | 64 | TLB floor in arena (16 frames) |
| `sram.max_procs` | 3 | 5 | process slots |
| `sram.default_stack_kb` | 8 | 12 | default main stack |
| `sram.thread_stack_kb` | 2 | 3 | default second-thread stack |
| `sram.uos_threads_per_proc` | 1 | 2 | extra µOS++ API threads allowed |
| `sram.default_heap_kb` | 4 | 6 | default app heap |
| `sram.sram_pool_kb_arm` | 160 | 160 | ARM root pool |
| `sram.sram_pool_kb_riscv` | 128 | 120 | RISC-V root pool |
| `sram.l2_tables` | 48 | 48 | SRAM 2 KB page tables (96 KB total; 32 window + L1/VMA) |
| `sram.vram_window_mb` | 32 | 32 | VRAM window MB |
| `sram.code_arena_kb` | 64 | 64 | SRAM code-VMEM arena carved from `s_sram` top (0..512, multiple of 4) |
| `guest.guest_max_tasks` | 3 | 5 | mailbox guest tasks (`max_procs..11`) |
| `psram.*` | `0x11080000`, 512, 32, 96, `0x11100000`, 64, 512, 1024 | same | retained for schema/validation; **unused** (`PICO2_NO_PSRAM=1`) |
| `flash.flash_base` | `"0x10000000"` | same | XIP flash base |
| `flash.flash_mb` | 4 | 16 | flash size MB |
| `flash.app_store_base` | `"0x10300000"` | `"0x10400000"` | app store base, 4 KB aligned |
| `flash.app_store_mb` | 1 | 12 | app store size |
| `flash.flash_app_cache` | 1 | 1 | streamed linked-app cache, XIP code |
| `flash.flash_data_files` | 0 | 1 | `flash put` / `sys_flash_map*` data files |
| `flash.flash_libfile_cache` | 1 | 1 | raw `.lib` cache as `FK_LIBFILE` |
| `flash.flash_cache_globals_kb` | 24 | 24 | SRAM cache-globals region (multiple of 4 KB) |

### Derived values, validation, image ends

- `SRAM_POOL_KB` = ARM/RISC-V key for root; `VRAM_WINDOW_SIZE = VRAM_WINDOW_MB
  * 1024 * 1024`; `TLB_MAX_THREAD_BINDS = max_procs * (2 +
  uos_threads_per_proc)` = 9 `pico2` / 20 WeAct (≤64);
  `DL_EXIDX_MAX = max(16, 4*max_procs)` = 16 / 20;
  `CODE_ARENA_PAGES = code_arena_kb / 4` = 16; usable arena is
  `(frames_kb + sram_pool_kb)*1024 - code_arena_kb*1024`.
- PSRAM-derived defines still emitted for schema compatibility:
  `PSRAM_HEAP_BASE`, `PSRAM_HEAP_ROOT_KB`, `TLB_PSRAM_SWAP_OFF` (unused).
- Validation: pins 0..47; `max_procs ≥1`; `guest_max_tasks` 1..11 and
  ≥`max_procs`; `l2_tables` 1..256; `vram_window_mb ≤ l2_tables` and 2..256;
  frames multiple of 4/min ≤ frames; stacks 1..64 KB; thread-bind product
  ≤64; pools multiple of 4 KB and ≥ defaults sum; `code_arena_kb` multiple
  of 4, 0..512 KB and leaves ≥ default app in both profile pools; PSRAM keys
  still within their validation ranges; flash/app-store 4 KB aligned inside
  flash; cache booleans 0/1; `flash_cache_globals_kb` multiple of 4 KB and
  ≥4 KB when app cache is on without PSRAM.
- Linker asserts: kernel image end ≤ `app_store_base`; ARM `.rv_sup_xip` at
  `0x102F0000` fits before app store; RISC-V µOS++ heap ≥46 KB.
- Current image ends (default 58 seeds): `pico2` ARM `0x100f17a8`, RV
  `0x10103f18`; `weact-rp2350` ARM `0x100f250c`, RV `0x10104bd8`.
  `rv_sup_xip` slot `0x102F0000`–`0x10300000`.

## 4. CMake options (`CMakeLists.txt`)

| Option | Default | Notes |
|---|---|---|
| `BOARD_PROFILE` | `pico2` | `pico2` or `weact-rp2350` |
| `SYS_KHZ` | `250000` | system clock kHz |
| `SD_SPI_MHZ` | `12` | microSD SPI clock MHz (validated 12) |
| `PICO2_NO_PSRAM` | `ON` | both profiles no-PSRAM |
| `SD_PIO_SDIO` | `OFF` | `ON` fails configure (only SPI0 GPIO16–19) |
| `INTERACTIVE_SHELL` | `OFF` CMake, `ON` presets | shell vs non-interactive lean exit |
| `EXTRA_DEFS` | empty | extra compile definitions (`;` list) |
| `APPS` | `all` | `all`, `none`, or list of built-in/test names |
| `EXTRA_APPS` | empty | prebuilt absolute paths (`;` list), seeded by basename |
| `UOS_XPACKS_DIR` | `${PROJECT_SOURCE_DIR}/build/xpacks` | µOS++/SCL clones root |

Kernel compile definitions: `HW_BUILD`, `OS_NCPU=2`,
`OS_USE_SMP_SCHEDULER=1`, `INTERACTIVE_SHELL`, `BOARD_PROFILE_NAME`,
`BOARD_TITLE`, `BOARD_DESC`, `TLB_PSRAM_SWAP_OFF`, `PICO2_NO_PSRAM`,
`TLB_SRAM_L2_TABLES`, `VRAM_WINDOW_MB`, `TLB_MAX_THREAD_BINDS`,
`DL_EXIDX_MAX`, `OS_INTEGER_RTOS_MAIN_STACK_SIZE_BYTES` (16 KB ARM root /
8 KB RV root), `EXTRA_DEFS`. Flags: `-O2 -g3 -ffunction-sections
-fdata-sections -Wall -Wextra -Wno-unused-parameter -fmacro-prefix-map=...`;
C `-std=gnu11`; C++ `-std=gnu++20 -fno-exceptions -fno-rtti
-fno-use-cxa-atexit`. Link: `-nostartfiles -Wl,--gc-sections`, map, nano
specs, `-Wl,--no-warn-rwx-segments`, `__os_app_store_base`,
`__os_flash_len`, kernel objects, `tlb-smmu::tlb-smmu`,
`micro-os-plus::board`, `m`, `scl::reloc`, full libsupc++ (RV wraps
`_Unwind_Find_FDE`).

ISA flags:
- ARM kernel/board: `-mcpu=cortex-m33 -mthumb -mfloat-abi=hard
  -mfpu=fpv5-sp-d16`; apps add `-mlong-calls -Os -ffreestanding -nostdlib
  -fno-pic`.
- RISC-V kernel/board: `-march=rv32ima_zicsr_zifencei_zba_zbb_zbs_zbkb_zca_zcb_zcmp
  -mabi=ilp32 -mcmodel=medany`; apps `-march=rv32imac_zicsr_zifencei_zba_zbb_zbs
  -mabi=ilp32 -mcmodel=medany -mno-relax -msmall-data-limit=0
  -fno-asynchronous-unwind-tables -fno-unwind-tables`.

## 5. Generated outputs and memory facts

- `gen/os_config.h`: profile/derived defines.
- `gen/seed_apps.h` (ARM) / `gen/seed_apps_rv.h` (RV): supervisor arrays,
  58 seeded file arrays, `g_seed_apps[]`, `SEED_NAPPS 58u`.
- `gen/uos_exports.S`: sorted µOS++ export table.
- `apps/*.ELF`, `apps/*.LIB`, `apps/rv_sup.bin`, `apps/rv_sup_xip.bin`,
  `apps/arm_sup.bin`, `apps/loc-*.txt`, `apps/rv_sup_fde/`,
  `apps/libunix-{arm,rv}/`, final ELF/map.
- Seed limits (`cmake/seed-apps.py`): app `1..app_store_mb*1MiB`
  (`pico2` 1,048,576 B; WeAct 12,582,912 B; cache-off fallback is
  `pool_kb*1024-1`); `.lib` ≤1 MiB; FAT name `[A-Za-z0-9_-]+(\.[A-Za-z0-9_-]+)?`
  ≤63 chars; no duplicate/`README.TXT`.
- **SRAM layout:** 520 KB; linker RAM ends `0x2007C000` ARM / `0x2007A000`
  RV. `rv_sup.bin` 5,676 B at `0x2007C000` (8 KB slot; entry `0x2007C200`),
  `rv_sup_xip.bin` 33,864 B at `0x102F0000`; `arm_sup.bin` ~19 KB (19,004 B
  pico2 / 19,012 B WeAct) at `0x2007A000` (20 KB slot); mailbox
  `0x2007F000`; guest stack top `0x20080000`. ARM spare 14,760 B (`pico2`,
  `__StackTop 0x20078658`) / 12,256 B (WeAct, `0x20079020`); RV µOS++ heap
  51,264 B (pico2, `0x2006D7C0`–`0x2007A000`) / 59,296 B (WeAct,
  `0x2006B860`–`0x2007A000`), link assert ≥46 KB.
- **SRAM arena/tables:** shared `s_sram` storage
  `(frames_kb+pool_kb)*1024`: `pico2` 224/192 KB, WeAct 224/184 KB; top
  `code_arena_kb` = 64 KB is the SRAM code-VMEM arena, leaving usable
  TLB/pool arena `pico2` 160 KB ARM / 128 KB RV (40/32 frames idle), WeAct
  160 KB ARM / 120 KB RV (40/30); TLB floor 64 KB (16 frames); configured
  pools 160/128 KB pico2, 160/120 KB WeAct (effective 96/64 and 96/56 KB);
  48 SRAM page tables = 96 KB; swap bitmap 32 KB; SRAM cache-globals 24 KB;
  code arena descriptors static + 4 KB `s_code_stage` staging buffer.
- **VRAM:** 32 MB `0x60000000`–`0x61FFFFFF`: 27 MB private/general
  (`0x60000000`–`0x61AFFFFF`), 4 MB fixed shared-VA data window
  `0x61B00000`–`0x61EFFFFF` (`__unix_sys` page at `0x61B00000`, allocations
  from `0x61B01000`), 1 MB SHM `0x61F00000`–`0x61FFFFFF` (ASID 0, up to 16
  named segments). Kernel `.vram_bss` scratch 1 MB; `vtest` 1 MiB.
- **SRAM app memory:** streamed cache path uses flash extent for code +
  ordinary libraries, 24 KB SRAM cache-globals block for globals/lib_hdr,
  pool block for heap + main stack; fallback/`UNIX_CODE_IN_SRAM` uses one
  pool block for whole app group. Second-thread stack separate pool block.
  Native heap grows up to 7 pool regions (min 8 KB doubling; no PSRAM);
  guest heap grows via `RV_RPC_HEAP_GROW` up to 4 regions.
- **PSRAM:** not present; all PSRAM keys/features unused/compiled out.

## 6. Seeded files (`APPS=all`, 58)

- 14 built-ins (`hello`, `vmem`, `smp`, `prod`, `cons`, `quiet`, `case` ×
  ARM/RV).
- 6 solvers (`mat-arm/riscv`, `smp_mat_clean_arm/rv`,
  `smp_mat_cpp_arm/rv`).
- 2 `shm_cpp` apps (`shm_cpp_prod-arm`, `shm_cpp_cons-riscv`).
- 14 shared-library test apps (`sa`, `sb`, `sh-cppsh`, `cb`, `shx`,
  `myl-fmif-myl1-myl2`, `pc-prov-cons` × ARM/RV).
- 22 `.lib` fixtures (`shp`, `shq`, `shc`, `cppsh`, `cbk`, `fmif`, `myl1`,
  `myl2`, `prov`, `cons`, `m` × ARM/RV; 11/ISA).
- `README.TXT` written separately at boot. Optional `huge` fixture is NOT
  seeded (8,000 functions + 32,768-word table; loaded ~306,944 B ARM /
  ~363,614 B RV; files 587,388 B / 687,192 B; build with
  `make -C tests/rp2350-unix-mixt/huge`, copy both ELFs to FAT32 root or
  seed with `--app`; `--push` capped 128/120 KB; `test-shell.py` runs both
  only when `huge-arm.elf` is on card; host gate always runs host `huge`).

## 7. `shell.sh` and host tools

- Options: `--board pico2|weact-rp2350` (`--profile` alias), `--root
  arm|riscv`, `--sd-mhz N`, `--spi` accepted, `--sdio` rejected, `--all`,
  `--apps "LIST"`, `--app FILE` (repeatable), `--flash`,
  `--dev /dev/ttyACMx`, `-a|--attach`, `--mux`, `--pty`, `--test`,
  `--push FILE [REMOTE]`, `--pull REMOTE [LOCAL]`, `--cmd "CMD"`.
- `--mux/--pty/--test` without `--root` attach to the running board (no
  build/flash); `--test` with `--root` builds/flashes and implies `--all`.
- Environment: `DEV`, `SYS_KHZ=250000`, `SD_SPI_MHZ=12`, `SD_PIO_SDIO=0`,
  `OPENOCD=xpacks/.bin/openocd`; `MMU_BOARD_PROFILE` passed to `xfer.py`,
  which reads selected JSON for push limit (128 KB pico2 / 120 KB WeAct;
  runtime `rx` uses largest free pool block and can be smaller).
- Build/flash: configures `<preset>` with explicit `-DBOARD_PROFILE`,
  `-DSYS_KHZ`, `-DSD_SPI_MHZ`, `-DSD_PIO_SDIO`, `-DINTERACTIVE_SHELL=ON`,
  `-DAPPS`, `-DEXTRA_APPS`; skips flash only when `build/.flashed` matches
  profile+root+SHA-256 (else SWD reset); OpenOCD CMSIS-DAP,
  `FLASHSIZE 0x400000` / `0x1000000`, rescue reset, program+verify; success
  checked by `Verified OK`.
- Host tools: `mux.py` split TUI/PTY/`--test` (19/19 on WeAct),
  `term.py`, `xfer.py` (CRC32 push/pull/cmd, baud bounce), `test-shell.py`
  (46/46 default 58 seeds; 52/52 when the four paged fixtures are seeded;
  54/54 when all ten paged+overlay fixtures are seeded too;
  checks help/commands/FAT32/`shm_cpp`/`shx`+14 shared-library apps/vtest/
  line editing/SHM `0x61f00000`/free frames 40 Pico 2 ARM, 32 Pico 2 RV,
  40 WeAct ARM, 30 WeAct RV with 64 KB code arena; paged fixture runs,
  cached overlay reload/A-B-A switching, `code limit 4` eviction and paged
  kill; `--mat` adds solvers; optional `huge` pair if present). The ten
  paged/overlay ELFs are built by `make -C tests/rp2350-unix-mixt/paged all`
  and added with `--app` (not in the 58-file default seed).

## 8. Flash/SD/persistence and source ownership

- **Flash `pico2` (4 MB):** kernel ~0.94/1.02 MB ends `0x100f17a8` /
  `0x10103f18`; `rv_sup_xip` slot `0x102F0000`; 1 MB store
  `0x10300000`–`0x103FFFFF`: two 16 KB directory copies (253 usable entries,
  CRC superblocks), extents for streamed `FK_APP`/`FK_LIBSHARE`, raw
  `.lib` copies (`FK_LIBFILE`), last 4 KB scratch; `flash_data_files=0`.
- **Flash `weact-rp2350` (16 MB):** kernel ends `0x100f250c` /
  `0x10104bd8`; same `rv_sup_xip`; 12 MB store `0x10400000`–`0x10FFFFFF`
  with app cache, `.lib` cache, shared units and `FK_DATA` data files.
- Both: `flash_app_cache=1` (SCL patch 0007), cached code XIP, globals in
  24 KB SRAM cache region, `.unix_share` fixed-VA at `0x61B00000`–`0x61EFFFFF`;
  fallback/`UNIX_CODE_IN_SRAM` links whole app group in SRAM pool block.
- **SD:** Partition 1 FAT32 (4 MiB aligned, type 0x0C label RP2350DATA);
  Partition 2 optional raw swap 1 GB type 0x82 (last 256 KB reserved;
  262,080 usable slots). `scripts/format-sdcard.sh /dev/sdX [1024]`.
- Every boot rewrites seeded names to FAT32; other files stay.
- Ownership map: `CMakeLists.txt`, `CMakePresets.json`, `cmake/*`,
  `tlb_smmu/CMakeLists.txt`, `tests/rp2350-unix-lite/{main.cpp,fat32.*,
  unix.ld,unix_abi.h,libunix/,apps*/,rv_sup/}`,
  `tests/rp2350-unix-mixt/{root-rv/,arm_sup/,shared/,solver/,shm_cpp/,
  libs/,host/,huge/,mux.py,term.py,xfer.py,test-shell.py,elf-app.mk}`,
  `shell.sh`, `scripts/*`, `patches/*`, `docs/build-pdf.sh`.

## 9. Known doc/script drift to watch

- Imported upstream design docs (`summary.md`, `PIC.md`, `dynamic_design.md`,
  `psram_flash_apps_design.md`) keep upstream PSRAM analysis; only
  explicitly marked current/no-PSRAM sections apply.
- Trust current `os_config*.json`, CMake files, maps, `main.cpp`,
  `unix_abi.h`, generated seed headers and actual host/board output.
