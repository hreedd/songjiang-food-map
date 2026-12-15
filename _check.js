const fs = require("fs");
const code = fs.readFileSync("data.js", "utf8");
const DORMS = JSON.parse(code.match(/const DORMS = ([\s\S]*?);\s*\n/)[1]);
const R = JSON.parse(code.match(/const RESTAURANTS = ([\s\S]*?);\s*$/)[1]);
const COST_MIN = 15, COST_MAX = 80, DIST_MAX = 2000;
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
function haversine(lng1, lat1, lng2, lat2) {
  const R = 6371000, p1 = (lat1 * Math.PI) / 180, p2 = (lat2 * Math.PI) / 180;
  const dp = ((lat2 - lat1) * Math.PI) / 180, dl = ((lng2 - lng1) * Math.PI) / 180;
  const a = Math.sin(dp / 2) ** 2 + Math.cos(p1) * Math.cos(p2) * Math.sin(dl / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(a));
}
const o = DORMS["工技大东门(默认)"].split(",").map(Number);
const origin = { lng: o[0], lat: o[1] };
const scores = R.map((r) => {
  const parts = [];
  if (r.rating > 0) parts.push(r.rating / 5);
  if (r.crowd > 0) parts.push(r.crowd / 5);
  const rating = parts.length ? parts.reduce((a, b) => a + b, 0) / parts.length : 0.4;
  const cost = r.cost <= 0 ? 0.5 : clamp((COST_MAX - r.cost) / (COST_MAX - COST_MIN), 0, 1);
  const dist = Math.max(0, 1 - haversine(origin.lng, origin.lat, r.lng, r.lat) / DIST_MAX);
  return (4 * rating + 2 * cost + 3 * dist + 1 * r.delivery) / 10;
}).sort((a, b) => b - a);
const pct = (p) => scores[Math.floor((scores.length - 1) * p)];
console.log("n=", scores.length, "min=", scores[0].toFixed(3), "max=", scores[scores.length - 1].toFixed(3));
console.log("P90=", pct(0.1).toFixed(3), "P75=", pct(0.25).toFixed(3), "P50=", pct(0.5).toFixed(3), "P25=", pct(0.75).toFixed(3), "P10=", pct(0.9).toFixed(3));
// 按候选分档线看分布
for (const line of [0.80, 0.775, 0.75, 0.725, 0.70, 0.675, 0.65, 0.60]) {
  console.log(">= " + line + ": " + scores.filter((s) => s >= line).length + " 家");
}
