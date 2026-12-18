#!/usr/bin/env python3
"""make-figures.py -- draw the documentation figures as SVG files.

Run by docs/build-pdf.sh before pandoc (or on its own, from any folder).
Writes docs/figures/*.svg: memory maps, the virtual-address bit split, the
SD card layout and the slot layouts are drawn here; the two flow charts
are Graphviz files (*.dot) rendered with `dot -Tsvg`. No Python package is
needed beyond the standard library.
"""
import pathlib
import subprocess

HERE = pathlib.Path(__file__).resolve().parent
FONT = "DejaVu Sans, Helvetica, Arial, sans-serif"
MONO = "DejaVu Sans Mono, Menlo, monospace"

# Colours by kind: fill, stroke, dashed.
KIND = {
    "os":      ("#dbe9f6", "#4a78a8", False),  # the OS (kernel data, stacks, heap)
    "app":     ("#dff0d8", "#4f8a3c", False),  # apps: slots, code, globals
    "vm":      ("#fbe5cc", "#c07a24", False),  # the TLB / VRAM machinery, swap
    "guest":   ("#e8dff5", "#7a5aa8", False),  # Core 1 supervisors, mailbox
    "store":   ("#f6dede", "#a84a4a", False),  # flash store, SD card
    "free":    ("#f4f4f4", "#9a9a9a", True),   # free / unused
    "planned": ("#fff6c8", "#b39400", True),   # planned by the design
}


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


class Svg:
    def __init__(self, w, h):
        self.w, self.h, self.items = w, h, []

    def rect(self, x, y, w, h, kind="os", rx=4, fill=None, stroke=None, dash=None, sw=1.2):
        f, s, d = KIND[kind]
        f, s = fill or f, stroke or s
        d = d if dash is None else dash
        da = ' stroke-dasharray="5 3"' if d else ""
        self.items.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" '
            f'fill="{f}" stroke="{s}" stroke-width="{sw}"{da}/>')

    def text(self, x, y, s, size=12, anchor="middle", weight="normal", fill="#222", mono=False, italic=False):
        fam = MONO if mono else FONT
        st = ' font-style="italic"' if italic else ""
        self.items.append(
            f'<text x="{x:.1f}" y="{y:.1f}" font-family="{fam}" font-size="{size}" '
            f'text-anchor="{anchor}" font-weight="{weight}" fill="{fill}"{st}>{esc(s)}</text>')

    def lines(self, x, y, lst, size=12, anchor="middle", first_bold=True, gap=1.25, fill="#222"):
        """Text lines centred vertically on y."""
        n = len(lst)
        y0 = y - (n - 1) * size * gap / 2 + size * 0.35
        for i, s in enumerate(lst):
            self.text(x, y0 + i * size * gap, s, size, anchor,
                      "bold" if (first_bold and i == 0) else "normal", fill)

    def line(self, x1, y1, x2, y2, stroke="#666", sw=1, dash=False, arrow=False):
        da = ' stroke-dasharray="4 3"' if dash else ""
        ar = ' marker-end="url(#arr)"' if arrow else ""
        self.items.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
                          f'stroke="{stroke}" stroke-width="{sw}"{da}{ar}/>')

    def path(self, d, stroke="#666", sw=1, fill="none", arrow=False, dash=False):
        ar = ' marker-end="url(#arr)"' if arrow else ""
        da = ' stroke-dasharray="4 3"' if dash else ""
        self.items.append(f'<path d="{d}" stroke="{stroke}" stroke-width="{sw}" fill="{fill}"{ar}{da}/>')

    def save(self, name):
        head = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" '
                f'viewBox="0 0 {self.w} {self.h}">\n'
                '<defs><marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" '
                'markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" '
                'fill="#666"/></marker></defs>\n'
                f'<rect width="{self.w}" height="{self.h}" fill="white"/>\n')
        (HERE / f"{name}.svg").write_text(head + "\n".join(self.items) + "\n</svg>\n")


def legend(svg, x, y, kinds):
    names = {"os": "OS", "app": "apps", "vm": "virtual memory / swap", "guest": "Core 1 guests",
             "store": "store", "free": "free", "planned": "planned"}
    for k in kinds:
        svg.rect(x, y - 10, 14, 12, k, rx=2)
        svg.text(x + 19, y, names[k], 11, "start")
        x += 26 + 6.6 * len(names[k])


