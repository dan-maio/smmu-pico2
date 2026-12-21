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
    s = Svg(940, 860)
    s.text(470, 24, "SRAM (520 KB at 0x20000000): Pico 2 no-PSRAM build (default 58-file seeds)", 14, weight="bold")
    arm = [
        ("0x20000000", 34, "os", [".data + hot tlb_smmu 25,528 B", "0x20000000-0x200063B8; pad to 0x20007000"]),
        ("0x20007000", 88, "vm", ["s_sram storage 224 KB: 160 KB usable TLB/pool", "arena (40 x 4 KB) + 64 KB SRAM code arena"]),
        ("0x2003F000", 38, "app", ["SRAM cache globals 24 KB", "cached app/library globals + lib_hdr_t"]),
        ("0x20045000", 82, "os", ["other .bss + s_procs 169,348 B:", "48 x 2 KB page tables (96 KB), code stage,", "32 KB bitmap, stacks, cache state"]),
        ("0x2006E680", 30, "os", ["µOS++ heap 32 KB", "(.heap in unix.ld)"]),
        ("0x20076680", 22, "os", ["boot stack 8 KB"]),
        ("0x20078680", 30, "free", ["free 14,720 B", "to 0x2007C000"]),
        ("0x2007C000", 29, "guest", ["rv_sup.bin 8 KB slot", "uses 5,788 B; 4 KB gap"]),
        ("0x2007F000", 27, "guest", ["mailbox 1 KB + rv_sup stack 3 KB", "top 0x20080000"]),
        ("0x20080000", 18, "free", ["last 8 KB unused"]),
    ]
    rv = [
        ("0x20000000", 30, "os", [".data 25,416 B", "0x20000000-0x20006348; .bss 0x20007000"]),
        ("0x20007000", 34, "os", ["early .bss + cache 24 KB at", "0x200089C0-0x2000E9C0; code stage"]),
        ("0x20013000", 74, "vm", ["s_sram storage 192 KB: 128 KB usable", "(32 x 4 KB) + 64 KB SRAM code arena"]),
        ("0x20043000", 82, "os", ["bss: 48 x 2 KB page tables (96 KB),", "32 KB swap bitmap, Core1/guest stacks,", "cache/loader/store state to 0x200697C0"]),
        ("0x200697C0", 22, "os", ["irq stack 8 KB"]),
        ("0x2006B7C0", 22, "os", ["boot stack 8 KB"]),
        ("0x2006D7C0", 42, "os", ["µOS++ heap 51,264 B (~50 KB)", "to 0x2007A000"]),
        ("0x2007A000", 38, "guest", ["arm_sup.bin 20 KB slot", "uses 19,140 B"]),
        ("0x2007F000", 27, "guest", ["mailbox 1 KB + arm_sup stack 3 KB", "top 0x20080000"]),
        ("0x20080000", 18, "free", ["last 8 KB unused"]),
    ]
    column(s, 140, 70, 300, "ARM root (pico2)", arm, "0x20082000")
    column(s, 640, 70, 240, "RISC-V root (pico2)", rv, "0x20082000")
    s.text(470, 790, "Kernel code runs from flash (only libtlb_smmu hot code and .data are in SRAM). "
           "Up to 3 processes share the effective 96/64 KB pools; 64 KB of s_sram is the code arena (WeAct: 96/56 KB; 184 KB RV storage).",
           11, fill="#555")
    legend(s, 170, 828, ["os", "app", "vm", "guest", "free"])
    s.save("mem-sram")


def mem_psram():
    s = Svg(820, 580)
    s.text(410, 24, "Upstream RP2350B PSRAM (8 MB; NOT present on standard Pico 2) — reference only", 13, weight="bold")
    arm = [
        ("0 KB", 50, "vm", ["L2 page tables 512 KB", "256 x 2 KB: the 256 MB window"]),
        ("512 KB", 50, "app", ["app area 512 KB (cached): 256 KB", "fallback/temp code, 256 KB Cache Data"]),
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
                               "(no PSRAM heap area: RISC-V", "heaps stay in the SRAM pool)"]),
    ]
    column(s, 110, 70, 270, "ARM root", arm, "8 MB")
    column(s, 520, 70, 270, "RISC-V root", rv, "8 MB")
    s.text(410, 530, "On PICO2_NO_PSRAM=1 this entire map is compiled out; the 48 table slots (96 KB) live in SRAM "
           "and cache/fallback data lives in SRAM/VRAM.", 11, fill="#555")
    legend(s, 250, 562, ["app", "vm"])
    s.save("mem-psram")


