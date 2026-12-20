# App / `app_lib` CMake and Makefile integration checklist

## CMake (`cmake/guest-apps.cmake`)

### Built-in apps

`BUILTIN_APPS` entries are:
`<FAT name>:<build name>:<ISA>:<kind>`

```cmake
set (BUILTIN_APPS
  hello-arm:hello:ARM:lite ...
  mat-arm:mat_arm:ARM:mat mat-riscv:mat_rv:RV:mat
  smp_mat_clean_arm:smp_mat_clean_arm:ARM:matclean
  smp_mat_clean_rv:smp_mat_clean_rv:RV:matclean
  smp_mat_cpp_arm:smp_mat_cpp_arm:ARM:matcpp
  smp_mat_cpp_rv:smp_mat_cpp_rv:RV:matcpp)
```

For a new source layout add a branch in the `foreach (_e ${BUILTIN_APPS})`
loop:

```cmake
elseif (_kind STREQUAL "matcpp")
  set (_src "${MIXT}/solver/smp_mat_cpp.cpp")
  set (_dep "${MIXT}/solver/mat_common.h" "${LITE}/unix_abi.h")
  set (_lang_arg LANG CXX)
```

Then `app_elf(${_n} ${_isa} FAT "${_f}.elf" ${_lang_arg} SOURCES "${_src}"
DEPENDS ${_dep} "${LIBUNIX}/unix.h")` produces
`build/<preset>/apps/<build name>.ELF` and seeds `<FAT name>.elf`.
`APPS=all` includes it; `seed-apps.py` checks name/size and generates
`gen/seed_apps.h`/`seed_apps_rv.h`; kernel relinks.

### Built-in libraries and test apps

- C fixture: add name to `LIB_C_FIXTURES` and set `SRC_<name>` to its
  source path (relative to `LIBS_DIR`). C++ fixture: `LIB_CXX_FIXTURES` +
  `SRC_<name>`. Add headers to `LIBS_DIR`/`LIBS_INCLUDES`/`LIBS_DEPS`.
- `app_lib()` builds `name-arm.lib`/`name-riscv.lib`, links libunix +
  libgcc-app, links `-r` with `app_elf.ld`, strips and localizes
  `libunix`/`libgcc` symbols (`gen-lib-loc.py`). No crt0.
- Test app: add to `LIB_TEST_APPS` as
  `<buildname>:<FAT name>:<ISA>:<LANG>:<source relative to libs/>`, for
  both ARM and RV. The loop calls `app_elf(...)` with `LANG` and include
  dirs; it only builds library fixtures if at least one selected test app
  needs them.
- `math_lib()` has a special rule (`m.c`, `-u sinf ...`, `-lm`) and exports
  only five math functions; do not imitate this for normal libs.

### `EXTRA_APPS` / prebuilt

- Absolute paths only, `;`-separated in CMake / repeated `--app` in
  `shell.sh`. Files are seeded under their basename; `.lib` limit 1 MB,
  app limit `app_store_mb*1024*1024` when the flash app cache is enabled
  (1 MB pico2 / 12 MB WeAct); cache-off/fallback limit is
  `SRAM_POOL_KB*1024 - 1`.

## Standalone Makefile (`tests/rp2350-unix-mixt/elf-app.mk`)

App Makefile:

```make
ROOT ?= ../../..
include ../elf-app.mk

all: my_app-arm.elf my_app-riscv.elf

my_app-arm.elf: my_app.c libunix
	$(ARM_CC) $(ARM_FLAGS) $(C_FLAGS) $< $(ARM_LIBS) -o $@.full
	$(ARM_OBJCOPY) $(ARM_STRIP) $@.full $@

my_app-riscv.elf: my_app.c libunix
	$(RV_CC) $(RV_FLAGS) $(C_FLAGS) $< $(RV_LIBS) -o $@.full
	$(RV_OBJCOPY) $(RV_STRIP) $@.full $@
```

