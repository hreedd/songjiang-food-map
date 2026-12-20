/* AI 选店顾问（兼容版）
 * 定位：只出建议、只读数据，不写入任何库/labels —— AI 是顾问，不是数据源。
 * 内容构成：千舆生成的建议语料（CORPUS）+ 高德 MCP 构建期预取的附近店名（ai_poi.js，
 *   由 mcp_prefresh.py 生成，key 只在本机 config.py，永不进前端）。
 *   注意：浏览器直连 mcp.amap.com 被 CORS 拦截，运行时实时检索不可用，预取是正解。
 * 降级：ai_poi.js 缺失或加载失败时只显示建议话术，页面其余功能不受影响（等于无 AI 版）。
 * 设计契约（详见 申报材料/AI顾问提示词模板.md）：只给建议不下事实结论；不编造店内信息；
 * 缺失即未知（外卖三态：可外卖/不可外卖/未知）；不做排名裁决；每条回答带免责声明。
 */
(function () {
  "use strict";
  var CFG = window.AI_CONFIG || {};
  if (!CFG.enabled) return;

  var DISCLAIMER = "AI 建议仅供参考，不代表店内事实；能不能外卖等以平台/店内信息为准。";
  // 预置语料：高德千舆生成（2026-12-19），对话记录见申报材料
  var CORPUS = {
    晚饭: { source: "高德千舆生成 · 2026-12-19", text: "晚饭别纠结，拉上室友去正餐店拼几个菜，人多好点单，吃完还能溜达回宿舍。" },
    辣: { source: "高德千舆生成 · 2026-12-19", text: "想吃辣就挑川湘口味的馆子，点单时直接说要什么辣度，别硬撑，微辣也很香。" },
    便宜: { source: "高德千舆生成 · 2026-12-19", text: "想省钱吃饱，优先小吃快餐和盖饭面馆，主食管够，人均不高，月底也不慌。" },
    外卖: { source: "高德千舆生成 · 2026-12-19", text: "懒得出门就点外卖，看下配送时间和起送价，避开饭点高峰，宿舍拼单更划算。" },
    甜品: { source: "高德千舆生成 · 2026-12-19", text: "下午茶约甜品店坐坐，点份小蛋糕配饮品，避开刚下课的人流，聊天自习都合适。" },
    默认: { source: "默认引导语", text: "说说你想吃什么、大概几个人、人均多少，我帮你从榜里挑几家看看。" }
  };

  function pickIntent(q) {
    if (/辣|川|湘|重口/.test(q)) return "辣";
    if (/便宜|省钱|人均\s*\d+|预算|以内/.test(q)) return "便宜";
    if (/外卖|打包|送/.test(q)) return "外卖";
    if (/甜|奶茶|咖啡|下午茶|饮/.test(q)) return "甜品";
    if (/晚|吃啥|吃什么|吃饭|正餐|午/.test(q)) return "晚饭";
    return "默认";
  }

  function adviceFromCorpus(q) {
    var it = pickIntent(q);
    var c = CORPUS[it] || CORPUS.默认;
    var a = { text: c.text, source: c.source, via: "precomputed" };
    var pois = (window.AI_POI && window.AI_POI.intents && window.AI_POI.intents[it]) || [];
    if (pois.length) {
      a.text += " 顺带你看看这几家（高德 MCP 检索 " + ((window.AI_POI && window.AI_POI.generated) || "") + "）：" + pois.join("、") + "。";
    }
    return a;
  }

  /* 实时问答上下文：把当前榜单前 15 家的真实字段交给后端（AI 只能引用这批）
   * 注意：data.js 用 const 声明 RESTAURANTS，不挂 window，必须用裸标识符读 */
  function storeContext() {
    try {
      var list = (typeof RESTAURANTS !== "undefined" && RESTAURANTS) || window.RESTAURANTS || [];
      return list.slice(0, 15).map(function (s) {
        return {
          name: s.name,
          taste_score: s.rating,
          avg_price: s.cost,
          satiety: null,
          delivery_flag: s.delivery === 1 ? "支持" : (s.delivery === 0 ? "不支持" : "未知")
        };
      });
    } catch (e) { return []; }
  }

  /* ---- UI ---- */
  function boot() {
    var st = document.createElement("style");
    st.textContent = [
      ".ai-fab{display:inline-flex;align-items:center;gap:4px;border:0;border-radius:999px;padding:9px 15px;background:#dbeafe;color:#2563eb;font-size:13px;font-weight:600;cursor:pointer;white-space:nowrap}",
      ".ai-panel{position:fixed;right:16px;top:62px;z-index:100;width:min(360px,calc(100vw - 32px));background:#fff;border:1px solid #e5e7eb;border-radius:12px;box-shadow:0 12px 32px rgba(0,0,0,.18);display:none;flex-direction:column;overflow:hidden}",
      ".ai-panel.open{display:flex}",
      ".ai-head{padding:10px 14px;border-bottom:1px solid #eee;font-weight:600;display:flex;justify-content:space-between;align-items:center}",
      ".ai-body{padding:12px 14px;max-height:50vh;overflow:auto;font-size:13px;line-height:1.7}",
      ".ai-chips{display:flex;flex-wrap:wrap;gap:8px;margin:8px 0}",
      ".ai-chip{border:1px solid #dbeafe;background:#eff6ff;color:#1d4ed8;border-radius:14px;padding:4px 10px;font-size:12px;cursor:pointer}",
      ".ai-ans{background:#f8fafc;border-left:3px solid #2563eb;padding:8px 10px;margin-top:8px;border-radius:6px}",
      ".ai-src{color:#6b7280;font-size:11px;margin-top:6px}",
      ".ai-warn{background:#fffbeb;border-left:3px solid #d97706;padding:8px 10px;margin-top:8px;border-radius:6px;font-size:12px}",
      ".ai-inputrow{display:flex;gap:8px;padding:10px 14px;border-top:1px solid #eee}",
      ".ai-inputrow input{flex:1;border:1px solid #e5e7eb;border-radius:8px;padding:7px 10px;font-size:13px}",
      ".ai-inputrow button{border:0;background:#2563eb;color:#fff;border-radius:8px;padding:7px 12px;font-size:13px;cursor:pointer}"
    ].join("");
    document.head.appendChild(st);

    var fab = document.createElement("button");
    fab.className = "ai-fab";
    fab.textContent = "✦ AI 选店";
    var panel = document.createElement("div");
    panel.className = "ai-panel";
    panel.innerHTML =
      '<div class="ai-head"><span>AI 选店顾问</span><span id="ai-close" style="cursor:pointer;color:#6b7280">✕</span></div>' +
      '<div class="ai-body" id="ai-body">' +
      "<div>" + DISCLAIMER + "</div>" +
      '<div class="ai-chips">' +
      '<span class="ai-chip" data-q="晚饭吃什么好">晚饭吃啥</span>' +
      '<span class="ai-chip" data-q="想吃辣的">想吃辣的</span>' +
      '<span class="ai-chip" data-q="人均25以内便宜的">便宜能吃饱</span>' +
      '<span class="ai-chip" data-q="哪家可以外卖">能外卖的</span>' +
      '<span class="ai-chip" data-q="甜品奶茶下午茶">甜品饮料</span>' +
      "</div>" +
      '<div id="ai-ans"></div>' +
      "</div>" +
      '<div class="ai-inputrow"><input id="ai-q" placeholder="想吃什么？随便问"><button id="ai-go">问问</button></div>';
    (document.getElementById("headerActions") || document.body).appendChild(fab);
    document.body.appendChild(panel);

    var ans = panel.querySelector("#ai-ans");
    function render(a) {
      ans.innerHTML =
        '<div class="ai-ans">' + a.text + "</div>" +
        '<div class="ai-src">来源：' + a.source + "　" + DISCLAIMER + "</div>";
    }
    function ask(q) {
      ans.innerHTML = '<div class="ai-src">思考中…</div>';
      var worker = (CFG.workerUrl || "").trim();
      if (!worker && (location.hostname === "127.0.0.1" || location.hostname === "localhost")) {
        worker = "/advise"; // 本地演示（ai-worker/dev_server.py）：同源即自动接管
      }
      if (worker) {
        fetch(worker, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ question: q, stores: storeContext() })
        }).then(function (r) {
          if (!r.ok) throw new Error("http " + r.status);
          return r.json();
        }).then(function (d) {
          render({ text: d.text, source: d.source || "AI 实时问答", via: "live" });
        }).catch(function () {
          render(adviceFromCorpus(q)); // 后端不可用 → 千舆语料兜底
        });
      } else {
        render(adviceFromCorpus(q));
      }
    }
    fab.addEventListener("click", function () { panel.classList.toggle("open"); });
    panel.querySelector("#ai-close").addEventListener("click", function () { panel.classList.remove("open"); });
    panel.querySelector("#ai-go").addEventListener("click", function () {
      var q = panel.querySelector("#ai-q").value.trim();
      if (q) ask(q);
    });
    Array.prototype.forEach.call(panel.querySelectorAll(".ai-chip"), function (c) {
      c.addEventListener("click", function () { ask(c.getAttribute("data-q")); });
    });
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();
