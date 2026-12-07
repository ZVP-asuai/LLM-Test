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


def main():
    summary = json.load(open(sys.argv[1], encoding="utf-8"))
    out_html = sys.argv[2] if len(sys.argv) > 2 else "REPORT.html"
    labels = {k: v for k, v in METRICS}
    data = json.dumps(summary, ensure_ascii=False)
    html = (HTML_TMPL
            .replace("__DATA__", data)
            .replace("__METRICS_LABEL__", json.dumps(labels, ensure_ascii=False))
            .replace("METRICS_KEYS", "Object.keys(METRICS_LABEL)"))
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
