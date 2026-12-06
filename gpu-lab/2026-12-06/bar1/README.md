# BAR1 Resize в CT128

На всех четырёх картах Region 1, PCIe ReBAR current size, sysfs resource
и NVIDIA BAR1 Total согласованно показывают 256 MiB. RTX 3090
рекламирует размеры до 32 GiB. RTX 3080 рекламируют размеры до 256 MiB.
[Закреплённый исходник BAR1 Resize](https://github.com/noon-at-cgn/geforce-bar1-resize/tree/53466608917ff5d8c660eefcee7c7e6c4261ef1b).
Проверка двух целевых RTX 3080 распознала VSEC и предложила увеличить
BAR1 до 32 GiB. Сейчас за каждым root port выделено 288 MiB
prefetchable MMIO, поэтому измерение после resize должно подтвердить
расширение обоих окон. Аудиофункции обеих карт привязаны к snd_hda_intel.
Dry-run с адресным списком карт, LAYOUT=off и DRIVER_OPTION=off прошёл.
На пробной загрузке в 15:39 MSK обе карты увеличены до 32 GiB.
Для обеих подтверждены 0x610.L=00001c81, размер ReBAR в Config
Space, 32 GiB в Region 1, диапазон sysfs длиной 32 GiB и NVIDIA
BAR1 Total 32768 MiB. Окно каждого root port выросло до 32800 MiB.
У остальных GPU остались 256 MiB. NVIDIA 620.70.06 видит все четыре
карты. Xid, PCIe Bus Error и Fatal/Uncorrected AER в журнале нет.
Матрица P2P на штатном драйвере по-прежнему GNS.

Адресная установка из закреплённого архива:

```bash
bash install.sh --yes --cards '0000:01:00.0 0000:c1:00.0' --size 32G \
  --layout off --driver-option off
```

Для изолированной проверки drop-in сервиса задаёт
`ConditionKernelCommandLine=ct128_bar1_trial`. Отдельная запись
GRUB `ct128-bar1-resize-trial` добавляет этот флаг и использует
штатный initramfs. После запуска флаг в grubenv снят. Для отката
выбрать штатную запись и на следующем старте сверить BAR1 256 MiB
через lspci, sysfs и NVIDIA. Пробная загрузка выявила разовый отказ
llm-gpu-restore.service. Повторный запуск штатного сервиса вернул
CT131 и режим prod, конфигурация сервиса не менялась.

CUDA GEMM в CT128 после resize, без GPU Unlock:

| PCIe | FP16, TFLOPS | BF16, TFLOPS | TF32, TFLOPS | Расхождения |
|---|---:|---:|---:|---:|---:|
| 01:00.0 | 53,922 | 53,892 | 27,475 | 0 |
| c1:00.0 | 53,857 | 53,856 | 27,471 | 0 |

[Исходник контрольного cuBLAS GEMM](../gpu-unlock/gpu-gemm-baseline.cu).
