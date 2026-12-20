"""清洗原始 POI 数据，计算距离与综合得分，输出美食榜单"""
import hashlib
import json
import math
import re
from pathlib import Path

import pandas as pd

from config import (
    CANTEEN_KEYWORDS,
    CHAIN_KEYWORDS,
    JUNK_KEYWORDS,
    COST_ANCHORS,
    COST_BEST,
    COST_WORST,
    DELIVERY_ONLY_KEYWORDS,
    DELIVERY_TYPE_NEGATIVE,
    DELIVERY_TYPE_POSITIVE,
    DELIVERY_UNKNOWN,
    DORMS,
    EXCLUDE_CANTEENS,
    EXCLUDE_CHAINS,
    SATIETY_BASE,
    SCHOOL_LOCATION,
    TYPE_BREAKFAST,
    TYPE_DESSERT,
    TYPE_DRINK,
    TYPE_SNACK,
    W_COST,
    W_DELIVERY,
    W_DISTANCE,
    W_RATING,
)

RAW_DIR = Path("data/raw")
CLEAN_DIR = Path("data/clean")
LABELS_FILE = Path("data/labels.csv")
SURVEY_FILE = Path("data/survey.csv")
MY_RATINGS_FILE = Path("data/my_ratings.csv")


def haversine(lng1: float, lat1: float, lng2: float, lat2: float) -> float:
    """两点距离（米）"""
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def load_raw() -> pd.DataFrame:
    rows = []
    for f in sorted(RAW_DIR.glob("*.json")):
        data = json.loads(f.read_text(encoding="utf-8"))
        for poi in data.get("pois") or []:
            loc = poi.get("location", "0,0").split(",")
            biz = poi.get("biz_ext") or {}
            try:
                rating = float(biz.get("rating") or 0)
            except ValueError:
                rating = 0.0
            try:
                cost = float((biz.get("cost") or "0").replace("元", ""))
            except ValueError:
                cost = 0.0
            photos = poi.get("photos") or []
            photo = photos[0].get("url", "") if photos else ""
            rows.append(
                {
                    "name": poi.get("name", ""),
                    "address": poi.get("address", ""),
                    "category": poi.get("type", ""),
                    "poi_id": poi.get("id", ""),
                    "lng": float(loc[0]),
                    "lat": float(loc[1]),
                    "rating": rating,
                    "cost": cost,
                    "photo": photo,
                }
            )
    # 手工补录的店（data/manual.csv，字段同 POI：name,address,category,lng,lat,rating,cost）
    manual = Path("data/manual.csv")
    if manual.exists():
        mdf = pd.read_csv(manual)
        for _, m in mdf.iterrows():
            if pd.isna(m.get("name")) or not str(m.get("name")).strip():
                continue
            rows.append(
                {
                    "name": str(m["name"]),
                    "address": str(m.get("address", "") or ""),
                    "category": str(m.get("category", "") or ""),
                    "poi_id": "",
                    "lng": float(m.get("lng", 0) or 0),
                    "lat": float(m.get("lat", 0) or 0),
                    "rating": float(m.get("rating", 0) or 0),
                    "cost": float(m.get("cost", 0) or 0),
                }
            )
    return pd.DataFrame(rows)


def load_labels() -> dict:
    """人肉标注 data/labels.csv，按列覆盖自动判断。支持列：
    delivery（1=能外卖 0=不能）、delivery_only（1=纯外卖 0=有堂食）"""
    if not LABELS_FILE.exists():
        return {}
    df = pd.read_csv(LABELS_FILE)
    out = {}
    for _, row in df.iterrows():
        entry = {}
        for col in ("delivery", "delivery_only"):
            if col in df.columns and pd.notna(row.get(col)):
                entry[col] = float(row[col])
        out[row["name"]] = entry
    return out


def load_survey() -> dict:
    """问卷数据 data/survey.csv（列：name,taste，taste 1-5 分，同店多行=多个受访者）
    聚合为 {店名: (平均分, 人数)}，在打分时与高德评分等权融合"""
    if not SURVEY_FILE.exists():
        return {}
    df = pd.read_csv(SURVEY_FILE)
    if "name" not in df.columns or "taste" not in df.columns:
        return {}
    df = df.dropna(subset=["name", "taste"])
    out = {}
    for name, grp in df.groupby("name"):
        out[name] = (float(grp["taste"].mean()), len(grp))
    return out


