#!/bin/bash
# Восстановленная историческая оптимизированная Strata (0.2.23 / commit 4560d03, Control 0.1.70 era,
# CUDA 13.0.88, SM86, native experts, own CPU quant). Источник: LLM-Test
# benchmarks/results/2026/ct128-20261201/baseline (effective-engine-command.txt + config-template.json).
# Адаптация под 2xRTX3080 20GB + 24 ядра: --gpu 0,1; --aux-cpus 23 (было 63 на EPYC 64+);
# --pool-cores/STRATA_POOL_CORES убраны (список ядер EPYC невалиден для 24 ядер).
B=/var/lib/strata-data/ct128-lab-20261130/qwen-256k/rebase-0223/port-legacy/build/strata
SD=/var/lib/strata-data
export STRATA_HC_Q8=1
export STRATA_ROUTE_TAIL_SKIP=0
export STRATA_SELECT_TWO_PASS=1
export STRATA_PREFILL_ROUTED_STREAM=1
export STRATA_ADAPT_FETCH=2
export STRATA_READ_AHEAD=8
export STRATA_ROUTE_RESIDENT=0
export STRATA_NO_ARENA_THP=1
export STRATA_PREFILL_ROUTED_STREAM_DEPTH=32
export STRATA_DOT_X4=0
export STRATA_PREFILL_WARM=0
exec "$B" --serve \
  --pack "$SD/packs/unsloth-ud-q4_k_xl-ablm06" \
  --native "/mnt/models-store/Qwen 3.8V Flash Next/Qwen 3.8V Flash (Q4) U/Qwen3.8-Flash-Next-UD-Q4_K_XL-00001-of-00004.gguf" \
  --expert-profile "$SD/expert-profile.bin" \
  --expert-cache auto --prefill auto \
  --max-context 262144 --kv int8 --ple-io ram --kv-resident 32768 \
  --vision --vram-elastic \
  --conversation-cache-slots 12 --conversation-cache-mib 16384 --conversation-cache-min-tokens 1024 \
  --aux-cpus 23 --vram-reserve-mib 2048 \
  --pool-workers 18 --pool-tasks 0 \
  --spec 8 --lookup-max-t 16 --lookup-sizes 7,8,12,16 \
  --draft dflash2 --draft-model "$SD/ct128-tuned-lab/qwen3.8-flash-next-dflash2.strata1.q4_0-selq4.pack" \
  --draft-fallback none --mtp-draft-vocab "$SD/dflash2/draft_vocab.bin" --draft-conf 0.85 \
  --gpu 0,1
