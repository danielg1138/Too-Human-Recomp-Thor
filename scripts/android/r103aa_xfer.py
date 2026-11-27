"""Aggregate T-015 xfer lines over a time range of a thor_log summary log (Run 103aa)."""
import re, sys, statistics as st
from collections import defaultdict
S, t0, t1, dpf = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
def secs(t): h, m, s = t.split(":"); return int(h)*3600+int(m)*60+float(s)
wins = []; cur = None
for line in open(S):
    m = re.match(r"(\S+) \[(port-[a-z0-9-]+)\] (.*)", line.rstrip("\n"))
    if not m: continue
    t, tag, b = m.groups()
    if tag == "port-perf": cur = {"t": t, "perf": b}; wins.append(cur)
    elif cur is not None: cur.setdefault(tag, b)
W = [w for w in wins if secs(t0) <= secs(w["t"]) <= secs(t1) and f"({dpf}/f)" in w["perf"]]
print("windows", len(W))
tot = [float(re.search(r"total=([\d.]+)ms\(([\d.]+)p/(\d+)d\)", w["port-perf-xfer-gpu"]).group(1)) for w in W]
gp = [float(re.search(r"xfer:([\d.]+)ms", w["port-perf-gpu-passes"]).group(1)) for w in W]
gpu = [float(re.search(r"gpu=([\d.]+)ms", w["perf"]).group(1)) for w in W]
print("xfer total med %.2f (min %.2f max %.2f); gpu-passes xfer med %.2f; max |diff| %.3f; gpu med %.1f" % (
    st.median(tot), min(tot), max(tot), st.median(gp), max(abs(a-b) for a, b in zip(tot, gp)), st.median(gpu)))
x = W[0]["port-perf-xfer"]
print("xfer line sample:", re.match(r"(passes=.*?dropped=\d+)", x).group(1))
agg = defaultdict(lambda: [0.0, 0.0, 0.0, 0])
for w in W:
    for m in re.finditer(r"(dst|clr|untagged)=(rt\[[^\]]+\]|-):([\d.]+)ms\(([\d.]+)p/(\d+)d\)", w["port-perf-xfer-gpu"]):
        a = agg[(m.group(1), m.group(2))]
        a[0] += float(m.group(3)); a[1] += float(m.group(4)); a[2] += float(m.group(5)); a[3] += 1
n = len(W); T = sum(v[0] for v in agg.values()) / n
print("\nGPU by destination (mean per frame over %d windows; absent windows count as 0):" % n)
cum = 0
for (k, rt), v in sorted(agg.items(), key=lambda kv: -kv[1][0]):
    ms = v[0]/n; cum += ms
    print("  %-4s %-44s %5.2f ms %4.1f%% cum %5.1f%%  %4.1fp/f %4.0fd/f  in %d/%d win" % (k, rt, ms, 100*ms/T, 100*cum/T, v[1]/n, v[2]/n, v[3], n))
# CPU-side per destination: take the median window's text for each dst
dst = defaultdict(list)
for w in W:
    for seg in w["port-perf-xfer"].split(" | ")[1:]:
        m = re.match(r"(dst|clr)=(rt\[[^\]]+\]):(.*)", seg)
        if m: dst[(m.group(1), m.group(2))].append(m.group(3))
print("\nCPU summary per destination (last window's values; count of windows present):")
for k, v in sorted(dst.items(), key=lambda kv: -len(kv[1])):
    print("  %s %s [%d win] %s" % (k[0], k[1], len(v), v[-1]))
pairs = defaultdict(lambda: [0.0, 0.0, 0])
for w in W:
    for m in re.finditer(r"(rt\[[^\]]+\])->(rt\[[^\]]+\]):([\d.]+)/f\((\d+)t\)", w["port-perf-xfer-pairs"]):
        p = pairs[(m.group(1), m.group(2))]; p[0] += float(m.group(3)); p[1] += float(m.group(4)); p[2] += 1
print("\nPairs (mean per frame):")
for (s, d), v in sorted(pairs.items(), key=lambda kv: -kv[1][0])[:16]:
    print("  %s -> %s  %.2f/f  %.0f tiles/f  in %d/%d win" % (s, d, v[0]/n, v[1]/n, v[2], n))
