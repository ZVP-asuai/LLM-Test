# QSA Select — SM86 two-pass score1, 01.12.2026

Two independent opt-in patches against frozen Strata v0.2.23 (engine 0.1.70), CUDA 13.0.88, SM86. Original binary preserved (SHA-256 b8f63e4dabc4b7e9266cbfb09d9f744da10722f636c03b4fdde8cbd8f059d2f2). No production changes.

| Variant | Mean change in scorer + Top-K throughput | Decision |
|---|---:|---|
| CTA 4 tiles vs 8 | -2.77% | Reject |
| CTA 16 tiles vs 8 | -2.97% | Reject |
| CTA 32 tiles vs 8 | -4.60% | Reject |
| Reuse preconverted TF32 keys | -0.39% (range -1.42% to +0.63%) | Reject |

Each patch: 12 synthetic cases, 8 balanced arms, 96 parity checks, 43,809,360 selected IDs compared, 1,559,216 rescored blocks checked bitwise, 732,221,336 kept blocks checked for enclosure. All pass. Each patch 56 timed arms x7 timings x3 launches=1176 timed calls. Fixed stride 65538, target query batch256 (with tail cases), exact 3xTF32 reference. No full model quality or throughput claim. CTA test uses patched template8 control, not a separately compiled original. Preconvert requires 33,555,456 B already-available attention scratch; full-model fit and insufficient-scratch fallback not tested. No promotion.

Peak GPU temperature 45.88/47.38 C, peak sampled power 245.27/247.90 W, PL300W; both guards pass. First preconvert prepare assertion matched the CUDA and HIP stub signatures; corrected before compilation, no run data lost. Original binary, archive and profile verified. Next: isolate band/top-k timings, then test only measured bottlenecks.

[CTA patch](qsa-tp1-tiles-sm86/tp1-tiles.patch) / [results](qsa-tp1-tiles-sm86/summary.json). [Preconvert patch](qsa-tp1-preconvert-sm86/tp1-preconvert.patch) / [results](qsa-tp1-preconvert-sm86/summary.json). [Manifest](manifest.json). Scripts with .txt extensions are historical templates, not direct production commands. [Upstream MIT notice](../patches/LICENSE-Strata.txt).
