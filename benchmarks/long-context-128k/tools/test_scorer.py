#!/usr/bin/env python3
"""test_scorer.py — self-test скоринга LC128K: заведомо правильные ответы
должны давать PASS, заведомо неправильные — FAIL (без ложных суждений).
Запуск: python3 -I test_scorer.py (рядом с lc_scorer.py и ../answer-key.json)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lc_scorer  # noqa: E402

GOOD_LC01 = ('{"incident_id":"INC-1287","alarm_id":"ALM-204-17",'
             '"plc_tag":"DI_204_FB_LOSS","ps24b_voltage_v":24.1,'
             '"terminal_voltage_v":18.6,"terminal_resistance_ohm":"2,7 Ом",'
             '"repaired_voltage_v":"24.0","repaired_resistance_ohm":0.03}')
BAD_LC01_INC = GOOD_LC01.replace("INC-1287", "INC-1286")
BAD_LC01_RES = GOOD_LC01.replace('"repaired_resistance_ohm":0.03',
                                 '"repaired_resistance_ohm":0.3')
BAD_LC01_TXT = "Ответ: INC-1287, тревога ALM-204-17."

GOOD_LC02 = ("Первопричина: ослабленный клеммный зажим XT12-17 (X12:17).\n"
             "Доказательство 1: сопротивление зажима 2.7 ohm.\n"
             "Доказательство 2: напряжение на клемме 18.6 V при норме 24 V.\n"
             "Доказательство 3: PS-24B оставался 24.1 V, питание в норме.\n"
             "Доказательство 4: после ремонта 24.0 V и 0.03 ohm.\n"
             "INC-1286 (F-OC-12) не подтверждается — сверхтока не было.\n"
             "INC-1288 (PS-24A) не относится к INC-1287.")
BAD_LC02_NODEXCL = ("Первопричина: ослабленный зажим XT12-17, 2.7 ohm, 18.6 V, "
                    "PS-24B 24.1 V, после ремонта 24.0 V 0.03 ohm. "
                    "INC-1286 тоже сверхток F-OC-12. INC-1288 — это PS-24A.")
# v3: те же ID неразрывным дефисом U+2011 (пишет Seppia) — обязан PASS
GOOD_LC02_UNICODE = GOOD_LC02.replace("-", "\u2011")
# v3: дистракторы упомянуты как подтверждение, маркеров исключения нет
BAD_LC02_DISTRAW = ("Причина: зажим XT12-17 ослаб, 2.7 ohm и 18.6 V; PS-24B "
                    "24.1 V; после ремонта 24.0 V 0.03 ohm. "
                    "INC-1286 — аналогичный сверхток F-OC-12, INC-1288 — это "
                    "PS-24A (оба подтверждают версию питания).")

GOOD_LC03 = ("Контактор KM-204 отпал по interlock.\nЦепочка: ALM-204-17 -> "
             "DI_204_FB_LOSS -> X12:17 -> KM-204:A1 -> контактор KM-204.\n"
             "Документы: LOG-DISP-1287, PLC-EVT-1287, MEAS-1287, DRAW-REV-204.")
BAD_LC03_ORDER = ("Цепочка: DI_204_FB_LOSS -> ALM-204-17 -> X12:17 -> "
                  "KM-204:A1 -> KM-204.")
BAD_LC03_NESTED = ("Цепочка: ALM-204-17 -> DI_204_FB_LOSS -> X12:17 -> "
                   "KM-204:A1.")

GOOD_LC04 = ("Действующая ревизия ASU-204-R17, утверждена 2026-11-30T08:15:00, "
             "статус approved. Связь X12:17 -> KM-204:A1. R16 — черновик "
             "(не утверждён), отменён. R15 устарела (obsolete).")
BAD_LC04 = "Действующая ревизия ASU-204-R16, утверждена 2026-11-30T08:15:00."

_T = ["2026-11-29T14:02:11 — первая тревога ALM-204-17.",
      "2026-11-29T14:02:12 — напряжение на клемме 18.6 V.",
      "2026-11-29T14:02:15 — KM-204 отпал, останов VFD по interlock.",
      "2026-11-29T14:03:04 — зафиксировано сопротивление 2.7 ohm.",
      "2026-11-30T08:15:00 — ревизия R17 утверждена.",
      "2026-11-30T09:20:00 — начаты работы WO-7714.",
      "2026-11-30T09:37:00 — зажим заменён.",
      "2026-11-30T09:41:00 — контрольные измерения после ремонта.",
      "2026-11-30T09:44:00 — инцидент закрыт."]
GOOD_LC05 = "\n".join(_T) + "\nИнтервал: 19 ч 41 мин 49 с (70909 с)."
BAD_LC05_SWAP = "\n".join([_T[1], _T[0]] + _T[2:]) + "\nИтого 70909 секунд."
BAD_LC05_NOE = "\n".join(_T)  # без длительности

_PAD = ("Дополнительное описание состояния цепи и режима работы оборудования. " * 40)
GOOD_LC06 = (
    "Объект M-204, инцидент INC-1287: останов привода VFD-204.\n"
    "Первопричина — ослабленный клеммный зажим XT12-17 (клемма X12:17), "
    "плохой контакт.\nИзмерения: 18.6 V на клемме при норме 24 V, "
    "сопротивление 2.7 ohm.\nЦепь: тревога ALM-204-17, тег DI_204_FB_LOSS, "
    "клемма X12:17, контакт KM-204:A1.\nХронология: первая тревога в "
    "2026-11-29T14:02:11, схема ASU-204-R17 утверждена 2026-11-30.\n"
    "PS-24B оставался 24.1 V — отказ источника питания не подтверждается.\n"
    "F-OC-12 не зафиксирован — версия сверхтока исключена.\n"
    "WO-7714: зажим заменён; после ремонта 24.0 V и 0.03 ohm.\n"
    "Питание шкафа стабильно, телеметрия без отклонений после пуска, "
    "персонал выполнил регламентную проверку всех цепей управления и "
    "записал результаты в журнал.\n" + _PAD)
BAD_LC06 = ("Объект M-204, инцидент INC-1287. Причина — обрыв кабеля питания "
            "насоса. Измерения отсутствуют. Отчёт короткий.\n" + _PAD)


def check(name, got, expect):
    ok = bool(got.get("pass")) == expect
    print("%-40s expect=%-5s got=%-5s %s" % (
        name, "PASS" if expect else "FAIL", "PASS" if got.get("pass") else "FAIL",
        "OK" if ok else "MISMATCH"))
    return ok


def main():
    res = []
    S = lc_scorer.score_task
    res.append(check("lc01 good", S("lc01-multi-needle", GOOD_LC01), True))
    res.append(check("lc01 bad incident", S("lc01-multi-needle", BAD_LC01_INC), False))
    res.append(check("lc01 bad resistance", S("lc01-multi-needle", BAD_LC01_RES), False))
    res.append(check("lc01 no json", S("lc01-multi-needle", BAD_LC01_TXT), False))
    res.append(check("lc02 good", S("lc02-fault-search", GOOD_LC02), True))
    res.append(check("lc02 no exclusion", S("lc02-fault-search", BAD_LC02_NODEXCL), False))
    res.append(check("lc02 good unicode-dashes",
                     S("lc02-fault-search", GOOD_LC02_UNICODE), True))
    res.append(check("lc02 distractors-as-confirm",
                     S("lc02-fault-search", BAD_LC02_DISTRAW), False))
    res.append(check("lc02 no evidence", S("lc02-fault-search", "Зажим ослаблен."), False))
    res.append(check("lc03 good", S("lc03-cross-document-join", GOOD_LC03), True))
    res.append(check("lc03 bad order", S("lc03-cross-document-join", BAD_LC03_ORDER), False))
    res.append(check("lc03 nested KM-204 missing",
                     S("lc03-cross-document-join", BAD_LC03_NESTED), False))
    res.append(check("lc04 good", S("lc04-revision-conflict", GOOD_LC04), True))
    res.append(check("lc04 bad rev", S("lc04-revision-conflict", BAD_LC04), False))
    res.append(check("lc05 good", S("lc05-timeline", GOOD_LC05), True))
    res.append(check("lc05 swapped", S("lc05-timeline", BAD_LC05_SWAP), False))
    res.append(check("lc05 no elapsed", S("lc05-timeline", BAD_LC05_NOE), False))
    g6 = S("lc06-engineering-report", GOOD_LC06)
    res.append(check("lc06 good (wc=%d score=%d)" % (g6["word_count"], g6["score"]),
                     g6, True))
    b6 = S("lc06-engineering-report", BAD_LC06)
    res.append(check("lc06 bad rootcause", b6, False))
    print("SELFTEST %s (%d/%d)" % ("PASS" if all(res) else "FAIL",
                                   sum(res), len(res)))
    raise SystemExit(0 if all(res) else 1)


if __name__ == "__main__":
    main()
