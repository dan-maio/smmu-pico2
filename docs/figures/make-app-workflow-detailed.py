#!/usr/bin/env python3
import pathlib, textwrap, html, re

HERE = pathlib.Path(__file__).resolve().parent if '__file__' in globals() else pathlib.Path('/home/dan/Downloads/PICO2/mmu-pico2/docs/figures')
GLOBAL_SVG = HERE / 'app-load-link-run-workflow.svg'
OUT = HERE / 'app-load-link-run-workflow-detailed.svg'
W = 3000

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
BG = '#f8fafc'

def esc(s): return html.escape(str(s), quote=True)

class Svg:
    def __init__(self): self.g = []
    def raw(self, s): self.g.append(s)
    def rect(self, x, y, w, h, fill, stroke, rx=12, sw=2.5, dash=None):
        da = f' stroke-dasharray="{dash}"' if dash else ''
        self.raw(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{da}/>')
    def text(self, x, y, s, size=18, weight='normal', fill=None, anchor='start', mono=False):
        fill = fill or C['ink']
        fam = 'DejaVu Sans Mono, monospace' if mono else 'DejaVu Sans, Helvetica, Arial, sans-serif'
        self.raw(f'<text x="{x:.1f}" y="{y:.1f}" font-family="{fam}" font-size="{size}" font-weight="{weight}" fill="{fill}" text-anchor="{anchor}">{esc(s)}</text>')
    def line(self, x1, y1, x2, y2, color=None, sw=3, dash=None):
        color = color or C['line']
        da = f' stroke-dasharray="{dash}"' if dash else ''
        self.raw(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{color}" stroke-width="{sw}" stroke-linecap="round"{da}/>')

def layout_card(w, title, items, title_size=22.5, body_size=16.7):
    pad = 22
    chars = max(14, int((w - 2*pad) / (body_size * 0.515)))
    mono_chars = max(14, int((w - 2*pad - 24) / (14.6 * 0.60)))
    lh = body_size * 1.32
    mlh = 14.6 * 1.38
    flow = []
    y = 46.0
    # title wrapped (usually one line)
    tchars = max(14, int((w - 2*pad) / (title_size * 0.56)))
    tl = textwrap.wrap(title, width=tchars, break_long_words=False, break_on_hyphens=False)
    for t in tl:
        flow.append(('title', y, t))
        y += title_size * 1.28
    y += 8
    for item in items:
        kind, text = item
        if kind == 'b':
            wrapped = textwrap.wrap(text, width=chars-2, break_long_words=False, break_on_hyphens=False)
            if not wrapped: wrapped = ['']
            for i, l in enumerate(wrapped):
                flow.append(('b1' if i == 0 else 'b2', y, l))
                y += lh
            y += 4
        elif kind == 'm':
            wrapped = textwrap.wrap(text, width=mono_chars, break_long_words=False, break_on_hyphens=False)
            if not wrapped: wrapped = ['']
            for l in wrapped:
                flow.append(('m', y, l))
                y += mlh
            y += 5
        elif kind == 'h':
            wrapped = textwrap.wrap(text, width=chars, break_long_words=False, break_on_hyphens=False)
            for l in wrapped:
                flow.append(('h', y, l))
                y += lh
            y += 3
    h = y + 16
    return h, flow

def draw_card(s, x, y, w, title, fill, stroke, items, dash=None):
    h, flow = layout_card(w, title, items)
    s.rect(x, y, w, h, fill, stroke, rx=12, sw=2.5, dash=dash)
    pad = 22
    for kind, fy, text in flow:
        if kind == 'title':
            s.text(x+pad, y+fy, text, 22.5, 'bold', C['ink'])
        elif kind == 'h':
            s.text(x+pad, y+fy, text, 17.2, 'bold', C['ink'])
        elif kind in ('b1','b2'):
            if kind == 'b1':
                s.text(x+pad+2, y+fy, '•', 17, 'bold', stroke)
                s.text(x+pad+20, y+fy, text, 16.7, 'normal', C['body'])
            else:
                s.text(x+pad+20, y+fy, text, 16.7, 'normal', C['body'])
        elif kind == 'm':
            s.text(x+pad+16, y+fy, text, 14.6, 'normal', '#111827', mono=True)
    return y + h

def section_header(s, x, y, w, title, sub, fill, stroke):
    s.rect(x, y, w, 76, fill, stroke, rx=12, sw=2.5)
    s.text(x+w/2, y+36, title, 25, 'bold', C['ink'], anchor='middle')
    if sub:
        s.text(x+w/2, y+61, sub, 15.5, 'normal', C['muted'], anchor='middle')
    return y + 76

# Load the existing global SVG and embed it at top
global_txt = GLOBAL_SVG.read_text()
inner = global_txt[global_txt.find('>', global_txt.find('<svg'))+1 : global_txt.rfind('</svg>')]
GLOBAL_H = int(re.search(r'<svg[^>]*height="(\d+)"', global_txt).group(1))

s = Svg()
s.raw(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="__H__" viewBox="0 0 {W} __H__">')
s.rect(0, 0, W, 99999, BG, BG, rx=0, sw=0)
s.raw(f'<svg x="0" y="0" width="{W}" height="{GLOBAL_H}" viewBox="0 0 {W} {GLOBAL_H}">')
s.raw(inner)
s.raw('</svg>')

# Divider and detailed title
y = GLOBAL_H + 28
s.line(45, y, W-45, y, color='#94a3b8', sw=3)
y += 54
s.text(60, y, 'DETAILS — every coloured rectangle from the global diagram, expanded below in its own colour', 33, 'bold')
y += 38
s.text(60, y, 'Read the top diagram for the route; use these panels for the implementation detail, addresses, data structures and exact decisions in each step.', 19.5, 'normal', C['muted'])
y += 42

# Common details header
s.line(45, y, W-45, y, color='#cbd5e1', sw=2)
y += 25
s.text(60, y, 'COMMON STEPS — shared by every profile (above the placement branches)', 27, 'bold')
y += 24

common_cards = [
    ('1 · exec APP.ELF', C['blue_f'], C['blue_s'], [
        ('b', 'Entry points: shell command exec NAME [args] or spawn; choose a free process slot (max_procs = 3 on pico2, 5 on weact-rp2350; guest_max_tasks = max_procs).'),
        ('b', 'Build unix_args_t in proc_slot_t: argc, argv[] pointers into a 128-byte string area; argv[0] = file name. argv is passed to crt0/app_entry.'),
        ('b', 'Read APP.ELF from FAT32 Partition 1 on microSD (SPI0 GPIO16–19). The ELF is ET_REL (relocatable object), not a normal executable.'),
        ('b', 'Read e_machine: EM_ARM (40) or EM_RISCV (243). Native when it matches the root ISA; otherwise a guest on Core 1 (rv_sup on ARM root, arm_sup on RISC-V root).'),
        ('b', 'Read UNIX_APP_NEEDS (.unix_needs): stack, heap, thread_stack, flags (UNIX_CODE_IN_SRAM). Missing fields take profile defaults: pico2 8/4/2 KB; weact 12/6/3 KB; stacks capped at 64 KB; all rounded to 32 B.'),
    ]),
    ('2 · Discover shared libraries', C['yel_f'], C['yel_s'], [
        ('b', 'Look at the app’s undefined symbols that the OS / guest supervisor does not export. If none, no library scan is needed.'),
        ('b', 'Scan FAT32 root for *-arm.lib or *-riscv.lib (dynamic file list, no fixed 24-file cap), check ELF ET_REL and matching machine; read each candidate through lib_scan / libfile_get.'),
        ('b', 'Build the closure: for each missing name pick the first library defining it, then its imports transitively. At most 15 libraries (kMaxLibs = 16 with the app taking one slot). Cycles are supported.'),
        ('b', 'Classify: a library that imports from the app (directly or through reachability) is per-app and is linked with the app; the rest are shared and are placed in groups called units.'),
        ('b', 'On both no-PSRAM profiles (flash_libfile_cache=1), libfile_get copies each raw library file into the flash app store as FK_LIBFILE (key = name + size + CRC32), pins it during this link, and returns an XIP pointer: 1 MB store at 0x10300000 on pico2, 12 MB at 0x10400000 on WeAct.'),
    ]),
    ('3 · SCL link (scl::reloc)', C['grn_f'], C['grn_s'], [
        ('b', 'Symbol resolution order: guest supervisor/OS exports first, then shared library units, then the group linked with the app, then the app itself last. __unix_sys is set to the OS table (or supervisor API pointer for a guest).'),
        ('b', 'Split sections by flags: SHF_WRITE clear (.text, .rodata, .ARM.exidx/.extab) go to the code arena; SHF_WRITE set (.data, .bss, .init_array, .fini_array) go to the data arena. Zero .bss.'),
        ('b', 'SCL APIs used: reloc::load_split_no_init (app alone), reloc::load_split_set_no_init (library group + app), module_set / sym / section_ranges for runtime metadata.'),
        ('b', 'Apply relocations; build and sort .ARM.exidx unwind tables (ARM); record app_entry, init_array/fini_array ranges, library constructor/destructor arrays and unwind ranges.'),
        ('b', 'The same SCL loader is used on every path: the difference is only where the code arena and data arena point (PSRAM, SRAM block or flash extent).'),
    ]),
    ('4 · Launch and run', C['pur_f'], C['pur_s'], [
        ('b', 'Native path: allocate a µOS++ thread named after the app; its stack is process stack_lo/stack_sz; bind it to the process TLB space; affinity is both cores (unpinned SMP).'),
        ('b', 'Guest path: Core 1 is taken offline from µOS++, ARCHSEL is switched on the fly, and the opposite-ISA supervisor runs on Core 1: rv_sup at 0x2007C000 (ARM root; its C++ runtime at 0x102F0000 flash) or arm_sup at 0x2007A000 (RISC-V root).'),
        ('b', 'Guest RPC: syscalls, file access, mmap, VRAM traps, SHM and flash data calls go through the 1 KB mailbox at 0x2007F000 to the Core 0 proxy thread; native apps call the OS directly or through traps.'),
        ('b', 'Execution order: libraries’ constructors dependency-first (lib_run_init), then app constructors (elf_run_init), then app_entry → crt0 → main(argc, argv); on exit app destructors/atexit then library destructors in reverse (lib_run_fini).'),
        ('b', 'Every app gets a private VRAM address space in the 32 MB window: 27 MB general private + 4 MB fixed shared-VA window 0x61B00000–0x61EFFFFF + 1 MB global SHM at 0x61F00000; code cannot execute from VRAM.'),
    ]),
]
# draw common cards 2 columns
col_w = 1432
xL, xR = 45, 1517
rows = [(common_cards[0], common_cards[1]), (common_cards[2], common_cards[3])]
for left, right in rows:
    hL, _ = layout_card(col_w, left[0], left[3])
    hR, _ = layout_card(col_w, right[0], right[3])
    rh = max(hL, hR)
    # force equal height by drawing a spacer? draw each card with own height, row advances max
    draw_card(s, xL, y, col_w, left[0], left[1], left[2], left[3])
    draw_card(s, xR, y, col_w, right[0], right[1], right[2], right[3])
    y += rh + 26

# Path detail columns
y += 12
s.line(45, y, W-45, y, color='#cbd5e1', sw=2)
y += 24
s.text(60, y, 'MEMORY / PLACEMENT PATHS — detailed cards for each rectangle below the global image', 27, 'bold')
y += 38

# Column headers (same geometry/colors as global)
colA_x, colA_w = 45, 950
colB_x, colB_w = 1040, 900
colC_x, colC_w = 1985, 970
s.rect(colA_x, y, colA_w, 78, C['org_f'], C['org_s'], rx=12)
s.text(colA_x+colA_w/2, y+38, 'WITH PSRAM — upstream PSRAM board (reference)', 24, 'bold', anchor='middle')
s.text(colA_x+colA_w/2, y+62, '8 MB PSRAM, 16 MB flash; 256 MB window; PSRAM L2 pool + swap tier', 15, 'normal', C['muted'], anchor='middle')
s.rect(colB_x, y, colB_w, 78, C['grn_f'], C['grn_s'], rx=12)
s.text(colB_x+colB_w/2, y+38, 'WITHOUT PSRAM — Pico 2 (default, streamed cache)', 23, 'bold', anchor='middle')
s.text(colB_x+colB_w/2, y+62, '4 MB flash; 1 MB app store at 0x10300000; cache ON, data files OFF; pools 160/128 KB', 14.5, 'normal', C['muted'], anchor='middle')
s.rect(colC_x, y, colC_w, 78, C['pur_f'], C['pur_s'], rx=12)
s.text(colC_x+colC_w/2, y+38, 'WITHOUT PSRAM — WeAct RP2350B (streamed cache + data files)', 22, 'bold', anchor='middle')
s.text(colC_x+colC_w/2, y+62, '16 MB flash; 12 MB app store at 0x10400000; cache ON; data files ON; pools 160/120 KB', 14.5, 'normal', C['muted'], anchor='middle')
y_cols = y + 100

A = [
    ('A1 · Read app into PSRAM app area', C['org_f'], C['org_s'], [
        ('m', 'PSRAM 0x11080000 ┌──── 256 KB code area ────┬──── 256 KB cache data ────┐ 0x110FFFFF'),
        ('b', 'Only runs when tlb_uos_psram_ok() is true. The 512 KB PSRAM app area lies in the gap between the L2 page tables (0–512 KB) and the library windows (1–1.5 MB); swap starts at TLB_PSRAM_SWAP_OFF.'),
        ('b', 'proc_spawn reserves the largest free gap of the code area with blk_take_largest(s_area) and reads APP.ELF into the top of that gap. The file (symbols, relocations) is later dead once linked.'),
        ('b', 'lib_scan places its two reloc::module_set objects and the library files (if not already in flash) below the app file; files_lo is the lowest used offset.'),
        ('b', 'The linked code arena starts at the gap start and grows upward; after linking the gap shrinks to the code size (blk_shrink). File limit is gap_size − 1, not the pool size.'),
    ]),
    ('A2 · Shared libraries in flash + PSRAM window', C['red_f'], C['red_s'], [
        ('b', 'FK_LIBFILE: raw .lib file copied as-is into the flash app store the first time it is seen (key = name + size + CRC32, independent of OS build). Pinned while exec links; evicted when unused.'),
        ('b', 'FK_LIBUNIT: per-slot shared library (or cycle group) linked once with reloc::load_split_set_no_init: code + sorted .ARM.exidx + export table {hash, address, name}. Stored in a flash extent; key includes slot, imported unit extents/generations and member file CRCs.'),
        ('m', 'PSRAM library window: 0x11100000 + slot × 64 KB  (lib_window_kb = 64)'),
        ('b', 'Globals of each unit are linked at a fixed offset inside the slot window, after lib_hdr_t (528 B): __unix_sys, rt[] constructor/destructor ranges, library globals and unwind ranges.'),
        ('b', 'On exec cache_setup / cache_start copies the unit’s initial globals from its flash extent into the slot window, zeros .bss and registers its unwind range. A unit is dropped with its dependents when a .lib file or build id changes, or when the slot window/store is full.'),
    ]),
    ('A3 · Link app + per-app libraries', C['grn_f'], C['grn_s'], [
        ('b', 'Per-app libraries are those that import from the app (or depend on one). They are linked together with the app by app_link using reloc::load_split_set_no_init; the app is the last module in the group.'),
        ('b', 'Code arena: PSRAM app-area gap for an immediate load, or the flash extent address kAppStoreBase + extent + code_off when cache_build creates an FK_APP entry. Data arena: PSRAM cache-data block for a cached entry; for an uncached load, globals go into the SRAM process pool block.'),
        ('b', 'app_link resolves imports through lib_link_t: OS / supervisor exports, shared units (unit_export_find in flash export tables), the app group, then the app. It records code_run/used, data_run/used, entry_off, init/fini bases and sorted exidx range.'),
        ('b', 'lib_hdr_t is placed at the start of the slot window (bound libraries) or at the start of the app’s PSRAM cache block (per-app libraries). __unix_sys points at lib_hdr_t::sys; for a guest it is the supervisor API word.'),
        ('b', 'FK_APP extent layout when cached: header + app/library code + initial globals; directory entry holds key (size/CRC/ISA/build id), extent, data_blk/data_bytes_mem, entry, init/fini, exidx, unix_sys, needs, libfiles and unit refs.'),
    ]),
    ('A4 · Allocate SRAM pool block', C['blue_f'], C['blue_s'], [
        ('b', 'The SRAM process pool size comes from sram_pool_kb_arm / sram_pool_kb_riscv. With PSRAM the process block holds heap + main stack only (globals/code are in PSRAM or flash); on no-PSRAM it also holds code/globals for uncached apps.'),
        ('b', 'Allocation is first-fit blk_alloc(pool, nd.heap + nd.stack), 32-byte aligned. UNIX_APP_NEEDS may override defaults; mat apps declare a 16 KB main stack.'),
        ('b', 'The second thread’s stack (thread_stack default) is a separate pool block taken at thread_create and freed at thread_join or process reap.'),
        ('b', 'Native ARM apps’ heaps can grow beyond the initial heap through additional pool blocks, then the PSRAM heap area when psram_heap_ok() (ARM root, upstream PSRAM builds). Guest apps keep the heap sized at exec.'),
    ]),
    ('A5 · Run app + libraries', C['pur_f'], C['pur_s'], [
        ('b', 'Native apps: µOS++ thread bound to p->space (TLB address space); unpinned (affinity 0x3) so it can run on either core; scheduler SMP spinlock/IRQ/timer supply kernel services.'),
        ('b', 'Guest apps: Core 1 switches to the other ISA; supervisor enters guest loop, receives task slots from mailbox at 0x2007F000, forwards syscalls/VRAM traps through Core 0 guest-proxy thread.'),
        ('b', 'Runtime order on both: lib_run_init (each library’s .init_array in dependency order), elf_run_init (app .init_array), app_entry (crt0 sets __unix_sys then calls main(argc, argv)), then atexit, app .fini_array, lib_run_fini.'),
        ('b', 'During run each VRAM access traps to libtlb_smmu: L1 → L2 page table walk, hardware-backed cache of 32 entries per core, 128 KB SRAM frames (32) + PSRAM fast swap + microSD swap on upstream.'),
    ]),
    ('A6 · Exit and cache reuse', C['grn_f'], C['grn_s'], [
        ('b', 'Exit path (normal, sys_exit, kill): stop/destroy app-created µOS++ threads and objects; run destructors reverse; unregister .ARM.exidx ranges (dl_exidx_unregister) and free process heap-growth blocks.'),
        ('b', 'elf_release frees the SRAM pool block (heap + main stack), frees code_blk / PSRAM gap if uncached, releases TLB space/ASID and process slot; cached entry globals block is not freed because it belongs to the directory entry.'),
        ('b', 'Cache reuse: next exec sees the same build_id + file/library keys and finds FK_APP; cached app globals are restored from flash, code runs from flash or PSRAM as recorded. Entries persist across reset/power cycle.'),
        ('b', 'On upstream PSRAM builds, cached app globals block in PSRAM cache-data area and library windows remain reserved; cache_evict_one / extent_alloc drop oldest non-running FK_APP entries when space or directory is full.'),
    ]),
    ('Where things live — WITH PSRAM (expanded map)', '#ffffff', '#64748b', [
        ('h', 'FLASH APP STORE (upstream 12 MB):'),
        ('b', 'FK_LIBFILE raw library files; FK_LIBUNIT shared library code + export table + unwind table (globals live per slot in PSRAM window); FK_APP cached app code + initial globals image. Two alternating 16 KB directory copies; last 4 KB scratch.'),
        ('h', 'PSRAM (8 MB; 0x11000000 cached, 0x15000000 uncached):'),
        ('b', '0–512 KB: L2 page tables (256 × 2 KB = 256 MB window). 0x11080000–0x110FFFFF: 512 KB app area (256 KB code + 256 KB cached globals). 0x11100000 + slot×64 KB: library windows. ARM root: PSRAM heap area after windows. Then PSRAM swap tier to end of 8 MB.'),
        ('h', 'SRAM (520 KB):'),
        ('b', 'Process pool: heap + main stack (+ thread stacks). Upstream L2 tables are in PSRAM; no-PSRAM profiles keep 48 x 2 KB tables (96 KB SRAM: 32 cover the 32 MB window, rest L1/VMA), shared arena 224/192 KB pico2 (224/184 WeAct; floor 64 KB = 16 frames), 24 KB cache globals. Guest supervisor/mailbox occupy the top of RAM.'),
    ]),
]

B = [
    ('B1 · Cache lookup (flash_app_cache = 1)', C['blue_f'], C['blue_s'], [
        ('b', 'Both active no-PSRAM profiles stream cached apps. Pico 2 uses the 1 MB app store at 0x10300000–0x103FFFFF with flash_app_cache=1, flash_libfile_cache=1 and flash_data_files=0; cache-enabled needs >= 4 KB SRAM cache globals (profile sets 24 KB).'),
        ('b', 'Key match for FK_APP: name hash (case-insensitive), file size + CRC32, ISA, build_id, and directory entry state/CRC valid. On a blank store s_dir_copy < 0 is treated as a miss so the first exec creates the directory.'),
        ('b', 'Library validation: libfiles_same() re-reads each listed .lib from FAT32 and checks size + CRC; referenced FK_LIBSHARE entries must still exist. slot restriction: reserved[0] == 0 for all no-PSRAM apps (no per-slot FK_LIBUNIT entries).'),
        ('b', 'Availability: the entry’s block in the 24 KB SRAM cache region must be reserved (s_blk_owned[i]); extent_running(entry) must be false (one running instance per app entry; a second simultaneous copy falls back to the normal loader).'),
        ('m', 'return 1 = HIT (g_cache_hits++)    return 0 = MISS (g_cache_misses++)    return -1 = cache off/disabled → normal loader'),
    ]),
    ('B2a · HIT — run existing entry', C['grn_f'], C['grn_s'], [
        ('b', 'cache_lookup returns cache_hit_t {flash_dir_ent ent, flash_obj_hdr hdr, idx}; cache_start(slot, filename, hit, nd, guest) is called directly. No library scan and no linking are performed.'),
        ('b', 'Allocate the process heap block and main stack block from the SRAM pool via proc_take_sram(p, nd.heap, nd.stack); the app’s globals block was reserved separately in the 24 KB SRAM cache region. If unavailable, fall back to the normal loader.'),
        ('b', 'Get data_blk = cache_data_addr(ent.data_blk): address in the 24 KB SRAM cache region on both profiles. Copy h.data_bytes initial globals from the flash extent to data_blk and zero the remaining h.data_bytes_mem bytes (.bss).'),
        ('b', 'cache_setup fills lib_hdr_t (sys = &g_unix_api native or 0 guest), populates rt[] offsets from h.libs[], records unwind ranges and registers exidx; sets p->from_flash=true, code_base = app store base + extent + code_off, code_len, globals_blk/len, and stack/globals pointers.'),
        ('b', 'On success proc_launch starts it; for a guest, fixed-VA FK_LIBSHARE units are mapped at their share_va after tlb_space_init. If cache_setup finds a missing unit it returns 1 and falls back to rebuilding/loading normally.'),
    ]),
    ('B2b · MISS — build cache entry', C['yel_f'], C['yel_s'], [
        ('b', 'In proc_spawn_cached_nopsram, read APP.ELF into a pool workspace sized file + 2 x module_set + local slack, validate ELF/machine, compute elf_needs; if UNIX_CODE_IN_SRAM or no workspace, fall back to the normal full-SRAM loader.'),
        ('b', 'lib_scan runs with libfile_get on the flash store: needed raw .lib files are copied to FK_LIBFILE extents first if not already cached. Ordinary unmarked libraries are linked with the app into its FK_APP extent; self-contained .unix_share units are linked once globally as FK_LIBSHARE.'),
        ('b', 'Allocate the globals block from the 24 KB SRAM cache area (data_mem includes lib_hdr_t + app/library data; if full, cache_evict_one drops the oldest non-running FK_APP and frees its block). Code is streamed to flash via measure_split_set_no_init / load_split_set_stream_no_init, so no full code buffer is needed.'),
        ('b', 'app_link/unit_get link the app + ordinary libraries for flash address app store base + extent + code_off (data at data_blk + kLibHdrBytes); record h fields; allocate p->blk heap and stack_blk from the pool; write extent + directory entry; set s_blk_owned[new_idx] = true; cache_setup.'),
        ('b', 'If any step fails or the flash park/write fails, temp buffers are freed and exec falls back to the normal SRAM loader (no broken entry is added); old same-name cache entries are dropped in the same directory write.'),
    ]),
    ('B3 · Write FK_APP extent to the 1 MB app store', C['red_f'], C['red_s'], [
        ('m', 'Extent @ 0x10300000..0x103FFFFF: [4 KB header][linked code (XIP) ...][initial globals image ...]'),
        ('b', 'flash_obj_hdr: magic, header_bytes, name, kind=FK_APP, ISA, file size/CRC, build_id, code_off=4 KB, code_bytes, data_off (4 KB aligned), data_bytes=data_mem, data_blk (biased SRAM cache offset), data_bytes_mem, entry_off, app_data_bytes, lib_data_off, lib_hdr_off, init/fini ranges, app/lib exidx, unix_sys_off/has_unix_sys, needs, libs[16] rt offsets, nlibfiles + names/sizes/CRCs, slot=0, nunits=0, crc.'),
        ('b', 'Store writes: flash_txn_begin parks Core 1 and locks flash; SRAM-resident mu_flash_run erases/programs header, code and data sectors using 4 KB staging; flash_txn_end re-enters XIP. Two alternating 16 KB directory copies (253 usable entries each) are CRC-checked; the new entry is written last in the new copy.'),
        ('b', 'Directory entry: magic/state=live/kind/ISA/name_hash/key_size/key_crc/key_build/extent/extent_bytes/data_blk/data_bytes/generation/reserved[0]=0/crc. Extent allocation is first-fit 4 KB aligned; when full, oldest non-running FK_APP (then FK_LIBFILE/FK_LIBSHARE) is evicted and retried.'),
        ('b', 'Last 4 KB of the store is the writer scratch/test sector; power-cut metadata keeps the old directory copy valid if a write is interrupted. On Pico 2 the 1 MB store holds streamed app code, raw .lib copies and FK_LIBSHARE units; data files (FK_DATA) are disabled and flash put refuses.'),
    ]),
    ('B4 · Prepare globals and SRAM pool', C['blue_f'], C['blue_s'], [
        ('b', 'HIT path copied the initial globals image from the flash extent into the entry’s reserved 24 KB SRAM cache block and zeroed .bss. MISS path already linked globals into that block; both paths now have data_blk ready.'),
        ('b', 'proc_take_sram allocates the heap block and main stack block from the SRAM pool (160 KB ARM / 128 KB RISC-V on pico2) — only heap + main stack, because code is in flash and globals are in the cache block.'),
        ('b', 'cache_setup sets p->globals_blk=data_blk, globals_len=data_bytes_mem, p->stack_blk=stack_blk, stack_lo/stack_sz, tstack_sz, from_flash=true, flash_extent=e.extent, code_base = app store base + e.extent + h.code_off.'),
        ('b', 'p->is_elf=true; app init/fini bases are data_blk_addr + h.app_init/fini_off; lib_hdr_t is inside data_blk when h.slot==0 and h.nlibs>0; lib_run_init/lib_run_fini use hdr->rt[]. Fixed-VA shared units keep their __unix_sys word at 0x61B00000 mapped at launch.'),
        ('b', 'The 24 KB SRAM cache region is a separate static array; its block remains owned by the cache entry across runs (s_blk_owned) and is not part of the process pool blocks, so exiting the app does not free it.'),
    ]),
    ('B5 · Run code in place from flash (XIP)', C['pur_f'], C['pur_s'], [
        ('b', 'Code executes in place from the 4 MB QSPI flash XIP window (kernel image ends 0x100f17a8 ARM / 0x10103f18 RISC-V with 58 seeds; rv_sup_xip at 0x102F0000; app store at 0x10300000). No RAM copy of code is made for a cache hit.'),
        ('b', 'Globals are in the 24 KB SRAM cache block; heap and stacks are in the SRAM pool. p->from_flash=true identifies the slot; extents in the app store are read-only at runtime and never modified while running (flash rm/put refuse entries with extent_running).'),
        ('b', 'Guest apps run from the same flash extent on Core 1 after ISA switch; rv_sup_xip at 0x102F0000 (ARM root) provides RISC-V C++ runtime from flash; arm_sup at 0x2007A000 lives in SRAM on the RISC-V root. Syscalls/RPC use the mailbox at 0x2007F000.'),
        ('b', 'Constructors: lib_run_init runs each library’s .init_array in dependency order (from hdr->rt or h.libs offsets); elf_run_init runs app init_array; app_entry -> crt0 -> main; destructors reverse.'),
        ('b', 'Cache hits skip all flash writes and linking; only the initial globals copy into SRAM and small bookkeeping run per exec, making repeated launches fast.'),
    ]),
    ('B6 · Exit and persistence', C['grn_f'], C['grn_s'], [
        ('b', 'On exit/kill: destructors run, dl_exidx ranges unregistered, app-created µOS++ threads/objects destroyed; elf_release frees the heap/stack pool blocks, TLB space and process slot. p->globals_blk is the cache entry block and is not freed here.'),
        ('b', 'The directory entry and its SRAM cache globals block remain reserved (s_blk_owned=true) across process runs; the code extent stays in flash. A later exec of the same app finds a HIT and reuses it.'),
        ('b', 'Across reboot/power cycle: flash_store_init computes build_id, dir_load picks the newest valid directory copy, and reserves globals blocks for all FK_APP entries (up to 48); cache hits survive reset as long as firmware build id and file/library CRCs match.'),
        ('b', 'Invalidation/eviction: changed file/library CRC or build_id => miss and new entry (old dropped); cache_evict_one drops oldest non-running FK_APP when globals area/directory full; extent_alloc drops entries when store full; flash clear / lib rm removes entries; flash rm refuses running extent.'),
    ]),
    ('Fallback on Pico 2', C['yel_f'], C['yel_s'], [
        ('b', 'Fallback to the normal full-SRAM loader happens when: flash_app_cache=0; UNIX_CODE_IN_SRAM flag set; flash not ready/directory invalid and cache build fails; no SRAM workspace/globals/pool block; app link or flash transaction fails.'),
        ('b', 'The loader reads APP.ELF into the largest free pool block, links app + needed libraries there (collectively the placed code/globals/first heap block), and takes the main stack as a separate pool block.'),
        ('b', 'Fallback library files still come from the card or FK_LIBFILE cache; .unix_share self-contained units can still be FK_LIBSHARE if the flash store works. The process pool is 160 KB ARM / 128 KB RISC-V (pico2).'),
        ('b', 'No PSRAM and no PSRAM fallback: L2 tables and frames are in SRAM; SD cold swap is optional. Data files are disabled on pico2: flash put refuses and sys_flash_map returns NULL.'),
    ]),
    ('Where things live — WITHOUT PSRAM / Pico 2 (expanded map)', '#ffffff', '#64748b', [
        ('h', 'FLASH (4 MB, 0x10000000–0x103FFFFF):'),
        ('b', 'Kernel image ends 0x100f17a8 ARM / 0x10103f18 RISC-V (58 seeds), rv_sup_xip 33,864 B at 0x102F0000 (ARM root), 1 MB app store at 0x10300000–0x103FFFFF for FK_APP/FK_LIBFILE/FK_LIBSHARE extents; data files disabled (flash_data_files=0).'),
        ('h', 'SRAM (520 KB):'),
        ('b', 'SRAM arena 224 KB ARM / 192 KB RISC-V (40/32 x 4 KB frames idle; floor 64 KB + pool 160/128 KB); 24 KB cache-globals region (FK_APP globals + lib_hdr_t); 48 x 2 KB page tables (96 KB SRAM: 32 window + L1/VMA); 32 KB swap bitmap; max_procs 3, defaults 8/4/2 KB, uos_threads_per_proc 1.'),
        ('h', 'Other resources:'),
        ('b', 'No PSRAM (PICO2_NO_PSRAM=1); 32 MB VRAM window (27 MB general private + 4 MB fixed shared-VA + 1 MB SHM at 0x61F00000); optional raw SD swap Partition 2.'),
    ]),
]

Ccards = [
    ('C1 · Cache lookup (flash_app_cache = 1)', C['blue_f'], C['blue_s'], [
        ('b', 'Gate: s_flash_ready (JEDEC flash identified and app store fits), cache_enabled() (FLASH_APP_CACHE=1 and sram cache globals >= 4 KB), s_cache_disabled false. On a blank store s_dir_copy <0 is treated as a miss so the first exec creates the directory.'),
        ('b', 'Key match for FK_APP: name hash (case-insensitive), file size + CRC32 (computed by reading APP.ELF), ISA, build_id = hash of OS/app exports + UOS wrappers + guest supervisor + rv_sup_xip on ARM root, and directory entry generation/state/CRC valid.'),
        ('b', 'Library validation: libfiles_same() re-reads each listed .lib from FAT32 and checks size + CRC; referenced FK_LIBUNIT entries (on PSRAM builds) must still exist. slot restriction: reserved[0] == 0 (any slot) or slot+1.'),
        ('b', 'Availability: s_blk_owned[i] must be true (globals block reserved in the 24 KB SRAM cache region at boot or when entry created); extent_running(entry) false (one running instance per app entry; a second simultaneous copy falls back to normal load).'),
        ('m', 'return 1 = HIT (g_cache_hits++)    return 0 = MISS (g_cache_misses++)    return -1 = cache off/disabled → normal loader'),
    ]),
    ('C2a · HIT — run existing entry', C['grn_f'], C['grn_s'], [
        ('b', 'cache_lookup returns cache_hit_t {flash_dir_ent ent, flash_obj_hdr hdr, idx}; cache_start(slot, filename, hit, nd, guest) is called directly. No library scan and no linking are performed.'),
        ('b', 'Allocate the heap block and main stack block via proc_take_sram(p, nd.heap, nd.stack); if a pool block is unavailable, return fallback to the normal loader.'),
        ('b', 'Get data_blk = cache_data_addr(ent.data_blk): address in the 24 KB SRAM cache region on both no-PSRAM profiles (upstream: PSRAM cache-data address). Copy h.data_bytes initial globals from flash extent data_off to data_blk and zero the remaining h.data_bytes_mem bytes (.bss).'),
        ('b', 'cache_setup fills lib_hdr_t: sys = &g_unix_api (native) or 0 (guest), copies any unit globals into slot window (upstream), populates rt[] offsets from h.libs[], records unwind ranges and registers exidx; sets p->from_flash=true, code_base = kAppStoreBase+extent+code_off, code_len=file_size, globals_blk/len.'),
        ('b', 'On success proc_launch starts it; if cache_setup finds a missing unit it returns 1, cache_unsetup is called and the exec falls back to rebuilding/loading normally.'),
    ]),
    ('C2b · MISS — build cache entry', C['yel_f'], C['yel_s'], [
        ('b', 'In proc_spawn_cached_nopsram, read APP.ELF into a pool workspace sized file + 2 × module_set + local slack, validate ELF/machine, compute elf_needs; if UNIX_CODE_IN_SRAM or no workspace, fall back to the normal full-SRAM loader.'),
        ('b', 'lib_scan runs with libfile_get on the flash store: needed raw .lib files are copied to FK_LIBFILE extents first if not already cached. Ordinary libraries are linked with the app into FK_APP (no FK_LIBUNIT / no PSRAM window); self-contained .unix_share units become global FK_LIBSHARE.'),
        ('b', 'Stream code with measure_split_set_no_init / load_split_set_stream_no_init (no full code buffer) into the app-store extent, and allocate a globals block from the 24 KB SRAM cache area (data_mem includes lib_hdr_t + app/library data; if full, cache_evict_one drops the oldest non-running FK_APP and frees its block).'),
        ('b', 'app_link links app + ordinary libraries for flash address app store base + extent + code_off (data at data_blk + kLibHdrBytes); unit_get links FK_LIBSHARE units once globally. Record h fields; allocate heap + stack pool blocks; write extent; add directory entry; set s_blk_owned[new_idx] = true; cache_setup.'),
        ('b', 'If any step fails or the flash park/write fails, the temp buffers are freed and the exec falls back to the normal SRAM loader (no broken entry is added); the old same-name cache entries are dropped in the same directory write.'),
    ]),
    ('C3 · Write FK_APP extent to the 12 MB app store', C['red_f'], C['red_s'], [
        ('m', 'Extent @ 0x10400000..0x10FFFFFF: [4 KB header][linked code (XIP) ...][initial globals image ...]'),
        ('b', 'flash_obj_hdr: magic, header_bytes, name, kind=FK_APP, ISA, file size/CRC, build_id, code_off=4 KB, code_bytes, data_off (4 KB aligned), data_bytes=data_mem, data_blk (biased cache offset), data_bytes_mem, entry_off, app_data_bytes, lib_data_off, lib_hdr_off, init/fini ranges, app/lib exidx, unix_sys_off/has_unix_sys, needs_stack/heap/thread_stack, libs[16] rt offsets, nlibfiles + names/sizes/CRCs, slot=0, nunits=0, crc.'),
        ('b', 'Store writes: flash_txn_begin parks Core 1 and locks flash; SRAM-resident mu_flash_run erases/programs header, code and data sectors using 4 KB staging; flash_txn_end re-enters XIP. Two alternating 16 KB directory copies (253 entries each) are CRC-checked; the new entry is written last in the new copy.'),
        ('b', 'Directory entry: magic/state=live/kind/ISA/name_hash/key_size/key_crc/key_build/extent/extent_bytes/data_blk/data_bytes/generation/reserved[0]=slot/crc. Extent allocation is first-fit 4 KB aligned; when full, oldest non-running FK_APP (then FK_LIBFILE/FK_LIBUNIT) is evicted and retried.'),
        ('b', 'Last 4 KB of the store is the writer scratch/test sector (flash test); power-cut metadata makes the old directory copy remain valid if a write is interrupted. Data files use the same extent allocator and directory (FK_DATA).'),
        ('b', 'On WeAct this 12 MB store is also used for flash put data files and FK_LIBFILE copies; on Pico 2 the 1 MB store at 0x10300000 holds FK_APP/FK_LIBFILE/FK_LIBSHARE entries and data files are disabled.'),
    ]),
    ('C4 · Prepare globals and SRAM pool', C['blue_f'], C['blue_s'], [
        ('b', 'HIT path copied the initial globals image from the flash extent into the entry’s reserved SRAM cache block and zeroed .bss. MISS path already linked globals into that block; both paths now have data_blk ready.'),
        ('b', 'proc_take_sram allocates the heap block and main stack block from the SRAM pool (160 KB ARM / 120 KB RISC-V on WeAct) — only heap + main stack, because code is in flash and globals are in the cache block.'),
        ('b', 'cache_setup sets p->globals_blk=data_blk, globals_len=data_bytes_mem, p->stack_blk/stack_lo/stack_sz, p->tstack_sz, p->from_flash=true, p->flash_extent=e.extent, p->code_base = app store base + e.extent + h.code_off.'),
        ('b', 'p->is_elf=true; app init/fini bases are data_blk_addr + h.app_init/fini_off; lib_hdr_t is inside data_blk when h.slot==0 and h.nlibs>0; lib_run_init/lib_run_fini use hdr->rt[].'),
        ('b', 'The 24 KB SRAM cache region is a separate static array; its block remains owned by the cache entry across runs (s_blk_owned) and is not part of p->blk, so exiting the app does not free it.'),
    ]),
    ('C5 · Run code in place from flash (XIP)', C['pur_f'], C['pur_s'], [
        ('b', 'Code executes in place from the 16 MB QSPI flash XIP window: ARM Cortex-M33 (MPU allows PRIVDEFENA code fetch) or Hazard3 RISC-V (M-mode/PMP RWX flash). No RAM copy of code is made for a cache hit.'),
        ('b', 'Globals are in the 24 KB SRAM cache block; heap and stacks are in the SRAM pool. p->from_flash=true identifies the slot; extents in the app store are read-only at runtime and never modified while running (flash rm/put refuse entries with extent_running).'),
        ('b', 'Guest apps run from the same flash extent on Core 1 after ISA switch; rv_sup_xip at 0x102F0000 (ARM root) provides RISC-V C++ runtime from flash; arm_sup lives in SRAM on the RISC-V root. Syscalls/RPC use the mailbox at 0x2007F000.'),
        ('b', 'Constructors: lib_run_init runs each library’s .init_array in dependency order (from hdr->rt or h.libs offsets); elf_run_init runs app init_array; app_entry -> crt0 -> main; destructors reverse.'),
        ('b', 'Cache hits skip all flash writes and linking; only the initial globals copy into SRAM and small bookkeeping run per exec, making repeated launches fast.'),
    ]),
    ('C6 · Exit and persistence', C['grn_f'], C['grn_s'], [
        ('b', 'On exit/kill: destructors run, dl_exidx ranges unregistered, app-created µOS++ threads/objects destroyed; elf_release frees p->blk (heap+stack), TLB space and process slot. p->globals_blk is the cache entry block and is not freed here.'),
        ('b', 'The directory entry and its SRAM cache globals block remain reserved (s_blk_owned=true) across process runs; the code extent stays in flash. A later exec of the same app finds a HIT and reuses it.'),
        ('b', 'Across reboot/power cycle: flash_store_init computes build_id, dir_load picks the newest valid directory copy, and reserves globals blocks for all FK_APP entries (up to 48); so cache hits survive reset as long as the firmware build id and file/library CRCs match.'),
        ('b', 'Invalidation/eviction: changed file/library CRC or build_id => miss and new entry (old entry dropped); cache_evict_one drops oldest non-running FK_APP when globals area/directory full; extent_alloc drops entries when store full; flash clear / lib rm removes entries; flash rm refuses running extent.'),
        ('b', 'No SWAP/PSRAM cache is involved; flash app cache code and data are unaffected by SD swap cleanup.'),
    ]),
    ('Fallback + flash data files (WeAct only)', C['yel_f'], C['yel_s'], [
        ('b', 'Fallback to the normal full-SRAM loader happens when: flash_app_cache=0; UNIX_CODE_IN_SRAM flag set; flash not ready/directory invalid and cache build fails; no SRAM workspace/pool block; no globals block after eviction; app link or flash transaction fails.'),
        ('b', 'If a cache_build attempted write fails, temp buffers are freed; the caller returns kProcCacheFallback and proc_spawn runs the normal full-SRAM loader (read file into the largest pool block, link app + needed libs in SRAM; main stack is a separate pool block).'),
        ('b', 'Data files (FLASH_DATA_FILES=1 on WeAct): flash put FILE [NAME] streams FAT32 file in 4 KB chunks into an FK_DATA extent (no whole-file SRAM/PSRAM buffer), CRC32 computed streaming; flash rm NAME drops it unless running; flash check verifies bytes/CRC.'),
        ('b', 'Apps access data files: sys_flash_map(name,&size) returns pointer in flash XIP; sys_flash_mmap(name,&size) maps read-only VRAM via TLB_MAP_DIRECT; sys_flash_mmap_rw makes a private copy-on-write VRAM view. All return NULL if missing; on Pico 2 flash_data_find returns false and flash put refuses.'),
        ('b', 'Data files use the same directory/extent store as cache entries; 12 MB store at 0x10400000–0x10FFFFFF on WeAct; Pico 2 has a 1 MB store at 0x10300000 for the active app-cache/libfile/share extents, with data files disabled.'),
    ]),
    ('Where things live — WITHOUT PSRAM / WeAct (expanded map)', '#ffffff', '#64748b', [
        ('h', 'FLASH APP STORE (12 MB at 0x10400000–0x10FFFFFF):'),
        ('b', 'FK_APP: linked app + all needed libraries code (XIP) + initial globals image; FK_LIBFILE: raw .lib file copies; FK_DATA: flash put data files; directory copies 16 KB ×2; scratch last 4 KB. Kernel image ends well below 0x10400000; rv_sup_xip still at 0x102F0000.'),
        ('h', 'SRAM (520 KB):'),
        ('b', 'Shared SRAM arena 224 KB ARM / 184 KB RISC-V (40/30 x 4 KB frames idle; floor 64 KB + pool 160/120 KB); 48 x 2 KB SRAM page tables (96 KB: 32 for the 32 MB window + L1/VMA); 32 KB swap bitmap; 24 KB cache-globals region (FK_APP globals + lib_hdr_t); max_procs 5, defaults 12/6/3 KB, uos_threads_per_proc 2.'),
        ('h', 'Other:'),
        ('b', 'No PSRAM; UART0 GPIO0/1, LED GPIO25, microSD SPI0 GPIO16–19 @12 MHz; 32 MB VRAM window with SHM at 0x61F00000; optional raw SD swap Partition 2.'),
    ]),
]


# Runtime details (VRAM / Soft-TLB / SMMU) after the three memory-path columns
runtime_cards = [
    ('1 · VRAM window (expanded)', C['blue_f'], C['blue_s'], [
        ('b', 'Window base 0x60000000. On pico2 and weact (no PSRAM) VRAM_WINDOW_MB=32: 0x60000000–0x61FFFFFF = 27 MB general private per ASID + 4 MB fixed shared-VA 0x61B00000–0x61EFFFFF + top 1 MB global SHM at 0x61F00000–0x61FFFFFF. Upstream PSRAM builds used the 256 MB window.'),
        ('b', 'Per process: tlb_space_t holds an ASID plus pointers to an on-demand L1 table and VMA table (2 KB tables from the shared 48-table SRAM pool); each ASID has its private 0x60000000–0x61AFFFFF range; fixed shared-VA libs use 0x61B00000–0x61EFFFFF; SHM is ASID 0 at 0x61F00000.'),
        ('b', 'User APIs: mmap/munmap/mprotect/msync/madvise/vmalloc/vfree/tlb_shm_open/close/unlink; sys_vmalloc adds guard pages; malloc/new ≥ 8 KB (malloc_vram_threshold=8192) goes through tlb_hybrid_memory_resource -> tlb_vmalloc_global; smaller allocations use SRAM heap.'),
        ('b', 'Linker .vram_data/.vram_bss live in VRAM (kernel scratch g_kbuf_vram 1 MB in this port; vtest maps 1 MiB new[]/delete[] + 1 MiB .vram_bss). Code can never execute from VRAM; only Flash (XIP) or SRAM.'),
        ('b', 'A data file in flash can be mapped into VRAM with TLB_MAP_DIRECT (read-only pages copied from flash on first touch; writable view is copy-on-write and goes to swap when evicted).'),
    ]),
    ('2 · Hardware trap (expanded)', C['org_f'], C['org_s'], [
        ('b', 'ARM Cortex-M33 root — tlb_mpu.c sets two overlapping ARMv8-M MPU regions covering the VRAM window, with PRIVDEFENA so the rest of memory works normally. Any load/store/FPU vldr/vstr or ldrex/strex to VRAM raises MemManage before bus access.'),
        ('b', 'RISC-V Hazard3 root — tlb_pmp_rv.c sets two locked M-mode NAPOT PMP entries No-Access over the window; a load/store raises an access fault with mcause = 5 or 7. M-mode PMP entry 1 is RWX for memory so code/stack/globals work.'),
        ('b', 'tlb_fault_m33.S / trap.cpp enters the C fault path (tlb_emulate.c / tlb_emulate_rv.c). The current µOS++ thread is looked up in g_binds[] to obtain its tlb_space_t (ASID). Both cores trap independently; guest apps (Core 1) forward VRAM faults through mailbox RPC VMEM_READ/WRITE/AMO/LR/SC to the Core 0 proxy.'),
        ('b', 'A fault that is not a valid VRAM translation or hits a guard page reports TLB_MAP_FAILED/segv with faulting PC, VA and instruction; unhandled exceptions chain to the platform dump.'),
    ]),
    ('3 · Trap handler + Soft-TLB (SMMU) (expanded)', C['yel_f'], C['yel_s'], [
        ('b', 'Instruction decoder (tlb_emulate.c for Thumb-2, tlb_emulate_rv.c for RV32I/C) reads opcode, access size/type, registers, compute faulting VA = base + offset, updates PC on success.'),
        ('b', 'Per-core Software TLB: 32 entries, 2-way set-associative (16 sets × 2 ways), tag = (ASID, VPN); each core has its own array in SRAM. Lookup on every trap; hit ≈2.1 µs: resolve frame pointer and emulate without touching page tables.'),
        ('b', 'Thread binding table g_binds[] in rp2350_uos_smp.cpp / rp2350_uos_smp_rv.cpp maps each thread to its tlb_space_t; size = TLB_MAX_THREAD_BINDS = max_procs × (2 + uos_threads_per_proc) (9 on pico2, 20 on weact).'),
        ('b', 'Miss path runs the page-table walk (L1 -> L2) and, on any PTE/TLB mutation, holds RP2350 hardware SIO spinlock 31 and clears stale entries in both cores’ Soft-TLBs directly — zero-IPI cross-core shootdown (both TLBs share SRAM).'),
        ('b', 'free prints Soft-TLB stats: hits, misses, shootdowns, swaps out/in; sys_cycles/getcpu counters are available to apps.'),
    ]),
    ('4 · Page tables: L1 -> L2 (expanded)', C['grn_f'], C['grn_s'], [
        ('b', 'Two-level demand paging: L1 table (256 entries, 1.5 KB payload in a 2 KB table, one per 1 MB); VA split = L1 index (5 bits for 32 MB / 8 bits for 256 MB upstream) + L2 index (8 bits) + 12-bit offset inside 4 KB page.'),
        ('b', 'Each L2 table is 2 KB (256 × 8-byte PTEs): frame index + present/dirty/accessed/protection bits. Allocated lazily on first touch in a 1 MB region, freed when a space is destroyed; bitmap in tlb_core.c tracks pool usage.'),
        ('b', 'No-PSRAM setup: tlb_uos_smp_init sets tc.l2_pool = g_l2_sram (static SRAM array), tc.nl2_tables = L2_TABLES = 48, window_size = 32 MB. Pool = 48 × 2 KB = 96 KB SRAM on both pico2 and weact: 32 tables cover the 32 MB window, the rest hold per-space L1/VMA tables.'),
        ('b', 'With PSRAM: pool at 0x11000000, 256 × 2 KB = 512 KB PSRAM, window 256 MB. Dense/sparse mappings both cheap; L1 entries for unused 1 MB chunks stay null and cost no L2 table.'),
        ('b', 'SHM lives in the top 1 MB of the window (global ASID 0 space), separate from private mappings; page tables are copied/updated under the TLB lock.'),
    ]),
    ('5 · Frames + swap + emulate/return (expanded)', C['pur_f'], C['pur_s'], [
        ('b', 'Physical frame pool: shared SRAM arena s_sram, floor frames_min_kb = 64 KB (16 frames), max frames borrowed from pool space: pico2 ARM 224 KB / 56 frames, RV 192 KB / 48; WeAct ARM 224 KB / 56, RV 184 KB / 46. Upstream PSRAM config: 128 KB / 32 fixed frames. Frames are the only hot resident physical VRAM pages.'),
        ('b', 'Clock-LRU eviction (tlb_core.c): sweep reference bits; pick unaccessed victim. Dirty page -> write to backing store; clean page or direct flash-data page -> drop without writeback.'),
        ('b', 'Backing hierarchy (UNIX_SWAP_KIND = TLB_SWAP_TIERED): with PSRAM, a fast PSRAM swap tier (5.5 MB ARM / 6.5 MB RISC-V at uncached 0x15000000 alias via QMI DMA) then raw microSD Partition 2; without PSRAM (pico2/weact) only raw SD Partition 2 over SPI0 GPIO16–19 @ 12 MHz.'),
        ('b', 'Boot cleans swap metadata; SD swap is optional — if Partition 2 is absent, no swap backend exists and only the SRAM frames hold dirty pages (app writes beyond capacity fail or are dropped depending on flags).'),
        ('b', 'Page-in path: allocate slot/frame, load from swap or fill from direct source (flash data file / zero page), install PTE, insert Soft-TLB entry, emulate the faulting access, advance PC and return to app. `free` reports TLB Frames, SD Swap and Soft-TLB stats.'),
    ]),
]
# track separate y per detail column
yA = y_cols
for title, f, st, items in A:
    yA = draw_card(s, 70, yA, 900, title, f, st, items) + 24
yB = y_cols
for title, f, st, items in B:
    yB = draw_card(s, 1065, yB, 850, title, f, st, items) + 24
yC = y_cols
for title, f, st, items in Ccards:
    yC = draw_card(s, 2010, yC, 920, title, f, st, items) + 24
y_rt = max(yA, yB, yC) + 10
s.line(45, y_rt, W-45, y_rt, color='#94a3b8', sw=3)
y_rt += 50
s.text(60, y_rt, 'RUNTIME DETAILS — VRAM, hardware trap, Soft-TLB/SMMU, page tables and frame/swap path (same colours as the runtime band)', 31, 'bold')
y_rt += 36
s.text(60, y_rt, 'This band applies during execution on every profile; the placement difference above (PSRAM vs SRAM vs flash) does not change the virtual-memory interface.', 18.5, 'normal', C['muted'])
y_rt += 34
rt_l, rt_r, rt_w = 45, 1517, 1432
rows_rt = [(runtime_cards[0], runtime_cards[1]), (runtime_cards[2], runtime_cards[3]), (runtime_cards[4], None)]
for left, right in rows_rt:
    hl, _ = layout_card(rt_w, left[0], left[3])
    hr = layout_card(rt_w, right[0], right[3])[0] if right else 0
    rh = max(hl, hr)
    draw_card(s, rt_l, y_rt, rt_w, left[0], left[1], left[2], left[3])
    if right:
        draw_card(s, rt_r, y_rt, rt_w, right[0], right[1], right[2], right[3])
    y_rt += rh + 26


H = max(max(yA, yB, yC), y_rt) + 30
svg = '\n'.join(s.g).replace('__H__', str(int(H)))
OUT.write_text(svg + '\n</svg>\n')
print('wrote', OUT, 'height', int(H))
