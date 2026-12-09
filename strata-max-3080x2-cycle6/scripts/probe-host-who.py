# probe-host-who.py — Proxmox HOST, только чтение /proc: кто грузит процессоры за 2 секунды (прирост utime+stime по потокам,
# сгруппировано по процессору, на котором поток выполнялся в конце интервала).
import collections, glob, time
CORES = (56, 58, 59, 52, 53, 60, 61, 62, 22, 42, 43, 47, 49, 0, 4, 18, 19, 20, 44, 46, 48)

def snap():
    d = {}
    for t in glob.glob("/proc/[0-9]*/task/[0-9]*/stat"):
        try:
            s = open(t).read()
        except Exception:
            continue
        f = s[s.rfind(")") + 1:].split()
        if len(f) > 36:
            d[t] = (int(f[11]) + int(f[12]), int(f[36]), s[s.find("(") + 1:s.rfind(")")])
    return d

print("now", time.strftime("%H:%M:%S"))
a = snap()
time.sleep(2.0)
b = snap()
use, who = collections.Counter(), collections.defaultdict(collections.Counter)
for t, (ticks, psr, comm) in b.items():
    if t in a and ticks > a[t][0]:
        p = t.split("/")
        use[psr] += ticks - a[t][0]
        who[psr]["%s pid=%s tid=%s" % (comm, p[3], p[5])] += ticks - a[t][0]
for c in CORES:
    print("cpu%-2d занято %3d%% из 100%% за 2 с: %s" % (c, use[c] * 100 // 200, "; ".join("%s %d%%" % (k, v * 100 // 200) for k, v in who[c].most_common(4)) or "-"))
