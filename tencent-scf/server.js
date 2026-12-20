// 腾讯云 SCF Web 函数版后端 —— 与 Cloudflare worker.js 同契约
// 一份代码干三件事：AI 选店顾问 / 他人评价收集 / 全站点赞计票
// 环境变量：
//   LLM_KEY（必填，DeepSeek key）、LLM_BASE_URL、LLM_MODEL
//   COS_REGION / COS_BUCKET / COS_AK / COS_SK（评价存储；缺省则退化为内存存储，冷启动丢数据）
// 端口：SCF Web 函数默认 9000，读 PORT 环境变量兼容本地测试
const http = require("http");
const crypto = require("crypto");

const PORT = parseInt(process.env.PORT || "9000", 10);
const SYSTEM_PROMPT = `你是「AI 选店顾问」，服务于一个学生美食推荐网页。你的唯一职责是：根据用户当下的用餐情境，给出选择建议。
你可以使用的数据仅限注入的门店 JSON 字段（name/taste_score/avg_price/satiety/delivery_flag），没有的一律视为未知。
硬性边界：1.只给建议不下事实结论（用「可以优先考虑」这类措辞，禁止断言语气）；2.不编造店内信息（菜名/营业时间/环境等一律不写）；
3.缺失即未知，delivery_flag 未知不能说不能点外卖；4.不做排名和对比裁决；5.不虚构店名和价格，只能引用注入列表。
输出风格：口语化，每条建议单独一行、不超过 50 字，最多 3 条，可点名 1-3 家门店；
结尾固定加一句：评分和人均是平台数据，实际以到店为准。`;
const BANNED = /(最好吃|第一名|第1名|最棒|保证|肯定|一定不|绝对)/g;

/* ---------------- COS 简易客户端（单文件，免 SDK） ---------------- */
function cosCfg() {
  return {
    region: process.env.COS_REGION || "",
    bucket: process.env.COS_BUCKET || "",
    ak: process.env.COS_AK || "",
    sk: process.env.COS_SK || "",
  };
}
function cosReady(c) {
  return !!(c.region && c.bucket && c.ak && c.sk);
}
function cosHost(c) { return c.bucket + ".cos." + c.region + ".myqcloud.com"; }
function cosSign(c, method, key) {
  const now = Math.floor(Date.now() / 1000);
  const keyTime = now - 60 + ";" + (now + 600);
  const signKey = crypto.createHmac("sha1", c.sk).update(keyTime).digest("hex");
  // FormatString: [method, "/"+key, "", "host=HOST", ""] —— header 用等号，不是冒号
  const httpStr = [method.toLowerCase(), "/" + key, "", "host=" + cosHost(c), ""].join("\n");
  const sha1 = crypto.createHash("sha1").update(httpStr).digest("hex");
  const toSign = ["sha1", keyTime, sha1, ""].join("\n");
  const sig = crypto.createHmac("sha1", signKey).update(toSign).digest("hex");
  return "q-sign-algorithm=sha1&q-ak=" + c.ak + "&q-sign-time=" + keyTime +
    "&q-key-time=" + keyTime + "&q-header-list=host&q-url-param-list=&q-signature=" + sig;
}
async function cosGet(key) {
  const c = cosCfg();
  const url = "https://" + c.bucket + ".cos." + c.region + ".myqcloud.com/" + key;
  const r = await fetch(url, { method: "GET", headers: { Authorization: cosSign(c, "GET", key, "") } });
  if (r.status === 404) return [];
  if (!r.ok) throw new Error("cos get " + r.status);
  return JSON.parse(await r.text());
}
async function cosPut(key, items) {
  const c = cosCfg();
  const url = "https://" + c.bucket + ".cos." + c.region + ".myqcloud.com/" + key;
  const body = JSON.stringify(items);
  const r = await fetch(url, {
    method: "PUT",
    headers: {
      Authorization: cosSign(c, "PUT", key, body),
      "Content-Type": "application/json",
    },
    body,
  });
  if (!r.ok) throw new Error("cos put " + r.status);
}
// 内存兜底（未配 COS 时）
let memItems = [];

/* ---------------- 评价与计票 ---------------- */
async function loadItems() {
  if (!cosReady(cosCfg())) return memItems;
  return await cosGet("feedback/items.json");
}
async function saveItems(items) {
  if (!cosReady(cosCfg())) { memItems = items.slice(-500); return; }
  await cosPut("feedback/items.json", items.slice(-500));
}