def mem_flash():
    s = Svg(820, 560)
    s.text(410, 24, "Flash (4 MB at 0x10000000): Pico 2 profile (default 58-file seed set)", 14, weight="bold")
    flash = [
        ("0x10000000", 70, "os", ["kernel image (XIP): OS, export table,", "seed arrays — ends 0x100f17a8 ARM", "/ 0x10103f18 RISC-V"]),
        ("0x100f17a8", 45, "free", ["free gap (~2.0 MB)", "below 0x102F0000"]),
        ("0x102F0000", 55, "app", ["rv_sup_xip 64 KB slot (ARM root)", "33,864 B C++ runtime; app store at 0x10300000"]),
        ("0x10300000", 170, "store", ["1 MB app store: streamed app cache", "(FK_APP/FK_LIBSHARE), FK_LIBFILE .lib", "cache, directory copies + extents", "flash data files disabled on Pico 2"]),
    ]
    column(s, 120, 70, 250, "flash", flash, "0x10400000")
    zx, zy, zw = 560, 130, 230
    store = [
        ("0x10300000", 34, "store", ["directory copy 0 (16 KB)"]),
        ("0x10304000", 34, "store", ["directory copy 1 (16 KB)"]),
        ("0x10308000", 70, "store", ["FK_APP/FK_LIBSHARE code extents,", "FK_LIBFILE .lib cache (flash data", "files disabled on Pico 2)"]),
        ("0x103FF000", 42, "free", ["last 4 KB: flash writer", "scratch/test sector"]),
    ]
    column(s, zx, zy, zw, "the 1 MB app store, in detail", store, "0x10400000")
    s.path(f"M370,220 L{zx},{zy}", dash=True)
    s.text(675, 450, "Streamed app code/exports and library files are", 10.5, fill="#555")
    s.text(675, 465, "cached here; flash data files are disabled.", 10.5, fill="#555")
    s.text(675, 485, "WeAct profile: 16 MB flash, 12 MB app store", 10.5, fill="#555")
    s.text(675, 500, "at 0x10400000-0x10FFFFFF (kernel image 0x100ece20/0x100fea08).", 10.5, fill="#555")
    s.text(675, 520, "Link asserts the kernel image stays below the store.", 10.5, fill="#555")
    legend(s, 180, 540, ["os", "app", "store", "free"])
    s.save("mem-flash")


