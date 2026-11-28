#!/usr/bin/env python3
"""T-043: summarize [port-pso-stats] lines (driver shader statistics per pipeline).

Usage: python3 scripts/android/pso_stats.py LOG [--stage NAME] [--top N]

Per executable name (the driver's stage name): count, median / p90 / max of every numeric stat,
how many pipelines have a non-zero spill/scratch/private-like stat, and the Spearman correlation
of each stat with the SPIR-V size of that stage's guest shader. Then the same split by
`dyn` (dynamic register addressing) and `labels > 0` for the VS.
Unique shaders: stats are taken once per (stage, shader hash), since one shader appears in
many pipelines.
"""
import argparse
import re
import statistics
import sys
from collections import defaultdict

HEAD_RE = re.compile(r"\[port-pso-stats\] (vs=\S+ .*?) \| (.*)$")
KV_RE = re.compile(r"(\w+)=(\S+)")
EXE_RE = re.compile(r"\s*([^:(]+)\(st=0x([0-9A-Fa-f]+) sg=(\d+)\):(.*)")
SPILL_WORDS = ("spill", "scratch", "private", "stack")
VS_BIT, FS_BIT = 0x1, 0x10


def num(v):
    try:
        return float(v)
    except ValueError:
        return None


def rank(xs):
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    r = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        for k in range(i, j + 1):
            r[order[k]] = (i + j) / 2.0
        i = j + 1
    return r


def spearman(a, b):
    if len(a) < 3:
        return float("nan")
    ra, rb = rank(a), rank(b)
    ma, mb = statistics.fmean(ra), statistics.fmean(rb)
    num_ = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    den = (sum((x - ma) ** 2 for x in ra) * sum((y - mb) ** 2 for y in rb)) ** 0.5
    return num_ / den if den else float("nan")


def pct(xs, p):
    s = sorted(xs)
    return s[min(len(s) - 1, int(p * (len(s) - 1) + 0.5))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("log")
    ap.add_argument("--stage", help="only executables whose name contains this")
    ap.add_argument("--top", type=int, default=0, help="list the N largest shaders per stage")
    a = ap.parse_args()

    pipelines = 0
    defs = {}
    # (exe name) -> {shader hash: (head dict, stats dict)}
    per_stage = defaultdict(dict)
    with open(a.log, errors="replace") as f:
        for line in f:
            if "[port-pso-stats-def]" in line:
                m = re.search(r"\[port-pso-stats-def\] (.*?): (\S+) = (.*)$", line)
                if m:
                    defs[(m.group(1), m.group(2))] = m.group(3).strip()
                continue
            m = HEAD_RE.search(line)
            if not m:
                continue
            pipelines += 1
            head = dict(KV_RE.findall(m.group(1)))
            for part in m.group(2).split(";"):
                e = EXE_RE.match(part)
                if not e:
                    continue
                name, stages = e.group(1).strip(), int(e.group(2), 16)
                if a.stage and a.stage not in name:
                    continue
                stats = {k: num(v) for k, v in KV_RE.findall(e.group(4))}
                if stages & VS_BIT:
                    key, spv, regs, dyn, labels = (head.get("vs"), head.get("vs_spv"),
                                                   head.get("vs_regs"), head.get("vs_dyn"),
                                                   head.get("vs_labels"))
                elif stages & FS_BIT:
                    key, spv, regs, dyn, labels = (head.get("ps"), head.get("ps_spv"),
                                                   head.get("ps_regs"), head.get("ps_dyn"),
                                                   head.get("ps_labels"))
                else:
                    key, spv, regs, dyn, labels = (f"{head.get('vs')}/{head.get('ps')}", "0",
                                                   "0", "0", "0")
                if key in per_stage[name]:
                    continue
                per_stage[name][key] = (
                    {"spv": float(spv or 0), "regs": float(regs or 0), "dyn": int(dyn or 0),
                     "labels": int(labels or 0)}, stats)

    print(f"pipelines with stats: {pipelines}")
    if defs:
        print("\n== stat definitions (driver)")
        for (exe, name), d in sorted(defs.items()):
            print(f"  {exe}: {name} = {d}")
    for name, shaders in sorted(per_stage.items()):
        print(f"\n== {name}: {len(shaders)} unique shaders")
        stat_names = sorted({k for _, st in shaders.values() for k in st})
        spv = [h["spv"] for h, _ in shaders.values()]
        if any(spv):
            print(f"  guest SPIR-V bytes: median {statistics.median(spv):.0f} "
                  f"p90 {pct(spv, 0.9):.0f} max {max(spv):.0f}")
        print(f"  {'stat':<34}{'n':>6}{'median':>12}{'p90':>12}{'max':>12}{'nonzero':>9}"
              f"{'rho(spv)':>10}")
        for s in stat_names:
            pairs = [(st[s], h["spv"]) for h, st in shaders.values()
                     if st.get(s) is not None]
            if not pairs:
                continue
            xs = [p[0] for p in pairs]
            nz = sum(1 for x in xs if x)
            rho = spearman(xs, [p[1] for p in pairs]) if any(spv) else float("nan")
            flag = "  <-- spill-like" if any(w in s.lower() for w in SPILL_WORDS) and nz else ""
            print(f"  {s:<34}{len(xs):>6}{statistics.median(xs):>12.1f}{pct(xs, 0.9):>12.1f}"
                  f"{max(xs):>12.1f}{nz:>9}{rho:>10.2f}{flag}")
        for label, pred in (("dyn=1", lambda h: h["dyn"] == 1), ("dyn=0", lambda h: h["dyn"] == 0),
                            ("labels>0", lambda h: h["labels"] > 0),
                            ("labels=0", lambda h: h["labels"] == 0)):
            sub = [(h, st) for h, st in shaders.values() if pred(h)]
            if not sub or len(sub) == len(shaders):
                continue
            meds = []
            for s in stat_names:
                xs = [st[s] for _, st in sub if st.get(s) is not None]
                if xs:
                    meds.append(f"{s}={statistics.median(xs):g}")
            print(f"  [{label}] n={len(sub)} medians: " + " ".join(meds))
        if a.top:
            big = sorted(shaders.items(), key=lambda kv: -kv[1][0]["spv"])[: a.top]
            for key, (h, st) in big:
                print(f"  top {key} spv={h['spv']:.0f} regs={h['regs']:.0f} dyn={h['dyn']} "
                      f"labels={h['labels']} " + " ".join(f"{k}={v:g}" for k, v in st.items()
                                                          if v is not None))
    if not pipelines:
        print("no [port-pso-stats] lines found", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