def load_my_ratings() -> dict:
    """个人评分+评价快照 data/my_ratings.csv（网页打分导入，一店一票，覆盖式更新）
    列：name,taste,env,service,value,text,ts —— taste 进口味分，其余随 my_review 展示"""
    if not MY_RATINGS_FILE.exists():
        return {}
    df = pd.read_csv(MY_RATINGS_FILE)
    if "name" not in df.columns or "taste" not in df.columns:
        return {}
    out = {}
    for _, r in df.iterrows():
        t = float(r["taste"]) if pd.notna(r.get("taste")) else 0.0
        if t <= 0:
            continue

        def sget(col: str) -> str:
            v = r.get(col)
            return str(v) if pd.notna(v) and str(v).strip() and str(v) != "nan" else ""

        pros = sget("pros") or sget("text")  # 旧版 text 列归入优点
        out[str(r["name"])] = {
            "taste": t,
            "env": float(r["env"]) if pd.notna(r.get("env")) else 0,
            "service": float(r["service"]) if pd.notna(r.get("service")) else 0,
            "value": float(r["value"]) if pd.notna(r.get("value")) else 0,
            "satiety": float(r["satiety"]) if pd.notna(r.get("satiety")) else 0,
            "pros": pros,
            "cons": sget("cons"),
        }
    return out


def taste_score(rating: float, crowd: float, mine: float = 0.0) -> float:
    """口味分：高德评分、同学问卷、个人评分三方等权融合，缺谁用谁"""
    parts = []
    if rating > 0:
        parts.append(rating / 5.0)
    if crowd > 0:
        parts.append(crowd / 5.0)
    if mine > 0:
        parts.append(mine / 5.0)
    return sum(parts) / len(parts) if parts else 0.4


def grade_of_pct(p: float) -> str:
    """等级按全榜比例划分（p = 名次/总数，与 index.html 的 gradeOfPct 一致）"""
    if p <= 0.03:
        return "S"
    if p <= 0.08:
        return "A+"
    if p <= 0.14:
        return "A"
    if p <= 0.22:
        return "A-"
    if p <= 0.32:
        return "B+"
    if p <= 0.44:
        return "B"
    if p <= 0.57:
        return "B-"
    if p <= 0.70:
        return "C+"
    if p <= 0.82:
        return "C"
    if p <= 0.92:
        return "C-"
    return "D"


def classify_delivery(name: str, category: str, labels: dict) -> float:
    lab = labels.get(name) or {}
    if "delivery" in lab:
        return lab["delivery"]
    cat = category or ""
    if any(k in cat for k in DELIVERY_TYPE_NEGATIVE):
        return 0.0
    if any(k in cat for k in DELIVERY_TYPE_POSITIVE):
        return 1.0
    return DELIVERY_UNKNOWN


def classify_delivery_only(name: str, address: str, labels: dict) -> bool:
    """无堂食判定。只认强信号（共享厨房/外卖工场等专为外卖而生的设施），
    或人工标注。"XX室"式小隔间曾作弱信号，但误伤太多（有堂食的馆子也写X室），
    按宁缺毋滥原则已撤——漏标顶多外卖显示未知，错标等于冤枉一家店"""
    lab = labels.get(name) or {}
    if "delivery_only" in lab:
        return lab["delivery_only"] >= 1
    text = (name or "") + " " + (address or "")
    return any(k in text for k in DELIVERY_ONLY_KEYWORDS)


def classify_type(name: str, category: str) -> str:
    """品类：早饭 / 甜品 / 饮料 / 小吃 / 饭。按招牌归类，命中不了归为饭"""
    text = (name or "") + " " + (category or "")
    if any(k in text for k in TYPE_BREAKFAST):
        return "早饭"
    if any(k in text for k in TYPE_DESSERT):
        return "甜品"
    if any(k in text for k in TYPE_DRINK):
        return "饮料"
    if any(k in text for k in TYPE_SNACK):
        return "小吃"
    return "饭"


