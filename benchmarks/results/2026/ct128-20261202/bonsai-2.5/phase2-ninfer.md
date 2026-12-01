# Phase 2 — Bonsai 2.5 speed improvement, 2026-12-02

## Verified artifacts
- NInfer release 2026-12-01.4, commit 7c5553000779eec3f0a3f79f3cb7c6a1b9b98453, CUDA 13.4, SM86 supported.
- Runtime archive SHA256 0d495816aef0ac4b371e0bce6c581937164f7cede24fdc1d3bdc78c2cbb91e77, verified.
- WaveCut/Ternary-Bonsai-2.5-27B-PQ2_0-NInfer-v3 revision 5f854925dd1fa121cea852685977154a9786b944.
- Artifact Ternary-Bonsai-2.5-27B-PQ2_0-ninfer-v3.ninfer SHA256 476ed21eb4c0a99fee491eff111257d00514188c3e304a7b1fef7fd5941dc6b7, verified.
- RTX 3090 PL 300 W unchanged; no host or production changes.

## Same-request screen
All configurations allocate 262144 context, one concurrent lane. Two 512-token generation requests (Python code and Russian technical prose, thinking off, greedy). Separate cold retrieval at 32435 tokens. TTFT includes request latency. Single run per cell, not a statistically qualified performance ranking.

| Runtime / config | Mean decode tok/s | Prefill tok/s | 32K TTFT s | Peak MiB | Peak C |
|---|---:|---:|---:|---:|---:|
| PrismML PTQ1_0 stock MTP2 | 146.18 | 1221.19 | 26.66 | 16944 | 59.75 |
| PrismML MTP prefill lean | 145.15 | 1274.80 | 25.54 | 16940 | 60.84 |
| PrismML CUDA prefill opt | 144.83 | 1315.98 | 24.74 | 17736 | 61.38 |
| PrismML both | 145.54 | 1385.30 | 23.51 | 17732 | 61.59 |
| NInfer PQ2_0 MTP3 chunk1024 | 197.99 | 2247.93 | 14.43 | 15048 | 61.12 |
| NInfer PQ2_0 MTP5 chunk1024 | 194.80 | 2247.18 | 14.44 | 15048 | 61.50 |
| NInfer PQ2_0 MTP3 chunk2048 | 197.65 | 2176.30 | 14.91 | 15182 | 61.03 |
| NInfer PQ2_0 adaptive MTP5 chunk2048 | 201.28 | 2171.56 | 14.94 | 15200 | 61.09 |

PrismML optimization outputs exactly identical to stock in 3/3 tests. NInfer outputs differ for longer short chat, as weight packing/engine/KV and state precision differ; all retrieval cells correct (LAB-814739). NInfer uses RK8V4 KV and FP16 GDN state per model card; not established as quality-equivalent to PrismML Q8 KV. NInfer candidate MTP3/chunk1024: +35.4% short decode, +84.1% prefill vs PrismML stock; 32K TTFT -45.9%, peak memory -1896 MiB. Adaptive MTP5 gives only +1.66% decode vs MTP3 at slower prefill and is not promoted yet. Repeat of MTP3 yielded 203.35 and 192.40 tok/s, 2250.33 prefill tok/s. xhigh checks correctly returned Python expression and 28800, with explicit reasoning channel.

## Candidate
```bash
ninfer-serve Ternary-Bonsai-2.5-27B-PQ2_0-ninfer-v3.ninfer --model-id bonsai2.5-27b --max-context 262144 --kv-capacity 262144 --kv-dtype rk8v4 --gdn-state-fp16 --max-concurrency 1 --prefill-chunk 1024 --spec mtp --draft-tokens 3 --default-reasoning-effort xhigh --host 127.0.0.1 --port 18830
```
Full 260000-token multi-needle qualification passed; see below. Not production promoted. Further quality tests including FP32 state and KV precision, parallel throughput, Vision/tools and PL sweep remain.

## Full-context result and launch validation

- Exact 260000 input tokens, 34 generated, cache_n=0. All three identifiers correct: TEST-ALPHA-81739, TEST-BRAVO-62481, TEST-CHARLIE-95327.
- Prefill 237.307 s / 1095.63 tok/s; TTFT 237.393 s; wall 237.761 s; decode 94.14 tok/s over 34 generated tokens. Draft accepted 22/39. Versus phase1 prefill 553.30, decode 69.92, TTFT 470.003: +98.0%, +34.6%, -49.5%. Peak 15048 MiB, 64.66 C, 299.94 W. No alarms.
- Guarded launch-ninfer.sh validated: /props ready and chat API answered 56 with default thinking, 235.83 tok/s over 51 tokens (not a sustained benchmark). Runtime stopped after validation. GPU core temperature only; memory temperature N/A. No power changes.
- Candidate is faster, not yet quality-equivalent in broad tasks. Vision/tools, parallelism and sustained long-context decode untested. No production promotion.
