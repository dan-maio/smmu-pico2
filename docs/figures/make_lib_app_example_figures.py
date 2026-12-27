#!/usr/bin/env python3
"""Generate the SVG diagrams for docs/lib-app-example.md.

The example is the tiny shared-library chain built from

    tests/rp2350-unix-mixt/libs/libprov/libprov.c   -> prov-arm.lib / prov-riscv.lib
    tests/rp2350-unix-mixt/libs/libcons/libcons.c   -> cons-arm.lib / cons-riscv.lib
    tests/rp2350-unix-mixt/libs/pc.c                -> pc-prov-cons-arm.elf / -riscv.elf

Five figures:
  01_overview.svg      source -> build -> seed -> SD card -> exec -> run
  02_load_pipeline.svg symbol scan, classification, scl::reloc streaming, launch
  03_memory_map.svg    Pico 2 flash and SRAM map + extent/globals block schemas
  04_runtime_call.svg  relocations and the runtime call/API path
  05_stores_caches.svg app/lib/data store entries, caches, eviction and commands
"""
import pathlib

OUT = pathlib.Path(__file__).resolve().parent / "lib_app_example"
OUT.mkdir(parents=True, exist_ok=True)

FONT = "Noto Sans, DejaVu Sans, Helvetica, Arial, sans-serif"
MONO = "Noto Sans Mono, DejaVu Sans Mono, Menlo, monospace"

PAL = {
    "ink": "#12263A",
    "muted": "#5A6B7B",
    "border": "#CBD6E2",
    "wash": "#F6F9FB",
    "teal_f": "#E4F4F5",
    "teal_s": "#0E7C86",
    "blue_f": "#E8F1FA",
    "blue_s": "#2F6690",
    "amber_f": "#FDF3E3",
    "amber_s": "#B45309",
    "green_f": "#E6F4E6",
    "green_s": "#2E7D32",
    "purple_f": "#EFE9F9",
    "purple_s": "#6A4C93",
    "red_f": "#FCEAEA",
    "red_s": "#B03A3A",
    "gray_f": "#F2F4F7",
    "gray_s": "#7B8A99",
}