def is_canteen(name: str, category: str) -> bool:
    """校内食堂判定。只看店名：品类字段里全是"××餐厅"，拿它匹配会误伤所有餐馆"""
    n = name or ""
    if any(k in n for k in CANTEEN_KEYWORDS):
        return True
    # "东华大学第二餐厅"这类：店名含"餐厅"且带学校上下文才算食堂
    if "餐厅" in n and any(k in n for k in ("大学", "学院", "校区", "学校")):
        return True
    return False


def score_row(row: pd.Series, school_lng: float, school_lat: float) -> pd.Series:
    dist = haversine(row["lng"], row["lat"], school_lng, school_lat)
    rating_score = taste_score(row["rating"], row.get("crowd", 0.0), row.get("mine", 0.0))
    cost = row["cost"]
    if cost <= 0:
        cost_score = 0.5
    else:
        # 价格分两步：按饱腹感折算成"等效价格"（吃不饱的便宜是假便宜），
        # 再按品类基准线归一（饭和零食各用各的尺子）
        rev = row["my_review"] if isinstance(row.get("my_review"), dict) else {}
        satiety = float(rev.get("satiety") or 0)
        adj = cost * SATIETY_BASE / satiety if satiety > 0 else cost
        best, worst = COST_ANCHORS.get(row["food_type"], (COST_BEST, COST_WORST))
        cost_score = max(0.0, min(1.0, (worst - adj) / (worst - best)))
    dist_score = max(0.0, 1.0 - dist / 2000.0)
    final = (
        W_RATING * rating_score
        + W_COST * cost_score
        + W_DISTANCE * dist_score
        + W_DELIVERY * row["delivery_score"]
    )
    return pd.Series({"distance_m": round(dist), "score": round(final, 3)})


