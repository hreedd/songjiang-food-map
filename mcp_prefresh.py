# -*- coding: utf-8 -*-
"""mcp_prefresh.py —— 用高德 MCP 预取各场景附近店名，生成 ai_poi.js
key 只读本机 config.py，产物是纯文本店名，可直接提交进仓库。
"""
import json, re, sys, time, urllib.request

ROOT = r"C:\Users\86133\Projects\songjiang-food-map"
cfg = open(ROOT + r"\config.py", encoding="utf-8").read()
m = re.search(r"""["']([0-9a-f]{32})["']""", cfg)
if not m:
    sys.exit("config.py 里没找到 32 位 key")
key = m.group(1)
BASE = "https://mcp.amap.com/mcp?key=" + key

def rpc(body):
    req = urllib.request.Request(BASE, data=json.dumps(body).encode(), headers={
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream"})
    r = urllib.request.urlopen(req, timeout=25)
    raw = r.read().decode("utf-8", "replace")
    if "event-stream" in (r.headers.get("content-type") or ""):
        for line in raw.splitlines():
            if line.startswith("data:"):
                return json.loads(line[5:].strip())
    return json.loads(raw)

rpc({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
    "protocolVersion": "2025-03-26", "capabilities": {},
    "clientInfo": {"name": "food-map-prefresh", "version": "1"}}})

LOC = "121.209079,31.057213"  # 工技大东门(默认出发点)
PLAN = [
    ("晚饭", "美食"), ("辣", "川菜"), ("便宜", "小吃"),
    ("外卖", "快餐"), ("甜品", "甜品"),
]
old = {}
try:
    old = json.loads(re.search(r"window\.AI_POI = (\{.*?\});", open(ROOT + r"\ai_poi.js", encoding="utf-8").read(), re.S).group(1)).get("intents", {})
except Exception:
    pass

out = {"generated": "2026-12-19", "location": LOC, "via": "高德 MCP maps_around_search", "intents": {}}
for intent, kw in PLAN:
    time.sleep(2)
    res = rpc({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {
        "name": "maps_around_search",
        "arguments": {"keywords": kw, "location": LOC}}})
    txt = (res.get("result") or {}).get("content", [{}])[0].get("text", "")
    names = []
    try:
        pois = json.loads(txt).get("pois", [])
        for p in pois:
            if p.get("name"):
                names.append(p["name"])
            if len(names) >= 3:
                break
    except Exception as e:
        print(intent, "parse-fail", e)
    if not names and old.get(intent):
        names = old[intent]
        print(intent, "kept-old")
    out["intents"][intent] = names
    print(intent, "<-", kw, "->", names)

js = "window.AI_POI = " + json.dumps(out, ensure_ascii=False) + ";\n"
open(ROOT + r"\ai_poi.js", "w", encoding="utf-8").write(js)
print("saved ai_poi.js")
