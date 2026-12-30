#!/usr/bin/env python3
"""Pull a Thor run log and summarize it without reading the raw ~2.5 MB file.

Usage (from the project root):
  python3 scripts/android/thor_log.py pull [NNN] [--expect-tag TAG]   # adb pull (latest by default) + digest
  python3 scripts/android/thor_log.py list                            # logs on the device
  python3 scripts/android/thor_log.py digest LOG [--min-draws N] [--expect-tag TAG] [--all] [--from T] [--to T] [--by-arm]
  python3 scripts/android/thor_log.py rpseq LOG [--from T] [--to T] [--by-arm]   # T-019 dumps: main-RT GPU, largest pass
  python3 scripts/android/thor_log.py window LOG HH:MM:SS             # every perf line of the nearest window
  python3 scripts/android/thor_log.py grep LOG TAG [--from T] [--to T] [--limit N]

Pulled logs go to port/out/thor-logs/ (gitignored). Next to each log the script
writes NAME.summary.log holding only the [port-build], [port-perf*], [port-spike]
and [port-discovery] lines, with the date, level and thread prefix removed.
The digest printed to stdout is meant to be small enough to paste into context.
"""
import argparse
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LOCAL_DIR = os.path.join(ROOT, "port", "out", "thor-logs")
DEVICE_DIR = "/sdcard/toohuman/user/logs"

KEEP_RE = re.compile(r"\[port-(build|perf[a-z0-9-]*|spike|discovery|shm-split[a-z-]*)\]")
LINE_RE = re.compile(r"^\[\d{4}-\d\d-\d\d (\d\d:\d\d:\d\d\.\d{3})\][^\[]*(?:\[[^\]]*\]\s*)*?(\[port-[a-z0-9-]+\])\s?(.*)$")
# draws/f band edges for grouping windows into scene segments
# (menus <100, light 100-999, cutscene 1000-2999, bridge 3000-5999, attract 6000+).
BANDS = (100, 1000, 3000, 6000)


def rel(path):
    r = os.path.relpath(path, ROOT)
    return path if r.startswith("..") else r


def secs(t):
    h, m, s = t.split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def parse(path):
    """Yield (time_str, tag, body) for kept lines."""
    with open(path, "r", errors="replace") as f:
        for raw in f:
            if not KEEP_RE.search(raw):
                continue
            m = LINE_RE.match(raw.rstrip("\n"))
            if not m:
                continue
            yield m.group(1), m.group(2)[1:-1], m.group(3)


def kv(body, key, unit=""):
    m = re.search(r"(?:^|[\s\[(|])" + re.escape(key) + r"=([-\d.]+)" + re.escape(unit), body)
    return float(m.group(1)) if m else None


def fmt(v, w=5, d=1):
    return ("{:>" + str(w) + "." + str(d) + "f}").format(v) if v is not None else " " * (w - 1) + "-"


def write_summary(path, rows):
    out = re.sub(r"\.log$", "", path) + ".summary.log"
    with open(out, "w") as f:
        for t, tag, body in rows:
            f.write("{} [{}] {}\n".format(t, tag, body))
    return out



# Session-drift check (Run 103z-2): slow device sessions burn more process CPU on the same
# screens. Thresholds from 7 sessions (Runs 103v-103z-2), so a Hypothesis, not a rule.
# Note (2026-12-26 audit): removed idle cp_idle check because faster CP code (#757/#763/T-055)
# increases cp_idle naturally; judge FAST/SLOW by menu/attract proc_cpu and sched_boost.
SESSION_CHECKS = (  # (label, draws/f lo, hi, value, fast max, slow min)
    ("menu (2 d/f) proc_cpu", 1, 3, "proc", 132, 138),
    ("attract (~1,930 d/f) proc_cpu", 1880, 1990, "proc", 158, 164),
)


