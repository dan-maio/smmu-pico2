#!/bin/bash
# generate.sh - regenerate the mmu-pico2 project for the Pico 2 (RP2350A,
# 4 MB flash, no PSRAM), following README.md sections 1-7:
#   1. the project itself, cloned from https://github.com/dan-maio/smmu-pico2
#      (branch main, or the commit REV);
#   2. xpm install: the pinned xPack compilers and OpenOCD (package.json);
#   3. scripts/clone-deps.sh: µOS++ IIIe SMP and SCL cloned from
#      https://github.com/dan-maio at the pinned commits, the local patches
#      applied with git am on branch tlb-smmu-local;
#   4. the test apps and both images (ARM and RISC-V roots), configured as
#      `shell.sh --all` configures them, plus the user-mode test apps;
#   5. the Linux host gate;
#   6. only with --flash ROOT: flash and open the shell (README 7,
#      `./shell.sh --root ROOT --all [--mux]`): it builds, flashes the Pico 2
#      over the Debug Probe (OpenOCD) and opens the terminal on its UART.
# Every command is traced (time-stamped) into $OUT/generate.log; the
# interactive shell of step 6 stays on the terminal (only its command is logged).
#
# Usage: generate.sh [--flash arm|riscv [--mux | --test]]   (env: OUT, URL, REV)
#   --mux   one window per app (mux.py);  --test   the automatic UART tests
set -euo pipefail
OUT=${OUT:-/tmp/mmu-pico2-gen}
URL=${URL:-https://github.com/dan-maio/smmu-pico2.git}
REV=${REV:-main}
P=$OUT/mmu-pico2
FLASH=""; SHELL_OPT=""
while [ $# -gt 0 ]; do
  case $1 in
    --flash) FLASH=${2:?--flash arm|riscv}; shift ;;
    --mux|--test) SHELL_OPT=$1 ;;
    *) echo "usage: $0 [--flash arm|riscv [--mux|--test]]"; exit 2 ;;
  esac; shift
done
mkdir -p "$OUT"
exec 3>&1 4>&2                       # the terminal, for the shell of step 6
exec > >(tee "$OUT/generate.log") 2>&1
PS4='+ [$(date +%T)] '
set -x

# --- 0. The machine ----------------------------------------------------------
uname -srm
git --version; cmake --version | head -1; ninja --version
make --version | head -1; python3 --version; node --version; xpm --version

# --- 1. The project, from GitHub ---------------------------------------------
rm -rf "$P"
git clone "$URL" "$P"
cd "$P"
git checkout -q "$REV"
git log -1 --format='%h %ad %s' --date=short

# --- 2. Tools: xPack compilers + OpenOCD (README 3) -------------------------
xpm install
ls -l xpacks/.bin | grep -E 'arm-none-eabi-gcc$|riscv-none-elf-gcc$|openocd$'
export PATH="$P/xpacks/.bin:$PATH"
arm-none-eabi-gcc --version | head -1; riscv-none-elf-gcc --version | head -1

# --- 3. µOS++ and SCL from GitHub, patches applied (README 4) --------------
scripts/clone-deps.sh

# --- 4. Test apps and the two Pico 2 images (README 6-7, shell.sh --all) ----
T=tests/rp2350-unix-mixt
EXTRA=""
for d in bigcpp guard files uosapi cppeh cppdemo; do
  make -s -C "$T/$d"
  for f in "$P/$T/$d"/*.elf "$P/$T/$d"/*.lib; do
    [ -e "$f" ] && EXTRA="${EXTRA:+$EXTRA;}$f"
  done
done
for f in libs/eh-cppeh-ehx-arm.elf libs/eh-cppeh-ehx-riscv.elf libs/cppeh-arm.lib \
         libs/cppeh-riscv.lib libs/ehx-arm.lib libs/ehx-riscv.lib; do
  make -s -C "$T/$(dirname $f)"
  EXTRA="$EXTRA;$P/$T/$f"
done
for root in arm riscv; do
  cmake --preset $root -DBOARD_PROFILE=pico2 -DSYS_KHZ=250000 -DSD_SPI_MHZ=12 \
    -DSD_PIO_SDIO=0 -DINTERACTIVE_SHELL=ON -DAPPS=all -DEXTRA_APPS="$EXTRA"
  cmake --build --preset $root
done
arm-none-eabi-size build/arm/rp2350-unix-lite.elf
riscv-none-elf-size build/riscv/rp2350-unix-mixt-rv.elf

# --- 5. Linux host gate -------------------------------------------------------
make -C $T/host test

# --- 6. Flash and open the shell (only with --flash) ---------------------------
if [ -n "$FLASH" ]; then
  ./shell.sh --board pico2 --root "$FLASH" --all $SHELL_OPT 1>&3 2>&4
fi

set +x
echo "DONE: $P (images: build/arm/rp2350-unix-lite.elf, build/riscv/rp2350-unix-mixt-rv.elf)"
echo "Flash + shell: $0 --flash arm|riscv [--mux|--test]   (or: cd $P && ./shell.sh --root arm --all)"