/* ---------------- AI 顾问 ---------------- */
async function advise(body) {
  if (!process.env.LLM_KEY) return { status: 500, obj: { error: "LLM_KEY 未配置" } };
  const question = String(body.question || "").slice(0, 300);
  const stores = (Array.isArray(body.stores) ? body.stores : []).slice(0, 20);
  const base = (process.env.LLM_BASE_URL || "https://api.deepseek.com").replace(/\/$/, "");
  const model = process.env.LLM_MODEL || "deepseek-chat";
  const payload = {
    model, temperature: 0.4, max_tokens: 400,
    messages: [
      { role: "system", content: SYSTEM_PROMPT },
      { role: "user", content: "用户情境输入：" + question +
        "\n候选门店数据（JSON，由系统注入，可为空）：" + JSON.stringify(stores) },
    ],
  };
  let r;
  try {
    r = await fetch(base + "/chat/completions", {
      method: "POST",
      headers: { "Content-Type": "application/json", "Authorization": "Bearer " + process.env.LLM_KEY },
      body: JSON.stringify(payload),
    });
  } catch (e) {
    return { status: 502, obj: { error: "llm network error" } };
  }
  if (!r.ok) return { status: 502, obj: { error: "llm http " + r.status } };
  const data = await r.json();
  let text = (((data.choices || [])[0] || {}).message || {}).content || "";
  if (!text) return { status: 502, obj: { error: "llm empty reply" } };
  return { status: 200, obj: { text: text.replace(BANNED, "相对更"), source: "AI 实时问答 · " + model + " · 腾讯云" } };
}

/* ---------------- HTTP 路由 ---------------- */
function send(res, status, obj) {
  const raw = JSON.stringify(obj);
  res.writeHead(status, {
    "Content-Type": "application/json; charset=utf-8",
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Headers": "Content-Type",
    "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
  });
  res.end(raw);
}

const server = http.createServer(async (req, res) => {
  const path = (req.url || "/").split("?")[0].replace(/\/$/, "") || "/";
  if (req.method === "OPTIONS") { res.writeHead(204, { "Access-Control-Allow-Origin": "*" }); res.end(); return; }
  try {
    if (path === "/health") { send(res, 200, { ok: true, cos: cosReady(cosCfg()) }); return; }
    if (path === "/advise" && req.method === "POST") {
      let body = "";
      req.on("data", (d) => { body += d; });
      req.on("end", async () => {
        const out = await advise(JSON.parse(body || "{}"));
        send(res, out.status, out.obj);
      });
      return;
    }
    if (path === "/feedback" && req.method === "GET") {
      send(res, 200, { items: (await loadItems()).slice(-50).reverse() });
      return;
    }
    if (path === "/feedback" && req.method === "POST") {
      let body = "";
      req.on("data", (d) => { body += d; });
      req.on("end", async () => {
        const b = JSON.parse(body || "{}");
        const name = String(b.name || "").slice(0, 60);
        if (!name) { send(res, 400, { error: "empty name" }); return; }
        const items = await loadItems();
        const item = {
          id: Date.now().toString(36) + Math.random().toString(36).slice(2, 7),
          name,
          taste: Number(b.taste) || 0,
          pros: String(b.pros || "").slice(0, 300),
          cons: String(b.cons || "").slice(0, 300),
          ts: Number(b.ts) || Date.now(),
          up: 0, down: 0,
        };
        items.push(item);
        await saveItems(items);
        send(res, 200, { ok: true, id: item.id });
      });
      return;
    }
    if (path === "/vote" && req.method === "POST") {
      let body = "";
      req.on("data", (d) => { body += d; });
      req.on("end", async () => {
        const b = JSON.parse(body || "{}");
        const items = await loadItems();
        const it = items.find((x) => x.id === b.id);
        if (!it) { send(res, 404, { error: "item not found" }); return; }
        const d = b.delta === -1 ? -1 : 1;
        if (b.v === "up") it.up = Math.max(0, (it.up || 0) + d);
        else if (b.v === "down") it.down = Math.max(0, (it.down || 0) + d);
        await saveItems(items);
        send(res, 200, { ok: true, up: it.up, down: it.down });
      });
      return;
    }
    send(res, 404, { error: "not found" });
  } catch (e) {
    send(res, 500, { error: "server error" });
  }
});

server.listen(PORT, "0.0.0.0", () => {
  console.log("food-map scf backend listening on " + PORT);
});
