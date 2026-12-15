"""拉取高德地图 POI 数据：围着 SWEEP_CENTERS 的每个锚点各捞一批餐饮店
每批带时间戳和锚点名，多批自动累积；同店重复由 clean.py 去重"""
import json
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

from config import AMAP_KEY, MAX_PAGES, PAGE_SIZE, POI_TYPES, SEARCH_RADIUS, SWEEP_CENTERS

API_URL = "https://restapi.amap.com/v3/place/around"


def fetch_page(location: str, page: int) -> dict:
    params = {
        "key": AMAP_KEY,
        "location": location,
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

    grand_total = 0
    for cname, cloc in SWEEP_CENTERS.items():
        total = 0
        for page in range(1, MAX_PAGES + 1):
            data = fetch_page(cloc, page)
            if data.get("status") != "1":
                print(f"  [{cname}] 第 {page} 页请求失败：{data.get('info')}")
                break
            (out_dir / f"poi_{batch}_{cname}_p{page}.json").write_text(
                json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            pois = data.get("pois") or []
            total += len(pois)
            if len(pois) < PAGE_SIZE:
                break
            time.sleep(0.4)  # 频率控制
        grand_total += total
        print(f"[{cname}] {total} 条")
        time.sleep(0.6)

    print(f"扫街完成，8 个锚点共 {grand_total} 条（含跨点重复，清洗时去重）")


if __name__ == "__main__":
    main()
