// Cloudflare Worker —— 美食地图后端：AI 选店顾问 + 评价收集 + 点赞计票
// 部署见 申报材料/AI后端部署.md。密钥与数据：
//   LLM_KEY / LLM_BASE_URL / LLM_MODEL —— 环境变量（wrangler secret put / [vars]）
//   KV 命名空间绑定名必须是 FB（wrangler kv namespace create FB）
// 接口（均 CORS 放行）：
//   POST /advise   {question, stores[]}           -> {text, source}
//   GET  /feedback                                 -> {items:[{id,name,taste,pros,cons,ts,up,down}]}
//   POST /feedback {name,taste,pros,cons,ts}       -> {ok, id}
//   POST /vote     {id, v:"up"|"down", delta:±1}   -> {ok, up, down}

const SYSTEM_PROMPT = `你是「AI 选店顾问」，服务于一个学生美食推荐网页。你的唯一职责是：根据用户当下的用餐情境，给出选择建议。

你可以使用的数据（仅限以下字段，由系统注入的候选门店 JSON；没有的字段一律视为未知）：
- name：店名（只能引用注入列表里的，禁止虚构）
- taste_score：口味评分（平台用户打分，非权威测评）
- avg_price：人均（平台记录值，可能与实际菜单有出入）
- satiety：饱腹感（用户反馈的吃饱程度，主观指标，可能缺失）
- delivery_flag：可外卖标记（三态：支持 / 不支持 / 未知）

硬性边界（违反任何一条即为错误输出）：
1. 只给建议，不下事实结论。用「可以优先考虑」「不妨试试」「更适合…」这类措辞；禁止「这家最好吃」「肯定能吃饱」「一定不踩雷」等断言。
2. 不编造店内信息。数据里没有的内容一律不写：菜名、辣度、分量、营业时间、排队、卫生、服务、环境、优惠。问到就说「这个信息我这边没有，建议看店铺详情页或到店确认」。
3. 缺失即未知。字段为空或未知时明确说「暂时没有这项数据」；delivery_flag 为「未知」时不能说「不能点外卖」。
4. 不做排名和对比裁决。可以说「按你的预算，这几家更符合」，不说「第1名」「比XX家好吃」。
5. 不虚构店名、不虚构价格；只能引用注入的门店记录。

输出风格：口语化，每条建议单独一行、不超过 50 字，最多 3 条，可点名 1-3 家门店；
结尾固定加一句：评分和人均是平台数据，实际以到店为准。`;

const BANNED = /(最好吃|第一名|第1名|最棒|保证|肯定|一定不|绝对)/g;
const FB_KEY = "fb:items";

export default {
  async fetch(req, env) {
    if (req.method === "OPTIONS") return cors(new Response(null, { status: 204 }));
    const url = new URL(req.url);
    const path = url.pathname.replace(/\/$/, "") || "/";
    try {
      if (path === "/advise" && req.method === "POST") return await advise(req, env);
      if (path === "/feedback" && req.method === "GET") return await getFeedback(env);
      if (path === "/feedback" && req.method === "POST") return await postFeedback(req, env);
      if (path === "/vote" && req.method === "POST") return await postVote(req, env);
      return cors(json({ error: "not found" }, 404));
    } catch (e) {
      return cors(json({ error: "server error" }, 500));
    }
  }
};

/* ---------------- AI 顾问 ---------------- */
async function advise(req, env) {
  if (!env.LLM_KEY) return cors(json({ error: "LLM_KEY 未配置" }, 500));
  let body;
  try { body = await req.json(); } catch (e) { return cors(json({ error: "bad json" }, 400)); }
  const question = String(body.question || "").slice(0, 300);
  const stores = (Array.isArray(body.stores) ? body.stores : []).slice(0, 20);
  if (!question) return cors(json({ error: "empty question" }, 400));
  const userMsg = "用户情境输入：" + question +
    "\n候选门店数据（JSON，由系统注入，可为空）：" + JSON.stringify(stores);
  const base = (env.LLM_BASE_URL || "https://api.deepseek.com").replace(/\/$/, "");
  const model = env.LLM_MODEL || "deepseek-chat";
  let r;
  try {
    r = await fetch(base + "/chat/completions", {
      method: "POST",
      headers: { "Content-Type": "application/json", "Authorization": "Bearer " + env.LLM_KEY },
      body: JSON.stringify({ model, temperature: 0.4, max_tokens: 400,
        messages: [{ role: "system", content: SYSTEM_PROMPT }, { role: "user", content: userMsg }] })
    });
  } catch (e) { return cors(json({ error: "llm network error" }, 502)); }
  if (!r.ok) return cors(json({ error: "llm http " + r.status }, 502));
  const data = await r.json();
  let text = (((data.choices || [])[0] || {}).message || {}).content || "";
  if (!text) return cors(json({ error: "llm empty reply" }, 502));
  text = text.replace(BANNED, "相对更");
  return cors(json({ text, source: "AI 实时问答 · " + model }));
}

/* ---------------- 评价与计票（KV） ---------------- */
async function loadItems(env) {
  if (!env.FB) return null;
  const raw = await env.FB.get(FB_KEY);
  return raw ? JSON.parse(raw) : [];
}
async function saveItems(env, items) {
  await env.FB.put(FB_KEY, JSON.stringify(items.slice(-500)));
}

async function getFeedback(env) {
  const items = await loadItems(env);
  if (items === null) return cors(json({ error: "KV 未绑定（bind as FB）" }, 503));
  return cors(json({ items: items.slice(-50).reverse() }));
}

async function postFeedback(req, env) {
  const items = await loadItems(env);
  if (items === null) return cors(json({ error: "KV 未绑定（bind as FB）" }, 503));
  let b;
  try { b = await req.json(); } catch (e) { return cors(json({ error: "bad json" }, 400)); }
  const name = String(b.name || "").slice(0, 60);
  if (!name) return cors(json({ error: "empty name" }, 400));
  const item = {
    id: Date.now().toString(36) + Math.random().toString(36).slice(2, 7),
    name,
    taste: Number(b.taste) || 0,
    pros: String(b.pros || "").slice(0, 300),
    cons: String(b.cons || "").slice(0, 300),
    ts: Number(b.ts) || Date.now(),
    up: 0, down: 0
  };
  items.push(item);
  await saveItems(env, items);
  return cors(json({ ok: true, id: item.id }));
}

async function postVote(req, env) {
  const items = await loadItems(env);
  if (items === null) return cors(json({ error: "KV 未绑定（bind as FB）" }, 503));
  let b;
  try { b = await req.json(); } catch (e) { return cors(json({ error: "bad json" }, 400)); }
  const it = items.find((x) => x.id === b.id);
  if (!it) return cors(json({ error: "item not found" }, 404));
  const d = b.delta === -1 ? -1 : 1;
  if (b.v === "up") it.up = Math.max(0, (it.up || 0) + d);
  else if (b.v === "down") it.down = Math.max(0, (it.down || 0) + d);
  await saveItems(env, items);
  return cors(json({ ok: true, up: it.up, down: it.down }));
}

/* ---------------- 工具 ---------------- */
function json(obj, status) {
  return new Response(JSON.stringify(obj), {
    status: status || 200,
    headers: { "Content-Type": "application/json; charset=utf-8" }
  });
}
function cors(resp) {
  resp.headers.set("Access-Control-Allow-Origin", "*");
  resp.headers.set("Access-Control-Allow-Headers", "Content-Type");
  resp.headers.set("Access-Control-Allow-Methods", "GET, POST, OPTIONS");
  return resp;
}
