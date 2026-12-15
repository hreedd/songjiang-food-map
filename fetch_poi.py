"""拉取高德地图 POI 数据（默认松江大学城餐饮），存原始 JSON 到 data/raw/
每跑一次生成一个带时间戳的批次，多批数据自动累积，不会互相覆盖"""
import json
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

from config import AMAP_KEY, MAX_PAGES, PAGE_SIZE, POI_TYPES, SCHOOL_LOCATION, SEARCH_RADIUS

API_URL = "https://restapi.amap.com/v3/place/around"


def fetch_page(page: int) -> dict:
    params = {
        "key": AMAP_KEY,
        "location": SCHOOL_LOCATION,
        "radius": SEARCH_RADIUS,
        "types": POI_TYPES,
        "offset": PAGE_SIZE,
        "page": page,
        "extensions": "all",
    }
    url = API_URL + "?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> None:
    if not AMAP_KEY:
        print("请先在 config.py 填入 AMAP_KEY（申请方法见 README）")
        return

    out_dir = Path("data/raw")
    out_dir.mkdir(parents=True, exist_ok=True)
    batch = datetime.now().strftime("%Y%m%d_%H%M%S")

    total = 0
    for page in range(1, MAX_PAGES + 1):
        data = fetch_page(page)
        if data.get("status") != "1":
            print(f"第 {page} 页请求失败：{data.get('info')}")
            break

        (out_dir / f"poi_{batch}_page{page}.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        pois = data.get("pois") or []
        total += len(pois)
        print(f"第 {page} 页：{len(pois)} 条")

        if len(pois) < PAGE_SIZE:
            break
        time.sleep(0.5)  # 频率控制，别给高德添堵

    print(f"完成，共 {total} 条，原始数据在 data/raw/")


if __name__ == "__main__":
    main()
