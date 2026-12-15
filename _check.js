const fs = require("fs");
const code = fs.readFileSync("data.js", "utf8");
const DORMS = JSON.parse(code.match(/const DORMS = ([\s\S]*?);\s*\n/)[1]);
const RESTAURANTS = JSON.parse(code.match(/const RESTAURANTS = ([\s\S]*?);\s*$/)[1]);

const COST_MIN = 15, COST_MAX = 80, DIST_MAX = 2000;
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));

function haversine(lng1, lat1, lng2, lat2) {
  const R = 6371000, p1 = (lat1 * Math.PI) / 180, p2 = (lat2 * Math.PI) / 180;
  const dp = ((lat2 - lat1) * Math.PI) / 180, dl = ((lng2 - lng1) * Math.PI) / 180;
  const a = Math.sin(dp / 2) ** 2 + Math.cos(p1) * Math.cos(p2) * Math.sin(dl / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(a));
}

function finalScore(r, origin, useDelivery = true) {
  const parts = [];
  if (r.rating > 0) parts.push(r.rating / 5);
  if (r.crowd > 0) parts.push(r.crowd / 5);
  const rating = parts.length ? parts.reduce((a, b) => a + b, 0) / parts.length : 0.4;
  const cost = r.cost <= 0 ? 0.5 : clamp((COST_MAX - r.cost) / (COST_MAX - COST_MIN), 0, 1);
  const dist = Math.max(0, 1 - haversine(origin.lng, origin.lat, r.lng, r.lat) / DIST_MAX);
  const wE = useDelivery ? 1 : 0;
  return (4 * rating + 2 * cost + 3 * dist + wE * r.delivery) / (4 + 2 + 3 + wE);
}

const o = DORMS["工技大东门(默认)"].split(",").map(Number);
const origin = { lng: o[0], lat: o[1] };
console.log("DORMS:", Object.keys(DORMS).join(" / "));
console.log("rows:", RESTAURANTS.length);
const tao = RESTAURANTS.find((x) => x.name.includes("涛哥"));
if (tao) {
  console.log(tao.name, "crowd=", tao.crowd, finalScore(tao, origin).toFixed(3), "(Python 同口径见 food_rank.md)");
  const o1 = DORMS["一期宿舍"].split(",").map(Number);
  console.log("从一期宿舍出发:", finalScore(tao, { lng: o1[0], lat: o1[1] }).toFixed(3), "(距离不同, 分数应不同)");
}
