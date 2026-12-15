"""一键更新数据入口：
  python update_data.py            交互式（可输入新地址换中心）
  python update_data.py --refresh  按当前配置直接刷新
换中心时自动地理编码并写回 config.py，然后拉数据、重建榜单。"""
import json
import re
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

from config import AMAP_KEY, SCHOOL_LOCATION, SEARCH_RADIUS

ROOT = Path(__file__).resolve().parent
CONFIG = ROOT / "config.py"
PY = sys.executable


def geocode(addr: str):
    url = "https://restapi.amap.com/v3/geocode/geo?" + urllib.parse.urlencode(
        {"key": AMAP_KEY, "address": addr, "city": "上海"}
    )
    with urllib.request.urlopen(url, timeout=15) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    geo = (data.get("geocodes") or [{}])[0]
    return geo.get("location"), geo.get("formatted_address", addr)


def set_center(loc: str) -> None:
    text = CONFIG.read_text(encoding="utf-8")
    text = re.sub(r'SCHOOL_LOCATION = "[^"]*"', f'SCHOOL_LOCATION = "{loc}"', text)
    CONFIG.write_text(text, encoding="utf-8")


def run(script: str) -> None:
    print(f"\n>>> {script}")
    subprocess.run([PY, str(ROOT / script)], cwd=ROOT, check=False)


def main() -> None:
    print(f"当前搜索中心: {SCHOOL_LOCATION}（半径 {SEARCH_RADIUS} 米）")
    if "--refresh" in sys.argv:
        addr = ""
    else:
        addr = input("输入新地址可换中心（直接回车 = 保持不变并刷新）: ").strip()
    if addr:
        loc, pretty = geocode(addr)
        if not loc:
            print(f"地理编码失败: {addr}")
            sys.exit(1)
        print(f"定位到: {pretty}  →  {loc}")
        set_center(loc)

    run("fetch_poi.py")
    run("clean.py")
    print("\n完成。打开/刷新 index.html 即可看到新数据。")


if __name__ == "__main__":
    main()
