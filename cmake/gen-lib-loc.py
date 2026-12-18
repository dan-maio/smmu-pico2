#!/usr/bin/env python3
"""gen-lib-loc.py OUT NM ARCHIVE... -- write the global symbols defined by
the support archives (libunix, libgcc-app): a .lib is stripped with
--localize-symbols so only its own sources' globals stay exported."""
import subprocess
import sys

out = sys.argv[1]
nm = sys.argv[2]
symbols = set()
for archive in sys.argv[3:]:
    r = subprocess.run([nm, "-g", "--defined-only", archive],
                       capture_output=True, text=True, check=True)
    for line in r.stdout.splitlines():
        f = line.split()
        if len(f) == 3:
            symbols.add(f[2])
with open(out, "w") as f:
    for s in sorted(symbols):
        f.write(s + "\n")