def column(svg, x, y, w, title, regions, end_addr, addr_w=88):
    """A memory map column: regions = [(addr, height, kind, [lines])], top to bottom."""
    svg.text(x + w / 2, y - 12, title, 13, weight="bold")
    yy = y
    for addr, h, kind, lst in regions:
        svg.rect(x, yy, w, h, kind, rx=0)
        if addr:
            svg.text(x - 6, yy + 4, addr, 10.5, "end", mono=True, fill="#444")
            svg.line(x - 4, yy, x, yy, "#888")
        size = 11.5 if h >= 34 else 10.5
        if h < 22 and len(lst) > 1:
            lst = [lst[0] + "  " + "  ".join(lst[1:])]
        svg.lines(x + w / 2, yy + h / 2, lst, size)
        yy += h
    svg.text(x - 6, yy + 4, end_addr, 10.5, "end", mono=True, fill="#444")
    svg.line(x - 4, yy, x, yy, "#888")
    return yy


# ---------------------------------------------------------------- memory maps
def mem_sram():
    s = Svg(820, 760)
    s.text(410, 24, "SRAM (520 KB at 0x20000000): Pico 2 no-PSRAM build (default 50-file seeds)", 14, weight="bold")
    arm = [
        ("0x20000000", 40, "os", [".data / .bss start", ".data 0x5DF0; .bss at 0x20006000"]),
        ("0x20006000", 60, "vm", ["TLB frames s_frames 64 KB", "16 x 4 KB"]),
        ("0x20016000", 120, "app", ["SRAM process pool s_pool 160 KB", "one block per process:", "code + libraries + globals + heap + stack", "2nd-thread stacks, rx / tx"]),
        ("0x2003E000", 80, "os", ["rest of .bss: process table,", "swap bitmap 32 KB, SRAM L2 pool 64 KB,", "kernel data"]),
        ("0x200608E8", 50, "os", ["µOS++ heap 32 KB", "(.heap in unix.ld)"]),
        ("0x200688E8", 30, "os", ["boot stack 8 KB", "(.stack in unix.ld)"]),
        ("0x2006A8E8", 50, "free", ["free 71,448 B", "to 0x2007C000"]),
        ("0x2007C000", 40, "guest", ["rv_sup.bin 8 KB slot", "0x2007C000-0x2007E000"]),
        ("0x2007F000", 30, "guest", ["mailbox 1 KB + rv_sup stack 3 KB", "top 0x20080000"]),
        ("0x20080000", 20, "free", ["last 8 KB of 520 KB unused"]),
    ]
    rv = [
        ("0x20000000", 40, "os", [".data / .bss start", ".data 0x5E88; .bss at 0x20006000"]),
        ("0x200073C0", 120, "app", ["SRAM process pool s_pool 128 KB", "one block per process:", "code + libraries + globals + heap + stack", "2nd-thread stacks, rx / tx"]),
        ("0x2002C000", 60, "vm", ["TLB frames s_frames 64 KB", "16 x 4 KB"]),
        ("0x2003EB40", 80, "os", ["SRAM L2 pool 64 KB,", "swap bitmap 32 KB, process table"]),
        ("0x2005B050", 30, "os", ["irq stack 8 KB"]),
        ("0x2005D050", 30, "os", ["boot stack 8 KB"]),
        ("0x2005F050", 70, "os", ["µOS++ heap 110,512 B (~108 KB)", "to 0x2007A000"]),
        ("0x2007A000", 60, "guest", ["arm_sup.bin 20 KB slot"]),
        ("0x2007F000", 30, "guest", ["mailbox 1 KB + arm_sup stack 3 KB", "top 0x20080000"]),
        ("0x20080000", 20, "free", ["last 8 KB of 520 KB unused"]),
    ]
    column(s, 120, 70, 270, "ARM root", arm, "0x20082000")
    column(s, 530, 70, 270, "RISC-V root", rv, "0x20082000")
    s.text(410, 690, "Kernel code runs from flash (only libtlb_smmu hot code is in SRAM). "
           "Up to 3 processes share the pool; guest supervisors/mailbox are outside the kernel RAM region.",
           11, fill="#555")
    legend(s, 170, 728, ["os", "app", "vm", "guest", "free"])
    s.save("mem-sram")


