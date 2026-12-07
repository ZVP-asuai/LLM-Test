#!/usr/bin/env python3
"""qf_report.py SUMMARY_JSON OUT_HTML — интерактивный REPORT.html.

Единый self-contained файл: данные встроены, vanilla JS рисует SVG-графики
зависимости метрик от размера окна (линии = задачи) + таблицы opt-матрицы и
тёплого пробника. В stdout печатает markdown-таблицы ladder для REPORT-RU.md.
"""
import json
import sys

METRICS = [
    ("ttft_s", "TTFT до первого токена, c"),
    ("prefill_tps", "Prefill, tok/s"),
    ("decode_tps", "Decode, tok/s"),
    ("total_s", "Полное время ответа, c"),
    ("energy_j", "Энергия GPU на запрос, кДж→Дж"),
    ("avg_power_w", "Средняя мощность, Вт"),
    ("max_temp_c", "Макс. температура ядра, °C"),
    ("max_memtemp_c", "Макс. Memory Junction, °C"),
    ("avg_pcie_tx_mb_s", "PCIe TX, МБ/с"),
    ("avg_cpu_pct", "CPU busy, %"),
    ("reasoning_tokens_est", "Reasoning-токены (оценка)"),
    ("visible_tokens", "Visible-токены"),
]

HTML_TMPL = """<!DOCTYPE html>
<html lang="ru"><head><meta charset="utf-8">
<title>CT128-QE-FINAL-v1 — QEngine+Qwen4, лестница контекста 8K..512K</title>
<style>
 body{font-family:system-ui,Segoe UI,Arial,sans-serif;margin:24px;color:#15202b;background:#fafbfc}
 h1{font-size:22px} h2{font-size:17px;margin-top:28px;border-bottom:2px solid #d8dee4;padding-bottom:4px}
 .meta{color:#57606a;font-size:13px}
 .charts{display:grid;grid-template-columns:repeat(auto-fill,minmax(430px,1fr));gap:14px}
 .card{background:#fff;border:1px solid #d8dee4;border-radius:8px;padding:8px 10px}
 .card h3{margin:2px 0 6px;font-size:13px;font-weight:600}
 table{border-collapse:collapse;font-size:12.5px;background:#fff;margin:8px 0}
 th,td{border:1px solid #d8dee4;padding:3px 8px;text-align:right}
 th:first-child,td:first-child{text-align:left}
 .ok{color:#1a7f37;font-weight:600}.bad{color:#cf222e;font-weight:600}
 .note{background:#fff8c5;border:1px solid #d4a72c;border-radius:6px;padding:8px 12px;font-size:13px}
 select{font-size:13px;padding:2px 6px}
</style></head><body>
<h1>QEngine + Qwen4-35B-A3B A-KF: лестница контекста 8K → 512K (RTX 3090, CT128)</h1>
<p class="meta">CT128-QE-FINAL-v1 · профиль: FLASH_KV_BITS=4, FLASH_MAX_SEQS=1, MTP/DFlash2 auto,
vision on, max-ctx 512K · reasoning xhigh (проверен A/B) · temp 0 / top_p 1 · холодный контекст, 2 повтора</p>
<div id="verify" class="note"></div>
<h2>1. Метрики от размера окна <select id="mSel"></select></h2>
<div class="charts" id="charts"></div>
<h2>2. Качество по окнам</h2>
<div id="quality"></div>
<h2>3. Opt-матрица (один фактор: MTP-only, KV-FP8; база — ladder)</h2>
<div id="opt"></div>
<h2>4. Тёплый KV / многошаговый диалог</h2>
<div id="warm"></div>
<h2>5. Исключённые прогоны (не попали в холодный рейтинг)</h2>
<div id="excl"></div>
<h2>6. A/B 1.7.3 vs 1.7.4 (одиночные, профильный конфиг)</h2>
__AB74__
<h2>7. Параллелизм (8–16K, FLASH_MAX_SEQS=1/2/4/8)</h2>
__PAR__
<h2>8. Батарея исправлений релиза 1.7.4 (§8.3 ТЗ)</h2>
__REL__
<h2>9. Тёплый KV v2 на 512K (холод / повтор / продолжение / повторный документ)</h2>
__WARM2__
<h2>10. Манифест: запланировано vs выполнено</h2>
__MANIFEST__
<script>
const D = __DATA__;
const fmt = (v) => (v===null||v===undefined)?"—":(Math.abs(v)>=100?Math.round(v):Math.round(v*10)/10);
function ladderRuns(){return D.runs.filter(r=>r.kind==="ladder");}
function Ks(runs){return [...new Set(runs.map(r=>parseInt(r.window_k)))].sort((a,b)=>a-b);}
function lineChart(ks, series, ylab){
  const W=430,H=200,L=48,B=24, iw=W-L-10, ih=H-B-14;
  let all=[]; series.forEach(s=>s.pts.forEach(p=>{if(p[1]!=null)all.push(p[1]);}));
  if(!all.length) return '<div class="card"><h3>'+ylab+'</h3><p class="meta">нет данных</p></div>';
  let ymin=Math.min(...all), ymax=Math.max(...all);
  if(ymin===ymax){ymin-=1;ymax+=1;}
  const x=(i)=> L + (ks.length===1?iw/2:i*iw/(ks.length-1));
  const y=(v)=> 14 + ih - (v-ymin)*ih/(ymax-ymin);
  let g='<svg width="'+W+'" height="'+H+'">';
  g+='<line x1="'+L+'" y1="'+(H-B)+'" x2="'+(W-10)+'" y2="'+(H-B)+'" stroke="#999"/>';
  g+='<line x1="'+L+'" y1="14" x2="'+L+'" y2="'+(H-B)+'" stroke="#999"/>';
  g+='<text x="'+L+'" y="12" font-size="10" fill="#333">'+fmt(ymax)+'</text>';
  g+='<text x="'+L+'" y="'+(H-B+10)+'" font-size="10" fill="#333">'+fmt(ymin)+'</text>';
  ks.forEach((k,i)=>{g+='<text x="'+x(i)+'" y="'+(H-8)+'" font-size="10" text-anchor="middle" fill="#555">'+k+'K</text>';});
  const cols=["#0969da","#cf222e","#1a7f37","#9a6700"];
  series.forEach((s,si)=>{
    let pts=s.pts.filter(p=>p[1]!=null).map(p=>x(p[0])+","+y(p[1])).join(" ");
    g+='<polyline fill="none" stroke="'+cols[si%4]+'" stroke-width="2" points="'+pts+'"/>';
    s.pts.forEach(p=>{if(p[1]!=null)g+='<circle cx="'+x(p[0])+'" cy="'+y(p[1])+'" r="2.6" fill="'+cols[si%4]+'"><title>'+s.name+' '+ks[p[0]]+'K: '+fmt(p[1])+'</title></circle>';});
  });
  g+='</svg>';
  let leg=series.map((s,si)=>'<span style="color:'+cols[si%4]+'">■</span> '+s.name).join("  ");
  return '<div class="card"><h3>'+ylab+'</h3>'+g+'<div style="font-size:11px">'+leg+'</div></div>';
}
function renderMetric(mk){
  const runs=ladderRuns(), ks=Ks(runs);
  const tasks=[...new Set(runs.flatMap(r=>Object.keys(r.per_task)))];
  let html="";
  tasks.forEach(t=>{});
  // один график на задачу? нет: линии=задачи на одном графике
  const series=tasks.map(t=>({name:t, pts:ks.map((k,i)=>[i, (runs.find(r=>parseInt(r.window_k)===k)||{per_task:{}}).per_task[t]?.[mk] ?? null])}));
  const lab=(METRICS_LABEL[mk]||mk);
  document.getElementById("charts").innerHTML = lineChart(ks, series, lab);
}
const METRICS_LABEL = __METRICS_LABEL__;
const mSel=document.getElementById("mSel");
METRICS_KEYS.forEach(k=>{const o=document.createElement("option");o.value=k;o.textContent=METRICS_LABEL[k];mSel.appendChild(o);});
mSel.onchange=()=>renderMetric(mSel.value);
mSel.value="ttft_s"; renderMetric("ttft_s");

// verify
(function(){
 const v=D.files["verify.json"];
 let el=document.getElementById("verify");
 if(!v){el.textContent="verify.json отсутствует";return;}
 const ab=v.ab||{};
 el.innerHTML="<b>Паспорт конфигурации.</b> reasoning A/B на 32K: high → reasoning≈"+
  (ab.high?ab.high.reasoning_tokens_est:"—")+" ток., xhigh → "+(ab.xhigh?ab.xhigh.reasoning_tokens_est:"—")+
  " ток. <b>xhigh применён: "+(v.xhigh_applied?"ДА":"НЕТ")+"</b>. "+
  "Доказательства запуска: "+(v.startup_evidence||[]).filter(s=>/context:|KV|vision/i.test(s)).slice(0,3).map(s=>"«"+s.slice(0,110)+"»").join(" ");
})();

// quality
(function(){
 const runs=ladderRuns(), ks=Ks(runs);
 const tasks=[...new Set(runs.flatMap(r=>Object.keys(r.per_task)))];
 let h='<table><tr><th>Окно</th>'+tasks.map(t=>"<th>"+t+"</th>").join("")+"<th>max temp °C</th><th>energy, Дж (lc06)</th></tr>";
 ks.forEach(k=>{
  const r=runs.find(x=>parseInt(x.window_k)===k)||{per_task:{}};
  h+="<tr><td>"+k+"K</td>";
  tasks.forEach(t=>{const p=r.per_task[t];
    h+=p?('<td class="'+(p.pass_n===p.n?"ok":"bad")+'">'+p.pass_n+"/"+p.n+"</td>"):"<td>—</td>";});
  const rep=r.per_task["lc06-engineering-report"]||{};
  h+="<td>"+(rep.max_temp_c!=null?rep.max_temp_c:"—")+"</td><td>"+fmt(rep.energy_j)+"</td></tr>";
 });
 document.getElementById("quality").innerHTML=h+"</table>";
})();

// opt matrix
(function(){
 const runs=D.runs.filter(r=>r.kind==="opt");
 const bases=D.runs.filter(r=>r.kind==="ladder");
 const el=document.getElementById("opt");
 if(!runs.length){el.innerHTML='<p class="meta">оптимизационная матрица ещё не выполнена</p>';return;}
 let h='<table><tr><th>Конфигурация</th><th>Окно</th><th>Задача</th><th>Decode t/s</th><th>Total, c</th><th>TTFT, c</th><th>Энергия, Дж</th><th>Качество</th></tr>';
 runs.concat(bases.filter(b=>[32,128].includes(parseInt(b.window_k))||b.window_k===window.__WMAX__)).forEach(r=>{});
 runs.forEach(r=>Object.entries(r.per_task).forEach(([t,p])=>{
   h+="<tr><td>"+r.engine+"</td><td>"+r.window_k+"K</td><td>"+t+"</td><td>"+fmt(p.decode_tps)+"</td><td>"+fmt(p.total_s)+"</td><td>"+fmt(p.ttft_s)+"</td><td>"+fmt(p.energy_j)+"</td><td class='"+(p.pass_n===p.n?"ok":"bad")+"'>"+p.pass_n+"/"+p.n+"</td></tr>";
 }));
 bases.filter(b=>["32K","128K"].includes(b.window_k)).forEach(r=>Object.entries(r.per_task).forEach(([t,p])=>{
   h+="<tr style='background:#eef6ff'><td>qf-final (ladder)</td><td>"+r.window_k+"K</td><td>"+t+"</td><td>"+fmt(p.decode_tps)+"</td><td>"+fmt(p.total_s)+"</td><td>"+fmt(p.ttft_s)+"</td><td>"+fmt(p.energy_j)+"</td><td class='"+(p.pass_n===p.n?"ok":"bad")+"'>"+p.pass_n+"/"+p.n+"</td></tr>";
 }));
 el.innerHTML=h+"</table>";
})();

// warm
(function(){
 const w=D.files["probe-warm.json"]; const el=document.getElementById("warm");
 if(!w){el.innerHTML='<p class="meta">тёплый пробник ещё не выполнен</p>';return;}
 let h="<p>Диалог 4 реплики: "+(w.wall_s?w.wall_s+" c wall,":"")+" KV-reuse зафиксирован: <b>"+(w.kv_reuse_seen?"да":"нет")+"</b></p>";
 h+='<table><tr><th>Реплика</th><th>TTFT, c</th><th>Total, c</th><th>prompt tok</th><th>cached tok</th><th>finish</th><th>ответ (начало)</th></tr>';
 (w.turns||[]).forEach(t=>{h+="<tr><td>T"+t.turn+"</td><td>"+fmt(t.ttft_s)+"</td><td>"+fmt(t.total_s)+"</td><td>"+(t.pt||"—")+"</td><td>"+(t.cached||0)+"</td><td>"+(t.finish||"—")+"</td><td style='text-align:left'>"+(t.content_head||"").replace(/</g,"&lt;")+"</td></tr>";});
 el.innerHTML=h+"</table>";
})();

// excluded
(function(){
 let rows=[];
 D.runs.forEach(r=>(r.excl||[]).forEach(e=>rows.push("<tr><td>"+r.kind+" "+r.window_k+"K "+r.engine+"</td><td>"+e.key+"</td><td>"+e.reason+"</td></tr>")));
 document.getElementById("excl").innerHTML = rows.length? "<table><tr><th>Прогон</th><th>Задание</th><th>Причина</th></tr>"+rows.join("")+"</table>" : "<p class='meta'>нет</p>";
})();
</script></body></html>
"""


