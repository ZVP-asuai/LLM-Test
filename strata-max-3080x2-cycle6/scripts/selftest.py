#!/usr/bin/env python3
# selftest.py <журнал движка> — проверка разбора на РЕАЛЬНЫХ строках движка (только чтение):
# (1) стартовые сообщения последнего экземпляра; (2) доля строк запросов, которые разбираются регулярными выражениями.
import importlib.util, sys
spec = importlib.util.spec_from_file_location("probe", "/root/strata-research-20261208/c6/c6-probe.py")
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)
raw = open(sys.argv[1], "rb").read().decode("utf-8", "replace").splitlines()
starts = [i for i, x in enumerate(raw) if "pool workers on logical processors" in x]
s = starts[-1]
first_req = next(i for i in range(s, len(raw)) if raw[i].startswith("strata serve: prompt"))
print("== startup of the last instance (log line %d):" % (s + 1))
for k, v in probe.startup("\n".join(raw[s:first_req])).items():
    print("  %-8s %s" % (k, v))
tot = ok = done_ok = done_tot = 0
for ln in raw[s:]:
    if ln.startswith("strata serve: prompt ") and ln[20:21].isdigit():
        tot += 1
        e = probe.parse_engine([ln])
        ok += "tok_s" in e and "generated" in e and "drafts_ok" in e
        if not ("tok_s" in e and "generated" in e and "drafts_ok" in e):
            print("  UNPARSED:", ln[:300])
    if "[strata] done:" in ln:
        done_tot += 1
        done_ok += "done_tok_s" in probe.parse_engine([ln])
print("== request lines since that start: %d, parsed fully: %d; done lines parsed: %d of %d" % (tot, ok, done_ok, done_tot))
for ln in [x for x in raw[s:] if x.startswith("strata serve: prompt ")][-2:]:
    print("  ", ln[:200])
    print("  ", {k: v for k, v in probe.parse_engine([ln]).items()})