def mem_psram():
    s = Svg(820, 580)
    s.text(410, 24, "Upstream RP2350B PSRAM (8 MB; NOT present on standard Pico 2) — reference only", 13, weight="bold")
    arm = [
        ("0 KB", 50, "vm", ["L2 page tables 512 KB", "256 x 2 KB: the 256 MB window"]),
        ("512 KB", 50, "app", ["app area 512 KB (cached): 256 KB", "loaded code, 256 KB cached apps' globals"]),
        ("1 MB", 50, "app", ["library data windows (cached)", "64 KB x max_procs, 512 KB"]),
        ("1.5 MB", 60, "app", ["apps' heap area 1 MB (cached)", "heaps grow here when the", "SRAM pool is full"]),
        ("2.5 MB", 200, "vm", ["swap tier 5.5 MB (uncached, DMA)", "1,408 slots: 4 KB VRAM pages",
                               "evicted from the SRAM frames,", "before the SD card"]),
    ]
    rv = [
        ("0 KB", 50, "vm", ["L2 page tables 512 KB"]),
        ("512 KB", 50, "app", ["app area 512 KB (cached)", "the same split"]),
        ("1 MB", 50, "app", ["library data windows (cached)", "64 KB x max_procs, 512 KB"]),
        ("1.5 MB", 260, "vm", ["swap tier 6.5 MB (uncached, DMA)", "1,664 slots",
                               "(no heap area: native RISC-V", "apps have no heap)"]),
    ]
    column(s, 110, 70, 270, "ARM root", arm, "8 MB")
    column(s, 520, 70, 270, "RISC-V root", rv, "8 MB")
    s.text(410, 530, "On PICO2_NO_PSRAM=1 this entire map is compiled out; L2 tables move to 64 KB SRAM "
           "and apps/libraries live in the SRAM pool.", 11, fill="#555")
    legend(s, 250, 562, ["app", "vm"])
    s.save("mem-psram")


def mem_flash():
    s = Svg(820, 560)
    s.text(410, 24, "Flash (4 MB at 0x10000000): Pico 2 profile (default 50-file seed set)", 14, weight="bold")
    flash = [
        ("0x10000000", 70, "os", ["kernel image (XIP): OS, export table,", "seed arrays — ends 0x100BC684 ARM", "/ 0x100CDD68 RISC-V"]),
        ("0x100BC684", 45, "free", ["free gap (~2.2 MB)", "below 0x102F0000"]),
        ("0x102F0000", 55, "app", ["rv_sup_xip 64 KB slot (ARM root)", "33,864 B C++ runtime; unused on RV root"]),
        ("0x10300000", 170, "store", ["1 MB app store: FK_LIBFILE .lib cache", "directory copies + extents", "app code cache and data-file path", "disabled on Pico 2"]),
    ]
    column(s, 120, 70, 250, "flash", flash, "0x10400000")
    zx, zy, zw = 560, 130, 230
    store = [
        ("0x10300000", 34, "store", ["directory copy 0 (16 KB)"]),
        ("0x10304000", 34, "store", ["directory copy 1 (16 KB)"]),
        ("0x10308000", 70, "store", ["extents: FK_LIBFILE .lib cache", "(app code cache / flash-put", "data files disabled on Pico 2)"]),
        ("0x103FF000", 42, "free", ["last 4 KB: flash writer", "scratch/test sector"]),
    ]
    column(s, zx, zy, zw, "the reserved app store, in detail", store, "0x10400000")
    s.path(f"M370,220 L{zx},{zy}", dash=True)
    s.text(675, 450, "Library files (.lib) are cached here as FK_LIBFILE;", 10.5, fill="#555")
    s.text(675, 465, "app code cache and data-file path are off.", 10.5, fill="#555")
    s.text(675, 485, "WeAct profile: 16 MB flash, 12 MB app store", 10.5, fill="#555")
    s.text(675, 500, "at 0x10400000-0x10FFFFFF (kernel image < 0x10100000).", 10.5, fill="#555")
    s.text(675, 520, "Link asserts the kernel image stays below the store.", 10.5, fill="#555")
    legend(s, 180, 540, ["os", "app", "store", "free"])
    s.save("mem-flash")


