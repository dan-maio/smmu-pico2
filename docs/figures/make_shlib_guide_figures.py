#!/usr/bin/env python3
"""Generate 8 vector SVG diagrams for mmu-pico2/docs/shared_libraries_explained.md.

Reflects the no-PSRAM Pico 2 (4 MB Flash) & WeAct RP2350B (16 MB Flash) port:
- 32 MB VRAM window (0x60000000 - 0x61FFFFFF), 48 x 2 KB SRAM page tables (96 KB)
- 4 MB fixed shared-library VA window (0x61B00000 - 0x61EFFFFF; __unix_sys @ 0x61B00000)
- 1 MB named SHM @ 0x61F00000
- 24 KB SRAM cache-globals region (no PSRAM, no FK_LIBUNIT)
- 1 MB (Pico 2 @ 0x10300000) or 12 MB (WeAct @ 0x10400000) Flash App Store
- SPI0 microSD (GPIO16-19, 12 MHz), optional raw swap Partition 2
"""
import pathlib

OUT = pathlib.Path(__file__).resolve().parent / "shlib_guide"
OUT.mkdir(parents=True, exist_ok=True)

FONT = "Noto Sans, DejaVu Sans, Helvetica, Arial, sans-serif"
MONO = "Noto Sans Mono, DejaVu Sans Mono, Menlo, monospace"