def session_check(windows):
    out = []
    for label, lo, hi, key, fast_max, slow_min in SESSION_CHECKS:
        vals = []
        for w in windows:
            m = re.search(r"draws=\d+\((\d+)/f\)", w["perf"])
            if not m or not lo <= int(m.group(1)) <= hi:
                continue
            if key == "proc":
                v = re.search(r"proc_cpu=([\d.]+)%", w.get("port-perf-sys", ""))
            else:
                v = re.search(r"cp_idle=([\d.]+)ms", w["perf"])
            if v and float(v.group(1)) > 0:
                vals.append(float(v.group(1)))
        if len(vals) < 3:
            continue
        med = sorted(vals)[len(vals) // 2]
        verdict = "FAST" if med <= fast_max else "SLOW" if med >= slow_min else "unclear"
        out.append("  {:<32} median {:6.1f} over {:>2} windows -> {} (fast <= {}, slow >= {})".format(
            label, med, len(vals), verdict, fast_max, slow_min))
    if out:
        print("\n== session check (SLOW = consider snapshot + reboot before the benchmark)")
        print("\n".join(out))

def med(vals):
    vals = sorted(v for v in vals if v is not None)
    return vals[len(vals) // 2] if vals else None


def print_by_arm(recs, filt=""):
    """T-023: per-arm medians over the selected windows, settle windows excluded."""
    ab = [r for r in recs if r["arm"]]
    print("\n== by arm ({}; settle=1 windows dropped)".format(filt.lstrip(", ") or "all windows"))
    if not ab:
        print("  no [port-perf-ab] lines in the selected windows")
        return
    bad = [r for r in ab if not r["ab_ok"]]
    if bad:
        print("  !! {} windows with ok=0: the switch did NOT change {} (first {})".format(
            len(bad), bad[0]["cvar"], bad[0]["t"]))
    arms = sorted(set(r["arm"] for r in ab))
    print("  arm  value            #w  settle   p50   p90   gpu  busy    d/f   frames  ok")
    for a in arms:
        rs = [r for r in ab if r["arm"] == a]
        keep = [r for r in rs if not r["settle"]]
        dpf = med([r["dpf"] for r in keep])
        print("  {:<4} {:<15} {:>3} {:>7} {} {} {} {} {:>6} {:>8} {:>3}".format(
            a, rs[0]["val"][:15], len(keep), len(rs) - len(keep),
            fmt(med([r["p50"] for r in keep])), fmt(med([r["p90"] for r in keep])),
            fmt(med([r["gpu"] for r in keep])), fmt(med([r["busy"] for r in keep])),
            int(dpf) if dpf is not None else "-", sum(r["frm"] for r in keep),
            "yes" if all(r["ab_ok"] for r in rs) else "NO"))
    dpfs = set(r["dpf"] for r in ab if not r["settle"])
    if len(dpfs) > 1:
        print("  note: draws/f varies across windows ({}..{}): check the scene matches per arm".format(
            min(dpfs), max(dpfs)))


RPSEQ_HDR = re.compile(r"\[port-rp-seq\] (.*)$")
RPSEQ_PASS = re.compile(r"\[port-rp-seq-pass\] i=(\d+) (\S*rt\[0x[0-9A-Fa-f]+|swap)\S* .*?gpu=([-\d.]+)ms d=(\d+)")
TIME_RE = re.compile(r"^\[\d{4}-\d\d-\d\d (\d\d:\d\d:\d\d\.\d{3})\]")


def cmd_rpseq(path, t_from=None, t_to=None, by_arm=False, min_main=1):
    """T-019/T-023: one row per [port-rp-seq] dump with main-RT passes; per-arm medians."""
    dumps = []
    cur = None
    with open(path, "r", errors="replace") as f:
        for raw in f:
            if "[port-rp-seq" not in raw:
                continue
            tm = TIME_RE.match(raw)
            t = tm.group(1) if tm else "?"
            h = RPSEQ_HDR.search(raw)
            if h:
                b = h.group(1)
                arm = re.search(r"ab=(\S+) ab_settle=(\d)", b)
                cur = {"t": t, "main": int(kv(b, "main") or 0), "main_gpu": kv(b, "main_gpu", "ms"),
                       "draws": int(kv(b, "draws") or 0),
                       "arm": arm.group(1) if arm and arm.group(1) != "-" else None,
                       "settle": bool(arm and arm.group(2) == "1"), "big": None}
                dumps.append(cur)
                continue
            p = RPSEQ_PASS.search(raw)
            if p and cur is not None and p.group(2) == "rt[0x0C84000":
                ms, d = float(p.group(3)), int(p.group(4))
                if ms >= 0 and (cur["big"] is None or ms > cur["big"][1]):
                    cur["big"] = (int(p.group(1)), ms, d)
    sel = [x for x in dumps if x["main"] >= min_main and
           not (t_from and secs(x["t"]) < secs(t_from)) and not (t_to and secs(x["t"]) > secs(t_to))]
    print("== rp-seq dumps with main-RT passes: {} (of {} total)".format(len(sel), len(dumps)))
    print("  time          arm  settle  draws  main  main_gpu  largest(i, ms, draws)")
    for x in sel:
        big = "i={} {:.2f} ms d={}".format(*x["big"]) if x["big"] else "-"
        print("  {}  {:<4} {:>6} {:>6} {:>5} {:>9}  {}".format(
            x["t"], x["arm"] or "-", int(x["settle"]), x["draws"], x["main"], fmt(x["main_gpu"], 7, 2), big))
    if by_arm:
        print("\n== rp-seq by arm (settle dumps dropped)")
        armed = [x for x in sel if x["arm"]]
        if not armed:
            print("  no ab= fields in [port-rp-seq] (build before T-023, or the switch is off)")
            return
        print("  arm   #dumps  main_gpu  largest_ms  largest_draws")
        for a in sorted(set(x["arm"] for x in armed)):
            xs = [x for x in armed if x["arm"] == a and not x["settle"]]
            print("  {:<5} {:>6} {:>9} {:>11} {:>14}".format(
                a, len(xs), fmt(med([x["main_gpu"] for x in xs]), 7, 2),
                fmt(med([x["big"][1] for x in xs if x["big"]]), 7, 2),
                med([x["big"][2] for x in xs if x["big"]]) or "-"))


def cmd_digest(path, min_draws=0, expect_tag=None, show_all=False, t_from=None, t_to=None, by_arm=False):
    rows = list(parse(path))
    summary = write_summary(path, rows)
    size = os.path.getsize(path)
    print("log: {} ({:.1f} MB)  summary: {} ({} lines)".format(
        rel(path), size / 1e6, rel(summary), len(rows)))

    builds = [(t, b) for t, tag, b in rows if tag == "port-build"]
    print("\n== build")
    for t, b in builds:
        print("  {} {}".format(t, b))
    if not builds:
        print("  !! no [port-build] line: wrong binary or log truncated")
    if expect_tag:
        ok = any("build_tag={}".format(expect_tag) in b for _, b in builds)
        print("  expect build_tag={}: {}".format(expect_tag, "OK" if ok else "!! MISMATCH"))

    counts = {}
    for _, tag, _ in rows:
        counts[tag] = counts.get(tag, 0) + 1
    print("\n== tag counts")
    print("  " + "  ".join("{}={}".format(k, counts[k]) for k in sorted(counts)))

    disc = set()
    for _, tag, b in rows:
        if tag == "port-discovery":
            m = re.search(r"0x[0-9A-Fa-f]{8}", b)
            if m:
                disc.add(m.group(0).upper())
    print("\n== discovery: {} unique addresses".format(len(disc)))

    spikes = []
    for t, tag, b in rows:
        if tag == "port-spike":
            dt = kv(b, "dt", "ms")
            if dt is not None:
                spikes.append((dt, t, b))
    print("\n== spikes: {} total, {} >100ms, {} >200ms; top 8:".format(
        len(spikes), sum(1 for s in spikes if s[0] > 100), sum(1 for s in spikes if s[0] > 200)))
    for dt, t, b in sorted(spikes, reverse=True)[:8]:
        print("  {} {}".format(t, b))

    # One row per [port-perf] window; attach the cp/present/sys lines that follow it.
    windows = []
    cur = None
    prime_cpus = None  # T-014: CPUs of the fastest policy, from the latest [port-perf-topo]
    for t, tag, b in rows:
        if tag == "port-perf-topo":
            pols = [(int(m.group(4)), int(m.group(2)), int(m.group(3)))
                    for m in re.finditer(r"policy(\d+)=(\d+)-(\d+) max=(\d+)", b)]
            if pols:
                _, lo, hi = max(pols)
                prime_cpus = (lo, hi)
        elif tag == "port-perf":
            cur = {"t": t, "perf": b, "prime": prime_cpus}
            windows.append(cur)
        elif cur is not None and tag in ("port-perf-cp", "port-perf-present", "port-perf-sys",
                                         "port-perf-hist", "port-perf-cpcpu", "port-perf-place",
                                         "port-perf-gpuclk", "port-perf-xfer", "port-perf-xfer-gpu",
                                         "port-perf-xfer-pairs", "port-perf-xfer-guest",
                                         "port-perf-ab"):
            cur.setdefault(tag, b)
    first_prime = next((w["prime"] for w in windows if w["prime"]), prime_cpus)
    for w in windows:
        if w["prime"] is None:
            w["prime"] = first_prime
    session_check(windows)
    recs = []
    for w in windows:
        p = w["perf"]
        m = re.search(r"draws=\d+\((\d+)/f\)", p)
        dpf = int(m.group(1)) if m else 0
        if dpf < min_draws:
            continue
        if (t_from and secs(w["t"]) < secs(t_from)) or (t_to and secs(w["t"]) > secs(t_to)):
            continue
        cp = w.get("port-perf-cp", "")
        pr = w.get("port-perf-present", "")
        mm = re.search(r"mode\[ui=(\d+) guest=(\d+)", pr)
        temp = re.search(r"temp=([\d.]+)C", w.get("port-perf-sys", ""))
        low = re.search(r"1%_low=[\d.]+fps\(([\d.]+)ms\)", w.get("port-perf-hist", ""))
        hm = re.search(
            r"<=17ms=(\d+)\s+<=34ms=(\d+)\s+<=50ms=(\d+)\s+<=67ms=(\d+)\s+<=100ms=(\d+)\s+>100ms=(\d+)",
            w.get("port-perf-hist", ""))
        hist_b = [int(x) for x in hm.groups()] if hm else None
        cp7 = None  # T-014: CP swaps on the prime policy, %
        cc = re.search(r"swaps=(\d+) cpu=([\d/]+)", w.get("port-perf-cpcpu", ""))
        if cc and w["prime"] and int(cc.group(1)) > 0:
            hist = [int(x) for x in cc.group(2).split("/")]
            lo, hi = w["prime"]
            cp7 = 100.0 * sum(hist[lo:hi + 1]) / int(cc.group(1))
        gm = re.search(r"mhz=(\d+)/", w.get("port-perf-gpuclk", ""))
        ab = re.search(r"arm=(\S+) idx=\d+ cvar=(\S+) val=(\S+) win=\d+ settle=(\d) ok=(\d)",
                       w.get("port-perf-ab", ""))  # T-023
        recs.append({
            "arm": ab.group(1) if ab else None, "val": ab.group(3) if ab else None,
            "cvar": ab.group(2) if ab else None,
            "settle": ab.group(4) == "1" if ab else False, "ab_ok": ab.group(5) == "1" if ab else True,
            "t": w["t"], "frm": int(kv(p, "frames") or 0), "dpf": dpf,
            "p50": kv(p, "p50", "ms"), "p90": kv(p, "p90", "ms"), "max": kv(p, "max", "ms"),
            "gpu": kv(p, "gpu", "ms"), "pm4": kv(p, "pm4", "ms"), "busy": kv(cp, "busy", "ms"),
            "wait": kv(cp, "waits", "ms"), "pres": kv(p, "pres", "ms"),
            "mode": "{}/{}".format(mm.group(1), mm.group(2)) if mm else "-",
            "temp": float(temp.group(1)) if temp else None,
            "low": float(low.group(1)) if low else None,
            "hist": hist_b,
            "cp7": cp7, "gmhz": float(gm.group(1)) if gm else None,
        })

    hdr = "frm  p50   p90   max   gpu    d/f   pm4  busy  wait  pres  mode(ui/g)  temp  1%low  cp7%  gmhz"

    def row(r):
        return "{:>4} {} {} {} {} {:>6} {} {} {} {} {:>10} {} {} {} {}".format(
            r["frm"], fmt(r["p50"]), fmt(r["p90"]), fmt(r["max"]), fmt(r["gpu"]), r["dpf"],
            fmt(r["pm4"]), fmt(r["busy"]), fmt(r["wait"]), fmt(r["pres"]), r["mode"],
            fmt(r["temp"]), fmt(r["low"], 6), fmt(r["cp7"], 5, 0), fmt(r["gmhz"], 5, 0))

    filt = ", draws/f >= {}".format(min_draws) if min_draws else ""
    if t_from or t_to:
        filt += ", {}..{}".format(t_from or "start", t_to or "end")
    if show_all:
        print("\n== windows ({} shown{})".format(len(recs), filt))
        print("  time         " + hdr)
        for r in recs:
            print("  {} {}".format(r["t"], row(r)))
    else:
        # Consecutive windows in the same draws/f band form one segment (scene fingerprint).
        def band(d):
            return sum(d >= b for b in BANDS)

        segs = []
        for r in recs:
            if segs and band(segs[-1][-1]["dpf"]) == band(r["dpf"]):
                segs[-1].append(r)
            else:
                segs.append([r])

        print("\n== segments ({} windows -> {} segments{}; medians, max=max, temp=max)".format(
            len(recs), len(segs), filt))
        print("  from         to           #w   " + hdr)
        for s in segs:
            agg = {"frm": sum(r["frm"] for r in s), "mode": s[-1]["mode"],
                   "max": max((r["max"] for r in s if r["max"] is not None), default=None),
                   "temp": max((r["temp"] for r in s if r["temp"] is not None), default=None),
                   "dpf": int(med([r["dpf"] for r in s]))}
            for k in ("p50", "p90", "gpu", "pm4", "busy", "wait", "pres", "low", "cp7", "gmhz"):
                agg[k] = med([r[k] for r in s])
            print("  {} {} {:>3}  {}".format(s[0]["t"], s[-1]["t"], len(s), row(agg)))
    if by_arm:
        print_by_arm(recs, filt)
    # Audit 2026-12-29 §7: pooled frame shares, parked-camera detection, worst 10s fps.
    if len(recs) >= 5 and any(r["hist"] for r in recs):
        parked = [False] * len(recs)
        i = 0
        while i < len(recs):
            j = i + 1
            while j < len(recs) and recs[j]["dpf"] == recs[i]["dpf"] and recs[i]["dpf"] >= 500:
                j += 1
            if j - i >= 5:  # >= 10s identical draws/f
                for k in range(i, j):
                    parked[k] = True
            i = j
        def pool(idxs):
            h = [0] * 6
            for idx in idxs:
                if recs[idx]["hist"]:
                    for b in range(6):
                        h[b] += recs[idx]["hist"][b]
            return h
        expl_i = [k for k, r in enumerate(recs) if 500 <= r["dpf"] <= 5500 and not parked[k]]
        heav_i = [k for k, r in enumerate(recs) if r["dpf"] > 5500 and not parked[k]]
        park_i = [k for k, r in enumerate(recs) if parked[k]]
        print("\n== audit summary (§7: pooled frames, parked >=10s excluded from active)")
        for lbl, idxs in (("Exploration (<=5.5K)", expl_i), ("Heavy (>5.5K)", heav_i), ("Parked (>=10s const d/f)", park_i)):
            h = pool(idxs)
            tot = sum(h)
            if not tot:
                continue
            print("  {:24s} {:>3}w {:>6}f | <=17={:4.1f}% <=34={:5.1f}% <=50={:5.1f}% >50={:4.1f}%".format(
                lbl, len(idxs), tot, 100*h[0]/tot, 100*(h[0]+h[1])/tot,
                100*(h[0]+h[1]+h[2])/tot, 100*(h[3]+h[4]+h[5])/tot))
        # Worst 10s (5 consecutive active 3D windows)
        worst_fps, worst_t = None, None
        for k in range(len(recs) - 4):
            win5 = range(k, k + 5)
            if all(recs[m]["dpf"] >= 500 and not parked[m] for m in win5):
                dt = secs(recs[k + 4]["t"]) - secs(recs[k]["t"])
                if dt > 0:
                    fps10 = sum(recs[m]["frm"] for m in range(k + 1, k + 5)) / dt
                    if worst_fps is None or fps10 < worst_fps:
                        worst_fps, worst_t = fps10, recs[k]["t"]
        if worst_fps is not None:
            print("  Worst 10s active 3D: {:.1f} fps at {}".format(worst_fps, worst_t))
    print("\nNext: window LOG HH:MM:SS for full lines of one window; grep LOG TAG --from/--to;"
          " digest --all for every window.")


def cmd_window(path, at):
    rows = list(parse(path))
    perf_times = [secs(t) for t, tag, _ in rows if tag == "port-perf"]
    if not perf_times:
        sys.exit("no [port-perf] lines")
    target = secs(at)
    i = min(range(len(perf_times)), key=lambda k: abs(perf_times[k] - target))
    start = perf_times[i] - 0.1
    end = perf_times[i + 1] - 0.1 if i + 1 < len(perf_times) else start + 2.5
    for t, tag, b in rows:
        s = secs(t)
        if start <= s < end and tag.startswith("port-perf"):
            print("{} [{}] {}".format(t, tag, b))


def cmd_grep(path, tag, t_from=None, t_to=None, limit=40):
    n = 0
    total = 0
    for t, tg, b in parse(path):
        if tg != tag:
            continue
        s = secs(t)
        if t_from and s < secs(t_from):
            continue
        if t_to and s > secs(t_to):
            continue
        total += 1
        if n < limit:
            print("{} [{}] {}".format(t, tg, b))
            n += 1
    if total > n:
        print("... {} more (raise --limit or narrow --from/--to)".format(total - n))


def adb(*args):
    return subprocess.run(["adb"] + list(args), check=True, capture_output=True, text=True).stdout


def device_logs():
    names = re.findall(r"toohuman_(\d+)\.log", adb("shell", "ls", DEVICE_DIR))
    return sorted(set(names), key=int)


def cmd_list():
    out = adb("shell", "ls", "-l", DEVICE_DIR)
    print(out.rstrip())


def cmd_pull(num=None, expect_tag=None, min_draws=0):
    if num is None:
        logs = device_logs()
        if not logs:
            sys.exit("no toohuman_NNN.log in " + DEVICE_DIR)
        num = logs[-1]
    name = "toohuman_{}.log".format(num)
    os.makedirs(LOCAL_DIR, exist_ok=True)
    local = os.path.join(LOCAL_DIR, name)
    adb("pull", "{}/{}".format(DEVICE_DIR, name), local)
    cmd_digest(local, min_draws, expect_tag)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pull")
    p.add_argument("num", nargs="?")
    p.add_argument("--expect-tag")
    p.add_argument("--min-draws", type=int, default=0)
    sub.add_parser("list")
    d = sub.add_parser("digest")
    d.add_argument("log")
    d.add_argument("--expect-tag")
    d.add_argument("--min-draws", type=int, default=0)
    d.add_argument("--all", action="store_true", help="one row per window instead of segments")
    d.add_argument("--from", dest="t_from")
    d.add_argument("--to", dest="t_to")
    d.add_argument("--by-arm", action="store_true", help="T-023: per-arm medians ([port-perf-ab])")
    r = sub.add_parser("rpseq")
    r.add_argument("log")
    r.add_argument("--from", dest="t_from")
    r.add_argument("--to", dest="t_to")
    r.add_argument("--by-arm", action="store_true")
    w = sub.add_parser("window")
    w.add_argument("log")
    w.add_argument("at")
    g = sub.add_parser("grep")
    g.add_argument("log")
    g.add_argument("tag")
    g.add_argument("--from", dest="t_from")
    g.add_argument("--to", dest="t_to")
    g.add_argument("--limit", type=int, default=40)
    a = ap.parse_args()
    try:
        if a.cmd == "pull":
            cmd_pull(a.num, a.expect_tag, a.min_draws)
        elif a.cmd == "list":
            cmd_list()
        elif a.cmd == "digest":
            cmd_digest(os.path.abspath(a.log), a.min_draws, a.expect_tag, a.all, a.t_from, a.t_to,
                       a.by_arm)
        elif a.cmd == "rpseq":
            cmd_rpseq(a.log, a.t_from, a.t_to, a.by_arm)
        elif a.cmd == "window":
            cmd_window(a.log, a.at)
        elif a.cmd == "grep":
            cmd_grep(a.log, a.tag.strip("[]"), a.t_from, a.t_to, a.limit)
    except subprocess.CalledProcessError as e:
        sys.exit("adb failed: {}".format((e.stderr or "").strip() or e))


if __name__ == "__main__":
    main()