def mem_vram():
    s = Svg(820, 420)
    s.text(410, 24, "VRAM (32 MB window at 0x60000000: trapped, per ASID)", 14, weight="bold")
    vram = [
        ("0x60000000", 230, "vm", ["private to each process (its ASID)", "31 MB: 0x60000000-0x61EFFFFF",
                                   "mmap, sys_vmalloc, .vram_bss", "1 MB .vram_bss in this lean build",
                                   "(upstream: flash data files mapped)"]),
        ("0x61F00000", 50, "vm", ["shared memory 1 MB (shm_open)", "0x61F00000-0x61FFFFFF, ASID 0"]),
    ]
    column(s, 130, 70, 290, "virtual addresses", vram, "0x62000000")
    bx = 540
    s.text(bx + 110, 82, "where a page lives", 13, weight="bold")
    boxes = [("vm", ["SRAM frames", "16 x 4 KB = 64 KB, resident"]),
             ("store", ["SD card partition 2", "1 GB raw swap, ~1-2 ms a page"])]
    y = 100
    for i, (k, l) in enumerate(boxes):
        s.rect(bx, y, 220, 50, k)
        s.lines(bx + 110, y + 25, l, 11.5)
        if i < 1:
            s.line(bx + 110, y + 50, bx + 110, y + 78, arrow=True)
            s.text(bx + 118, y + 68, "evict", 10.5, "start", fill="#555")
        y += 80
    s.path(f"M420,190 C470,190 490,125 {bx},125", arrow=True)
    s.text(410, 382, "Each access to a VRAM address traps (~2 us on a TLB hit). "
           "No PSRAM fast tier on Pico 2; code never runs from VRAM.", 11, fill="#555")
    legend(s, 300, 405, ["vm", "store"])
    s.save("mem-vram")


def va_bits():
    s = Svg(820, 300)
    s.text(410, 24, "32-bit virtual address: example va = 0x60205028 (32 MB Pico 2 window)", 14, weight="bold")
    x0, y0, total = 60, 50, 700
    fields = [("[31:28]", 4, "0x6", "window", "32 MB", "free"),
              ("[27:25]", 3, "0x0", "reserved", "0 in 32 MB window", "free"),
              ("[24:20]", 5, "0x02", "L1 index", "0..31 used (of 256)", "os"),
              ("[19:12]", 8, "0x05", "L2 index", "0..255, 4 KB each", "app"),
              ("[11:0]", 12, "0x028", "page offset", "0..4095 bytes", "vm")]
    x = x0
    for bits, n, val, name, rng, kind in fields:
        w = total * n / 32
        s.text(x + w / 2, y0 + 10, bits, 11, mono=True, fill="#444")
        s.rect(x, y0 + 18, w, 56, kind, rx=0)
        s.text(x + w / 2, y0 + 42, val, 15, weight="bold", mono=True)
        s.text(x + w / 2, y0 + 62, name, 11.5)
        s.text(x + w / 2, y0 + 92, rng, 10.2, fill="#555")
        x += w
    # VPN brace under L1 + L2 (bits 24..12)
    a = x0 + total * 7 / 32
    b = x0 + total * 20 / 32
    yb = y0 + 104
    s.path(f"M{a},{yb} Q{a},{yb + 10} {a + 10},{yb + 10} L{(a + b) / 2 - 10},{yb + 10} "
           f"Q{(a + b) / 2},{yb + 10} {(a + b) / 2},{yb + 20} Q{(a + b) / 2},{yb + 10} "
           f"{(a + b) / 2 + 10},{yb + 10} L{b - 10},{yb + 10} Q{b},{yb + 10} {b},{yb}", stroke="#444")
    s.text(410, yb + 38, "VPN = (va - 0x60000000) >> 12   (13 bits: 0..8191)   example: 0x0205 (page 517)",
           11.5, mono=True)
    s.rect(100, yb + 56, 620, 50, "free", rx=4, dash=False)
    s.text(410, yb + 76, "0x60000000 - 0x61EFFFFF: private to the process (31 MB, ASIDs 1..65535)", 11.5, mono=True)
    s.text(410, yb + 95, "0x61F00000 - 0x61FFFFFF: global shared memory (1 MB, ASID 0)", 11.5, mono=True)
    s.save("va-bits")


def sd_layout():
    s = Svg(820, 330)
    s.text(410, 24, "microSD card: 2-partition MBR, aligned to 4 MiB (standard Pico 2)", 14, weight="bold")
    y = 50
    parts = [(60, 80, "store", ["MBR", "LBA 0, 512 B"]),
             (140, 330, "app", ["partition 1: FAT32 (type 0x0C)", "from LBA 8192 (4 MiB)",
                                "seeded .ELF apps, user files"]),
             (470, 290, "vm", ["partition 2: raw swap (type 0x82)", "1,024 MiB", "found at boot"])]
    for x, w, k, l in parts:
        s.rect(x, y, w, 70, k, rx=0)
        s.lines(x + w / 2, y + 35, l, 11.5)
    s.text(410, 160, "One 32 KB swap bitmap: room for 262,144 slots of 4 KB = 1,024 MiB", 12.5, weight="bold")
    y2 = 180
    s.rect(60, y2, 310, 56, "vm")
    s.lines(215, y2 + 28, ["SRAM frames: 16 x 4 KB = 64 KB", "the only resident tier on Pico 2"], 11)
    s.rect(390, y2, 370, 56, "store")
    s.lines(575, y2 + 28, ["SD swap slots 0 .. 262,079", "1,024 MiB partition minus 256 KB reserved"], 11)
    s.line(740, 120, 740, 178, arrow=True, dash=True)
    s.text(410, 268, "SD slot: offset = slot * 4096;   LBA = part2_lba + (offset >> 9)   (8 sectors a page)",
           11.5, mono=True)
    s.text(410, 292, "SPI0 at 12 MHz (GPIO16 MISO, GPIO17 CS, GPIO18 SCK, GPIO19 MOSI); no PSRAM fast tier on Pico 2.",
           10, fill="#555")
    legend(s, 250, 318, ["app", "vm", "store"])
    s.save("sd-layout")


