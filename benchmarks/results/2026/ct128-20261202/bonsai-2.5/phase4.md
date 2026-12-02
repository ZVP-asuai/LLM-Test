# Phase 4 — SM86 calibration and concurrency, 2026-12-02

CT128, RTX 3090, NInfer 2026-12-01.4 CUDA 13.4, PQ2_0 target and R2 Q8 DSpine, PL 300 W unchanged. Separate local profile measured seven repeats per candidate for t2_i8, attn_prompt and gdn_two_stage (11 route keys, route catalog ab25a12fc10d1704). Completed 16.13 s, peak GPU core 55.34 C. Engine confirms local overrides over built-in 167-key profile. Default profile unchanged.

| Arm | Mean ordinary decode tok/s | 32435-token cold prefill tok/s | Mean tool decode tok/s | Peak MiB | Peak C |
|---|---:|---:|---:|---:|---:|
| Adaptive7 built-in | 222.15 | 2279.43 | 339.65 | 17564 | 55.88 |
| Adaptive7 local | 222.02 | 2271.06 | 339.20 | 17564 | 57.78 |
| MTP3 local | 200.48 | 2253.67 | 224.31 | 15048 | 59.25 |
| Adaptive5 | 201.30 | 2260.38 | 317.92 | 17558 | 59.84 |
| Adaptive9 | 187.06 | 2256.60 | 341.00 | 17570 | 60.34 |
| Adaptive11 | 210.15 | 2256.76 | 367.89 | 17576 | 60.47 |
| Adaptive15 | 223.53 | 2257.01 | 334.20 | 17588 | 60.81 |

Same 512-token generation and synthetic tool tasks as phase 3. All 7 retrieval and 14 tool checks passed. Local profile changed short greedy outputs and did not improve speed beyond noise. Adaptive15 only +0.62% mean ordinary decode vs 7; adaptive11 best tool-only mean in this screen, but ordinary decode slower. Retain adaptive7 with built-in profile. Not a broad quality parity proof.

Parallel screen completed: shared 262144-token KV pool, 1/2/4/8 lanes, MTP3 vs DSpine Q8 adaptive7; two rounds with up to 1024 generated tokens per request; aggregate output / common wall time. Individual 8K needle requests check correctness. No PL or host/production changes.

## Parallel throughput results
All configurations retain a shared 262144-token KV pool. Two rounds per arm, each request produced 1024 tokens. Aggregate is generated tokens divided by common request wall time (mean of two rounds); individual decode is mean of server timings. The single-lane prompt is Python; at wider concurrency the workload alternates Python and Russian text, so cross-width comparisons are not identical task mixes.

| Backend | Lanes | Aggregate tok/s | Individual decode tok/s | Max TTFT s | Peak MiB | Peak C | Retrieval |
|---|---:|---:|---:|---:|---:|---:|---:|
| MTP3 | 1 | 222.43 | 224.15 | 0.039 | 15048 | 59.28 | 1/1 |
| DSpine adaptive7 | 1 | 278.27 | 280.95 | 0.038 | 17564 | 59.31 | 1/1 |
| MTP3 | 2 | 355.18 | 181.05 | 0.089 | 15268 | 60.81 | 2/2 |
| DSpine adaptive7 | 2 | 359.75 | 195.87 | 0.088 | 18158 | 60.56 | 2/2 |
| MTP3 | 4 | 513.41 | 135.43 | 0.197 | 15712 | 61.72 | 4/4 |
| DSpine adaptive7 | 4 | 497.86 | 130.59 | 0.220 | 19342 | 61.44 | 4/4 |
| MTP3 | 8 | 602.18 | 79.53 | 0.572 | 16604 | 62.28 | 8/8 |
| DSpine adaptive7 | 8 | 583.09 | 78.29 | 0.569 | 21770 | 62.47 | 8/8 |

All 30 separate ~8K retrieval checks passed, no alarms. Peak single Python decode 290.09 tok/s on DSpine, not universal across tasks. MTP3 wins at 4/8 lanes and uses less VRAM. Shared 262144 capacity is not eight independent 262144-token caches. Four-lane MTP is balanced candidate; eight-lane MTP maximizes measured aggregate. No full-context parallel saturation or sustained quality parity proof. A guarded launcher launch-ninfer-phase4.sh provides single, dual, balanced, throughput modes. Shell syntax validated; throughput mode smoke test confirmed concurrency 8, pool 262144, chat response 56 with default thinking. Other modes correspond to screened configurations but launcher entrypoints not separately smoke-tested. PL remains 300 W. No host or production changes.
