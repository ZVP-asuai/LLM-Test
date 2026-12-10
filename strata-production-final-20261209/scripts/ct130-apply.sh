#!/bin/bash
# ct130-apply.sh — одноразовый перенос финальной конфигурации Strata в CT130 (запускать внутри CT130 от root):
#   pct exec 130 -- bash /var/lib/strata-data/final-20261209/ct130/ct130-apply.sh --dry           показать план, ничего не меняя
#   pct exec 130 -- bash /var/lib/strata-data/final-20261209/ct130/ct130-apply.sh --yes           применить: сервис с ключом API
#   pct exec 130 -- bash /var/lib/strata-data/final-20261209/ct130/ct130-apply.sh --yes --no-key  применить: сервис БЕЗ ключа API
# Что делает: (1) предварительная проверка — при любом препятствии ничего не меняется; (2) юнит strata-final.service
# (модель грузится при старте, готовность = API отвечает и модель занимает VRAM на обеих картах); (3) прежние экземпляры
# Strata останавливаются и отключаются, их прежнее состояние сохраняется для отката; (4) запуск, один контрольный запрос
# к API и проверка доступа из сети: с ключом — сервис отвечает только с верным ключом; с --no-key — отвечает без ключа.
# Если память карт после остановки прежнего экземпляра не освободилась, новый юнит не запустился или контрольный запрос
# не прошёл — автоматически вызывается ct130-rollback.sh (возвращается прежний экземпляр).
# --no-key — только по решению владельца (10.12.2026: «никакие ключи не нужны»): без ключа API сервисом сможет
# воспользоваться любой, кто достигает порта 8080 — так работал прежний экземпляр CT130. Если файл ключа
# /etc/strata/strata.env уже задаёт ключ, --no-key неприменим.
# Ни одна модель, конфигурация или результат в CT130 не удаляется и не перезаписывается: всё новое лежит в
# /var/lib/strata-data/final-20261209. Откат в любой момент — ct130-rollback.sh.
# Если strata-final уже работает, сценарий ничего не делает (проверка — ct130-verify.sh).
# Версия 2 (10.12.2026): прежний экземпляр CT130 разыскивается и по его фактическому имени юнита
# qwen-3.8v-flash-u-256k.service; файл ключа в юните необязательный; STRATA_ALLOWED_HOSTS — адрес CT130.
set -u
F=/var/lib/strata-data/final-20261209
UNIT=/etc/systemd/system/strata-final.service
ENVF=/etc/strata/strata.env
OLDUNIT=qwen-3.8v-flash-u-256k.service
STATE=$F/ct130/state/old-units.txt
DRY=0; YES=0; NOKEY=0
for a in "$@"; do case "$a" in --dry) DRY=1;; --yes) YES=1;; --no-key) NOKEY=1;; -h|--help) sed -n '2,19p' "$0"; exit 0;; *) echo "неизвестный ключ $a"; exit 2;; esac; done
echo "=== ct130-apply $(date '+%F %T') dry=$DRY, режим: $([ "$NOKEY" = 1 ] && echo 'БЕЗ ключа API (--no-key)' || echo 'с ключом API')"
PC=(--before-stop)
if [ "$NOKEY" = 1 ]; then
  if [ -f "$ENVF" ] && grep -q '^STRATA_API_KEY=..*' "$ENVF"; then echo "=== $ENVF уже задаёт STRATA_API_KEY — ключ --no-key неприменим, запустите без него"; exit 2; fi
  PC+=(--allow-no-key)
fi
if [ "$(systemctl is-active strata-final 2>/dev/null)" = active ]; then
  echo "=== strata-final уже работает — повторный перенос не нужен, ничего не изменено (проверка: ct130-verify.sh; перезапуск: systemctl restart strata-final.service)"
  exit 0
fi
if ! bash "$F/ct130/ct130-precheck.sh" "${PC[@]}"; then echo "=== предварительная проверка не пройдена — ничего не меняется"; exit 1; fi
old=$(systemctl list-unit-files --no-legend --plain 'strata*.service' "$OLDUNIT" 2>/dev/null | awk '{print $1}' | sort -u | grep -v -E '^strata-final\.service$|@\.service$')
oldinst=$(systemctl list-units --all --no-legend --plain 'strata@*.service' 2>/dev/null | awk '{print $1}')
cfgsha=$(sha256sum "$F/config-ct130.json" | cut -d' ' -f1)
cat > "${UNIT}.new" <<EOF
[Unit]
Description=Strata 0.2.29 - Qwen3.8 Flash Next UD-Q4_K_XL on 2x RTX 3080 (final config 2026-12-09, CT130)
Documentation=file://$F/ct130/README-ct130.md
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=strata
Group=strata
WorkingDirectory=$F/terminal/0.1.78
Environment=HOME=$F/home
Environment=CUDA_DEVICE_ORDER=PCI_BUS_ID
EnvironmentFile=-$ENVF
Environment=STRATA_ALLOWED_HOSTS=192.168.1.130,127.0.0.1
ExecStart=$F/terminal/0.1.78/python/bin/python3.12 -m serve.server --engine strata --config $F/config-ct130.json --tokenizer $F/pack/unsloth-ud-q4_k_xl-ablm06/tokenizer --host 0.0.0.0 --port 8080 --parallel 1 --offline --no-fit-max-tokens
ExecStartPost=/usr/bin/python3 $F/ct130/ct130-ready.py --port 8080 --unit strata-final --gpus 0,1 --min-vram-mib 15000 --timeout 800
TimeoutStartSec=900
TimeoutStopSec=120
Restart=on-failure
RestartSec=10
LimitMEMLOCK=infinity
StandardOutput=append:$F/logs/server-ct130.log
StandardError=append:$F/logs/server-ct130.log

