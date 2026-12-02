# CT128 Bonsai 2.5 — phases 5–8, 2026-12-02

Hardware and safety: RTX 3090, VBIOS 94.02.42.00.A9, PCIe Gen4 x16 current/max, Power Limit 300 W (VBIOS default 390 W), target GPU core <70 C. CPU EPYC 7452, CT128 cpuset 24 logical CPUs, performance governor, observed scaling_max_freq 2.35 GHz, no CPU quota. GPU prefill load was saturated while CPU stayed around 20%; CPU is not the current bottleneck. Memory-junction sensor was unavailable in CT128.

## Phase 5 — prefill chunk
NInfer CUDA 13.4, model Ternary-Bonsai-2.5-27B-PQ2_0, KV rk8v4, GDN FP16, 300 W. Screened chunks 512–4096 on a fixed 32,768-token prompt. Chunk 1024 was about 2,297 tok/s; 1280 and 1536 were about 2,292–2,295 tok/s. Larger chunks were worse; 4096 was about 1,957 tok/s. Repeated top-three samples showed less than 0.3% spread, so no practical gain over the stock 1024.

Full-context test used 260,000 input tokens, 262,144 configured max context and KV capacity, and three unique markers at early, middle and late positions. No speculative backend was used, isolating prefill:
| Chunk | Prefill tok/s | TTFT | Marker retrieval |
|---:|---:|---:|---|
| 1024 | 1,142.10 | measured | PASS |
| 1280 | 1,143.99 | 227.37 s | PASS |
| 1536 | 1,142.43 | 227.67 s | PASS |
The maximum difference was about 0.17%; retain chunk 1024. Peak GPU core temperature during full-context runs was 65.22 C. This confirms a real 260K prompt, not merely KV reservation.

## Power limit permission check
The CT128 LXC could not apply `nvidia-smi -pl 330`; the attempted change failed and the current limit was verified to remain 300 W. No host command was run and no production container was accessed. The 330/350 W experiment is blocked pending host-side permission; do not infer that a higher limit was tested.

## Phase 7 — MTP3 parallel sweep
Two 1,024-token generation rounds per arm, plus separate unique ~8K retrieval checks for every lane. Aggregate tok/s is total generated tokens divided by common round wall time:
| MTP3 lanes | Aggregate tok/s | Mean individual decode | Retrieval |
|---:|---:|---:|---:|
| 8 | 598.07 | — | 8/8 |
| 12 | 621.81 | — | 12/12 |
| 16 | 727.36 | about 47 tok/s | 16/16 |
| 18 | 599.96 | — | 18/18 |
| 24 | 721.98 | about 31 tok/s | 24/24 |
All 78 retrieval checks passed. Sixteen lanes gave the best balance: highest measured aggregate, lower per-request latency than 24, and peak VRAM about 17.2 GiB. At 24 lanes aggregate throughput was slightly lower and the maximum request TTFT rose to about 1.49 s versus about 1.02 s at 16. Peak GPU core temperature remained below 65 C. The shared KV pool remains 262,144 tokens total, not 262,144 tokens per lane.

## Phase 8 — xhigh quality
Same 16 engineering tasks (English/Russian arithmetic, 4–20 mA scaling, electrical calculations, serial timing, PLC scan timing, power, network throughput, Python conversion function and Modbus TCP checklist) and two function-call checks. Requests used `reasoning_effort=xhigh`, thinking enabled, MTP3 and 8,192 output-token budget. The earlier 768/4,096-token screens truncated several long internal-reasoning responses; the final run used 8,192 and simplified three over-constrained prompts. Numeric results were revalidated, the generated Python function was executed at 4/12/20 mA, and tool arguments were checked exactly.
| Lanes | Correct tasks | Function calls | Aggregate generated tok/s | Peak temperature |
|---:|---:|---:|---:|---:|
| 8 | 16/16 | 2/2 | 438 | 60.88 C |
| 16 | 16/16 | 2/2 | 535 | 60.78 C |
Sixteen-lane xhigh throughput was about 22% above eight lanes, with no failed checks.

## Decision
- Keep `--prefill-chunk 1024`; 1280/1536 are measurement noise, not meaningful improvements.
- Keep MTP3 as the high-concurrency backend. Use 16 lanes as the new throughput candidate; 4 lanes remains the balanced candidate. DSpine Q8 adaptive7 remains preferable for one or two requests.
- Keep KV `rk8v4`, GDN FP16, 262,144 shared KV capacity and PL300 W unchanged pending separate quality/power experiments.
- No production or Proxmox HOST changes. The current CT128 launcher still has the previous 8-lane throughput mode; a tested phase-7 launcher update is pending CT128 reconnection.
- Further safe experiments after reconnection: test N-gram proposal lengths 15/31/63 with exact target verification; do not enable `--prefill-cublas` because its own CLI documentation states a perplexity cost. Power-limit testing remains blocked by LXC permissions.