C++ app: use `$(ARM_CXX)`/`$(RV_CXX)` and `$(CXX_FLAGS)` (or
`$(EH_FLAGS)` with `$(ARM_FLAGS)` on ARM; on RISC-V exception builds use
`$(RV_EH_FLAGS)` + `crtbegin-rv.o` first / `crtend-rv.o` last as in
`libs/Makefile`).

Library Makefile (from `tests/rp2350-unix-mixt/libs/Makefile`):

```make
ROOT ?= ../../..
include ../elf-app.mk

INC = -Iinclude
ARM_LIB_LIBS = $(LIBUNIX)/build-arm/libunix-arm.a $(LIBUNIX)/build-arm/libgcc-app-arm.a
RV_LIB_LIBS  = $(LIBUNIX)/build-rv/libunix-rv.a $(LIBUNIX)/build-rv/libgcc-app-rv.a
ARM_LIB_STRIP = $(ARM_STRIP) --localize-symbols=loc-arm.txt
RV_LIB_STRIP  = $(RV_STRIP) --localize-symbols=loc-riscv.txt

loc-arm.txt: libunix
	$(XPACKS_BIN)/arm-none-eabi-nm -g --defined-only $(ARM_LIB_LIBS) 2>/dev/null \
	  | awk 'NF == 3 { print $$3 }' | sort -u > $@

loc-riscv.txt: libunix
	$(XPACKS_BIN)/riscv-none-elf-nm -g --defined-only $(RV_LIB_LIBS) 2>/dev/null \
	  | awk 'NF == 3 { print $$3 }' | sort -u > $@

my_lib-arm.lib: src/my_lib.c libunix loc-arm.txt
	$(ARM_CC) $(ARM_FLAGS) $(C_FLAGS) $(INC) $< $(ARM_LIB_LIBS) -o $@.full
	$(ARM_OBJCOPY) $(ARM_LIB_STRIP) $@.full $@
	rm -f $@.full

my_lib-riscv.lib: src/my_lib.c libunix loc-riscv.txt
	$(RV_CC) $(RV_FLAGS) $(C_FLAGS) $(INC) $< $(RV_LIB_LIBS) -o $@.full
	$(RV_OBJCOPY) $(RV_LIB_STRIP) $@.full $@
	rm -f $@.full
```

The app does not list libraries: `exec` discovers `*-arm.lib`/`*-riscv.lib`
on the SD card by importing symbols. Pushing with
`./shell.sh --push x-arm.lib` or `shell.sh --app` puts them on the card.

## Verification snippets

```sh
B=build/arm/apps
xpacks/.bin/arm-none-eabi-readelf -h $B/my_app.ELF | grep -E 'Type|Machine'
xpacks/.bin/arm-none-eabi-readelf -x .unix_needs $B/my_app.ELF
xpacks/.bin/arm-none-eabi-nm -u $B/my_app.ELF
xpacks/.bin/arm-none-eabi-nm $B/my_lib.ELF   # T/D/B own exports; locals lowercase

# size/placement checks: cached app <= app-store size; fallback plan <= pool-1
ls -l $B/my_app.ELF
```

Linux portability check before board:

```sh
gcc -O2 -pthread tests/.../my_app.c -o /tmp/opencode/my_app && /tmp/opencode/my_app
g++ -O2 -std=c++20 -pthread tests/.../my_app.cpp -o /tmp/opencode/my_app_cpp && /tmp/opencode/my_app_cpp
```

Code-VMEM fixtures (not part of default `--all`; build/test host side):

```sh
make -C tests/code-vmem test             # 191 checks
make -C tests/rp2350-unix-mixt/paged all # four paged + six overlay ELFs
```

Board test (user runs hardware):

```sh
./shell.sh --board pico2|weact-rp2350 --root arm|riscv --test
./shell.sh --board pico2|weact-rp2350 --root arm|riscv --mux
# in shell: exec my_app-arm.elf   (or spawn ...)
# paged/overlay: add ten fixture ELFs with --app before --test;
# test-shell.py then reports 54/54 (52/52 with four paged fixtures only).
```

When the image changes, update all doc `__flash_image_end` addresses,
`docs/figures/make-figures.py`, regenerate figures, and update seed counts/
tables if a seeded app or library was added or removed.
