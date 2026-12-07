import json
r = json.load(open("/root/qefinal/release-174.json", encoding="utf-8"))
for t in r["tests"]:
    print("%-38s %-5s %s" % (t["name"], "PASS" if t["pass"] else (
        "-" if t["pass"] is None else "FAIL"), t["note"][:150]))
print("passed=%s failed=%s" % (r["passed"], r["failed"]))
