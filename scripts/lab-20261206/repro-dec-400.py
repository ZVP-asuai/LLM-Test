import json, urllib.request, urllib.error
base = {"model": "Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf",
        "messages": [{"role": "user", "content": "Ответь одним словом: 2+2=?"}],
        "max_tokens": 16, "stream": True}
for label, extra in (("off", {"reasoning_effort": "off"}),
                     ("none", {"reasoning_effort": "none"}),
                     ("omit", {}),
                     ("low", {"reasoning_effort": "low"}),
                     ("chat_tpl_false", {"chat_template_kwargs": {"thinking": False}})):
    body = dict(base); body.update(extra)
    req = urllib.request.Request("http://127.0.0.1:8087/v1/chat/completions", data=json.dumps(body).encode())
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            n = sum(1 for _ in r)
        print(label, "-> 200 chunks", n)
    except urllib.error.HTTPError as e:
        print(label, "->", e.code, e.read().decode("utf-8", "replace")[:200])
