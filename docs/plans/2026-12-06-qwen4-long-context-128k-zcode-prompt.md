Выполни benchmark CT128-QWEN4-LC128K-v1 по инструкции в benchmarks/long-context-128k/README.md и манифестам рядом.

Работай автономно и последовательно. Только CT128 через уже настроенный разрешённый канал. Не подключайся к Proxmox HOST, CT130 или CT132; не меняй драйверы, Power Limit, hookscript, PCIe, системные библиотеки и production.

Сначала обнови локальную ветку qwen4-engine-matrix-20261206 из GitHub, прочитай docs/experiment-protocol.md и docs/operations.md. Реализуй отдельные generator/runner/scorer в scripts/long-context-128k/; существующую run-battery.py не ломай. Используй реальный Qwen4 tokenizer, не оценку по символам. Проверь точные 131072 входных токена после единого Qwen4 chat template и SHA256 всех 18 вариантов.

Проверь совместимость каждого установленного движка с теми же UD-IQ4_XS весами. Строгий рейтинг — только одинаковые исходные веса/quantization; QEngine A-KF и несовместимые форматы вынеси в exploratory. Запускай движки строго по одному: context 262144, concurrency 1, high reasoning, temperature 0, top_p 1, без MTP/DFlash/speculative decoding. Зафиксируй фактические KV-cache и offload. Выполни 3 повтора каждого из 6 заданий на одинаковых prompt-файлах.

Особенно проверь формулу decode: completion_tokens / (total_s - ttft_engine_s), где ttft_engine — первое событие reasoning или content. Не используй ttft_visible для знаменателя. Собирай telemetry, сырые JSONL, run metadata, логи и ошибки.

При температуре GPU выше 70 °C, OOM или CUDA fault останови текущий тест. Не скрывай неудачные запуски. Сохрани результаты и отчёт в указанном README каталоге, выполни проверки, закоммить и отправь результаты в текущую GitHub-ветку. В финале дай таблицу победителей Prefill/Decode/end-to-end, качества, ограничений и обоснованный вывод, нужен ли гибридный движок.