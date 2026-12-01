# CT128 — Ternary Bonsai 2.5 27B, 2026-12-02

## Reproducible configuration

- RTX 3090 24 GiB, PL 300 W, NVIDIA driver 620.70.06, CUDA UMD 13.5. No host or production changes.
- Model: prism-ml/Ternary-Bonsai-2.5-27B-GGUF, revision 28a7093cc25bc151cc2b284c5570f12ce343fdcf, Ternary-Bonsai-2.5-27B-PTQ1_0-mtp.gguf, 6232818944 bytes.
- Model SHA256: e0fc5f3d47b9c926d52677d303b19df356a2376614b3e1cb9973865fc04ca431
- Engine: PrismML-Eng/llama.cpp prism-b12232-f702476, Linux CUDA 12.4.
- Runtime archive SHA256: b5750a2e4eb7369093d5ec7a1e82bf3e3772fefd5e398a46e8f245d4fb3490ed
- All runs used full GPU offload, Flash Attention, 1 slot, batch 2048, explicit context and KV allocation, greedy sampling, temperature watchdog at 70 C.
- Both artifact hashes verified.

## Short screen

Two 256-token generation requests (code and Russian technical prose) using the actual chat template, thinking disabled for throughput isolation. A separate 8435-token retrieval request supplies prefill timing. One run per cell, not a statistically qualified performance ranking.

| Context | KV | MTP | ubatch | Mean decode tok/s | Prefill tok/s | Peak MiB | Peak C |
|---:|---|---:|---:|---:|---:|---:|---:|
| 32768 | f16 | 0 | 512 | 92.85 | 1480.03 | 8182 | 55.88 |
| 32768 | f16 | 3, p=.1 | 512 | 143.73 | 1348.76 | 9114 | 57.00 |
| 32768 | f16 | 3, p=0 | 512 | 143.54 | 1349.63 | 9114 | 58.00 |
| 262144 | q8_0 | 2 | 512 | 138.71 | 1336.04 | 16952 | 59.19 |
| 262144 | q8_0 | 3 | 512 | 136.07 | 1336.32 | 17094 | 58.53 |
| 262144 | q8_0 | 4 | 512 | 96.31 | 1334.67 | 17254 | 59.62 |
| 262144 | q8_0 | 3 | 1024 | 135.01 | 1352.62 | 17844 | 59.94 |
| 262144 | q8_0 | 3 | 2048 | 135.07 | 1342.45 | 19350 | 59.84 |

FP16 KV with 262144 context plus MTP failed at draft-context allocation (CUDA OOM). Initial raw completion requests without chat formatting terminated early; their decode numbers are excluded.

All formatted screen cells retrieved LAB-814739 exactly. Short greedy responses are not universally identical to the FP16 baseline; this is not a proof of quality parity. Code and Russian responses were capped at 256 tokens and are not scored as complete solutions. In the 256K allocation candidate MTP2, a separate xhigh-thinking code-expression request returned `sum(i**2 for i in range(1, 11))` and an arithmetic request returned 28800, both correct. Template accepts xhigh, medium, low; explicit high/max cause an error.

## Candidate

```bash
llama-server -m Ternary-Bonsai-2.5-27B-PTQ1_0-mtp.gguf -ngl 99 -fa on -c 262144 -np 1 -b 2048 -ub 512 -ctk q8_0 -ctv q8_0 --fit off --spec-type draft-mtp --spec-draft-n-min 0 --spec-draft-n-max 2 --spec-draft-p-min 0.1 --reasoning on --reasoning-effort xhigh --reasoning-effort-allow xhigh,medium,low --reasoning-effort-fallback xhigh --reasoning-budget -1 --host 127.0.0.1 --cache-ram 0
```

Candidate only, not production promoted. MTP2 narrowly leads the tested MTP3 at 256K allocation; repeat and long-generation measurements are needed. 260000-token multi-needle test completed successfully; see below. Additional potential: NInfer-all with PQ2_0 MTP, compare identical prompts and contexts before any promotion.

## Full-context qualification

- 260000 input tokens, 34 generated, no truncation; cache_n=0. All three markers exact: TEST-ALPHA-81739, TEST-BRAVO-62481, TEST-CHARLIE-95327 (positions approx. 26k, 130k, 234k).
- Prefill 469.904 s / 553.30 tok/s, TTFT 470.003 s, wall 470.498 s; decode 69.92 tok/s (short 34-token output, not sustained decode).
- Draft acceptance 22/22 on this retrieval response. Peak VRAM 16944 MiB, peak GPU core 63.97 C, sampled peak board power 301.1 W. No thermal alarm or CUDA error.
- Guarded launch-optimal.sh tested: HTTP health OK, default xhigh reasoning enabled, 7*8 answer 56 with reasoning; server stopped after validation to free GPU. No auto-start or production changes.
- Still provisional: no multi-run statistics, broad quality parity, vision/function-calling, parallelism, or PL sweep. Initial raw non-chat benchmark invalid and excluded.
