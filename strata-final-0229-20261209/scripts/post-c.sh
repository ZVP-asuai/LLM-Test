# post-c.sh — повторная проверка комплекта переноса CT130 после правки сценариев (без записи на диск лаборатории и без
# остановки сервиса): синтаксис сценариев и встроенного Python, сборка комплекта в /dev/shm со сверкой манифеста,
# прогон ct130-precheck.sh из распакованного комплекта, прогон ct130-apply.sh --dry на временной копии сценариев, где
# путь хранилища модели и файл ключа заменены на лабораторные, а каталог комплекта — на распакованный в /dev/shm,
# и контрольный запрос к работающему финальному юниту тем же кодом, что в ct130-apply.sh.
F=/var/lib/strata-data/final-20261209; T=$F/tests
M="/mnt/models/Qwen 3.8V Flash Next/Qwen 3.8V Flash (Q4) U"
TD=/dev/shm/final-bundle-test; X=$TD/ct128test
echo "POST_C start $(date '+%F %T')"
echo "--- syntax"
for s in ct130-precheck.sh ct130-apply.sh ct130-rollback.sh make-bundle.sh; do bash -n "$F/ct130/$s" && echo "OK    bash -n $s"; done
python3 -I -c "import ast; ast.parse(open('$F/ct130/ct130-ready.py', encoding='utf-8').read()); print('OK    ct130-ready.py: syntax')"
awk "/^python3 - <<'PY'$/{f=1; next} /^PY$/{f=0} f" "$F/ct130/ct130-apply.sh" > /dev/shm/ct130-ctl.py
python3 -I -c "import ast; ast.parse(open('/dev/shm/ct130-ctl.py', encoding='utf-8').read()); print('OK    python heredoc in ct130-apply.sh: syntax')"
/usr/bin/python3 -c "import json, urllib.error, urllib.request; print('OK    system python3 has json, urllib.error, urllib.request')"
rm -f /dev/shm/ct130-ctl.py
echo "--- bundle test"
rm -rf $TD; mkdir -p $TD/var/lib/strata-data
T0=$(date +%s)
bash $F/ct130/make-bundle.sh 2> $T/bundle-make-3.log | tar -C $TD/var/lib/strata-data -xf -; RC=${PIPESTATUS[0]}
echo "bundle rc=$RC $(( $(date +%s) - T0 )) s"; cat $T/bundle-make-3.log
( cd $TD/var/lib/strata-data && sha256sum --quiet -c $F/ct130/SHA256SUMS.bundle ) 2> $T/bundle-verify-3.log; VRC=$?
echo "verify rc=$VRC lines_in_manifest=$(wc -l < $F/ct130/SHA256SUMS.bundle) mismatches=$(wc -l < $T/bundle-verify-3.log)"; head -n 10 $T/bundle-verify-3.log
cp $F/ct130/SHA256SUMS.bundle $T/bundle-manifest-final.txt
echo "--- extracted"; du -sh $TD; ( cd $TD/var/lib/strata-data/final-20261209 && for d in *; do [ -d "$d" ] && echo "      $d: $(find "$d" -type f | wc -l) files, $(du -sh "$d" | cut -f1)"; done )
echo "--- delivered scripts are the updated ones"
B=$TD/var/lib/strata-data/final-20261209/ct130
sha256sum $B/ct130-precheck.sh $B/ct130-apply.sh $B/README-ct130.md | cut -c1-16,65-
echo "      runuser lines in delivered precheck: $(grep -c 'runuser -u strata' $B/ct130-precheck.sh); code_or_error lines in delivered apply: $(grep -c 'code_or_error' $B/ct130-apply.sh)"
echo "--- 1) ct130-precheck.sh from the extracted bundle, unmodified, in CT128 (one FAIL is expected: in the lab the pack, expert profile and MTP layer lie outside final-20261209/, so the bundle manifest does not match; every other check must pass)"
bash $B/ct130-precheck.sh --before-stop > $X.precheck.orig.out 2>&1; PRC=$?
sed 's/^/      | /' $X.precheck.orig.out
echo "      exit=$PRC"
echo "--- 2) ct130-apply.sh --dry on a temporary copy laid out as in CT130 (bundle -> extracted copy in /dev/shm; model -> /mnt/models; key file -> temporary file with a fake key; unit path -> /dev/shm)"
mkdir -p $X
printf 'STRATA_API_KEY=test-key-not-real\n' > $X/strata.env
sed -e 's#/mnt/models-store#/mnt/models#g' -e "s#^ENVF=/etc/strata/strata.env\$#ENVF=$X/strata.env#" -e "s#^F=/var/lib/strata-data/final-20261209\$#F=$TD/var/lib/strata-data/final-20261209#" -e "s#(cd /var/lib/strata-data && sha256sum#(cd $TD/var/lib/strata-data \&\& sha256sum#" $B/ct130-precheck.sh > $X/ct130-precheck.sh
sed -e "s#^ENVF=/etc/strata/strata.env\$#ENVF=$X/strata.env#" -e "s#^F=/var/lib/strata-data/final-20261209\$#F=$TD/var/lib/strata-data/final-20261209#" -e "s#^UNIT=/etc/systemd/system/strata-final.service\$#UNIT=$X/strata-final.service#" \
    -e "s#bash \"\$F/ct130/ct130-precheck.sh\" --before-stop#bash $X/ct130-precheck.sh --before-stop#" -e "s#/tmp/strata-final.service.ct130.preview#$X/strata-final.service.ct130.preview#" $B/ct130-apply.sh > $X/ct130-apply.sh