def main() -> None:
    df = load_raw()
    if df.empty:
        print("data/raw/ 里没有数据，先运行 fetch_poi.py")
        return

    labels = load_labels()
    df["delivery_score"] = df.apply(lambda r: classify_delivery(r["name"], r["category"], labels), axis=1)
    df["food_type"] = df.apply(lambda r: classify_type(r["name"], r["category"]), axis=1)
    df["is_delivery_only"] = df.apply(
        lambda r: classify_delivery_only(r["name"], r["address"], labels), axis=1
    )
    # 逻辑一致性：纯外卖店必然能外卖；被判定"不能外卖"的店不可能是纯外卖
    df.loc[df["is_delivery_only"] & (df["delivery_score"] == 0.0), "is_delivery_only"] = False
    df.loc[df["is_delivery_only"] & (df["delivery_score"] != 1.0), "delivery_score"] = 1.0
    df["delivery_label"] = df["delivery_score"].map({1.0: "可外卖", 0.0: "不可外卖", DELIVERY_UNKNOWN: "未知"})
    survey = load_survey()
    df["crowd"] = df["name"].map(lambda n: survey.get(n, (0.0, 0))[0])
    df["crowd_n"] = df["name"].map(lambda n: survey.get(n, (0.0, 0))[1])
    mine_map = load_my_ratings()
    df["mine"] = df["name"].map(lambda n: mine_map.get(n, {}).get("taste", 0.0))
    df["my_review"] = df["name"].map(lambda n: mine_map.get(n))

    school_lng, school_lat = (float(x) for x in SCHOOL_LOCATION.split(","))
    # 高德 POI 偶有同名同坐标的重复条目，按 (店名, 经纬度) 去重
    df = df.drop_duplicates(subset=["name", "lng", "lat"]).reset_index(drop=True)
    df = df.join(df.apply(lambda r: score_row(r, school_lng, school_lat), axis=1))
    df["is_chain"] = df["name"].apply(lambda n: any(k in n for k in CHAIN_KEYWORDS))
    df["is_canteen"] = df.apply(lambda r: is_canteen(r["name"], r["category"]), axis=1)
    df = df[~df["name"].fillna("").apply(lambda n: any(k in n for k in JUNK_KEYWORDS))].reset_index(drop=True)
    df = df.sort_values("score", ascending=False).reset_index(drop=True)

    CLEAN_DIR.mkdir(parents=True, exist_ok=True)
    df.to_csv(CLEAN_DIR / "food_table.csv", index=False, encoding="utf-8-sig")

    ranked = df.copy()
    if EXCLUDE_CHAINS:
        ranked = ranked[~ranked["is_chain"]]
    if EXCLUDE_CANTEENS:
        ranked = ranked[~ranked["is_canteen"]]
    ranked = ranked.reset_index(drop=True)
    n_chain = int(df["is_chain"].sum())
    n_canteen = int(df["is_canteen"].sum())
    top = ranked.head(20)
    title = "松江大学城美食榜 Top20（独立小店版）" if EXCLUDE_CHAINS else "松江大学城美食榜 Top20"
    lines = [
        f"# {title}",
        "",
        "| 排名 | 店名 | 人均 | 评分 | 距离(米) | 外卖 | 校内 | 纯外卖 | 等级 |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    n_ranked = len(ranked)
    for i, r in top.iterrows():
        cost = f"{r['cost']:.0f}" if r["cost"] > 0 else "—"
        rating = f"{r['rating']:.1f}" if r["rating"] > 0 else "—"
        canteen = "食堂" if r["is_canteen"] else "—"
        dark = "是" if r["is_delivery_only"] else "—"
        lines.append(
            f"| {i+1} | {r['name']} | {cost} | {rating} | {r['distance_m']} | {r['delivery_label']} | {canteen} | {dark} | {grade_of_pct((i+1)/n_ranked)} |"
        )
    (CLEAN_DIR / "food_rank.md").write_text("\n".join(lines), encoding="utf-8")

    # 导出网页版数据（data.js，配合 index.html 离线运行）
    web = [
        {
            "name": r["name"],
            "address": r["address"],
            "rating": float(r["rating"]),
            "cost": float(r["cost"]),
            "distance": int(r["distance_m"]),
            "lng": float(r["lng"]),
            "lat": float(r["lat"]),
            "delivery": float(r["delivery_score"]),
            "is_chain": bool(r["is_chain"]),
            "is_canteen": bool(r["is_canteen"]),
            "is_delivery_only": bool(r["is_delivery_only"]),
            "type": r["food_type"],
            "poi_id": r["poi_id"] or "",
            "crowd": float(r["crowd"]),
            "crowd_n": int(r["crowd_n"]),
            "mine": float(r["mine"]),
            "my_review": r["my_review"] if r["my_review"] else None,
            "photo": r["photo"] if isinstance(r.get("photo"), str) else "",
        }
        for _, r in df.iterrows()
    ]
    Path("data.js").write_text(
        "const DORMS = " + json.dumps(DORMS, ensure_ascii=False) + ";\n"
        "const RESTAURANTS = " + json.dumps(web, ensure_ascii=False) + ";",
        encoding="utf-8",
    )
    # 按数据内容给 data.js 打版本戳，避免浏览器缓存让新旧数据/逻辑混搭
    stamp = hashlib.md5(Path("data.js").read_bytes()).hexdigest()[:8]
    index = Path("index.html")
    html = index.read_text(encoding="utf-8")
    html = re.sub(r'src="data\.js(\?v=[0-9a-f]+)?"', f'src="data.js?v={stamp}"', html)
    index.write_text(html, encoding="utf-8")

    known = (df["delivery_score"] != DELIVERY_UNKNOWN).sum()
    parts = []
    if EXCLUDE_CHAINS:
        parts.append(f"剔除连锁 {n_chain} 家")
    if EXCLUDE_CANTEENS:
        parts.append(f"剔除校内食堂 {n_canteen} 家")
    scope = ("，".join(parts) + "，") if parts else ""
    print(f"清洗完成：{len(df)} 家店（{scope}外卖已判定 {known} 家，未知 {len(df)-known} 家）")
    print("→ data/clean/food_table.csv + food_rank.md + data.js（网页版数据）\n")
    print("\n".join(lines[:12]))


if __name__ == "__main__":
    main()
