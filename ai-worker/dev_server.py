# -*- coding: utf-8 -*-
"""dev_server.py —— 现场演示用的本地大脑服务（与 Cloudflare worker.js 同契约）
用法：
  set LLM_BASE_URL=<OpenAI 兼容端点，如 https://api.deepseek.com 或 MiMo 平台端点>
  set LLM_KEY=<你的 key>
  set LLM_MODEL=<模型 id>
  python dev_server.py
然后浏览器开 http://127.0.0.1:8787 —— AI 面板自动走本机实时问答（页面同源 /advise）。
"""
import json
import os
import re
import urllib.request
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PORT = 8787
FB_FILE = Path(__file__).resolve().parent / "feedback_local.json"


def load_fb():
    try:
        return json.loads(FB_FILE.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return []


def save_fb(items):
    FB_FILE.write_text(json.dumps(items[-500:], ensure_ascii=False), encoding="utf-8")

# 与 worker.js 保持一致（设计契约：只给建议、不编造、缺失即未知）
SYSTEM_PROMPT = """你是「AI 选店顾问」，服务于一个学生美食推荐网页。你的唯一职责是：根据用户当下的用餐情境，给出选择建议。
你可以使用的数据仅限注入的门店 JSON 字段（name/taste_score/avg_price/satiety/delivery_flag），没有的一律视为未知。
硬性边界：1.只给建议不下事实结论（用「可以优先考虑」这类措辞，禁止断言语气）；2.不编造店内信息（菜名/营业时间/环境等一律不写）；
3.缺失即未知，delivery_flag 未知不能说不能点外卖；4.不做排名和对比裁决；5.不虚构店名和价格，只能引用注入列表。
输出风格：口语化，每条建议单独一行、不超过 50 字，最多 3 条，可点名 1-3 家门店；
结尾固定加一句：评分和人均是平台数据，实际以到店为准。"""
BANNED = re.compile(r"(最好吃|第一名|第1名|最棒|保证|肯定|一定不|绝对)")


def advise(body: dict) -> dict:
    question = str(body.get("question") or "")[:300]
    stores = (body.get("stores") or [])[:20]
    # 环境变量优先；没有则读项目 config.py（gitignore 域内，与高德 key 同待遇）
    base = (os.environ.get("LLM_BASE_URL") or "").rstrip("/")
    key = os.environ.get("LLM_KEY") or ""
    model = os.environ.get("LLM_MODEL") or ""
    if not (base and key):
        try:
            import sys
            sys.path.insert(0, str(ROOT))
            import config as _cfg  # noqa: WPS433
            base = base or getattr(_cfg, "DEEPSEEK_BASE", "").rstrip("/")
            key = key or getattr(_cfg, "DEEPSEEK_KEY", "")
            model = model or getattr(_cfg, "DEEPSEEK_MODEL", "")
        except Exception:  # noqa: BLE001
            pass
    model = model or "deepseek-chat"
    if not base or not key:
        return {"error": "LLM_BASE_URL/LLM_KEY 未配置"}
    payload = {
        "model": model,
        "temperature": 0.4,
        "max_tokens": 400,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": "用户情境输入：" + question +
             "\n候选门店数据（JSON）：" + json.dumps(stores, ensure_ascii=False)},
        ],
    }
    req = urllib.request.Request(
        base + "/chat/completions",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + key},
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        data = json.loads(r.read().decode())
    text = (((data.get("choices") or [{}])[0]).get("message") or {}).get("content") or ""
    if not text:
        return {"error": "llm empty reply"}
    text = BANNED.sub("相对更", text)
    return {"text": text, "source": "AI 实时问答 · " + model + " · 本地演示"}


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(ROOT), **kw)

    def _json(self, obj, status=200):
        raw = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_GET(self):
        if self.path.rstrip("/") == "/feedback":
            self._json({"items": load_fb()[-50:][::-1]})
            return
        super().do_GET()

    def do_POST(self):
        route = self.path.rstrip("/")
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
        except Exception:  # noqa: BLE001
            self._json({"error": "bad json"}, 400)
            return
        if route == "/advise":
            out = advise(body)
            self._json(out, 200 if "text" in out else 502)
        elif route == "/feedback":
            name = str(body.get("name") or "")[:60]
            if not name:
                self._json({"error": "empty name"}, 400)
                return
            items = load_fb()
            item = {
                "id": "local-" + str(len(items)) + "-" + str(int(body.get("ts") or 0)),
                "name": name,
                "taste": float(body.get("taste") or 0),
                "pros": str(body.get("pros") or "")[:300],
                "cons": str(body.get("cons") or "")[:300],
                "ts": int(body.get("ts") or 0),
                "up": 0, "down": 0,
            }
            items.append(item)
            save_fb(items)
            self._json({"ok": True, "id": item["id"]})
        elif route == "/vote":
            items = load_fb()
            it = next((x for x in items if x["id"] == body.get("id")), None)
            if not it:
                self._json({"error": "item not found"}, 404)
                return
            d = -1 if body.get("delta") == -1 else 1
            if body.get("v") == "up":
                it["up"] = max(0, it.get("up", 0) + d)
            elif body.get("v") == "down":
                it["down"] = max(0, it.get("down", 0) + d)
            save_fb(items)
            self._json({"ok": True, "up": it["up"], "down": it["down"]})
        else:
            self._json({"error": "not found"}, 404)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
        self.end_headers()


if __name__ == "__main__":
    print(f"演示服务：http://127.0.0.1:{PORT}  （/advise 走 {os.environ.get('LLM_BASE_URL', '?')}）")
    HTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
