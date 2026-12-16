"""美团/点评数据入库（只取事实：店名、地址、是否外卖、人均；不搬评价内容）：
    第一步  python import_meituan.py 数据文件.csv/.xlsx
            → 生成 data/meituan_review.csv 对账单（不动数据库）
    第二步  核对对账单（改 matched_name/address，留空拒收）
    第三步  python import_meituan.py --commit
            → 已匹配店的外卖标注 → data/labels.csv；新店 → data/manual.csv（自动地理编码）

安全边界：只处理 店名/地址/是否外卖/人均 这类事实字段。
评价内容、图片、用户信息等一律忽略——那是平台的内容，不进你的产品。
"""
import difflib
import json
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

import pandas as pd

from config import AMAP_KEY

ROOT = Path(__file__).resolve().parent
REVIEW_FILE = ROOT / "data" / "meituan_review.csv"
LABELS_FILE = ROOT / "data" / "labels.csv"
MANUAL_FILE = ROOT / "data" / "manual.csv"
KNOWN_FILE = ROOT / "data" / "clean" / "food_table.csv"


def norm(s: str) -> str:
    s = re.sub(r"[\s　]", "", str(s))
    s = re.sub(r"[（(][^（()）]*[）)]", "", s)
    return s.lower()


def load_known() -> list:
    if not KNOWN_FILE.exists():
        print(f"找不到 {KNOWN_FILE}，请先运行 更新数据.bat")
        sys.exit(1)
    return pd.read_csv(KNOWN_FILE, encoding="utf-8-sig")["name"].dropna().unique().tolist()


def match_name(raw: str, candidates: list):
    raw = str(raw).strip()
    exact = {c: c for c in candidates}
    if raw in exact:
        return exact[raw], "精确(原文)"
    n = norm(raw)
    if not n:
        return None, "空名"
    by_norm = {norm(c): c for c in candidates}
    if n in by_norm:
        return by_norm[n], "精确"
    subs = [c for c in candidates if len(n) >= 2 and (n in norm(c) or norm(c) in n)]
    if len(subs) == 1:
        return subs[0], "包含"
    if len(subs) > 1:
        best = max(subs, key=lambda c: difflib.SequenceMatcher(None, n, norm(c)).ratio())
        return best, "包含(多候选取最优)"
    scored = sorted(
        ((difflib.SequenceMatcher(None, n, norm(c)).ratio(), c) for c in candidates),
        reverse=True,
    )
    if scored and scored[0][0] >= 0.72:
        if len(scored) > 1 and scored[0][0] - scored[1][0] < 0.05 and scored[1][0] >= 0.6:
            return None, f"歧义({scored[0][1]} / {scored[1][1]})"
        return scored[0][1], f"相似({scored[0][0]:.2f})"
    return None, "未匹配"


def parse_delivery(v):
    s = str(v).strip().lower()
    if s in ("是", "能", "支持", "可以", "有", "true", "1", "y", "yes"):
        return 1
    if s in ("否", "不能", "不支持", "没有", "无", "false", "0", "n", "no"):
        return 0
    return None


def find_col(df, patterns, override=""):
    if override:
        return override
    for col in df.columns:
        if any(p in str(col) for p in patterns):
            return col
    return ""


def read_any(path: Path) -> pd.DataFrame:
    if path.suffix.lower() in (".xlsx", ".xls"):
        return pd.read_excel(path)
    for enc in ("utf-8-sig", "gbk", "utf-8"):
        try:
            return pd.read_csv(path, encoding=enc)
        except (UnicodeDecodeError, pd.errors.ParserError):
            continue
    raise SystemExit(f"无法读取 {path}")


def geocode(addr: str):
    url = "https://restapi.amap.com/v3/geocode/geo?" + urllib.parse.urlencode(
        {"key": AMAP_KEY, "address": addr, "city": "上海"}
    )
    with urllib.request.urlopen(url, timeout=15) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    geo = (data.get("geocodes") or [{}])[0]
    return geo.get("location"), geo.get("formatted_address", addr)


