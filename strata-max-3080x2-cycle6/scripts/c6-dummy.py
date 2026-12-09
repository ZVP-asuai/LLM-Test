#!/usr/bin/env python3
# c6-dummy.py — имитатор API лабораторного экземпляра: проверка регистратора и соединения с телеметрией без GPU и без прода.
# Отвечает на /v1/chat/completions потоком SSE (как ждут parC2/c6-probe) и пишет в --elog строки движка того же формата.
# Скорость, число токенов и кэш в этих строках выдуманы: файл годится только для проверки разбора, не для выводов о модели.
# usage: python3 c6-dummy.py --port 8099 --elog /tmp/c6-dummy-engine.log [--tok-s 300]
import argparse, json, time
from http.server import BaseHTTPRequestHandler, HTTPServer

a, seen = None, {}


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *x):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"data":[{"id":"qwen3.8"}]}')

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        content = body["messages"][-1]["content"]
        text = content if isinstance(content, str) else "".join(p.get("text", "") for p in content if p.get("type") == "text")
        mt = int(body.get("max_tokens") or 64)
        ptok = max(1, len(text) // 12 + 6)
        key = hash(text)
        reused = ptok - 5 if key in seen else 0
        seen[key] = 1
        time.sleep(0.02 + (ptok - reused) * 2e-5)          # "prefill"
        gen = mt if mt < 500 else int(mt * 0.6)
        t0 = time.time()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Connection", "close")
        self.end_headers()
        for i in range(gen):
            self.wfile.write(b"data: " + json.dumps({"choices": [{"delta": {"content": "слово%d " % i}}]},
                                                    ensure_ascii=False).encode() + b"\n\n")
            self.wfile.flush()
            time.sleep(1.0 / a.tok_s)
        self.wfile.write(b'data: {"choices":[{"delta":{},"finish_reason":"length"}]}\n\n')
        self.wfile.write(b"data: " + json.dumps({"choices": [], "usage": {"prompt_tokens": ptok, "completion_tokens": gen}}).encode()
                         + b"\n\ndata: [DONE]\n\n")
        self.wfile.flush()
        ms = int((time.time() - t0) * 1000)
        with open(a.elog, "a") as f:
            f.write("strata serve: prompt %d tokens = %d reused + %d read in %d ms (%.1f tok/s), %d generated in %d ms "
                    "(%.1f tok/s), drafts accepted %d of %d, 1 checkpoints\n"
                    % (ptok, reused, ptok - reused, 33, 151.5, gen, ms, gen * 1000.0 / ms, gen // 2, gen // 2 + 10))
            f.write("strata serve: decode expert cache hit rate: 89.0%% (%d hits / %d lookups); 1027 more read by the GPU "
                    "over PCIe or from another GPU (0.5%% of all %d routed)\n" % (gen * 10, gen * 12, gen * 160))
            f.write("strata serve: KV streaming: 99.91%% of 966894 block reads hit VRAM, 3.4 MiB read from RAM\n")
            f.write("[strata] done: %d tokens in %d s (%.1f tok/s) (length, cancel=False), expert cache 87.7%% hit "
                    "(+0.6%% of the routed experts over PCIe)\n" % (gen, ms // 1000, gen / max(ms / 1000.0, 0.001)))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8099)
    ap.add_argument("--elog", required=True)
    ap.add_argument("--tok-s", type=float, default=300.0)
    a = ap.parse_args()
    HTTPServer(("127.0.0.1", a.port), H).serve_forever()
