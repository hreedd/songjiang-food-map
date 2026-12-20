# -*- coding: utf-8 -*-
"""腾讯云 SCF Web 函数版后端（Python 3）—— 与 worker.js / dev_server.py 同契约
路由：POST /advise（AI 问答）、GET/POST /feedback（评价）、POST /vote（计票）、GET /health
环境变量：
  LLM_KEY（必填）、LLM_BASE_URL、LLM_MODEL
  COS_REGION / COS_BUCKET / COS_SECRET_ID / COS_SECRET_KEY（评价持久化；缺省内存模式）
"""
import hashlib
import hmac
import json
import os
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

PORT = int(os.environ.get("PORT", "9000"))
SYSTEM_PROMPT = """你是「AI 选店顾问」，服务于一个学生美食推荐网页。你的唯一职责是：根据用户当下的用餐情境，给出选择建议。
你可以使用的数据仅限注入的门店 JSON 字段（name/taste_score/avg_price/satiety/delivery_flag），没有的一律视为未知。
硬性边界：1.只给建议不下事实结论（用「可以优先考虑」这类措辞，禁止断言语气）；2.不编造店内信息（菜名/营业时间/环境等一律不写）；
3.缺失即未知，delivery_flag 未知不能说不能点外卖；4.不做排名和对比裁决；5.不虚构店名和价格，只能引用注入列表。
输出风格：口语化，每条建议单独一行、不超过 50 字，最多 3 条，可点名 1-3 家门店；
结尾固定加一句：评分和人均是平台数据，实际以到店为准。"""
import re
BANNED = re.compile(r"(最好吃|第一名|第1名|最棒|保证|肯定|一定不|绝对)")

# ---------------- COS 简易客户端（纯标准库） ----------------
def cos_ready():
    return all(os.environ.get(k) for k in ("COS_REGION", "COS_BUCKET", "COS_SECRET_ID", "COS_SECRET_KEY"))


def cos_host():
    return "{}.cos.{}.myqcloud.com".format(os.environ.get("COS_BUCKET"), os.environ.get("COS_REGION"))


def cos_sign(method, key):
    ak = os.environ.get("COS_SECRET_ID", "")
    sk = os.environ.get("COS_SECRET_KEY", "")
    now = int(time.time())
    key_time = f"{now - 60};{now + 600}"
    sign_key = hmac.new(sk.encode(), key_time.encode(), hashlib.sha1).hexdigest()
    # FormatString: [method, "/"+key, "", "host=HOST", ""] —— header 用等号，不是冒号
    http_str = "\n".join([method.lower(), "/" + key, "", "host=" + cos_host(), ""])
    sha1 = hashlib.sha1(http_str.encode()).hexdigest()
    to_sign = "\n".join(["sha1", key_time, sha1, ""])
    sig = hmac.new(sign_key.encode(), to_sign.encode(), hashlib.sha1).hexdigest()
    return (
        f"q-sign-algorithm=sha1&q-ak={ak}&q-sign-time={key_time}&q-key-time={key_time}"
        f"&q-header-list=host&q-url-param-list=&q-signature={sig}"
    )


def cos_url(key):
    return "https://{}/{}".format(cos_host(), key)


def cos_get(key):
    req = urllib.request.Request(cos_url(key), headers={"Authorization": cos_sign("GET", key)})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return []
        raise


def cos_put(key, items):
    body = json.dumps(items, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(cos_url(key), data=body, method="PUT", headers={
        "Authorization": cos_sign("PUT", key),
        "Content-Type": "application/json",
    })
    with urllib.request.urlopen(req, timeout=15) as r:
        r.read()


MEM = []


def load_items():
    if not cos_ready():
        return list(MEM)
    return cos_get("feedback/items.json")


def save_items(items):
    global MEM
    if not cos_ready():
        MEM = items[-500:]
        return
    cos_put("feedback/items.json", items[-500:])


# ---------------- AI 顾问 ----------------
def advise(body):
    if not os.environ.get("LLM_KEY"):
        return 500, {"error": "LLM_KEY 未配置"}
    question = str(body.get("question") or "")[:300]
    stores = (body.get("stores") or [])[:20]
    base = (os.environ.get("LLM_BASE_URL") or "https://api.deepseek.com").rstrip("/")
    model = os.environ.get("LLM_MODEL") or "deepseek-chat"
    payload = {
        "model": model, "temperature": 0.4, "max_tokens": 400,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": "用户情境输入：" + question +
             "\n候选门店数据（JSON，由系统注入，可为空）：" + json.dumps(stores, ensure_ascii=False)},
        ],
    }
    req = urllib.request.Request(
        base + "/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + os.environ.get("LLM_KEY")},
    )
    try:
        with urllib.request.urlopen(req, timeout=55) as r:
            data = json.loads(r.read().decode("utf-8"))
    except Exception as e:  # noqa: BLE001
        return 502, {"error": "llm error " + str(e)[:60]}
    text = (((data.get("choices") or [{}])[0]).get("message") or {}).get("content") or ""
    if not text:
        return 502, {"error": "llm empty reply"}
    return 200, {"text": BANNED.sub("相对更", text), "source": "AI 实时问答 · " + model + " · 腾讯云"}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, status, obj):
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()

    def do_GET(self):
        path = self.path.split("?")[0].rstrip("/") or "/"
        if path == "/health":
            self._send(200, {"ok": True, "cos": cos_ready()})
        elif path == "/feedback":
            self._send(200, {"items": load_items()[-50:][::-1]})
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        path = self.path.split("?")[0].rstrip("/") or "/"
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
        except Exception:  # noqa: BLE001
            self._send(400, {"error": "bad json"})
            return
        try:
            if path == "/advise":
                status, obj = advise(body)
                self._send(status, obj)
            elif path == "/feedback":
                name = str(body.get("name") or "")[:60]
                if not name:
                    self._send(400, {"error": "empty name"})
                    return
                items = load_items()
                item = {
                    "id": str(int(time.time() * 1000)) + "-" + str(len(items)),
                    "name": name,
                    "taste": float(body.get("taste") or 0),
                    "pros": str(body.get("pros") or "")[:300],
                    "cons": str(body.get("cons") or "")[:300],
                    "ts": int(body.get("ts") or time.time() * 1000),
                    "up": 0, "down": 0,
                }
                items.append(item)
                save_items(items)
                self._send(200, {"ok": True, "id": item["id"]})
            elif path == "/vote":
                items = load_items()
                it = next((x for x in items if x.get("id") == body.get("id")), None)
                if not it:
                    self._send(404, {"error": "item not found"})
                    return
                d = -1 if body.get("delta") == -1 else 1
                if body.get("v") == "up":
                    it["up"] = max(0, it.get("up", 0) + d)
                elif body.get("v") == "down":
                    it["down"] = max(0, it.get("down", 0) + d)
                save_items(items)
                self._send(200, {"ok": True, "up": it["up"], "down": it["down"]})
            else:
                self._send(404, {"error": "not found"})
        except Exception:  # noqa: BLE001
            self._send(500, {"error": "server error"})


if __name__ == "__main__":
    print("food-map scf backend (python) on port", PORT)
    HTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
