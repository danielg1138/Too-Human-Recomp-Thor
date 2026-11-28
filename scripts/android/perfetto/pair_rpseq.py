#!/usr/bin/env python3
"""T-029: pair render-stage trace surfaces with [port-rp-seq-pass] records by position.

Usage: pair_rpseq.py ROWS.txt LOG [--from HH:MM:SS]
ROWS.txt: `select sub, name, w, h, msaa, mode, dur from top order by ts` (trace_query.sh output).
A trace submission with N Surface slices is paired with every rp-seq dump of N passes whose
pass sizes match (area WxH == surface WxH for every pass); main-RT (0x0C84000) guest passes are
then reported by render mode with their recorded draws and trace duration.
"""
import collections, re, statistics as st, sys

rows, log = sys.argv[1], sys.argv[2]
t_from = sys.argv[sys.argv.index("--from") + 1] if "--from" in sys.argv else "00:00:00"
subs = collections.OrderedDict()
for line in open(rows):
    f = line.split()
    if len(f) >= 7 and f[0].isdigit() and f[1] == "Surface":
        try:
            subs.setdefault(f[0], []).append((int(f[2]), int(f[3]), f[5], int(f[6]) / 1000.0))  # us
        except ValueError:
            continue
dumps, cur = [], None
for raw in open(log, errors="replace"):
    if raw[12:24] < t_from or "[port-rp-seq" not in raw:
        continue
    if "[port-rp-seq]" in raw:
        cur = []
        dumps.append(cur)
    elif cur is not None:
        m = re.search(r" gpu=(?:[-\d.]+ms|-) d=(\d+) .*area=(\d+)x(\d+)", raw)
        kind = "swap" if " swap " in raw else ("xfer" if "xfer>" in raw else "rt")
        key = re.search(r"rt\[(0x[0-9A-F]+)", raw)
        cur.append({"kind": kind, "key": key.group(1) if key else None, "d": int(m.group(1)),
                    "w": int(m.group(2)), "h": int(m.group(3))})
by_n = collections.defaultdict(list)
for d in dumps:
    by_n[len(d)].append(d)
pairs = []
for sub, surf in subs.items():
    for d in by_n.get(len(surf), []):
        if all((p["w"], p["h"]) == (s[0], s[1]) for p, s in zip(d, surf)):
            pairs.append((surf, d))
            break
print("trace frames {}  paired {}  (rp-seq dumps {})".format(len(subs), len(pairs), len(dumps)))
agg = collections.defaultdict(list)  # (mode, draw bucket) -> (draws, us)
for surf, d in pairs:
    for s, p in zip(surf, d):
        if p["kind"] == "rt" and p["key"] == "0x0C84000":
            agg[s[2]].append((p["d"], s[3]))
for mode, v in sorted(agg.items()):
    print("\n== main-RT guest passes, mode {}: {} passes".format(mode, len(v)))
    for lo, hi in ((0, 0), (1, 30), (31, 300), (301, 1500), (1501, 99999)):
        b = [x for x in v if lo <= x[0] <= hi]
        if not b:
            continue
        dsum, tsum = sum(x[0] for x in b), sum(x[1] for x in b)
        print("  draws {:>5}-{:<5} n={:>5}  med draws {:>6}  med us {:>8.1f}  us/draw (sum) {}".format(
            lo, hi, len(b), st.median(x[0] for x in b), st.median(x[1] for x in b),
            "{:.2f}".format(tsum / dsum) if dsum else "-"))
    xs = [x for x in v if x[0] > 0]
    if len(xs) > 2 and len(set(x[0] for x in xs)) > 1:
        mx, my = st.mean(x[0] for x in xs), st.mean(x[1] for x in xs)
        b = sum((x[0] - mx) * (x[1] - my) for x in xs) / sum((x[0] - mx) ** 2 for x in xs)
        print("  fit us = {:.1f} + {:.2f} x draws (passes with draws)".format(my - b * mx, b))
