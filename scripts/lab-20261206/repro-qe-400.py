import json, urllib.request, urllib.error
tasks = json.load(open("/root/lab-20261206/tasks-v2.json", encoding="utf-8"))
t = [x for x in tasks if x["id"] == "ai-fear"][0]
user = t["prompt"]
if user.startswith("@file:"):
    user = open("/root/lab-20261206/" + user[6:].strip(), encoding="utf-8").read()
print("prompt chars:", len(user))
base = {"model": "qwen4-35b-a3b-qengine",
        "messages": [{"role": "user", "content": user}],
        "max_tokens": t.get("max_tokens", 800),
        "temperature": 1.0, "top_p": 0.95, "top_k": 20,
        "stream": True, "stream_options": {"include_usage": True}}
for label, extra in (("off", {"reasoning_effort": "off"}),
                     ("omit", {}),
                     ("none", {"reasoning_effort": "none"}),
                     ("low", {"reasoning_effort": "low"})):
    payload = dict(base); payload.update(extra)
    req = urllib.request.Request("http://127.0.0.1:8085/v1/chat/completions",
                                 data=json.dumps(payload).encode("utf-8"))
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            n = sum(1 for _ in r)
        print(label, "-> OK chunks:", n)
    except urllib.error.HTTPError as e:
        print(label, "-> HTTP", e.code, "BODY:", e.read().decode("utf-8", "replace")[:300])