[Install]
WantedBy=multi-user.target
EOF
echo "--- юнит strata-final.service (config-ct130.json sha256=$cfgsha):"; sed 's/^/      /' "${UNIT}.new"
OLDALL=; for u in $oldinst $old; do case " $OLDALL " in *" $u "*) ;; *) OLDALL="$OLDALL $u";; esac; done; OLDALL=${OLDALL# }
echo "--- прежние экземпляры Strata, которые будут остановлены и отключены: ${OLDALL:-нет}"
if [ "$DRY" = 1 ]; then mv "${UNIT}.new" /tmp/strata-final.service.ct130.preview; echo "=== --dry: ничего не изменено; юнит для просмотра — /tmp/strata-final.service.ct130.preview"; exit 0; fi
if [ "$YES" != 1 ]; then echo "=== без --yes ничего не изменено (запустите с --dry для просмотра плана)"; rm -f "${UNIT}.new"; exit 0; fi

install -d -o strata -g strata "$F/logs"
chown -R strata:strata "$F"   # только новый каталог комплекта (в CT128 владелец strata имеет те же uid/gid, но это не гарантировано)
mkdir -p "$F/ct130/state"; touch "$STATE"
echo "--- открытых соединений клиентов с портом 8080 перед остановкой: $(ss -Htn state established '( sport = :8080 )' 2>/dev/null | wc -l)"
for u in $OLDALL; do
  grep -q "^$u " "$STATE" || echo "$u $(systemctl is-enabled "$u" 2>/dev/null || true) $(systemctl is-active "$u" 2>/dev/null || true)" >> "$STATE"
done
echo "--- сохранённое состояние прежних юнитов (для отката; юнит, включён ли, работал ли):"; sed 's/^/      /' "$STATE"
for u in $OLDALL; do systemctl stop "$u" 2>&1 | grep -v '^$' | sed "s/^/      stop $u: /"; done
for u in $old; do systemctl disable "$u" 2>&1 | grep -v '^$' | sed "s/^/      disable $u: /"; done
free=0
for i in $(seq 1 60); do
  m=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | sort -n | tail -n 1)
  [ "${m:-9999}" -lt 1024 ] && { free=1; break; }
  sleep 2
done
if [ "$free" != 1 ]; then
  echo "=== память карт не освободилась за 120 с ($(nvidia-smi --query-gpu=memory.used --format=csv,noheader | tr '\n' ' ')MiB); кто её держит:"
  nvidia-smi --query-compute-apps=pid,process_name,used_memory --format=csv,noheader | sed 's/^/      /'
  rm -f "${UNIT}.new"
  bash "$F/ct130/ct130-rollback.sh"; exit 1
fi
mv "${UNIT}.new" "$UNIT"
systemctl daemon-reload
systemctl enable strata-final.service 2>&1 | sed 's/^/      /'
T0=$(date +%s)
systemctl start strata-final.service; RC=$?
T1=$(( $(date +%s) - T0 ))
echo "=== старт strata-final: rc=$RC, $T1 с (включая загрузку модели и проверку готовности), $(date '+%F %T')"
systemctl show strata-final -p ActiveState -p SubState -p NRestarts -p Result | tr '\n' ' '; echo
nvidia-smi --query-gpu=index,name,memory.used,temperature.gpu,power.draw --format=csv,noheader | sed 's/^/      /'
tail -n 15 "$F/logs/server-ct130.log" | sed 's/^/      | /'
if [ "$RC" != 0 ] || [ "$(systemctl is-active strata-final)" != active ]; then
  echo "=== юнит не перешёл в рабочее состояние — откат к прежнему экземпляру"
  bash "$F/ct130/ct130-rollback.sh"; exit 1
