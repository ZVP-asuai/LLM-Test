| Часть | Ряд | Показатель | Контроль | Вариант | % | n (к/в) | Статус |
|---|---|---|---|---|---|---|---|
| parallel | 32k × 4 | aggregate_output_tok_s | 51.09 | 40.7 | -20.34 | 2/1 | n<2 |
| parallel | 32k × 4 | batch_wall_s | 94.374 | 124.999 | -32.45 | 2/1 | n<2 |
| parallel | 32k × 4 | batch_energy_j_per_1k_output_tokens | 9122.4 | 9560.8 | -4.81 | 2/1 | n<2 |
| parallel | 32k × 4 | batch_output_tokens | 4749 | 5087 | — | 2/1 | — |
| parallel | 32k × 4 | wait_outside_prefill_s | 15.351 | 17.457 | -13.72 | 8/7 | loss |
| parallel | 32k × 4 / запрос | decode_tok_s | 18.6 | 18.3 | -1.61 | 8/7 | neutral |
| parallel | 32k × 4 / запрос | ttft_s | 25.216 | 40.786 | -61.75 | 8/7 | loss |
| parallel | 32k × 4 / запрос | total_s | 86.139 | 108.503 | -25.96 | 8/7 | loss |
| parallel | 32k × 4 / запрос | output_tokens | 1152 | 1155 | — | 8/7 | — |
| parallel | 32k × 4 | batches_all_valid / batches | 2 / 2 | 1 / 2 | — | — | — |
| parallel | 32k × 4 | errors | 0 | 1 | — | — | — |
