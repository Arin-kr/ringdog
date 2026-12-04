// 예비 롤백 Workflow의 Summarize_* 스크립트를 실제로 실행해 본다. 사용: node scripts/tests/rollback-summarize-test.js
const fs = require("fs");
const path = require("path");
const defn = JSON.parse(fs.readFileSync(path.join(__dirname, "..", "..", "datadog", "workflows", "rollback-backend-api.json"), "utf8"));
const step = (n) => defn.spec.steps.find((s) => s.name === n);
const run = (name, queryStep, res) => {
  const script = step(name).parameters.find((p) => p.name === "script").value;
  return new Function("$", script)({ Steps: { [queryStep]: res } });
};
// series: query_index 0=errors, 1=hits, 2=p95
const res = (errs, hits, p95) => {
  const series = [], values = [];
  [[0, errs], [1, hits], [2, p95]].forEach(([qi, v]) => { if (v) { series.push({ query_index: qi }); values.push(v); } });
  return { data: { attributes: { series, values } } };
};
let failed = 0;
const eq = (a, b, msg) => { if (a !== b) { failed++; console.log(`FAIL: ${msg}: ${JSON.stringify(a)} !== ${JSON.stringify(b)}`); } };
let out = run("Summarize_after_rollback", "Query_after_rollback", res([5, 5], [50, 50], [0.2]));
eq(out.error_rate, "10.0%", "rate = sum errs / sum hits");
out = run("Summarize_after_rollback", "Query_after_rollback", res(null, [50, 50], [0.2]));
eq(out.error_rate, "0.0%", "no error points with requests -> 0%");
eq(out.hint, "", "recovered when no error points");
out = run("Summarize_after_rollback", "Query_after_rollback", res(null, null, null));
eq(out.error_rate, "데이터 없음(요청 없음)", "no requests -> no data");
out = run("Summarize_before_rollback", "Query_before_rollback", res(null, [10], null));
eq(out.error_rate, "0.0%", "before: no error points -> 0%");
console.log(failed ? `실패 ${failed}` : "ALL PASS");
process.exit(failed ? 1 : 0);
