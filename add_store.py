"""手工加店：把高德没收录的店（如美食城档口）写入数据
交互：python add_store.py            （一问一答）
命令：python add_store.py --name 店名 --address 地址 [--cost 人均] [--rating 评分]
坐标用高德地理编码自动查（地址填到"XX美食城"一级即可，档口都在楼里）。
写入 data/manual.csv，同名同坐标自动覆盖；加完跑 更新数据.bat 生效"""
import argparse
import json
import urllib.parse
import urllib.request
from pathlib import Path

import pandas as pd

from config import AMAP_KEY

ROOT = Path(__file__).resolve().parent
MANUAL_FILE = ROOT / "data" / "manual.csv"
COLUMNS = ["name", "address", "category", "lng", "lat", "rating", "cost"]


def geocode(addr: str):
    url = "https://restapi.amap.com/v3/geocode/geo?" + urllib.parse.urlencode(
        {"key": AMAP_KEY, "address": addr, "city": "上海"}
    )
    with urllib.request.urlopen(url, timeout=15) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    geo = (data.get("geocodes") or [{}])[0]
    return geo.get("location"), geo.get("formatted_address", addr)


def add(name: str, address: str, cost: float, rating: float, category: str) -> bool:
    loc, pretty = geocode(address)
    if not loc:
        print(f"地址无法定位：{address}")
        print("试试填附近地标，比如：松江大学城寻味美食城 / 文汇路樱花广场")
        return False
    lng, lat = (float(x) for x in loc.split(","))

    if MANUAL_FILE.exists():
        df = pd.read_csv(MANUAL_FILE)
    else:
        df = pd.DataFrame(columns=COLUMNS)
    dup = (df["name"] == name) & (abs(df["lng"] - lng) < 1e-4) & (abs(df["lat"] - lat) < 1e-4)
    if dup.any():
        df = df[~dup]
        print(f"（同名同坐标已存在，更新为新记录）")
    row = {"name": name, "address": pretty, "category": category or "餐饮服务",
           "lng": lng, "lat": lat, "rating": rating, "cost": cost}
    df = pd.concat([df, pd.DataFrame([row])], ignore_index=True)
    MANUAL_FILE.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(MANUAL_FILE, index=False, encoding="utf-8-sig")
    print(f"已加入：{name}  @ {pretty}（{lng:.6f},{lat:.6f}）")
    return True


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--name")
    p.add_argument("--address")
    p.add_argument("--cost", type=float, default=0)
    p.add_argument("--rating", type=float, default=0)
    p.add_argument("--category", default="")
    a = p.parse_args()

    name = a.name or input("店名（必填）：").strip()
    if not name:
        print("店名不能为空")
        return
    address = a.address or input("地址（填到美食城/广场一级即可）：").strip()
    if not address:
        print("地址不能为空")
        return
    if a.name and a.address:
        cost, rating, category = a.cost, a.rating, a.category
    else:
        def ask_num(s):
            v = input(s).strip()
            try:
                return float(v) or 0
            except ValueError:
                return 0
        cost = a.cost or ask_num("人均（元，不知道回车跳过）：")
        rating = a.rating or ask_num("评分（0-5，不知道回车跳过）：")
        category = a.category or input("品类（可跳过）：").strip()

    if add(name, address, cost, rating, category):
        print("\n下一步：双击「更新数据.bat」重建榜单，网页里就能看到这家店并给它打分。")


if __name__ == "__main__":
    main()