echo "      diff apply (orig vs test copy):"; diff $B/ct130-apply.sh $X/ct130-apply.sh | sed 's/^/        /'
echo "      diff precheck (orig vs test copy):"; diff $B/ct130-precheck.sh $X/ct130-precheck.sh | sed 's/^/        /'
bash $X/ct130-apply.sh --dry > $T/bundle-apply-dry.out 2>&1; ARC=$?
sed 's/^/      | /' $T/bundle-apply-dry.out
echo "      exit=$ARC"
grep -c "" $X/strata-final.service.ct130.preview 2>/dev/null | sed 's/^/      preview unit lines: /'
echo "      preview unit exists: $([ -f $X/strata-final.service.ct130.preview ] && echo yes || echo no); nothing left in /etc/systemd/system: $(ls /etc/systemd/system/strata-final.service.new 2>/dev/null | wc -l) .new files"
cp $X.precheck.orig.out $T/bundle-precheck-in-ct128.out.txt
echo "--- 3) control request code from ct130-apply.sh against the running lab unit (no key there; one short request)"
python3 -I - <<'PY'
import json, time, urllib.error, urllib.request
base = "http://127.0.0.1:8080"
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
st, models = call(base)
mid = models["data"][0]["id"]
t = time.time()
_, r = call(base, "/v1/chat/completions", None, {"model": mid, "messages": [{"role": "user", "content": "Вычисли 17 × 23. Дай только число."}],
                                                  "max_tokens": 96, "temperature": 0.0})
msg = r["choices"][0]["message"]
answer = (msg.get("content") or "").strip()
reasoning = msg.get("reasoning_content") or msg.get("reasoning") or ""
print("КОНТРОЛЬ (лабораторный юнит, ключа нет): /v1/models -> %s, id=%s; ответ=%r; конец рассуждения=%r; usage=%s; finish=%s; %.1f с" % (
    st, mid, answer[:60], reasoning[-90:], r.get("usage"), r["choices"][0].get("finish_reason"), time.time() - t))
print("КОНТРОЛЬ ОТВЕТА: ожидается 391 — %s" % ("СОВПАЛО" if "391" in answer else "НЕ СОВПАЛО"))
print("КОНТРОЛЬ КЛЮЧА (в CT128 ключа нет, поэтому оба запроса обязаны пройти): без ключа -> %s; с неверным ключом -> %s" % (
    code_or_error(base, None), code_or_error(base, "wrong-key-for-check")))
