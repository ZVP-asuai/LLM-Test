#!/usr/bin/env python3
"""build-tasks.py WINDOW OUT_JSON — tasks-<W>.json для конкретного окна.
code-small включается только для code_windows из tasks-final.json.
Печатает строку: T=<целевые входные токены>."""
import json
import sys

W = int(sys.argv[1])
out = sys.argv[2]
src = json.load(open("/root/qefinal/tasks-final.json", encoding="utf-8"))
tasks = src["tasks"]
if W not in src["code_windows"]:
    tasks = [t for t in tasks if not t["id"].startswith("code")]
T = (4096 if W == 8192 else 8192 if W == 16384 else W - 9216)
json.dump({"benchmark_id": src["benchmark_id"],
           "window_tokens": W,
           "target_input_tokens_including_chat_template": T,
           "sampling": src["sampling"], "tasks": tasks},
          open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("T=%d tasks=%s" % (T, ",".join(t["id"] for t in tasks)))
