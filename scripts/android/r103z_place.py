import re, sys, statistics as st
S = sys.argv[1]; t0, t1 = sys.argv[2], sys.argv[3]
def secs(t): h,m,s=t.split(":"); return int(h)*3600+int(m)*60+float(s)
wins=[]; cur=None
for line in open(S):
    m=re.match(r"(\S+) \[(port-[a-z0-9-]+)\] (.*)", line.rstrip("\n"))
    if not m: continue
    t,tag,b=m.groups()
    if tag=="port-perf":
        cur={"t":t,"perf":b}; wins.append(cur)
    elif cur is not None: cur.setdefault(tag,b)
W=[w for w in wins if secs(t0)<=secs(w["t"])<=secs(t1) and "(4305/f)" in w["perf"]]
rows=[]
for w in W:
    busy=float(re.search(r"busy=([\d.]+)ms",w["port-perf-cp"]).group(1))
    cpi=float(re.search(r"cp_idle=([\d.]+)ms",w["perf"]).group(1))
    cc=re.search(r"swaps=(\d+) cpu=([\d/]+) migr=(\d+)",w.get("port-perf-cpcpu",""))
    h=[int(x) for x in cc.group(2).split("/")]; sw=int(cc.group(1))
    p7=100*h[7]/sw; mid=100*sum(h[3:7])/sw; lit=100*sum(h[0:3])/sw
    hist=re.search(r"<=34ms=(\d+) <=50ms=(\d+) <=67ms=(\d+) <=100ms=(\d+)",w["port-perf-hist"])
    b67=int(hist.group(3)); fr=sum(int(x) for x in hist.groups())
    pc=re.search(r"proc_cpu=([\d.]+)%",w.get("port-perf-sys","")); pc=float(pc.group(1)) if pc else None
    g=re.search(r"mhz=(\d+)/(\d+)/(\d+) busy=(\d+)/(\d+)/(\d+)",w.get("port-perf-gpuclk",""))
    pl=w.get("port-perf-place","")
    rows.append(dict(t=w["t"],busy=busy,cpi=cpi,p7=p7,mid=mid,lit=lit,migr=int(cc.group(3)),sw=sw,b67=b67,fr=fr,pc=pc,
                     gmed=int(g.group(1)) if g else None,gmin=int(g.group(2)) if g else None,gbusy=int(g.group(4)) if g else None,pl=pl))
print("windows",len(rows))
for r in rows: print(r["t"],"busy %.1f cp_idle %3.0f p7 %3.0f mid %3.0f lit %2.0f migr %2d  67ms %d/%d proc %s gpu %s/%s busy%% %s"%(r["busy"],r["cpi"],r["p7"],r["mid"],r["lit"],r["migr"],r["b67"],r["fr"],r["pc"],r["gmed"],r["gmin"],r["gbusy"]))
def grp(name,sel):
    g=[r for r in rows if sel(r)]
    if not g: print(name,"n=0"); return
    print("%-14s n=%2d busy med %.2f mean %.2f | cp_idle med %.0f | 67ms share %.1f%%"%(name,len(g),st.median(r["busy"] for r in g),st.mean(r["busy"] for r in g),st.median(r["cpi"] for r in g),100*sum(r["b67"] for r in g)/sum(r["fr"] for r in g)))
grp("p7>=90",lambda r:r["p7"]>=90); grp("70<=p7<90",lambda r:70<=r["p7"]<90); grp("p7<70",lambda r:r["p7"]<70)
xs=[r["p7"] for r in rows]; ys=[r["busy"] for r in rows]
mx,my=st.mean(xs),st.mean(ys)
cov=sum((x-mx)*(y-my) for x,y in zip(xs,ys)); vx=sum((x-mx)**2 for x in xs); vy=sum((y-my)**2 for y in ys)
print("pearson r(p7,busy)=%.2f slope=%.3f ms per prime-%% "%(cov/(vx*vy)**.5, cov/vx))
print("total swaps",sum(r["sw"] for r in rows),"prime share %.1f%%"%(100*sum(r["p7"]*r["sw"] for r in rows)/100/sum(r["sw"] for r in rows)))
print("gpu mhz med per-window set",sorted(set(r["gmed"] for r in rows)),"min",min(r["gmin"] for r in rows))
# guest threads: aggregate placement per thread name across windows
agg={}
for r in rows:
    for m in re.finditer(r"\| (.+?)\((\d+)\):cpu=([\d/]+) run=(\d+)%",r["pl"]):
        name=m.group(1).strip()+"("+m.group(2)+")"; h=[int(x) for x in m.group(3).split("/")]
        a=agg.setdefault(name,[0]*8+[0,0]); 
        for i in range(8): a[i]+=h[i]
        a[8]+=1; a[9]+=int(m.group(4))
for name,a in sorted(agg.items(),key=lambda kv:-kv[1][8]):
    tot=sum(a[:8]) or 1
    print("%-28s wins %2d  little %3.0f%% mid %3.0f%% prime %3.0f%% run %3.0f%%"%(name,a[8],100*sum(a[0:3])/tot,100*sum(a[3:7])/tot,100*a[7]/tot,a[9]/a[8]))