def cmd_preview(src: Path):
    df = read_any(src)
    name_col = find_col(df, ("店", "名", "name", "Name", "商户"))
    deli_col = find_col(df, ("外卖", "配送", "delivery"))
    addr_col = find_col(df, ("地址", "位置", "address"))
    cost_col = find_col(df, ("人均", "价格", "cost"))
    if not name_col:
        print(f"识别不到店名列（列：{list(df.columns)}）")
        sys.exit(1)
    print(f"识别到：店名='{name_col}'，外卖='{deli_col or '无'}'，地址='{addr_col or '无'}'，人均='{cost_col or '无'}'")

    known = load_known()
    rows = []
    for _, r in df.iterrows():
        raw = str(r[name_col]).strip()
        deli = parse_delivery(r[deli_col]) if deli_col else None
        addr = str(r[addr_col]).strip() if addr_col and pd.notna(r[addr_col]) else ""
        cost = r[cost_col] if cost_col and pd.notna(r[cost_col]) else ""
        matched, how = match_name(raw, known)
        rows.append({
            "raw_name": raw, "matched_name": matched or "", "way": how,
            "delivery": "" if deli is None else deli,
            "address": addr, "cost": cost,
        })
        tag = f"外卖={deli if deli is not None else '?'}"
        print(f"  {raw} → {matched or '[新店候选]'} [{how}] {tag}")

    out = pd.DataFrame(rows, columns=["raw_name", "matched_name", "way", "delivery", "address", "cost"])
    out.to_csv(REVIEW_FILE, index=False, encoding="utf-8-sig")
    n_known = int((out["matched_name"] != "").sum())
    print(f"\n对账单：{REVIEW_FILE}")
    print(f"  匹配已有店 {n_known} 条（→ 外卖标注），新店候选 {len(out) - n_known} 条（→ 手工加店）")
    print("核对后运行：  python import_meituan.py --commit")


def cmd_commit():
    if not REVIEW_FILE.exists():
        print(f"没有对账单 {REVIEW_FILE}，先运行第一步")
        sys.exit(1)
    known = load_known()
    by_norm = {norm(c): c for c in known}
    review = pd.read_csv(REVIEW_FILE)

    # 1) 已匹配店 → labels.csv 更新外卖标注（保留原有 delivery_only 等列）
    if LABELS_FILE.exists():
        labels = pd.read_csv(LABELS_FILE)
    else:
        labels = pd.DataFrame(columns=["name", "delivery", "delivery_only"])
    lab_rows = {str(r["name"]): {k: (None if pd.isna(v) else v) for k, v in dict(r).items()}
                for _, r in labels.iterrows()}

    n_lab, n_new, n_skip = 0, 0, 0
    for _, r in review.iterrows():
        matched = str(r.get("matched_name", "")).strip()
        if matched and matched != "nan":
            canon = by_norm.get(norm(matched), matched)
            if "delivery" in review.columns and str(r.get("delivery", "")).strip() not in ("", "nan"):
                row = lab_rows.get(canon) or {"name": canon, "delivery": "", "delivery_only": ""}
                row = dict(row)
                row["delivery"] = int(float(r["delivery"]))
                lab_rows[canon] = row
                n_lab += 1
                print(f"  标注：{canon} → 外卖{'可' if row['delivery'] == 1 else '不可'}")
            continue
        # 新店候选
        addr = str(r.get("address", "")).strip()
        name = str(r["raw_name"]).strip()
        if not name or not addr:
            print(f"  跳过（缺店名或地址）：{name}")
            n_skip += 1
            continue
        loc, pretty = geocode(addr)
        if not loc:
            print(f"  跳过（地址无法定位）：{name} @ {addr}")
            n_skip += 1
            continue
        lng, lat = (float(x) for x in loc.split(","))
        cost = r.get("cost", 0)
        try:
            cost = float(cost)
        except (TypeError, ValueError):
            cost = 0
        mrow = {"name": name, "address": pretty, "category": "餐饮服务",
                "lng": lng, "lat": lat, "rating": 0, "cost": cost}
        cols = ["name", "address", "category", "lng", "lat", "rating", "cost"]
        if MANUAL_FILE.exists():
            mdf = pd.read_csv(MANUAL_FILE)
        else:
            mdf = pd.DataFrame(columns=cols)
        dup = (mdf["name"] == name)
        mdf = mdf[~dup]
        mdf = pd.concat([mdf, pd.DataFrame([mrow])], ignore_index=True)
        MANUAL_FILE.parent.mkdir(parents=True, exist_ok=True)
        mdf.to_csv(MANUAL_FILE, index=False, encoding="utf-8-sig")
        n_new += 1
        print(f"  加店：{name} @ {pretty}")

    if n_lab:
        out = pd.DataFrame(list(lab_rows.values()), columns=["name", "delivery", "delivery_only"])
        LABELS_FILE.parent.mkdir(parents=True, exist_ok=True)
        out.to_csv(LABELS_FILE, index=False, encoding="utf-8-sig")
    print(f"\n完成：外卖标注 {n_lab} 条，新增店铺 {n_new} 家，跳过 {n_skip} 条")
    REVIEW_FILE.unlink()
    print("对账单已删除。最后：双击 更新数据.bat 重建榜单。")


def main():
    args = sys.argv[1:]
    if not args:
        print(__doc__)
        sys.exit(1)
    if args[0] == "--commit":
        cmd_commit()
    else:
        cmd_preview(Path(args[0]))


if __name__ == "__main__":
    main()
