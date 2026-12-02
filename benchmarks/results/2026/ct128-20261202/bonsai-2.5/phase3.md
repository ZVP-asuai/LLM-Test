# Phase 3 — Bonsai 2.5, 2026-12-02

CT128, RTX 3090, PL 300 W unchanged. NInfer 2026-12-01.4 CUDA 13.4, same PQ2_0 target as phase 2. Context/KV capacity 262144, concurrency 1. Identical short Python and Russian prompts (512 tokens each, greedy, thinking off) and cold 32435-token needle retrieval. Single run per row; do not infer statistically significant differences below a few percent.

| Arm | Mean decode tok/s | Prefill tok/s | Peak MiB | Peak C |
|---|---:|---:|---:|---:|
| MTP3 RK8V4 chunk1024 FP16 GDN | 198.54 | 2270.37 | 15048 | 53.94 |
| MTP2 | 179.62 | 2257.64 | 15048 | 56.44 |
| MTP4 | 195.08 | 2252.51 | 15048 | 57.97 |
| chunk512 | 198.21 | 2169.83 | 14924 | 59.75 |
| chunk4096 | 198.43 | 1935.82 | 15512 | 59.03 |
| GDN FP32 | 189.91 | 2245.16 | 15336 | 60.34 |
| INT8 KV + FP32 GDN | 193.80 | 2247.56 | 17376 | 60.44 |
| BF16P KV + FP32 GDN | 187.28 | 1750.49 | 21714 | 60.94 |
| Device profile off | 186.29 | 2042.66 | 15048 | 60.72 |
| cuBLAS, no cuBLAS projections, chunk4096 | 198.07 | 1922.84 | 15512 | 60.12 |

All 10 arms recovered LAB-814739. Different generation text under MTP2/4, FP32 GDN and alternative KV; no broad quality parity proof. BF16P is lossless BF16 storage and provides a useful higher-precision reference; allocation and 32K request tested, not filled 260K under BF16P. Chunk512/4096 produced identical three outputs to base. MTP3/chunk1024 remains balanced. No promotion of lossy cuBLAS option.

## Additional drafter investigation
Qwen3.8 DSpine b16 (WaveCut revision 7c1ef96fd09983f45c94b9bf5a2a19af88c77403, SHA256 7bba5df74fc26f5171f49da8248509ea42a1f5b1caa9d16deed6ccc1a7101fbb).
Bonsai-specific DSpine R2 by Developers13 revision 07d554ccec2492ea98ff33f4927815e5cfed6727, Q4mid SHA256 e9e67177bd0bde1e81399d0dc366d2d2b27a975093681ee685c109a848515da0, Q8 SHA256 903858fa4f83a35e11fe5bc12d8e33650fd4b6d670005b1b3bb7d559433d2503. All downloaded to isolated draft subdirectory; SHA256 verified. Target weights unchanged. Source: https://huggingface.co/Developers13/Ternary-Bonsai-2.5-27B-DSpine-NInfer-v3. All six DSpine screen arms completed; see below.

## DSpine screen, 262144 allocated context

Same two 512-token generation requests and cold 32435-token needle retrieval; add two synthetic Modbus tool calls (English and Russian, explicit xhigh, greedy, no actual tool execution). Tool decode rates include reasoning; output counts 89 and 97, not sustained general-generation throughput. Second call reuses 147 prompt tokens in every arm.

| Backend | Mean ordinary decode | Prefill | Mean tool decode | Correct tools | Peak MiB | Peak C |
|---|---:|---:|---:|---:|---:|---:|
| MTP3 | 198.03 | 2242.06 | 223.66 | 2/2 | 15048 | 60.91 |
| Q4mid R2 adaptive7 | 196.55 | 2252.21 | 360.99 | 2/2 | 16886 | 60.84 |
| Q8 R2 adaptive7 | 221.39 | 2251.45 | 337.32 | 2/2 | 17564 | 61.22 |
| Q4mid R2 fixed11 | 169.09 | 2249.51 | 357.53 | 2/2 | 16844 | 61.50 |
| Q8 R2 fixed11 | 173.12 | 2251.61 | 391.68 | 2/2 | 17524 | 61.50 |
| Original Qwen DSpine fixed7 | 199.27 | 2251.22 | 324.95 | 2/2 | 17512 | 61.38 |

All six passed retrieval. Q8 adaptive7 is best balanced measured arm: +11.8% ordinary decode, +50.8% tool decode versus MTP3. Q8 fixed11 highest short tool rates (449.22 and 334.15 tok/s), but poor ordinary Russian decode (132.72). Q4mid adaptive7 strongest tool-focused adaptive arm. No claim that these short synthetic tools generalize to every coding agent. Full 260K + warm cache test of Q8 adaptive7 passed, no production promotion.

## Full-context and warm-cache qualification
Q8 R2 adaptive7, repeat ordinary decode 228.46/215.17 tok/s and 2255.27 tok/s prefill at 32435 tokens. Both synthetic xhigh checks passed, both tool calls correct. Exact 260000-token test returned all three identifiers (TEST-ALPHA-81739, TEST-BRAVO-62481, TEST-CHARLIE-95327).
- Cold: prefill 230.181 s, 1129.55 tok/s; TTFT 230.274 s; wall 230.718 s; decode 86.83 tok/s for 34 tokens; drafts accepted 23/77.
- Warm exact repeat: cache_n 259999, prompt_n 1; TTFT 0.336473 s, wall 0.769607 s, decode 79.39 tok/s for 34 tokens; all three IDs identical. This is prefix reuse, not a cold prefill rate or proof of arbitrary long-context retrieval.
- Peak 17566 MiB, core 64.12 C, 299.98 W; zero alarms. SW power cap active during long prefill; no HW/SW thermal slowdown. PL remains 300 W. Memory junction sensor unavailable.
- Compared to phase2 MTP3 cold 260K: prefill +3.1%, short 34-token decode -7.8%. Keep MTP3 fallback for long context; DSpine is workload-specific, not universally faster. Different greedy outputs on 512-token prompts, broad quality parity not established. No sustained long-context decode, Vision, parallel request or local profile calibration measured in this phase. 
