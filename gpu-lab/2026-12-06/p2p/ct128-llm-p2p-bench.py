#!/usr/bin/env python3
"""Compare the same llama.cpp configuration with peer memory access off and on."""
import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request

STAGE = Path("/mnt/ct128-p2p")
SERVER = Path("/opt/llamacpp-b12977/llama-b12977/llama-server")
MODEL = Path("/mnt/models-store/Qwen4-35B-A3B/llamacpp-test-b12977/"
             "Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf")
FILLER = Path("/root/lab-20261206/longdocs/fill_256k.txt")
SIZES = (8192, 32768, 65536, 131072, 196608, 262144)
NEEDLES = ("АМЕТИСТ", "САПСАН", "КВАРЦ")
GPU_IDS = "00000000:01:00.0,00000000:C1:00.0"
HOST, PORT = "127.0.0.1", 18082
BASE = f"http://{HOST}:{PORT}"
COMMAND = [str(SERVER), "-m", str(MODEL), "--host", HOST, "--port", str(PORT),
           "--ctx-size", "270336", "--n-gpu-layers", "999", "--fit", "off",
           "--split-mode", "layer", "--tensor-split", "1,1", "--parallel", "1",
           "--cache-type-k", "q8_0", "--cache-type-v", "q8_0", "--flash-attn", "on",
           "--batch-size", "1024", "--ubatch-size", "512", "--threads", "12",
           "--threads-batch", "16", "--reasoning-budget", "0",
           "--cache-ram", "0", "--no-cache-prompt", "--no-context-shift"]


def request(path, payload=None, timeout=30):
    data = None if payload is None else json.dumps(payload).encode()
    req = urllib.request.Request(BASE + path, data=data,
                                 headers={"Content-Type": "application/json"})
    return urllib.request.urlopen(req, timeout=timeout)


def tokenize(content, add_special=False):
    with request("/tokenize", {"content": content, "add_special": add_special}) as response:
        return json.load(response)["tokens"]