PAL = {
    "ink":      "#12263A",
    "muted":    "#5A6B7B",
    "border":   "#CBD6E2",
    "wash":     "#F6F9FB",
    "teal_f":   "#E4F4F5",
    "teal_s":   "#0E7C86",
    "blue_f":   "#E8F1FA",
    "blue_s":   "#2F6690",
    "amber_f":  "#FDF3E3",
    "amber_s":  "#B45309",
    "green_f":  "#E6F4E6",
    "green_s":  "#2E7D32",
    "purple_f": "#EFE9F9",
    "purple_s": "#6A4C93",
    "red_f":    "#FCEAEA",
    "red_s":    "#B03A3A",
    "gray_f":   "#F2F4F7",
    "gray_s":   "#7B8A99",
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

    def box(self, x, y, w, h, fill="#FFFFFF", stroke="#CBD6E2", rx=6, sw=1.4, dash=""):
        da = f' stroke-dasharray="{dash}"' if dash else ""
        self.add(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" '
            f'rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{da}/>'
        )

    def header_box(self, x, y, w, h, hdr_h, title, fill, stroke, hdr_fill, hdr_text="#FFFFFF", rx=6, title_size=11):
        self.box(x, y, w, h, fill=fill, stroke=stroke, rx=rx, sw=1.5)
        r = rx
        d = (
            f"M {x+r:.1f},{y:.1f} H {x+w-r:.1f} Q {x+w:.1f},{y:.1f} {x+w:.1f},{y+r:.1f} "
            f"V {y+hdr_h:.1f} H {x:.1f} V {y+r:.1f} Q {x:.1f},{y:.1f} {x+r:.1f},{y:.1f} Z"
        )
        self.add(f'<path d="{d}" fill="{hdr_fill}"/>')
        self.text(x + w / 2, y + hdr_h / 2 + 4, title, size=title_size, weight="bold", fill=hdr_text)

    def pill(self, x, y, w, h, label, fill, stroke, text_fill="#12263A", size=9.2, mono=False):
        self.box(x, y, w, h, fill=fill, stroke=stroke, rx=h / 2, sw=1.1)
        self.text(x + w / 2, y + h / 2 + size * 0.35, label, size=size, weight="bold", fill=text_fill, mono=mono)

    def text(self, x, y, s, size=11, anchor="middle", weight="normal", fill=PAL["ink"], mono=False):
        fam = MONO if mono else FONT
        self.add(
            f'<text x="{x:.1f}" y="{y:.1f}" font-family="{fam}" font-size="{size}" '
            f'text-anchor="{anchor}" font-weight="{weight}" fill="{fill}">{esc(s)}</text>'
        )

    def lines(self, x, y, lst, size=10, anchor="middle", first_bold=False, gap=1.35, fill=PAL["ink"], mono=False):
        n = len(lst)
        y0 = y - (n - 1) * size * gap / 2 + size * 0.35
        for i, s in enumerate(lst):
            w = "bold" if (first_bold and i == 0) else "normal"
            self.text(x, y0 + i * size * gap, s, size=size, anchor=anchor, weight=w, fill=fill, mono=mono)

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

    def save(self, filename: str):
        defs = """<defs>
  <marker id="arr" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse"><path d="M0,1 L9,5 L0,9 z" fill="#3B556E"/></marker>
  <marker id="arr-teal" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse"><path d="M0,1 L9,5 L0,9 z" fill="#0E7C86"/></marker>
  <marker id="arr-amber" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse"><path d="M0,1 L9,5 L0,9 z" fill="#B45309"/></marker>
  <marker id="arr-purple" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse"><path d="M0,1 L9,5 L0,9 z" fill="#6A4C93"/></marker>
  <marker id="arr-green" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse"><path d="M0,1 L9,5 L0,9 z" fill="#2E7D32"/></marker>
  <marker id="arr-red" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse"><path d="M0,1 L9,5 L0,9 z" fill="#B03A3A"/></marker>
</defs>"""
        head = (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" '
            f'viewBox="0 0 {self.w} {self.h}">\n{defs}\n'
            f'<rect width="{self.w}" height="{self.h}" fill="#FFFFFF"/>\n'
        )
        (OUT / filename).write_text(head + "\n".join(self.items) + "\n</svg>\n")


# ---------------------------------------------------------------------------
# Diagram 1: Big Picture End-to-End Pipeline (No-PSRAM Pico 2 / WeAct)
# ---------------------------------------------------------------------------
def fig_01_big_picture():
    s = Svg(920, 410)
    s.text(460, 26, "End-to-End Single-Copy Shared Library Pipeline (Pico 2 / WeAct — No PSRAM)", size=14, weight="bold")
    s.text(460, 44, "From SPI0 microSD to multiple apps executing ONE Flash XIP copy with private CoW data in the 4 MB fixed VA window", size=10.2, fill=PAL["muted"])

    stages = [
        ("1. SD Card (SPI0)", PAL["amber_f"], PAL["amber_s"], PAL["amber_s"],
         ["FAT32 GPIO16-19", "Unlinked ELF (-r)", "shc-arm.lib", "cb-arm.elf / shx", "No manifest needed"]),
        ("2. Scan & Copy", PAL["red_f"], PAL["red_s"], PAL["red_s"],
         ["lib_scan hashes", "defined globals;", "copies ONLY needed", ".lib -> Flash", "(FK_LIBFILE)"]),
        ("3. Streamed Link", PAL["teal_f"], PAL["teal_s"], PAL["teal_s"],
         ["unit_get links ONCE:", "Code -> Flash XIP", "Data -> Fixed VA", "0x61B01000+", "(FK_LIBSHARE)"]),
        ("4. Launch & Map", PAL["blue_f"], PAL["blue_s"], PAL["blue_s"],
         ["Each process gets", "own ASID + VMA", "CoW from Flash", "template + own", "__unix_sys page"]),
        ("5. Run Many Apps", PAL["green_f"], PAL["green_s"], PAL["green_s"],
         ["App A & App B fetch", "SAME Flash code;", "writes trap -> CoW", "to private SRAM", "frames (isolated)"]),
    ]

    w, h = 156, 152
    gap = 22
    x0 = 26
    y0 = 64
    for i, (title, fill, stroke, hfill, body) in enumerate(stages):
        x = x0 + i * (w + gap)
        s.header_box(x, y0, w, h, 30, title, fill=fill, stroke=stroke, hdr_fill=hfill, title_size=10.5)
        s.lines(x + w / 2, y0 + 92, body, size=10, gap=1.4)
        if i < len(stages) - 1:
            s.arrow(x + w + 2, y0 + h / 2, x + w + gap - 2, y0 + h / 2, stroke="#3B556E", sw=1.8)

    by = 242
    s.box(26, by, 868, 148, fill=PAL["wash"], stroke=PAL["border"], rx=8, sw=1.3)
    s.text(460, by + 22, "Where Each Piece Lives Without PSRAM (520 KB SRAM + 4/16 MB Flash + SPI0 microSD)", size=11.8, weight="bold")

    cols = [
        ("QSPI Flash XIP (4 / 16 MB)", "Pico 2: 1 MB @ 0x10300000 | WeAct: 12 MB", PAL["teal_f"], PAL["teal_s"],
         ["ONE linked code + .rodata copy", "ONE read-only initial data template", "Streamed export table & .ARM.exidx", "Executed directly at XIP speed (no trap)"]),
        ("Soft-MMU Window (32 MB VA)", "0x61B00000 - 0x61EFFFFF (4 MB Fixed)", PAL["purple_f"], PAL["purple_s"],
         ["0x61B00000: per-process __unix_sys", "0x61B01000+: fixed VA per FK_LIBSHARE", "Same VA in every app -> no PIC/GOT", "Writes break CoW -> private SRAM frame"]),
        ("520 KB SRAM + Optional SD Swap", "Zero PSRAM (PICO2_NO_PSRAM=1)", PAL["blue_f"], PAL["blue_s"],
         ["96 KB SRAM L2/L1/VMA pool (48 tables)", "24 KB SRAM cache-globals (FK_APP)", "224/192 KB SRAM arena (56/48 frames)", "Dirty pages -> SPI0 microSD Part. 2"]),
    ]
    cw = 268
    cgap = 18
    cx0 = 40
    for i, (ct, sub, fill, stroke, lines) in enumerate(cols):
        cx = cx0 + i * (cw + cgap)
        s.box(cx, by + 34, cw, 102, fill=fill, stroke=stroke, rx=6, sw=1.2)
        s.text(cx + cw / 2, by + 51, ct, size=10.3, weight="bold", fill=stroke)
        s.text(cx + cw / 2, by + 65, sub, size=8.2, mono=True, fill=PAL["muted"])
        s.lines(cx + cw / 2, by + 101, lines, size=9.1, gap=1.32)

    s.save("01_big_picture.svg")


# ---------------------------------------------------------------------------
# Diagram 2: SD Card Discovery & Copy to Flash App Store (No-PSRAM)
# ---------------------------------------------------------------------------
def fig_02_sd_to_flash():
    s = Svg(920, 465)
    s.text(460, 26, "Step 1: Symbol-Driven Discovery on SPI0 microSD & Copy to Flash App Store", size=14, weight="bold")
    s.text(460, 44, "Only libraries needed by unresolved symbols are copied from SPI0 microSD into Flash (1 MB Pico 2 / 12 MB WeAct)", size=10.2, fill=PAL["muted"])

    s.header_box(24, 64, 236, 376, 32, "microSD (SPI0 GPIO16-19, 12 MHz)", fill=PAL["amber_f"], stroke=PAL["amber_s"], hdr_fill=PAL["amber_s"], title_size=10.5)
    files = [
        ("shx-arm.elf", "App: U shc_sum, shc_bump, shc_addr", PAL["green_f"], PAL["green_s"]),
        ("shc-arm.lib", "Def: shc_* | has .unix_share", PAL["teal_f"], PAL["teal_s"]),
        ("shp-arm.lib", "Def: shp_* | unmarked -> w/ app", PAL["blue_f"], PAL["blue_s"]),
        ("bcsha-arm.lib", "Unused by shx -> SKIPPED", PAL["gray_f"], PAL["gray_s"]),
        ("alt1 / alt2.lib", "exec -l puts chosen lib first", PAL["gray_f"], PAL["gray_s"]),
    ]
    fy = 110
    for name, desc, f, st in files:
        s.box(38, fy, 208, 52, fill=f, stroke=st, rx=5, sw=1.2)
        s.text(142, fy + 19, name, size=10.5, weight="bold", mono=True, fill=PAL["ink"])
        s.text(142, fy + 38, desc, size=9, fill=PAL["muted"])
        fy += 64

    mx = 296
    mw = 290
    s.header_box(mx, 64, mw, 376, 32, "Core 0 Kernel: lib_scan() & libfile_get()", fill=PAL["wash"], stroke=PAL["blue_s"], hdr_fill=PAL["blue_s"], title_size=10.8)

    steps = [
        ("A. Inspect App Undefined Symbols", "elf_each_global(app): collect U symbols", "Ignore symbols already in OS / supervisor", PAL["blue_f"], PAL["blue_s"]),
        ("B. Lightweight Card Hash Scan", "lib_card_syms(): reads ONLY .symtab/.strtab", "Stores 32-bit sym_hash[] + .unix_share flag", PAL["purple_f"], PAL["purple_s"]),
        ("C. BFS Closure (max 15 libs)", "Match hash -> copy ONLY matched .lib", "Workspace borrowed from SRAM pool (no PSRAM)", PAL["teal_f"], PAL["teal_s"]),
        ("D. Chunked Copy + CRC32 Verify", "512 B FAT reads -> 4 KB SRAM stage buffer", "Park Core 1 -> flash_write_bytes -> CRC check", PAL["red_f"], PAL["red_s"]),
    ]
    sy = 110
    for i, (t, l1, l2, f, st) in enumerate(steps):
        s.box(mx + 14, sy, mw - 28, 66, fill=f, stroke=st, rx=5, sw=1.2)
        s.text(mx + mw / 2, sy + 18, t, size=10.0, weight="bold", fill=st)
        s.text(mx + mw / 2, sy + 36, l1, size=9.0)
        s.text(mx + mw / 2, sy + 52, l2, size=8.8, fill=PAL["muted"])
        if i < len(steps) - 1:
            s.arrow(mx + mw / 2, sy + 66, mx + mw / 2, sy + 80, stroke="#3B556E", sw=1.5)
        sy += 80

    s.arrow(246, 136, mx + 12, 140, stroke=PAL["green_s"], sw=1.6, marker="arr-green")
    s.arrow(246, 200, mx + 12, 224, stroke=PAL["teal_s"], sw=1.6, marker="arr-teal")
    s.arrow(246, 264, mx + 12, 232, stroke=PAL["blue_s"], sw=1.3, dash="4 3", marker="arr")

    rx = 622
    rw = 274
    s.header_box(rx, 64, rw, 376, 32, "Flash App Store (1 MB / 12 MB)", fill=PAL["teal_f"], stroke=PAL["teal_s"], hdr_fill=PAL["teal_s"], title_size=10.8)

    s.box(rx + 14, 110, rw - 28, 66, fill="#FFFFFF", stroke=PAL["teal_s"], rx=5, sw=1.2)
    s.text(rx + rw / 2, 128, "Dual Alternating Directory (2 x 16 KB)", size=10, weight="bold", fill=PAL["teal_s"])
    s.text(rx + rw / 2, 144, "Pico 2: 0x10300000 | WeAct: 0x10400000", size=8.7, mono=True, fill=PAL["ink"])
    s.text(rx + rw / 2, 160, "255 slots; superblock written LAST", size=9, fill=PAL["muted"])

    s.box(rx + 14, 192, rw - 28, 120, fill=PAL["red_f"], stroke=PAL["red_s"], rx=5, sw=1.4)
    s.text(rx + rw / 2, 210, "FK_LIBFILE Extent (shc-arm.lib raw copy)", size=10, weight="bold", fill=PAL["red_s"])
    s.box(rx + 26, 220, rw - 52, 34, fill="#FFFFFF", stroke=PAL["red_s"], rx=3, sw=1)
    s.text(rx + rw / 2, 235, "Sector 0: flash_obj_hdr (4 KB)", size=9.2, weight="bold", mono=True)
    s.text(rx + rw / 2, 248, "name, ISA, file_size, file_crc, kind=4", size=8.5, fill=PAL["muted"])
    s.box(rx + 26, 258, rw - 52, 44, fill="#FFFFFF", stroke=PAL["red_s"], rx=3, sw=1)
    s.text(rx + rw / 2, 276, "Sectors 1..N: Exact raw .lib bytes", size=9.2, weight="bold")
    s.text(rx + rw / 2, 292, "Readable via XIP (zero SRAM needed to link!)", size=8.5, fill=PAL["muted"])

    s.box(rx + 14, 326, rw - 28, 98, fill="#FFFFFF", stroke=PAL["border"], rx=5, sw=1.2)
    s.text(rx + rw / 2, 344, "No-PSRAM Advantage", size=10, weight="bold", fill=PAL["ink"])
    s.lines(rx + rw / 2, 384, [
        "Key = (name, size, CRC32) -- build-independent",
        "Raw .lib never sits in precious 520 KB SRAM!",
        "Modified on SD: new extent replaces old",
        "Eviction: oldest unpinned FK_LIBFILE goes"
    ], size=8.9, gap=1.38, fill=PAL["muted"])

    s.arrow(mx + mw - 12, 382, rx + 12, 260, stroke=PAL["red_s"], sw=1.8, marker="arr-red")
    s.text(603, 305, "XIP", size=9, weight="bold", fill=PAL["red_s"])

    s.save("02_sd_to_flash.svg")


# ---------------------------------------------------------------------------
# Diagram 3: Two-Way Classification Without PSRAM (App-Linked vs FK_LIBSHARE)
# ---------------------------------------------------------------------------
def fig_03_classification_graph():
    s = Svg(920, 440)
    s.text(460, 26, "Step 2: Library Classification Without PSRAM (App-Linked vs. Single-Copy Global)", size=14, weight="bold")
    s.text(460, 44, "With no PSRAM library windows (PICO2_NO_PSRAM=1), unmarked libraries link with the app; .unix_share becomes FK_LIBSHARE", size=10.1, fill=PAL["muted"])

    # Left half: Linked with App in FK_APP (both callbacks AND unmarked libs!)
    s.header_box(24, 66, 424, 268, 30, "1. Linked With the App (Inside FK_APP Extent)", fill=PAL["amber_f"], stroke=PAL["amber_s"], hdr_fill=PAL["amber_s"], title_size=10.8)

    # Sub-box A: Callback libs
    s.box(40, 108, 186, 134, fill="#FFFFFF", stroke=PAL["amber_s"], rx=5)
    s.text(133, 126, "App-Callback Libs", size=9.6, weight="bold", fill=PAL["amber_s"])
    s.box(56, 136, 154, 34, fill=PAL["green_f"], stroke=PAL["green_s"], rx=4)
    s.text(133, 157, "cb-arm.elf (app_cb)", size=9.0, weight="bold")
    s.box(56, 194, 154, 36, fill=PAL["amber_f"], stroke=PAL["amber_s"], rx=4)
    s.text(133, 216, "cbk-arm.lib (imports app)", size=8.8, weight="bold")
    s.arrow(108, 170, 108, 192, stroke=PAL["green_s"], sw=1.4, marker="arr-green")
    s.arrow(158, 194, 158, 172, stroke=PAL["amber_s"], sw=1.4, marker="arr-amber")

    # Sub-box B: Unmarked libs (no PSRAM window!)
    s.box(242, 108, 190, 134, fill="#FFFFFF", stroke=PAL["blue_s"], rx=5)
    s.text(337, 126, "Unmarked Libs (No PSRAM)", size=9.6, weight="bold", fill=PAL["blue_s"])
    s.box(258, 136, 158, 34, fill=PAL["green_f"], stroke=PAL["green_s"], rx=4)
    s.text(337, 157, "sa-arm.elf / bigcpp", size=9.0, weight="bold")
    s.box(258, 194, 158, 36, fill=PAL["blue_f"], stroke=PAL["blue_s"], rx=4)
    s.text(337, 216, "shp, shq, bcsha/lz/math", size=8.6, weight="bold")
    s.arrow(337, 170, 337, 192, stroke=PAL["blue_s"], sw=1.4)

    s.box(40, 254, 392, 68, fill="#FFFFFF", stroke=PAL["border"], rx=4)
    s.lines(236, 288, [
        "No PSRAM 64 KB library windows exist -> FK_LIBUNIT is NOT used!",
        "cache_build() forces !unit_share[u] libraries into s.shared[q] = false:",
        "Code streams into FK_APP; globals live in 24 KB SRAM Cache Globals (0 traps!)."
    ], size=8.8, gap=1.35)

    # Right half: Single-Copy Global (FK_LIBSHARE)
    s.header_box(472, 66, 424, 268, 30, "2. Single-Copy Global Shared Unit (FK_LIBSHARE)", fill=PAL["teal_f"], stroke=PAL["teal_s"], hdr_fill=PAL["teal_s"], title_size=10.8)

    s.box(494, 112, 108, 34, fill=PAL["green_f"], stroke=PAL["green_s"], rx=5)
    s.text(548, 133, "cb-arm.elf", size=9.5, weight="bold")
    s.box(630, 112, 108, 34, fill=PAL["green_f"], stroke=PAL["green_s"], rx=5)
    s.text(684, 133, "shx-arm.elf", size=9.5, weight="bold")
    s.box(766, 112, 108, 34, fill=PAL["green_f"], stroke=PAL["green_s"], rx=5)
    s.text(820, 133, "sb-arm.elf", size=9.5, weight="bold")

    s.box(526, 174, 316, 62, fill="#FFFFFF", stroke=PAL["teal_s"], rx=6, sw=1.8)
    s.lines(684, 205, [
        "shc-arm.lib  /  cppsh-arm.lib  [ .unix_share ]",
        "THE ONLY single-copy multi-app unit without PSRAM!",
        "1 Flash copy globally | Fixed VA 0x61B01000+ (4 MB window)"
    ], size=9.2, first_bold=True, gap=1.36)
    s.arrow(548, 146, 610, 172, stroke=PAL["teal_s"], sw=1.6, marker="arr-teal")
    s.arrow(684, 146, 684, 172, stroke=PAL["teal_s"], sw=1.6, marker="arr-teal")
    s.arrow(820, 146, 758, 172, stroke=PAL["teal_s"], sw=1.6, marker="arr-teal")

    s.box(494, 250, 380, 72, fill="#FFFFFF", stroke=PAL["border"], rx=4)
    s.lines(684, 286, [
        "Requirements for FK_LIBSHARE (checked automatically by lib_scan):",
        "1. Every member of the unit (or cycle) carries .unix_share",
        "2. Zero imports from any app   3. All imported units are also .unix_share"
    ], size=8.9, first_bold=True, gap=1.36)

    # Bottom bar
    s.box(24, 352, 872, 70, fill=PAL["wash"], stroke=PAL["border"], rx=6, sw=1.2)
    s.text(460, 372, "Why This Matters on 4 MB Pico 2 & 16 MB WeAct", size=11, weight="bold", fill=PAL["ink"])
    s.lines(460, 400, [
        "• Unmarked libraries (shp, shq, bigcpp libs) run at full SRAM speed with zero Soft-MMU traps (globals in 24 KB SRAM cache region).",
        "• Marked .unix_share libraries (shc, cppsh) save Flash space in Pico 2's 1 MB store by keeping ONE code copy shared across all apps."
    ], size=9.4, gap=1.45)

    s.save("03_classification_graph.svg")


# ---------------------------------------------------------------------------
# Diagram 4: Streamed Linking & Flash Extent Layout (No-PSRAM)
# ---------------------------------------------------------------------------
def fig_04_flash_extent_and_stream():
    s = Svg(920, 495)
    s.text(460, 26, "Step 3: Streamed Linking (SCL Patch 0007) Without PSRAM & Extent Layout", size=14, weight="bold")
    s.text(460, 44, "Even a >300 KB app (huge-arm.elf) links straight from SPI0 microSD into Flash using only a 4 KB SRAM sector sink", size=10.2, fill=PAL["muted"])

    s.box(24, 62, 872, 152, fill=PAL["wash"], stroke=PAL["border"], rx=8, sw=1.3)
    s.text(460, 82, "unit_get() Streamed Relocation Pipeline (Zero PSRAM Buffer Needed)", size=11.5, weight="bold")

    pboxes = [
        (40, "1. Measure Pass", PAL["blue_f"], PAL["blue_s"],
         ["measure_split_set_no_init()", "Reads FK_LIBFILE via XIP", "Exact code_b, data_b, exidx", "Alloc share_va @ 0x61B01000+"]),
        (256, "2. Stream Code + Reloc", PAL["teal_f"], PAL["teal_s"],
         ["load_split_set_stream_no_init()", "Data staged in tmp_mem (SRAM)", "Streams 4 KB chunks -> sink", "Core 1 parked per sector"]),
        (472, "3. Stream Exports", PAL["purple_f"], PAL["purple_s"],
         ["{hash, addr, name_off} x N", "+ NUL-terminated names", "Streamed to next sector", "Zero full RAM table"]),
        (688, "4. Write Data & Commit", PAL["red_f"], PAL["red_s"],
         ["Write flash_obj_hdr (Sec 0)", "Write page-aligned data tmpl", "Commit alt dir copy LAST", "Power-cut atomic!"]),
    ]
    for i, (bx, bt, bf, bs, bl) in enumerate(pboxes):
        s.header_box(bx, 94, 192, 108, 25, bt, fill=bf, stroke=bs, hdr_fill=bs, title_size=9.8)
        s.lines(bx + 96, 160, bl, size=8.8, gap=1.38)
        if i < len(pboxes) - 1:
            s.arrow(bx + 193, 148, bx + 214, 148, stroke="#3B556E", sw=1.6)

    s.text(285, 240, "Anatomy of One FK_LIBSHARE Extent in Flash (Pico 2 / WeAct)", size=11.6, weight="bold")
    ey = 254
    sectors = [
        ("Offset 0x0000", "Sector 0 (4 KB)", "flash_obj_hdr",
         "magic='OBJ1', kind=FK_LIBSHARE(5), share_va=0x61B01000, share_bytes=4096, code_off, exports_off, data_off, libs[] (abs fixed VAs), exidx, CRC",
         PAL["amber_f"], PAL["amber_s"]),
        ("Offset 0x1000", "Code Sectors", "Relocated .text + .rodata + sorted .ARM.exidx",
         "Linked ONCE for this Flash XIP address (0x103xxxxx Pico 2 / 0x104xxxxx WeAct) & fixed share_va. Executed directly by ALL apps.",
         PAL["teal_f"], PAL["teal_s"]),
        ("Sector-aligned", "Export Sectors", "Streamed Export Table",
         "Array of {uint32 hash, uint32 resolved_addr, uint32 name_off} followed by symbol strings. Read directly via XIP by apps linking against this unit.",
         PAL["purple_f"], PAL["purple_s"]),
        ("Sector-aligned", "Template Sectors", "Page-Aligned Read-Only Initial Data Template",
         "Relocated .data + zeroed .bss + .init_array/.fini_array, padded to 4 KB multiple. Never modified in Flash; mapped Copy-on-Write per process.",
         PAL["blue_f"], PAL["blue_s"]),
    ]
    for off, tag, name, desc, f, st in sectors:
        s.box(24, ey, 536, 52, fill=f, stroke=st, rx=5, sw=1.3)
        s.text(34, ey + 18, off, size=8.8, anchor="start", mono=True, fill=PAL["muted"])
        s.text(34, ey + 36, tag, size=8.6, anchor="start", weight="bold", fill=st)
        s.text(136, ey + 18, name, size=10.2, anchor="start", weight="bold", fill=PAL["ink"])
        mid = len(desc) // 2
        sp = desc.find(" ", mid - 12)
        l1, l2 = desc[:sp], desc[sp + 1:]
        s.text(136, ey + 32, l1, size=8.5, anchor="start", fill=PAL["ink"])
        s.text(136, ey + 44, l2, size=8.5, anchor="start", fill=PAL["muted"])
        ey += 58

    rx = 584
    rw = 312
    s.header_box(rx, 248, rw, 230, 30, "Symbol Lookup Order (link_resolve)", fill=PAL["wash"], stroke=PAL["ink"], hdr_fill=PAL["ink"], title_size=10.5)
    ranks = [
        ("1", "__unix_sys", "FK_LIBSHARE -> fixed 0x61B00000\nApp-linked libs -> lib_hdr in 24 KB SRAM", PAL["teal_f"], PAL["teal_s"]),
        ("2", "OS / Guest Supervisor", "libm (native), malloc/free, C++ RT,\nµOS++ API, __errno, __unix_exit", PAL["blue_f"], PAL["blue_s"]),
        ("3", "Shared Units (Flash XIP)", "Search export tables of linked\nFK_LIBSHARE dependencies", PAL["purple_f"], PAL["purple_s"]),
        ("4", "App Group (App Last)", "App-linked .lib files, then the app\n(SCL patch 0006 ext_first = true)", PAL["green_f"], PAL["green_s"]),
    ]
    ry = 288
    for num, rt, rd, rf, rs in ranks:
        s.box(rx + 12, ry, rw - 24, 42, fill=rf, stroke=rs, rx=5, sw=1.1)
        s.pill(rx + 20, ry + 10, 22, 22, num, fill=rs, stroke=rs, text_fill="#FFFFFF", size=10)
        s.text(rx + 50, ry + 16, rt, size=9.6, anchor="start", weight="bold", fill=PAL["ink"])
        dlines = rd.split("\n")
        s.text(rx + 50, ry + 28, dlines[0], size=8.3, anchor="start", fill=PAL["muted"])
        s.text(rx + 50, ry + 38, dlines[1], size=8.3, anchor="start", fill=PAL["muted"])
        ry += 47

    s.save("04_flash_extent_and_stream.svg")


# ---------------------------------------------------------------------------
# Diagram 5: Centerpiece — Many Apps, ONE Single Library Copy (0x61B01000)
# ---------------------------------------------------------------------------
def fig_05_single_copy_multi_app():
    s = Svg(920, 578)
    s.text(460, 26, "How Many Apps Execute ONE Single Library Copy Without PSRAM", size=14.2, weight="bold")
    s.text(460, 44, "Real Pico 2 / WeAct scenario: cb-arm.elf (ASID 1) and shx-arm.elf (ASID 2) running concurrently on one shc-arm.lib", size=10.2, fill=PAL["muted"])

    s.header_box(160, 62, 600, 128, 30, "QSPI Flash XIP — ONE SINGLE COPY of shc-arm.lib (FK_LIBSHARE, slot = 0)", fill=PAL["teal_f"], stroke=PAL["teal_s"], hdr_fill=PAL["teal_s"], title_size=11.5)

    s.box(176, 102, 276, 76, fill="#FFFFFF", stroke=PAL["teal_s"], rx=5, sw=1.3)
    s.text(314, 120, "Shared Executable Code (XIP)", size=10.5, weight="bold", fill=PAL["teal_s"])
    s.text(314, 136, "shc_sum() / shc_bump() / shc_addr()", size=9.2, mono=True)
    s.text(314, 152, "Hardcoded load/store to 0x61B01000 (&s_base)", size=8.7, fill=PAL["ink"])
    s.text(314, 167, "Calls API via pointer at 0x61B00000 (__unix_sys)", size=8.5, fill=PAL["muted"])

    s.box(468, 102, 276, 76, fill="#FFFFFF", stroke=PAL["blue_s"], rx=5, sw=1.3)
    s.text(606, 120, "Read-Only Initial Data Template (4 KB)", size=10.5, weight="bold", fill=PAL["blue_s"])
    s.text(606, 138, "s_base = 7   (initial value in Flash)", size=9.5, mono=True, weight="bold", fill=PAL["blue_s"])
    s.text(606, 154, "Never modified! Used as CoW source", size=8.9, fill=PAL["ink"])
    s.text(606, 169, "when any process first touches 0x61B01000", size=8.6, fill=PAL["muted"])

    # Process A
    s.header_box(24, 248, 412, 164, 30, "Process A: cb-arm.elf  (ASID = 1, Native or Guest)", fill=PAL["green_f"], stroke=PAL["green_s"], hdr_fill=PAL["green_s"], title_size=10.8)
    s.box(38, 288, 180, 112, fill="#FFFFFF", stroke=PAL["green_s"], rx=5)
    s.text(128, 306, "App A Execution", size=9.8, weight="bold", fill=PAL["green_s"])
    s.lines(128, 352, [
        "1. Calls shc_sum(1, 2)",
        "2. CPU jumps to Flash XIP",
        "3. Reads VA 0x61B01000",
        "   -> MPU/PMP Data Trap!",
        "4. Reads s_base == 7"
    ], size=8.9, gap=1.38)

    s.box(228, 288, 194, 112, fill=PAL["purple_f"], stroke=PAL["purple_s"], rx=5)
    s.text(325, 306, "tlb_space_t (ASID 1, SRAM L2)", size=9.4, weight="bold", fill=PAL["purple_s"])
    s.box(238, 316, 174, 34, fill="#FFFFFF", stroke=PAL["purple_s"], rx=3)
    s.text(325, 330, "VA 0x61B00000 (ANON)", size=8.5, mono=True, weight="bold")
    s.text(325, 343, "-> Frame F4 (&g_unix_api)", size=8.3, fill=PAL["muted"])
    s.box(238, 358, 174, 34, fill="#FFFFFF", stroke=PAL["purple_s"], rx=3)
    s.text(325, 372, "VA 0x61B01000 (CoW)", size=8.5, mono=True, weight="bold")
    s.text(325, 385, "-> Frame F6 (clean copy)", size=8.3, fill=PAL["muted"])

    # Process B
    s.header_box(484, 248, 412, 164, 30, "Process B: shx-arm.elf  (ASID = 2, Concurrent!)", fill=PAL["amber_f"], stroke=PAL["amber_s"], hdr_fill=PAL["amber_s"], title_size=10.8)
    s.box(498, 288, 194, 112, fill=PAL["purple_f"], stroke=PAL["purple_s"], rx=5)
    s.text(595, 306, "tlb_space_t (ASID 2, SRAM L2)", size=9.4, weight="bold", fill=PAL["purple_s"])
    s.box(508, 316, 174, 34, fill="#FFFFFF", stroke=PAL["purple_s"], rx=3)
    s.text(595, 330, "VA 0x61B00000 (ANON)", size=8.5, mono=True, weight="bold")
    s.text(595, 343, "-> Frame F9 (&g_unix_api)", size=8.3, fill=PAL["muted"])
    s.box(508, 358, 174, 34, fill="#FFFFFF", stroke=PAL["purple_s"], rx=3)
    s.text(595, 372, "VA 0x61B01000 (DIRTY)", size=8.5, mono=True, weight="bold", fill=PAL["amber_s"])
    s.text(595, 385, "-> Frame F11 (CoW broken!)", size=8.3, fill=PAL["amber_s"])

    s.box(702, 288, 180, 112, fill="#FFFFFF", stroke=PAL["amber_s"], rx=5)
    s.text(792, 306, "App B Execution", size=9.8, weight="bold", fill=PAL["amber_s"])
    s.lines(792, 352, [
        "1. Calls shc_bump()",
        "2. CPU jumps to SAME Flash",
        "3. Writes VA 0x61B01000",
        "   -> Trap + CoW Break!",
        "4. s_base becomes 8"
    ], size=8.9, gap=1.38)

    s.path("M 128,248 C 128,208 242,216 266,181", stroke=PAL["teal_s"], sw=2.0, marker="arr-teal")
    s.text(122, 214, "Direct XIP Call", size=9, weight="bold", fill=PAL["teal_s"])
    s.path("M 792,248 C 792,202 415,212 362,181", stroke=PAL["teal_s"], sw=2.0, marker="arr-teal")
    s.text(780, 212, "Direct XIP Call (same code!)", size=9, weight="bold", fill=PAL["teal_s"])

    s.path("M 560,181 C 560,218 360,216 340,246", stroke=PAL["blue_s"], sw=1.5, dash="5 3", marker="arr")
    s.path("M 642,181 C 642,214 595,218 595,246", stroke=PAL["blue_s"], sw=1.5, dash="5 3", marker="arr")
    s.pill(352, 216, 224, 20, "Lazy CoW memcpy(4 KB) on first fault", fill=PAL["blue_f"], stroke=PAL["blue_s"], text_fill=PAL["blue_s"], size=8.4)

    # Bottom: SRAM Arena Frames
    s.header_box(24, 444, 872, 114, 28, "Physical SRAM Arena (56 ARM / 48 RISC-V 4 KB Frames) — Private Storage Per Process", fill=PAL["wash"], stroke=PAL["ink"], hdr_fill=PAL["ink"], title_size=10.8)

    frames = [
        (44, "SRAM Frame F4", "Process A __unix_sys", "0x2000xxxx = &g_unix_api", "Private API ptr (or guest)", PAL["green_f"], PAL["green_s"]),
        (254, "SRAM Frame F6", "Process A shc data", "s_base = 7  (unchanged!)", "Clean CoW copy of Flash", PAL["green_f"], PAL["green_s"]),
        (476, "SRAM Frame F9", "Process B __unix_sys", "0x2000xxxx = &g_unix_api", "Private API ptr (or guest)", PAL["amber_f"], PAL["amber_s"]),
        (686, "SRAM Frame F11", "Process B shc data", "s_base = 8  (private!)", "Dirty ANON -> SPI0 SD swap", PAL["amber_f"], PAL["amber_s"]),
    ]
    for fx, ft, fs1, fs2, fs3, ff, fst in frames:
        s.box(fx, 482, 190, 66, fill=ff, stroke=fst, rx=5, sw=1.4)
        s.text(fx + 95, 498, ft, size=9.6, weight="bold", fill=fst)
        s.text(fx + 95, 512, fs1, size=8.6, fill=PAL["ink"])
        s.text(fx + 95, 527, fs2, size=9.2, mono=True, weight="bold", fill=PAL["ink"])
        s.text(fx + 95, 541, fs3, size=8.2, fill=PAL["muted"])

    s.arrow(280, 400, 150, 480, stroke=PAL["green_s"], sw=1.6, marker="arr-green")
    s.arrow(350, 400, 349, 480, stroke=PAL["green_s"], sw=1.6, marker="arr-green")
    s.arrow(560, 400, 571, 480, stroke=PAL["amber_s"], sw=1.6, marker="arr-amber")
    s.arrow(630, 400, 781, 480, stroke=PAL["amber_s"], sw=1.6, marker="arr-amber")
    s.pill(428, 421, 64, 20, "ISOLATED", fill=PAL["red_s"], stroke=PAL["red_s"], text_fill="#FFFFFF", size=8.3)

    s.save("05_single_copy_multi_app.svg")


# ---------------------------------------------------------------------------
# Diagram 6: Soft-MMU Trap, ASID Soft-TLB & CoW Flow (No-PSRAM SRAM L2)
# ---------------------------------------------------------------------------
def fig_06_soft_mmu_trap_cow():
    s = Svg(920, 490)
    s.text(460, 26, "Inside the Soft-MMU (No PSRAM): Fixed-VA Trap & Copy-on-Write Flow", size=14, weight="bold")
    s.text(460, 44, "Hardware MPU/PMP traps 0x61Bxxxxx accesses; SRAM page tables translate per-ASID with optional SPI0 SD swap", size=10.2, fill=PAL["muted"])

    s.box(24, 68, 224, 72, fill=PAL["teal_f"], stroke=PAL["teal_s"], rx=6, sw=1.4)
    s.lines(136, 104, [
        "1. Shared XIP Code Executes",
        "ldr / str at VA 0x61B01000",
        "(or Core 1 guest -> RPC mailbox)"
    ], size=9.6, first_bold=True, gap=1.38)

    s.arrow(248, 104, 286, 104, stroke=PAL["teal_s"], sw=1.8, marker="arr-teal")

    s.box(288, 68, 252, 72, fill=PAL["red_f"], stroke=PAL["red_s"], rx=6, sw=1.4)
    s.lines(414, 104, [
        "2. Hardware Data Fault",
        "ARM MPU (AP=00, XN=1) -> MemManage",
        "RISC-V PMP (no R/W/X) -> mcause 5/7"
    ], size=9.4, first_bold=True, gap=1.38)

    s.arrow(540, 104, 578, 104, stroke=PAL["red_s"], sw=1.8, marker="arr-red")

    s.box(580, 68, 316, 72, fill=PAL["purple_f"], stroke=PAL["purple_s"], rx=6, sw=1.4)
    s.lines(738, 104, [
        "3. Soft-TLB Lookup (tlb_touch_l)",
        "32-entry 2-way cache keyed by (ASID, VPN)",
        "Check effective_tlb_prot (WRITE held back if CoW!)"
    ], size=9.3, first_bold=True, gap=1.38)

    s.arrow(810, 140, 810, 194, stroke=PAL["green_s"], sw=1.8, marker="arr-green")
    s.pill(748, 152, 124, 20, "HIT + PERM OK", fill=PAL["green_f"], stroke=PAL["green_s"], text_fill=PAL["green_s"], size=8.5)

    s.box(696, 196, 200, 118, fill=PAL["green_f"], stroke=PAL["green_s"], rx=6, sw=1.4)
    s.lines(796, 255, [
        "Fast Path (~2.1 µs)",
        "Set ACCESSED / DIRTY",
        "Decode instruction in",
        "tlb_emulate(_rv).c",
        "Read/write physical",
        "SRAM frame & return"
    ], size=9.3, first_bold=True, gap=1.32)

    s.path("M 660,140 V 164 H 320 V 194", stroke=PAL["amber_s"], sw=1.8, marker="arr-amber")
    s.pill(382, 154, 188, 20, "TLB MISS or WRITE on CoW", fill=PAL["amber_f"], stroke=PAL["amber_s"], text_fill=PAL["amber_s"], size=8.5)

    s.box(24, 196, 646, 276, fill=PAL["wash"], stroke=PAL["border"], rx=8, sw=1.3)
    s.text(347, 217, "Slow Path Inside tlb_touch_l() — SRAM Page Tables & Copy-on-Write Break", size=11, weight="bold")

    s.box(40, 232, 192, 110, fill=PAL["blue_f"], stroke=PAL["blue_s"], rx=5, sw=1.3)
    s.lines(136, 287, [
        "4. Walk Private Space",
        "Find VMA in SRAM table",
        "First touch? Take 2 KB",
        "L2 from 48-table SRAM pool:",
        "TLB_SRC_DIRECT +",
        "TLB_PTE_COW flag"
    ], size=9.0, first_bold=True, gap=1.32)

    s.arrow(232, 287, 258, 287, stroke="#3B556E", sw=1.6)

    s.box(260, 232, 202, 110, fill=PAL["teal_f"], stroke=PAL["teal_s"], rx=5, sw=1.3)
    s.lines(361, 287, [
        "5. Page-In to 4 KB Frame",
        "frame_alloc_l() from arena",
        "(clock evicts -> SPI0 SD)",
        "SRC_DIRECT: memcpy 4 KB",
        "  from Flash template!",
        "SRC_ANON: memset 0"
    ], size=9.0, first_bold=True, gap=1.32)

    s.arrow(462, 287, 488, 287, stroke="#3B556E", sw=1.6)

    s.box(490, 232, 166, 110, fill=PAL["amber_f"], stroke=PAL["amber_s"], rx=5, sw=1.3)
    s.lines(573, 287, [
        "6. First Write Break",
        "If write & PTE_COW:",
        "• Clear TLB_PTE_COW",
        "• src -> TLB_SRC_ANON",
        "• Set TLB_PTE_DIRTY",
        "• Refill TLB (R+W)"
    ], size=9.0, first_bold=True, gap=1.32)

    s.path("M 656,287 H 694", stroke=PAL["green_s"], sw=1.8, marker="arr-green")

    s.box(40, 360, 616, 98, fill="#FFFFFF", stroke=PAL["border"], rx=5, sw=1.2)
    s.text(348, 378, "Eviction Without PSRAM (Direct SRAM -> SPI0 microSD) & Clean Exit", size=10.2, weight="bold", fill=PAL["ink"])
    s.lines(348, 418, [
        "• Clean page (read-only, TLB_SRC_DIRECT): dropped on eviction (zero SD write; re-copied from Flash if needed).",
        "• Dirty page (written, TLB_SRC_ANON): evicted directly to SPI0 microSD Partition 2 (if present; else stays resident).",
        "• Process exit: tlb_space_destroy() frees private SRAM frames, SRAM L1/L2/VMA tables & SD swap; Flash stays intact."
    ], size=8.5, gap=1.44)

    s.box(696, 330, 200, 142, fill=PAL["purple_f"], stroke=PAL["purple_s"], rx=6, sw=1.3)
    s.text(796, 350, "Core 1 Guest Path", size=10.2, weight="bold", fill=PAL["purple_s"])
    s.lines(796, 408, [
        "arm_sup / rv_sup catches",
        "0x61Bxxxxx fault on Core 1,",
        "sends RV_RPC_VMEM_READ",
        "or WRITE via 1 KB mailbox",
        "(0x2007F000) to Core 0,",
        "which runs tlb_touch_l()."
    ], size=8.9, gap=1.34)

    s.save("06_soft_mmu_trap_cow.svg")


# ---------------------------------------------------------------------------
# Diagram 7: Complete 3-Space No-PSRAM Memory Map (Pico 2 vs WeAct, SRAM, VRAM)
# ---------------------------------------------------------------------------
def fig_07_memory_map_complete():
    s = Svg(920, 520)
    s.text(460, 26, "Complete No-PSRAM Memory Architecture: Pico 2 (4 MB) & WeAct (16 MB)", size=14, weight="bold")
    s.text(460, 44, "All page tables, cache globals, and swap bitmap live in 520 KB SRAM; no PSRAM chip is required", size=10.2, fill=PAL["muted"])

    def draw_col(x, w, title, sub, blocks, end_addr):
        s.text(x + w / 2, 74, title, size=11.0, weight="bold", fill=PAL["ink"])
        s.text(x + w / 2, 88, sub, size=8.5, fill=PAL["muted"])
        yy = 98
        for addr, bh, fill, stroke, lines in blocks:
            s.box(x, yy, w, bh, fill=fill, stroke=stroke, rx=3, sw=1.2)
            s.text(x + 6, yy + 12, addr, size=7.8, anchor="start", mono=True, fill=PAL["muted"])
            s.lines(x + w / 2, yy + bh / 2 + 5, lines, size=8.6, first_bold=True, gap=1.25)
            yy += bh + 3
        s.text(x + w / 2, yy + 10, end_addr, size=8.0, mono=True, fill=PAL["muted"])

    # Column 1: Pico 2 Flash (4 MB)
    draw_col(
        20, 206, "1a. Pico 2 Flash (4 MB)", "RP2350A (os_config.json)",
        [
            ("0x10000000", 122, PAL["blue_f"], PAL["blue_s"],
             ["OS Kernel (XIP)", "~1.0 - 1.3 MB", "(--all: 76 files seeded)"]),
            ("0x102F0000", 52, PAL["purple_f"], PAL["purple_s"],
             ["rv_sup_xip (64 KB)", "RV32 guest C++ RT (ARM root)"]),
            ("0x10300000", 52, PAL["amber_f"], PAL["amber_s"],
             ["Store Dir (2 x 16 KB)", "255 entries, power-cut safe"]),
            ("0x10308000", 128, PAL["teal_f"], PAL["teal_s"],
             ["1 MB App Store Extents", "• FK_LIBFILE (raw .lib)", "• FK_LIBSHARE (1 copy!)", "• FK_APP (app + unmarked)", "(flash_data_files = 0)"]),
            ("0x103FF000", 36, PAL["gray_f"], PAL["gray_s"],
             ["Scratch Sector (4 KB)"]),
        ],
        "0x10400000 (4 MB)",
    )

    # Column 2: WeAct Flash (16 MB)
    draw_col(
        244, 210, "1b. WeAct Flash (16 MB)", "RP2350B (weact-rp2350)",
        [
            ("0x10000000", 88, PAL["blue_f"], PAL["blue_s"],
             ["OS Kernel (XIP)", "~1.0 - 1.3 MB"]),
            ("0x102F0000", 48, PAL["purple_f"], PAL["purple_s"],
             ["rv_sup_xip (64 KB)", "RV32 guest C++ RT"]),
            ("0x10400000", 50, PAL["amber_f"], PAL["amber_s"],
             ["Store Dir (2 x 16 KB)", "255 entries, power-cut safe"]),
            ("0x10408000", 168, PAL["teal_f"], PAL["teal_s"],
             ["12 MB App Store Extents", "• FK_LIBFILE (raw .lib)", "• FK_LIBSHARE (1 copy!)", "• FK_APP (linked apps)", "• FK_DATA (flash put = ON!)", "(sys_flash_map / mmap_rw)"]),
            ("0x10FFF000", 36, PAL["gray_f"], PAL["gray_s"],
             ["Scratch Sector (4 KB)"]),
        ],
        "0x11000000 (16 MB)",
    )

    # Column 3: 520 KB SRAM (ZERO PSRAM!)
    draw_col(
        472, 206, "2. 520 KB SRAM (No PSRAM)", "Direct @ 0x20000000 (ARM)",
        [
            ("0x20000000", 48, PAL["blue_f"], PAL["blue_s"],
             ["Kernel .data + Hot Code", "MMU trap + flash writer"]),
            ("g_l2_sram", 56, PAL["purple_f"], PAL["purple_s"],
             ["SRAM Page Tables (96 KB)", "48 x 2 KB (L2 + L1 + VMAs)"]),
            ("s_sram", 104, PAL["green_f"], PAL["green_s"],
             ["Shared SRAM Arena (224 KB)", "56 ARM / 48 RV x 4 KB:", "• TLB Floor (64 KB min)", "• Proc Pool (160/128 KB)"]),
            ("s_sram_cdata", 48, PAL["teal_f"], PAL["teal_s"],
             ["Cache Globals (24 KB)", "Cached FK_APP .data/.bss"]),
            ("g_swap_bm", 50, PAL["red_f"], PAL["red_s"],
             ["Swap Bitmap (32 KB)", "Tracks 1 GB SPI0 SD swap"]),
            ("0x2007C000", 72, PAL["gray_f"], PAL["gray_s"],
             ["Heap + Core 1 Reserve", "rv_sup (8 K) / arm_sup (20 K)", "1 KB Mailbox @ 0x2007F000"]),
        ],
        "0x20082000 (520 KB)",
    )

    # Column 4: 32 MB Soft-MMU VRAM
    draw_col(
        696, 204, "3. Soft-MMU VRAM (32 MB)", "Virtual @ 0x60000000 (No-Exec)",
        [
            ("0x60000000", 164, PAL["wash"], PAL["border"],
             ["Auto mmap() Space (27 MB)", "Per-ASID private virtual data", "Big arrays, sys_vmalloc,", "sys_flash_mmap (WeAct)", "(allocator skips 0x61B00000+)"]),
            ("0x61B00000", 60, PAL["teal_f"], PAL["teal_s"],
             ["Fixed __unix_sys Page (4 KB)", "TLB_MAP_ANON | TLB_MAP_LIB", "Patched via tlb_write per proc"]),
            ("0x61B01000", 110, PAL["teal_f"], PAL["teal_s"],
             ["Fixed-VA Shared Lib Window", "4 MB - 4 KB (TLB_MAP_LIB)", "Each FK_LIBSHARE gets unique", "page-aligned share_va range;", "CoW from Flash template"]),
            ("0x61F00000", 56, PAL["amber_f"], PAL["amber_s"],
             ["Named Global SHM (1 MB)", "16 segments (ASID 0 global)"]),
        ],
        "0x62000000 (32 MB VA)",
    )

    s.save("07_memory_map_complete.svg")


# ---------------------------------------------------------------------------
# Diagram 8: One Source -> Pico 2/WeAct vs Native Linux
# ---------------------------------------------------------------------------
def fig_08_host_linux_portability():
    s = Svg(920, 400)
    s.text(460, 25, "One C/C++ Source Tree -> Pico 2 / WeAct (.elf / .lib) vs. Native Linux (bin / .so)", size=14, weight="bold")
    s.text(460, 43, "Every app and library compiles unmodified on host Linux using host/unix_host.h and standard gcc/g++ -fPIC -shared", size=10.2, fill=PAL["muted"])

    s.header_box(24, 74, 212, 296, 30, "Portable C/C++ Sources", fill=PAL["teal_f"], stroke=PAL["teal_s"], hdr_fill=PAL["teal_s"], title_size=10.8)
    s.box(38, 118, 184, 72, fill="#FFFFFF", stroke=PAL["teal_s"], rx=5)
    s.lines(130, 154, [
        "App Sources (shx.c, cb.c,",
        "  sa.cpp, bigcpp, huge...)",
        "#ifdef __linux__",
        "  #include \"unix_host.h\"",
        "#else  #include \"unix.h\""
    ], size=8.6, first_bold=True, gap=1.32)

    s.box(38, 204, 184, 76, fill="#FFFFFF", stroke=PAL["teal_s"], rx=5)
    s.lines(130, 242, [
        "Library Sources (shc.c,",
        "  shp.cpp, cbk.c, cppsh...)",
        "Same C/C++ API & checks;",
        ".unix_share marker stays",
        "(harmless on Linux!)"
    ], size=8.6, first_bold=True, gap=1.32)

    s.box(38, 294, 184, 62, fill=PAL["wash"], stroke=PAL["border"], rx=5)
    s.lines(130, 325, [
        "Target-only guards:",
        "UNIX_APP_NEEDS(...) -> empty",
        "0x61B00000 chk -> #ifndef"
    ], size=8.6, first_bold=True, gap=1.32)

    s.header_box(282, 68, 614, 138, 28, "Path A: Pico 2 / WeAct Target Build (xPack arm-none-eabi / riscv-none-elf)", fill=PAL["blue_f"], stroke=PAL["blue_s"], hdr_fill=PAL["blue_s"], title_size=10.5)
    rp_steps = [
        (296, 186, "1. Cross-Compile (-r)", ["-fno-pic -ffreestanding -r", "-T app_elf.ld (<=64 secs)", "objcopy --localize-symbols"]),
        (498, 186, "2. Artifacts on SPI0 SD", ["shx-arm.elf / shc-arm.lib", "shx-riscv.elf / shc-riscv.lib", "Unlinked relocatable ELFs"]),
        (700, 182, "3. Board Execution", ["Flash XIP streamed link", "FK_LIBSHARE @ 0x61B01000", "Soft-MMU CoW (no PSRAM)"]),
    ]
    for i, (rx, rw, rt, rl) in enumerate(rp_steps):
        s.box(rx, 106, rw, 88, fill="#FFFFFF", stroke=PAL["blue_s"], rx=5)
        s.text(rx + rw / 2, 124, rt, size=9.4, weight="bold", fill=PAL["blue_s"])
        s.lines(rx + rw / 2, 160, rl, size=8.6, gap=1.38)
        if i < 2:
            s.arrow(rx + rw + 1, 150, rx + rw + 15, 150, stroke=PAL["blue_s"], sw=1.5)

    s.header_box(282, 226, 614, 148, 28, "Path B: Native Linux Build (make -C tests/rp2350-unix-mixt/host test)", fill=PAL["green_f"], stroke=PAL["green_s"], hdr_fill=PAL["green_s"], title_size=10.5)
    lx_steps = [
        (296, 186, "1. Host gcc / g++", ["Libs: -fPIC -shared -> .so", "Apps: -Lbuild/host/lib", "-Wl,-rpath,... (-rdynamic cb)"]),
        (498, 186, "2. Linux Artifacts", ["build/host/bin/shx, cb, sa", "build/host/lib/libshc.so", "Standard ET_DYN + glibc"]),
        (700, 182, "3. Native Execution", ["Linux ld.so + HW MMU", "pthreads, /dev/shm, POSIX", "44/44 host gate in seconds!"]),
    ]
    for i, (rx, rw, rt, rl) in enumerate(lx_steps):
        s.box(rx, 264, rw, 96, fill="#FFFFFF", stroke=PAL["green_s"], rx=5)
        s.text(rx + rw / 2, 282, rt, size=9.4, weight="bold", fill=PAL["green_s"])
        s.lines(rx + rw / 2, 322, rl, size=8.6, gap=1.38)
        if i < 2:
            s.arrow(rx + rw + 1, 312, rx + rw + 15, 312, stroke=PAL["green_s"], sw=1.5, marker="arr-green")

    s.path("M 236,165 C 258,165 260,138 280,138", stroke=PAL["blue_s"], sw=1.8, marker="arr")
    s.path("M 236,270 C 258,270 260,300 280,300", stroke=PAL["green_s"], sw=1.8, marker="arr-green")

    s.save("08_host_linux_portability.svg")


if __name__ == "__main__":
    fig_01_big_picture()
    fig_02_sd_to_flash()
    fig_03_classification_graph()
    fig_04_flash_extent_and_stream()
    fig_05_single_copy_multi_app()
    fig_06_soft_mmu_trap_cow()
    fig_07_memory_map_complete()
    fig_08_host_linux_portability()
    print(f"Generated 8 no-PSRAM SVG figures in {OUT}")
