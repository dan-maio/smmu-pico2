#!/usr/bin/env python3
import pathlib, textwrap, html

W, H = 3000, 2460
OUT = pathlib.Path(__file__).resolve().parent

C = {
    'ink': '#1f2937', 'body': '#374151', 'muted': '#555555', 'line': '#64748b',
    'blue_f': '#dbe9f6', 'blue_s': '#4a78a8',
    'org_f':  '#fbe5cc', 'org_s':  '#c07a24',
    'grn_f':  '#dff0d8', 'grn_s':  '#4f8a3c',
    'pur_f':  '#e8dff5', 'pur_s':  '#7a5aa8',
    'red_f':  '#f6dede', 'red_s':  '#a84a4a',
    'yel_f':  '#fff6c8', 'yel_s':  '#b39400',
    'gry_f':  '#f4f4f4', 'gry_s':  '#9a9a9a',
}

def esc(s):
    return html.escape(str(s), quote=True)

class Svg:
    def __init__(self):
        self.g = []
    def raw(self, s): self.g.append(s)
    def rect(self, x, y, w, h, fill, stroke, rx=12, sw=2.5, dash=None):
        da = f' stroke-dasharray="{dash}"' if dash else ''
        self.raw(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{da}/>')
    def text(self, x, y, s, size=20, weight='normal', fill=None, anchor='start', mono=False):
        fill = fill or C['ink']
        fam = 'DejaVu Sans Mono, monospace' if mono else 'DejaVu Sans, Helvetica, Arial, sans-serif'
        self.raw(f'<text x="{x:.1f}" y="{y:.1f}" font-family="{fam}" font-size="{size}" font-weight="{weight}" fill="{fill}" text-anchor="{anchor}">{esc(s)}</text>')
    def line(self, x1, y1, x2, y2, color=None, sw=4, arrow=False, dash=None):
        color = color or C['line']
        da = f' stroke-dasharray="{dash}"' if dash else ''
        ar = ' marker-end="url(#arrow)"' if arrow else ''
        self.raw(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{color}" stroke-width="{sw}" stroke-linecap="round"{da}{ar}/>')
    def path(self, d, color=None, sw=4, arrow=True, dash=None):
        color = color or C['line']
        da = f' stroke-dasharray="{dash}"' if dash else ''
        ar = ' marker-end="url(#arrow)"' if arrow else ''
        self.raw(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{sw}" stroke-linecap="round" stroke-linejoin="round"{da}{ar}/>')
    def box(self, x, y, w, h, title, paras, fill, stroke, title_size=23, body_size=18.5, dash=None):
        self.rect(x, y, w, h, fill, stroke, dash=dash)
        pad = 20
        self.text(x + pad, y + 33, title, title_size, 'bold', C['ink'])
        # body wrap: try to fit within box height
        chars = max(12, int((w - 2 * pad) / (body_size * 0.515)))
        lines = []
        for para in paras:
            wrapped = textwrap.wrap(para, width=chars, break_long_words=False, break_on_hyphens=False)
            lines.extend(wrapped if wrapped else [''])
        lh = body_size * 1.34
        max_lines = max(1, int((h - 48) / lh))
        if len(lines) > max_lines:
            print('OVERFLOW box', title, len(lines), '>', max_lines)
            lines = lines[:max_lines]
            lines[-1] = lines[-1].rstrip('. ') + '…'
        yy = y + 61
        for ln in lines:
            self.text(x + pad, yy, ln, body_size, 'normal', C['body'])
            yy += lh
    def badge(self, x, y, w, h, label, fill, stroke, size=23):
        self.rect(x, y - 32, w, 38, fill, stroke, rx=19, sw=2)
        self.text(x + w/2, y - 5, label, size, 'bold', C['ink'], anchor='middle')
    def memory(self, x, y, w, h, title, items):
        self.rect(x, y, w, h, '#ffffff', '#64748b', rx=12)
        self.text(x + 20, y + 35, title, 23, 'bold')
        yy = y + 55
        # fixed row heights distributed
        avail = h - 70
        row_h = avail / len(items)
        for (label, body, fill, stroke) in items:
            self.rect(x + 16, yy, w - 32, row_h - 10, fill, stroke, rx=9, sw=1.6)
            self.text(x + 28, yy + 25, label, 17.5, 'bold')
            chars = max(16, int((w - 56) / (16.8 * 0.515)))
            lines = textwrap.wrap(body, width=chars, break_long_words=False, break_on_hyphens=False)
            lh = 16.8 * 1.28
            maxl = max(1, int((row_h - 36) / lh))
            if len(lines) > maxl: print('OVERFLOW mem', label, len(lines), '>', maxl)
            lines = lines[:maxl]
            yb = yy + 46
            for l in lines:
                self.text(x + 28, yb, l, 16.8, 'normal', C['body'])
                yb += lh
            yy += row_h
    def save(self, p):
        head = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">
<defs>
  <marker id="arrow" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
    <path d="M 0 0 L 10 5 L 0 10 z" fill="{C['line']}"/>
  </marker>
</defs>
<rect width="{W}" height="{H}" fill="#f8fafc"/>
'''
        p.write_text(head + '\n'.join(self.g) + '\n</svg>\n')

s = Svg()
# Title
s.text(60, 58, 'RP2350-UnixMixt — loading, linking shared libraries, and running an app', 37, 'bold')
s.text(60, 99, 'One exec of APP.ELF: both no-PSRAM profiles stream app/library code into the flash app store (XIP), keep globals in a 24 KB SRAM cache and take heap/stack from the SRAM pool; upstream PSRAM is shown for reference.', 19, 'normal', C['muted'])

# Common top band
common = [
    (50,  '1 · exec APP.ELF', [
        'Shell command or spawn: choose a free process slot, read APP.ELF from FAT32 SD card, build argc/argv.',
    ], C['blue_f'], C['blue_s']),
    (770, '2 · Discover shared libraries', [
        'Collect undefined symbols (OS/supervisor first). Scan card *-arm.lib/*-riscv.lib; closure ≤15 libs. Ordinary libs link with app in FK_APP; .unix_share units become global FK_LIBSHARE.',
    ], C['yel_f'], C['yel_s']),
    (1490, '3 · SCL link (scl::reloc)', [
        'Resolve every import by name (OS / supervisor, libraries, app last). Place sections in the chosen arenas, apply relocations, zero .bss, sort .ARM.exidx; record app_entry, .init/.fini arrays and __unix_sys.',
    ], C['grn_f'], C['grn_s']),
    (2210, '4 · Launch and run', [
        'Native: µOS++ SMP thread on the root ISA. Guest: Core 1 switches ISA (rv_sup / arm_sup) and proxies syscalls to Core 0. Libraries’ constructors dependency-first → app constructors → app_entry/main → destructors in reverse.',
    ], C['pur_f'], C['pur_s']),
]
for x, title, paras, f, st in common:
    s.box(x, 135, 690, 175, title, paras, f, st, title_size=23, body_size=19)
for i in range(3):
    x1 = [50, 770, 1490][i] + 690
    s.line(x1 + 3, 222, x1 + 27, 222, sw=4.5, arrow=True)

# bus from common band to the three column headers
s.line(520, 322, 2470, 322, sw=4)
s.line(1835, 312, 1835, 322, sw=4)
for cx in (520, 1490, 2470):
    s.line(cx, 322, cx, 338, sw=4, arrow=True)

# Column headers
s.rect(45, 350, 950, 78, C['org_f'], C['org_s'], rx=12)
s.text(520, 400, 'WITH PSRAM — upstream PSRAM board (reference)', 26, 'bold', anchor='middle')
s.text(520, 425, '8 MB PSRAM, 16 MB flash; 256 MB window / PSRAM L2 pool; PSRAM swap tier', 16.5, 'normal', C['muted'], anchor='middle')

s.rect(1040, 350, 900, 78, C['grn_f'], C['grn_s'], rx=12)
s.text(1490, 400, 'WITHOUT PSRAM — Pico 2 (default, streamed cache)', 26, 'bold', anchor='middle')
s.text(1490, 425, '4 MB flash; 1 MB app store at 0x10300000; cache ON, data files OFF; pools 160/128 KB', 16.5, 'normal', C['muted'], anchor='middle')

s.rect(1985, 350, 970, 78, C['pur_f'], C['pur_s'], rx=12)
s.text(2470, 400, 'WITHOUT PSRAM — WeAct RP2350B (streamed cache + data files)', 25, 'bold', anchor='middle')
s.text(2470, 425, '16 MB flash; 12 MB app store at 0x10400000; cache ON; data files ON; pools 160/120 KB', 16.5, 'normal', C['muted'], anchor='middle')

# Column A: WITH PSRAM
ax, aw = 70, 900
s.box(ax, 455, aw, 150, 'A1 · Read app into PSRAM app area',
      ['Read APP.ELF into the largest free gap of the 512 KB PSRAM app area (0x11080000–0x110FFFFF). The file sits at the top of the gap; module sets below it; app code is placed from the gap start.'],
      C['org_f'], C['org_s'])
s.box(ax, 635, aw, 175, 'A2 · Shared libraries in flash + PSRAM window',
      ['Raw .lib files are cached in flash as FK_LIBFILE. Shared libraries are linked per slot as FK_LIBUNIT: code + export table + unwind table in the flash app store, globals in the slot’s PSRAM library window (0x11100000 + slot × 64 KB).'],
      C['red_f'], C['red_s'])
s.box(ax, 840, aw, 190, 'A3 · Link app + per-app libraries',
      ['scl::reloc load_split_no_init / load_split_set_no_init: per-app libraries follow the app in the PSRAM app code arena; app code runs from PSRAM (or from a flash FK_APP extent on a cache hit). lib_hdr_t + app/library globals go to a PSRAM cache-data block; __unix_sys is set.'],
      C['grn_f'], C['grn_s'])
s.box(ax, 1060, aw, 145, 'A4 · Allocate SRAM pool block',
      ['Take one block from the SRAM process pool for the heap + main stack (160 KB ARM / 128 KB RISC-V). A second-thread stack is taken later from the pool at thread_create.'],
      C['blue_f'], C['blue_s'])
s.box(ax, 1235, aw, 165, 'A5 · Run app + libraries',
      ['Native app: runs in its µOS++ thread on either core. Guest app: Core 1 switches ISA and rv_sup / arm_sup runs it, forwarding syscalls to Core 0. Constructors: libraries dependency-first, then app; then app_entry → main.'],
      C['pur_f'], C['pur_s'])
s.box(ax, 1430, aw, 145, 'A6 · Exit and cache reuse',
      ['Run app destructors, then library destructors in reverse. Free the SRAM pool block and process address space; the flash cache entry, PSRAM globals block and PSRAM library windows stay reserved for reuse.'],
      C['grn_f'], C['grn_s'])
# arrows A
for y1, y2 in [(605,635),(810,840),(1030,1060),(1205,1235),(1400,1430)]:
    s.line(ax+aw/2, y1+2, ax+aw/2, y2-3, arrow=True)

s.memory(ax, 1600, aw, 320, 'Where things live — WITH PSRAM (upstream)', [
    ('FLASH APP STORE', 'FK_LIBFILE: raw .lib copies · FK_LIBUNIT: shared library code + exports + unwind · FK_APP: cached app code', C['red_f'], C['red_s']),
    ('PSRAM', 'app code area · cached app globals blocks · slot library windows · ARM app heap area · swap tier (5.5 / 6.5 MB)', C['org_f'], C['org_s']),
    ('SRAM', 'process pool block: heap + main stack (+ thread stacks) · upstream L2 tables in PSRAM; no-PSRAM profiles keep 48 x 2 KB tables in SRAM', C['blue_f'], C['blue_s']),
])

# Column B: WITHOUT PSRAM Pico 2 (streamed flash cache)
bx, bw = 1065, 850
s.box(bx, 455, bw, 130, 'B1 · Cache lookup (flash_app_cache = 1)',
      ['Key: file name + size + CRC32 + ISA + OS build id + CRCs/sizes of the app’s .lib files. Entry must not already be running; its block in the 24 KB SRAM cache globals region must be reserved. First exec on a blank store is a miss.'],
      C['blue_f'], C['blue_s'], body_size=17.5)
# hit / miss boxes side by side
hx, hw = bx, 405
mx, mw = bx + 430, 420
s.box(hx, 625, hw, 220, 'B2a · HIT — run existing entry',
      ['The FK_APP extent is valid and current: code and initial globals are already in the 1 MB app store. No linking and no .lib file loading are needed. Works across reboots while build id and card files are unchanged.'],
      C['grn_f'], C['grn_s'], body_size=17.0)
s.box(mx, 625, mw, 220, 'B2b · MISS — build cache entry',
      ['Read APP.ELF into a small pool workspace; lib_scan reads/caches needed .lib files into the app store as FK_LIBFILE. Link app + needed libraries (ordinary libs with the app; .unix_share libs as global FK_LIBSHARE) into a flash extent; globals block in the 24 KB SRAM cache region.'],
      C['yel_f'], C['yel_s'], body_size=16.6)
s.line(bx+bw/2, 595, bx+bw/2, 610, sw=4)
s.line(hx+hw/2, 610, mx+mw/2, 610, sw=4)
s.line(hx+hw/2, 610, hx+hw/2, 623, sw=4, arrow=True)
s.line(mx+mw/2, 610, mx+mw/2, 623, sw=4, arrow=True)
s.text(bx+bw/2-85, 606, 'HIT', 16, 'bold', C['grn_s'], anchor='middle')
s.text(bx+bw/2+85, 606, 'MISS', 16, 'bold', C['org_s'], anchor='middle')

s.box(bx, 875, bw, 145, 'B3 · Write FK_APP extent to the 1 MB app store',
      ['At 0x10300000–0x103FFFFF: header + linked code + initial globals image; raw .lib files are FK_LIBFILE extents and marked self-contained shared libs are global FK_LIBSHARE extents. Record directory entry, reserve its SRAM cache globals block. Data files disabled.'],
      C['red_f'], C['red_s'], body_size=17.2)
s.line(hx+hw/2, 845, hx+hw/2, 860, sw=4)
s.line(mx+mw/2, 845, mx+mw/2, 860, sw=4)
s.line(hx+hw/2, 860, mx+mw/2, 860, sw=4)
s.line(bx+bw/2, 860, bx+bw/2, 873, sw=4, arrow=True)

s.box(bx, 1050, bw, 160, 'B4 · Prepare globals and SRAM pool',
      ['HIT: copy the initial globals image from the flash extent into the entry’s reserved 24 KB SRAM cache block; zero .bss. MISS: globals are already in that block. Allocate the process’s heap block and main stack block from the SRAM pool (160 KB ARM / 128 KB RISC-V on pico2).'],
      C['blue_f'], C['blue_s'], body_size=17.5)
s.box(bx, 1240, bw, 155, 'B5 · Run code in place from flash (XIP)',
      ['Code executes directly from its flash extent; writable globals are in the 24 KB SRAM cache block; heap/main stack are in the SRAM pool. Native: µOS++ thread. Guest: Core 1 switches ISA (rv_sup / arm_sup). Constructors libraries→app, then app_entry/main.'],
      C['pur_f'], C['pur_s'], body_size=17.5)
s.box(bx, 1425, bw, 150, 'B6 · Exit and persistence',
      ['Free the process’s heap/stack blocks; cache entry and its SRAM globals block stay reserved for reuse until evicted (oldest / flash clear) or the file/build changes. Next exec is a hit, even after reset or power cycle.'],
      C['grn_f'], C['grn_s'], body_size=17.5)
for y1, y2 in [(1020,1050),(1210,1240),(1395,1425)]:
    s.line(bx+bw/2, y1+2, bx+bw/2, y2-3, arrow=True)

# fallback note under B
s.rect(bx, 1605, bw, 88, C['yel_f'], C['yel_s'], rx=10, sw=2, dash='7 5')
s.text(bx+18, 1635, 'Fallback / UNIX_CODE_IN_SRAM / cache build failure → full-SRAM loader: app + libs +', 16.8, 'bold')
s.text(bx+18, 1665, 'globals + first heap share one pool block (main stack separate). Only 1 MB store; no flash put data files.', 16.8, 'normal', C['body'])

s.memory(bx, 1710, bw, 230, 'Where things live — Pico 2 streamed cache', [
    ('FLASH 1 MB APP STORE', 'FK_APP: linked app + libraries code (XIP) + initial globals · FK_LIBFILE raw .lib copies · FK_LIBSHARE global fixed-VA units · data files disabled', C['red_f'], C['red_s']),
    ('SRAM CACHE + POOL', '24 KB cache globals: cached app/library globals + lib_hdr_t · SRAM pool 160/128 KB: heap + main stack (+ thread stacks); fallback uses full pool block', C['grn_f'], C['grn_s']),
])

# Column C: WITHOUT PSRAM WeAct flash cache
cx, cw = 2010, 920
# decision
s.box(cx, 455, cw, 130, 'C1 · Cache lookup (flash_app_cache = 1)',
      ['Key: file name + size + CRC32 + ISA + OS build id + CRCs/sizes of the app’s .lib files. Entry must not already be running; its 24 KB SRAM globals block must be reserved. On a blank store the first exec is a miss.'],
      C['blue_f'], C['blue_s'], body_size=17.5)
# hit / miss boxes
hx, hw = cx, 430
mx, mw = cx + 460, 460
s.box(hx, 615, hw, 210, 'C2a · HIT — run existing entry',
      ['The FK_APP extent is valid and current: code and initial globals are already in flash. No linking and no .lib file loading are needed. This works across reboots as long as the build id and card files are unchanged.'],
      C['grn_f'], C['grn_s'], body_size=17.5)
s.box(mx, 615, mw, 210, 'C2b · MISS — build cache entry',
      ['Read APP.ELF into a small pool workspace; lib_scan reads/caches needed .lib files into the app store as FK_LIBFILE. Link app + ordinary libraries into its flash FK_APP extent (streamed, no full code buffer); marked .unix_share units become global FK_LIBSHARE; globals go in the 24 KB SRAM cache region.'],
      C['yel_f'], C['yel_s'], body_size=17.2)
# arrow decision -> hit/miss
s.line(cx+cw/2, 585, cx+cw/2, 600, sw=4)
s.line(hx+hw/2, 600, mx+mw/2, 600, sw=4)
s.line(hx+hw/2, 600, hx+hw/2, 613, sw=4, arrow=True)
s.line(mx+mw/2, 600, mx+mw/2, 613, sw=4, arrow=True)
s.text(cx+cw/2-85, 596, 'HIT', 16, 'bold', C['grn_s'], anchor='middle')
s.text(cx+cw/2+85, 596, 'MISS', 16, 'bold', C['org_s'], anchor='middle')

s.box(cx, 860, cw, 145, 'C3 · Write FK_APP extent to the 12 MB app store',
      ['At 0x10400000–0x10FFFFFF: header + linked code + initial globals image. Add directory entry recording app key and library file list; reserve its block in the 24 KB SRAM cache globals region. On a hit this step is skipped.'],
      C['red_f'], C['red_s'], body_size=18)
# arrows hit/miss down to C3
s.line(hx+hw/2, 825, hx+hw/2, 842, sw=4)
s.line(mx+mw/2, 825, mx+mw/2, 842, sw=4)
s.line(hx+hw/2, 842, mx+mw/2, 842, sw=4)
s.line(cx+cw/2, 842, cx+cw/2, 858, sw=4, arrow=True)

s.box(cx, 1040, cw, 160, 'C4 · Prepare globals and SRAM pool',
      ['HIT: copy the initial globals image from the flash extent into the entry’s reserved 24 KB SRAM cache block; zero .bss. MISS: globals are already in that block. Allocate the process’s heap block and main stack block from the SRAM pool (160 KB ARM / 120 KB RISC-V).'],
      C['blue_f'], C['blue_s'], body_size=18)
s.box(cx, 1235, cw, 155, 'C5 · Run code in place from flash (XIP)',
      ['Code executes directly from its flash extent; writable globals are in the SRAM cache block; heap/stack are in the SRAM pool block. Native: µOS++ thread. Guest: Core 1 switches ISA (rv_sup / arm_sup). Constructors libraries→app, then app_entry/main.'],
      C['pur_f'], C['pur_s'], body_size=18)
s.box(cx, 1425, cw, 150, 'C6 · Exit and persistence',
      ['Free the process’s heap/stack block; cache entry and its SRAM globals block stay reserved for reuse until evicted (oldest / flash clear) or the file/build changes. The next exec of the same app is a hit, even after a reset or power cycle.'],
      C['grn_f'], C['grn_s'], body_size=18)
for y1, y2 in [(1005,1040),(1200,1235),(1390,1425)]:
    s.line(cx+cw/2, y1+2, cx+cw/2, y2-3, arrow=True)

# Fallback + data file note
s.rect(cx, 1605, cw, 88, C['yel_f'], C['yel_s'], rx=10, sw=2, dash='7 5')
s.text(cx+18, 1635, 'Fallback: UNIX_CODE_IN_SRAM, flash_app_cache=0, or no cache/global/pool room → full-SRAM loader (same on both profiles).', 17.0, 'bold')
s.text(cx+18, 1665, 'Data files (WeAct only): flash put FILE streams 4 KB chunks into the 12 MB store; apps use sys_flash_map (XIP) or sys_flash_mmap / _rw (VRAM view).', 16.8, 'normal', C['body'])

s.memory(cx, 1710, cw, 230, 'Where things live — WITHOUT PSRAM / WeAct flash cache', [
    ('FLASH APP STORE (12 MB)', 'FK_APP extent: linked app + all needed library code (XIP) + initial globals · FK_LIBFILE raw .lib copies · data files', C['red_f'], C['red_s']),
    ('SRAM CACHE + POOL', '24 KB cache globals: cached app + library globals, lib_hdr_t · SRAM pool: heap + main stack (+ thread stacks); uncached apps use full block', C['grn_f'], C['grn_s']),
])

# Runtime band: VRAM + Soft-TLB / SMMU (common to all profiles, during execution)
s.line(45, 1958, W-45, 1958, color='#cbd5e1', sw=2)
s.text(60, 2005, 'RUNTIME (every app, every profile): VRAM accesses, Soft-TLB / SMMU, page tables and backing storage', 29, 'bold')
s.text(60, 2032, 'After launch, every load/store/FPU/AMO to 0x60000000-0x61FFFFFF traps; libtlb_smmu translates, emulates the access and advances PC. Code can never execute from VRAM.', 17.5, 'normal', C['muted'])
rb_y, rb_h, rb_w, rb_gap = 2055, 350, 560, 22
rb_x0 = 56
runtime_boxes = [
    ('1 · VRAM window', C['blue_f'], C['blue_s'], [
        '0x60000000–0x61FFFFFF: 32 MB window on no-PSRAM profiles (256 MB when upstream PSRAM L2 pool is used).',
        '27 MB general private per ASID + 4 MB fixed shared-VA window 0x61B00000–0x61EFFFFF + 1 MB global SHM at 0x61F00000–0x61FFFFFF (ASID 0).',
        'Used by mmap(), sys_vmalloc, malloc/new >= 8 KB, .vram_bss; guard page after each allocation; code cannot execute from VRAM.',
    ]),
    ('2 · Hardware trap', C['org_f'], C['org_s'], [
        'ARM Cortex-M33: two overlapping ARMv8-M MPU regions cover the VRAM window; any access raises a MemManage fault (load/store/FPU/ldrex/strex decoded by tlb_fault_m33.S).',
        'RISC-V Hazard3: two locked M-mode NAPOT PMP entries mark the window No-Access; access raises load/store access fault (mcause 5/7).',
        'Both cores trap independently; the fault handler finds the current thread’s tlb_space_t (ASID).',
    ]),
    ('3 · Trap handler + Soft-TLB (SMMU)', C['yel_f'], C['yel_s'], [
        'Decode the faulting Thumb-2 or RV32 instruction; compute VA, access size/type and operation (load/store/AMO/FPU).',
        'Per-core 32-entry, 2-way set-associative Software TLB tagged (ASID, VPN); hit ≈2.1 µs: emulate, advance PC, return.',
        'Miss: walk L1 directory -> L2 table (lazy allocation); translation mutations hold RP2350 SIO spinlock 31 and clear both cores’ Soft-TLBs directly — no IPI.',
    ]),
    ('4 · Page tables: L1 -> L2', C['grn_f'], C['grn_s'], [
        'Each space takes an L1 table on demand (256 entries, 1.5 KB payload in a 2 KB table, one per 1 MB); address split: L1 index (5 bits for 32 MB) + L2 index (8 bits) + 12-bit page offset.',
        'No PSRAM: 48 × 2 KB SRAM tables (96 KB, g_l2_sram): 32 cover the 32 MB window (1 MB per L2), rest hold L1/VMA tables; allocated lazily on first touch.',
        'With PSRAM: 256 × 2 KB L2 tables (512 KB) live in PSRAM, covering 256 MB. L2 entries map 4 KB frames with present/dirty/accessed bits; Clock-LRU picks victims.',
    ]),
    ('5 · Frames + swap + emulate/return', C['pur_f'], C['pur_s'], [
        'No PSRAM: shared SRAM arena 224/192 KB pico2 (224/184 WeAct), 40/32 or 40/30 frames when idle, floor 64 KB (16 frames); dirty victim -> raw SD Partition 2 over SPI0 @12 MHz.',
        'With PSRAM: 128 KB SRAM frames (32) + PSRAM fast swap tier (5.5/6.5 MB) + SD fallback; PSRAM-backed page copy via QMI DMA.',
        'Fill frame from swap / flash direct source / zero page; update PTE, insert Soft-TLB entry, emulate exact access, advance PC and return to the app (native or Core 1 guest).',
    ]),
]
for i, (title, fill, stroke, lines) in enumerate(runtime_boxes):
    x = rb_x0 + i * (rb_w + rb_gap)
    s.rect(x, rb_y, rb_w, rb_h, fill, stroke, rx=12)
    s.text(x + 20, rb_y + 36, title, 20, 'bold')
    chars = int((rb_w - 40) / (16.3 * 0.515))
    lines_wrapped = []
    for para in lines:
        lines_wrapped.extend(textwrap.wrap(para, width=chars, break_long_words=False, break_on_hyphens=False))
        lines_wrapped.append('')
    yy = rb_y + 66
    for ln in lines_wrapped[:-1]:
        if ln == '':
            yy += 8
            continue
        s.text(x + 20, yy, ln, 16.3, 'normal', C['body'])
        yy += 21.5
for i in range(len(runtime_boxes) - 1):
    x1 = rb_x0 + i * (rb_w + rb_gap) + rb_w
    s.line(x1 + 2, rb_y + rb_h/2, x1 + rb_gap - 2, rb_y + rb_h/2, sw=4.5, arrow=True)

s.save(OUT / 'app-load-link-run-workflow.svg')
print('wrote', OUT / 'app-load-link-run-workflow.svg')

