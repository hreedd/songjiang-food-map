/* AI 选店顾问（兼容版）
 * 定位：只出建议、只读数据，不写入任何库/labels —— AI 是顾问，不是数据源。
 * 两种提供方：
 *   precomputed —— 预置语料（已由高德千舆生成，见 申报材料/演示录屏分镜.md 提示词与对话记录）
 *   mcp-live    —— 浏览器直调 https://mcp.amap.com/mcp?key=... （Streamable HTTP，JSON-RPC）
 *                  key 不进仓库：面板里输入一次存 localStorage，建议在高德控制台给 key 限定域名。
 * 降级：任一环节失败即提示「AI 暂不可用」，页面其余功能不受影响（等于无 AI 版）。
 * 设计契约（详见 申报材料/AI顾问提示词模板.md）：只给建议不下事实结论；不编造店内信息；
 * 缺失即未知（外卖三态：可外卖/不可外卖/未知）；不做排名裁决；每条回答带免责声明。
 */
(function () {
  "use strict";
  var CFG = window.AI_CONFIG || {};
  if (!CFG.enabled) return;

  var LS_KEY = "amap_mcp_key";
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

  /* ---- mcp-live：最小 Streamable HTTP 客户端（JSON-RPC 2.0） ---- */
  var rpcId = 1;
  function rpc(body, key) {
    return fetch("https://mcp.amap.com/mcp?key=" + encodeURIComponent(key), {
      method: "POST",
      headers: { "Content-Type": "application/json", "Accept": "application/json, text/event-stream" },
      body: JSON.stringify(body)
    }).then(function (r) {
      if (!r.ok) throw new Error("mcp http " + r.status);
      var ct = r.headers.get("content-type") || "";
      if (ct.indexOf("text/event-stream") >= 0) {
        return r.text().then(function (t) {
          var lines = t.split("\n");
          for (var i = 0; i < lines.length; i++) {
            if (lines[i].indexOf("data:") === 0) {
              try { return JSON.parse(lines[i].slice(5).trim()); } catch (e) {}
            }
          }
          throw new Error("mcp sse no data");
        });
      }
      return r.json();
    });
  }

  function mcpAdvice(q, key) {
    var init = { jsonrpc: "2.0", id: rpcId++, method: "initialize", params: { protocolVersion: "2025-03-26", capabilities: {}, clientInfo: { name: "food-map", version: "1" } } };
    return rpc(init, key).then(function () {
      return rpc({ jsonrpc: "2.0", id: rpcId++, method: "tools/list", params: {} }, key);
    }).then(function (list) {
      var tools = (list && list.result && list.result.tools) || [];
      var t = null;
      for (var i = 0; i < tools.length; i++) {
        if (/search|around|poi/i.test(tools[i].name)) { t = tools[i]; break; }
      }
      if (!t) throw new Error("no search tool");
      var kw = q.replace(/[？?。]/g, "").slice(0, 20) || "美食";
      return rpc({ jsonrpc: "2.0", id: rpcId++, method: "tools/call", params: { name: t.name, arguments: { keywords: kw, location: "121.209079,31.057213" } } }, key);
    }).then(function (res) {
      var payload = res && res.result ? res.result : res;
      var txt = "";
      if (payload && payload.content && payload.content[0] && payload.content[0].text) {
        txt = payload.content[0].text;
      }
      var names = [];
      try {
        var data = JSON.parse(txt);
        var pois = (data && data.pois) || (data && data.result && data.result.pois) || [];
        for (var i = 0; i < pois.length && names.length < 3; i++) {
          if (pois[i] && pois[i].name) names.push(pois[i].name);
        }
      } catch (e) {
        var ms = txt.match(/"name"\s*:\s*"([^"]{2,20})"/g) || [];
        names = ms.slice(0, 3).map(function (s) { return s.split('"')[3]; });
      }
      if (!names.length) throw new Error("no poi");
      return {
        text: "按你的条件从高德能力里捞到几家：" + names.join("、") + "。建议点开榜单对照评分和人均再定，这只是检索结果不是评价。",
        source: "高德 MCP 实时检索",
        via: "mcp-live"
      };
    });
  }

  /* ---- UI ---- */
  function boot() {
    var st = document.createElement("style");
    st.textContent = [
      ".ai-fab{position:fixed;right:16px;bottom:16px;z-index:99;border:0;border-radius:22px;padding:10px 16px;background:#2563eb;color:#fff;font-size:14px;box-shadow:0 4px 14px rgba(37,99,235,.35);cursor:pointer}",
      ".ai-panel{position:fixed;right:16px;bottom:64px;z-index:100;width:min(360px,calc(100vw - 32px));background:#fff;border:1px solid #e5e7eb;border-radius:12px;box-shadow:0 12px 32px rgba(0,0,0,.18);display:none;flex-direction:column;overflow:hidden}",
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
    fab.textContent = "AI 选店顾问";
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
      '<div id="ai-keyrow" style="display:none;margin-top:8px"><input id="ai-key" placeholder="高德 Key（可选，用于实时检索）" style="width:100%;border:1px solid #e5e7eb;border-radius:8px;padding:6px 8px;font-size:12px"></div>' +
      '<div id="ai-ans"></div>' +
      "</div>" +
      '<div class="ai-inputrow"><input id="ai-q" placeholder="想吃什么？随便问"><button id="ai-go">问问</button></div>';
    document.body.appendChild(fab);
    document.body.appendChild(panel);

    var ans = panel.querySelector("#ai-ans");
    function render(a) {
      ans.innerHTML =
        '<div class="ai-ans">' + a.text + "</div>" +
        '<div class="ai-src">来源：' + a.source + "　" + DISCLAIMER + "</div>";
    }
    function fail() {
      ans.innerHTML = '<div class="ai-warn">AI 暂不可用（网络或授权原因）。不影响网站其他功能——下面按普通榜单逻辑给点建议：' + CORPUS.默认.text + "</div>";
    }
    function ask(q) {
      ans.innerHTML = '<div class="ai-src">思考中…</div>';
      var kiEl = panel.querySelector("#ai-key");
      var key = (kiEl && kiEl.value ? kiEl.value.trim() : "") || "";
      if (!key) { try { key = localStorage.getItem(LS_KEY) || ""; } catch (e) { key = ""; } }
      if (key) {
        mcpAdvice(q, key).then(render).catch(function (e) {
          var a = adviceFromCorpus(q);
          a.source = (a.source || "") + "（实时检索未成功：" + (e && e.message ? e.message : "未知原因") + "，已用兜底语料）";
          render(a);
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
    var kr = panel.querySelector("#ai-keyrow");
    kr.style.display = "block";
    var ki = panel.querySelector("#ai-key");
    ki.value = localStorage.getItem(LS_KEY) || "";
    ki.addEventListener("change", function () { localStorage.setItem(LS_KEY, ki.value.trim()); });
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();