fi
if [ "$NOKEY" = 1 ]; then KEY=; else KEY=$(grep -m1 '^STRATA_API_KEY=' "$ENVF" | cut -d= -f2-); KEY=${KEY%\"}; KEY=${KEY#\"}; KEY=${KEY%\'}; KEY=${KEY#\'}; fi
export STRATA_API_KEY="$KEY" CT130_NO_KEY=$NOKEY   # значение ключа не печатается
LANIP=$(hostname -I 2>/dev/null | awk '{print $1}'); export LANIP
python3 - <<'PY'
import json, os, sys, time, urllib.error, urllib.request
nokey = os.environ.get("CT130_NO_KEY") == "1"
base, key = "http://127.0.0.1:8080", "" if nokey else os.environ.get("STRATA_API_KEY", "")
def call(base, path="/v1/models", auth=None, body=None):
    headers = {"Content-Type": "application/json"}
    if auth:
        headers["Authorization"] = "Bearer " + auth
    req = urllib.request.Request(base + path, data=json.dumps(body).encode("utf-8") if body else None, headers=headers)
    with urllib.request.urlopen(req, timeout=600) as r:
        return r.status, json.loads(r.read().decode("utf-8"))
def code_or_error(base, auth):
    try:
        return call(base, auth=auth)[0]
    except urllib.error.HTTPError as e:
        return e.code
    except Exception as e:
        return str(e)
try:
    st, models = call(base, auth=key)
    mid = models["data"][0]["id"]
    t = time.time()
    _, r = call(base, "/v1/chat/completions", key, {"model": mid, "messages": [{"role": "user", "content": "Вычисли 17 × 23. Дай только число."}],
                                                     "max_tokens": 96, "temperature": 0.0})
    answer = (r["choices"][0]["message"].get("content") or "").strip()
except urllib.error.HTTPError as e:
    print("КОНТРОЛЬ API: запрос не прошёл — HTTP %s %s; ответ сервиса: %s" % (e.code, e.reason, e.read().decode("utf-8", "replace")[:200]))
    sys.exit(6)
except Exception as e:
    print("КОНТРОЛЬ API: запрос не прошёл — %r" % (e,))
    sys.exit(6)
print("КОНТРОЛЬ API: /v1/models -> %s, id=%s; ответ=%r; токены=%s; %.1f с" % (st, mid, answer[:60], r.get("usage"), time.time() - t))
hit = "391" in answer
print("КОНТРОЛЬ ОТВЕТА: ожидается 391 — %s" % ("СОВПАЛО" if hit else "НЕ СОВПАЛО (ответ показан строкой выше)"))
if not hit:
    sys.exit(5)
lan = os.environ.get("LANIP", "")
if not lan:
    print("КОНТРОЛЬ ДОСТУПА: сетевой адрес контейнера не найден — проверка из сети пропущена")
    sys.exit(0)
c_none = code_or_error("http://%s:8080" % lan, None)
if nokey:
    print("КОНТРОЛЬ ДОСТУПА БЕЗ КЛЮЧА (%s:8080): без ключа -> %s" % (lan, c_none))
    print("ВНИМАНИЕ: сервис работает без ключа API — им может воспользоваться любой, кто достигает порта 8080 (режим --no-key по решению владельца)")
    sys.exit(0 if c_none == 200 else 4)
c_bad = code_or_error("http://%s:8080" % lan, "wrong-key-for-check")
print("КОНТРОЛЬ КЛЮЧА (%s:8080): без ключа -> %s; с неверным ключом -> %s" % (lan, c_none, c_bad))
sys.exit(3 if (c_none == 200 and c_bad == 200) else 0)
PY
CCTL=$?
if [ "$CCTL" = 5 ]; then
  echo "=== контрольный запрос к API не пройден (нет ответа 391) — откат к прежнему экземпляру"
  bash "$F/ct130/ct130-rollback.sh"; exit 1
fi
if [ "$CCTL" = 4 ]; then
  echo "=== из сети сервис не отвечает без ключа, хотя выбран режим --no-key, — клиенты без ключа останутся без доступа; откат к прежнему экземпляру"
  bash "$F/ct130/ct130-rollback.sh"; exit 1
fi
if [ "$CCTL" = 3 ]; then
  echo "=== API отвечает из сети и без ключа, и с неверным ключом — сервис в таком виде оставлять нельзя; откат к прежнему экземпляру"
  bash "$F/ct130/ct130-rollback.sh"; exit 1
fi
if [ "$CCTL" = 6 ]; then
  echo "=== сервис не ответил на запрос API (причина строкой выше) — откат к прежнему экземпляру"
  bash "$F/ct130/ct130-rollback.sh"; exit 1
fi
if [ "$CCTL" != 0 ]; then
  echo "=== контрольный запрос к API не прошёл — откат к прежнему экземпляру"
  bash "$F/ct130/ct130-rollback.sh"; exit 1
fi
echo "=== ct130-apply завершён $(date '+%F %T'). Журналы: $F/logs/server-ct130.log, $F/logs/engine-ct130.log. Откат: pct exec 130 -- bash $F/ct130/ct130-rollback.sh"
