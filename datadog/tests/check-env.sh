#!/usr/bin/env bash
# datadog/*.json 이 env 템플릿 변수·env별 multi-alert 구성인지 검사한다. (Windows node로 JSON 파싱)
cd "$(dirname "$0")/../.." || exit 1
exec node - <<'JS'
const fs = require('fs'), path = require('path');
let fail = 0;
const bad = (m) => { console.log('FAIL: ' + m); fail++; };
const list = (d) => fs.readdirSync(d).filter(f => f.endsWith('.json')).map(f => path.join(d, f));
const dashboards = list('datadog/dashboards'), monitors = list('datadog/monitors');
const parsed = {};
for (const f of [...dashboards, ...monitors]) {
  const raw = fs.readFileSync(f, 'utf8');
  try { parsed[f] = JSON.parse(raw); } catch (e) { bad(`${f} JSON 파싱 실패: ${e.message}`); continue; }
  if (/env:demo[,})" ]/.test(raw)) bad(`${f} 에 env:demo (고정 env) 남음`);
  if (raw.includes('ringdog-demo')) bad(`${f} 에 ringdog-demo 남음`);
}
for (const f of dashboards) {
  const tv = (parsed[f] && parsed[f].template_variables) || [];
  if (!tv.some(v => v.name === 'env' && v.prefix === 'env' && v.default === 'demo-*')) bad(`${f} template_variables 에 env(prefix env, default demo-*) 없음`);
}
for (const f of monitors) {
  const m = parsed[f]; if (!m) continue;
  const text = (m.name || '') + (m.message || '');
  if (!text.includes('{{env.name}}')) bad(`${f} name/message 에 {{env.name}} 없음`);
  if (m.type === 'composite') continue;
  if (!m.query.includes('env:demo-*')) bad(`${f} query 에 env:demo-* 없음`);
  if (!(m.type === "rum alert" ? m.query.includes(".by(\"env\")") : m.query.includes("by {env}"))) bad(`${f} query 에 env group-by 없음`);
}

// (a)(b) 대시보드: 모든 metrics 쿼리가 템플릿 변수를 쓰고, 선언한 변수는 모두 어떤 쿼리에서 쓰인다
const VARS = ["$env", "$dbinstanceidentifier", "$kube_cluster_name"];
const walk = (o, cb) => { if (Array.isArray(o)) o.forEach(x => walk(x, cb)); else if (o && typeof o === "object") { cb(o); Object.values(o).forEach(x => walk(x, cb)); } };
for (const f of dashboards) {
  const d = parsed[f]; if (!d) continue;
  const used = new Set();
  walk(d, (o) => {
    if (o.data_source === "metrics" && typeof o.query === "string") {
      const hit = VARS.filter(v => o.query.includes(v));
      hit.forEach(v => used.add(v));
      if (!hit.length) bad(`${f} metrics 쿼리에 템플릿 변수 없음: ${o.query}`);
    }
    if (typeof o.query === "string" || typeof o.q === "string") VARS.forEach(v => { if ((o.query || o.q || "").includes(v)) used.add(v); });
  });
  for (const v of d.template_variables || []) if (!used.has("$" + v.name)) bad(`${f} 선언한 템플릿 변수 ${v.name} 를 쓰는 쿼리 없음`);
}
// (c) composite 의 자식 모니터 둘 다 env 로 그룹핑
const comp = parsed["datadog\monitors\composite-checkout.json"] || parsed["datadog/monitors/composite-checkout.json"];
if (comp) {
  const kids = { "<RUM_CHECKOUT_SLOW_ID>": "rum-checkout-slow.json", "<APM_CHECKOUT_P95_ID>": "apm-checkout-p95.json" };
  for (const [id, file] of Object.entries(kids)) {
    if (!comp.query.includes(id)) bad(`composite query 에 ${id} 없음`);
    const k = JSON.parse(fs.readFileSync("datadog/monitors/" + file, "utf8"));
    if (!(k.query.includes("by {env}") || k.query.includes(".by(\"env\")"))) bad(`composite 자식 ${file} 이 env 로 그룹핑되지 않음`);
  }
}
console.log(fail ? `FAILED (${fail})` : 'PASS');
process.exit(fail ? 1 : 0);
JS