def esc(s: str) -> str:
    return (
        s.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


class Svg:
    def __init__(self, w: int, h: int):
        self.w, self.h, self.items = w, h, []

    def add(self, raw: str):
        self.items.append(raw)

    def box(self, x, y, w, h, fill="#FFFFFF", stroke=PAL["border"], rx=6, sw=1.3, dash=""):
        da = f' stroke-dasharray="{dash}"' if dash else ""
        self.add(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" '
            f'rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{da}/>'
        )

    def header_box(self, x, y, w, h, hdr_h, title, fill, stroke, title_size=10.5):
        self.box(x, y, w, h, fill=fill, stroke=stroke, rx=6, sw=1.5)
        r = 6
        d = (
            f"M {x+r:.1f},{y:.1f} H {x+w-r:.1f} Q {x+w:.1f},{y:.1f} {x+w:.1f},{y+r:.1f} "
            f"V {y+hdr_h:.1f} H {x:.1f} V {y+r:.1f} Q {x:.1f},{y:.1f} {x+r:.1f},{y:.1f} Z"
        )
        self.add(f'<path d="{d}" fill="{stroke}"/>')
        self.text(x + w / 2, y + hdr_h / 2 + 3.8, title, size=title_size, weight="bold", fill="#FFFFFF")

    def text(self, x, y, s, size=10, anchor="middle", weight="normal", fill=None, mono=False, italic=False):
        fam = MONO if mono else FONT
        fill = fill or PAL["ink"]
        st = ' font-style="italic"' if italic else ""
        self.add(
            f'<text x="{x:.1f}" y="{y:.1f}" font-family="{fam}" font-size="{size}" '
            f'text-anchor="{anchor}" font-weight="{weight}" fill="{fill}"{st}>{esc(s)}</text>'
        )

    def lines(self, x, y, lst, size=9.2, anchor="middle", gap=1.32, fill=None, mono=False, bold_first=False):
        n = len(lst)
        y0 = y - (n - 1) * size * gap / 2 + size * 0.35
        for i, s in enumerate(lst):
            self.text(x, y0 + i * size * gap, s, size=size, anchor=anchor, mono=mono,
                      weight="bold" if (bold_first and i == 0) else "normal", fill=fill)

    def arrow(self, x1, y1, x2, y2, stroke="#3B556E", sw=1.6, dash="", marker="arr"):
        da = f' stroke-dasharray="{dash}"' if dash else ""
        self.add(
            f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
            f'stroke="{stroke}" stroke-width="{sw}"{da} marker-end="url(#{marker})"/>'
        )

    def path(self, d, stroke="#3B556E", sw=1.6, dash="", marker="arr", fill="none"):
        da = f' stroke-dasharray="{dash}"' if dash else ""
        mk = f' marker-end="url(#{marker})"' if marker else ""
        self.add(f'<path d="{d}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{da}{mk}/>')

    def save(self, name: str):
        defs = """<defs>
  <marker id="arr" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse"><path d="M0,1 L9,5 L0,9 z" fill="#3B556E"/></marker>
  <marker id="arr-teal" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse"><path d="M0,1 L9,5 L0,9 z" fill="#0E7C86"/></marker>
  <marker id="arr-amber" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse"><path d="M0,1 L9,5 L0,9 z" fill="#B45309"/></marker>
  <marker id="arr-green" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse"><path d="M0,1 L9,5 L0,9 z" fill="#2E7D32"/></marker>
</defs>"""
        head = (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" '
            f'viewBox="0 0 {self.w} {self.h}">\n{defs}\n'
            f'<rect width="{self.w}" height="{self.h}" fill="#FFFFFF"/>\n'
        )
        (OUT / name).write_text(head + "\n".join(self.items) + "\n</svg>\n")


def title(s, t, sub):
    s.text(s.w / 2, 26, t, size=14, weight="bold")
    s.text(s.w / 2, 44, sub, size=9.8, fill=PAL["muted"])


# ---------------------------------------------------------------------------
# Figure 1: overview
# ---------------------------------------------------------------------------
def fig_01():
    s = Svg(960, 480)
    title(s, "lib-app-example: two tiny libraries + one test app on a Pico 2",
          "prov (libprov.c) <- cons (libcons.c) <- pc.c : source, build, seed, SD card, exec and run")

    cards = [
        ("Library prov (libprov.c)", PAL["amber_f"], PAL["amber_s"], [
            "unsigned prov_value(unsigned x)",
            "{ return x + 100; }",
        ], [
            "prov-arm.lib   444 B",
            "prov-riscv.lib 484 B",
            "EXPORT: prov_value",
            "IMPORT: none",
        ]),
        ("Library cons (libcons.c)", PAL["teal_f"], PAL["teal_s"], [
            "extern unsigned prov_value(unsigned x);",
            "unsigned cons_call(unsigned x)",
            "{ return prov_value(x) + 1; }",
        ], [
            "cons-arm.lib   552 B",
            "cons-riscv.lib 584 B",
            "EXPORT: cons_call",
            "IMPORT: prov_value (found later)",
        ]),
        ("Test app pc (pc.c)", PAL["green_f"], PAL["green_s"], [
            "printf(...); check(..., cons_call(5), 106);",
            "return check_end(argv[0]);",
        ], [
            "pc-prov-cons-arm.elf   3,428 B",
            "pc-prov-cons-riscv.elf 19,980 B",
            "IMPORTS: cons_call (+ libunix / OS)",
            "main() in crt0 / libunix ABI",
        ]),
    ]

    x0, cw, gap = 26, 289, 21
    for i, (head, fill, stroke, code, facts) in enumerate(cards):
        x = x0 + i * (cw + gap)
        s.header_box(x, 62, cw, 196, 28, head, fill, stroke)
        s.box(x + 12, 100, cw - 24, 54, fill="#FFFFFF", stroke=PAL["border"], rx=4, sw=1.0)
        s.lines(x + cw / 2, 127, code, size=8.4, gap=1.45, mono=True)
        s.arrow(x + cw / 2, 160, x + cw / 2, 178, stroke=stroke, marker="arr")
        s.text(x + cw / 2, 193, "partially linked relocatable ELF (-r, ET_REL)", size=8.0,
               italic=True, fill=PAL["muted"])
        s.lines(x + cw / 2, 222, facts, size=8.6, gap=1.32)

    # Build -> seed -> flash -> SD -> exec -> run
    steps = [
        ("1. Build", ["CMake preset arm/riscv", "or libs/Makefile", "xPack GCC, both ISAs"]),
        ("2. Seed", ["seed-apps.py ->", "gen/seed_apps.h", "byte arrays in kernel"]),
        ("3. Flash image", ["rp2350 kernel .elf", "0x10000000", "image + seed bytes"]),
        ("4. Boot -> SD card", ["fat32_write_file()", "FAT32 root: 3 files", "rewritten each boot"]),
        ("5. exec at shell", ["lib_scan finds libs", "scl::reloc streams", "FK_APP in flash"]),
    ]
    bw, bgap = 170, 14
    bx0 = 26
    for i, (head, body) in enumerate(steps):
        x = bx0 + i * (bw + bgap)
        s.box(x, 286, bw, 86, fill=PAL["wash"], stroke=PAL["border"], rx=6, sw=1.2)
        s.text(x + bw / 2, 305, head, size=9.7, weight="bold", fill=PAL["teal_s"])
        s.lines(x + bw / 2, 338, body, size=8.1, gap=1.38)
        if i < len(steps) - 1:
            s.arrow(x + bw + 1, 329, x + bw + bgap - 2, 329, sw=1.5)

    s.box(26, 390, 908, 68, fill=PAL["green_f"], stroke=PAL["green_s"], rx=7, sw=1.4)
    s.text(480, 412, "Result on the Pico 2 board", size=10.2, weight="bold", fill=PAL["green_s"])
    s.lines(480, 433, [
        "code XIP from one FK_APP flash extent @ 0x10300000+ ; globals in the 24 KB SRAM cache ; stack/heap in the SRAM pool",
        "prints  [PASS] cons cons_call(5) = prov prov_value(5)+1 = 106 (want 106)  then  0 check(s) failed",
    ], size=8.8, gap=1.45)
    s.save("01_overview.svg")


# ---------------------------------------------------------------------------
# Figure 2: exec load pipeline
# ---------------------------------------------------------------------------
def fig_02():
    s = Svg(980, 650)
    title(s, "First exec of pc-prov-cons-arm.elf: from symbols to running code",
          "No manifest, no DT_NEEDED, no PIE/GOT/PLT: exec finds .lib files by undefined symbols and scl::reloc streams one group")

    steps = [
        ("1  Open app + CRC32", "FAT32 file -> fat_byte_source; e_machine 40 (ARM) / 243 (RISC-V); no .unix_needs -> defaults 8 KB stack, 4 KB heap."),
        ("2  cache_lookup: miss", "No FK_APP entry matches name, size, CRC32, build_id and -l key. (A later exec hits here and skips steps 3-8.)"),
        ("3  lib_scan: app imports", "Undefined app symbols not supplied by the OS: cons_call. Root *-arm.lib files are read for symbol hashes only."),
        ("4  closure: cons -> prov", "cons-arm.lib exports cons_call -> copied as FK_LIBFILE; its import prov_value -> prov-arm.lib copied as FK_LIBFILE."),
        ("5  classify (no PSRAM)", "cons imports prov; neither imports the app; neither has .unix_share. Rule: both are linked WITH the app (no FK_LIBSHARE)."),
        ("6  measure_split_set_no_init", "scl::reloc measures cons, prov, app (.text/.rodata/.data/.bss, exidx) without a RAM copy. Allocate SRAM globals + flash extent."),
        ("7  load_split_set_stream_no_init", "Resolve symbols (OS first: printf/__unix_sys; group: cons_call/prov_value), apply relocations, stream code XIP, make data image."),
        ("8  commit + launch", "Write flash_obj_hdr + swap directory copy. cache_setup() fills lib_hdr_t, patches __unix_sys; app_entry -> main -> PASS."),
    ]
    x, w = 26, 548
    y, h, gap = 66, 62, 8
    for i, (head, body) in enumerate(steps):
        yy = y + i * (h + gap)
        fill = PAL["teal_f"] if i in (3, 5, 6) else (PAL["blue_f"] if i == 7 else PAL["wash"])
        stroke = PAL["teal_s"] if i in (3, 5, 6) else (PAL["blue_s"] if i == 7 else PAL["border"])
        s.box(x, yy, w, h, fill=fill, stroke=stroke, rx=5, sw=1.2)
        s.text(x + 12, yy + 17, head, size=9.3, anchor="start", weight="bold",
               fill=PAL["teal_s"] if i in (3, 5, 6) else PAL["ink"])
        s.text(x + 12, yy + 35, body[:86], size=7.8, anchor="start", fill=PAL["muted"])
        if len(body) > 86:
            s.text(x + 12, yy + 49, body[86:], size=7.8, anchor="start", fill=PAL["muted"])
        if i < len(steps) - 1:
            s.arrow(x + w / 2, yy + h + 1, x + w / 2, yy + h + gap - 1, sw=1.3)

    # Right: flash app store layout
    rx, rw = 594, 360
    s.box(rx, 66, rw, 558, fill=PAL["wash"], stroke=PAL["border"], rx=7, sw=1.2)
    s.text(rx + rw / 2, 86, "Pico 2 flash app store @ 0x10300000 (1 MB)", size=9.8, weight="bold")
    s.text(rx + rw / 2, 101, "illustrative offsets after an empty store (first-fit from 0x10308000)", size=7.4,
           italic=True, fill=PAL["muted"])

    s.box(rx + 14, 112, rw - 28, 50, fill=PAL["gray_f"], stroke=PAL["gray_s"], rx=4, sw=1.1)
    s.text(rx + rw / 2, 130, "2 x 16 KB directory copies", size=8.8, weight="bold")
    s.text(rx + rw / 2, 145, "0x10300000 / 0x10304000 : 256 x flash_dir_ent (64 B)", size=7.4, mono=True, fill=PAL["muted"])

    def store_box(y, h, head, body, fill, stroke, mono=True):
        s.box(rx + 14, y, rw - 28, h, fill=fill, stroke=stroke, rx=4, sw=1.2)
        s.text(rx + rw / 2, y + 16, head, size=8.8, weight="bold")
        yy = y + 31
        for ln in body:
            s.text(rx + rw / 2, yy, ln, size=7.5, mono=mono, fill=PAL["muted"])
            yy += 13

    store_box(176, 66, "FK_LIBFILE  cons-arm.lib  (step 4)", [
        "extent 8 KB: sector 0 = flash_obj_hdr",
        "sector 1 = raw 552 B file (CRC kept)",
    ], PAL["red_f"], PAL["red_s"])
    store_box(252, 66, "FK_LIBFILE  prov-arm.lib  (step 4)", [
        "extent 8 KB: sector 0 = flash_obj_hdr",
        "sector 1 = raw 444 B file (CRC kept)",
    ], PAL["red_f"], PAL["red_s"])

    # FK_APP extent with 3 sectors
    fy = 332
    s.box(rx + 14, fy, rw - 28, 190, fill=PAL["teal_f"], stroke=PAL["teal_s"], rx=5, sw=1.4)
    s.text(rx + rw / 2, fy + 17, "FK_APP  pc-prov-cons-arm.elf  (steps 6-8)", size=8.9, weight="bold")
    s.text(rx + rw / 2, fy + 31, "ARM: 12 KB extent (3 x 4 KB sectors); RISC-V: 16 KB", size=7.4,
           fill=PAL["muted"])
    sectors = [
        ("sector 0  +0x0000  flash_obj_hdr", "magic OBJ1, kind FK_APP(1), isa 40, sizes,", "libfiles[2], units[0], crc"),
        ("sector 1  +0x1000  code + .rodata", "relocated cons_call + prov_value + app", "XIP address = 0x10300000+extent+0x1000"),
        ("sector 2  +0x2000  initial data image", "copied to the SRAM globals block at launch", "contains lib_hdr_t area + app __unix_sys"),
    ]
    sy = fy + 44
    for i, (t, l1, l2) in enumerate(sectors):
        s.box(rx + 26, sy, rw - 52, 42, fill="#FFFFFF", stroke=PAL["teal_s"], rx=3, sw=1.0)
        s.text(rx + 34, sy + 14, t, size=7.8, anchor="start", weight="bold", mono=True)
        s.text(rx + 34, sy + 27, l1, size=7.2, anchor="start", fill=PAL["muted"], mono=True)
        s.text(rx + 34, sy + 38, l2, size=7.2, anchor="start", fill=PAL["muted"], mono=True)
        sy += 47

    s.text(rx + rw / 2, 540, "free extents above; scratch = last sector 0x103FF000", size=7.4,
           italic=True, fill=PAL["muted"])
    s.text(rx + rw / 2, 560, "No FK_LIBUNIT and no FK_LIBSHARE entry:", size=8.0, weight="bold")
    s.text(rx + rw / 2, 575, "ordinary libraries ride inside this FK_APP extent.", size=8.0)
    s.save("02_load_pipeline.svg")


# ---------------------------------------------------------------------------
# Figure 3: memory map + schemas
# ---------------------------------------------------------------------------
def fig_03():
    s = Svg(980, 690)
    title(s, "Pico 2 memory map for the example: flash, SRAM, and the two block schemas",
          "Constants from os_config.json (pico2 profile); extent and SRAM block addresses are chosen at exec (example values shown)")

    # Flash panel
    fx, fy, fw, fh = 26, 62, 452, 404
    s.box(fx, fy, fw, fh, fill=PAL["wash"], stroke=PAL["border"], rx=7, sw=1.3)
    s.text(fx + fw / 2, fy + 20, "QSPI Flash 4 MB  (XIP 0x10000000 - 0x103FFFFF)", size=10.1, weight="bold")

    def fbox(y, h, head, sub, fill, stroke):
        s.box(fx + 14, y, fw - 28, h, fill=fill, stroke=stroke, rx=4, sw=1.1)
        s.text(fx + 22, y + 15, head, size=8.2, anchor="start", weight="bold", mono=True)
        if sub:
            s.text(fx + 22, y + 29, sub, size=7.3, anchor="start", fill=PAL["muted"])

    fbox(fy + 34, 52, "0x10000000  kernel image", "default 64-seed end: ARM 0x100fd9d0 / RISC-V 0x101106b8", PAL["blue_f"], PAL["blue_s"])
    fbox(fy + 92, 30, "0x1011....  (unused gap on Pico 2)", None, PAL["gray_f"], PAL["gray_s"])
    fbox(fy + 128, 34, "0x102F0000  rv_sup_xip (64 KB)", "RISC-V guest supervisor runtime (ARM root)", PAL["purple_f"], PAL["purple_s"])
    fbox(fy + 168, 28, "0x10300000  directory copy 0 (16 KB)", None, PAL["gray_f"], PAL["gray_s"])
    fbox(fy + 200, 28, "0x10304000  directory copy 1 (16 KB)", None, PAL["gray_f"], PAL["gray_s"])
    s.text(fx + 22, fy + 242, "extent area (first fit from 0x10308000; example after empty store):", size=7.5,
           anchor="start", italic=True, fill=PAL["muted"])
    fbox(fy + 250, 30, "0x10308000  FK_LIBFILE cons-arm.lib (8 KB)", None, PAL["red_f"], PAL["red_s"])
    fbox(fy + 284, 30, "0x1030A000  FK_LIBFILE prov-arm.lib (8 KB)", None, PAL["red_f"], PAL["red_s"])
    s.box(fx + 14, fy + 318, fw - 28, 68, fill=PAL["teal_f"], stroke=PAL["teal_s"], rx=4, sw=1.2)
    s.text(fx + 22, fy + 333, "0x1030C000  FK_APP pc-prov-cons-arm.elf (12 KB ARM)", size=8.1, anchor="start", weight="bold", mono=True)
    s.text(fx + 22, fy + 347, "  +0x0000 sector 0: flash_obj_hdr", size=7.4, anchor="start", mono=True, fill=PAL["muted"])
    s.text(fx + 22, fy + 360, "  +0x1000 sector 1: code + .rodata (XIP)", size=7.4, anchor="start", mono=True, fill=PAL["muted"])
    s.text(fx + 22, fy + 373, "  +0x2000 sector 2: initial globals image", size=7.4, anchor="start", mono=True, fill=PAL["muted"])
    s.text(fx + fw / 2, fy + 399, "RISC-V app has 2 code sectors -> 16 KB extent. Scratch sector at 0x103FF000.",
           size=7.1, italic=True, fill=PAL["muted"])

    # SRAM panel
    sx, sw = 502, 452
    s.box(sx, fy, sw, fh, fill=PAL["wash"], stroke=PAL["border"], rx=7, sw=1.3)
    s.text(sx + sw / 2, fy + 20, "SRAM 520 KB  (0x20000000 - 0x20081FFF)", size=10.1, weight="bold")

    def sbox(y, h, head, sub, fill, stroke):
        s.box(sx + 14, y, sw - 28, h, fill=fill, stroke=stroke, rx=4, sw=1.1)
        s.text(sx + 22, y + 15, head, size=8.0, anchor="start", weight="bold", mono=True)
        if sub:
            s.text(sx + 22, y + 28, sub, size=7.1, anchor="start", fill=PAL["muted"])

    sbox(fy + 34, 40, "kernel code/data/bss + trap path", "linked addresses vary with build (see map file)", PAL["blue_f"], PAL["blue_s"])
    sbox(fy + 80, 36, "Soft-MMU page tables: 48 x 2 KB = 96 KB", "32 MB window: 0x60000000 - 0x61FFFFFF", PAL["purple_f"], PAL["purple_s"])
    sbox(fy + 122, 58, "shared SRAM arena (TLB frames + process pool)", "224 KB ARM / 192 KB RISC-V; floor 64 KB TLB = 16 frames", PAL["teal_f"], PAL["teal_s"])
    sbox(fy + 186, 58, "SRAM process pool: 160 KB ARM / 128 KB RISC-V", "this app: 8 KB stack + 4 KB heap = 12 KB block", PAL["green_f"], PAL["green_s"])
    sbox(fy + 250, 62, "24 KB cache globals region", "s_sram_cdata_storage (build example 0x2003F000); allocates the FK_APP block", PAL["amber_f"], PAL["amber_s"])
    sbox(fy + 318, 34, "0x2007A000 arm_sup (20 KB) / 0x2007C000 rv_sup (8 KB)", "guest supervisor for the other ISA root", PAL["gray_f"], PAL["gray_s"])
    sbox(fy + 358, 28, "0x2007F000 mailbox (1 KB); 0x20080000 stack top", None, PAL["gray_f"], PAL["gray_s"])
    s.text(sx + sw / 2, fy + 399, "VRAM 32 MB 0x60000000-0x61FFFFFF; fixed shared window 0x61B00000-0x61EFFFFF (unused here)",
           size=7.1, italic=True, fill=PAL["muted"])

    # Bottom schematic: globals block
    by = 480
    s.box(26, by, 928, 190, fill="#FFFFFF", stroke=PAL["border"], rx=7, sw=1.3)
    s.text(490, by + 21, "Runtime memory schema: what is inside the globals block vs the code extent",
           size=10.0, weight="bold")

    # globals block
    s.box(42, by + 36, 430, 138, fill=PAL["amber_f"], stroke=PAL["amber_s"], rx=5, sw=1.2)
    s.text(257, by + 55, "SRAM globals block (size = data_mem, tiny: ~0.5 KB)", size=8.9, weight="bold")
    s.box(54, by + 66, 406, 36, fill="#FFFFFF", stroke=PAL["amber_s"], rx=3, sw=1.0)
    s.text(62, by + 82, "+0x000  lib_hdr_t (struct is 524 B, padded to 528 B)", size=7.7, anchor="start", mono=True, weight="bold")
    s.text(62, by + 95, "sys = &g_unix_api | nlibs = 2 | rt[16] (.init/.fini) | nx=0 | x[16]", size=7.0, anchor="start", mono=True, fill=PAL["muted"])
    s.box(54, by + 108, 406, 34, fill="#FFFFFF", stroke=PAL["amber_s"], rx=3, sw=1.0)
    s.text(62, by + 123, "+0x210  app .data/.bss: __unix_sys (4 B), s_fail (4 B)", size=7.5, anchor="start", mono=True)
    s.text(62, by + 136, "cons/prov have no data/bss; their __unix_sys import = &hdr->sys", size=7.0, anchor="start", mono=True, fill=PAL["muted"])
    s.text(257, by + 161, "filled by cache_setup(); copied fresh from flash data template each launch",
           size=7.2, italic=True, fill=PAL["muted"])

    # code extent
    s.box(502, by + 36, 436, 138, fill=PAL["teal_f"], stroke=PAL["teal_s"], rx=5, sw=1.2)
    s.text(720, by + 55, "Flash FK_APP extent (code runs XIP, never from SRAM)", size=8.9, weight="bold")
    rows = [
        ("+0x0000  sector 0: flash_obj_hdr (magic OBJ1, offsets, CRCs)", 36),
        ("+0x1000  code + .rodata: cons + prov + app (relocated)", 70),
        ("+0x2000  sector 2: initial globals image (data_off)", 104),
    ]
    for txt, dy in rows:
        s.box(514, by + dy, 412, 28, fill="#FFFFFF", stroke=PAL["teal_s"], rx=3, sw=1.0)
        s.text(522, by + dy + 17, txt, size=7.5, anchor="start", mono=True)
    s.text(720, by + 158, "entry_off points to app_entry in the code sector", size=7.2,
           italic=True, fill=PAL["muted"])
    s.save("03_memory_map.svg")


# ---------------------------------------------------------------------------
# Figure 4: relocations and runtime call path
# ---------------------------------------------------------------------------
def fig_04():
    s = Svg(960, 490)
    title(s, "Relocations at exec and the call path at run time",
          "The compiler leaves placeholders in ET_REL code; scl::reloc patches them once, then the code executes from flash XIP")

    # Left: relocations
    s.header_box(26, 62, 440, 216, 28, "ARM relocations in the three ET_REL files", PAL["amber_f"], PAL["amber_s"])
    rows = [
        ("cons-arm.lib", ".rel.text +0x0c : R_ARM_ABS32  prov_value", "-> address of prov_value in the group"),
        ("pc app", ".rel.text +0x68 : R_ARM_ABS32  cons_call", "-> address of cons_call in the group"),
        ("pc app", ".rel.text +0x60 : R_ARM_THM_CALL printf", "-> libunix printf address supplied by OS"),
        ("pc app", ".rel.text +0xa0 : R_ARM_ABS32  __unix_sys", "-> app globals block (SRAM)"),
    ]
    yy = 108
    for a, b, c in rows:
        s.text(38, yy, a, size=8.1, anchor="start", weight="bold", fill=PAL["amber_s"])
        s.text(38, yy + 13, b, size=7.9, anchor="start", mono=True)
        s.text(38, yy + 25, c, size=7.2, anchor="start", fill=PAL["muted"])
        yy += 36
    s.text(246, 263, "RISC-V: R_RISCV_CALL_PLT prov_value @ .text+0x04; R_RISCV_CALL_PLT cons_call @ .text+0x34",
           size=7.0, italic=True, fill=PAL["muted"])

    # Right: resolution order
    s.header_box(494, 62, 440, 216, 28, "scl::reloc symbol lookup (link_resolve)", PAL["blue_f"], PAL["blue_s"])
    look = [
        ("1  __unix_sys", "lib_hdr_t::sys in the SRAM globals block (&g_unix_api)"),
        ("2  OS / supervisor", "printf, malloc, memcpy, C++ runtime, __errno, ..."),
        ("3  shared flash units", "FK_LIBSHARE export tables (none in this example)"),
        ("4  this group", "cons_call, prov_value; the app is last"),
        ("5  unresolved", "error: 'unresolved import: NAME' (exec refuses)"),
    ]
    yy = 108
    for a, b in look:
        s.text(506, yy, a, size=8.4, anchor="start", weight="bold", fill=PAL["blue_s"])
        s.text(506, yy + 13, b, size=7.4, anchor="start", fill=PAL["muted"])
        yy += 29

    # Bottom runtime path
    s.box(26, 286, 908, 78, fill=PAL["wash"], stroke=PAL["border"], rx=6, sw=1.2)
    s.text(480, 305, "Run time: one process, code in flash XIP, globals in SRAM, syscalls through __unix_sys",
           size=9.2, weight="bold")
    flow = [
        ("main()", "pc app, flash"),
        ("cons_call(5)", "cons lib, flash"),
        ("prov_value(5)", "prov lib, flash"),
        ("returns 106", "105 + 1"),
        ("printf / check", "libunix -> API"),
        ("UART0 output", "[PASS] + 0 failed"),
    ]
    bw, bgap = 128, 20
    bx = 38
    for i, (a, b) in enumerate(flow):
        x = bx + i * (bw + bgap)
        s.box(x, 318, bw, 34, fill="#FFFFFF", stroke=PAL["teal_s"], rx=4, sw=1.1)
        s.text(x + bw / 2, 333, a, size=8.3, weight="bold", mono=True)
        s.text(x + bw / 2, 346, b, size=6.8, fill=PAL["muted"])
        if i < len(flow) - 1:
            s.arrow(x + bw + 1, 335, x + bw + bgap - 2, 335, sw=1.4)

    s.box(26, 376, 908, 96, fill=PAL["green_f"], stroke=PAL["green_s"], rx=6, sw=1.2)
    s.text(480, 396, "Second and later execs: cache hit fast path", size=9.4, weight="bold", fill=PAL["green_s"])
    s.lines(480, 422, [
        "cache_lookup() finds the FK_APP entry (same app CRC, build_id, -l key) and checks both FK_LIBFILE CRCs still match the SD card.",
        "cache_start() copies the saved globals image from flash to a free SRAM cache block, cache_setup() fills lib_hdr_t, and the app starts at once.",
        "No lib_scan, no copying .lib files, no scl::reloc linking and no flash writes: only reading the app and checking filenames/CRCs.",
    ], size=8.3, gap=1.45)
    s.save("04_runtime_call.svg")


# ---------------------------------------------------------------------------
# Figure 5: app / library / data stores and caches
# ---------------------------------------------------------------------------
def fig_05():
    s = Svg(980, 640)
    title(s, "Flash app store entries and the caches around them",
          "One 4 KB-aligned store holds cached apps, raw library copies, shared library units and (WeAct only) data files")

    # Panel 1: where the stores live
    s.box(26, 62, 300, 214, fill=PAL["wash"], stroke=PAL["border"], rx=7, sw=1.2)
    s.text(176, 82, "Where the stores live", size=10.0, weight="bold")
    s.box(38, 94, 276, 78, fill=PAL["amber_f"], stroke=PAL["amber_s"], rx=4, sw=1.1)
    s.text(48, 111, "pico2 (default)", size=8.8, anchor="start", weight="bold", fill=PAL["amber_s"])
    s.lines(48, 132, [
        "4 MB flash; app store 1 MB @ 0x10300000",
        "FK_APP + FK_LIBFILE + FK_LIBSHARE",
        "FK_DATA / flash put disabled (data files = 0)",
    ], size=7.5, anchor="start", gap=1.45)
    s.box(38, 180, 276, 82, fill=PAL["teal_f"], stroke=PAL["teal_s"], rx=4, sw=1.1)
    s.text(48, 197, "weact-rp2350", size=8.8, anchor="start", weight="bold", fill=PAL["teal_s"])
    s.lines(48, 218, [
        "16 MB flash; app store 12 MB @ 0x10400000",
        "same entries + FK_DATA data files (flash_data_files=1)",
        "24 KB SRAM cache globals on both profiles",
    ], size=7.5, anchor="start", gap=1.45)

    # Panel 2: entry kinds
    s.box(340, 62, 300, 214, fill=PAL["wash"], stroke=PAL["border"], rx=7, sw=1.2)
    s.text(490, 82, "Entry kinds in the directory", size=10.0, weight="bold")
    kinds = [
        ("FK_APP = 1", "linked app + app-linked libs; code XIP + data template", PAL["teal_f"], PAL["teal_s"]),
        ("FK_DATA = 2", "data file for sys_flash_map/mmap (WeAct only)", PAL["green_f"], PAL["green_s"]),
        ("FK_LIBUNIT = 3", "per-slot library unit (PSRAM builds only)", PAL["gray_f"], PAL["gray_s"]),
        ("FK_LIBFILE = 4", "raw .lib file copied from the card, any OS build", PAL["amber_f"], PAL["amber_s"]),
        ("FK_LIBSHARE = 5", ".unix_share unit: one flash code copy + fixed VA", PAL["purple_f"], PAL["purple_s"]),
    ]
    yy = 96
    for k, desc, fill, stroke in kinds:
        s.box(352, yy, 276, 32, fill=fill, stroke=stroke, rx=3, sw=1.0)
        s.text(360, yy + 12, k, size=8.0, anchor="start", weight="bold", mono=True)
        s.text(360, yy + 24, desc, size=7.0, anchor="start", fill=PAL["muted"])
        yy += 36

    # Panel 3: caches
    s.box(654, 62, 300, 214, fill=PAL["wash"], stroke=PAL["border"], rx=7, sw=1.2)
    s.text(804, 82, "Caches and fast paths", size=10.0, weight="bold")
    caches = [
        ("24 KB SRAM cache-globals region", "live globals block per cached FK_APP; reserved at boot,", "reset from the flash template at each launch; max 48 apps"),
        ("QSPI XIP cache (hardware)", "instruction fetch + .rodata from flash at XIP speed;", "transparent 16 KB cache, no OS bookkeeping"),
        ("Soft-MMU 4 KB SRAM frames", "temporary page cache for VMEM / sys_flash_mmap views;", "clean pages dropped free, dirty pages swap to SD Part. 2"),
    ]
    cy = 94
    for head, l1, l2 in caches:
        s.box(666, cy, 276, 56, fill="#FFFFFF", stroke=PAL["border"], rx=4, sw=1.0)
        s.text(674, cy + 14, head, size=8.0, anchor="start", weight="bold")
        s.text(674, cy + 28, l1, size=6.9, anchor="start", fill=PAL["muted"])
        s.text(674, cy + 40, l2, size=6.9, anchor="start", fill=PAL["muted"])
        cy += 60

    # Bottom left: store layout
    s.box(26, 294, 450, 330, fill=PAL["red_f"], stroke=PAL["red_s"], rx=7, sw=1.2)
    s.text(251, 314, "Inside one shared flash app store", size=10.0, weight="bold")
    s.text(251, 330, "pico2 base 0x10300000, 1 MB;  WeAct base 0x10400000, 12 MB", size=7.4,
           fill=PAL["muted"])
    store = [
        ("+0x00000  directory copy 0  (16 KB)", "256 x 64 B flash_dir_ent; entry 0 = superblock + 4 sector CRCs", PAL["gray_f"], PAL["gray_s"]),
        ("+0x04000  directory copy 1  (16 KB)", "alternate copy; every change rewrites the whole other copy", PAL["gray_f"], PAL["gray_s"]),
        ("+0x08000  extents: 4 KB aligned, first fit", "FK_APP | FK_LIBFILE | FK_LIBSHARE | FK_LIBUNIT | FK_DATA", PAL["teal_f"], PAL["teal_s"]),
        ("last 4 KB  scratch sector", "flash writer self-test / erase-program staging", PAL["amber_f"], PAL["amber_s"]),
    ]
    sy = 350
    for head, desc, fill, stroke in store:
        s.box(38, sy, 426, 46, fill=fill, stroke=stroke, rx=3, sw=1.1)
        s.text(48, sy + 17, head, size=8.1, anchor="start", weight="bold", mono=True)
        s.text(48, sy + 33, desc, size=7.3, anchor="start", fill=PAL["muted"])
        sy += 53
    s.box(38, sy, 426, 51, fill="#FFFFFF", stroke=PAL["teal_s"], rx=3, sw=1.0)
    s.text(48, sy + 15, "One extent = sector 0 flash_obj_hdr + payload sectors", size=7.8, anchor="start", weight="bold")
    s.lines(251, sy + 34, [
        "FK_APP: code/rodata XIP then initial globals template; FK_LIBSHARE: code, export table, data template",
        "FK_LIBFILE / FK_DATA: header then raw bytes; directory entry points at extent and records key + generation",
    ], size=6.9, gap=1.35)

    # Bottom right: cache hit/miss + eviction rules
    s.box(494, 294, 460, 330, fill=PAL["wash"], stroke=PAL["border"], rx=7, sw=1.2)
    s.text(724, 314, "Cache behavior, eviction and invalidation", size=10.0, weight="bold")
    lines = [
        ("HIT", "cache_lookup(): name/size/CRC32/build_id/ISA/exec -l key match; all FK_LIBFILE CRCs still match the card; linked FK_LIBSHARE units alive; globals block reserved; extent not running.", PAL["green_s"]),
        ("MISS", "cache_build(): lib_scan -> libfile_get -> measure -> scl::reloc streams into a new FK_APP extent; copy its data template into the SRAM block; commit entry.", PAL["amber_s"]),
        ("DIRECTORY", "dir_commit() writes the alternate copy: sectors 1-3 first, superblock (with 4 sector CRCs) last; old copy stays valid on power cut. Boot picks valid copy with highest generation; drops stale entries.", PAL["blue_s"]),
        ("EVICTION", "store full: oldest idle FK_APP -> oldest FK_LIBFILE -> oldest unit (store_drop_cascade drops apps/units depending on it). Running/pinned extents never go; FK_DATA only by explicit rm/clear.", PAL["red_s"]),
        ("COMMANDS", "flash [ls|check|put|rm|clear] ; lib ls / lib rm NAME  (card file stays; next exec relinks) ; free shows App Store used/free and cached entries.", PAL["purple_s"]),
    ]
    def wrap(text, width=96):
        out, cur = [], ""
        for w in text.split():
            if cur and len(cur) + 1 + len(w) > width:
                out.append(cur)
                cur = w
            else:
                cur = (cur + " " + w).strip()
        if cur:
            out.append(cur)
        return out

    ly = 334
    for tag, body, col in lines:
        s.text(506, ly, tag, size=7.6, anchor="start", weight="bold", fill=col)
        for k, row in enumerate(wrap(body, 96)[:4]):
            s.text(506, ly + 12 + k * 11, row, size=6.9, anchor="start", fill=PAL["muted"])
        ly += 55
    s.save("05_stores_caches.svg")


if __name__ == "__main__":
    fig_01()
    fig_02()
    fig_03()
    fig_04()
    fig_05()
    print(f"wrote 5 SVGs to {OUT}")
