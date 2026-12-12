# LFM2.5-24B-A2B-GGUF (QAD Q4_0)

- **Назначение:** контрольный комплект для сравнительных испытаний движков llama.cpp (CUDA b13171) и TensorFold native на CT128, 12.12.2026 (ТЗ «CT133 → CT128, RTX 3080 слот 6»).
- **Потребитель:** CT128 (лаборатория), движок llama.cpp; точка `/mnt/models/LFM2.5-24B-A2B-GGUF` (ro).
- **Статус:** ТЕСТ (испытания 12.12.2026; в прод не переносится автоматически).
- **Источник:** https://huggingface.co/LiquidAI/LFM2.5-24B-A2B-GGUF (repo sha d790f111166905bfb36a81e12a403701ac23a1ca), файл `LFM2.5-24B-A2B-QAD-Q4_0.gguf`.
- **Версия и квант:** LFM2.5-24B-A2B (LiquidAI), MoE 24B/A2B; QAD = Quantization-Aware Distillation, Q4_0; размер 13 578 190 880 байт (12.65 GiB).
- **Лицензия:** Liquid AI LFM Open License v1.0 (lfm1.0, license: other).
- **Контрольные суммы:** см. `SHA256SUMS.txt` рядом.
- **Загружено:** 12.12.2026, через песочницу CT128 (/mnt/models-work) с переносом на хосте по регламенту разд. 4.