def mem_vram():
    s = Svg(820, 420)
    s.text(410, 24, "VRAM (32 MB window at 0x60000000: trapped, per ASID)", 14, weight="bold")
    vram = [
        ("0x60000000", 200, "vm", ["private to each process (its ASID)", "27 MB: 0x60000000-0x61AFFFFF",
                                   "mmap, sys_vmalloc, .vram_bss", "1 MB .vram_bss in this lean build"]),
        ("0x61B00000", 40, "store", ["fixed shared-VA library data window", "4 MB: 0x61B00000-0x61EFFFFF"]),
        ("0x61F00000", 50, "vm", ["shared memory 1 MB (shm_open)", "0x61F00000-0x61FFFFFF, ASID 0"]),
    ]
    column(s, 130, 70, 290, "virtual addresses", vram, "0x62000000")
    bx = 540
    s.text(bx + 110, 82, "where a page lives", 13, weight="bold")
    boxes = [("vm", ["SRAM arena frames", "30-40 x 4 KB, resident"]),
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
           "No PSRAM fast tier on Pico 2/WeAct; code never runs from VRAM.", 11, fill="#555")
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
    s.text(410, yb + 76, "0x60000000 - 0x61AFFFFF: private to the process (27 MB, ASIDs 1..65535)", 11.5, mono=True)
    s.text(410, yb + 95, "0x61B00000 - 0x61EFFFFF: fixed shared-library data (4 MB); 0x61F00000: SHM (1 MB)", 10.5, mono=True)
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
    s.lines(215, y2 + 28, ["SRAM arena frames: 30-40 x 4 KB", "shared with the process pool + code arena"], 11)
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
    s = Svg(820, 390)
    s.text(410, 24, "Where an app lives on Pico 2 (streamed-cache path, one process, no PSRAM)", 14, weight="bold")
    y = 58
    s.text(40, y - 8, "Flash app store (XIP):", 11.5, "start", "bold")
    s.rect(40, y, 260, 56, "store")
    s.lines(170, y + 28, ["FK_APP extent", "linked code + constants + exports"], 10.5)
    s.rect(320, y, 270, 56, "app", fill="#cfe6c4")
    s.lines(455, y + 28, ["24 KB SRAM cache globals", "lib_hdr_t + app/library .data/.bss", "(fresh copy per exec)"], 10)
    s.rect(610, y, 170, 56, "app", fill="#eef7ea")
    s.lines(695, y + 28, ["raw .lib files", "FK_LIBFILE / FK_LIBSHARE", "(shared code)"], 9.8, gap=1.15)
    s.text(410, y + 80, "SRAM process pool (effective 96 KB ARM / 64 KB RISC-V on pico2 after 64 KB code arena):", 11.5, "start", "bold")
    y2 = y + 92
    s.rect(40, y2, 190, 58, "app", fill="#eef7ea")
    s.lines(135, y2 + 29, ["heap 4 KB block", "(grows by regions)"], 10.5)
    s.rect(240, y2, 190, 58, "os")
    s.lines(335, y2 + 29, ["main stack 8 KB", "own block"], 10.5)
    s.rect(440, y2, 150, 58, "os")
    s.lines(515, y2 + 29, ["2nd thread", "stack 2 KB"], 10)
    s.rect(600, y2, 180, 58, "free", dash=True)
    s.lines(690, y2 + 29, ["remaining pool", "blocks"], 10.5)
    s.text(410, 265, "Cached path: code XIP in flash; globals in the 24 KB SRAM cache; heap + main stack as separate pool blocks.",
           10.5, fill="#555", italic=True)
    s.path(f"M40,282 L800,282", stroke="#a84a4a", dash=True)
    s.text(410, 307, "Fallback / UNIX_CODE_IN_SRAM: linked code + libraries + globals + first heap share one SRAM pool block; "
           "main stack stays a separate pool block.", 10.2, fill="#555")
    s.text(410, 340, "Upstream PSRAM reference: code in flash cache or PSRAM app area; globals/heap/stack in SRAM pool; "
           "shared-library globals in PSRAM windows.", 10, fill="#555", italic=True)
    s.text(410, 372, "Defaults shown are pico2; WeAct: 12 KB stack, 6 KB heap, 3 KB thread stack, effective pools 96/56 KB, 12 MB app store.",
           10, fill="#555", italic=True)
    s.save("slot-layout")


def pool_block():
    s = Svg(820, 200)
    s.text(410, 22, "SRAM pool blocks: cached apps take heap + main stack; fallback also links code/globals into one block", 12.5, weight="bold")
    y = 44
    s.rect(40, y, 230, 50, "app", fill="#cfe6c4")
    s.lines(155, y + 25, ["fallback block: code + libraries", "+ globals + first heap"], 10.2)
    s.rect(290, y, 210, 50, "app", fill="#eef7ea")
    s.lines(395, y + 25, ["cached path heap block", "4 KB default (grows)"], 10.5)
    s.rect(520, y, 250, 50, "os")
    s.lines(645, y + 25, ["main stack: 8 KB default", "own block (UNIX_APP_NEEDS .stack)"], 10.2)
    s.text(410, 130, "On the cached path the app's globals and lib_hdr_t are in the 24 KB SRAM cache region and code is XIP from the",
           10.5, fill="#555")
    s.text(410, 150, "flash app store. The second thread's stack (2 KB default) is taken as its own pool block when created; "
           "mat apps declare a 16 KB main stack.", 10.5, fill="#555")
    s.text(410, 180, "WeAct defaults: 12 KB main stack / 6 KB heap / 3 KB thread stack; effective pools 96/56 KB (64 KB code arena).",
           10, fill="#555", italic=True)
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