PY
echo "--- 4) ct130-ready.py (ExecStartPost of the CT130 unit) against the running lab unit: one positive and two negative cases"
/usr/bin/python3 $F/ct130/ct130-ready.py --port 8080 --unit strata-final --gpus 0,1 --min-vram-mib 15000 --timeout 20 2>&1 | sed 's/^/      | /'; echo "      exit=${PIPESTATUS[0]} (expected 0)"
/usr/bin/python3 $F/ct130/ct130-ready.py --port 8080 --unit strata-final --gpus 0,1,9 --min-vram-mib 15000 --timeout 4 2>&1 | tail -n 1 | sed 's/^/      | /'; echo "      exit=${PIPESTATUS[0]} (expected 1: GPU 9 does not exist)"
/usr/bin/python3 $F/ct130/ct130-ready.py --port 8080 --unit strata-final --gpus 0,1 --min-vram-mib 20000 --timeout 4 2>&1 | tail -n 1 | sed 's/^/      | /'; echo "      exit=${PIPESTATUS[0]} (expected 1: threshold above the physical memory)"
echo "--- README.txt pointed to by Documentation= of the lab unit"
cat > $F/README.txt <<'EOF'
Strata 0.2.29 (Control 0.1.78, Engine 0.1.73) — финальная конфигурация Qwen3.8 Flash Next UD-Q4_K_XL на 2x RTX 3080.
Лаборатория CT128, 2026-12-09. Юнит: /etc/systemd/system/strata-final.service (config-final.json, черновик MTP, --spec 4).
Отчёт и измерения: репозиторий ZVP-asuai/LLM-Test, каталог strata-final-0229-20261209, тег strata-final-0.2.29-20261209.
Откат CT128 к прежней конфигурации: pct exec 128 -- bash /var/lib/strata-data/final-20261209/bin/final-rollback.sh
Перенос в CT130: ct130/README-ct130.md (команды для владельца).
EOF
chmod 644 $F/README.txt; echo "      written: $(wc -l < $F/README.txt) lines, $(stat -c %s $F/README.txt) B"
echo "--- lab unit untouched"; systemctl is-active strata-final; systemctl is-enabled strata-final; curl -s -m 5 -o /dev/null -w "health=%{http_code}\n" http://127.0.0.1:8080/health
sha256sum /etc/systemd/system/strata-final.service | cut -c1-16,65-
cp $T/bundle-apply-dry.out $T/bundle-apply-dry.out.txt
cp $T/bundle-make-3.log $T/bundle-make-3.log.txt
echo "--- bytecode caches left by earlier checks (removed; they are not part of the bundle)"
for d in $F/ct130/__pycache__ $F/bin/__pycache__; do [ -d "$d" ] && { ls -A "$d" | sed "s#^#      $d/: #"; rm -rf "$d"; }; done
echo "--- final hashes of the migration scripts and configs -> tests/component-sha256-2.txt"
{ echo "# sha256 at $(date '+%F %T') after the last edit of the migration scripts (component-sha256.txt of 20:00:17 has older hashes of ct130/*.sh)"; sha256sum $F/config-*.json $F/strata-final.service.copy /etc/systemd/system/strata-final.service $F/README.txt $F/ct130/*.sh $F/ct130/*.py $F/ct130/README-ct130.md $F/ct130/SHA256SUMS.bundle $F/bin/*.sh $F/bin/*.py 2>&1; } > $T/component-sha256-2.txt
echo "      $(wc -l < $T/component-sha256-2.txt) lines"; grep -E 'ct130/|config-final|config-ct130|strata-final' $T/component-sha256-2.txt | cut -c1-16,65- | sed 's#/var/lib/strata-data/final-20261209/##' | sed 's/^/      /'
rm -rf $TD; echo "test dir removed; /dev/shm entries: $(ls -A /dev/shm | wc -l)"; ls -A $F/ct130 | sed 's/^/      /'
echo POST_C_END $(date '+%F %T')
