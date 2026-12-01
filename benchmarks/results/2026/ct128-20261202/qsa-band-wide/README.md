# QSA Band / Wide Top-K — 02.12.2026

Frozen baseline Strata v0.2.23 engine 0.1.70, CUDA 13.0.88, RTX3090 SM86, PL300W. Original binary SHA-256 b8f63e4dabc4b7e9266cbfb09d9f744da10722f636c03b4fdde8cbd8f059d2f2. Isolated source and builds only.

## Diagnostic stage timing
At 260003 context, synthetic normal inputs: score1 0.580 ms (35.9%), band 0.232 (14.4%), rescore 0.090 (5.6%), Top-K 0.702 (43.6%), tail/full remainder. CUDA events and per-call sync perturb timing. This is not a full-model profile. Diagnostic only.

## Wide Top-K screen
Same integer selection, same ascending cell/tie rule. Opt1 parallel warp suffix scan of digit histogram; opt2 first digit aggregation; opt3 combined. Only opt1 passes initial gate (all seven timed cells >=5% and strict separation). Opt1 gains 47.41–61.36% at 32768, 36.22% at 65536, 11.21% at 131072, 6.33–6.65% at 260003 and 8.77% at 262144. Mean over seven cells +25.42%; opt2 +0.86% mean, opt3 +24.21% but worst 4.78%, reject these two. 96 parity cases (43,809,360 selected IDs, 1,551,304 rescored blocks and 732,229,248 kept bounds checked), all pass. Timings Top-K only; no model quality or throughput claim. Candidate SHA-256 7bd7b5a30bfb1dd9de6d3022152a41d0bd3080226d9b89ae7bba1e80329a5d98. Peak 44.34 C/239.85 W, guard OK. Profile guard peak 39.25 C/192.57 W. 

Status: candidate opt1 passes microbench only. Model B/A screen completed; rejected for promotion (see below). Candidate opt1 opt-in, active prompt >=32 queries, SM86 only; decode, other architectures, sample fallback remain default. Same-object control, not a separately compiled original. Independent full-model ABBA and quality required before deployment.

Archive contains 31 sanitized evidence files including source patches, raw synthetic logs, telemetry, build manifests, methods and checksums. No model weights, raw prompts or credentials. [MIT notice](../../ct128-20261201/patches/LICENSE-Strata.txt).

## Full-model B/A — completed

| Input tokens | Control prefill | Candidate prefill | Gain | Control decode | Candidate decode | Quality |
|---:|---:|---:|---:|---:|---:|---|
| 32779 | 2817.3 | 2821.4 | +0.145% | 126.1 | 115.1 | both PASS |
| 131083 | 2690.2 | 2699.9 | +0.363% | 113.4 | 110.6 | both PASS |

Same patched binary opt0 vs opt1, identical effective argv and request hashes, zero cached input tokens, identical visible answer hashes. Time-weighted prefill +0.3211%, below 3% advancement threshold; **reject promotion and retain qualified original**. Free reasoning lengths differed, so decode differences are not a causal estimate. One B/A only, no ABBA or nearfull qualification. Peak GPU 61.31 C, PL300W, swap0, guard OK both. Original binary and expert profile verified unchanged. GPU released. Model evidence archive 35 files, sanitized.

Actual opt1 at 128K: 199683 of 1379400 sparse queries flagged for full scoring, 58351 full 16-query tiles. Investigate reasons and redundant tile work; counts are not measured time savings. [Comparison](model/comparison.json), [model evidence](model/qsa-wide-model-evidence.tar.xz).
