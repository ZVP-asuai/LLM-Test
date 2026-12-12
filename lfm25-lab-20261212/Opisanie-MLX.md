# LFM2.5-24B-A2B-MLX-4bit (+ embed4)

- **Назначение:** контрольный комплект формата MLX affine 4-bit для движка TensorFold native CUDA на CT128, 12.12.2026 (ТЗ «CT133 → CT128, RTX 3080 слот 6»).
- **Потребитель:** CT128 (лаборатория), движок tensorfold-native (бинарник движка хранится в контейнере, /opt/ct128-lab); точка `/mnt/models/LFM2.5-24B-A2B-MLX-4bit` (ro).
- **Статус:** ТЕСТ (испытания 12.12.2026; в прод не переносится автоматически).
- **Источники:**
  - база: https://huggingface.co/LiquidAI/LFM2.5-24B-A2B-MLX-4bit, ревизия `667408d494bde191c2cb9dd4f4549827816b9275` (проверенная, указана в ТЗ);
  - добавка: `embed4.safetensors` из https://huggingface.co/CanadaApollo6/LFM2.5-24B-A2B-M3TiS-3090 (repo sha dd4d0ae2c0e11c480120b39331425ddea6b6a629) — общая embedding/output-таблица в 4 битах (ядра TensorFold читают 4-битные таблицы); бинарник `tensorfold-native` из того же репозитория НЕ размещается на складе (движок → контейнер CT128).
- **Версия и квант:** LFM2.5-24B-A2B, MLX affine 4-bit (группы 64), embedding 4 бит (embed4); 3 части safetensors ~13.3 ГБ.
- **Лицензия:** Liquid AI LFM Open License v1.0 (lfm1.0, license: other).
- **Контрольные суммы:** см. `SHA256SUMS.txt` рядом.
- **Загружено:** 12.12.2026, через песочницу CT128 (/mnt/models-work) с переносом на хосте по регламенту разд. 4.
