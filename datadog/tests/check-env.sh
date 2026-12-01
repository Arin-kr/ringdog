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
console.log(fail ? `FAILED (${fail})` : 'PASS');
process.exit(fail ? 1 : 0);
JS
