# How code runs now, in plain English (including big code)

This page explains how Pico 2 / WeAct runs programs without PSRAM, and how
the new code-paging feature works. It avoids technical terms where possible.

## The normal way programs run

The board's flash memory is much bigger than its fast working memory.
So most programs do **not** copy their whole list of instructions into fast
memory. The instructions stay in flash, and the processor runs them directly
from there.

Only the changing things — variables, heap and stack — go into the small
fast memory.

That means a fairly large program can work as long as:

- its file fits in the flash app store (`pico2`: 1 MB, `weact-rp2350`: 12 MB),
- its writable data fits in the 24 KB shared data area,
- its heap and stack fit in the SRAM pool.

This is how large programs already worked before the new code-paging feature.
The instructions stay in flash; only the live data uses fast memory.

## The new code-paging way

The new feature is for code that is copied into fast memory and then loaded
piece by piece.

Think of it like this:

- Fast memory has a **64 KB workbench**.
- The workbench is divided into **16 small boxes**, each holding 4 KB of code.
- The program's code is stored safely in flash as those same 4 KB pieces.
- At the start, the boxes contain only a **stop marker**, not the real code.

When the processor tries to run code from a box that has not been loaded yet:

1. The processor hits the stop marker.
2. The system catches that.
3. It copies the missing 4 KB piece from flash into that box.
4. It jumps back and runs the instruction again.
5. From then on, that piece runs at full speed.

## What happens when the workbench is full

If all the boxes are in use and another piece is needed, the system throws
out a piece that has not been used recently, then loads the new one. If the
program needs the thrown-out piece again later, it is simply copied back
from flash.

So a program can use more code than fits on the workbench at one time. Only
the pieces being used right now need to be in fast memory.

For example, this shell command limits a program to four loaded pieces:

```text
code limit 4
```

Then a multi-piece program loads a few pieces, throws out old ones, and
reloads them as needed. With `code limit 0`, that limit is turned off.

## What stays loaded all the time

Read-only data and similar fixed pages are loaded once and kept permanently.
Also, each 4 KB code piece must contain complete functions: a function must
not start in one piece and continue into another. The special paged programs
are built with that layout.

## Extra safety

Each 4 KB piece has a stored checksum. When a piece is copied from flash,
the checksum is checked. The `flash check` command checks all of them too.
If flash data is damaged, the system notices instead of running bad
instructions.

## How the two processors share it

On the ARM root, the RISC-V guest runs on the other processor. On the RISC-V
root, the ARM guest does the same. When a guest hits an unloaded code piece,
it sends a small request to the main processor. The main processor loads the
piece into the shared workbench, and the guest continues.

## Using it with big code

In one sentence: normal big programs run their instructions directly from
flash and keep only data in fast memory; the new code-paging mode instead
keeps a 64 KB fast-memory workbench, loads 4 KB code pieces from flash when
touched, throws out old pieces when needed, and checks each piece for
corruption.

Currently a paged program's whole code span must fit the 16 boxes (64 KB),
although only a few boxes need to be in fast memory at once. Truly large
programs use the normal flash-running mode, which can use the full app store
(1 MB on `pico2`, 12 MB on `weact-rp2350`). The paged mode is selected per
program with `UNIX_CODE_PAGED`; the fixtures are in
`tests/rp2350-unix-mixt/paged/` and fit in 10 pages each.

## Quick checks

```text
codetest                         # loads one test piece and checks the path
code stats                       # shows how many boxes are free/loaded
code limit 4                     # limit loaded pieces to 4 (evict old ones)
exec paged-main-arm.elf          # run a normal multi-piece test program
wait
flash check                      # verify the stored piece checksums
```

Host checks (no board): `make -C tests/code-vmem test` (164 checks) and
`make -C tests/rp2350-unix-mixt/host test` (42 checks). Board test commands
are in `README.md` §7.5.1 and `BUILD_AND_TEST_COMMANDS.md` §2.1.