def make_prompts(sizes):
    marker = "__LAB_TEXT_MARKER_9027__"
    message = ("Извлеки три кодовых слова A, B и C из документа. "
               "Ответь одной строкой, указав только три слова через запятую.\n\n"
               f"<document>\n{marker}\n</document>\n\nНазови коды A, B, C по порядку.")
    with request("/apply-template", {"messages": [{"role": "user", "content": message}]}) as response:
        template = json.load(response)["prompt"]
    before, after = template.split(marker)
    prefix, suffix = tokenize(before, True), tokenize(after)
    facts = [tokenize(f"\nЗапись журнала: код {key} — {value}.\n")
             for key, value in zip("ABC", NEEDLES)]
    filler = tokenize(FILLER.read_text(encoding="utf-8"))
    filler = (filler * ((max(SIZES) // len(filler)) + 1))[:max(SIZES)]
    for size in sizes:
        count = size - len(prefix) - len(suffix) - sum(map(len, facts))
        segment = count // 4
        prompt = prefix.copy()
        for i, fact in enumerate(facts):
            prompt.extend(filler[i * segment:(i + 1) * segment])
            prompt.extend(fact)
        prompt.extend(filler[3 * segment:count])
        prompt.extend(suffix)
        assert len(prompt) == size
        yield size, prompt


def run_prompt(prompt):
    payload = {"prompt": prompt, "n_predict": 96, "temperature": 0, "seed": 42,
               "cache_prompt": False, "stream": True}
    start = time.monotonic()
    first = None
    content = []
    timings = None
    with request("/completion", payload, timeout=360) as response:
        for line in response:
            if not line.startswith(b"data: "):
                continue
            data = line[6:].strip()
            if data == b"[DONE]":
                break
            event = json.loads(data)
            if event.get("content"):
                if first is None:
                    first = time.monotonic()
                content.append(event["content"])
            if "timings" in event:
                timings = event["timings"]
    if first is None or timings is None:
        raise RuntimeError("The server did not emit a response and final timings")
    answer = "".join(content).strip()
    return {
        "ttft_s": round(first - start, 3), "total_s": round(time.monotonic() - start, 3),
        "prompt_tokens": timings["prompt_n"], "generated_tokens": timings["predicted_n"],
        "prefill_tps": timings["prompt_per_second"], "decode_tps": timings["predicted_per_second"],
        "needles_found": sum(needle in answer.upper() for needle in NEEDLES), "answer": answer,
    }


def telemetry(smi, env, server, stop, samples):
    fields = "temperature.gpu, power.draw, utilization.gpu, memory.used".replace(" ", "")
    command = [str(smi), "-i", GPU_IDS, f"--query-gpu={fields}", "--format=csv,noheader,nounits"]
    while not stop.is_set() and server.poll() is None:
        try:
            output = subprocess.check_output(command, env=env, text=True, timeout=5)
            rows = [[float(v) for v in line.split(",")] for line in output.splitlines()]
            if len(rows) != 2 or any(len(row) != 4 or not 0 < row[0] < 65 for row in rows):
                raise RuntimeError("Temperature limit reached or invalid telemetry")
            samples.append(rows)
        except (ValueError, RuntimeError, subprocess.SubprocessError) as error:
            print(f"Telemetry stopped the server: {error}", flush=True)
            server.terminate()
            return
        stop.wait(1)


def wait_until_ready(server):
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline and server.poll() is None:
        try:
            with request("/health", timeout=2) as response:
                if json.load(response).get("status") == "ok":
                    return
        except (OSError, urllib.error.URLError):
            time.sleep(1)
    raise RuntimeError("llama-server did not become ready")


def benchmark_mode(peer, sizes, env, smi, work):
    env = env.copy()
    env.pop("GGML_CUDA_P2P", None)
    if peer:
        env["GGML_CUDA_P2P"] = "1"
    label = "peer-on" if peer else "peer-off"
    log_path = work / f"{label}.log"
    with log_path.open("wb") as log:
        server = subprocess.Popen(COMMAND, env=env, stdout=log, stderr=subprocess.STDOUT)
        stop = threading.Event()
        samples = []
        monitor = threading.Thread(target=telemetry, args=(smi, env, server, stop, samples))
        monitor.start()
        try:
            wait_until_ready(server)
            for size, prompt in make_prompts(sizes):
                start = len(samples)
                result = run_prompt(prompt)
                if result["prompt_tokens"] != size:
                    raise RuntimeError(f"Expected {size} prompt tokens, got {result['prompt_tokens']}")
                rows = samples[start:]
                fields = ("temperature_c", "power_w", "utilization_pct", "vram_mib")
                peak = [{field: max((row[i][j] for row in rows), default=None)
                         for j, field in enumerate(fields)} for i in range(2)]
                record = {"mode": label, "input_tokens": size, **result, "peak_gpu": peak}
                print(json.dumps(record, ensure_ascii=False), flush=True)
        finally:
            stop.set()
            monitor.join(timeout=6)
            if server.poll() is None:
                server.terminate()
                try:
                    server.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("both", "peer-off", "peer-on"), default="both")
    parser.add_argument("--sizes", nargs="+", type=int, choices=SIZES, default=SIZES)
    args = parser.parse_args()
    with socket.socket() as sock:
        if sock.connect_ex((HOST, PORT)) == 0:
            raise RuntimeError("The benchmark port is already in use")
    work = Path(tempfile.mkdtemp(prefix="ct128-llm-p2p.", dir="/root"))
    env = os.environ.copy()
    env["LD_LIBRARY_PATH"] = f"{STAGE}/trial-lib:/usr/local/cuda-13.5/lib64:/opt/cudart-b12977"
    smi = STAGE / "userspace-615/nvidia-smi"
    uuids = subprocess.check_output([smi, "-i", GPU_IDS, "--query-gpu=uuid",
                                     "--format=csv,noheader"], env=env, text=True).splitlines()
    if len(uuids) != 2:
        raise RuntimeError("The two expected GPUs are unavailable")
    env["CUDA_VISIBLE_DEVICES"] = ",".join(uuids)
    print(json.dumps({"work": str(work), "model": MODEL.name, "command": COMMAND}), flush=True)
    modes = (False, True) if args.mode == "both" else (args.mode == "peer-on",)
    for peer in modes:
        benchmark_mode(peer, args.sizes, env, smi, work)


if __name__ == "__main__":
    main()
