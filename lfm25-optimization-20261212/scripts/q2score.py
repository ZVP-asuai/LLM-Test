#!/usr/bin/env python3 -I
# q2score.py — оценка задания quality2. Использование: q2score.py <TASK> <SIZE|X> <out.json> <key.json>
# TASK: needle | funcall-text | funcall-native. Печатает score JSON.
import json, sys

task, size, outf, keyf = sys.argv[1:5]
out = json.load(open(outf, encoding="utf-8"))
ans = out.get("answer") or ""

if task == "needle":
    key = json.load(open(keyf, encoding="utf-8"))
    vals, codes = key[size]["values"], key[size]["codes"]
    found = [v for v in vals if v in ans]
    alien = [v for s, d in key.items() if s != size for v in d["values"] if v in ans]
    fmt_ok = sum(1 for c, v in zip(codes, vals)
                 if f"{c}:" in ans and v in ans.split(c + ":", 1)[-1][:40])
    print(json.dumps({"pass": len(found) == 3 and not alien, "found": f"{len(found)}/3",
                      "alien": alien, "fmt_ok": f"{fmt_ok}/3", "gen_n": out.get("gen_n"),
                      "finish": out.get("finish"), "wall_s": out.get("wall_s")},
                     ensure_ascii=False))
elif task == "funcall-text":
    det, ok = "", False
    try:
        a = ans[ans.index("{"): ans.rindex("}") + 1]
        j = json.loads(a)
        ok = (j.get("name") == "get_server_status"
              and isinstance(j.get("arguments"), dict)
              and j["arguments"].get("host") == "db-master-03"
              and j["arguments"].get("verbose") is True)
        det = json.dumps(j, ensure_ascii=False)[:200]
    except Exception as e:
        det = f"parse_fail: {e}"
    print(json.dumps({"pass": ok, "parsed": det, "gen_n": out.get("gen_n")}, ensure_ascii=False))
elif task == "funcall-native":
    tc = out.get("tool_calls")
    if not tc:
        print(json.dumps({"pass": False, "detail": "native_tools_unsupported_or_no_call",
                          "gen_n": out.get("gen_n")}, ensure_ascii=False))
    else:
        # llama.cpp стримит arguments кусками — склеиваем все фрагменты, имя берём любое непустое
        name = None
        args_raw = ""
        for f in tc:
            if f.get("name"):
                name = f["name"]
            if f.get("arguments"):
                args_raw += f["arguments"]
        try:
            args = json.loads(args_raw) if args_raw else {}
        except Exception:
            args = {}
        ok = name == "get_server_status" and args.get("host") == "db-master-03" \
            and args.get("verbose") is True
        print(json.dumps({"pass": ok,
                          "detail": json.dumps({"name": name, "arguments": args}, ensure_ascii=False)[:200],
                          "gen_n": out.get("gen_n")}, ensure_ascii=False))
else:
    print(json.dumps({"pass": False, "detail": f"unknown_task_{task}"}))
