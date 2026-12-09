Strata 0.2.29 (Control 0.1.78, Engine 0.1.73) — финальная конфигурация Qwen3.8 Flash Next UD-Q4_K_XL на 2x RTX 3080.
Лаборатория CT128, 2026-12-09. Юнит: /etc/systemd/system/strata-final.service (config-final.json, черновик MTP, --spec 4).
Отчёт и измерения: репозиторий ZVP-asuai/LLM-Test, каталог strata-final-0229-20261209, тег strata-final-0.2.29-20261209.
Откат CT128 к прежней конфигурации: pct exec 128 -- bash /var/lib/strata-data/final-20261209/bin/final-rollback.sh
Перенос в CT130: ct130/README-ct130.md (команды для владельца).
