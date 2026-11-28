#!/usr/bin/env python3
"""T-046: join per-shader draw counts ([port-shader-draws-pair]) with driver shader statistics
([port-pso-stats], T-043), to see which shaders the main RT actually draws.

Usage: python3 scripts/android/shader_draws.py LOG [--stats LOG2] [--from HH:MM:SS] [--to HH:MM:SS]
                                               [--top N] [--scope main|other|all]

LOG holds the draw counts (cvar perf_shader_draws_period_s > 0). The stats come from LOG too unless
--stats names another log (same build family; shaders are matched by guest ucode hash).
Dumps inside [--from, --to] are averaged (per-frame rates weighted by each dump's frame count).
"""
import argparse
import re
import sys
from collections import defaultdict

TS_RE = re.compile(r"^\[\d{4}-\d\d-\d\d (\d\d:\d\d:\d\d)")
HEAD_RE = re.compile(r"\[port-shader-draws\] frames=(\d+) ")
PAIR_RE = re.compile(r"\[port-shader-draws-pair\] vs=(\w+) ps=(\w+) main=([\d.]+)/f "
                     r"main_verts=([\d.]+)/f other=([\d.]+)/f other_verts=([\d.]+)/f")
STATS_RE = re.compile(r"\[port-pso-stats\] (vs=\S+ .*?) \| (.*)$")
KV_RE = re.compile(r"(\w+)=([0-9A-Fa-f.]+)")
STAT_KEYS = ("Instruction_count_all", "Scratch_memory_usage_per_shader_instance",
             "Overall_register_footprint_per_shader_instance",
             "Shader_processor_utilization_percentage", "Texture_read_instruction_count",
             "Flow_control_instruction_count")
SHORT = {"Instruction_count_all": "instr", "Scratch_memory_usage_per_shader_instance": "scratch",
         "Overall_register_footprint_per_shader_instance": "regs",
         "Shader_processor_utilization_percentage": "util",
         "Texture_read_instruction_count": "tex", "Flow_control_instruction_count": "flow"}


def load_stats(path):
    vs, ps = {}, {}
    with open(path, errors="replace") as f:
        for line in f:
            m = STATS_RE.search(line)
            if not m:
                continue
            head = dict(re.findall(r"(\w+)=(\S+)", m.group(1)))
            for part in m.group(2).split(";"):
                if ":" not in part:
                    continue
                name, body = part.split(":", 1)
                st = {k: float(v) for k, v in KV_RE.findall(body) if k in STAT_KEYS}
                if "Vertex_Shader" in name and head["vs"] not in vs:
                    st["labels"] = float(head.get("vs_labels", 0))
                    st["spv"] = float(head.get("vs_spv", 0))
                    vs[head["vs"]] = st
                elif "Fragment_Shader" in name and head["ps"] not in ps:
                    st["labels"] = float(head.get("ps_labels", 0))
                    st["spv"] = float(head.get("ps_spv", 0))
                    ps[head["ps"]] = st
    return vs, ps


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("log")
    ap.add_argument("--stats")
    ap.add_argument("--from", dest="t0")
    ap.add_argument("--to", dest="t1")
    ap.add_argument("--top", type=int, default=15)
    ap.add_argument("--scope", default="main", choices=("main", "other", "all"))
    a = ap.parse_args()

    # Accumulate draw totals over dumps in range: rate * frames.
    tot_frames = 0
    pair = defaultdict(lambda: [0.0, 0.0, 0.0, 0.0])  # main, main_verts, other, other_verts
    cur_frames = None
    with open(a.log, errors="replace") as f:
        for line in f:
            t = TS_RE.match(line)
            ts = t.group(1) if t else None
            if ts and ((a.t0 and ts < a.t0) or (a.t1 and ts > a.t1)):
                if "[port-shader-draws" in line:
                    cur_frames = None
                continue
            m = HEAD_RE.search(line)
            if m:
                cur_frames = int(m.group(1))
                tot_frames += cur_frames
                continue
            m = PAIR_RE.search(line)
            if m and cur_frames:
                k = (m.group(1), m.group(2))
                for i in range(4):
                    pair[k][i] += float(m.group(3 + i)) * cur_frames
    if not tot_frames:
        print("no [port-shader-draws] dumps in range", file=sys.stderr)
        return 1
    vs_stats, ps_stats = load_stats(a.stats or a.log)
    idx = {"main": (0, 1), "other": (2, 3)}

    def weight(v):
        if a.scope == "all":
            return v[0] + v[2], v[1] + v[3]
        d, vt = idx[a.scope]
        return v[d], v[vt]

    per_vs = defaultdict(lambda: [0.0, 0.0])
    per_ps = defaultdict(lambda: [0.0, 0.0])
    for (vs, ps), v in pair.items():
        d, vt = weight(v)
        per_vs[vs][0] += d / tot_frames
        per_vs[vs][1] += vt / tot_frames
        per_ps[ps][0] += d / tot_frames
        per_ps[ps][1] += vt / tot_frames
    draws = sum(x[0] for x in per_vs.values())
    verts = sum(x[1] for x in per_vs.values())
    print(f"scope={a.scope} frames={tot_frames} draws={draws:.1f}/f verts={verts:.0f}/f "
          f"unique VS={sum(1 for x in per_vs.values() if x[0] > 0)} "
          f"PS={sum(1 for x in per_ps.values() if x[0] > 0)}")

    for label, per, stats in (("VS", per_vs, vs_stats), ("PS", per_ps, ps_stats)):
        used = [(k, x) for k, x in per.items() if x[0] > 0]
        used.sort(key=lambda kv: -kv[1][0])
        missing = sum(x[0] for k, x in used if k not in stats)
        w = lambda key, pred=lambda s: True: sum(  # noqa: E731
            x[0] for k, x in used if k in stats and pred(stats[k]))
        print(f"\n== {label}: {len(used)} used; draws without stats {missing:.1f}/f")
        print(f"  draws using scratch: {w('s', lambda s: s.get(SHORT_INV['scratch'], 0) > 0):.1f}/f"
              f" of {draws:.1f} ({100 * w('s', lambda s: s.get(SHORT_INV['scratch'], 0) > 0) / draws:.1f} %)")
        print(f"  draws with labels:   {w('l', lambda s: s.get('labels', 0) > 0):.1f}/f")
        wi = sum(x[0] * stats[k]["Instruction_count_all"] for k, x in used
                 if k in stats and "Instruction_count_all" in stats[k])
        wv = sum(x[1] * stats[k]["Instruction_count_all"] for k, x in used
                 if k in stats and "Instruction_count_all" in stats[k])
        print(f"  instructions x draws: {wi / 1e3:.0f} K/f; x vertices: {wv / 1e6:.1f} M/f "
              f"(draw-weighted mean {wi / max(draws, 1):.0f} instr)")
        acc = 0.0
        print(f"  {'hash':18}{'draws/f':>9}{'cum%':>6}{'verts/f':>10}" +
              "".join(f"{SHORT[k]:>8}" for k in STAT_KEYS) + f"{'labels':>7}")
        for k, x in used[: a.top]:
            acc += x[0]
            st = stats.get(k, {})
            print(f"  {k:18}{x[0]:9.1f}{100 * acc / draws:6.1f}{x[1]:10.0f}" +
                  "".join(f"{st.get(s, float('nan')):8.0f}" for s in STAT_KEYS) +
                  f"{st.get('labels', float('nan')):7.0f}")
    return 0


SHORT_INV = {v: k for k, v in SHORT.items()}

if __name__ == "__main__":
    sys.exit(main())
