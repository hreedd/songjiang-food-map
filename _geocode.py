"""临时脚本：用 POI 搜索定位三期宿舍等模糊地名"""
import json
import urllib.parse
import urllib.request

from config import AMAP_KEY

QUERIES = ["大学城三期", "松江大学城三期公寓", "工程技术大学 松江 宿舍"]
for q in QUERIES:
    url = "https://restapi.amap.com/v3/place/text?" + urllib.parse.urlencode(
        {"key": AMAP_KEY, "keywords": q, "city": "上海", "citylimit": "true", "offset": 5}
    )
    with urllib.request.urlopen(url, timeout=15) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    print(f"== {q}")
    for poi in (data.get("pois") or [])[:5]:
        print(f"   {poi.get('name')} | {poi.get('location')} | {poi.get('address')}")