def slot_layout():
    s = Svg(820, 330)
    s.text(410, 24, "Where an app lives on Pico 2 (one process, no PSRAM)", 14, weight="bold")
    s.text(40, 55, "One block of the SRAM pool per process (160 KB ARM / 128 KB RISC-V)", 12.5, "start", "bold")
    y = 70
    s.rect(40, y, 290, 64, "app")
    s.lines(185, y + 32, ["linked code:", "app + shared libraries"], 10.5)
    s.rect(330, y, 160, 64, "app", fill="#cfe6c4")
    s.lines(410, y + 32, ["lib_hdr_t +", "library and app globals"], 10.5)
    s.rect(490, y, 110, 64, "app", fill="#eef7ea")
    s.lines(545, y + 32, ["heap 4 KB", "(grows)"], 10.5)
    s.rect(600, y, 130, 64, "os")
    s.lines(665, y + 32, ["main stack", "8 KB"], 10.5)
    s.rect(730, y, 70, 64, "os")
    s.lines(765, y + 32, ["2nd", "stack", "2 KB"], 9.5)
    s.path(f"M40,{y + 74} L730,{y + 74}", stroke="#888")
    s.text(385, y + 90, "one block: code + libraries + globals + heap + main stack (sizes: UNIX_APP_NEEDS or defaults)",
           10.5, fill="#555")
    s.text(765, y + 90, "own block", 10, fill="#555")
    s.text(410, 200, "At exec the file and needed library files sit above this data in the same block; "
           "the block then shrinks to the kept bytes.", 10.5, fill="#555", italic=True)
    s.path(f"M40,215 L800,215", stroke="#a84a4a", dash=True)
    s.text(410, 240, "Upstream PSRAM build (reference): code in Flash cache or PSRAM app area; "
           "globals/heap/stack in SRAM pool; shared-library globals in PSRAM windows.", 10.5, fill="#555", italic=True)
    s.text(410, 290, "A guest app (Core 1) uses the same block layout through lib_hdr_t; "
           "its supervisor serves syscalls/RPC via Core 0.", 10.5, fill="#555")
    s.text(410, 320, "Defaults shown are the Pico 2 profile; weact-rp2350 uses 12 KB stack, "
           "6 KB heap, 3 KB thread stack, 160/120 KB pools and flash cache.", 10.5, fill="#555", italic=True)
    s.save("slot-layout")


def pool_block():
    s = Svg(820, 140)
    s.text(410, 22, "Step 2: one contiguous block of the SRAM pool per process, sized from its needs", 13, weight="bold")
    y = 40
    s.rect(40, y, 330, 50, "app", fill="#cfe6c4")
    s.lines(205, y + 25, ["code + libraries + .data/.bss", "(all inside the block on Pico 2)"], 10.5)
    s.rect(370, y, 230, 50, "app", fill="#eef7ea")
    s.lines(485, y + 25, ["heap: 4 KB default", "(UNIX_APP_NEEDS .heap)"], 11)
    s.rect(600, y, 180, 50, "os")
    s.lines(690, y + 25, ["main stack: 8 KB default", "(UNIX_APP_NEEDS .stack)"], 10.5)
    s.text(410, 116, "The second thread's stack (2 KB default) is taken from the pool when "
           "the app creates it; mat apps declare a 16 KB main stack.", 10.5, fill="#555")
    s.save("pool-block")


def dot_figures():
    for f in sorted(HERE.glob("*.dot")):
        subprocess.run(["dot", "-Tsvg", str(f), "-o", str(f.with_suffix(".svg"))], check=True)


if __name__ == "__main__":
    mem_sram()
    mem_psram()
    mem_flash()
    mem_vram()
    va_bits()
    sd_layout()
    slot_layout()
    pool_block()
    dot_figures()
    print("figures:", " ".join(sorted(p.name for p in HERE.glob("*.svg"))))