def _pct(a, b):
    if not isinstance(a, (int, float)) or not isinstance(b, (int, float)) or not a:
        return "—"
    d = 100.0 * (b - a) / a
    cls = "bad" if abs(d) > 5 else "ok"
    return "<span class='%s'>%+.1f%%</span>" % (cls, d)


def extra_sections(S):
    """Статические секции A/B 1.7.4, параллелизма, батареи, warm-v2, манифеста."""
    runs, files = S.get("runs", []), S.get("files", {})

    def blk(kind, ctx, eng=None):
        for r in runs:
            if (r.get("kind") == kind and r.get("window_k") == ctx
                    and (eng is None or r.get("engine") == eng)):
                return r.get("per_task") or {}
        return {}

    # 6. A/B 1.7.3 vs 1.7.4
    h = ('<table><tr><th>Окно/задача</th><th>Δ TTFT</th><th>Δ prefill</th>'
         '<th>Δ decode</th><th>Δ total</th><th>Δ энергия</th>'
         '<th>Δ visible tok</th><th>Δ reasoning tok</th>'
         '<th>качество 173→174</th></tr>')
    for w, b173e in (("32K", "qf-final"), ("128K", "qf-final"),
                     ("512K", "qf-final"), ("conf32K", "qf-final")):
        b73 = (blk("ladder", w) if w != "conf32K"
               else blk("ab174", "conf32K", "qf-final"))
        b74 = blk("ab174", w, "qf174")
        for t in sorted(set(b73) & set(b74)):
            p, q = b73[t], b74[t]
            h += ("<tr><td>%s %s</td>%s<td>%s→%s</td></tr>" % (
                ("повтор " if w == "conf32K" else "") + w, t,
                "".join("<td>%s</td>" % _pct(p.get(f), q.get(f)) for f in
                        ("ttft_s", "prefill_tps", "decode_tps", "total_s",
                         "energy_j", "visible_tokens", "reasoning_tokens_est")),
                "%s/%s" % (p.get("pass_n"), p.get("n")),
                "%s/%s" % (q.get("pass_n"), q.get("n"))))
    ab_html = h + "</table>" if h.count("<tr><td>") else \
        '<p class="meta">данные A/B ещё не собраны</p>'

    # 7. Параллелизм
    pars = sorted(((f, files[f]) for f in files if f.startswith("par-")),
                  key=lambda kv: (kv[1].get("engine", ""),
                                  kv[1].get("conc", 0)))
    h = ('<table><tr><th>Движок</th><th>seq</th><th>суммарный decode t/s</th>'
         '<th>медиана на запрос</th><th>мин на запрос</th><th>TTFT медиана, c</th>'
         '<th>все завершены</th></tr>')
    for _, d in pars:
        tms = sorted(r["ttft_s"] for r in d.get("requests", [])
                     if r.get("ttft_s"))
        h += ("<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td>"
              "<td>%s</td><td class='%s'>%s</td></tr>" % (
                  d.get("engine"), d.get("conc"),
                  round(d.get("agg_decode_tps") or 0),
                  round(d.get("median_req_decode_tps") or 0),
                  round(d.get("min_req_decode_tps") or 0),
                  round(tms[len(tms) // 2], 2) if tms else "—",
                  "ok" if d.get("all_finished") else "bad",
                  d.get("all_finished")))
    par_html = h + "</table>" if pars else '<p class="meta">нет данных</p>'

    # 8. Батарея исправлений
    r73, r74 = files.get("release-173.json"), files.get("release-174.json")
    if r73 and r74:
        t73 = {t["name"]: t for t in r73.get("tests", [])}
        t74 = {t["name"]: t for t in r74.get("tests", [])}
        h = ('<table><tr><th>Проверка (§8.3)</th><th>1.7.3</th><th>1.7.4</th>'
             '<th>комментарий</th></tr>')
        for name in sorted(set(t73) | set(t74)):
            a, b = t73.get(name, {}), t74.get(name, {})

            def mark(t):
                if t.get("pass") is True:
                    return "<span class='ok'>PASS</span>"
                if t.get("pass") is False:
                    return "<span class='bad'>FAIL</span>"
                return "—"
            note = (b.get("note") or a.get("note") or "")[:110]
            h += "<tr><td>%s</td><td>%s</td><td>%s</td><td style='text-align:left'>%s</td></tr>" % (
                name, mark(a), mark(b), str(note).replace("<", "&lt;"))
        rel_html = h + "</table><p class='meta'>итоги: 1.7.3 — passed=%s, 1.7.4 — passed=%s</p>" % (
            r73.get("passed"), r74.get("passed"))
    else:
        rel_html = '<p class="meta">батарея ещё не выполнена</p>'

    # 9. Тёплый KV v2
    h = ""
    for f, tag in (("probe-warm512-v2.json", "1.7.3"),
                   ("probe-warm512-v2-174.json", "1.7.4")):
        w = files.get(f)
        if not w:
            continue
        h += "<p><b>%s</b> — KV-reuse: %s</p><table><tr><th>шаг</th>" \
             "<th>TTFT, c</th><th>total, c</th><th>cached tok</th></tr>" % (
                 tag, "да" if w.get("kv_reuse_seen") else "нет")
        for t in w.get("turns", []):
            h += "<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
                t.get("kind") or ("T%s" % t.get("turn")), t.get("ttft_s"),
                t.get("total_s"), t.get("cached"))
        h += "</table>"
    warm2_html = h or '<p class="meta">warm v2 ещё не выполнен</p>'

    # 10. Манифест
    mc = S.get("manifest_check") or {}
    h = "<p>planned_total=<b>%s</b>, completed_total=<b>%s</b>%s</p>" % (
        mc.get("planned_total"), mc.get("completed_total"),
        (" · " + str(mc.get("error"))) if mc.get("error") else "")
    wins = mc.get("windows") or []
    if wins and isinstance(wins[0], dict):
        keys = [k for k in wins[0]
                if not isinstance(wins[0][k], (dict, list))]
        h += "<table><tr>" + "".join("<th>%s</th>" % k for k in keys) + "</tr>"
        for w in wins:
            h += "<tr>" + "".join("<td>%s</td>" % w.get(k) for k in keys) + "</tr>"
        h += "</table>"
    return {"__AB74__": ab_html, "__PAR__": par_html, "__REL__": rel_html,
            "__WARM2__": warm2_html, "__MANIFEST__": h}


def main():
    summary = json.load(open(sys.argv[1], encoding="utf-8"))
    out_html = sys.argv[2] if len(sys.argv) > 2 else "REPORT.html"
    labels = {k: v for k, v in METRICS}
    data = json.dumps(summary, ensure_ascii=False)
    html = (HTML_TMPL
            .replace("__DATA__", data)
            .replace("__METRICS_LABEL__", json.dumps(labels, ensure_ascii=False))
            .replace("METRICS_KEYS", "Object.keys(METRICS_LABEL)"))
    for k, v in extra_sections(summary).items():
        html = html.replace(k, v)
    with open(out_html, "w", encoding="utf-8") as f:
        f.write(html)
    # markdown ladder-таблица в stdout
    ladder = [r for r in summary["runs"] if r["kind"] == "ladder"]
    print("| Окно | lc01 TTFT/prefill/decode/total/Э | lc02 | lc06 | code | Качество |")
    print("|---|---|---|---|---|---|")
    for r in sorted(ladder, key=lambda x: int(str(x["window_k"]).rstrip("K"))):
        def cell(t):
            p = r["per_task"].get(t)
            if not p:
                return "—"
            return "%.1fс/%s/%s/%.0fс/%sДж" % (
                p["ttft_s"] or 0, "{:,}".format(int(p["prefill_tps"] or 0)),
                "{:,}".format(int(p["decode_tps"] or 0)), p["total_s"] or 0,
                "{:,}".format(int(p["energy_j"] or 0)))
        q = " ".join("%s:%s/%s" % (t.split("-")[0], r["per_task"][t]["pass_n"],
                                   r["per_task"][t]["n"])
                     for t in sorted(r["per_task"]))
        print("| %s | %s | %s | %s | %s | %s |" % (
            r["window_k"], cell("lc01-multi-needle"),
            cell("lc02-fault-search"), cell("lc06-engineering-report"),
            cell("code-small"), q))


if __name__ == "__main__":
    main()
