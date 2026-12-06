# 2026-12-06 — Переход работы Qwen4-35B-A3B (CT128) в ZCode на VM206

Сессия на станции (ZVP-PC) остановлена по решению владельца; продолжение — новая
сессия ZCode на VM206 (WIN-TEST-AI). Файл фиксирует состояние, чтобы не повторять сделанное.

## Цель (ТЗ от 06.12)
Лучшая модель Qwen4-35B-A3B без цензуры на RTX 3090 + самый эффективный движок +
проверенные настройки; Vision рабочим; практически полезный контекст до 512K;
стабильность; GPU ≤70 °C. Завершение — по 10 критериям ТЗ §14 + инструкция переноса в CT131
(перенос только после согласования).

## Сделано (не повторять)
1. Этап 0: состояние стенда, выбор трёх моделей: ggml-org Q4_K_M (контроль, 3 шарда),
   OpenUncensored Q4_K_M (аблитерация), synthetic0x Heretic V2 (Pareto-аблитерация,
   DenseOnly LoRA). journal/2026-12-06-ct128-qwen4-research-plan.md (c1afe24).
2. Инвентаризация CT128 по 10 пунктам ТЗ (inventory/2026-12-06-ct128.md, 0dc8fc0).
   3090 = 82:00.0 = UUID GPU-c09aac19-fd84-407a-8c4c-064b2b6eb6f2; в CT128 только dev0=nvidia2 (3090).
3. Стенд собран: CT128 + 3090, CT130 НЕ останавливать (на нём inference самого Z-code),
   CT131 остановлен, CT132 не трогать. Ручной переход вместо llm-gpu test (дрейн-проверка
   блокируется активным прод-инференсом). Хук /var/lib/vz/snippets/gpu-mode-guard-20261206.sh
   минимально пропатчен (128: opposite=(131), expected dev0=82:00.0), бэкап
   .bak-20261206T111915; конфиг: /root/128.conf.before-3090only-20261206T111840 на хосте.
4. Движки в CT128:
   - llama.cpp b12977: /opt/llamacpp-b12977/llama-b12977/llama-server (+/opt/cudart-b12977);
     ЗАПУЩЕН на :8081 с контролем (шард1+mmproj+mtp), id модели = полный путь к шарду 1.
   - Seppia 0.5.0: /opt/seppia-050/bin/seppia (рецепт CT131: --embed-host, kv=seal2, графы выкл).
   - Strata 0.2.28: /opt/strata-0228/.local/bin/strata; движок q4_lite 0.1.75.1 cuda13
     (binary .../components/shapes/q4_lite/engine/0.1.75.1-linux-x86_64-cuda-cuda13/strata-q4-lite);
     --info пакета Balanced успешен (894 trunk tensors; prefill chunk limit 4096).
5. Батарея: scripts/lab-20261206/ (tasks.json 12 заданий RU/рассуждения/код/техника/
   длинные/Vision/инструкции; run-battery.py TTFT/prefill/decode/verdict со стримингом;
   make-long.py коэффициент 0.4; make-images.py; telemetry.sh). В контейнере
   /root/lab-20261206/ (longdocs перегенерены с 0.4, 12:56).
6. Пилот llama/контроль 4/4 PASS, vision-ocr работает; decode ~50–68 t/s короткий,
   prefill ~922 t/s на ~41k входе, VRAM 23,3 GiB (mmap+fit), 43 °C, PCIe Gen4.
   results/lab-20261206-llama-control-smoke.jsonl + лог сервера.
7. Скачивание 120 ГБ (host-скрипт /root/qwen4-dl.sh, лог /mnt/ai-models/models/Qwen4-variants-dl.log):
   на момент остановки 11/15 — ggml-org и OpenUncensored полностью; у Heretic главный
   33,5 GiB файл готов, осталось ~3–4 (mmproj, mtp, LoRA V2) + SHA256SUMS.local.
   Зона: /mnt/ai-models/models/Qwen4-variants (в CT128 читается как /mnt/models-store/Qwen4-variants,
   ro; запись только через хост).
8. Strata-пакеты контроля: /mnt/models-store/Qwen4-35B-A3B/{Balanced,MTP,Vision}.strata +
   Qwen4-35B-A3B-PLE-Q4.gguf.

## Следующие шаги (порядок)
1. Проверить окончание скачки (15 DONE + SHA256SUMS.local; сверить oid с HF).
2. Полная батарея llama/контроль pass1 (:8081) + телеметрия; позже повторы (медианы ≥3).
3. Strata q4_lite: profile JSON для serve (--model Balanced --ple-gguf PLE-Q4 --mtp --vision
   --max-context 524288 --kv int8 --ple-io ram, parallel 1) → `serve --plan` → остановить
   llama (:8081 занимает 23,3 GiB) → serve на :8082 → та же батарея.
4. Seppia serve на контроле → батарея.
5. Батареи OpenUncensored и Heretic на llama.cpp (для Heretic V2 LoRA через --lora-scaled).
6. Выбор победителя по качеству (verdict батареи), затем сравнение движков на победителе,
   оптимизация по одному параметру, лестница 8K→512K, Vision suite, повторные прогоны.
7. HTML-отчёт для владельца + инструкция переноса в CT131.

## Грабли
- Номера /dev/nvidiaN и индексы nvidia-smi меняются после ребута — сверять по UUID.
- Хост-скрипт gpu-lab-slots-bind.sh может вернуть dev4/dev5 в 128.conf — проверять перед стартом CT128.
- longdocs: 0.5 давал 41296 токенов вместо 32k; использовать 0.4 (в репо и в контейнере уже так).
- strata serve: только через --profile CONFIG.json; q4-lite флаги смотреть strings бинаря
  (--serve --vision --max-context --kv --mtp --slots --parallel --vram-budget --ple-io --threads...).
- Не путать заявленный контекст с рабочим; prefill chunk limit движка 4096 токена.
- llm-gpu test с хоста блокируется при активном инференсе CT130 — согласовывать с владельцем.
- Перед удалением файлов на общем NVMe проверять, не заняты ли они другими CT.

## Работа продолжается на VM206 (WIN-TEST-AI)
- Рабочий клон: Documents\CT128\LLM-Test-qwen4 (ветка main, свежий). НЕ трогать
  Documents\CT128\LLM-Test — там ветка gpu-lab-20261203 (линия GPULAB-003), есть
  незакоммиченные изменения другой сессии.
- Git: C:\Users\WIN-TEST-AI\AppData\Local\Programs\PortableGit-2.56.1.2\cmd\git.exe (нет в PATH);
  в обоих клонах идентичность AI ASUTP <kip.asutp.61@gmail.com>.
- Модель Z-code: провайдер ct130-local (http://192.168.1.130:8080/v1,
  qwen3.8-flash-next-unsloth-ud-q4_k_xl-vision); проверено с VM206 06.12 (HTTP 200 + ответ).
- Стенд: ssh proxmox (хост), pct exec 128; API llama внутри стенда — http://192.168.1.128:8081/v1.
