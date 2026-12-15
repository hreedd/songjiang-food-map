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
function score(r, origin) {
  const parts = [];
  if (r.rating > 0) parts.push(r.rating / 5);
  if (r.crowd > 0) parts.push(r.crowd / 5);
  const rating = parts.length ? parts.reduce((a, b) => a + b, 0) / parts.length : 0.4;
  const cost = r.cost <= 0 ? 0.5 : clamp((COST_MAX - r.cost) / (COST_MAX - COST_MIN), 0, 1);
  const dist = Math.max(0, 1 - haversine(origin.lng, origin.lat, r.lng, r.lat) / DIST_MAX);
  return (4 * rating + 2 * cost + 3 * dist + 1 * r.delivery) / 10;
}
function rankAll() {
  const o = DORMS["工技大东门(默认)"].split(",").map(Number);
  const origin = { lng: o[0], lat: o[1] };
  return R.map((r) => ({ name: r.name, s: score(r, origin) }))
    .sort((a, b) => b.s - a.s)
    .map((x) => x.name);
}
const a = rankAll(), b = rankAll();
const same = a.every((n, i) => n === b[i]);
console.log("两次独立计算排名完全一致:", same);
// 找分数并列（显示三位小数相同）的相邻对——视觉上"同分不同序"的源头
const o = DORMS["工技大东门(默认)"].split(",").map(Number);
const origin = { lng: o[0], lat: o[1] };
const scored = R.map((r) => ({ name: r.name, s: score(r, origin) })).sort((x, y) => y.s - x.s);
let ties = 0;
for (let i = 1; i < scored.length; i++) {
  if (scored[i - 1].s.toFixed(3) === scored[i].s.toFixed(3) && scored[i - 1].s !== scored[i].s) ties++;
}
console.log("显示同分(3位小数)但实际不同分的相邻对:", ties, "组 ← 排名先后由第4位小数决定");
